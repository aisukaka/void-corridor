from __future__ import annotations

import copy
import json
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    AgentConfig,
    CharacterGrowthProfile,
    ClueDefinition,
    EpisodeSessionState,
    EpisodicJournalEntry,
    PhaseStepSpec,
    StageConfig,
)


def is_clue_visible(clue: ClueDefinition, session: EpisodeSessionState) -> bool:
    """Checks v2 act-gating and round/reshuffle visibility conditions for a clue."""
    if clue.reveal_act > session.current_act:
        return False
    if clue.visible_on_mistake_count is not None and clue.visible_on_mistake_count != session.mistakes_used:
        return False
    return True


class CanaryLeakageError(RuntimeError):
    """Raised when a physical context isolation check detects foreign private data."""


def collect_all_canaries(
    stage: StageConfig,
    session: Optional[EpisodeSessionState] = None,
) -> Dict[str, List[Tuple[str, str]]]:
    """
    Returns mapping: owner_agent_id -> list of (token, description).
    Includes initial private clues, dynamically discovered private clues,
    undiscovered action_private clues (owned by '__UNDISCOVERED__'), and secret mission markers.
    """
    canaries: Dict[str, List[Tuple[str, str]]] = {}

    # Track live runtime ownership (handles dynamically discovered action_private clues)
    runtime_clue_owners: Dict[str, str] = {}
    if session is not None:
        for aid, st in session.agents.items():
            for c in st.private_clues:
                runtime_clue_owners[c.clue_id] = aid

    for cid, clue in stage.clue_registry.items():
        if clue.acquisition == "action_public":
            continue  # Publicly broadcast clues are intentionally visible to everyone once discovered
        if session is not None and not is_clue_visible(clue, session):
            # Future-Act or other-Round clues are strictly sealed even from their nominal owner!
            owner_key = "__LOCKED__"
        else:
            owner_key = runtime_clue_owners.get(cid) or clue.owner or "__UNDISCOVERED__"
        owner_tag = (clue.owner or "DYNAMIC").upper()
        token = clue.canary_token or f"CNRY-{stage.stage_id[:8].upper()}-{owner_tag}-{cid}"
        canaries.setdefault(owner_key, []).append((token, f"clue:{cid}"))
        if len(clue.content.strip()) >= 12:
            canaries.setdefault(owner_key, []).append(
                (f"PRIVATE_CLUE_SECRET::{cid}::{token}", f"clue_secret:{cid}")
            )
    for owner, mission in stage.secret_missions.items():
        m_token = f"CNRY-MISSION-{stage.stage_id[:8].upper()}-{owner.upper()}"
        canaries.setdefault(owner, []).append((m_token, f"secret_mission:{owner}"))
    return canaries


def assert_no_canary_leakage(
    target_agent_id: str,
    payload: Dict[str, Any],
    all_canaries: Dict[str, List[Tuple[str, str]]],
) -> bool:
    """
    Physical isolation gateway assertion.
    Guarantees the serialized LLM payload for `target_agent_id` contains ZERO
    canary tokens belonging to any of the other 7 agents.
    """
    serialized = json.dumps(payload, ensure_ascii=False)
    for owner_id, tokens in all_canaries.items():
        if owner_id == target_agent_id:
            continue
        for token, desc in tokens:
            if token and token in serialized:
                raise CanaryLeakageError(
                    f"[PHYSICAL ISOLATION BREACH] Target '{target_agent_id}' payload leaked "
                    f"canary '{token}' ({desc}) owned by '{owner_id}'!"
                )
    return True


class ContextAssembler:
    """
    Assembles strictly isolated context for a single agent:
      public_board
      + own_private_clues
      + own_secret_mission
      + own_private_chats
      + own_inner_os
      + own_long_term_memory
    """

    def __init__(self, stage: StageConfig):
        self.stage = stage
        self.all_canaries = collect_all_canaries(stage)

    def build_agent_payload(
        self,
        agent_cfg: AgentConfig,
        session: EpisodeSessionState,
        trust_row: Dict[str, int],
        journals: List[EpisodicJournalEntry],
        extra_instruction: str = "",
        growth_profile: Optional[CharacterGrowthProfile] = None,
        blind_interrogation: bool = False,
        public_event_cutoff: Optional[int] = None,
        custom_phase: Optional[PhaseStepSpec] = None,
    ) -> Dict[str, Any]:
        agent_id = agent_cfg.id
        status = session.agents[agent_id]

        # 1. Public board (strictly strip inner_os of ALL other agents and foreign private pacts)
        # During a blind interrogation round, also hide unrevealed choices made after `public_event_cutoff`!
        public_events: List[Dict[str, Any]] = []
        own_private_chats: List[Dict[str, Any]] = []
        own_inner_history: List[str] = []

        events_slice = (
            session.events[:public_event_cutoff]
            if public_event_cutoff is not None
            else session.events
        )
        for ev in events_slice:
            if ev.speaker_type == "pact":
                if agent_id in ev.private_participants:
                    own_private_chats.append(
                        {
                            "seq": ev.seq,
                            "act": ev.act,
                            "speaker": ev.speaker_name,
                            "speech": ev.public_speech,
                            "pact": ev.pact_snapshot.model_dump(mode="json") if ev.pact_snapshot else None,
                        }
                    )
                continue

            if ev.speaker_id == agent_id and ev.inner_os:
                own_inner_history.append(f"[Act {ev.act}/R{ev.round_index}] {ev.inner_os}")

            public_events.append(
                {
                    "seq": ev.seq,
                    "act": ev.act,
                    "speaker_id": ev.speaker_id,
                    "speaker_name": ev.speaker_name,
                    "public_speech": ev.public_speech,
                    "action_id": ev.action_id,
                    "action_label": ev.action_label,
                    "visual_action": ev.visual_action,
                    "action_fact": ev.action_fact,
                    "cited_clue_ids": ev.cited_clue_ids,
                    # Filter out technical HALLUCINATION_BLOCKED meta-badges so actors stay 100% in-character!
                    "badges": [
                        b.badge_type.value
                        for b in ev.badges
                        if b.badge_type.value != "HALLUCINATION_BLOCKED"
                    ],
                }
            )

        # 2. Own private clues (tagged with own canary token; strictly filtered by Act & Round visibility)
        # If `custom_state.private_views` holds an active round view for THIS agent, prioritize it and
        # hide stale earlier-round `r1_view_*` / `r2_view_*` clues so the actor never mixes up seats!
        cur_round_val = session.custom_state.get("current_round")
        priv_views_raw = session.custom_state.get("private_views")
        own_live_view = (
            str(priv_views_raw.get(agent_id)).strip()
            if isinstance(priv_views_raw, dict) and priv_views_raw.get(agent_id)
            else ""
        )
        own_clues: List[Dict[str, Any]] = []
        if own_live_view:
            r_tag = f"第{cur_round_val}轮" if cur_round_val else "当前轮"
            own_clues.append(
                {
                    "clue_id": f"active_round_{cur_round_val or 'now'}_view",
                    "title": f"【{r_tag}·当前生效视野】",
                    "content": own_live_view,
                    "canary_token": f"CNRY-LIVEVIEW-{agent_id.upper()}-R{cur_round_val or 0}",
                }
            )
        for c in status.private_clues:
            if not is_clue_visible(c, session):
                continue
            # When live round view is active (e.g. Round 2/3), suppress stale earlier-round seat views
            if own_live_view and cur_round_val is not None:
                cid_low = c.clue_id.lower()
                if cid_low.startswith(("r1_", "r2_", "r3_", "r4_", "r5_")) and not cid_low.startswith(f"r{cur_round_val}_"):
                    continue
                if "视野" in c.title and f"第{cur_round_val}轮" not in c.title:
                    continue
                if c.content.strip() == own_live_view:
                    continue  # Avoid duplicating the exact same view text
            own_clues.append(
                {
                    "clue_id": c.clue_id,
                    "title": c.title,
                    "content": c.content,
                    "canary_token": c.canary_token,
                }
            )

        # Sanitize custom_state: NEVER leak foreign agents' private_views / private_hands / private_info!
        _PRIVATE_STATE_KEYS = ("private_views", "private_hands", "private_info")
        safe_custom_state: Dict[str, Any] = {}
        for k, v in (session.custom_state or {}).items():
            if k in _PRIVATE_STATE_KEYS:
                continue
            safe_custom_state[k] = v

        # 3. Own secret mission (tagged with own mission canary)
        mission_canary = f"CNRY-MISSION-{self.stage.stage_id[:8].upper()}-{agent_id.upper()}"
        own_secret_mission = {
            "text": status.secret_mission,
            "canary_token": mission_canary,
        }

        # 4. Legal actions enum
        dm_limit = session.private_dm_limit_per_agent
        dm_remaining = max(0, dm_limit - status.dm_sent_count)
        locked_actions_hint: List[Dict[str, str]] = []

        if blind_interrogation:
            # Custom blind submission phase OR classic silent_interrogation!
            sub_mode = custom_phase.submission_mode if custom_phase else "silent_or_answer"
            if sub_mode == "numeric_bid":
                lo = custom_phase.min_value if custom_phase else 0
                hi = custom_phase.max_value if custom_phase else 100
                legal_actions = [
                    {
                        "action_id": "SUBMIT_NUMBER",
                        "action_type": "submit",
                        "label": f"暗箱提交数字/出价（范围 {lo}~{hi}，填入 submitted_number 字段）",
                        "prop_appearance": f"所有姐妹同步盲交，本轮结束由真实裁判统一算分揭晓！请在 submitted_number 填一个 {lo}~{hi} 之间的数字。",
                        "repeatable": True,
                        "status": "本轮必选",
                    }
                ]
            elif sub_mode == "choice":
                opts = (custom_phase.choices if custom_phase and custom_phase.choices else ["合作", "背叛"])
                legal_actions = [
                    {
                        "action_id": "SUBMIT_CHOICE",
                        "action_type": "submit",
                        "label": f"暗箱秘密二选一/多选一（从 {opts} 中选 1 项填入 submitted_choice）",
                        "prop_appearance": f"所有姐妹同步秘密选择，互不可见！请将你选的精确项填入 submitted_choice（可选：{', '.join(opts)}）。",
                        "repeatable": True,
                        "status": "本轮必选",
                    }
                ]
            elif sub_mode == "vote_player":
                alive_peers = [
                    f"{st.agent_id}({st.name})"
                    for st in session.agents.values()
                    if st.agent_id != agent_id and st.agent_id not in session.eliminated_agents
                ]
                legal_actions = [
                    {
                        "action_id": "CAST_SECRET_VOTE",
                        "action_type": "submit",
                        "label": f"秘密投票给一位姐妹（在 vote_target 填入对方 agent_id：{', '.join(alive_peers)}）",
                        "prop_appearance": "所有姐妹同步暗投，本轮结束由阿卡夏统一唱票揭晓！",
                        "repeatable": True,
                        "status": "本轮必选",
                    }
                ]
            elif sub_mode == "free_strategy":
                legal_actions = [
                    {
                        "action_id": "SUBMIT_STRATEGY",
                        "action_type": "submit",
                        "label": "提交你的本轮秘密策略/方案（填入 submitted_answer）",
                        "prop_appearance": "自由写下你的高智商博弈决策或分配方案，本轮结束统一公屏揭晓。",
                        "repeatable": True,
                        "status": "本轮必选",
                    }
                ]
            else:
                # Default silent_or_answer
                legal_actions = [
                    {
                        "action_id": "STAY_SILENT",
                        "action_type": "logic_step",
                        "label": "保持沉默（暂不作答，以内心OS写下你的真实推演与沉默理由）",
                        "prop_appearance": "在绝对禁言问询中选择沉默：你的内心 OS 绝对保密、其他姐妹完全听不到，但公屏会在本轮结束后公示你选择了「沉默」。",
                        "repeatable": True,
                        "status": "本轮可选",
                    },
                    {
                        "action_id": "SUBMIT_FINAL_CODE",
                        "action_type": "submit",
                        "label": "正式作答（在 submitted_answer 填入最终答案，在 public_speech 写出你的严密推理链）",
                        "prop_appearance": "只有当你能够 100% 必然推出答案时才建议选择！答对直接高光破局；答错或瞎猜会立刻扣除容错并触发重洗！",
                        "repeatable": True,
                        "status": "本轮可选（需填 submitted_answer）",
                    },
                ]
        else:
            legal_actions = [
                {
                    "action_id": "OBSERVE_AND_DISCUSS",
                    "label": "自由发言 / 盘逻辑 / 互呛试探",
                    "prop_appearance": "直接用自然口语和姐妹们交流、盘逻辑、试探或互相吐槽。",
                    "status": "随时可用",
                },
                {
                    "action_id": "ASK_HOST",
                    "label": "向主持【阿卡夏】发问确认规则细节",
                    "prop_appearance": "直白向阿卡夏抛出你的规则疑问（填写 host_question 字段）；如果问到点子上，可能套出关键隐藏机制！",
                    "status": f"随时可用（本局暗藏 {len(self.stage.hidden_rules)} 条隐藏机制）" if self.stage.hidden_rules else "随时可用",
                },
            ]
            if self.stage.hidden_rules:
                legal_actions.append(
                    {
                        "action_id": "DEDUCE_HIDDEN_RULE",
                        "label": "自主推演本局隐藏机制",
                        "prop_appearance": "结合明面规则与对手表现，在 rule_deduction 中写下你拆穿的深层规则。",
                        "status": "随时可用",
                    }
                )
            if dm_remaining > 0 and session.current_act in (2, 3, 4):
                legal_actions.append(
                    {
                        "action_id": "SEND_PRIVATE_DM",
                        "label": f"向指定姐妹发加密私信（消耗 1 次额度，剩余 {dm_remaining}/{dm_limit} 次）",
                        "prop_appearance": "填写 dm_target（对方 agent_id）与 dm_content（密谈内容），仅你们二人可见。",
                        "status": f"剩余 {dm_remaining}/{dm_limit} 次",
                    }
                )
            for aid, adef in self.stage.valid_actions_map.items():
                # v2 Act / Actor / Milestone / Repeatable gatekeeping
                if adef.allowed_acts and session.current_act not in adef.allowed_acts:
                    locked_actions_hint.append(
                        {
                            "action_id": aid,
                            "label": adef.label,
                            "reason": f"仅限第 {'/'.join(str(a) for a in adef.allowed_acts)} 幕开放（当前第 {session.current_act} 幕）",
                        }
                    )
                    continue
                if adef.allowed_actors and agent_id not in adef.allowed_actors:
                    locked_actions_hint.append(
                        {
                            "action_id": aid,
                            "label": adef.label,
                            "reason": "仅限指定角色可执行",
                        }
                    )
                    continue
                missing_ms = [m for m in adef.requires_milestones if m not in session.unlocked_milestones]
                if missing_ms:
                    locked_actions_hint.append(
                        {
                            "action_id": aid,
                            "label": adef.label,
                            "reason": f"需先解锁前置里程碑：{', '.join(missing_ms)}",
                        }
                    )
                    continue
                if not adef.repeatable and aid in session.explored_actions:
                    locked_actions_hint.append(
                        {
                            "action_id": aid,
                            "label": adef.label,
                            "reason": "一次性动作，此前已被执行过",
                        }
                    )
                    continue

                rec = session.prop_states.get(aid)
                appearance = adef.prop_appearance or "现场可用操作。"
                if (aid == "SUBMIT_FINAL_CODE" or adef.action_type == "submit") and self.stage.standard_answer.require_answer_match:
                    appearance += " 【重要：执行本动作必须在 submitted_answer 字段填入你的最终答案文本，真实裁判将直接核验对错！】"
                legal_actions.append(
                    {
                        "action_id": aid,
                        "action_type": adef.action_type,
                        "label": adef.label,
                        "prop_appearance": appearance,
                        "repeatable": adef.repeatable,
                        "status": (
                            f"已由{rec.actor_name}执行：{rec.result_fact[:36]}"
                            if rec
                            else "待执行"
                        ),
                    }
                )

        # 4b. Hidden rules visible to THIS agent (publicly shared OR privately discovered by THIS agent ONLY)
        hidden_by_id = {hr.rule_id: hr for hr in self.stage.hidden_rules}
        public_rules_revealed = [
            {
                "rule_id": rid,
                "title": hidden_by_id[rid].title,
                "truth_content": hidden_by_id[rid].truth_content,
            }
            for rid in session.public_discovered_rules
            if rid in hidden_by_id
        ]
        own_discovered_rules = [
            {
                "rule_id": rid,
                "title": hidden_by_id[rid].title,
                "truth_content": hidden_by_id[rid].truth_content,
                "strategic_value": hidden_by_id[rid].strategic_value,
                "already_public": rid in session.public_discovered_rules,
                "tip": (
                    "已公之于众"
                    if rid in session.public_discovered_rules
                    else "【仅你私密掌握！】你可选择本轮在 share_rule_id 填入该 rule_id 公开共享博取信任，也可填 null 继续藏私留作底牌！"
                ),
            }
            for rid in status.discovered_hidden_rules
            if rid in hidden_by_id
        ]

        # 4c. Real-game variety guidance (authentic IQ & banter, zero fake-acting!)
        if custom_phase and custom_phase.phase_prompt:
            act_immersion_guidance = (
                f"【当前自定义阶段：{custom_phase.title}】{custom_phase.phase_prompt}"
                + (
                    "（本轮为绝对暗箱同步提交，其他姐妹听不见你的内心 OS，本轮结束统一开牌结算！）"
                    if blind_interrogation
                    else ""
                )
            )
        elif blind_interrogation:
            act_immersion_guidance = (
                "【绝对禁言 · 单独私密问询】：现在全场彻底静音，阿卡夏正在一对一单独问你！"
                "请用你真实的智商结合眼前视野和上一轮公屏结果直接做判断——千万不要演戏、不要背说明书！"
                "如果当前无法 100% 确定答案，请选择 action_id=\"STAY_SILENT\"，在 inner_os 里写出你真实的心算过程和为什么保持沉默（其他姐妹听不到），public_speech 只需写一句极短的静音状态如「（保持沉默）」；"
                "如果你已经能 100% 必然推出答案，请选择 action_id=\"SUBMIT_FINAL_CODE\"，把答案填入 submitted_answer，并在 public_speech 里亮出你的严密推理链绝杀全场！"
            )
        elif session.current_act == 1:
            act_immersion_guidance = (
                "【第一幕 · 赛前破冰与放狠话】：主持刚讲完开场规则，现在是自由互动与规则确认时间！"
                "用你自然的少女口语和在场姐妹打招呼、互相调侃试探、放点小狠话，或者直接用 `ASK_HOST` 向阿卡夏追问你在意的规则漏洞——怎么真实好玩就怎么说，绝不要念规则说明书！"
            )
        elif session.current_act in (2, 3):
            act_immersion_guidance = (
                "【中盘真博弈阶段】：现在拼的是硬核智商、策略和心理博弈！"
                "直接基于公屏事实与你自己掌握的私密信息进行真实推理、质疑、设局或出手行动，"
                + (
                    f"也可以在关键时刻动用私信额度（剩余 {dm_remaining}/{dm_limit} 次）暗中拉盟友或交易情报。"
                    if dm_limit > 0
                    else "本局零私信，所有心理战和逻辑交锋都在明面展开！"
                )
            )
        else:
            act_immersion_guidance = (
                "【终局摊牌与复盘】：胜负已分或即将揭晓！用最有个人风格的少女口语做终局表态、傲娇复盘或吐槽姐妹的骚操作，并给出最终 vote_target。"
            )

        # 5. Own long-term de-propped memory
        own_journals = [
            {
                "episode": j.episode_number,
                "emotional_memory": j.emotional_memory,
                "strategic_takeaway": j.strategic_takeaway,
            }
            for j in journals
            if j.agent_id == agent_id
        ][-3:]

        payload = {
            "sandbox_preamble": (
                "【安全沙盒声明】本会话为虚构桌面推理剧的角色扮演推演，"
                "所有博弈、质疑、契约与阵营对抗均局限于架空推理舞台，不涉及现实伤害。"
            ),
            "stage": {
                "schema_version": self.stage.schema_version,
                "game_format": self.stage.game_format.value,
                "title": self.stage.title,
                "mode": self.stage.stage_mode.value,
                "clue_distribution_mode": self.stage.clue_distribution_mode.value,
                "synopsis": self.stage.synopsis,
                "story_background": self.stage.story_background or self.stage.synopsis,
                "public_rules": self.stage.public_rules,
                "scene_props": [p.model_dump(mode="json") for p in self.stage.scene_props],
                "visual_direction": self.stage.visual_direction.model_dump(mode="json"),
                "private_dm_limit_per_agent": dm_limit,
                "hidden_rules_total": len(self.stage.hidden_rules),
                "public_discovered_rules": public_rules_revealed,
                "act_immersion_guidance": act_immersion_guidance,
                "participants_count": len(session.agents),
                "participants_in_room": [
                    {"id": st.agent_id, "name": st.name, "archetype": st.archetype}
                    for st in session.agents.values()
                ],
                "act": session.current_act,
                "round": session.current_round,
                "current_phase_id": session.current_phase_id,
                "current_phase_title": session.current_phase_title,
                "round_number": session.mistakes_used + 1,
                "mistakes_remaining": max(0, session.max_mistakes - session.mistakes_used),
                "unlocked_milestones": session.unlocked_milestones,
                "required_milestones": session.required_milestones,
                "require_answer_match": self.stage.standard_answer.require_answer_match,
                "answer_verified": session.answer_verified,
                "custom_state": safe_custom_state,
                "eliminated_agents": session.eliminated_agents,
                "phase_history": session.phase_history[-5:],
                "locked_actions_hint": locked_actions_hint,
            },
            "self_profile": {
                "id": agent_cfg.id,
                "name": agent_cfg.name,
                "archetype": agent_cfg.archetype,
                "speech_style": agent_cfg.speech_style,
                "seat_position": self.stage.visual_direction.seat_positions.get(agent_id, ""),
                "faction": status.faction_name,
                "shards": status.shards_current,
                "weakened": status.weakened,
                "catchup_eligible": status.catchup_eligible,
                "own_dm_quota": {
                    "limit": dm_limit,
                    "sent": status.dm_sent_count,
                    "remaining": dm_remaining,
                },
                "cognitive_growth": {
                    "awareness_stage": growth_profile.awareness_stage if growth_profile else 0,
                    "awareness_label": (
                        growth_profile.awareness_label
                        if growth_profile
                        else "Lv.0 初入迷雾 · 零背景认知"
                    ),
                    "episodes_experienced": growth_profile.episodes_experienced if growth_profile else 0,
                    "known_world_facts": growth_profile.known_world_facts if growth_profile else [],
                    "evolved_traits": growth_profile.evolved_traits if growth_profile else [],
                    "persona_evolution_summary": (
                        growth_profile.persona_evolution_summary if growth_profile else ""
                    ),
                },
            },
            "own_private_clues": own_clues,
            "own_discovered_hidden_rules": own_discovered_rules,
            "own_secret_mission": own_secret_mission,
            "own_private_chats": own_private_chats[-8:],
            "own_inner_os_history": own_inner_history[-6:],
            "own_trust_scores": trust_row,
            "own_long_term_memory": own_journals,
            "public_board": public_events[-14:],
            "legal_actions": legal_actions,
            "extra_instruction": extra_instruction,
        }

        # Physical isolation gateway assertion BEFORE returning payload (includes dynamic clues!)
        live_canaries = collect_all_canaries(self.stage, session)
        assert_no_canary_leakage(agent_id, payload, live_canaries)
        return payload


def filter_session_for_perspective(
    session: EpisodeSessionState,
    perspective_agent_id: Optional[str],
) -> EpisodeSessionState:
    """
    Director UI 'God View ⇄ Single Agent View' filter.
    If `perspective_agent_id` is None or 'god', returns full state.
    Otherwise hides all other 7 agents' inner_os, private clues, secret missions,
    and private Act 4 chats/pacts that the selected agent did not participate in.
    """
    if not perspective_agent_id or perspective_agent_id == "god":
        return session

    view = copy.deepcopy(session)

    # Mask other agents' private cards, privately discovered hidden rules, and custom_state private_views
    for pk in ("private_views", "private_hands", "private_info"):
        if isinstance(view.custom_state.get(pk), dict):
            view.custom_state[pk] = {
                k: v for k, v in view.custom_state[pk].items() if k == perspective_agent_id
            }
    public_rset = set(view.public_discovered_rules)
    for aid, st in view.agents.items():
        if aid != perspective_agent_id:
            st.private_clues = []
            st.discovered_hidden_rules = [rid for rid in st.discovered_hidden_rules if rid in public_rset]
            st.secret_mission = "【物理隔离已隐藏】"

    # Mask events
    filtered_events = []
    for ev in view.events:
        if ev.speaker_type == "pact":
            if perspective_agent_id not in ev.private_participants:
                continue
        if ev.speaker_id != perspective_agent_id:
            ev.inner_os = None
        filtered_events.append(ev)
    view.events = filtered_events

    # Mask pacts not involving perspective_agent_id
    view.pacts = [
        p
        for p in view.pacts
        if p.proposer_id == perspective_agent_id or p.responder_id == perspective_agent_id
    ]

    return view
