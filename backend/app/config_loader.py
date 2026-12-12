from __future__ import annotations

from pathlib import Path
import os
import re
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
import yaml

from .models import (
    ActionDefinition,
    BlunderTrap,
    ClueDefinition,
    EconomyConfig,
    ModelsConfig,
    StageConfig,
    StageValidationReport,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"
STAGES_DIR = CONFIG_DIR / "stages"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
MEMORY_DIR = PROJECT_ROOT / "memory_store"
ENV_FILE = PROJECT_ROOT / ".env"


def load_project_env() -> bool:
    """Loads local `.env` from project root (override=True so edits take effect on refresh)."""
    if ENV_FILE.exists():
        return bool(load_dotenv(dotenv_path=ENV_FILE, override=True))
    return False


_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _format_env_value(val: str) -> str:
    clean = val.strip().replace("\r", "").replace("\n", "")
    if any(ch in clean for ch in (" ", "\t", "#", '"', "'")):
        escaped = clean.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return clean


def upsert_env_vars(
    updates: Dict[str, Optional[str]],
    env_path: Optional[Path] = None,
) -> Dict[str, bool]:
    """
    Safely updates or removes key=value entries in `.env` while preserving all comments,
    blank lines, and unrelated variables. Immediately refreshes `os.environ` in-place
    so changes take effect with zero server restart.
    """
    target = env_path or ENV_FILE
    sanitized: Dict[str, Optional[str]] = {}
    for raw_k, raw_v in updates.items():
        k = (raw_k or "").strip()
        if not _ENV_KEY_RE.match(k):
            continue
        if raw_v is None or not str(raw_v).strip():
            sanitized[k] = None
        else:
            sanitized[k] = str(raw_v).strip()

    if not sanitized:
        return {}

    existing_lines: List[str] = []
    if target.exists():
        existing_lines = target.read_text(encoding="utf-8").splitlines()

    seen = set()
    out_lines: List[str] = []
    for line in existing_lines:
        m = _ENV_LINE_RE.match(line)
        if m and m.group(1) in sanitized:
            k = m.group(1)
            seen.add(k)
            new_val = sanitized[k]
            if new_val is not None:
                out_lines.append(f"{k}={_format_env_value(new_val)}")
            # If None, omit line to clear variable cleanly
        else:
            out_lines.append(line)

    for k, new_val in sanitized.items():
        if k not in seen and new_val is not None:
            out_lines.append(f"{k}={_format_env_value(new_val)}")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(out_lines).rstrip("\n") + "\n", encoding="utf-8")

    # Immediately sync live process environment (never leaving stale deleted keys in os.environ)
    applied: Dict[str, bool] = {}
    for k, new_val in sanitized.items():
        if new_val is None:
            os.environ.pop(k, None)
            applied[k] = False
        else:
            os.environ[k] = new_val
            applied[k] = True
    if target == ENV_FILE:
        load_project_env()
    return applied


def ensure_directories() -> None:
    load_project_env()
    STAGES_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    (MEMORY_DIR / "snapshots").mkdir(parents=True, exist_ok=True)


def load_economy_config() -> EconomyConfig:
    path = CONFIG_DIR / "economy.yaml"
    if not path.exists():
        return EconomyConfig()
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return EconomyConfig.model_validate(data)


def save_economy_config(config: EconomyConfig) -> EconomyConfig:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    path = CONFIG_DIR / "economy.yaml"
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(config.model_dump(mode="json"), f, allow_unicode=True, sort_keys=False)
    return config


def load_models_config() -> ModelsConfig:
    path = CONFIG_DIR / "models.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Models config not found at {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return ModelsConfig.model_validate(data)


def save_models_config(config: ModelsConfig) -> ModelsConfig:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    path = CONFIG_DIR / "models.yaml"
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(config.model_dump(mode="json"), f, allow_unicode=True, sort_keys=False)
    return load_models_config()


def _first_non_empty(d: dict, keys: List[str], default: str = "") -> str:
    for k in keys:
        val = d.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return default


def _coerce_bool(val: object, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes"):
            return True
        if low in ("false", "0", "no"):
            return False
    if isinstance(val, (int, float)):
        return bool(val)
    return default


def _hydrate_stage_dict(raw: dict) -> StageConfig:
    # Work on a shallow copy and normalize common LLM synonym keys so drafts never fail on alias drift
    raw = dict(raw or {})
    stage_id = str(raw.get("stage_id") or "unknown_stage").strip()
    raw["stage_id"] = stage_id

    # Normalize story_background, public_rules, private_dm_limit_per_agent, hidden_rules
    bg = _first_non_empty(
        raw, ["story_background", "background", "world_background", "setting", "lore"], ""
    )
    raw["story_background"] = bg

    pr_raw = raw.get("public_rules", raw.get("rules", raw.get("rules_list", [])))
    if isinstance(pr_raw, str):
        raw["public_rules"] = [line.strip("- •*0123456789.、 \t") for line in pr_raw.splitlines() if line.strip()]
    elif isinstance(pr_raw, list):
        raw["public_rules"] = [str(x).strip() for x in pr_raw if str(x).strip()]
    else:
        raw["public_rules"] = []

    dm_raw = raw.get(
        "private_dm_limit_per_agent",
        raw.get("private_dm_limit", raw.get("dm_limit", raw.get("dm_quota", 1))),
    )
    try:
        raw["private_dm_limit_per_agent"] = max(0, min(5, int(dm_raw)))
    except (TypeError, ValueError):
        raw["private_dm_limit_per_agent"] = 1

    hr_raw = raw.get("hidden_rules") or []
    if isinstance(hr_raw, dict):
        hr_list = [
            {"rule_id": str(rk), **(rv if isinstance(rv, dict) else {"truth_content": str(rv)})}
            for rk, rv in hr_raw.items()
        ]
    elif isinstance(hr_raw, list):
        hr_list = [item for item in hr_raw if isinstance(item, dict)]
    else:
        hr_list = []
    hydrated_hidden: List[dict] = []
    for idx, hitem in enumerate(hr_list, start=1):
        h = dict(hitem)
        rid = _first_non_empty(h, ["rule_id", "id"], f"HR_{idx:02d}")
        title = _first_non_empty(h, ["title", "name", "label"], f"隐藏法则 #{idx}")
        truth = _first_non_empty(
            h, ["truth_content", "truth", "content", "description", "detail", "rule_text"], title
        )
        hint = _first_non_empty(h, ["host_hint", "hint", "akasha_hint", "clue_hint"], "")
        val_txt = _first_non_empty(h, ["strategic_value", "strategy", "value", "benefit"], "")
        method = str(h.get("discovery_method") or h.get("method") or "either").strip().lower()
        if method not in ("ask_host", "deduce", "either"):
            method = "either"
        kws_raw = h.get("trigger_keywords") or h.get("keywords") or []
        if isinstance(kws_raw, str):
            kws = [k.strip() for k in kws_raw.replace("，", ",").split(",") if k.strip()]
        elif isinstance(kws_raw, list):
            kws = [str(k).strip() for k in kws_raw if str(k).strip()]
        else:
            kws = []
        hydrated_hidden.append(
            {
                "rule_id": rid,
                "title": title,
                "discovery_method": method,
                "trigger_keywords": kws,
                "host_hint": hint,
                "truth_content": truth,
                "strategic_value": val_txt,
            }
        )
    raw["hidden_rules"] = hydrated_hidden
    raw["schema_version"] = str(raw.get("schema_version") or "2.0")

    # Normalize game_format (supports free custom_framework + 3 quick presets; 100% backward compatible)
    gf_raw = str(raw.get("game_format") or "").strip().lower()
    raw_phases_peek = raw.get("custom_phases")
    if gf_raw in ("custom_framework", "variety_game", "silent_interrogation", "escape_room"):
        raw["game_format"] = gf_raw
    elif isinstance(raw_phases_peek, list) and len(raw_phases_peek) > 0:
        raw["game_format"] = "custom_framework"
    else:
        sa_peek = raw.get("standard_answer")
        has_ms = isinstance(sa_peek, dict) and bool(sa_peek.get("required_milestones"))
        raw["game_format"] = "escape_room" if has_ms else "variety_game"

    raw["framework_design_notes"] = _first_non_empty(
        raw, ["framework_design_notes", "design_notes", "framework_notes"], ""
    )

    # Normalize custom_phases (composable screenwriter-built game-show phase blocks)
    _valid_ptypes = {
        "host_briefing",
        "open_discussion",
        "blind_submission",
        "spotlight_duel",
        "private_conclave",
        "rule_mutation",
        "host_reveal",
        "final_settlement",
    }
    _valid_sub_modes = {"silent_or_answer", "numeric_bid", "choice", "vote_player", "free_strategy"}
    _valid_evals = {
        "none",
        "answer_match",
        "beauty_contest",
        "highest_bid",
        "second_price_auction",
        "majority_vote",
        "minority_win",
        "prisoners_dilemma",
    }
    cp_raw = raw.get("custom_phases") or raw.get("phases") or raw.get("flow_phases") or []
    hydrated_phases: List[dict] = []
    if isinstance(cp_raw, list):
        for idx, pitem in enumerate(cp_raw, start=1):
            if not isinstance(pitem, dict):
                continue
            p = dict(pitem)
            ptype = str(p.get("phase_type") or p.get("type") or "open_discussion").strip().lower()
            if ptype not in _valid_ptypes:
                ptype = "open_discussion"
            sub_m = str(p.get("submission_mode") or p.get("mode") or "free_strategy").strip().lower()
            if sub_m not in _valid_sub_modes:
                sub_m = "free_strategy"
            ev_m = str(p.get("evaluator") or p.get("judge") or "none").strip().lower()
            if ev_m not in _valid_evals:
                ev_m = "none"
            try:
                act_no = max(1, min(5, int(p.get("act_number", min(5, idx)))))
            except (TypeError, ValueError):
                act_no = min(5, idx)
            try:
                turns_n = max(1, min(12, int(p.get("turns", 2))))
            except (TypeError, ValueError):
                turns_n = 2
            try:
                min_v = float(p.get("min_value", 0.0))
            except (TypeError, ValueError):
                min_v = 0.0
            try:
                max_v = float(p.get("max_value", 100.0))
            except (TypeError, ValueError):
                max_v = 100.0
            spks = p.get("speakers") or []
            if isinstance(spks, str):
                spks = [s.strip() for s in spks.replace("，", ",").split(",") if s.strip()]
            elif isinstance(spks, list):
                spks = [str(s).strip() for s in spks if str(s).strip()]
            else:
                spks = []
            ch_raw = p.get("choices") or p.get("options") or []
            if isinstance(ch_raw, str):
                ch_list = [s.strip() for s in ch_raw.replace("，", ",").split(",") if s.strip()]
            elif isinstance(ch_raw, list):
                ch_list = [str(s).strip() for s in ch_raw if str(s).strip()]
            else:
                ch_list = []
            hydrated_phases.append(
                {
                    "phase_id": _first_non_empty(p, ["phase_id", "id"], f"phase_{idx:02d}"),
                    "title": _first_non_empty(p, ["title", "name", "label"], f"阶段 {idx}"),
                    "phase_type": ptype,
                    "act_number": act_no,
                    "turns": turns_n,
                    "speakers": spks,
                    "phase_prompt": _first_non_empty(p, ["phase_prompt", "prompt", "instruction", "description"], ""),
                    "submission_mode": sub_m,
                    "choices": ch_list,
                    "min_value": min_v,
                    "max_value": max_v,
                    "silence_public_speech": _coerce_bool(p.get("silence_public_speech"), default=False),
                    "evaluator": ev_m,
                    "evaluator_params": p.get("evaluator_params") if isinstance(p.get("evaluator_params"), dict) else {},
                    "reveal_publicly": _coerce_bool(p.get("reveal_publicly"), default=True),
                    "stop_if_verified": _coerce_bool(p.get("stop_if_verified"), default=False),
                    "state_mutations": p.get("state_mutations") if isinstance(p.get("state_mutations"), dict) else {},
                }
            )
    raw["custom_phases"] = hydrated_phases

    ics_raw = raw.get("initial_custom_state") or raw.get("custom_state") or {}
    raw["initial_custom_state"] = ics_raw if isinstance(ics_raw, dict) else {}

    # Normalize v2 scene_props (physical props separated from abstract logic steps)
    sp_raw = raw.get("scene_props") or []
    if isinstance(sp_raw, dict):
        sp_list = [
            {"prop_id": str(pk), **(pv if isinstance(pv, dict) else {"name": str(pv)})}
            for pk, pv in sp_raw.items()
        ]
    elif isinstance(sp_raw, list):
        sp_list = [item for item in sp_raw if isinstance(item, dict)]
    else:
        sp_list = []
    hydrated_scene_props: List[dict] = []
    for idx, sp in enumerate(sp_list, start=1):
        s = dict(sp)
        hydrated_scene_props.append(
            {
                "prop_id": _first_non_empty(s, ["prop_id", "id"], f"PROP_{idx:02d}"),
                "name": _first_non_empty(s, ["name", "title", "label"], f"布景道具 #{idx}"),
                "location": _first_non_empty(s, ["location", "position", "zone"], ""),
                "appearance": _first_non_empty(s, ["appearance", "description", "desc", "visual"], ""),
                "interactive_hint": _first_non_empty(s, ["interactive_hint", "hint", "interaction"], ""),
            }
        )
    raw["scene_props"] = hydrated_scene_props

    # Normalize v2 pacing
    p_raw = raw.get("pacing")
    if isinstance(p_raw, dict):
        def _clamp(val: object, lo: int, hi: int, default: int) -> int:
            try:
                return max(lo, min(hi, int(val)))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return default
        raw["pacing"] = {
            "act1_turns": _clamp(p_raw.get("act1_turns"), 1, 10, 2),
            "act2_turns": _clamp(p_raw.get("act2_turns"), 1, 12, 4),
            "act3_turns": _clamp(p_raw.get("act3_turns"), 1, 12, 4),
            "act4_pacts": _clamp(p_raw.get("act4_pacts"), 0, 8, 3),
            "skip_act4_when_no_dm": _coerce_bool(p_raw.get("skip_act4_when_no_dm"), default=True),
            "act5_turns": _clamp(p_raw.get("act5_turns"), 1, 8, 2),
        }
    else:
        raw["pacing"] = {}

    # Normalize v2 visual_direction
    vd_raw = raw.get("visual_direction")
    if isinstance(vd_raw, dict):
        seats = vd_raw.get("seat_positions") or vd_raw.get("seats") or {}
        raw["visual_direction"] = {
            "art_style": _first_non_empty(vd_raw, ["art_style", "style", "tone"], ""),
            "lighting": _first_non_empty(vd_raw, ["lighting", "atmosphere", "mood"], ""),
            "camera_notes": _first_non_empty(vd_raw, ["camera_notes", "camera", "cinematography"], ""),
            "seat_positions": {str(k): str(v) for k, v in seats.items()} if isinstance(seats, dict) else {},
        }
    else:
        raw["visual_direction"] = {}

    # Normalize standard_answer (v2: accepted_answers, round_answers, require_answer_match)
    sa_raw = raw.get("standard_answer")
    if isinstance(sa_raw, dict):
        sa = dict(sa_raw)
        if "code" not in sa or sa.get("code") is None:
            sa["code"] = _first_non_empty(sa, ["answer", "passcode", "solution", "final_code"], "")
        if "description" not in sa or sa.get("description") is None:
            sa["description"] = _first_non_empty(sa, ["summary", "detail", "explanation"], "")
        if "required_milestones" not in sa or sa.get("required_milestones") is None:
            ms_alt = sa.get("milestones") or sa.get("milestones_required") or []
            sa["required_milestones"] = [str(m) for m in ms_alt] if isinstance(ms_alt, list) else []
        acc_raw = sa.get("accepted_answers") or sa.get("aliases") or []
        if isinstance(acc_raw, str):
            sa["accepted_answers"] = [x.strip() for x in acc_raw.replace("，", ",").split(",") if x.strip()]
        elif isinstance(acc_raw, list):
            sa["accepted_answers"] = [str(x).strip() for x in acc_raw if str(x).strip()]
        else:
            sa["accepted_answers"] = []
        ra_raw = sa.get("round_answers") or {}
        norm_ra: Dict[str, List[str]] = {}
        if isinstance(ra_raw, dict):
            for rk, rv in ra_raw.items():
                if isinstance(rv, str) and rv.strip():
                    norm_ra[str(rk)] = [x.strip() for x in rv.replace("，", ",").split(",") if x.strip()]
                elif isinstance(rv, list):
                    norm_ra[str(rk)] = [str(x).strip() for x in rv if str(x).strip()]
        sa["round_answers"] = norm_ra
        sa["require_answer_match"] = _coerce_bool(sa.get("require_answer_match"), default=False)
        raw["standard_answer"] = sa
    elif sa_raw is None:
        raw["standard_answer"] = {"code": "", "description": "", "required_milestones": []}

    # Normalize factions (handle {"dawn": ["qwen", ...]} shorthand)
    factions_raw = raw.get("factions") or {}
    if isinstance(factions_raw, dict):
        norm_factions: Dict[str, dict] = {}
        for fid, fval in factions_raw.items():
            if isinstance(fval, list):
                norm_factions[str(fid)] = {"name": str(fid), "members": [str(m) for m in fval]}
            elif isinstance(fval, dict):
                fd = dict(fval)
                fd["name"] = _first_non_empty(fd, ["name", "label", "title"], str(fid))
                members = fd.get("members") or fd.get("agents") or []
                fd["members"] = [str(m) for m in members] if isinstance(members, list) else []
                norm_factions[str(fid)] = fd
        raw["factions"] = norm_factions

    # Normalize secret_missions + v2 structured secret_mission_rules
    _valid_cond_types = {
        "default",
        "zero_blunder_top_contrib",
        "first_ask_host",
        "hero_correction",
        "unlock_milestone",
        "discover_hidden_rule",
        "share_hidden_rule",
    }
    missions_raw = raw.get("secret_missions") or {}
    rules_raw = raw.get("secret_mission_rules") or {}
    norm_missions: Dict[str, str] = {}
    norm_mission_rules: Dict[str, dict] = {}
    if isinstance(missions_raw, dict):
        for maid, mval in missions_raw.items():
            aid_k = str(maid)
            if isinstance(mval, str):
                norm_missions[aid_k] = mval
            elif isinstance(mval, dict):
                desc = _first_non_empty(
                    mval, ["description", "mission", "goal", "content", "text", "title"], ""
                )
                norm_missions[aid_k] = desc
                ctype = str(mval.get("condition_type") or mval.get("rule_type") or "default").strip()
                if ctype not in _valid_cond_types:
                    ctype = "default"
                norm_mission_rules[aid_k] = {
                    "description": desc,
                    "condition_type": ctype,
                    "target_id": str(mval["target_id"]).strip() if mval.get("target_id") else None,
                }
    if isinstance(rules_raw, dict):
        for maid, rval in rules_raw.items():
            aid_k = str(maid)
            if isinstance(rval, dict):
                desc = _first_non_empty(
                    rval, ["description", "mission", "goal"], norm_missions.get(aid_k, "")
                )
                ctype = str(rval.get("condition_type") or rval.get("rule_type") or "default").strip()
                if ctype not in _valid_cond_types:
                    ctype = "default"
                norm_mission_rules[aid_k] = {
                    "description": desc,
                    "condition_type": ctype,
                    "target_id": str(rval["target_id"]).strip() if rval.get("target_id") else None,
                }
                if desc and aid_k not in norm_missions:
                    norm_missions[aid_k] = desc
    raw["secret_missions"] = norm_missions
    raw["secret_mission_rules"] = norm_mission_rules

    # Normalize clue_registry (accept dict or list of dicts; v2 reveal_act & visible_on_mistake_count)
    clues_raw = raw.get("clue_registry") or {}
    if isinstance(clues_raw, list):
        clues_raw = {
            str(item.get("clue_id") or item.get("id") or f"CLUE_{i+1:02d}"): item
            for i, item in enumerate(clues_raw)
            if isinstance(item, dict)
        }
    hydrated_clues: Dict[str, dict] = {}
    for cid, cdata in clues_raw.items():
        if not isinstance(cdata, dict):
            continue
        c = dict(cdata)
        cid_str = str(cid)
        c["clue_id"] = cid_str
        c["title"] = _first_non_empty(c, ["title", "name", "label"], cid_str)
        c["content"] = _first_non_empty(c, ["content", "text", "description", "body", "detail"], "")
        c["is_truth"] = _coerce_bool(c.get("is_truth"), default=True)
        try:
            c["reveal_act"] = max(1, min(5, int(c.get("reveal_act", 1))))
        except (TypeError, ValueError):
            c["reveal_act"] = 1
        vmc = c.get("visible_on_mistake_count", c.get("round_index_trigger"))
        if vmc in ("", "none", "null", None):
            c["visible_on_mistake_count"] = None
        else:
            try:
                c["visible_on_mistake_count"] = max(0, int(vmc))
            except (TypeError, ValueError):
                c["visible_on_mistake_count"] = None
        owner = c.get("owner")
        if owner in ("", "unassigned", "none", "null", None):
            owner = None
            c["owner"] = None
        else:
            owner = str(owner).strip()
            c["owner"] = owner
        acq = str(c.get("acquisition") or "").strip()
        if acq not in ("initial", "action_private", "action_public"):
            c["acquisition"] = "initial" if owner else "action_private"
        else:
            c["acquisition"] = acq
        if c.get("milestone_id") in ("", "none", "null"):
            c["milestone_id"] = None
        owner_tag = (owner or "DYNAMIC").upper()
        if not c.get("canary_token"):
            c["canary_token"] = f"CNRY-{stage_id[:8].upper()}-{owner_tag}-{cid_str}"
        hydrated_clues[cid_str] = c
    raw["clue_registry"] = hydrated_clues

    # Normalize valid_actions_map (v2 action_type, allowed_acts, requires_milestones, allowed_actors, repeatable, inline trap_reason/mistake_cost)
    actions_raw = raw.get("valid_actions_map") or {}
    if isinstance(actions_raw, list):
        actions_raw = {
            str(item.get("action_id") or item.get("id") or f"ACTION_{i+1:02d}"): item
            for i, item in enumerate(actions_raw)
            if isinstance(item, dict)
        }
    hydrated_actions: Dict[str, dict] = {}
    trap_to_action: Dict[str, str] = {}
    for aid, adata in actions_raw.items():
        if not isinstance(adata, dict):
            continue
        a = dict(adata)
        aid_str = str(aid)
        a["action_id"] = aid_str
        label = _first_non_empty(
            a,
            ["label", "name", "title", "display_name", "action_name", "short_desc", "description"],
            aid_str,
        )
        a["label"] = label
        a["prop_appearance"] = _first_non_empty(
            a,
            ["prop_appearance", "appearance", "prop_desc", "prop_description", "visual_desc"],
            "",
        )
        result_fact = _first_non_empty(
            a,
            [
                "result_fact",
                "result",
                "outcome",
                "outcome_fact",
                "feedback",
                "effect",
                "fact",
                "description",
                "message",
                "detail",
                "result_text",
                "consequence",
            ],
            f"执行【{label}】并获得现场机制反馈。",
        )
        a["result_fact"] = result_fact
        if "unlocks_milestone" not in a:
            alt_ms = a.get("milestone_id") or a.get("unlocks") or a.get("milestone")
            a["unlocks_milestone"] = str(alt_ms).strip() if alt_ms else None
        elif a.get("unlocks_milestone") in ("", "none", "null"):
            a["unlocks_milestone"] = None

        gids = a.get("grants_clue_ids")
        if isinstance(gids, str):
            a["grants_clue_ids"] = [gids] if gids.strip() else []
        elif isinstance(gids, list):
            a["grants_clue_ids"] = [str(x) for x in gids if str(x).strip()]
        else:
            a["grants_clue_ids"] = []

        # v2 gatekeeping lists
        def _int_list(v: object) -> List[int]:
            out_i: List[int] = []
            if isinstance(v, list):
                for item in v:
                    try:
                        n = int(item)
                        if 1 <= n <= 5 and n not in out_i:
                            out_i.append(n)
                    except (TypeError, ValueError):
                        pass
            return out_i

        a["allowed_acts"] = _int_list(a.get("allowed_acts"))
        req_ms = a.get("requires_milestones") or []
        a["requires_milestones"] = (
            [str(x).strip() for x in req_ms if str(x).strip()] if isinstance(req_ms, list) else []
        )
        all_act = a.get("allowed_actors") or []
        a["allowed_actors"] = (
            [str(x).strip() for x in all_act if str(x).strip()] if isinstance(all_act, list) else []
        )
        a["repeatable"] = _coerce_bool(a.get("repeatable"), default=True)

        tid_ref = a.get("trap_id")
        if tid_ref in ("", "none", "null"):
            tid_ref = None
            a["trap_id"] = None
        a["is_trap"] = _coerce_bool(a.get("is_trap"), default=bool(tid_ref))
        a["trap_reason"] = _first_non_empty(a, ["trap_reason", "penalty_reason"], "")
        try:
            a["mistake_cost"] = max(1, min(5, int(a.get("mistake_cost", 1))))
        except (TypeError, ValueError):
            a["mistake_cost"] = 1

        raw_atype = str(a.get("action_type") or "").strip().lower()
        if raw_atype not in ("prop", "logic_step", "trap", "submit"):
            if aid_str == "SUBMIT_FINAL_CODE":
                raw_atype = "submit"
            elif a["is_trap"]:
                raw_atype = "trap"
            else:
                raw_atype = "prop"
        a["action_type"] = raw_atype

        if a["is_trap"] and not tid_ref:
            tid_ref = f"TRAP_{aid_str}"
            a["trap_id"] = tid_ref
        if tid_ref:
            trap_to_action[str(tid_ref)] = aid_str
        hydrated_actions[aid_str] = a
    raw["valid_actions_map"] = hydrated_actions

    # Normalize blunder_traps & bidirectionally sync with inline v2 trap_reason / mistake_cost!
    traps_raw = raw.get("blunder_traps") or {}
    if isinstance(traps_raw, list):
        traps_raw = {
            str(item.get("trap_id") or item.get("id") or f"TRAP_{i+1:02d}"): item
            for i, item in enumerate(traps_raw)
            if isinstance(item, dict)
        }
    hydrated_traps: Dict[str, dict] = {}
    for tid, tdata in traps_raw.items():
        if not isinstance(tdata, dict):
            continue
        t = dict(tdata)
        tid_str = str(tid)
        t["trap_id"] = tid_str
        act_ref = _first_non_empty(
            t, ["action_id", "trigger_action", "action", "linked_action_id"], trap_to_action.get(tid_str, "")
        )
        t["action_id"] = act_ref or tid_str
        linked_act = hydrated_actions.get(t["action_id"])
        linked_fact = linked_act.get("result_fact", "") if linked_act else ""
        t["reason"] = _first_non_empty(
            t,
            [
                "reason",
                "description",
                "penalty_text",
                "penalty_message",
                "penalty_desc",
                "consequence",
                "trigger_reason",
                "message",
                "detail",
                "result_fact",
                "label",
                "name",
                "title",
            ],
            (linked_act.get("trap_reason") if linked_act else "") or linked_fact or f"误触陷阱【{tid_str}】，触发回廊惩罚机制并扣除容错次数。",
        )
        cost_val = t.get("mistake_cost", t.get("penalty", t.get("cost", 1)))
        try:
            t["mistake_cost"] = max(1, int(cost_val))
        except (TypeError, ValueError):
            t["mistake_cost"] = 1
        hydrated_traps[tid_str] = t
        # Mirror back into inline action fields
        if linked_act is not None:
            if not linked_act.get("trap_reason"):
                linked_act["trap_reason"] = t["reason"]
            linked_act["mistake_cost"] = t["mistake_cost"]

    # Auto-synthesize blunder_traps entries for v2 inline traps that omitted the legacy top-level dict
    for aid_str, act_d in hydrated_actions.items():
        if act_d.get("is_trap"):
            tid_str = act_d.get("trap_id") or f"TRAP_{aid_str}"
            act_d["trap_id"] = tid_str
            if tid_str not in hydrated_traps:
                hydrated_traps[tid_str] = {
                    "trap_id": tid_str,
                    "action_id": aid_str,
                    "reason": act_d.get("trap_reason") or act_d.get("result_fact") or f"误触陷阱【{act_d['label']}】，扣除容错。",
                    "mistake_cost": act_d.get("mistake_cost", 1),
                }
            elif not act_d.get("trap_reason"):
                act_d["trap_reason"] = hydrated_traps[tid_str]["reason"]
    raw["blunder_traps"] = hydrated_traps

    return StageConfig.model_validate(raw)


def list_stages() -> List[StageConfig]:
    ensure_directories()
    stages: List[StageConfig] = []
    for path in sorted(STAGES_DIR.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        stages.append(_hydrate_stage_dict(raw))
    stages.sort(key=lambda s: (s.episode_number, s.stage_id))
    return stages


def load_stage(stage_id: str) -> StageConfig:
    for stage in list_stages():
        if stage.stage_id == stage_id:
            return stage
    direct = STAGES_DIR / f"{stage_id}.yaml"
    if direct.exists():
        with direct.open("r", encoding="utf-8") as f:
            return _hydrate_stage_dict(yaml.safe_load(f) or {})
    raise FileNotFoundError(f"Stage '{stage_id}' not found")


def load_stage_raw_yaml(stage_id: str) -> str:
    for path in sorted(STAGES_DIR.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as f:
            raw_text = f.read()
        data = yaml.safe_load(raw_text) or {}
        if data.get("stage_id") == stage_id:
            return raw_text
    direct = STAGES_DIR / f"{stage_id}.yaml"
    if direct.exists():
        return direct.read_text(encoding="utf-8")
    raise FileNotFoundError(f"Stage YAML '{stage_id}' not found")


# ---------- Narrative pollution defense (single source of truth) ----------
# Diagnostic / repair-prompt fragments must never leak into narrative fields.
# These primitives live in config_loader (the lowest layer) so both the
# screenwriter workbench AND every persistence entry point can reuse them.

_DIAGNOSTIC_MARKERS = (
    "❌",
    "⚠️",
    "请针对你刚生成",
    "修复以下体检",
    "沙盒验跑阻断",
    "沙盒试跑中被异常中断",
    "以下自定义阶段在沙盒试跑中",
    "静态规则阻断错误",
    "【修复验收标准】",
    "让大师修复",
    "一键修复",
    "阻断问题",
    "体检/沙盒验跑",
    "重新输出可直接通关",
    "【你刚刚产出的初稿",
    "工作台自动闭环质检",
    "沙盒全轮次实跑",
)


def _is_diagnostic_or_repair_prompt(msg: str) -> bool:
    text = msg or ""
    return any(marker in text for marker in _DIAGNOSTIC_MARKERS)


# Repair-instruction phrase boundaries used to excise contaminated spans even
# when they are glued to legitimate narrative WITHOUT sentence punctuation
# (the ep02_2 incident: '…修复以下体检/沙盒验跑阻断问题 ❌ 核心槽必须锁定…').
_REPAIR_START_RE = re.compile(
    r"(请?针对你刚|修复以下|以下体检|静态规则阻断|【修复验收标准】|【你刚刚产出的初稿|"
    r"让大师修复|一键修复|重新输出可直接通关|工作台自动闭环质检)"
)
_REPAIR_END_RE = re.compile(
    r"(阻断问题|完整剧本草案|可直接通关的?|沙盒验跑|沙盒试跑|沙盒全轮次实跑|体检/沙盒验跑)"
)


def _sanitize_narrative_text(text: str, fallback: str = "") -> str:
    """Strip accidentally leaked chat/diagnostic log fragments from narrative text.

    Two-stage scrub:
    1. Sentence-level: drop whole sentences carrying diagnostic markers.
    2. Sub-sentence: if a contaminated span is glued to clean text without
       punctuation, excise the whole span from its repair-phrase start to its
       end (or the next sentence boundary) so clean head/tail text survives.
    """
    raw = (text or "").strip()
    if not raw:
        return fallback

    def _scrub_segment(seg: str) -> str:
        if not any(m in seg for m in _DIAGNOSTIC_MARKERS):
            return seg.strip()
        out = seg
        # Excise from each repair-phrase start to the nearest span end / boundary
        while True:
            m_start = _REPAIR_START_RE.search(out)
            if not m_start:
                break
            start = m_start.start()
            rest = out[m_start.end():]
            m_end = _REPAIR_END_RE.search(rest)
            if m_end:
                end = m_start.end() + m_end.end()
            else:
                m_bound = re.search(r"[。！？；\n]", rest)
                end = m_start.end() + (m_bound.start() if m_bound else len(rest))
            out = out[:start] + out[end:]
        # Drop any leftover fragments still carrying markers (❌/⚠️ lines etc.)
        pieces = re.split(r"(?<=[。！？；])|(?<=[❌⚠️])", out)
        kept = [
            p.strip(" ：:，,。.！!？?、")
            for p in pieces
            if p.strip() and not any(m in p for m in _DIAGNOSTIC_MARKERS)
        ]
        return "".join(k for k in kept if k).strip()

    cleaned_lines: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("❌") or s.startswith("⚠️"):
            continue
        if any(marker in s for marker in _DIAGNOSTIC_MARKERS):
            parts = re.split(r"(?<=[。！？；\n])", s)
            kept = [_scrub_segment(p) for p in parts if p.strip()]
            kept = [k for k in kept if k]
            if kept:
                cleaned_lines.append("".join(kept).strip())
            continue
        cleaned_lines.append(s)
    result = "\n".join(cleaned_lines).strip()
    return result or fallback


def sanitize_stage_narrative(stage: StageConfig) -> StageConfig:
    """
    Defense-in-depth at the persistence boundary: scrub diagnostic/repair prompt
    fragments from EVERY human-facing narrative field before a stage is saved or
    exported. Legitimate story text is left untouched; only contaminated sentences
    are removed. Required fields get a neutral fallback so the YAML stays valid.
    """
    stage.title = _sanitize_narrative_text(stage.title, fallback="第1期：未命名试炼")
    stage.synopsis = _sanitize_narrative_text(stage.synopsis)
    stage.story_background = _sanitize_narrative_text(stage.story_background)
    stage.framework_design_notes = _sanitize_narrative_text(stage.framework_design_notes)
    stage.public_rules = [
        cleaned
        for r in stage.public_rules
        if (cleaned := _sanitize_narrative_text(r))
    ]
    stage.forbidden_prop_terms = [
        cleaned
        for t in stage.forbidden_prop_terms
        if (cleaned := _sanitize_narrative_text(t))
    ]
    stage.standard_answer.description = _sanitize_narrative_text(
        stage.standard_answer.description, fallback="完成本关全部核心里程碑并提交终局参数。"
    )
    vd = stage.visual_direction
    vd.art_style = _sanitize_narrative_text(vd.art_style)
    vd.lighting = _sanitize_narrative_text(vd.lighting)
    vd.camera_notes = _sanitize_narrative_text(vd.camera_notes)
    for aid, seat in list(vd.seat_positions.items()):
        vd.seat_positions[aid] = _sanitize_narrative_text(seat)
    for prop in stage.scene_props:
        prop.name = _sanitize_narrative_text(prop.name, fallback="场景道具")
        prop.location = _sanitize_narrative_text(prop.location)
        prop.appearance = _sanitize_narrative_text(prop.appearance)
        prop.interactive_hint = _sanitize_narrative_text(prop.interactive_hint)
    for hr in stage.hidden_rules:
        hr.title = _sanitize_narrative_text(hr.title, fallback="隐藏法则")
        hr.host_hint = _sanitize_narrative_text(hr.host_hint)
        hr.truth_content = _sanitize_narrative_text(hr.truth_content, fallback="本关存在未明言的隐藏规则。")
        hr.strategic_value = _sanitize_narrative_text(hr.strategic_value)
        hr.trigger_keywords = [
            cleaned
            for k in hr.trigger_keywords
            if (cleaned := _sanitize_narrative_text(k))
        ]
    for ph in stage.custom_phases:
        ph.title = _sanitize_narrative_text(ph.title, fallback="自定义阶段")
        ph.phase_prompt = _sanitize_narrative_text(ph.phase_prompt)
        ph.choices = [
            cleaned
            for c in ph.choices
            if (cleaned := _sanitize_narrative_text(c))
        ]
    for clue in stage.clue_registry.values():
        clue.title = _sanitize_narrative_text(clue.title, fallback="线索")
        clue.content = _sanitize_narrative_text(clue.content, fallback="该线索内容缺失，请向主持人求证。")
    for act in stage.valid_actions_map.values():
        act.label = _sanitize_narrative_text(act.label, fallback="执行操作")
        act.prop_appearance = _sanitize_narrative_text(act.prop_appearance)
        act.result_fact = _sanitize_narrative_text(act.result_fact, fallback="操作已执行，现场状态发生变化。")
        act.trap_reason = _sanitize_narrative_text(act.trap_reason)
    for trap in stage.blunder_traps.values():
        trap.reason = _sanitize_narrative_text(trap.reason, fallback="误触危险机关。")
    for aid, mission in list(stage.secret_missions.items()):
        stage.secret_missions[aid] = _sanitize_narrative_text(mission)
    for spec in stage.secret_mission_rules.values():
        spec.description = _sanitize_narrative_text(spec.description, fallback="完成个人暗线目标。")
    for faction in stage.factions.values():
        faction.name = _sanitize_narrative_text(faction.name, fallback="阵营")
    return stage


def save_stage(stage: StageConfig) -> StageConfig:
    ensure_directories()
    stage = sanitize_stage_narrative(stage)
    dump = stage.model_dump(mode="json")
    # Keep YAML clean without redundant nested keys
    for cid, c in dump.get("clue_registry", {}).items():
        c.pop("clue_id", None)
    for aid, a in dump.get("valid_actions_map", {}).items():
        a.pop("action_id", None)
    for tid, t in dump.get("blunder_traps", {}).items():
        t.pop("trap_id", None)

    path = STAGES_DIR / f"{stage.stage_id}.yaml"
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(dump, f, allow_unicode=True, sort_keys=False)
    return load_stage(stage.stage_id)


def save_stage_from_yaml(raw_yaml: str) -> StageConfig:
    data = yaml.safe_load(raw_yaml)
    if not isinstance(data, dict):
        raise ValueError("Invalid YAML root: expected a mapping object")
    stage = _hydrate_stage_dict(data)
    return save_stage(stage)


def delete_stage(stage_id: str) -> bool:
    ensure_directories()

    target_path: Path | None = None
    for path in sorted(STAGES_DIR.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        if data.get("stage_id") == stage_id or path.stem == stage_id:
            target_path = path
            break

    if target_path is None or not target_path.exists():
        raise FileNotFoundError(f"Stage '{stage_id}' not found")

    target_path.unlink()
    return True


def resolve_stage_participants(stage: StageConfig, known_agent_ids: List[str]) -> List[str]:
    """
    Returns ordered list of agent_ids participating in this stage.
    Empty `stage.participating_agents` defaults to all resident agents (backward compatible).
    """
    if not stage.participating_agents:
        return list(known_agent_ids)
    known_set = set(known_agent_ids)
    resolved: List[str] = []
    for aid in stage.participating_agents:
        if aid in known_set and aid not in resolved:
            resolved.append(aid)
    return resolved


ENGINE_EVALUATOR_PARAMS_CONTRACT: Dict[str, List[str]] = {
    "beauty_contest": ["multiplier", "duplicate_penalty", "eliminate_farthest"],
    "highest_bid": ["chip_key", "lot_name"],
    "second_price_auction": ["chip_key", "lot_name"],
    "majority_vote": ["eliminate_top"],
    "minority_win": [],
    "prisoners_dilemma": ["coop_label", "defect_label"],
    "answer_match": [
        "round",
        "ask_index",
        "round_scoped",
        "expected_by_agent",
        "skip_if_round_cleared",
        "skip_next_phase_on_round_clear",
        "answer_order",
        "fail_on_any_wrong",
        "fail_if_all_silent",
        "require_deduction_os",
    ],
    "none": ["round", "ask_index", "skip_if_round_cleared", "answer_order"],
}

_PRIVATE_STATE_KEYS = ("private_views", "private_hands", "private_info")


def format_engine_contract_for_prompt() -> str:
    """Returns a concise, machine-synchronized Engine Capability Contract for Master Screenwriter."""
    return (
        "【⚙️ 引擎确定性可执行契约（严禁臆造引擎未实现的字段！）】：\n"
        "- `beauty_contest` 支持的 evaluator_params：`multiplier`(浮点，默认0.8)、`duplicate_penalty`(bool 撞号判负)、`eliminate_farthest`(bool 淘汰最远者)\n"
        "- `highest_bid` / `second_price_auction` 支持：`chip_key`(筹码字段名，默认\"chips\")、`lot_name`(拍品名称)\n"
        "- `majority_vote` 支持：`eliminate_top`(bool 最高票淘汰)\n"
        "- `minority_win`：自动按 `choices` 分组判唯一最少人数选项获胜（无需额外参数）\n"
        "- `prisoners_dilemma` 支持：`coop_label`(默认\"合作\")、`defect_label`(默认\"背叛\")\n"
        "- `answer_match`（分轮/单轮真答案核验）支持：`round`(轮次整数)、`round_scoped`(bool)、`expected_by_agent`({agent_id: \"该角色本轮唯一正确答案\"})、`skip_if_round_cleared`(bool 本轮已破则跳过后续问询)、`answer_order`([agent_id顺序])、`fail_on_any_wrong`(bool)、`fail_if_all_silent`(bool)\n"
        "- **多轮私有视野/手牌物理隔离规范**：多轮换牌/换帽时，直接把新视野写在 `rule_mutation.state_mutations.private_views`（格式 `{agent_id: \"客观视野文本\"}`），引擎会自动做物理隔离定向投喂；**严禁**在多轮连胜局里用 `clue_registry.*.visible_on_mistake_count >= max_mistakes` 或依赖失误数来切换下一轮视野！\n"
        "- **多轮答案防误判规范**：若游戏含多轮或每人答案不同，必须在每个 `answer_match` 阶段填写 `evaluator_params.expected_by_agent`（或 `standard_answer.round_answers`），**绝不可**只在 `standard_answer.code` 写拼接总览字符串（如 `R1:a=红 | R2:b=蓝`）！"
    )


def validate_stage(stage: StageConfig, known_agent_ids: List[str]) -> StageValidationReport:
    errors: List[str] = []
    warnings: List[str] = []

    known_set = set(known_agent_ids)
    unknown_participants = [aid for aid in stage.participating_agents if aid not in known_set]
    if unknown_participants:
        errors.append(f"参演角色名单包含未知角色 ID：{', '.join(unknown_participants)}。")

    active_ids = resolve_stage_participants(stage, known_agent_ids)
    active_set = set(active_ids)
    if len(active_ids) < 2:
        errors.append("每场剧本至少需要指定 2 位参演 AI 角色。")

    is_escape_room = stage.game_format.value == "escape_room"
    is_custom_fw = stage.game_format.value == "custom_framework"
    init_state = stage.initial_custom_state or {}
    total_rounds_cfg = 0
    try:
        total_rounds_cfg = int(init_state.get("total_rounds") or 0)
    except (TypeError, ValueError):
        total_rounds_cfg = 0

    if is_escape_room:
        if not stage.standard_answer.code.strip():
            errors.append("经典密室模式下，标准答案 code 不能为空。")
        if not stage.standard_answer.required_milestones:
            errors.append("经典密室模式下，至少需要设置 1 个 required_milestones 以防止无解死锁。")
    else:
        # True IQ / Variety Game formats: ZERO forced milestones & ZERO forced static passcodes!
        if stage.standard_answer.require_answer_match:
            has_phase_expected = any(
                isinstance((p.evaluator_params or {}).get("expected_by_agent"), dict)
                and bool((p.evaluator_params or {}).get("expected_by_agent"))
                for p in stage.custom_phases
            )
            has_any_ans = bool(
                stage.standard_answer.code.strip()
                or stage.standard_answer.accepted_answers
                or any(v for v in stage.standard_answer.round_answers.values())
                or has_phase_expected
            )
            if not has_any_ans:
                errors.append("已开启确定性答案核验 (require_answer_match=true)，请至少填写标准答案 code、accepted_answers、round_answers 或阶段 evaluator_params.expected_by_agent。")

    # ---- Deep Custom Framework & Multi-Round Contract Linting ----
    if is_custom_fw and not stage.custom_phases:
        errors.append("自由自定义框架模式 (custom_framework) 的 custom_phases 不能为空，请至少编排 1 个执行阶段。")

    seen_phase_ids = set()
    covered_rounds = set()
    answer_match_phase_count = 0

    def _audit_private_views_map(state_dict: Dict[str, Any], source_label: str) -> None:
        for pk in _PRIVATE_STATE_KEYS:
            if pk not in state_dict:
                continue
            pv = state_dict.get(pk)
            if not isinstance(pv, dict):
                errors.append(f"{source_label} 中的 `{pk}` 必须是 `{ '{agent_id: 文本}' }` 字典格式，以便引擎执行物理隔离。")
                continue
            bad_ids = [str(k) for k in pv.keys() if str(k) not in active_set]
            if bad_ids:
                errors.append(f"{source_label} 中的 `{pk}` 包含未参演或未知角色 ID：{', '.join(bad_ids)}。")
            missing_ids = [aid for aid in active_ids if aid not in pv or not str(pv.get(aid) or "").strip()]
            if missing_ids:
                warnings.append(f"{source_label} 中的 `{pk}` 缺少以下参演角色的视野/手牌：{', '.join(missing_ids)}。")

    _audit_private_views_map(init_state, "initial_custom_state")

    sa_code_raw = (stage.standard_answer.code or "").strip()
    looks_like_composite_code = bool(sa_code_raw and ("|" in sa_code_raw or "=" in sa_code_raw))

    for idx, ph in enumerate(stage.custom_phases, start=1):
        pid = (ph.phase_id or "").strip()
        if not pid:
            errors.append(f"第 {idx} 个自定义阶段缺少 phase_id。")
        elif pid in seen_phase_ids:
            errors.append(f"自定义阶段 phase_id 重复：'{pid}'。")
        else:
            seen_phase_ids.add(pid)

        # Validate speakers
        bad_speakers = [s for s in ph.speakers if s != "all" and s not in active_set]
        if bad_speakers:
            errors.append(f"阶段 '{pid}' 的 speakers 包含无效或未参演角色 ID：{', '.join(bad_speakers)}。")

        ep = ph.evaluator_params or {}
        allowed_keys = set(ENGINE_EVALUATOR_PARAMS_CONTRACT.get(ph.evaluator, []))
        unknown_ep = [str(k) for k in ep.keys() if str(k) not in allowed_keys]
        if unknown_ep:
            warnings.append(
                f"阶段 '{pid}' (evaluator={ph.evaluator}) 写入了引擎未识别的参数：{', '.join(unknown_ep)}（不会生效；支持参数：{', '.join(sorted(allowed_keys)) or '无'}）。"
            )

        # Validate answer_order
        ans_order = ep.get("answer_order")
        if isinstance(ans_order, list):
            bad_order = [str(a) for a in ans_order if str(a) not in active_set]
            if bad_order:
                errors.append(f"阶段 '{pid}' 的 evaluator_params.answer_order 包含无效或未参演角色：{', '.join(bad_order)}。")

        # Track rounds
        r_no = ep.get("round")
        if r_no is not None:
            try:
                covered_rounds.add(int(r_no))
            except (TypeError, ValueError):
                errors.append(f"阶段 '{pid}' 的 evaluator_params.round 必须为正整数。")

        if ph.phase_type == "blind_submission":
            if ph.submission_mode == "numeric_bid" and ph.min_value >= ph.max_value:
                errors.append(f"阶段 '{pid}' 为数字竞价/报数模式，但 min_value ({ph.min_value}) >= max_value ({ph.max_value})。")
            if ph.submission_mode == "choice" and not ph.choices:
                errors.append(f"阶段 '{pid}' 为多选一暗箱模式 (choice)，但 choices 选项列表为空。")
            if ph.evaluator == "prisoners_dilemma" and len(ph.choices) < 2:
                warnings.append(f"阶段 '{pid}' 使用囚徒困境裁判 (prisoners_dilemma)，建议在 choices 中提供 2 个明确选项（如合作/背叛）。")

            if ph.evaluator == "answer_match" or ph.submission_mode == "silent_or_answer":
                answer_match_phase_count += 1
                eba = ep.get("expected_by_agent")
                if isinstance(eba, dict) and eba:
                    bad_eba = [str(k) for k in eba.keys() if str(k) not in active_set]
                    if bad_eba:
                        errors.append(f"阶段 '{pid}' 的 expected_by_agent 包含未参演或未知角色：{', '.join(bad_eba)}。")
                    empty_eba = [str(k) for k, v in eba.items() if not str(v or "").strip()]
                    if empty_eba:
                        errors.append(f"阶段 '{pid}' 的 expected_by_agent 中以下角色标准答案为空：{', '.join(empty_eba)}。")
                    miss_eba = [aid for aid in active_ids if aid not in eba]
                    if miss_eba:
                        warnings.append(f"阶段 '{pid}' 的 expected_by_agent 尚未覆盖参演角色：{', '.join(miss_eba)}（若该角色作答将回退到顶层标准答案）。")
                else:
                    has_fallback_ans = bool(
                        sa_code_raw
                        or stage.standard_answer.accepted_answers
                        or any(v for v in stage.standard_answer.round_answers.values())
                    )
                    if not has_fallback_ans:
                        errors.append(f"阶段 '{pid}' 启用了答案核验，但既未配置 evaluator_params.expected_by_agent，也未填写 standard_answer！")
                    elif looks_like_composite_code and not stage.standard_answer.round_answers:
                        errors.append(
                            f"阶段 '{pid}' 未配置 evaluator_params.expected_by_agent，而 standard_answer.code 看起来是多轮拼接摘要（\"{sa_code_raw[:48]}\"），运行时会导致玩家正确作答被误判为 ANSWER_WRONG！"
                        )

            if total_rounds_cfg > 1 and ph.stop_if_verified:
                if r_no is None or (isinstance(r_no, int) and r_no < total_rounds_cfg):
                    warnings.append(
                        f"阶段 '{pid}' 在多轮局（total_rounds={total_rounds_cfg}）中开启了 stop_if_verified=true，可能导致提前终止后续轮次；若只想跳过本轮剩余问询，请改用 evaluator_params.skip_if_round_cleared=true。"
                    )

        if ph.phase_type == "rule_mutation":
            _audit_private_views_map(ph.state_mutations or {}, f"阶段 '{pid}' (state_mutations)")

    if total_rounds_cfg > 1 and is_custom_fw:
        effective_rounds = len(covered_rounds) if covered_rounds else answer_match_phase_count
        if effective_rounds < total_rounds_cfg:
            errors.append(
                f"initial_custom_state 设定了 total_rounds={total_rounds_cfg} 轮，但 custom_phases 中仅覆盖了 {effective_rounds} 轮判定阶段，游戏无法完成全部轮次。"
            )

    # Check milestones are reachable via valid non-trap actions (only when milestones are configured)
    unlockable = {
        a.unlocks_milestone
        for a in stage.valid_actions_map.values()
        if a.unlocks_milestone and not a.is_trap
    }
    for ms in stage.standard_answer.required_milestones:
        if ms not in unlockable:
            errors.append(f"必解里程碑 '{ms}' 没有任何非陷阱的合法动作可以解锁。")

    # Check trap references
    for tid, trap in stage.blunder_traps.items():
        action = stage.valid_actions_map.get(trap.action_id)
        if not action:
            errors.append(f"陷阱 '{tid}' 引用的 action_id '{trap.action_id}' 不在 valid_actions_map 中。")
        elif not action.is_trap:
            warnings.append(f"动作 '{trap.action_id}' 被陷阱 '{tid}' 引用，但 is_trap 未设为 true。")

    # Check clue owners, dynamic grants, and canary uniqueness
    canaries = set()
    owners_covered = set()
    truth_count = 0
    fake_count = 0
    dynamic_count = 0
    canary_isolation_ok = True

    granted_by_actions = set()
    for aid, act in stage.valid_actions_map.items():
        for gcid in act.grants_clue_ids:
            if gcid not in stage.clue_registry:
                errors.append(f"动作 '{aid}' 配置了 grants_clue_ids '{gcid}'，但该线索不在 clue_registry 中。")
            else:
                granted_by_actions.add(gcid)

    for cid, clue in stage.clue_registry.items():
        if clue.acquisition == "initial":
            if not clue.owner or clue.owner not in known_set:
                errors.append(f"开局线索 '{cid}' 的持有者 '{clue.owner}' 不在常驻角色名单中。")
            elif clue.owner not in active_set:
                warnings.append(f"开局线索 '{cid}' 分配给了未参演本局的角色 '{clue.owner}'，本局不会发放。")
            else:
                owners_covered.add(clue.owner)
        else:
            dynamic_count += 1
            if clue.owner and clue.owner not in known_set:
                errors.append(f"动态线索 '{cid}' 指定了无效角色 ID '{clue.owner}'。")
            if cid not in granted_by_actions:
                warnings.append(
                    f"动态发现线索 '{cid}' ({clue.acquisition}) 尚未绑定到任何动作的 grants_clue_ids，局中可能无法触发获得。"
                )

        if not clue.canary_token:
            canary_isolation_ok = False
            errors.append(f"线索 '{cid}' 缺少金丝雀防泄漏标识码 (canary_token)。")
        elif clue.canary_token in canaries:
            canary_isolation_ok = False
            errors.append(f"线索 '{cid}' 的金丝雀标识码重复：{clue.canary_token}。")
        else:
            canaries.add(clue.canary_token)

        if clue.is_truth:
            truth_count += 1
            if not is_escape_room:
                for spoonfeed in ("100%确定", "100%必然", "严格证明", "必为相反色", "必然自证", "必为红帽", "必为蓝帽"):
                    if spoonfeed in clue.content:
                        warnings.append(
                            f"防喂饭提示：线索 '{cid}' 包含预写推理词「{spoonfeed}」，建议只保留客观视野/数值，把推理过程交给大模型现场自由发挥！"
                        )
                        break
        else:
            fake_count += 1
            for spoiler_word in ("实为假线索", "实为诱饵", "误导性", "恶作剧假线索", "实为过时", "陷阱流言", "假诱饵"):
                if spoiler_word in clue.content:
                    warnings.append(
                        f"假线索 '{cid}' 正文包含自我剧透词「{spoiler_word}」，可能导致演员直接看穿而不踩坑，建议改成看似权威的逼真表述。"
                    )
                    break

        # Ensure clue content doesn't accidentally contain another clue's canary
        for other_cid, other_clue in stage.clue_registry.items():
            if other_cid != cid and other_clue.canary_token and other_clue.canary_token in clue.content:
                canary_isolation_ok = False
                errors.append(f"物理隔离自检失败：线索 '{cid}' 文本中混入了 '{other_cid}' 的金丝雀标识！")

        # Audit visible_on_mistake_count gating traps
        if clue.visible_on_mistake_count is not None:
            if clue.visible_on_mistake_count >= stage.max_mistakes:
                has_pv_backup = any(
                    any(pk in (ph.state_mutations or {}) for pk in _PRIVATE_STATE_KEYS)
                    for ph in stage.custom_phases
                    if ph.phase_type == "rule_mutation"
                )
                msg_dead = (
                    f"线索 '{cid}' 设置了 visible_on_mistake_count={clue.visible_on_mistake_count}，"
                    f"但 max_mistakes={stage.max_mistakes}（达到该失误数前已团灭，此线索永远不会通过失误数触发）。"
                )
                if has_pv_backup:
                    warnings.append(msg_dead + "（检测到已在 rule_mutation 中配置 private_views，建议清空此线索的触发失误数以免混淆）")
                else:
                    errors.append(msg_dead + "请调低触发失误数、改为全轮可见(null)，或改用 rule_mutation.state_mutations.private_views 分轮投喂。")
            elif clue.visible_on_mistake_count > 0 and total_rounds_cfg > 1:
                warnings.append(
                    f"线索 '{cid}' 依赖 visible_on_mistake_count={clue.visible_on_mistake_count} 触发，但本局为 {total_rounds_cfg} 轮赛制（连胜通关时失误数始终为 0）；多轮换视野请改用 rule_mutation.state_mutations.private_views。"
                )

    dist_mode = stage.clue_distribution_mode.value
    if dist_mode == "pre_assigned":
        missing_owners = [aid for aid in active_ids if aid not in owners_covered]
        if missing_owners:
            warnings.append(f"开局发底牌模式下，以下参演角色尚未分配开局私有线索：{', '.join(missing_owners)}。")
    elif dist_mode == "action_discovered" and dynamic_count == 0 and len(stage.clue_registry) > 0:
        warnings.append("当前为「交互探索解锁」模式，但注册表中没有设置 acquisition=action_private/action_public 的动态线索。")

    if is_escape_room and fake_count == 0 and dist_mode != "pure_rule_deduction" and len(stage.clue_registry) > 0:
        warnings.append("本关没有配置假线索 (is_truth=false)，可能降低出糗与纠错戏剧张力。")

    if not stage.forbidden_prop_terms:
        warnings.append("未配置 forbidden_prop_terms，跨期记忆脱敏过滤器将仅依赖关卡标题与答案码。")
    if len((stage.story_background or "").strip()) < 30:
        warnings.append("story_background（场景背景）偏空，建议用 80~200 字精炼交代核心空间奇观与对局氛围。")
    if not stage.public_rules:
        warnings.append("未配置 public_rules（极简核心规则清单），主持人开场将按默认模板兜底宣读。")
    if is_escape_room and not stage.hidden_rules:
        warnings.append("未配置 hidden_rules（可挖掘隐藏法则），建议补充 1~3 条可通过向阿卡夏提问或自主推理发掘的深层规则。")

    if stage.stage_mode.value == "versus":
        if len(stage.factions) < 2:
            errors.append("阵营对抗模式 (versus) 必须配置至少 2 个阵营 (factions)。")
        else:
            assigned = []
            for fid, fdef in stage.factions.items():
                assigned.extend(fdef.members)
            if len(assigned) != len(set(assigned)):
                errors.append("阵营配置中存在同一角色被分配至多个阵营的冲突。")
            missing_faction = [aid for aid in active_ids if aid not in assigned]
            if missing_faction:
                errors.append(f"阵营对抗模式缺少以下参演角色的阵营归属：{', '.join(missing_faction)}。")

    return StageValidationReport(
        stage_id=stage.stage_id,
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        canary_isolation_ok=canary_isolation_ok,
        summary={
            "game_format": stage.game_format.value,
            "custom_phases_count": len(stage.custom_phases),
            "clue_distribution_mode": dist_mode,
            "participating_agents": active_ids,
            "participating_count": len(active_ids),
            "total_clues": len(stage.clue_registry),
            "truth_clues": truth_count,
            "fake_clues": fake_count,
            "dynamic_clues": dynamic_count,
            "total_actions": len(stage.valid_actions_map),
            "trap_actions": sum(1 for a in stage.valid_actions_map.values() if a.is_trap),
            "milestones_required": len(stage.standard_answer.required_milestones),
            "hidden_rules_count": len(stage.hidden_rules),
            "private_dm_limit_per_agent": stage.private_dm_limit_per_agent,
            "scene_props_count": len(stage.scene_props),
            "require_answer_match": stage.standard_answer.require_answer_match,
            "schema_version": stage.schema_version,
        },
    )
