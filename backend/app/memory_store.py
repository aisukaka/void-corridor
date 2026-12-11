from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config_loader import MEMORY_DIR, ensure_directories
from .models import (
    CharacterGrowthProfile,
    CharacterGrowthState,
    EpisodicJournalEntry,
    RelationshipState,
    SeasonState,
    StageConfig,
)


class MemorySanitizer:
    """
    跨期记忆代码脱敏过滤器：
    扫描并清除文本中混入的当期关卡名、道具专有名词、线索标题、密码/编号等，
    确保写入 episodic_journals.jsonl 的长期记忆 100% 纯净聚焦于人际情绪与博弈策略。
    """

    CODE_PATTERN = re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b")
    CLUE_ID_PATTERN = re.compile(r"\bCLUE_[A-Z0-9_]+\b")
    CNRY_PATTERN = re.compile(r"\bCNRY-[A-Z0-9-]+\b")

    def __init__(self, stage: StageConfig):
        terms: List[str] = []
        terms.extend(stage.forbidden_prop_terms)
        if stage.standard_answer.code:
            terms.append(stage.standard_answer.code)
        if stage.title:
            terms.append(stage.title)
            # Also extract part after colon if present
            if "：" in stage.title:
                terms.append(stage.title.split("：", 1)[1].strip())
        for clue in stage.clue_registry.values():
            if clue.title:
                terms.append(clue.title)
        # Sort longest first to avoid partial substring collisions
        self.forbidden_terms = sorted(
            {t.strip() for t in terms if t and len(t.strip()) >= 2},
            key=len,
            reverse=True,
        )

    def sanitize_text(self, text: str) -> Tuple[str, List[str]]:
        removed: List[str] = []
        cleaned = text

        for pat, replacement in (
            (self.CNRY_PATTERN, "[隔离密文]"),
            (self.CLUE_ID_PATTERN, "某条线索"),
            (self.CODE_PATTERN, "某组关键参数"),
        ):
            matches = pat.findall(cleaned)
            if matches:
                removed.extend(matches)
                cleaned = pat.sub(replacement, cleaned)

        for term in self.forbidden_terms:
            if term in cleaned:
                removed.append(term)
                cleaned = cleaned.replace(term, "那道机关")

        # Collapse accidental double replacements
        cleaned = cleaned.replace("那道机关的那道机关", "那道机关")
        return cleaned, list(dict.fromkeys(removed))


class MemoryStore:
    def __init__(self, base_dir: Path = MEMORY_DIR):
        self.base_dir = base_dir
        self.rel_path = base_dir / "relationships.json"
        self.journals_path = base_dir / "episodic_journals.jsonl"
        self.season_path = base_dir / "season_state.json"
        self.growth_path = base_dir / "character_growth.json"
        self.workbench_chats_path = base_dir / "workbench_chats.json"
        self.snapshots_dir = base_dir / "snapshots"
        self.sessions_dir = base_dir / "sessions"
        self.sessions_index_path = self.sessions_dir / "_index.json"
        ensure_directories()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def load_workbench_chat(self, stage_id: str) -> List[Dict[str, object]]:
        if not self.workbench_chats_path.exists():
            return []
        try:
            data = json.loads(self.workbench_chats_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                items = data.get(stage_id, [])
                return items if isinstance(items, list) else []
        except Exception:
            pass
        return []

    def save_workbench_chat(self, stage_id: str, messages: List[Dict[str, object]]) -> List[Dict[str, object]]:
        all_chats: Dict[str, List[Dict[str, object]]] = {}
        if self.workbench_chats_path.exists():
            try:
                loaded = json.loads(self.workbench_chats_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    all_chats = loaded
            except Exception:
                all_chats = {}
        # Keep most recent 60 messages per stage to keep disk footprint tidy
        all_chats[stage_id] = messages[-60:]
        self.workbench_chats_path.write_text(
            json.dumps(all_chats, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return all_chats[stage_id]

    def delete_workbench_chat(self, stage_id: str) -> None:
        if not self.workbench_chats_path.exists():
            return
        try:
            loaded = json.loads(self.workbench_chats_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and stage_id in loaded:
                loaded.pop(stage_id, None)
                self.workbench_chats_path.write_text(
                    json.dumps(loaded, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
        except Exception:
            pass

    # ---------- Control Room Session Auto-Save & History ----------

    def _safe_session_path(self, session_id: str) -> Path:
        clean = re.sub(r"[^A-Za-z0-9_-]", "_", session_id)
        return self.sessions_dir / f"{clean}.json"

    def _load_sessions_index(self) -> Dict[str, Any]:
        if not self.sessions_index_path.exists():
            return {"latest_session_id": None, "sessions": []}
        try:
            data = json.loads(self.sessions_index_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    "latest_session_id": data.get("latest_session_id"),
                    "sessions": data.get("sessions") if isinstance(data.get("sessions"), list) else [],
                }
        except Exception:
            pass
        return {"latest_session_id": None, "sessions": []}

    def save_session_record(
        self, session_id: str, payload: Dict[str, Any], summary: Dict[str, Any]
    ) -> None:
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        path = self._safe_session_path(session_id)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        idx = self._load_sessions_index()
        items = [s for s in idx["sessions"] if s.get("session_id") != session_id]
        items.insert(0, summary)
        # Keep most recent 40 recordings tidy on disk
        overflow = items[40:]
        items = items[:40]
        for old in overflow:
            old_sid = old.get("session_id")
            if old_sid:
                old_path = self._safe_session_path(str(old_sid))
                if old_path.exists():
                    try:
                        old_path.unlink()
                    except Exception:
                        pass

        self.sessions_index_path.write_text(
            json.dumps(
                {"latest_session_id": session_id, "sessions": items},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def load_session_record(self, session_id: str) -> Optional[Dict[str, Any]]:
        path = self._safe_session_path(session_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def list_saved_sessions(self) -> Tuple[Optional[str], List[Dict[str, Any]]]:
        idx = self._load_sessions_index()
        valid_items: List[Dict[str, Any]] = []
        for s in idx["sessions"]:
            sid = s.get("session_id")
            if sid and self._safe_session_path(str(sid)).exists():
                valid_items.append(s)
        latest = idx.get("latest_session_id")
        if latest and not self._safe_session_path(str(latest)).exists():
            latest = valid_items[0]["session_id"] if valid_items else None
        if not latest and valid_items:
            latest = valid_items[0]["session_id"]
        return latest, valid_items

    def delete_saved_session(self, session_id: str) -> Optional[str]:
        path = self._safe_session_path(session_id)
        if path.exists():
            path.unlink()
        idx = self._load_sessions_index()
        items = [s for s in idx["sessions"] if s.get("session_id") != session_id]
        new_latest = idx.get("latest_session_id")
        if new_latest == session_id:
            new_latest = items[0]["session_id"] if items else None
        self.sessions_index_path.write_text(
            json.dumps(
                {"latest_session_id": new_latest, "sessions": items},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return new_latest

    def load_relationships(self, agent_ids: List[str]) -> RelationshipState:
        if not self.rel_path.exists():
            matrix = {
                src: {dst: 0 for dst in agent_ids if dst != src}
                for src in agent_ids
            }
            state = RelationshipState(trust_matrix=matrix, last_updated_episode=0)
            self.save_relationships(state)
            return state
        data = json.loads(self.rel_path.read_text(encoding="utf-8"))
        state = RelationshipState.model_validate(data)
        # Ensure all 8 agents exist in matrix
        for src in agent_ids:
            state.trust_matrix.setdefault(src, {})
            for dst in agent_ids:
                if src != dst:
                    state.trust_matrix[src].setdefault(dst, 0)
        return state

    def save_relationships(self, state: RelationshipState) -> RelationshipState:
        self.rel_path.write_text(
            json.dumps(state.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return state

    def update_trust_pair(
        self, agent_ids: List[str], source_id: str, target_id: str, new_score: int
    ) -> RelationshipState:
        state = self.load_relationships(agent_ids)
        clamped = max(-100, min(100, int(new_score)))
        state.trust_matrix.setdefault(source_id, {})[target_id] = clamped
        return self.save_relationships(state)

    def load_season_state(self, agent_ids: List[str]) -> SeasonState:
        if not self.season_path.exists():
            state = SeasonState(
                episode_count=0,
                shards={aid: 0 for aid in agent_ids},
                consecutive_bottom_counts={aid: 0 for aid in agent_ids},
                weakened_agents=[],
                completed_stages=[],
                finale_unlocked=False,
            )
            self.save_season_state(state)
            return state
        data = json.loads(self.season_path.read_text(encoding="utf-8"))
        state = SeasonState.model_validate(data)
        for aid in agent_ids:
            state.shards.setdefault(aid, 0)
            state.consecutive_bottom_counts.setdefault(aid, 0)
        return state

    def save_season_state(self, state: SeasonState) -> SeasonState:
        self.season_path.write_text(
            json.dumps(state.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return state

    def load_journals(self) -> List[EpisodicJournalEntry]:
        if not self.journals_path.exists():
            return []
        entries: List[EpisodicJournalEntry] = []
        for line in self.journals_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            entries.append(EpisodicJournalEntry.model_validate(json.loads(line)))
        return entries

    def append_journals(
        self, entries: List[EpisodicJournalEntry], stage: StageConfig
    ) -> List[EpisodicJournalEntry]:
        sanitizer = MemorySanitizer(stage)
        sanitized_entries: List[EpisodicJournalEntry] = []
        with self.journals_path.open("a", encoding="utf-8") as f:
            for entry in entries:
                emo_clean, rem1 = sanitizer.sanitize_text(entry.emotional_memory)
                strat_clean, rem2 = sanitizer.sanitize_text(entry.strategic_takeaway)
                clean_entry = EpisodicJournalEntry(
                    episode_number=entry.episode_number,
                    agent_id=entry.agent_id,
                    agent_name=entry.agent_name,
                    emotional_memory=emo_clean,
                    strategic_takeaway=strat_clean,
                    sanitized_terms_removed=list(dict.fromkeys(rem1 + rem2)),
                )
                f.write(json.dumps(clean_entry.model_dump(mode="json"), ensure_ascii=False) + "\n")
                sanitized_entries.append(clean_entry)
        return sanitized_entries

    def load_character_growth(self, agent_ids: List[str]) -> CharacterGrowthState:
        from .character_growth import build_initial_growth_profile

        if not self.growth_path.exists():
            state = CharacterGrowthState(
                profiles={aid: build_initial_growth_profile(aid) for aid in agent_ids},
                last_updated_episode=0,
            )
            self.save_character_growth(state)
            return state
        data = json.loads(self.growth_path.read_text(encoding="utf-8"))
        state = CharacterGrowthState.model_validate(data)
        for aid in agent_ids:
            if aid not in state.profiles:
                state.profiles[aid] = build_initial_growth_profile(aid)
        return state

    def save_character_growth(self, state: CharacterGrowthState) -> CharacterGrowthState:
        self.growth_path.write_text(
            json.dumps(state.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return state

    def update_character_growth_profile(
        self, agent_ids: List[str], profile: CharacterGrowthProfile
    ) -> CharacterGrowthState:
        state = self.load_character_growth(agent_ids)
        state.profiles[profile.agent_id] = profile
        return self.save_character_growth(state)

    def archive_episode_snapshot(self, episode_number: int) -> Path:
        snap_dir = self.snapshots_dir / f"ep{episode_number:02d}"
        snap_dir.mkdir(parents=True, exist_ok=True)
        for p in (self.rel_path, self.journals_path, self.season_path, self.growth_path):
            if p.exists():
                shutil.copy2(p, snap_dir / p.name)
        return snap_dir

    def reset_memory(self, agent_ids: List[str]) -> Tuple[SeasonState, RelationshipState]:
        if self.journals_path.exists():
            self.journals_path.unlink()
        if self.rel_path.exists():
            self.rel_path.unlink()
        if self.season_path.exists():
            self.season_path.unlink()
        if self.growth_path.exists():
            self.growth_path.unlink()
        self.load_character_growth(agent_ids)
        return self.load_season_state(agent_ids), self.load_relationships(agent_ids)
