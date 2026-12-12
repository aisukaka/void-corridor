from __future__ import annotations

import copy
import json
import random
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .antigravity_bridge import AntigravityBridge
from .character_growth import evolve_growth_after_episode
from .config_loader import (
    OUTPUTS_DIR,
    ensure_directories,
    load_economy_config,
    load_models_config,
    load_stage,
    resolve_stage_participants,
)
from .gateway import ModelGateway
from .isolation import ContextAssembler, is_clue_visible
from .memory_store import MemoryStore
from .models import (
    AgentConfig,
    AgentRuntimeStatus,
    BadgeType,
    CharacterGrowthState,
    DirectorBookmark,
    DirectorNote,
    EconomyConfig,
    EpisodeSessionState,
    EventBadge,
    GameFormat,
    ModelsConfig,
    PactStatus,
    PhaseStepSpec,
    RelationshipState,
    SeasonState,
    SnapshotMeta,
    StageConfig,
    TraceEvent,
    TrustChangeRecord,
    utc_now_iso,
)
from .rule_engine import RuleEngine
from .showrunner import DIRECTOR_PRESET_PROMPTS, ShowrunnerAgent


class _InternalSnapshot:
    def __init__(
        self,
        meta: SnapshotMeta,
        session: EpisodeSessionState,
        immediate_trust: List[TrustChangeRecord],
        step_plan_index: int,
    ):
        self.meta = meta
        self.session = copy.deepcopy(session)
        self.immediate_trust = copy.deepcopy(immediate_trust)
        self.step_plan_index = step_plan_index


class EpisodeController:
    """
    五幕剧状态机 & 总导演会话控制器：
    - Act 1: 降临与入场 (Showrunner开场 + 2位开场表态)
    - Act 2: 线索勘查与首轮交锋 (转场 + 4位角色探索/踩坑/纠错 + 阿卡夏点评)
    - Act 3: 迷局深水区与焦点激辩 (转场 + 4位角色接力破局/互怼 + 阿卡夏拱火)
    - Act 4: 暗室密谋 (转场 + 3组 1v1 加密私聊与结构化 PactProposal)
    - Act 5: 终局裁决与赛后复盘 (转场 + 终局表态 + 真实裁判清算 + 去道具化日记 + 导出标准产物)
    """

    # Ordered deterministic step blueprint across the 5 acts
    # Each item is (act_number, step_kind)
    STEP_BLUEPRINT: List[Tuple[int, str]] = [
        (1, "showrunner_open"),
        (1, "agent_turn"),
        (1, "agent_turn"),
        (2, "act_transition"),
        (2, "agent_turn"),
        (2, "agent_turn"),
        (2, "showrunner_react"),
        (2, "agent_turn"),
        (2, "agent_turn"),
        (3, "act_transition"),
        (3, "agent_turn"),
        (3, "agent_turn"),
        (3, "showrunner_react"),
        (3, "agent_turn"),
        (3, "agent_turn"),
        (4, "act_transition"),
        (4, "pact_exchange"),
        (4, "pact_exchange"),
        (4, "pact_exchange"),
        (5, "act_transition"),
        (5, "agent_turn"),
        (5, "agent_turn"),
        (5, "settle_episode"),
    ]

    def __init__(
        self,
        stage: StageConfig,
        models_cfg: ModelsConfig,
        economy: EconomyConfig,
        memory_store: MemoryStore,
        execution_mode: str = "sandbox",
        use_antigravity: bool = True,
        agy_bridge: Optional[AntigravityBridge] = None,
        seed: Optional[int] = None,
        spotlight_agents: Optional[List[str]] = None,
        persist_outputs: bool = True,
    ):
        self.stage = stage
        self.models_cfg = models_cfg
        self.economy = economy
        self.memory_store = memory_store
        self.execution_mode = execution_mode
        self.use_antigravity = use_antigravity
        self.persist_outputs = persist_outputs
        self.seed = seed if seed is not None else random.randint(1, 999999)

        self.agents_by_id: Dict[str, AgentConfig] = {a.id: a for a in models_cfg.agents}
        self.all_agent_ids: List[str] = [a.id for a in models_cfg.agents]
        self.agent_ids: List[str] = resolve_stage_participants(stage, self.all_agent_ids)
        if len(self.agent_ids) < 2:
            self.agent_ids = list(self.all_agent_ids)
        self.active_agents_cfg: List[AgentConfig] = [self.agents_by_id[aid] for aid in self.agent_ids]

        agy_cfg = models_cfg.antigravity_subscription
        self.agy_bridge = agy_bridge or AntigravityBridge(
            cli_binary=agy_cfg.cli_binary,
            model=agy_cfg.model,
            effort=agy_cfg.effort,
            timeout_seconds=agy_cfg.timeout_seconds,
            enabled_modules=agy_cfg.enabled_modules,
            module_models=agy_cfg.module_models,
        )

        self.gateway = ModelGateway(seed=self.seed)
        self.showrunner = ShowrunnerAgent(
            models_cfg.showrunner,
            seed=self.seed + 17,
            agy_bridge=self.agy_bridge,
            use_antigravity=self.use_antigravity,
        )
        self.rule_engine = RuleEngine(stage, economy)
        self.assembler = ContextAssembler(stage)
        self.step_blueprint: List[Tuple[int, str]] = self._build_step_blueprint(stage)

        self.season_state: SeasonState = memory_store.load_season_state(self.all_agent_ids)
        self.relationships: RelationshipState = memory_store.load_relationships(self.all_agent_ids)
        self.character_growth: CharacterGrowthState = memory_store.load_character_growth(self.all_agent_ids)
        self.journals = memory_store.load_journals()

        self.immediate_trust_events: List[TrustChangeRecord] = []
        self.phase_audit_log: List[Dict[str, Any]] = []
        self.step_plan_index: int = 0
        self.snapshots: Dict[str, _InternalSnapshot] = {}
        self._last_pre_step_state: Optional[Tuple[EpisodeSessionState, List[TrustChangeRecord], int]] = None

        self.session = self._init_session(spotlight_agents or [])

    @staticmethod
    def _build_step_blueprint(stage: StageConfig) -> List[Tuple[int, str]]:
        """
        Builds a dynamic step blueprint:
        - If `stage.custom_phases` is defined (custom_framework OR any stage with custom phases):
          compiles the screenwriter's composable PhaseStepSpec list directly into executable steps!
        - Otherwise falls back to the 3 quick presets (`silent_interrogation`, `variety_game`, `escape_room`).
        """
        if stage.custom_phases:
            bp: List[Tuple[int, str]] = []
            has_settlement = False
            for idx, ph in enumerate(stage.custom_phases):
                act = max(1, min(5, ph.act_number))
                if ph.phase_type == "host_briefing":
                    if idx == 0 and not ph.phase_prompt:
                        bp.append((act, "showrunner_open"))
                    else:
                        bp.append((act, f"custom_host_briefing:{idx}"))
                elif ph.phase_type == "open_discussion":
                    if ph.speakers:
                        if ph.speakers == ["all"]:
                            bp.append((act, f"custom_open_all:{idx}"))
                        else:
                            for spk in ph.speakers:
                                bp.append((act, f"custom_agent_turn:{idx}:{spk}"))
                    else:
                        for _ in range(max(1, ph.turns)):
                            bp.append((act, f"custom_agent_turn:{idx}:"))
                elif ph.phase_type == "spotlight_duel":
                    for slot in range(max(2, ph.turns)):
                        bp.append((act, f"custom_duel_turn:{idx}:{slot}"))
                elif ph.phase_type == "blind_submission":
                    bp.append((act, f"custom_blind_phase:{idx}"))
                elif ph.phase_type == "private_conclave":
                    for _ in range(max(1, ph.turns)):
                        bp.append((act, f"custom_conclave:{idx}"))
                elif ph.phase_type == "rule_mutation":
                    bp.append((act, f"custom_rule_mutation:{idx}"))
                elif ph.phase_type == "host_reveal":
                    bp.append((act, f"custom_host_reveal:{idx}"))
                elif ph.phase_type == "final_settlement":
                    has_settlement = True
                    bp.append((act, "settle_episode"))
            if not has_settlement:
                bp.append((5, "settle_episode"))
            return bp

        p = stage.pacing
        bp = [(1, "showrunner_open")]
        bp.extend([(1, "agent_turn")] * max(1, p.act1_turns))

        if stage.game_format == GameFormat.SILENT_INTERROGATION:
            # Act 2: First blind interrogation round (all actors answer or stay silent blindly -> public screen reveal)
            bp.append((2, "act_transition"))
            bp.append((2, "interrogation_round"))
            # Act 3: Second blind interrogation round (+ optional 3rd round if max_mistakes >= 2 and not yet verified)
            bp.append((3, "act_transition"))
            bp.append((3, "interrogation_round"))
            if stage.max_mistakes >= 2:
                bp.append((3, "interrogation_round"))
            # Act 4 only if DMs are explicitly enabled
            skip_act4 = (stage.private_dm_limit_per_agent == 0 and p.skip_act4_when_no_dm) or p.act4_pacts <= 0
            if not skip_act4:
                bp.append((4, "act_transition"))
                bp.extend([(4, "pact_exchange")] * p.act4_pacts)
            bp.append((5, "act_transition"))
            bp.extend([(5, "agent_turn")] * max(1, p.act5_turns))
            bp.append((5, "settle_episode"))
            return bp

        # Act 2
        bp.append((2, "act_transition"))
        a2 = max(1, p.act2_turns)
        if a2 >= 2:
            half = a2 // 2
            bp.extend([(2, "agent_turn")] * half)
            bp.append((2, "showrunner_react"))
            bp.extend([(2, "agent_turn")] * (a2 - half))
        else:
            bp.append((2, "agent_turn"))

        # Act 3
        bp.append((3, "act_transition"))
        a3 = max(1, p.act3_turns)
        if a3 >= 2:
            half = a3 // 2
            bp.extend([(3, "agent_turn")] * half)
            bp.append((3, "showrunner_react"))
            bp.extend([(3, "agent_turn")] * (a3 - half))
        else:
            bp.append((3, "agent_turn"))

        # Act 4 (cleanly skipped when private DMs are disabled and skip_act4_when_no_dm=True)
        skip_act4 = (stage.private_dm_limit_per_agent == 0 and p.skip_act4_when_no_dm) or p.act4_pacts <= 0
        if not skip_act4:
            bp.append((4, "act_transition"))
            bp.extend([(4, "pact_exchange")] * p.act4_pacts)

        # Act 5
        bp.append((5, "act_transition"))
        bp.extend([(5, "agent_turn")] * max(1, p.act5_turns))
        bp.append((5, "settle_episode"))
        return bp

    def _sync_active_clues(self, session: Optional[EpisodeSessionState] = None) -> None:
        """
        Keeps each agent's private_clues and session.discovered_clues synchronized
        with current_act (reveal_act) and mistakes_used (visible_on_mistake_count).
        """
        sess = session or self.session
        visible_initial_ids: List[str] = []
        for aid, st in sess.agents.items():
            active_initial = [
                c
                for c in self.stage.clue_registry.values()
                if c.acquisition == "initial" and c.owner == aid and is_clue_visible(c, sess)
            ]
            for c in active_initial:
                if c.clue_id not in visible_initial_ids:
                    visible_initial_ids.append(c.clue_id)
            dynamic_held = [
                c
                for c in st.private_clues
                if c.acquisition != "initial" and is_clue_visible(c, sess)
            ]
            st.private_clues = active_initial + dynamic_held

        # Keep dynamically discovered non-initial clues, refresh visible initial clues
        non_initial_discovered = [
            cid
            for cid in sess.discovered_clues
            if (cid in self.stage.clue_registry and self.stage.clue_registry[cid].acquisition != "initial")
        ]
        sess.discovered_clues = list(dict.fromkeys(visible_initial_ids + non_initial_discovered))

    def _init_session(self, spotlight_agents: List[str]) -> EpisodeSessionState:
        agent_statuses: Dict[str, AgentRuntimeStatus] = {}
        spot_set = set(spotlight_agents)

        # Build faction map
        faction_lookup: Dict[str, Tuple[str, str]] = {}
        for fid, fdef in self.stage.factions.items():
            for m in fdef.members:
                faction_lookup[m] = (fid, fdef.name)

        for cfg in self.active_agents_cfg:
            aid = cfg.id
            clues = [
                c
                for c in self.stage.clue_registry.values()
                if c.acquisition == "initial" and c.owner == aid
            ]
            fid, fname = faction_lookup.get(aid, (None, None))
            shards_now = self.season_state.shards.get(aid, 0)
            consec_bottom = self.season_state.consecutive_bottom_counts.get(aid, 0)
            agent_statuses[aid] = AgentRuntimeStatus(
                agent_id=aid,
                name=cfg.name,
                archetype=cfg.archetype,
                avatar_color=cfg.avatar_color,
                faction_id=fid,
                faction_name=fname,
                shards_before=shards_now,
                shards_current=shards_now,
                weakened=(aid in self.season_state.weakened_agents),
                catchup_eligible=(consec_bottom >= self.economy.catchup_mechanism.consecutive_bottom_episodes),
                spotlight=(aid in spot_set),
                private_clues=clues,
                secret_mission=self.stage.secret_missions.get(aid, "在虚无回廊中汲取生命源质。"),
            )

        session = EpisodeSessionState(
            session_id=f"sess_{uuid.uuid4().hex[:8]}",
            stage_id=self.stage.stage_id,
            stage_title=self.stage.title,
            stage_mode=self.stage.stage_mode,
            episode_number=self.stage.episode_number,
            execution_mode=self.execution_mode,
            use_antigravity=self.use_antigravity,
            current_act=1,
            current_round=0,
            max_mistakes=self.stage.max_mistakes,
            private_dm_limit_per_agent=self.stage.private_dm_limit_per_agent,
            required_milestones=list(self.stage.standard_answer.required_milestones),
            discovered_clues=[
                cid for cid, c in self.stage.clue_registry.items() if c.acquisition == "initial"
            ],
            custom_state=copy.deepcopy(self.stage.initial_custom_state),
            agents=agent_statuses,
        )
        session.director_override.spotlight_agents = [a for a in spotlight_agents if a in agent_statuses]
        self._sync_active_clues(session)
        return session

    def _next_seq(self) -> int:
        return len(self.session.events) + 1

    def _capture_pre_step(self) -> None:
        self._last_pre_step_state = (
            copy.deepcopy(self.session),
            copy.deepcopy(self.immediate_trust_events),
            self.step_plan_index,
        )

    def toggle_spotlight(self, agent_id: str) -> EpisodeSessionState:
        if agent_id not in self.session.agents:
            raise ValueError(f"Unknown agent_id: {agent_id}")
        cur = set(self.session.director_override.spotlight_agents)
        if agent_id in cur:
            cur.remove(agent_id)
            self.session.agents[agent_id].spotlight = False
        else:
            cur.add(agent_id)
            self.session.agents[agent_id].spotlight = True
        self.session.director_override.spotlight_agents = sorted(cur)
        return self.session

    def set_spotlights(self, agent_ids: List[str]) -> EpisodeSessionState:
        valid = [aid for aid in agent_ids if aid in self.session.agents]
        self.session.director_override.spotlight_agents = valid
        for aid, st in self.session.agents.items():
            st.spotlight = aid in valid
        return self.session

    def inject_director_note(self, text: str, preset_tag: Optional[str] = None) -> DirectorNote:
        if preset_tag and preset_tag in DIRECTOR_PRESET_PROMPTS and not text.strip():
            text = DIRECTOR_PRESET_PROMPTS[preset_tag]
        note = DirectorNote(
            note_id=f"note_{uuid.uuid4().hex[:6]}",
            text=text.strip(),
            preset_tag=preset_tag,
        )
        self.session.director_override.pending_notes.append(note)
        return note

    def set_auto_pause(self, enabled: bool) -> EpisodeSessionState:
        self.session.director_override.auto_pause_per_round = enabled
        return self.session

    def set_execution_mode(self, mode: str) -> EpisodeSessionState:
        if mode not in ("sandbox", "live"):
            raise ValueError(f"Unsupported execution_mode: {mode}")
        self.execution_mode = mode
        self.session.execution_mode = mode  # type: ignore[assignment]
        return self.session

    def toggle_bookmark(self, event_id: str, tag: str = "高光名场面", note: str = "") -> EpisodeSessionState:
        target_ev = next((e for e in self.session.events if e.event_id == event_id), None)
        if target_ev is None:
            raise ValueError(f"Event {event_id} not found")

        existing = next((b for b in self.session.bookmarks if b.event_id == event_id), None)
        if existing:
            self.session.bookmarks = [b for b in self.session.bookmarks if b.event_id != event_id]
            target_ev.bookmarked = False
        else:
            target_ev.bookmarked = True
            self.session.bookmarks.append(
                DirectorBookmark(
                    bookmark_id=f"bm_{uuid.uuid4().hex[:6]}",
                    event_id=target_ev.event_id,
                    seq=target_ev.seq,
                    act=target_ev.act,
                    speaker_name=target_ev.speaker_name,
                    tag=tag,
                    note=note,
                )
            )

        # If episode already finished & exported, sync updated director_bookmarks into episode_trace.json
        if self.session.is_finished and self.persist_outputs:
            self._write_trace_artifact()
        return self.session

    def save_snapshot(self, label: str, branch_name: Optional[str] = None) -> SnapshotMeta:
        snap_id = f"snap_{uuid.uuid4().hex[:6]}"
        bname = branch_name or self.session.active_branch
        meta = SnapshotMeta(
            snapshot_id=snap_id,
            label=label or f"Act {self.session.current_act} · Step {self.step_plan_index}",
            branch_name=bname,
            act=self.session.current_act,
            round_index=self.session.current_round,
            event_count=len(self.session.events),
        )
        self.snapshots[snap_id] = _InternalSnapshot(
            meta=meta,
            session=self.session,
            immediate_trust=self.immediate_trust_events,
            step_plan_index=self.step_plan_index,
        )
        return meta

    def list_snapshots(self) -> List[SnapshotMeta]:
        return [s.meta for s in self.snapshots.values()]

    def restore_snapshot(self, snapshot_id: str, new_branch_name: Optional[str] = None) -> EpisodeSessionState:
        snap = self.snapshots.get(snapshot_id)
        if not snap:
            raise ValueError(f"Snapshot '{snapshot_id}' not found")
        self.session = copy.deepcopy(snap.session)
        self.immediate_trust_events = copy.deepcopy(snap.immediate_trust)
        self.step_plan_index = snap.step_plan_index
        if new_branch_name:
            self.session.active_branch = new_branch_name
        # Perturb RNG so What-If branch explores a fresh trajectory
        self.seed += 101
        self.gateway = ModelGateway(seed=self.seed)
        self.showrunner = ShowrunnerAgent(
            self.models_cfg.showrunner,
            seed=self.seed + 17,
            agy_bridge=self.agy_bridge,
            use_antigravity=self.use_antigravity,
        )
        self._last_pre_step_state = None
        return self.session

    def reroll_last_step(self) -> EpisodeSessionState:
        """
        Rolls back exactly 1 step and re-runs it with a fresh seed (Director '🔄 重Roll上一句').
        """
        if self._last_pre_step_state is None:
            raise ValueError("当前没有可重 Roll 的上一步状态。")
        prev_session, prev_trust, prev_idx = self._last_pre_step_state
        self.session = copy.deepcopy(prev_session)
        self.immediate_trust_events = copy.deepcopy(prev_trust)
        self.step_plan_index = prev_idx
        self.seed += 37
        self.gateway = ModelGateway(seed=self.seed)
        self.showrunner = ShowrunnerAgent(
            self.models_cfg.showrunner,
            seed=self.seed + 17,
            agy_bridge=self.agy_bridge,
            use_antigravity=self.use_antigravity,
        )
        return self.step_once()

    def step_once(self) -> EpisodeSessionState:
        if self.session.is_finished or self.step_plan_index >= len(self.step_blueprint):
            self.session.is_finished = True
            self.session.is_running = False
            return self.session

        self._capture_pre_step()
        act, kind = self.step_blueprint[self.step_plan_index]
        self.session.current_act = act
        self.session.step_cursor = self.step_plan_index + 1
        self._sync_active_clues()

        if kind == "showrunner_open":
            self.session.current_round = 1
            text, note_used = self.showrunner.opening_monologue(
                self.stage, self.session, self.relationships, economy=self.economy
            )
            if self.showrunner.last_used_agy:
                self.session.agy_calls_count += 1
            self.session.events.append(
                TraceEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:8]}",
                    seq=self._next_seq(),
                    act=act,
                    round_index=self.session.current_round,
                    speaker_type="showrunner",
                    speaker_id=self.models_cfg.showrunner.id,
                    speaker_name=self.models_cfg.showrunner.name,
                    avatar_color=self.models_cfg.showrunner.avatar_color,
                    public_speech=text,
                    director_note_used=note_used,
                    fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                    model_used=(self.agy_bridge.resolve_model("akasha") or "agy-default") if self.showrunner.last_used_agy else "local-akasha",
                )
            )

        elif kind == "act_transition":
            self.session.current_round += 1
            text, note_used = self.showrunner.act_transition_commentary(
                act, self.stage, self.session, self.relationships
            )
            if self.showrunner.last_used_agy:
                self.session.agy_calls_count += 1
            self.session.events.append(
                TraceEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:8]}",
                    seq=self._next_seq(),
                    act=act,
                    round_index=self.session.current_round,
                    speaker_type="showrunner",
                    speaker_id=self.models_cfg.showrunner.id,
                    speaker_name=self.models_cfg.showrunner.name,
                    avatar_color=self.models_cfg.showrunner.avatar_color,
                    public_speech=text,
                    director_note_used=note_used,
                    fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                    model_used=(self.agy_bridge.resolve_model("akasha") or "agy-default") if self.showrunner.last_used_agy else "local-akasha",
                )
            )

        elif kind == "showrunner_react":
            nxt = self.showrunner.select_next_speaker(self.session, self.active_agents_cfg)
            self.session.speaker_queue = [nxt]
            text, note_used = self.showrunner.react_to_round(
                self.session, self.relationships, next_speaker_id=nxt
            )
            if self.showrunner.last_used_agy:
                self.session.agy_calls_count += 1
            self.session.events.append(
                TraceEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:8]}",
                    seq=self._next_seq(),
                    act=act,
                    round_index=self.session.current_round,
                    speaker_type="showrunner",
                    speaker_id=self.models_cfg.showrunner.id,
                    speaker_name=self.models_cfg.showrunner.name,
                    avatar_color=self.models_cfg.showrunner.avatar_color,
                    public_speech=text,
                    director_note_used=note_used,
                    fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                    model_used=(self.agy_bridge.resolve_model("akasha") or "agy-default") if self.showrunner.last_used_agy else "local-akasha",
                )
            )

        elif kind == "agent_turn":
            self._execute_agent_turn(act)

        elif kind == "interrogation_round":
            self._execute_interrogation_round(act)

        elif kind.startswith("custom_host_briefing:") or kind.startswith("custom_host_reveal:"):
            idx = int(kind.split(":")[1])
            self._execute_custom_host_phase(act, self.stage.custom_phases[idx])

        elif kind.startswith("custom_rule_mutation:"):
            idx = int(kind.split(":")[1])
            self._execute_custom_rule_mutation(act, self.stage.custom_phases[idx])

        elif kind.startswith("custom_agent_turn:"):
            parts = kind.split(":", 2)
            idx = int(parts[1])
            forced_spk = parts[2] if len(parts) > 2 and parts[2] else None
            ph = self.stage.custom_phases[idx]
            self._execute_agent_turn(act, custom_phase=ph, forced_speaker_id=forced_spk)
            self._record_phase_audit(ph, "executed", f"自由交锋发言")

        elif kind.startswith("custom_open_all:"):
            idx = int(kind.split(":")[1])
            ph = self.stage.custom_phases[idx]
            for aid in self._alive_agent_ids():
                self._execute_agent_turn(act, custom_phase=ph, forced_speaker_id=aid)
            self._record_phase_audit(ph, "executed", f"全员轮流发言 ({len(self._alive_agent_ids())} 人)")

        elif kind.startswith("custom_duel_turn:"):
            _, idx_s, slot_s = kind.split(":")
            ph = self.stage.custom_phases[int(idx_s)]
            slot = int(slot_s)
            duelists = [s for s in ph.speakers if s in self.session.agents and s not in self.session.eliminated_agents]
            if len(duelists) < 2:
                # Pick top-2 alive agents by contribution score
                ranked_alive = sorted(
                    self._alive_agent_ids(),
                    key=lambda a: (-self.session.agents[a].contribution_score, a),
                )
                duelists = ranked_alive[:2]
            chosen_spk = duelists[slot % len(duelists)] if duelists else None
            self._execute_agent_turn(act, custom_phase=ph, forced_speaker_id=chosen_spk)
            self._record_phase_audit(ph, "executed", f"1v1 焦点对峙")

        elif kind.startswith("custom_blind_phase:"):
            idx = int(kind.split(":")[1])
            self._execute_custom_blind_phase(act, self.stage.custom_phases[idx])

        elif kind.startswith("custom_conclave:"):
            idx = int(kind.split(":")[1])
            ph = self.stage.custom_phases[idx]
            self._execute_pact_exchange(act)
            self._record_phase_audit(ph, "executed", "暗室 1v1 密谋与契约谈判完成")

        elif kind == "pact_exchange":
            self._execute_pact_exchange(act)

        elif kind == "settle_episode":
            self._execute_settlement(act)

        self.step_plan_index += 1
        return self.session

    def run_mini_round(self) -> EpisodeSessionState:
        """
        Runs steps until the current Act changes or a Showrunner reaction / round boundary is reached,
        supporting the Director's '小轮自动暂停' workflow.
        """
        if self.session.is_finished:
            return self.session
        start_act = self.session.current_act
        steps_taken = 0
        while not self.session.is_finished and self.step_plan_index < len(self.step_blueprint):
            next_act, next_kind = self.step_blueprint[self.step_plan_index]
            if steps_taken > 0 and (next_act != start_act or next_kind == "showrunner_react"):
                break
            self.step_once()
            steps_taken += 1
            if next_kind == "settle_episode" or steps_taken >= 4:
                break
        return self.session

    def run_to_completion(self) -> EpisodeSessionState:
        while not self.session.is_finished and self.step_plan_index < len(self.step_blueprint):
            self.step_once()
        return self.session

    def _alive_agent_ids(self) -> List[str]:
        elim = set(self.session.eliminated_agents)
        alive = [aid for aid in self.agent_ids if aid not in elim]
        return alive or list(self.agent_ids)

    def _execute_agent_turn(
        self,
        act: int,
        custom_phase: Optional[PhaseStepSpec] = None,
        forced_speaker_id: Optional[str] = None,
    ) -> None:
        if custom_phase:
            self.session.current_phase_id = custom_phase.phase_id
            self.session.current_phase_title = custom_phase.title

        alive_ids = self._alive_agent_ids()
        alive_cfgs = [self.agents_by_id[aid] for aid in alive_ids]

        if forced_speaker_id and forced_speaker_id in alive_ids:
            speaker_id = forced_speaker_id
        elif self.session.speaker_queue:
            speaker_id = self.session.speaker_queue.pop(0)
            if speaker_id not in alive_ids:
                speaker_id = alive_ids[0]
        else:
            recent_speakers = [
                e.speaker_id for e in self.session.events[-2:] if e.speaker_type == "agent"
            ]
            speaker_id = self.showrunner.select_next_speaker(
                self.session, alive_cfgs, exclude_ids=recent_speakers
            )

        agent_cfg = self.agents_by_id[speaker_id]
        raw_trust_row = self.relationships.trust_matrix.get(speaker_id, {})
        # Strictly filter trust_row to ONLY agents participating in this episode!
        trust_row = {
            peer_id: score
            for peer_id, score in raw_trust_row.items()
            if peer_id in self.session.agents
        }
        growth_profile = self.character_growth.profiles.get(speaker_id)

        # Physical Context Isolation + Canary Check!
        isolated_payload = self.assembler.build_agent_payload(
            agent_cfg=agent_cfg,
            session=self.session,
            trust_row=trust_row,
            journals=self.journals,
            extra_instruction=custom_phase.phase_prompt if custom_phase else "",
            growth_profile=growth_profile,
            custom_phase=custom_phase,
        )
        self.session.canary_checks_passed += 1

        turn, health = self.gateway.generate_agent_turn(
            agent_cfg=agent_cfg,
            stage=self.stage,
            session=self.session,
            isolated_payload=isolated_payload,
            execution_mode=self.execution_mode,
            agy_bridge=self.agy_bridge,
            use_antigravity=self.use_antigravity,
            global_directive=self.models_cfg.studio_prompts.agent_global_directive,
            growth_profile=growth_profile,
        )
        if turn.fallback_tier == "AGY":
            self.session.agy_calls_count += 1

        st = self.session.agents[speaker_id]
        st.speech_count += 1
        st.health = health

        action_label, action_fact, badges, trust_events = self.rule_engine.adjudicate_turn(
            self.session, speaker_id, turn
        )
        # Re-sync active clues immediately in case mistakes_used increased (round reshuffle)
        self._sync_active_clues()
        self.immediate_trust_events.extend(trust_events)
        matched_hr = self.rule_engine.last_matched_hidden_rule
        dm_dispatched = self.rule_engine.last_dm_dispatched

        ev = TraceEvent(
            event_id=f"ev_{uuid.uuid4().hex[:8]}",
            seq=self._next_seq(),
            act=act,
            round_index=self.session.current_round,
            speaker_type="agent",
            speaker_id=speaker_id,
            speaker_name=agent_cfg.name,
            avatar_color=agent_cfg.avatar_color,
            inner_os=turn.inner_os,
            public_speech=turn.public_speech,
            action_id=turn.action_id,
            action_label=action_label,
            visual_action=turn.visual_action or None,
            action_fact=action_fact,
            submitted_answer=turn.submitted_answer,
            submitted_number=turn.submitted_number,
            submitted_choice=turn.submitted_choice,
            cited_clue_ids=turn.cited_clue_ids,
            correction_target=turn.correction_target,
            host_question=turn.host_question if turn.action_id == "ASK_HOST" else None,
            discovered_rule_id=matched_hr.rule_id if matched_hr else None,
            dm_target_id=dm_dispatched[0] if dm_dispatched else None,
            badges=badges,
            fallback_tier=turn.fallback_tier,
            model_used=turn.model_used,
            api_error=turn.api_error,
        )
        if any(b.badge_type in (BadgeType.BLUNDER, BadgeType.ANSWER_WRONG) for b in badges):
            self.session.last_blunder_event_id = ev.event_id
        self.session.events.append(ev)

        # Live Host Q&A immediate reply when an actor asks Akasha
        if turn.action_id == "ASK_HOST":
            reply_text = self.showrunner.answer_agent_question(
                stage=self.stage,
                session=self.session,
                asker_name=agent_cfg.name,
                question=turn.host_question or turn.public_speech,
                matched_rule=matched_hr,
            )
            if self.showrunner.last_used_agy:
                self.session.agy_calls_count += 1
            self.session.events.append(
                TraceEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:8]}",
                    seq=self._next_seq(),
                    act=act,
                    round_index=self.session.current_round,
                    speaker_type="showrunner",
                    speaker_id=self.models_cfg.showrunner.id,
                    speaker_name=self.models_cfg.showrunner.name,
                    avatar_color=self.models_cfg.showrunner.avatar_color,
                    public_speech=reply_text,
                    discovered_rule_id=matched_hr.rule_id if matched_hr else None,
                    fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                )
            )

        # Physically isolated mid-game private DM event (only visible to sender & recipient + God View)
        if dm_dispatched is not None:
            target_id, dm_body = dm_dispatched
            target_cfg = self.agents_by_id[target_id]
            dm_limit = self.session.private_dm_limit_per_agent
            self.session.events.append(
                TraceEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:8]}",
                    seq=self._next_seq(),
                    act=act,
                    round_index=self.session.current_round,
                    speaker_type="pact",
                    speaker_id=speaker_id,
                    speaker_name=f"{agent_cfg.name} ➔ {target_cfg.name}（加密私信）",
                    avatar_color="#0ea5e9",
                    inner_os=f"【中盘加密私信 · 额度 {st.dm_sent_count}/{dm_limit}】仅 {agent_cfg.name} 与 {target_cfg.name} 可见。",
                    public_speech=f"{agent_cfg.name}（私信）：「{dm_body}」",
                    dm_target_id=target_id,
                    private_participants=[speaker_id, target_id],
                    fallback_tier=turn.fallback_tier,
                )
            )

    def _record_phase_audit(self, phase: PhaseStepSpec, status: str, summary: str = "") -> None:
        for row in self.phase_audit_log:
            if row["phase_id"] == phase.phase_id:
                row["status"] = status
                if summary:
                    row["summary"] = summary
                return
        self.phase_audit_log.append(
            {
                "phase_id": phase.phase_id,
                "title": phase.title,
                "phase_type": phase.phase_type,
                "evaluator": phase.evaluator,
                "status": status,
                "summary": summary,
            }
        )

    def _execute_custom_host_phase(self, act: int, phase: PhaseStepSpec) -> None:
        if phase.stop_if_verified and self.session.answer_verified:
            self._record_phase_audit(phase, "skipped_verified", "已提前破局跳过")
            return
        if self.session.mistakes_used >= self.session.max_mistakes and phase.phase_type != "host_reveal":
            self._record_phase_audit(phase, "skipped_wipeout", f"容错耗尽 ({self.session.mistakes_used}/{self.session.max_mistakes}) 提前终止")
            return
        self.session.current_phase_id = phase.phase_id
        self.session.current_phase_title = phase.title
        self.session.current_round += 1
        text, note_used = self.showrunner.host_custom_phase_briefing(
            phase, self.stage, self.session, self.relationships
        )
        if self.showrunner.last_used_agy:
            self.session.agy_calls_count += 1
        self.session.events.append(
            TraceEvent(
                event_id=f"ev_{uuid.uuid4().hex[:8]}",
                seq=self._next_seq(),
                act=act,
                round_index=self.session.current_round,
                speaker_type="showrunner",
                speaker_id=self.models_cfg.showrunner.id,
                speaker_name=self.models_cfg.showrunner.name,
                avatar_color=self.models_cfg.showrunner.avatar_color,
                public_speech=text,
                director_note_used=note_used,
                fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                model_used=(self.agy_bridge.resolve_model("akasha") or "agy-default")
                if self.showrunner.last_used_agy
                else "local-akasha",
            )
        )
        self._record_phase_audit(phase, "executed", "主持人播报完成")

    def _execute_custom_rule_mutation(self, act: int, phase: PhaseStepSpec) -> None:
        if phase.stop_if_verified and self.session.answer_verified:
            self._record_phase_audit(phase, "skipped_verified", "已提前破局跳过")
            return
        if self.session.mistakes_used >= self.session.max_mistakes:
            self._record_phase_audit(phase, "skipped_wipeout", f"容错耗尽 ({self.session.mistakes_used}/{self.session.max_mistakes}) 跳过突变")
            return
        self.session.current_phase_id = phase.phase_id
        self.session.current_phase_title = phase.title
        self.session.current_round += 1
        for k, v in (phase.state_mutations or {}).items():
            self.session.custom_state[k] = copy.deepcopy(v)
        text, note_used = self.showrunner.host_custom_phase_briefing(
            phase, self.stage, self.session, self.relationships
        )
        if self.showrunner.last_used_agy:
            self.session.agy_calls_count += 1
        _priv_keys = {"private_views", "private_hands", "private_info"}
        public_muts = {k: v for k, v in (phase.state_mutations or {}).items() if k not in _priv_keys}
        mut_detail = "，".join(f"{k}={v}" for k, v in public_muts.items()) or phase.title
        self.session.events.append(
            TraceEvent(
                event_id=f"ev_{uuid.uuid4().hex[:8]}",
                seq=self._next_seq(),
                act=act,
                round_index=self.session.current_round,
                speaker_type="showrunner",
                speaker_id=self.models_cfg.showrunner.id,
                speaker_name=self.models_cfg.showrunner.name,
                avatar_color=self.models_cfg.showrunner.avatar_color,
                public_speech=text,
                badges=[
                    EventBadge(
                        badge_type=BadgeType.RULE_MUTATION,
                        label="⚡ 规则突变",
                        detail=mut_detail,
                    )
                ],
                director_note_used=note_used,
                fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                model_used=(self.agy_bridge.resolve_model("akasha") or "agy-default")
                if self.showrunner.last_used_agy
                else "local-akasha",
            )
        )
        self._record_phase_audit(phase, "executed", f"规则/轮次更新：{mut_detail[:60]}")

    def _execute_custom_blind_phase(self, act: int, phase: PhaseStepSpec) -> None:
        """
        Executes ANY screenwriter-designed `blind_submission` phase (0.8x average, sealed auction,
        minority win, prisoner's dilemma, secret vote, silent interrogation, or free strategy),
        followed by 100% deterministic evaluation & dramatic Akasha unveiling!
        """
        if phase.stop_if_verified and self.session.answer_verified:
            self._record_phase_audit(phase, "skipped_verified", "已提前破局跳过")
            return
        if self.session.mistakes_used >= self.session.max_mistakes:
            self._record_phase_audit(phase, "skipped_wipeout", f"容错耗尽 ({self.session.mistakes_used}/{self.session.max_mistakes}) 未执行")
            return

        ep = phase.evaluator_params or {}
        ep_round = ep.get("round")
        cleared_rounds = self.session.custom_state.get("cleared_rounds") or []
        if ep.get("skip_if_round_cleared") and ep_round is not None and int(ep_round) in cleared_rounds:
            self._record_phase_audit(phase, "skipped_round_cleared", f"第 {ep_round} 轮已提前破局，按规则跳过本问")
            return

        self.session.current_phase_id = phase.phase_id
        self.session.current_phase_title = phase.title
        self.session.current_round += 1

        cutoff = len(self.session.events)
        alive_ids = self._alive_agent_ids()
        ans_order = ep.get("answer_order")
        if isinstance(ans_order, list) and ans_order:
            target_ids = [s for s in ans_order if s in alive_ids]
            for rem_id in alive_ids:
                if rem_id not in target_ids:
                    target_ids.append(rem_id)
        elif phase.speakers and phase.speakers != ["all"]:
            target_ids = [s for s in phase.speakers if s in alive_ids]
        else:
            target_ids = alive_ids
        if not target_ids:
            target_ids = alive_ids

        submissions: List[Dict[str, Any]] = []
        created_events: Dict[str, TraceEvent] = {}

        for speaker_id in target_ids:
            agent_cfg = self.agents_by_id[speaker_id]
            raw_trust_row = self.relationships.trust_matrix.get(speaker_id, {})
            trust_row = {
                peer_id: score
                for peer_id, score in raw_trust_row.items()
                if peer_id in self.session.agents
            }
            growth_profile = self.character_growth.profiles.get(speaker_id)

            isolated_payload = self.assembler.build_agent_payload(
                agent_cfg=agent_cfg,
                session=self.session,
                trust_row=trust_row,
                journals=self.journals,
                extra_instruction=phase.phase_prompt,
                growth_profile=growth_profile,
                blind_interrogation=True,
                public_event_cutoff=cutoff,
                custom_phase=phase,
            )
            self.session.canary_checks_passed += 1

            turn, health = self.gateway.generate_agent_turn(
                agent_cfg=agent_cfg,
                stage=self.stage,
                session=self.session,
                isolated_payload=isolated_payload,
                execution_mode=self.execution_mode,
                agy_bridge=self.agy_bridge,
                use_antigravity=self.use_antigravity,
                global_directive=self.models_cfg.studio_prompts.agent_global_directive,
                growth_profile=growth_profile,
            )
            if turn.fallback_tier == "AGY":
                self.session.agy_calls_count += 1

            # Ensure action matches phase.submission_mode cleanly
            if phase.submission_mode == "numeric_bid":
                turn.action_id = "SUBMIT_NUMBER"
            elif phase.submission_mode == "choice":
                turn.action_id = "SUBMIT_CHOICE"
            elif phase.submission_mode == "vote_player":
                turn.action_id = "CAST_SECRET_VOTE"
            elif phase.submission_mode == "free_strategy":
                turn.action_id = "SUBMIT_STRATEGY"
            elif turn.action_id not in ("STAY_SILENT", "SUBMIT_FINAL_CODE"):
                turn.action_id = "STAY_SILENT"

            if turn.action_id == "STAY_SILENT":
                turn.public_speech = "（绝对禁言中 · 选择保持沉默）"
            elif phase.silence_public_speech and phase.submission_mode != "silent_or_answer":
                turn.public_speech = "（暗箱秘密提交完成）"

            st = self.session.agents[speaker_id]
            st.speech_count += 1
            st.health = health

            action_label, action_fact, badges, trust_events = self.rule_engine.adjudicate_turn(
                self.session, speaker_id, turn, custom_phase=phase
            )
            self.immediate_trust_events.extend(trust_events)

            ev = TraceEvent(
                event_id=f"ev_{uuid.uuid4().hex[:8]}",
                seq=self._next_seq(),
                act=act,
                round_index=self.session.current_round,
                speaker_type="agent",
                speaker_id=speaker_id,
                speaker_name=agent_cfg.name,
                avatar_color=agent_cfg.avatar_color,
                inner_os=turn.inner_os,
                public_speech=turn.public_speech,
                action_id=turn.action_id,
                action_label=action_label,
                visual_action=turn.visual_action or None,
                action_fact=action_fact,
                submitted_answer=turn.submitted_answer,
                submitted_number=turn.submitted_number,
                submitted_choice=turn.submitted_choice,
                cited_clue_ids=turn.cited_clue_ids,
                correction_target=turn.correction_target,
                badges=badges,
                fallback_tier=turn.fallback_tier,
                model_used=turn.model_used,
                api_error=turn.api_error,
            )
            self.session.events.append(ev)
            created_events[speaker_id] = ev

            submissions.append(
                {
                    "agent_id": speaker_id,
                    "name": agent_cfg.name,
                    "choice": "ANSWER" if turn.action_id == "SUBMIT_FINAL_CODE" else "SILENT",
                    "submitted_answer": turn.submitted_answer,
                    "submitted_number": turn.submitted_number,
                    "submitted_choice": turn.submitted_choice,
                    "vote_target": turn.vote_target,
                    "verified": any(b.badge_type == BadgeType.ANSWER_VERIFIED for b in badges),
                    "wrong": any(b.badge_type == BadgeType.ANSWER_WRONG for b in badges),
                }
            )

        self._sync_active_clues()

        # Run 100% deterministic evaluator for this blind phase!
        summary = self.rule_engine.evaluate_blind_phase(self.session, phase, submissions)
        self._record_phase_audit(phase, "executed", str(summary.get("headline") or "暗箱裁定完成")[:90])
        reveal_badges: List[EventBadge] = []
        for wid in summary.get("winners") or []:
            w_ev = created_events.get(str(wid))
            if w_ev:
                w_ev.badges.append(
                    EventBadge(
                        badge_type=BadgeType.ROUND_WINNER,
                        label="🏆 本轮胜者",
                        detail=f"在【{phase.title}】中拔得头筹！",
                    )
                )
            if str(wid) in self.session.agents:
                reveal_badges.append(
                    EventBadge(
                        badge_type=BadgeType.ROUND_WINNER,
                        label=f"🏆 {self.session.agents[str(wid)].name}",
                        detail=str(summary.get("headline") or ""),
                    )
                )
        for eid in summary.get("eliminated") or []:
            e_ev = created_events.get(str(eid))
            if e_ev:
                e_ev.badges.append(
                    EventBadge(
                        badge_type=BadgeType.ELIMINATED,
                        label="💀 淘汰出局",
                        detail=f"在【{phase.title}】中被淘汰！",
                    )
                )
            if str(eid) in self.session.agents:
                reveal_badges.append(
                    EventBadge(
                        badge_type=BadgeType.ELIMINATED,
                        label=f"💀 {self.session.agents[str(eid)].name} 出局",
                        detail=f"在【{phase.title}】中惨遭淘汰",
                    )
                )

        if phase.reveal_publicly:
            reveal_text = self.showrunner.announce_custom_blind_result(
                phase=phase,
                summary=summary,
                stage=self.stage,
                session=self.session,
            )
            if self.showrunner.last_used_agy:
                self.session.agy_calls_count += 1
            self.session.events.append(
                TraceEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:8]}",
                    seq=self._next_seq(),
                    act=act,
                    round_index=self.session.current_round,
                    speaker_type="showrunner",
                    speaker_id=self.models_cfg.showrunner.id,
                    speaker_name=self.models_cfg.showrunner.name,
                    avatar_color=self.models_cfg.showrunner.avatar_color,
                    public_speech=reveal_text,
                    badges=reveal_badges,
                    fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                    model_used=(self.agy_bridge.resolve_model("akasha") or "agy-default")
                    if self.showrunner.last_used_agy
                    else "local-akasha",
                )
            )

    def _execute_interrogation_round(self, act: int) -> None:
        """
        True Blind Interrogation Round (`silent_interrogation` game_format):
        1. All participating AIs are queried privately one by one under absolute silence,
           completely blind to each other's choices/inner_os within the current round.
        2. Each AI independently chooses `STAY_SILENT` (inner_os only) or `SUBMIT_FINAL_CODE` (answer + reasoning).
        3. After all AIs respond, Akasha dramatically unveils ONLY the public choices on the big screen!
        """
        if self.session.answer_verified or self.session.mistakes_used >= self.session.max_mistakes:
            return

        # Count how many interrogation reveals have happened so far to label Round 1 / 2 / 3
        prior_reveals = sum(
            1
            for e in self.session.events
            if e.speaker_type == "showrunner" and "公屏揭晓" in (e.public_speech or "")
        )
        round_no = prior_reveals + 1
        cutoff = len(self.session.events)
        round_results: List[Dict[str, Any]] = []

        for speaker_id in self.agent_ids:
            agent_cfg = self.agents_by_id[speaker_id]
            raw_trust_row = self.relationships.trust_matrix.get(speaker_id, {})
            trust_row = {
                peer_id: score
                for peer_id, score in raw_trust_row.items()
                if peer_id in self.session.agents
            }
            growth_profile = self.character_growth.profiles.get(speaker_id)

            extra_instr = (
                f"【第 {round_no} 轮单独禁言问询】阿卡夏正在一对一私密问询你！"
                "你听不到本轮其他姐妹的选择或内心 OS，只能依靠你自己的真实视域 + 之前公屏公布的结果做判断：\n"
                "- 若目前无法 100% 必然推出答案：选 action_id=\"STAY_SILENT\"，在 inner_os 写出你的真实心算推理，public_speech 写「（保持沉默）」；\n"
                "- 若你已经能 100% 严密推出答案：选 action_id=\"SUBMIT_FINAL_CODE\"，在 submitted_answer 填入最终答案，并在 public_speech 写出你的严密推理链！"
            )
            isolated_payload = self.assembler.build_agent_payload(
                agent_cfg=agent_cfg,
                session=self.session,
                trust_row=trust_row,
                journals=self.journals,
                extra_instruction=extra_instr,
                growth_profile=growth_profile,
                blind_interrogation=True,
                public_event_cutoff=cutoff,
            )
            self.session.canary_checks_passed += 1

            turn, health = self.gateway.generate_agent_turn(
                agent_cfg=agent_cfg,
                stage=self.stage,
                session=self.session,
                isolated_payload=isolated_payload,
                execution_mode=self.execution_mode,
                agy_bridge=self.agy_bridge,
                use_antigravity=self.use_antigravity,
                global_directive=self.models_cfg.studio_prompts.agent_global_directive,
                growth_profile=growth_profile,
            )
            if turn.fallback_tier == "AGY":
                self.session.agy_calls_count += 1

            # Normalize non-answer choices inside silent interrogation cleanly to STAY_SILENT
            if turn.action_id not in ("STAY_SILENT", "SUBMIT_FINAL_CODE"):
                turn.action_id = "STAY_SILENT"
            if turn.action_id == "STAY_SILENT":
                turn.public_speech = "（绝对禁言中 · 选择保持沉默）"

            st = self.session.agents[speaker_id]
            st.speech_count += 1
            st.health = health

            action_label, action_fact, badges, trust_events = self.rule_engine.adjudicate_turn(
                self.session, speaker_id, turn
            )
            self.immediate_trust_events.extend(trust_events)

            ev = TraceEvent(
                event_id=f"ev_{uuid.uuid4().hex[:8]}",
                seq=self._next_seq(),
                act=act,
                round_index=self.session.current_round,
                speaker_type="agent",
                speaker_id=speaker_id,
                speaker_name=agent_cfg.name,
                avatar_color=agent_cfg.avatar_color,
                inner_os=turn.inner_os,
                public_speech=turn.public_speech,
                action_id=turn.action_id,
                action_label=action_label,
                visual_action=turn.visual_action or None,
                action_fact=action_fact,
                submitted_answer=turn.submitted_answer,
                cited_clue_ids=turn.cited_clue_ids,
                correction_target=turn.correction_target,
                badges=badges,
                fallback_tier=turn.fallback_tier,
                model_used=turn.model_used,
                api_error=turn.api_error,
            )
            if any(b.badge_type in (BadgeType.BLUNDER, BadgeType.ANSWER_WRONG) for b in badges):
                self.session.last_blunder_event_id = ev.event_id
            self.session.events.append(ev)

            round_results.append(
                {
                    "agent_id": speaker_id,
                    "name": agent_cfg.name,
                    "choice": "ANSWER" if turn.action_id == "SUBMIT_FINAL_CODE" else "SILENT",
                    "submitted_answer": turn.submitted_answer,
                    "verified": any(b.badge_type == BadgeType.ANSWER_VERIFIED for b in badges),
                    "wrong": any(b.badge_type == BadgeType.ANSWER_WRONG for b in badges),
                }
            )

        # Re-sync active clues AFTER the whole blind round completes (in case a wrong answer triggered reshuffle!)
        self._sync_active_clues()

        # Akasha dramatically unveils the Public Board Summary for this interrogation round
        reveal_text = self.showrunner.announce_interrogation_round_result(
            round_no=round_no,
            stage=self.stage,
            session=self.session,
            round_results=round_results,
        )
        if self.showrunner.last_used_agy:
            self.session.agy_calls_count += 1
        self.session.events.append(
            TraceEvent(
                event_id=f"ev_{uuid.uuid4().hex[:8]}",
                seq=self._next_seq(),
                act=act,
                round_index=self.session.current_round,
                speaker_type="showrunner",
                speaker_id=self.models_cfg.showrunner.id,
                speaker_name=self.models_cfg.showrunner.name,
                avatar_color=self.models_cfg.showrunner.avatar_color,
                public_speech=reveal_text,
                fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
                model_used=(self.agy_bridge.resolve_model("akasha") or "agy-default")
                if self.showrunner.last_used_agy
                else "local-akasha",
            )
        )

    def _execute_pact_exchange(self, act: int) -> None:
        dm_limit = self.session.private_dm_limit_per_agent
        if dm_limit <= 0:
            # Announce once that private DMs are forbidden in this stage
            if not any("禁绝一切加密私信" in (e.public_speech or "") for e in self.session.events):
                self.session.events.append(
                    TraceEvent(
                        event_id=f"ev_{uuid.uuid4().hex[:8]}",
                        seq=self._next_seq(),
                        act=act,
                        round_index=self.session.current_round,
                        speaker_type="showrunner",
                        speaker_id=self.models_cfg.showrunner.id,
                        speaker_name=self.models_cfg.showrunner.name,
                        avatar_color=self.models_cfg.showrunner.avatar_color,
                        public_speech="本局禁绝一切加密私信（限额 0 次），暗室大门紧闭——所有算计都只能留在明面终局直接摊牌。",
                        fallback_tier="SANDBOX",
                    )
                )
            return

        # Pair up two agents who haven't formed a pact together yet, STRICTLY enforcing per-agent DM quota!
        existing_pairs = {
            tuple(sorted((p.proposer_id, p.responder_id))) for p in self.session.pacts
        }
        spotlights = list(self.session.director_override.spotlight_agents)
        base_order = spotlights + [aid for aid in self.agent_ids if aid not in spotlights]
        # Prefer proposers who still have remaining DM quota and have sent fewer DMs so far
        eligible_proposers = [
            aid for aid in base_order if self.session.agents[aid].dm_sent_count < dm_limit
        ]
        eligible_proposers.sort(key=lambda aid: self.session.agents[aid].dm_sent_count)
        if not eligible_proposers:
            return

        proposer_id, responder_id = "", ""
        found = False
        for a in eligible_proposers:
            # Prefer responders who haven't been paired with `a` yet and have received fewer DMs
            responder_candidates = sorted(
                [b for b in base_order if b != a],
                key=lambda b: self.session.agents[b].dm_received_count,
            )
            for b in responder_candidates:
                pair_key = tuple(sorted((a, b)))
                if pair_key not in existing_pairs:
                    proposer_id, responder_id = a, b
                    found = True
                    break
            if found:
                break
        if not found:
            return

        # Consume proposer's strict DM quota
        self.session.agents[proposer_id].dm_sent_count += 1
        self.session.agents[responder_id].dm_received_count += 1

        p_cfg = self.agents_by_id[proposer_id]
        r_cfg = self.agents_by_id[responder_id]
        t_pr = self.relationships.trust_matrix.get(proposer_id, {}).get(responder_id, 0)
        t_rp = self.relationships.trust_matrix.get(responder_id, {}).get(proposer_id, 0)

        pact, pact_used_agy = self.gateway.generate_pact_exchange(
            proposer_cfg=p_cfg,
            responder_cfg=r_cfg,
            stage=self.stage,
            session=self.session,
            trust_p_to_r=t_pr,
            trust_r_to_p=t_rp,
            agy_bridge=self.agy_bridge,
            use_antigravity=self.use_antigravity and self.execution_mode == "sandbox",
        )
        if pact_used_agy:
            self.session.agy_calls_count += 1
        self.session.pacts.append(pact)

        p_used = self.session.agents[proposer_id].dm_sent_count
        self.session.events.append(
            TraceEvent(
                event_id=f"ev_{uuid.uuid4().hex[:8]}",
                seq=self._next_seq(),
                act=act,
                round_index=self.session.current_round,
                speaker_type="pact",
                speaker_id=proposer_id,
                speaker_name=f"{p_cfg.name} ⇄ {r_cfg.name}",
                avatar_color="#8b5cf6",
                inner_os=f"【暗室密谋 · 私信额度 {p_used}/{dm_limit}】{p_cfg.name} 消耗 1 次私信机会，向 {r_cfg.name} 抛出 {pact.pact_type.value} 契约。",
                public_speech=f"{p_cfg.name}：「{pact.proposal_text}」\n{r_cfg.name}：「{pact.response_text}」",
                pact_id=pact.pact_id,
                pact_snapshot=pact,
                private_participants=[proposer_id, responder_id],
                fallback_tier="AGY" if pact_used_agy else "SANDBOX",
            )
        )

    def _execute_settlement(self, act: int) -> None:
        # Ensure all 8 agents have a deterministic final vote recorded for Act 5 pact verification
        for aid in self.agent_ids:
            if aid not in self.session.votes:
                cfg = self.agents_by_id[aid]
                trust_row = self.relationships.trust_matrix.get(aid, {})
                peers = [p for p in self.agent_ids if p != aid]
                rival_id = min(peers, key=lambda p: (trust_row.get(p, 0), p))
                self.session.votes[aid] = self.gateway._pick_vote_target(aid, cfg, self.session, rival_id)

        report, new_season, new_rel = self.rule_engine.settle_episode(
            session=self.session,
            season_state=self.season_state,
            relationships=self.relationships,
            immediate_trust_events=self.immediate_trust_events,
        )
        self.session.settlement = report
        self.season_state = new_season
        self.relationships = new_rel

        # Update pact snapshots embedded in Act 4 events so UI reflects final HONORED / BETRAYED badge
        pact_by_id = {p.pact_id: p for p in report.pact_verdicts}
        for ev in self.session.events:
            if ev.pact_id and ev.pact_id in pact_by_id:
                ev.pact_snapshot = copy.deepcopy(pact_by_id[ev.pact_id])

        # Record Real Judge pact verdict summary event
        pact_badges: List[EventBadge] = []
        for p in report.pact_verdicts:
            if p.status == PactStatus.HONORED:
                pact_badges.append(
                    EventBadge(
                        badge_type=BadgeType.PACT_HONORED,
                        label="🤝 契约履约",
                        detail=p.verdict_reason or f"{p.pact_id} 如约履行",
                    )
                )
            elif p.status == PactStatus.BETRAYED:
                pact_badges.append(
                    EventBadge(
                        badge_type=BadgeType.PACT_BETRAYED,
                        label="🔪 契约背刺",
                        detail=p.verdict_reason or f"{p.pact_id} 遭到背叛",
                    )
                )

        # Showrunner reads the immutable settlement report
        closing_text = self.showrunner.announce_settlement(report)
        if self.showrunner.last_used_agy:
            self.session.agy_calls_count += 1
        self.session.events.append(
            TraceEvent(
                event_id=f"ev_{uuid.uuid4().hex[:8]}",
                seq=self._next_seq(),
                act=act,
                round_index=self.session.current_round,
                speaker_type="showrunner",
                speaker_id=self.models_cfg.showrunner.id,
                speaker_name=self.models_cfg.showrunner.name,
                avatar_color=self.models_cfg.showrunner.avatar_color,
                public_speech=closing_text,
                badges=pact_badges,
                fallback_tier="AGY" if self.showrunner.last_used_agy else "SANDBOX",
            )
        )

        # Generate post-episode de-propped journals & evolve character growth profiles ONLY for participating agents
        raw_journals, journals_used_agy = self.gateway.generate_post_episode_journals(
            agents_cfg=self.active_agents_cfg,
            stage=self.stage,
            session=self.session,
            trust_matrix=new_rel.trust_matrix,
            agy_bridge=self.agy_bridge,
            use_antigravity=self.use_antigravity,
            growth_state=self.character_growth,
        )
        if journals_used_agy:
            self.session.agy_calls_count += 1

        self.character_growth = evolve_growth_after_episode(
            current_state=self.character_growth,
            agents_cfg=self.active_agents_cfg,
            stage=self.stage,
            session=self.session,
            report=report,
            llm_growth_notes=self.gateway.last_llm_growth_notes,
        )

        if self.persist_outputs:
            self.memory_store.save_season_state(new_season)
            self.memory_store.save_relationships(new_rel)
            self.memory_store.save_character_growth(self.character_growth)
            sanitized_journals = self.memory_store.append_journals(raw_journals, self.stage)
            self.memory_store.archive_episode_snapshot(self.stage.episode_number)
            self.session.journals_generated = sanitized_journals
            self._write_all_artifacts()
        else:
            self.session.journals_generated = raw_journals

        self.session.is_finished = True
        self.session.is_running = False
        self.session.is_paused = True

    def _episode_output_dir(self) -> Path:
        ensure_directories()
        out_dir = OUTPUTS_DIR / f"ep{self.stage.episode_number:02d}"
        out_dir.mkdir(parents=True, exist_ok=True)
        return out_dir

    def _write_trace_artifact(self) -> Path:
        out_dir = self._episode_output_dir()
        trace_path = out_dir / "episode_trace.json"
        payload = {
            "episode_number": self.stage.episode_number,
            "stage_id": self.stage.stage_id,
            "stage_title": self.stage.title,
            "stage_mode": self.stage.stage_mode.value,
            "session_id": self.session.session_id,
            "active_branch": self.session.active_branch,
            "canary_checks_passed": self.session.canary_checks_passed,
            "spotlight_agents": self.session.director_override.spotlight_agents,
            "director_notes_history": [
                n.model_dump(mode="json") for n in self.session.director_override.history_notes
            ],
            "director_bookmarks": [b.model_dump(mode="json") for b in self.session.bookmarks],
            "pacts": [p.model_dump(mode="json") for p in self.session.pacts],
            "events": [e.model_dump(mode="json") for e in self.session.events],
        }
        trace_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return trace_path

    def _write_all_artifacts(self) -> None:
        out_dir = self._episode_output_dir()
        self._write_trace_artifact()
        if self.session.settlement:
            rep_path = out_dir / "settlement_report.json"
            rep_path.write_text(
                json.dumps(self.session.settlement.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        self.session.output_dir = str(out_dir)

    def to_persisted_dict(self) -> Dict[str, Any]:
        """Serializes full resumable runtime state for automatic disk persistence."""
        return {
            "version": 1,
            "updated_at": utc_now_iso(),
            "stage": self.stage.model_dump(mode="json"),
            "session": self.session.model_dump(mode="json"),
            "step_plan_index": self.step_plan_index,
            "seed": self.seed,
            "execution_mode": self.execution_mode,
            "use_antigravity": self.use_antigravity,
            "persist_outputs": self.persist_outputs,
            "immediate_trust_events": [t.model_dump(mode="json") for t in self.immediate_trust_events],
            "snapshots": [
                {
                    "meta": snap.meta.model_dump(mode="json"),
                    "session": snap.session.model_dump(mode="json"),
                    "immediate_trust": [t.model_dump(mode="json") for t in snap.immediate_trust],
                    "step_plan_index": snap.step_plan_index,
                }
                for snap in self.snapshots.values()
            ],
        }

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session.session_id,
            "stage_id": self.session.stage_id,
            "stage_title": self.session.stage_title,
            "stage_mode": self.session.stage_mode.value,
            "episode_number": self.session.episode_number,
            "current_act": self.session.current_act,
            "event_count": len(self.session.events),
            "is_finished": self.session.is_finished,
            "active_branch": self.session.active_branch,
            "execution_mode": self.session.execution_mode,
            "agent_count": len(self.session.agents),
            "updated_at": utc_now_iso(),
        }

    @classmethod
    def from_persisted_dict(
        cls,
        data: Dict[str, Any],
        models_cfg: ModelsConfig,
        economy: EconomyConfig,
        memory_store: MemoryStore,
        agy_bridge: Optional[AntigravityBridge] = None,
    ) -> "EpisodeController":
        stage = StageConfig.model_validate(data["stage"])
        restored_session = EpisodeSessionState.model_validate(data["session"])
        ctrl = cls(
            stage=stage,
            models_cfg=models_cfg,
            economy=economy,
            memory_store=memory_store,
            execution_mode=str(data.get("execution_mode") or "sandbox"),
            use_antigravity=bool(data.get("use_antigravity", True)),
            agy_bridge=agy_bridge,
            seed=int(data.get("seed", 42)),
            spotlight_agents=list(restored_session.director_override.spotlight_agents),
            persist_outputs=bool(data.get("persist_outputs", True)),
        )
        ctrl.session = restored_session
        ctrl.step_plan_index = int(data.get("step_plan_index", 0))
        ctrl.immediate_trust_events = [
            TrustChangeRecord.model_validate(t) for t in (data.get("immediate_trust_events") or [])
        ]
        # Keep active_agents_cfg aligned with the session's actual participating cast
        session_aids = [aid for aid in restored_session.agents.keys() if aid in ctrl.agents_by_id]
        if session_aids:
            ctrl.agent_ids = session_aids
            ctrl.active_agents_cfg = [ctrl.agents_by_id[aid] for aid in session_aids]

        ctrl.snapshots = {}
        for s_item in data.get("snapshots") or []:
            meta = SnapshotMeta.model_validate(s_item["meta"])
            snap_session = EpisodeSessionState.model_validate(s_item["session"])
            snap_trust = [
                TrustChangeRecord.model_validate(t) for t in (s_item.get("immediate_trust") or [])
            ]
            ctrl.snapshots[meta.snapshot_id] = _InternalSnapshot(
                meta=meta,
                session=snap_session,
                immediate_trust=snap_trust,
                step_plan_index=int(s_item.get("step_plan_index", 0)),
            )
        return ctrl
