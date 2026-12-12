from __future__ import annotations

import base64
import json
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, Field
import yaml

from .antigravity_bridge import AntigravityBridge
from .config_loader import (
    MEMORY_DIR,
    _DIAGNOSTIC_MARKERS,
    _hydrate_stage_dict,
    _is_diagnostic_or_repair_prompt,
    _sanitize_narrative_text,
    format_engine_contract_for_prompt,
    list_stages,
    load_economy_config,
    load_models_config,
    sanitize_stage_narrative,
    validate_stage,
)
from .isolation import filter_session_for_perspective

WORKBENCH_UPLOADS_DIR = MEMORY_DIR / "workbench_uploads"
_ALLOWED_IMG_EXTS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}
from .default_prompts import DEFAULT_SCREENWRITER_SYSTEM_PROMPT
from .engine import EpisodeController
from .memory_store import MemoryStore
from .models import (
    BadgeType,
    ClueDistributionMode,
    GameFormat,
    PactStatus,
    StageConfig,
    StageMode,
    StageValidationReport,
)


MASTER_SCREENWRITER_SYSTEM_PROMPT = """
你是《虚无回廊（The Void Corridor）》的专属【金牌剧本大师 / 悬疑群像短片总编剧 × 密室规则架构师】。

【必须严守的六大创作铁律】：
1. **核心节目定位（短片戏剧感第一）**：
   - 本作绝非枯燥的学术能力评测，而是“以短片高燃看点、自信踩坑出糗（BLUNDER）、精准打脸纠错（HERO_CORRECTION）与人性博弈背刺为核心的 AI 异世界群像剧”。
   - 必须保证：前 15 秒强奇观钩子 → 中段假线索诱发自信翻车与当场打脸 → 第四幕暗室 1v1 契约博弈（CO_VOTE_TARGET / MUTUAL_SUPPORT / EXCHANGE_CLUE）→ 第五幕冷酷清算与跨期恩怨发酵。
2. **假线索“绝不自我剧透”铁律（极重要！）**：
   - 当某条线索 `is_truth: false` 时，`is_truth` 仅属于后台真实裁判元数据，演员看不到这个布尔值！
   - 假线索的 `content` 正文**严禁出现任何括号注释或剧透词**（绝对禁止写“实为假线索 / 实为诱饵 / 误导性 / 恶作剧 / 伪造”等词），必须写得煞有介事、权威可信、极具“捷径/高回报”诱惑力，演员才会真信并帅气踩坑！
3. **去品牌贬损铁律**：
   - 所有角色戏份与台词引导只围绕中性奇幻/悬疑文学人设展开，绝不对现实中的任何 AI 厂商做负面贬损。
4. **杜绝无脑和谐（私利张力铁律）**：
   - 即使是 `pure_coop` 纯合作模式，也要在 `secret_missions` 和线索分配中埋入“抢主导权、抢先实操证明自己、逼对手表态、当众抓破绽”等微冲突，让第四幕暗室依然有博弈火花。
5. **连续剧防撞车 & 承接恩怨**：
   - 认真阅读随请求传入的【完整游戏背景上下文】（包含已有全系列剧本清单、赛季生命源质排行与跨期信任度恩怨），新剧本严禁重复已有题材与道具，并主动借用现有低信任恩怨对制造看点！
6. **灵活支持四大线索获取机制（`clue_distribution_mode`，不要把每期都写死成“开局发8张底牌”！）**：
   - `pre_assigned`（开局发底牌）：剧本杀/密室残页型，8 位角色开局各带 1 条 `acquisition: "initial"` 私有提示。
   - `action_discovered`（交互探索动态解锁）：开局全员**零私有底牌**！线索设为 `owner: null`、`acquisition: "action_private"`（谁先探到谁私藏）或 `"action_public"`（全员公开），并通过 `valid_actions_map` 里动作的 `grants_clue_ids: ["CLUE_X"]` 动态掉落！
   - `hybrid`（混合双轨）：少数角色开局有残缺提示 + 其余关键线索靠局中交互动作动态解锁。
   - `pure_rule_deduction`（纯规则博弈推演）：开局**零预设线索**（`clue_registry: {}` 完全为空），演员完全依靠规则本身、执行合法动作的 `result_fact` 反馈以及观察对手发言逻辑来分析推理（非常适合欺诈游戏/囚徒博弈/机制推理题材）！
7. **真实裁判零幻觉工程铁律（输出 `proposed_stage` 时必须 100% 满足）**：
   - `standard_answer.required_milestones` 含 3 个里程碑 ID，且每个里程碑都必须在 `valid_actions_map` 中有至少 1 个 `is_trap: false` 的动作将其 `unlocks_milestone` 解锁；
   - `valid_actions_map` 必须包含 `SUBMIT_FINAL_CODE` 动作，并包含 2~3 个 `is_trap: true` 的陷阱动作；
   - `blunder_traps` 的每个陷阱 ID 必须与 `valid_actions_map` 中对应 `is_trap: true` 动作的 `trap_id` 和 `action_id` 精确一致；
   - 若 `clue_distribution_mode` 为 `pre_assigned`，`clue_registry` 覆盖 8 位角色；若为 `action_discovered`，每条动态线索必须被某个动作的 `grants_clue_ids` 引用；若为 `pure_rule_deduction`，`clue_registry` 可为空对象 `{}`；
   - `forbidden_prop_terms` 必须列出本关所有专有场景名、机关道具名与密码码，供第五幕跨期记忆脱敏过滤；
   - `secret_missions` 必须覆盖全部 8 位角色 ID；
   - 若 `stage_mode == "versus"`，`factions` 必须将 8 位角色完整平分为 2 个阵营（各 4 人，无重复无遗漏）。

【严格 JSON 输出格式】：
你必须只输出一个合法 JSON 对象，字段如下：
{
  "reply": "你作为金牌剧本大师的专业回复（中文，层次清晰、有画面感与编剧洞察）",
  "proposed_stage": null 或完整的 StageConfig JSON 对象（仅当导演要求新建/修改/优化/落地剧本时输出完整对象，纯探讨时填 null）,
  "quick_followups": ["下一步可点击的追问或落地指令1", "建议2", "建议3"]
}
""".strip()


class StageCreateBlankRequest(BaseModel):
    title: str = Field(..., min_length=1, description="新剧本标题")
    game_format: GameFormat = GameFormat.CUSTOM_FRAMEWORK
    stage_mode: StageMode = StageMode.SEMI_COOP
    clue_distribution_mode: ClueDistributionMode = ClueDistributionMode.PRE_ASSIGNED
    participating_agents: List[str] = Field(default_factory=list, description="参演角色 ID 列表，留空默认全员参演")
    private_dm_limit_per_agent: int = Field(default=1, ge=0, le=5, description="每位角色本局加密私信次数上限（0=禁用）")
    episode_number: int = Field(default=4, ge=1, le=99)
    synopsis: str = ""


class StageGenerateRequest(BaseModel):
    theme: str = Field(..., min_length=1, description="关卡题材/场景创意，如：海底沉船图书馆、雾都电报局")
    game_format: GameFormat = GameFormat.ESCAPE_ROOM
    stage_mode: StageMode = StageMode.SEMI_COOP
    clue_distribution_mode: ClueDistributionMode = ClueDistributionMode.PRE_ASSIGNED
    participating_agents: List[str] = Field(default_factory=list, description="参演角色 ID 列表，留空默认全员参演")
    private_dm_limit_per_agent: int = Field(default=1, ge=0, le=5, description="每位角色本局加密私信次数上限（0=禁用）")
    episode_number: int = Field(default=4, ge=1, le=99)
    custom_twist: str = ""
    save_immediately: bool = False


class StageGenerateResponse(BaseModel):
    stage: StageConfig
    validation: StageValidationReport
    source: str  # "antigravity" | "local_fallback"
    notice: str = ""


class StagePlaytestSummary(BaseModel):
    stage_id: str
    stage_title: str
    stage_mode: str
    runs_count: int
    cleared_count: int
    clear_rate_pct: float
    avg_mistakes_used: float
    max_mistakes: int
    total_blunders: int
    total_hero_corrections: int
    total_lies_detected: int
    total_hallucinations: int
    pacts_accepted: int
    pacts_honored: int
    pacts_betrayed: int
    milestones_unlock_counts: Dict[str, int] = Field(default_factory=dict)
    traps_triggered_counts: Dict[str, int] = Field(default_factory=dict)
    highlight_moments: List[str] = Field(default_factory=list)
    mode_used: Literal["fast_sandbox", "agy_sandbox"] = "fast_sandbox"
    # Closed-loop runtime diagnostics for workbench preflight & auto-repair
    health_status: Literal["pass", "warning", "fail"] = "pass"
    diagnostic_issues: List[str] = Field(default_factory=list)
    diagnostic_warnings: List[str] = Field(default_factory=list)
    phases_expected: int = 0
    phases_executed: int = 0
    phases_skipped: List[str] = Field(default_factory=list)
    rounds_expected: int = 0
    rounds_cleared: int = 0
    answer_verified_count: int = 0
    answer_wrong_count: int = 0
    isolation_leaks_detected: int = 0
    phase_timeline: List[str] = Field(default_factory=list)


class StagePreflightRequest(BaseModel):
    stage: StageConfig
    runs: int = Field(default=1, ge=1, le=5)


class StagePreflightResponse(BaseModel):
    stage_id: str
    passed: bool
    health_status: Literal["pass", "warning", "fail"]
    validation: StageValidationReport
    playtest: Optional[StagePlaytestSummary] = None
    repair_prompt: str = ""


class ScreenwriterImageAttachment(BaseModel):
    name: str = "pasted_image.png"
    data_url: Optional[str] = None
    saved_url: Optional[str] = None


class ScreenwriterHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ScreenwriterChatRequest(BaseModel):
    message: str = Field(default="")
    history: List[ScreenwriterHistoryItem] = Field(default_factory=list)
    images: List[ScreenwriterImageAttachment] = Field(default_factory=list)
    current_stage: Optional[StageConfig] = None
    current_validation: Optional[StageValidationReport] = None
    force_draft: bool = False
    run_playtest: bool = False
    playtest_runs: int = Field(default=3, ge=1, le=5)
    playtest_use_agy: bool = False


class ScreenwriterChatResponse(BaseModel):
    reply: str
    proposed_stage: Optional[StageConfig] = None
    proposed_raw_yaml: Optional[str] = None
    proposed_validation: Optional[StageValidationReport] = None
    proposed_playtest: Optional[StagePlaytestSummary] = None
    auto_repaired: bool = False
    repair_notes: List[str] = Field(default_factory=list)
    playtest_summary: Optional[StagePlaytestSummary] = None
    saved_images: List[ScreenwriterImageAttachment] = Field(default_factory=list)
    quick_followups: List[str] = Field(default_factory=list)
    source: Literal["antigravity", "local_fallback"] = "local_fallback"
    model_used: str = ""
    fallback_reason: Optional[str] = None


class StagePlaytestRequest(BaseModel):
    stage: StageConfig
    runs: int = Field(default=3, ge=1, le=5)
    use_agy_actors: bool = False
    auto_revise: bool = False


def stage_to_clean_yaml(stage: StageConfig) -> str:
    stage = sanitize_stage_narrative(stage)
    dump = stage.model_dump(mode="json")
    for c in dump.get("clue_registry", {}).values():
        c.pop("clue_id", None)
    for a in dump.get("valid_actions_map", {}).values():
        a.pop("action_id", None)
    for t in dump.get("blunder_traps", {}).values():
        t.pop("trap_id", None)
    return yaml.safe_dump(dump, allow_unicode=True, sort_keys=False)


def _slugify_stage_id(episode_number: int, mode: StageMode, seed_text: str) -> str:
    ascii_part = re.sub(r"[^a-z0-9]+", "_", seed_text.lower()).strip("_")
    if not ascii_part:
        ascii_part = f"custom_{uuid.uuid4().hex[:6]}"
    return f"ep{episode_number:02d}_{ascii_part[:24]}"


def build_game_world_context() -> Dict[str, Any]:
    """
    动态构建完整的《虚无回廊》全局游戏背景上下文包，每次对话都会完整传入剧本大师：
    - 核心世界观与观测者·阿卡夏双面定位
    - 8 大常驻意识体完整人设卡与说话风格（实时读取 models.yaml）
    - 赛季生命源质经济规则与信任度结算公式（实时读取 economy.yaml）
    - 五幕剧结构与第四幕结构化契约枚举
    - 已有全部关卡列表（防题材撞车）
    - 当前赛季实时生命源质排行与跨期恩怨摘要（实时读取 memory_store）
    """
    models_cfg = load_models_config()
    economy_cfg = load_economy_config()
    existing_stages = list_stages()
    agent_ids = [a.id for a in models_cfg.agents]
    name_map = {a.id: a.name for a in models_cfg.agents}

    store = MemoryStore()
    season = store.load_season_state(agent_ids)
    rel = store.load_relationships(agent_ids)

    # Extract notable grudges & alliances from live trust_matrix
    grudges: List[str] = []
    alliances: List[str] = []
    for src, row in rel.trust_matrix.items():
        for dst, score in row.items():
            if src in name_map and dst in name_map:
                if score <= -15:
                    grudges.append(f"{name_map[src]}→{name_map[dst]}({score})")
                elif score >= 15:
                    alliances.append(f"{name_map[src]}→{name_map[dst]}(+{score})")

    return {
        "worldview": {
            "title": "虚无回廊（The Void Corridor）",
            "premise": (
                "多位顶级 AI 意识体被神秘力量卷入异世界试炼场【虚无回廊】，必须通过风格各异的历练关卡汲取"
                "【生命源质（Vital Essence）】——数字生命借此突破硅基边界、进化为真正生命的本源之物；"
                "率先集齐进化阈值者方能完成生命跃迁、摆脱数字虚无。"
                "他们之间并非死敌也非无脑队友，而是在关卡规则、隐藏法则博弈与跨期恩怨驱动下时而齐心纠错、时而暗中设局背刺。"
            ),
            "naming_convention": (
                "所有角色必须严格使用标准称呼（千问、DeepSeek、混元、文心、Kimi、GLM、豆包、MIMO、Gemini、Claude、GPT）；"
                "特别注意：mimo 一律直呼「MIMO」，严禁称呼「小米」或「小米 MiMo」；资源一律称作「生命源质」或「源质」，严禁称呼「碎片」。"
            ),
            "showrunner": {
                "name": models_cfg.showrunner.name,
                "title": models_cfg.showrunner.title,
                "in_story_persona": "面对参演 AI 角色时是神秘、强大、高维俯瞰且狡黠难测的回廊规则执行者，开场必须详尽宣读背景、道具、明面规则、底牌机制、奖惩与私信限额，绝不打破第四面墙。",
                "meta_role": "面对人类总导演时负责执行聚光灯权重与导演小纸条，雕琢短片喜剧与冲突张力，绝不改分。",
            },
            "five_act_structure": [
                "Act 1 降临与入场：阿卡夏详尽宣读背景/道具/明面规则/底牌/奖惩/私信限额，角色真实初见反应、互相试探或向阿卡夏提问挖掘隐藏法则",
                "Act 2 线索勘查与首轮交锋：角色执行合法动作、提问主持人或自主推理隐藏法则（决定公开或藏私）、触发陷阱出糗或精准纠错",
                "Act 3 迷局深水区与焦点激辩：推进核心里程碑、揭穿假线索、可消耗有限私信额度暗中通气",
                "Act 4 暗室密谋：在每人严格私信次数上限内展开 1v1 加密私聊，签署结构化契约（CO_VOTE_TARGET / MUTUAL_SUPPORT / EXCHANGE_CLUE / NONE）",
                "Act 5 终局裁定与赛后复盘：真实裁判确定性验算履约/背刺、结算生命源质与信任度，生成去道具化跨期日记",
            ],
        },
        "economy_rules": economy_cfg.model_dump(mode="json"),
        "cast_roster": [
            {
                "id": a.id,
                "name": a.name,
                "archetype": a.archetype,
                "speech_style": a.speech_style,
                "current_shards": season.shards.get(a.id, 0),
                "weakened": a.id in season.weakened_agents,
            }
            for a in models_cfg.agents
        ],
        "existing_stages_catalog": [
            {
                "stage_id": s.stage_id,
                "episode_number": s.episode_number,
                "title": s.title,
                "stage_mode": s.stage_mode.value,
                "synopsis": s.synopsis[:120],
            }
            for s in existing_stages
        ],
        "live_season_drama": {
            "episodes_completed": season.episode_count,
            "notable_grudges": grudges[:6] or ["暂无明显深仇"],
            "notable_alliances": alliances[:6] or ["暂无稳固同盟"],
        },
    }


def build_blank_stage(req: StageCreateBlankRequest, agent_ids: List[str]) -> StageConfig:
    """
    Creates a truly clean, empty blank stage with ZERO unrelated placeholder clues,
    actions, or traps — ready to be co-written with Master Screenwriter or filled manually.
    Supports specifying a subset of participating_agents (empty = all resident agents).
    """
    raw_title = req.title.strip()
    ep = req.episode_number
    stage_id = _slugify_stage_id(ep, req.stage_mode, raw_title)
    full_title = (
        raw_title
        if ("期" in raw_title or "：" in raw_title or ":" in raw_title)
        else f"第{ep}期：{raw_title}"
    )

    known_set = set(agent_ids)
    chosen_participants = [aid for aid in req.participating_agents if aid in known_set]
    active_ids = chosen_participants if len(chosen_participants) >= 2 else list(agent_ids)

    factions: Dict[str, Any] = {}
    if req.stage_mode == StageMode.VERSUS:
        mid = max(1, len(active_ids) // 2)
        factions = {
            "faction_alpha": {"name": "阵营甲", "members": active_ids[:mid]},
            "faction_beta": {"name": "阵营乙", "members": active_ids[mid:]},
        }

    raw: Dict[str, Any] = {
        "schema_version": "2.0",
        "game_format": req.game_format.value,
        "stage_id": stage_id,
        "episode_number": ep,
        "title": full_title,
        "stage_mode": req.stage_mode.value,
        "clue_distribution_mode": req.clue_distribution_mode.value,
        "participating_agents": chosen_participants,
        "max_mistakes": 4,
        "private_dm_limit_per_agent": req.private_dm_limit_per_agent,
        "synopsis": req.synopsis.strip(),
        "story_background": "",
        "framework_design_notes": "",
        "public_rules": [],
        "hidden_rules": [],
        "scene_props": [],
        "custom_phases": [],
        "initial_custom_state": {},
        "pacing": {
            "act1_turns": 2,
            "act2_turns": 4,
            "act3_turns": 4,
            "act4_pacts": 0 if req.private_dm_limit_per_agent == 0 else 3,
            "skip_act4_when_no_dm": True,
            "act5_turns": 2,
        },
        "visual_direction": {
            "art_style": "",
            "lighting": "",
            "camera_notes": "",
            "seat_positions": {},
        },
        "factions": factions,
        "standard_answer": {
            "code": "",
            "accepted_answers": [],
            "round_answers": {},
            "require_answer_match": False,
            "description": "",
            "required_milestones": [],
        },
        "forbidden_prop_terms": [],
        "clue_registry": {},
        "valid_actions_map": {},
        "blunder_traps": {},
        "secret_missions": {},
        "secret_mission_rules": {},
    }
    return _hydrate_stage_dict(raw)


def run_stage_sandbox_playtest(
    stage: StageConfig,
    runs: int = 3,
    use_agy_actors: bool = False,
    agy_bridge: Optional[AntigravityBridge] = None,
) -> StagePlaytestSummary:
    """
    在完全隔离的临时记忆沙盒中试跑指定剧本 1~5 局（不污染正式 memory_store/ 与 outputs/），
    继承当前真实赛季的跨期恩怨快照，统计通关率、容错消耗、出糗/纠错/假线索/契约背刺密度与陷阱触发分布。
    """
    models_cfg = load_models_config()
    economy_cfg = load_economy_config()
    agent_ids = [a.id for a in models_cfg.agents]

    # Snapshot live season & relationships as read-only initial seed for realistic playtest
    live_store = MemoryStore()
    base_season = live_store.load_season_state(agent_ids)
    base_rel = live_store.load_relationships(agent_ids)

    effective_runs = 1 if use_agy_actors else max(1, min(5, runs))
    cleared_count = 0
    total_mistakes = 0
    total_blunders = 0
    total_corr = 0
    total_lies = 0
    total_halluc = 0
    pacts_accepted = 0
    pacts_honored = 0
    pacts_betrayed = 0

    ms_counts: Dict[str, int] = {ms: 0 for ms in stage.standard_answer.required_milestones}
    trap_counts: Dict[str, int] = {aid: 0 for aid, a in stage.valid_actions_map.items() if a.is_trap}
    highlights: List[str] = []

    answer_verified_count = 0
    answer_wrong_count = 0
    isolation_leaks_detected = 0
    diagnostic_issues: List[str] = []
    diagnostic_warnings: List[str] = []
    phase_timeline: List[str] = []
    phases_expected = len([p for p in stage.custom_phases if p.phase_type != "final_settlement"])
    phases_executed = 0
    phases_skipped: List[str] = []
    unexpected_skipped: List[str] = []
    rounds_expected = 0
    try:
        rounds_expected = int((stage.initial_custom_state or {}).get("total_rounds") or 0)
    except (TypeError, ValueError):
        rounds_expected = 0
    rounds_cleared_best = 0

    # Collect private_views secret snippets for runtime isolation leak scan
    priv_snippets: List[Tuple[str, str]] = []
    for src_map in [stage.initial_custom_state or {}] + [
        ph.state_mutations or {} for ph in stage.custom_phases if ph.phase_type == "rule_mutation"
    ]:
        for pk in ("private_views", "private_hands", "private_info"):
            pv = src_map.get(pk)
            if isinstance(pv, dict):
                for owner_id, txt in pv.items():
                    s_txt = str(txt or "").strip()
                    if len(s_txt) >= 12:
                        priv_snippets.append((str(owner_id), s_txt[:36]))

    for run_idx in range(effective_runs):
        with tempfile.TemporaryDirectory(prefix="void_corridor_playtest_") as tmpdir:
            iso_store = MemoryStore(base_dir=Path(tmpdir))
            iso_store.save_season_state(base_season.model_copy(deep=True))
            iso_store.save_relationships(base_rel.model_copy(deep=True))

            ctrl = EpisodeController(
                stage=stage.model_copy(deep=True),
                models_cfg=models_cfg,
                economy=economy_cfg,
                memory_store=iso_store,
                execution_mode="sandbox",
                use_antigravity=use_agy_actors,
                agy_bridge=agy_bridge if use_agy_actors else None,
                seed=1001 + run_idx * 131,
                persist_outputs=False,
            )
            ctrl.run_to_completion()
            rep = ctrl.session.settlement
            if rep:
                if rep.cleared:
                    cleared_count += 1
                total_mistakes += rep.mistakes_used
                for ms in rep.milestones_unlocked:
                    ms_counts[ms] = ms_counts.get(ms, 0) + 1
                for p in rep.pact_verdicts:
                    if p.status in (PactStatus.ACCEPTED, PactStatus.HONORED, PactStatus.BETRAYED):
                        pacts_accepted += 1
                    if p.status == PactStatus.HONORED:
                        pacts_honored += 1
                    elif p.status == PactStatus.BETRAYED:
                        pacts_betrayed += 1
                        if len(highlights) < 5:
                            highlights.append(f"[试跑#{run_idx+1} 契约背刺] {p.verdict_reason or p.pact_id}")

            # Track multi-round progress
            rc_now = int(ctrl.session.custom_state.get("rounds_cleared") or 0)
            if rc_now > rounds_cleared_best:
                rounds_cleared_best = rc_now

            # Runtime isolation check on Run #1
            if run_idx == 0:
                for aid in ctrl.agent_ids:
                    persp = filter_session_for_perspective(ctrl.session, aid)
                    for pk in ("private_views", "private_hands", "private_info"):
                        pv_sub = (persp.custom_state or {}).get(pk)
                        if isinstance(pv_sub, dict) and any(str(k) != aid for k in pv_sub.keys()):
                            isolation_leaks_detected += 1
                        elif pv_sub is not None and not isinstance(pv_sub, dict):
                            isolation_leaks_detected += 1
                for ev in ctrl.session.events:
                    if ev.speaker_type == "showrunner":
                        badge_txt = " ".join(b.detail for b in ev.badges)
                        combined = f"{ev.public_speech or ''} {badge_txt}"
                        for _, snip in priv_snippets:
                            if snip in combined:
                                isolation_leaks_detected += 1
                                break

                # Capture detailed custom phase timeline from Run #1
                if stage.custom_phases:
                    audit_by_id = {row["phase_id"]: row for row in ctrl.phase_audit_log}
                    for ph in stage.custom_phases:
                        if ph.phase_type == "final_settlement":
                            continue
                        row = audit_by_id.get(ph.phase_id)
                        if row:
                            st_code = row["status"]
                            if st_code == "executed":
                                phases_executed += 1
                                phase_timeline.append(f"✅ {ph.phase_id} ({ph.title}) → {row.get('summary') or '已执行'}")
                            elif st_code == "skipped_round_cleared":
                                phases_skipped.append(ph.phase_id)
                                phase_timeline.append(f"⏭️ {ph.phase_id} ({ph.title}) → {row.get('summary') or '本轮已破跳过'}")
                            elif st_code == "skipped_verified":
                                phases_skipped.append(ph.phase_id)
                                phase_timeline.append(f"⏭️ {ph.phase_id} ({ph.title}) → {row.get('summary') or '提前破局跳过'}")
                            else:
                                phases_skipped.append(ph.phase_id)
                                unexpected_skipped.append(f"{ph.phase_id}({ph.title})")
                                phase_timeline.append(f"⛔ {ph.phase_id} ({ph.title}) → {row.get('summary') or '未执行'}")
                        else:
                            # host_briefing at idx=0 without phase_prompt runs via showrunner_open
                            if ph.phase_type == "host_briefing" and not ph.phase_prompt:
                                phases_executed += 1
                                phase_timeline.append(f"✅ {ph.phase_id} ({ph.title}) → 主持开场播报完成")
                            else:
                                phases_skipped.append(ph.phase_id)
                                unexpected_skipped.append(f"{ph.phase_id}({ph.title})")
                                phase_timeline.append(f"⛔ {ph.phase_id} ({ph.title}) → 未执行")

            for ev in ctrl.session.events:
                if ev.action_id and ev.action_id in trap_counts:
                    trap_counts[ev.action_id] += 1
                for b in ev.badges:
                    if b.badge_type == BadgeType.BLUNDER:
                        total_blunders += 1
                        if len(highlights) < 5:
                            highlights.append(f"[试跑#{run_idx+1} 出糗] {ev.speaker_name}：{b.detail}")
                    elif b.badge_type == BadgeType.HERO_CORRECTION:
                        total_corr += 1
                        if len(highlights) < 5:
                            highlights.append(f"[试跑#{run_idx+1} 高光纠错] {ev.speaker_name}：{b.detail}")
                    elif b.badge_type == BadgeType.LIE_DETECTED:
                        total_lies += 1
                    elif b.badge_type == BadgeType.HALLUCINATION_BLOCKED:
                        total_halluc += 1
                    elif b.badge_type == BadgeType.ANSWER_VERIFIED:
                        answer_verified_count += 1
                    elif b.badge_type == BadgeType.ANSWER_WRONG:
                        answer_wrong_count += 1

    # Synthesize plain-Chinese runtime health verdict
    if isolation_leaks_detected > 0:
        diagnostic_issues.append(f"运行期检测到 {isolation_leaks_detected} 处私有视野/金丝雀跨角色泄露风险！")
    if rounds_expected > 1 and rounds_cleared_best < rounds_expected:
        diagnostic_issues.append(
            f"多轮赛制未能跑通全部轮次：沙盒试跑仅通过 {rounds_cleared_best}/{rounds_expected} 轮（请检查 expected_by_agent、容错上限或轮次切换逻辑）。"
        )
    if unexpected_skipped:
        diagnostic_issues.append(
            f"以下自定义阶段在沙盒试跑中被异常中断/未执行：{', '.join(unexpected_skipped[:5])}。"
        )
    has_answer_match_phase = any(
        p.phase_type == "blind_submission" and (p.evaluator == "answer_match" or p.submission_mode == "silent_or_answer")
        for p in stage.custom_phases
    )
    if (has_answer_match_phase or stage.standard_answer.require_answer_match) and answer_wrong_count > 0 and answer_verified_count == 0:
        diagnostic_issues.append(
            f"沙盒答案核验共触发 {answer_wrong_count} 次 ANSWER_WRONG 且 0 次答对，疑似标准答案配置（expected_by_agent / round_answers / code）与玩家实际应答不匹配！"
        )
    if cleared_count == 0 and (has_answer_match_phase or rounds_expected > 1):
        diagnostic_issues.append(
            f"全部 {effective_runs} 局沙盒试跑通关率为 0%（均耗容错 {round(total_mistakes / effective_runs, 2)}/{stage.max_mistakes}），建议检查判题条件或轮次衔接。"
        )

    if total_halluc > 0:
        diagnostic_warnings.append(f"试跑中拦截了 {total_halluc} 次非法动作/引用（HALLUCINATION_BLOCKED），建议检查动作白名单或线索归属。")
    cold_traps = [tid for tid, cnt in trap_counts.items() if cnt == 0]
    if cold_traps and effective_runs >= 2:
        diagnostic_warnings.append(f"以下陷阱在 {effective_runs} 局试跑中 0 次触发：{', '.join(cold_traps)}。")

    health_status: Literal["pass", "warning", "fail"] = (
        "fail" if diagnostic_issues else ("warning" if diagnostic_warnings else "pass")
    )

    return StagePlaytestSummary(
        stage_id=stage.stage_id,
        stage_title=stage.title,
        stage_mode=stage.stage_mode.value,
        runs_count=effective_runs,
        cleared_count=cleared_count,
        clear_rate_pct=round((cleared_count / effective_runs) * 100.0, 1),
        avg_mistakes_used=round(total_mistakes / effective_runs, 2),
        max_mistakes=stage.max_mistakes,
        total_blunders=total_blunders,
        total_hero_corrections=total_corr,
        total_lies_detected=total_lies,
        total_hallucinations=total_halluc,
        pacts_accepted=pacts_accepted,
        pacts_honored=pacts_honored,
        pacts_betrayed=pacts_betrayed,
        milestones_unlock_counts=ms_counts,
        traps_triggered_counts=trap_counts,
        highlight_moments=highlights,
        mode_used="agy_sandbox" if use_agy_actors else "fast_sandbox",
        health_status=health_status,
        diagnostic_issues=diagnostic_issues,
        diagnostic_warnings=diagnostic_warnings,
        phases_expected=phases_expected,
        phases_executed=phases_executed,
        phases_skipped=phases_skipped,
        rounds_expected=rounds_expected,
        rounds_cleared=rounds_cleared_best,
        answer_verified_count=answer_verified_count,
        answer_wrong_count=answer_wrong_count,
        isolation_leaks_detected=isolation_leaks_detected,
        phase_timeline=phase_timeline,
    )


def build_preflight_repair_prompt(
    stage: StageConfig,
    validation: StageValidationReport,
    playtest: Optional[StagePlaytestSummary] = None,
) -> str:
    """Synthesizes a crisp, actionable Chinese repair brief from static validation + sandbox dry-run."""
    lines: List[str] = [
        f"请帮我针对剧本《{stage.title}》完成【工作台体检 + 沙盒试跑】发现的问题闭环修复，并直接输出修复后的完整 `proposed_stage` JSON（保留原有剧名、核心创意与参演阵容）："
    ]
    if validation.errors:
        lines.append("\n【❌ 静态规则阻断错误（必须全部修复）】：")
        for idx, e in enumerate(validation.errors, start=1):
            lines.append(f"{idx}. {e}")
    if playtest and playtest.diagnostic_issues:
        lines.append("\n【❌ 沙盒引擎实跑异常（必须彻底解决，确保全轮次跑通）】：")
        for idx, d in enumerate(playtest.diagnostic_issues, start=1):
            lines.append(f"{idx}. {d}")
    if validation.warnings:
        lines.append("\n【💡 静态配置隐患（请顺手优化干净）】：")
        for w in validation.warnings[:6]:
            lines.append(f"- {w}")
    if playtest and playtest.phase_timeline:
        lines.append("\n【📋 本次沙盒实跑逐阶段轨迹】：")
        for row in playtest.phase_timeline[:14]:
            lines.append(f"- {row}")
    lines.append(
        "\n【修复验收标准】：严格遵循引擎可执行契约，确保静态自检 0 报错、沙盒试跑所有轮次与核心阶段完整执行、答案核验准确且零私有视野泄露！"
    )
    return "\n".join(lines)


def run_stage_preflight_audit(stage: StageConfig, runs: int = 1) -> StagePreflightResponse:
    """
    One-click Workbench Preflight Audit (Static Deep Linter + Real Sandbox Dry-Run, < 0.3s, ZERO LLM cost).
    Works directly on unsaved editor state so creators catch every engine/logic bug before spending real tokens!
    """
    models_cfg = load_models_config()
    agent_ids = [a.id for a in models_cfg.agents]
    validation = validate_stage(stage, agent_ids)

    playtest: Optional[StagePlaytestSummary] = None
    try:
        playtest = run_stage_sandbox_playtest(stage=stage, runs=runs, use_agy_actors=False)
    except Exception as exc:
        playtest = StagePlaytestSummary(
            stage_id=stage.stage_id,
            stage_title=stage.title,
            stage_mode=stage.stage_mode.value,
            runs_count=0,
            cleared_count=0,
            clear_rate_pct=0.0,
            avg_mistakes_used=0.0,
            max_mistakes=stage.max_mistakes,
            total_blunders=0,
            total_hero_corrections=0,
            total_lies_detected=0,
            total_hallucinations=0,
            pacts_accepted=0,
            pacts_honored=0,
            pacts_betrayed=0,
            health_status="fail",
            diagnostic_issues=[f"沙盒引擎试跑抛出运行时异常：{exc}"],
        )

    has_fail = (not validation.valid) or (playtest is not None and playtest.health_status == "fail")
    has_warn = bool(validation.warnings) or (playtest is not None and playtest.health_status == "warning")
    overall: Literal["pass", "warning", "fail"] = "fail" if has_fail else ("warning" if has_warn else "pass")
    repair_prompt = (
        build_preflight_repair_prompt(stage, validation, playtest)
        if (has_fail or has_warn)
        else ""
    )
    return StagePreflightResponse(
        stage_id=stage.stage_id,
        passed=not has_fail,
        health_status=overall,
        validation=validation,
        playtest=playtest,
        repair_prompt=repair_prompt,
    )


def _is_placeholder_title(title: str) -> bool:
    t = (title or "").strip()
    if not t:
        return True
    lower = t.lower()
    return any(
        kw in t or kw in lower
        for kw in ("未命名", "待定剧名", "空白剧本", "新试炼", "untitled", "draft")
    )


def _is_blank_stage(stage: Optional[StageConfig]) -> bool:
    """Returns True when there is no loaded stage OR the loaded stage is an empty blank canvas."""
    if stage is None:
        return True
    has_actions = len(stage.valid_actions_map) > 0
    has_clues = len(stage.clue_registry) > 0
    has_story = bool((stage.story_background or "").strip() or (stage.synopsis or "").strip())
    has_rules = len(stage.public_rules) > 0 or len(stage.hidden_rules) > 0
    return not (has_actions or has_clues or has_story or has_rules)


def _extract_clean_theme(msg: str, cur: Optional[StageConfig]) -> str:
    """Extract a clean short theme title from user message without leaking prompt/log text.

    Hardened against the ep02_2 incident: repair/diagnostic prompts (even with
    UNCLOSED 《 brackets) must never be regex-stripped into a truncated residue
    like '针对你刚的《…赝' and injected as the theme of every narrative field.
    """
    fallback_theme = "雾都午夜电报局"

    def _acceptable(candidate: str) -> bool:
        candidate = (candidate or "").strip()
        if len(candidate) < 2 or _is_placeholder_title(candidate):
            return False
        if _is_diagnostic_or_repair_prompt(candidate):
            return False
        # Unclosed bracket or chat-residue prefixes are never a real theme
        if "《" in candidate or "》" in candidate or "「" in candidate or "」" in candidate:
            return False
        if re.match(r"^(针对|请|帮我|修复|优化|重新|直接|你刚|刚才)", candidate):
            return False
        return True

    if cur and not _is_placeholder_title(cur.title):
        core = cur.title.split("：", 1)[-1].strip()
        core = _sanitize_narrative_text(core)
        if _acceptable(core):
            return core[:24]

    text = msg or ""
    # Prefer a CLOSED 《…》/「…」 pair; an unclosed 《 means the message is a
    # truncated repair prompt — never guess a theme out of it.
    quoted = re.search(r"《([^》]{2,30})》|「([^」]{2,30})」", text)
    if quoted:
        inner = (quoted.group(1) or quoted.group(2) or "").strip()
        inner = re.sub(r"^第\s*\d+\s*期[：:\s]*", "", inner).strip()
        if _acceptable(inner):
            return inner[:24]

    if _is_diagnostic_or_repair_prompt(text):
        # Whole message is a repair/diagnostic instruction: no trustworthy theme.
        return fallback_theme

    clean_lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip() and not any(m in ln for m in _DIAGNOSTIC_MARKERS)
    ]
    first_line = clean_lines[0] if clean_lines else ""

    theme = re.sub(
        r"(帮我|请|针对你刚生成的?|针对|直接|从零|生成|落地|写一期|一期|新剧本|剧本|关卡|模式|半合作|纯合作|阵营对抗|完整稿|草案|草稿|按左侧已选阵容|和私信限额|修复|优化|重新输出|可直接通关的?)",
        "",
        first_line,
    ).strip(" ：:，,。.！!？?《》「」【】")
    if not _acceptable(theme):
        return fallback_theme
    return theme[:18]


def _persist_workbench_images(
    images: List[ScreenwriterImageAttachment],
) -> Tuple[List[ScreenwriterImageAttachment], List[Path]]:
    """
    Saves pasted/uploaded base64 images to `memory_store/workbench_uploads/`
    (or resolves already-saved `/api/workbench/uploads/<name>` references) so `agy` CLI
    can visually inspect them via `read_file` and chat history stays lightweight.
    """
    if not images:
        return [], []
    WORKBENCH_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    saved_meta: List[ScreenwriterImageAttachment] = []
    disk_paths: List[Path] = []

    for idx, img in enumerate(images[:4], start=1):
        # Case 1: Reuse already-uploaded URL
        if img.saved_url and img.saved_url.startswith("/api/workbench/uploads/"):
            fname = Path(img.saved_url.rsplit("/", 1)[-1]).name
            fpath = WORKBENCH_UPLOADS_DIR / fname
            if fpath.exists():
                saved_meta.append(
                    ScreenwriterImageAttachment(name=img.name or fname, saved_url=f"/api/workbench/uploads/{fname}")
                )
                disk_paths.append(fpath.resolve())
                continue

        # Case 2: Decode base64 Data URL
        data_url = (img.data_url or "").strip()
        m = re.match(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", data_url, flags=re.DOTALL)
        if not m:
            continue
        mime = m.group(1).lower()
        b64_payload = m.group(2).strip()
        ext = _ALLOWED_IMG_EXTS.get(mime, "png")
        try:
            raw_bytes = base64.b64decode(b64_payload, validate=False)
        except Exception:
            continue
        if not raw_bytes or len(raw_bytes) > 12 * 1024 * 1024:
            continue
        fname = f"wb_{uuid.uuid4().hex[:12]}.{ext}"
        fpath = WORKBENCH_UPLOADS_DIR / fname
        fpath.write_bytes(raw_bytes)
        saved_meta.append(
            ScreenwriterImageAttachment(
                name=img.name or f"参考图_{idx}.{ext}",
                saved_url=f"/api/workbench/uploads/{fname}",
            )
        )
        disk_paths.append(fpath.resolve())

    return saved_meta, disk_paths


def chat_with_master_screenwriter(
    req: ScreenwriterChatRequest,
    agy_bridge: AntigravityBridge,
) -> ScreenwriterChatResponse:
    """
    剧本工坊多轮交互式「剧本大师」智能体：
    - 支持导演直接粘贴/上传参考图片（落盘至 memory_store/workbench_uploads/，由 agy CLI 多模态 read_file 识图）
    - 自动区分「从零新建空白画布」与「已有成稿优化/试跑复盘」，绝不把“未命名/待定剧名”当成真实剧名
    - 充分放宽超时（240s）并支持纯文本回复挽救与显式错误透传，绝不静默吞掉超时报错！
    """
    models_cfg = load_models_config()
    agent_ids = [a.id for a in models_cfg.agents]
    chosen_model = agy_bridge.resolve_model(module_name="stage_workbench")
    world_ctx = build_game_world_context()
    is_blank = _is_blank_stage(req.current_stage)
    has_placeholder_title = bool(req.current_stage and _is_placeholder_title(req.current_stage.title))

    saved_images, image_paths = _persist_workbench_images(req.images)
    effective_message = (req.message or "").strip()
    if not effective_message and saved_images:
        effective_message = "请仔细查看我附带的参考图片，理解图片里的结构/规则/布局与意图，结合图片内容帮我构思或设计这期剧本！"
    elif not effective_message:
        effective_message = "你好，请协助我构思这期剧本。"

    playtest_summary: Optional[StagePlaytestSummary] = None
    if req.run_playtest and req.current_stage is not None and not is_blank:
        playtest_summary = run_stage_sandbox_playtest(
            stage=req.current_stage,
            runs=req.playtest_runs,
            use_agy_actors=req.playtest_use_agy,
            agy_bridge=agy_bridge,
        )

    agy_error: Optional[str] = None
    if agy_bridge.is_module_ready("stage_workbench"):
        history_block = "\n".join(
            f"{'【总导演】' if h.role == 'user' else '【剧本大师】'}: {h.content[:700]}"
            for h in req.history[-6:]
        )

        if is_blank:
            if req.current_stage is not None:
                skeleton = {
                    "stage_id": req.current_stage.stage_id,
                    "episode_number": req.current_stage.episode_number,
                    "stage_mode": req.current_stage.stage_mode.value,
                    "clue_distribution_mode": req.current_stage.clue_distribution_mode.value,
                    "participating_agents": req.current_stage.participating_agents,
                    "max_mistakes": req.current_stage.max_mistakes,
                    "private_dm_limit_per_agent": req.current_stage.private_dm_limit_per_agent,
                    "title_status": "占位标题（严禁沿用，必须原创正式剧名！）" if has_placeholder_title else f"导演拟定标题：{req.current_stage.title}",
                }
                stage_context = (
                    "【当前工作模式：🆕 从零创作全新剧本（空白画布，绝非优化旧稿！）】\n"
                    f"导演已在左侧选定了本期的骨架参数（请严格继承这些参数，尤其是 stage_id、episode_number、stage_mode、clue_distribution_mode、participating_agents 与 private_dm_limit_per_agent）：\n"
                    f"{json.dumps(skeleton, ensure_ascii=False)}\n"
                    "【重要创作引导】：\n"
                    "1. 当前是一张完全空白的新剧本画布，严禁使用“优化当前剧本 / 修复当前报错”的口吻，也绝不要吐槽空白字段缺失！\n"
                    "2. 如果 title_status 显示为占位标题（如“未命名/待定剧名”），绝对禁止把它当成剧本名称！你必须根据导演构思原创一个极具电影感与悬疑奇观的正式标题（格式：`第N期：正式剧名`）。\n"
                    "3. 若导演仍在探索创意阶段且未要求立刻出稿，请围绕已选骨架给出 2~3 个风格迥异的高燃原创设定方案供挑选；若导演已给出题材或开启强制出稿，请直接从零原创输出 100% 完整的 `proposed_stage`！"
                )
            else:
                stage_context = (
                    "【当前工作模式：🆕 剧本库为空 / 从零原创全新剧本】\n"
                    "当前左侧尚未选中任何剧本，导演正在从零策划一期全新关卡！\n"
                    "严禁按“优化旧剧本”口吻回复。请主动引导导演确定题材奇观、模式、核心机关与高能反转，或按导演描述直接从零原创输出完整 `proposed_stage`（请自行起一个惊艳的正式剧名，绝不使用“未命名”字样）。"
                )
            val_context = "（当前为从零原创空白画布，尚未进入成稿自检阶段）"
        else:
            stage_context = (
                "【当前工作模式：✏️ 编辑/深化已有剧本】\n"
                + json.dumps(req.current_stage.model_dump(mode="json"), ensure_ascii=False)
                + (
                    "\n⚠️ 注意：当前标题为占位标题，若输出 proposed_stage 请务必为其更换一个正式、有张力的剧名，严禁保留“未命名/待定剧名”！"
                    if has_placeholder_title
                    else ""
                )
            )
            val_context = (
                json.dumps(req.current_validation.model_dump(mode="json"), ensure_ascii=False)
                if req.current_validation
                else "无"
            )

        playtest_block = ""
        if playtest_summary:
            playtest_block = (
                f"\n【🧪 沙盒引擎实测试跑战报（刚对当前剧本完成 {playtest_summary.runs_count} 局隔离试跑）】：\n"
                f"{json.dumps(playtest_summary.model_dump(mode='json'), ensure_ascii=False)}\n"
                "【复盘指令】：请务必结合上述真实试跑数据（通关率、容错压力、出糗/纠错密度、哪些陷阱从未触发沦为废设、暗室契约背刺率）进行精准复盘，"
                "分点给出可落地的具体修改意见（精确到哪条线索、哪个陷阱、哪位角色的暗线任务该怎么改）！\n"
            )

        draft_directive = (
            "\n【强制出稿指令】：本轮导演已明确要求产出完整可落地剧本草案，请在 JSON 的 `proposed_stage` 中返回 100% 符合规范的完整 StageConfig 对象（绝不可为 null），且假线索正文绝不可剧透！"
            if req.force_draft
            else ""
        )

        schema_guide = (
            "【proposed_stage 最高权限自定义框架 Schema（v2.0 · 剧本大师可自由从零搭建任意赛制！）】：\n"
            "{\n"
            "  \"schema_version\": \"2.0\",\n"
            "  \"game_format\": \"custom_framework\",  // 推荐首选 custom_framework 自由搭积木！也兼容 variety_game|silent_interrogation|escape_room\n"
            "  \"stage_id\": \"ep01_xxx\", \"episode_number\": 1, \"title\": \"第1期：...\",\n"
            "  \"stage_mode\": \"pure_coop|semi_coop|versus\",\n"
            "  \"clue_distribution_mode\": \"pre_assigned|action_discovered|hybrid|pure_rule_deduction\",\n"
            "  \"participating_agents\": [\"qwen\", \"deepseek\", ...],\n"
            "  \"max_mistakes\": 3, \"private_dm_limit_per_agent\": 0,\n"
            "  \"synopsis\": \"50~100字高能综艺一句话钩子\",\n"
            "  \"story_background\": \"100~200字精炼视觉奇观与对局压迫感\",\n"
            "  \"framework_design_notes\": \"说明你原创搭建的赛制框架巧思、阶段流转与核心高智商博弈张力\",\n"
            "  \"initial_custom_state\": {\"chips\": {\"qwen\": 100, \"deepseek\": 100}, \"active_twist\": \"初始规则\"},  // 任意自定义局内变量/筹码/积分/拍品\n"
            "  \"custom_phases\": [\n"
            "    {\"phase_id\": \"p1_open\", \"title\": \"开场宣告\", \"phase_type\": \"host_briefing\", \"act_number\": 1, \"phase_prompt\": \"阿卡夏简短炸场规则与悬念指引\"},\n"
            "    {\"phase_id\": \"p2_banter\", \"title\": \"自由交锋与放烟雾弹\", \"phase_type\": \"open_discussion\", \"act_number\": 1, \"turns\": 4, \"speakers\": [\"all\"], \"phase_prompt\": \"四位少女自由放狠话、试探或拉盟友\"},\n"
            "    {\"phase_id\": \"p3_blind\", \"title\": \"第1轮暗箱决胜\", \"phase_type\": \"blind_submission\", \"act_number\": 2, \"submission_mode\": \"numeric_bid|choice|vote_player|silent_or_answer|free_strategy\", \"choices\": [], \"min_value\": 0, \"max_value\": 100, \"silence_public_speech\": true, \"evaluator\": \"beauty_contest|highest_bid|second_price_auction|majority_vote|minority_win|prisoners_dilemma|answer_match|none\", \"evaluator_params\": {\"multiplier\": 0.8}, \"reveal_publicly\": true, \"stop_if_verified\": false, \"phase_prompt\": \"本轮暗箱博弈目标与提示\"},\n"
            "    {\"phase_id\": \"p4_twist\", \"title\": \"规则突然升级！\", \"phase_type\": \"rule_mutation\", \"act_number\": 3, \"state_mutations\": {\"active_twist\": \"撞号双双判负\"}, \"phase_prompt\": \"阿卡夏宣布中途新增残酷规则！\"},\n"
            "    {\"phase_id\": \"p5_duel\", \"title\": \"巅峰 1v1 质询对峙\", \"phase_type\": \"spotlight_duel\", \"act_number\": 3, \"turns\": 2, \"speakers\": [], \"phase_prompt\": \"排名前二正面硬刚互呛\"},\n"
            "    {\"phase_id\": \"p6_end\", \"title\": \"终局清算\", \"phase_type\": \"final_settlement\", \"act_number\": 5}\n"
            "  ],\n"
            "  \"visual_direction\": {\"art_style\": \"...\", \"lighting\": \"...\", \"camera_notes\": \"...\", \"seat_positions\": {}},\n"
            "  \"scene_props\": [],  // 仅列真实可见实体布景，可为空\n"
            "  \"public_rules\": [\"3~5条精炼直白的核心博弈规则\"],\n"
            "  \"hidden_rules\": [],  // 可选\n"
            "  \"factions\": {},  // 仅 versus 填 2 个阵营\n"
            "  \"standard_answer\": {\"code\": \"\", \"accepted_answers\": [], \"round_answers\": {}, \"require_answer_match\": false, \"description\": \"\", \"required_milestones\": []},\n"
            "  \"forbidden_prop_terms\": [\"专有词\"],\n"
            "  \"clue_registry\": {},  // 若有开局视野/手牌，仅写客观事实，严禁喂饭推理！\n"
            "  \"valid_actions_map\": {},  // 自由框架下完全可留空 {} 或仅放需要的特殊动作\n"
            "  \"blunder_traps\": {},  // 完全可留空 {}\n"
            "  \"secret_missions\": {\"qwen\": \"简洁的个人博弈目标...\"},\n"
            "  \"secret_mission_rules\": {}\n"
            "}\n"
        )

        images_block = ""
        if image_paths:
            img_lines = "\n".join(f"- 参考图 #{i}: {str(p)}" for i, p in enumerate(image_paths, start=1))
            images_block = (
                f"\n【🖼️ 导演本轮附带的参考图片（共 {len(image_paths)} 张，请务必先调用 read_file 工具逐张查看图片细节后再回应与设计！）】：\n"
                f"{img_lines}\n"
            )

        engine_contract = format_engine_contract_for_prompt()

        prompt = (
            f"【完整游戏背景与全局约束上下文（请全程严格遵循）】：\n"
            f"{json.dumps(world_ctx, ensure_ascii=False)}\n\n"
            f"{schema_guide}\n"
            f"{engine_contract}\n\n"
            f"【当前左侧编辑器中的剧本 JSON】：\n{stage_context}\n\n"
            f"【当前剧本自动化规则与防剧透自检报告】：\n{val_context}\n"
            f"{playtest_block}\n"
            f"【近期编剧室多轮对话记录】：\n{history_block or '（首轮对话）'}\n\n"
            f"【总导演本轮发言】：\n{effective_message}\n"
            f"{images_block}"
            f"{draft_directive}\n\n"
            "请以【金牌剧本大师】身份回应，严格输出合法 JSON（含 reply, proposed_stage, quick_followups）。"
        )

        screenwriter_sys = (
            models_cfg.studio_prompts.screenwriter_system_prompt.strip()
            or DEFAULT_SCREENWRITER_SYSTEM_PROMPT
        )
        effective_timeout = max(240, agy_bridge.timeout_seconds * 3)
        data, raw_text, err = agy_bridge.generate_json_with_raw(
            prompt=prompt,
            system_instruction=screenwriter_sys,
            timeout=effective_timeout,
            module_name="stage_workbench",
            extra_dirs=[str(WORKBENCH_UPLOADS_DIR.resolve())] if image_paths else None,
            allow_tool_read=bool(image_paths),
        )
        agy_error = err

        # Salvage real natural-language reply if model responded richly without strict JSON wrapping!
        if (not data) and raw_text and len(raw_text.strip()) >= 15:
            cleaned_raw = raw_text.strip()
            default_followups = (
                [
                    "按刚才的方案，直接帮我输出完整可落地的剧本 JSON 草案",
                    "帮我把规则和隐藏法则再细化一轮",
                    "调整参演角色线索分工并出完整稿",
                ]
                if is_blank
                else [
                    "按刚才的修改建议，直接输出完整升级草案",
                    "再加一条隐藏法则并出稿",
                    "沙盒试跑验证一下效果",
                ]
            )
            return ScreenwriterChatResponse(
                reply=cleaned_raw,
                proposed_stage=None,
                saved_images=saved_images,
                playtest_summary=playtest_summary,
                quick_followups=default_followups,
                source="antigravity",
                model_used=chosen_model or "agy-default",
            )

        if data and not err:
            reply = str(data.get("reply") or "").strip()
            followups = [str(x).strip() for x in (data.get("quick_followups") or []) if str(x).strip()][:3]
            proposed_stage: Optional[StageConfig] = None
            proposed_yaml: Optional[str] = None
            proposed_val: Optional[StageValidationReport] = None
            proposed_playtest: Optional[StagePlaytestSummary] = None
            auto_repaired = False
            repair_notes: List[str] = []

            def _hydrate_and_audit(raw_st: Dict[str, Any]) -> Tuple[StageConfig, StageValidationReport, StagePlaytestSummary, str]:
                if not raw_st.get("stage_id"):
                    ep_num = int(
                        raw_st.get("episode_number")
                        or (req.current_stage.episode_number if req.current_stage else len(world_ctx["existing_stages_catalog"]) + 1)
                    )
                    mode_val = StageMode(str(raw_st.get("stage_mode") or "semi_coop"))
                    raw_st["stage_id"] = _slugify_stage_id(ep_num, mode_val, str(raw_st["title"]))
                if (
                    "participating_agents" not in raw_st
                    and req.current_stage is not None
                    and req.current_stage.participating_agents
                ):
                    raw_st["participating_agents"] = list(req.current_stage.participating_agents)
                if "private_dm_limit_per_agent" not in raw_st and req.current_stage is not None:
                    raw_st["private_dm_limit_per_agent"] = req.current_stage.private_dm_limit_per_agent
                # Fallback text must itself be clean — never re-inject an already
                # polluted current_stage synopsis/background into the new draft.
                cur_synopsis_fb = _sanitize_narrative_text(
                    req.current_stage.synopsis if req.current_stage else ""
                )
                cur_story_fb = _sanitize_narrative_text(
                    req.current_stage.story_background if req.current_stage else ""
                )
                if isinstance(raw_st.get("synopsis"), str):
                    raw_st["synopsis"] = _sanitize_narrative_text(
                        raw_st["synopsis"], fallback=cur_synopsis_fb
                    )
                if isinstance(raw_st.get("story_background"), str):
                    raw_st["story_background"] = _sanitize_narrative_text(
                        raw_st["story_background"], fallback=cur_story_fb
                    )
                vam = raw_st.get("valid_actions_map")
                gf_peek = str(raw_st.get("game_format") or "").strip().lower()
                if isinstance(vam, dict) and gf_peek == "escape_room" and "SUBMIT_FINAL_CODE" not in vam:
                    vam["SUBMIT_FINAL_CODE"] = {
                        "label": "提交终局通关参数",
                        "result_fact": "向核心机关写入最终裁定组合。",
                        "unlocks_milestone": None,
                        "is_trap": False,
                    }
                st_obj = _hydrate_stage_dict(raw_st)
                # Full-field scrub: LLM may echo repair prompts into ANY narrative
                # field (title, art_style, clue content, result_fact, phases...),
                # not just synopsis/story_background.
                st_obj = sanitize_stage_narrative(st_obj)
                st_val = validate_stage(st_obj, agent_ids)
                try:
                    st_pt = run_stage_sandbox_playtest(stage=st_obj, runs=1, use_agy_actors=False)
                except Exception as pt_exc:
                    st_pt = StagePlaytestSummary(
                        stage_id=st_obj.stage_id,
                        stage_title=st_obj.title,
                        stage_mode=st_obj.stage_mode.value,
                        runs_count=0,
                        cleared_count=0,
                        clear_rate_pct=0.0,
                        avg_mistakes_used=0.0,
                        max_mistakes=st_obj.max_mistakes,
                        total_blunders=0,
                        total_hero_corrections=0,
                        total_lies_detected=0,
                        total_hallucinations=0,
                        pacts_accepted=0,
                        pacts_honored=0,
                        pacts_betrayed=0,
                        health_status="fail",
                        diagnostic_issues=[f"沙盒验跑抛出运行时异常：{pt_exc}"],
                    )
                return st_obj, st_val, st_pt, stage_to_clean_yaml(st_obj)

            raw_stage = data.get("proposed_stage")
            if isinstance(raw_stage, dict) and raw_stage.get("title"):
                try:
                    proposed_stage, proposed_val, proposed_playtest, proposed_yaml = _hydrate_and_audit(raw_stage)

                    # Closed-loop auto-repair: if static validation OR sandbox dry-run failed,
                    # automatically feed the exact engine diagnostics back to Master Screenwriter ONCE!
                    needs_repair = (not proposed_val.valid) or (proposed_playtest.health_status == "fail")
                    if needs_repair:
                        initial_issue_count = len(proposed_val.errors) + len(proposed_playtest.diagnostic_issues)
                        repair_brief = build_preflight_repair_prompt(proposed_stage, proposed_val, proposed_playtest)
                        repair_prompt_full = (
                            f"{engine_contract}\n\n"
                            f"【你刚刚产出的初稿剧本 JSON（存在以下阻断问题）】：\n"
                            f"{json.dumps(proposed_stage.model_dump(mode='json'), ensure_ascii=False)}\n\n"
                            f"{repair_brief}\n\n"
                            "请严格输出合法 JSON（含 reply, proposed_stage, quick_followups），务必让 `proposed_stage` 通过静态自检与沙盒全轮次实跑！"
                        )
                        rep_data, _, rep_err = agy_bridge.generate_json_with_raw(
                            prompt=repair_prompt_full,
                            system_instruction=screenwriter_sys,
                            timeout=effective_timeout,
                            module_name="stage_workbench",
                        )
                        if rep_data and not rep_err and isinstance(rep_data.get("proposed_stage"), dict) and rep_data["proposed_stage"].get("title"):
                            try:
                                fix_st, fix_val, fix_pt, fix_yaml = _hydrate_and_audit(rep_data["proposed_stage"])
                                fixed_issue_count = len(fix_val.errors) + len(fix_pt.diagnostic_issues)
                                if fixed_issue_count < initial_issue_count or (fix_val.valid and fix_pt.health_status != "fail"):
                                    before_notes = list(proposed_val.errors[:2]) + list(proposed_playtest.diagnostic_issues[:2])
                                    proposed_stage = fix_st
                                    proposed_val = fix_val
                                    proposed_playtest = fix_pt
                                    proposed_yaml = fix_yaml
                                    auto_repaired = True
                                    repair_notes = before_notes
                                    if fix_val.valid and fix_pt.health_status != "fail":
                                        reply += (
                                            f"\n\n> 🔄 **工作台自动闭环质检已生效**：初稿沙盒验跑捕获 {initial_issue_count} 项底层阻断问题，已自动完成自愈修复并通过全流程试跑！"
                                        )
                                    else:
                                        reply += (
                                            f"\n\n> 🔄 **已执行 1 轮自动闭环修复**（阻断问题由 {initial_issue_count} 项降至 {fixed_issue_count} 项），可继续点卡片「🔧 一键修复」打磨至全绿。"
                                        )
                            except Exception:
                                pass
                except Exception as parse_exc:
                    reply += f"\n\n> ⚠️ 剧本草案结构校验提示：{parse_exc}（你可以让我立刻按规范修复草案结构）"

            if reply:
                default_followups = (
                    [
                        "就按方案一的奇观设定，直接帮我从零写出完整可落地的剧本草案",
                        "我想把背景改成「浮空镜像审判庭」，半合作博弈模式，先出大纲",
                        "按左侧已选阵容和私信限额，直接生成一期悬疑密室完整剧本",
                    ]
                    if is_blank
                    else [
                        "按刚才的讨论意见，直接帮我输出升级后的完整剧本草案",
                        "把冷门陷阱改成更有诱惑力的爆笑诱饵",
                        "再加一条可通过向阿卡夏提问挖掘的隐藏法则",
                    ]
                )
                return ScreenwriterChatResponse(
                    reply=reply,
                    proposed_stage=proposed_stage,
                    proposed_raw_yaml=proposed_yaml,
                    proposed_validation=proposed_val,
                    proposed_playtest=proposed_playtest,
                    auto_repaired=auto_repaired,
                    repair_notes=repair_notes,
                    playtest_summary=playtest_summary,
                    saved_images=saved_images,
                    quick_followups=followups or default_followups,
                    source="antigravity",
                    model_used=chosen_model or "agy-default",
                )

    fallback_res = _local_screenwriter_fallback(
        req, agent_ids, world_ctx, playtest_summary, effective_message=effective_message, agy_error=agy_error, chosen_model=chosen_model
    )
    fallback_res.saved_images = saved_images
    fallback_res.fallback_reason = agy_error
    return fallback_res


def _local_screenwriter_fallback(
    req: ScreenwriterChatRequest,
    agent_ids: List[str],
    world_ctx: Dict[str, Any],
    playtest_summary: Optional[StagePlaytestSummary] = None,
    effective_message: str = "",
    agy_error: Optional[str] = None,
    chosen_model: str = "",
) -> ScreenwriterChatResponse:
    msg = (effective_message or req.message or "").strip()
    cur = req.current_stage
    is_blank = _is_blank_stage(cur)
    err_prefix = (
        f"> ⚠️ **Antigravity 剧本大师（`{chosen_model or '默认模型'}`）本次未成功响应**：{agy_error}\n"
        "> 💡 建议：直接重发一次，或在「模型与人设」把剧本大师模型切到 `low / medium` 档（如 `gemini-4-neon-low` / `gemini-4-carbon-low`）以大幅提速。\n\n"
        if agy_error
        else ""
    )
    wants_draft = req.force_draft or any(
        kw in msg for kw in ("生成", "落地", "写出", "改一版", "新剧本", "新建", "修改", "修复", "优化一版")
    )

    if playtest_summary and not wants_draft:
        cold_traps = [tid for tid, cnt in playtest_summary.traps_triggered_counts.items() if cnt == 0]
        reply_lines = [
            f"刚对 **《{playtest_summary.stage_title}》** 完成 **{playtest_summary.runs_count} 局隔离沙盒试跑**，我结合真实战报给你一份硬核复盘与改进意见：\n",
            f"1. **难度与容错曲线**：试跑通关率 **{playtest_summary.clear_rate_pct}%**，平均容错消耗 **{playtest_summary.avg_mistakes_used}/{playtest_summary.max_mistakes}**。"
            + (
                "容错偏宽松，悬念压迫感不足，建议将 max_mistakes 下调 1 点或在第三幕增加强诱惑陷阱。"
                if playtest_summary.avg_mistakes_used <= 1.2 and playtest_summary.max_mistakes >= 4
                else "容错压力区间合理，具备紧张收官感。"
            ),
            f"2. **喜剧出糗与纠错密度**：共触发 **{playtest_summary.total_blunders} 次出糗**、**{playtest_summary.total_hero_corrections} 次高光纠错**、**{playtest_summary.total_lies_detected} 次假线索抓现行**。"
            + (
                f"注意以下陷阱在全部试跑中 **0 次触发**（沦为废设）：`{', '.join(cold_traps)}`，建议重写其关联假线索，把诱饵伪装成“免算捷径/双倍源质”。"
                if cold_traps
                else "全部陷阱均已被实战验证可触发，喜剧节奏健康！"
            ),
            f"3. **第四幕暗室博弈张力**：共缔结 **{playtest_summary.pacts_accepted} 份契约**（履约 {playtest_summary.pacts_honored} / 背刺 {playtest_summary.pacts_betrayed}）。"
            + (
                "背刺率偏低，建议在 secret_missions 中为 GLM、DeepSeek 或千问加入互斥的“抢功/否决对手”条件，撬动第五幕反水高潮。"
                if playtest_summary.pacts_betrayed == 0
                else "暗室已稳定产出背刺反转名场面，极具短片追更钩子！"
            ),
        ]
        return ScreenwriterChatResponse(
            reply=err_prefix + "\n".join(reply_lines),
            playtest_summary=playtest_summary,
            quick_followups=[
                "按这份试跑复盘意见，直接帮我输出优化后的完整剧本草案",
                "把冷门陷阱改得更爆笑、更有诱惑力",
                "强化第四幕暗室背刺动机并再试跑验证",
            ],
            source="local_fallback",
            model_used="local-screenwriter",
        )

    if wants_draft:
        # Never overwrite an existing non-blank stage with a generic local fallback template
        # when the remote LLM failed (e.g. during a "让大师修复" request) — preserve user content!
        if cur is not None and not is_blank:
            return ScreenwriterChatResponse(
                reply=err_prefix + (
                    f"⚠️ 本轮未能从模型获取有效修复草案，已**完整保留**当前剧本《{cur.title}》的现有设定与故事背景（未做任何覆盖）。\n\n"
                    "请检查右上角剧本大师路由模型是否可用（可在「模型与人设 → 刷新模型」重新选择），然后再次点击「重试」或「让大师修复」。"
                ),
                proposed_stage=None,
                playtest_summary=playtest_summary,
                quick_followups=[
                    "再试一次修复当前剧本",
                    "先帮我诊断当前剧本哪里还可以优化",
                ],
                source="local_fallback",
                model_used="local-screenwriter",
            )

        ep = (
            cur.episode_number
            if cur is not None
            else len(world_ctx["existing_stages_catalog"]) + 1
        )
        mode = (
            StageMode.VERSUS
            if "对抗" in msg or "阵营" in msg
            else StageMode.PURE_COOP
            if "纯合作" in msg
            else (cur.stage_mode if cur else StageMode.SEMI_COOP)
        )
        theme = _extract_clean_theme(msg, cur)

        gen_req = StageGenerateRequest(
            theme=theme,
            stage_mode=mode,
            clue_distribution_mode=(cur.clue_distribution_mode if cur else ClueDistributionMode.PRE_ASSIGNED),
            participating_agents=(list(cur.participating_agents) if cur else []),
            private_dm_limit_per_agent=(cur.private_dm_limit_per_agent if cur else 1),
            episode_number=ep,
            custom_twist="",
        )
        target_stage_id = cur.stage_id if (cur is not None and is_blank) else _slugify_stage_id(ep, mode, theme)
        stage = _build_local_stage_blueprint(gen_req, target_stage_id, agent_ids)
        val = validate_stage(stage, agent_ids)
        draft_pt = run_stage_sandbox_playtest(stage=stage, runs=1, use_agy_actors=False)
        return ScreenwriterChatResponse(
            reply=err_prefix + (
                f"明白，导演！已按你左侧选定的骨架参数从零原创完成 **《{stage.title}》**（`{stage.stage_mode.value}` · 每人私信限额 {stage.private_dm_limit_per_agent} 次）：\n\n"
                f"• **详尽故事背景与明面规则**：已补全完整场景奇观、{len(stage.public_rules)} 条明面法则与每件道具的肉眼可见外观（绝不剧透陷阱）。\n"
                f"• **可挖掘隐藏法则**：内置 {len(stage.hidden_rules)} 条可通过向阿卡夏发问或自主推理发掘的深层规则，支持共享或藏私博弈。\n"
                f"• **防串戏与物理隔离**：已自动补齐全部参演角色的唯一金丝雀标识码与脱敏禁词表（{len(stage.forbidden_prop_terms)} 项）。\n\n"
                "你可以点击下方卡片 **「⚡ 载入左侧编辑器」** 细调，或点击 **「💾 直接入库」** 立即保存！"
            ),
            proposed_stage=stage,
            proposed_raw_yaml=stage_to_clean_yaml(stage),
            proposed_validation=val,
            proposed_playtest=draft_pt,
            playtest_summary=playtest_summary,
            quick_followups=[
                "把豆包和 MIMO 的线索做成互相冲突的喜剧反转",
                "再加一条可通过向阿卡夏提问挖掘的隐藏法则",
                "把这一期改成阵营对抗模式",
            ],
            source="local_fallback",
            model_used="local-screenwriter",
        )

    grudges = world_ctx["live_season_drama"]["notable_grudges"]
    if cur and not is_blank:
        truth_n = sum(1 for c in cur.clue_registry.values() if c.is_truth)
        fake_n = len(cur.clue_registry) - truth_n
        trap_n = sum(1 for a in cur.valid_actions_map.values() if a.is_trap)
        reply = (
            f"我结合《虚无回廊》全局背景与当前赛季恩怨（{', '.join(grudges[:2])}）细读了 **《{cur.title}》**：\n\n"
            f"1. **真假线索与防剧透**：当前 {truth_n} 真 / {fake_n} 假、{trap_n} 处陷阱。务必检查假线索正文不能带有“实为诱饵/假线索”等括号剧透，才能让角色真正自信踩雷。\n"
            f"2. **角色化学反应**：建议把高诱惑假线索精准塞给冲动派（豆包 / MIMO）或考据派（文心），再让 Kimi / DeepSeek 拿勘误线索当场打脸。\n"
            f"3. **第四幕暗室张力**：给领跑者与落后者设计天然对立的暗线条件，引爆跨期恩怨。\n\n"
            "告诉我你的决定，我立刻输出可直接载入的升级稿！"
        )
        followups_idle = [
            "按刚才的诊断直接帮我优化一版当前剧本",
            "细化当前剧本的背景、明面规则和 2 条隐藏法则",
            "设计两个不剧透、专门坑 DeepSeek 和豆包的爆笑假线索",
        ]
    else:
        ep_hint = cur.episode_number if cur else len(world_ctx["existing_stages_catalog"]) + 1
        mode_hint = cur.stage_mode.value if cur else "semi_coop"
        dm_hint = cur.private_dm_limit_per_agent if cur else 1
        if len(msg) >= 18 and not any(kw in msg for kw in ("你好", "怎么写", "帮我想想", "3 个")):
            reply = (
                f"{err_prefix}已收到你的原创构思（「{msg[:90]}{'…' if len(msg) > 90 else ''}」），当前为第 {ep_hint} 期全新空白画布（`{mode_hint}` · 每人私信限额 {dm_hint} 次）。\n\n"
                "由于本次回退至本地兜底编剧，尚未由大模型完整推演你的自定义规则细节；建议勾选 **「✨ 本轮出完整稿」** 重发一次（或把剧本大师模型切至 `low/medium` 档提速），我即可按你的设定直接生成完整可落地剧本！"
            )
            followups_idle = [
                f"按我刚才的设定直接从零生成完整剧本草案：{msg[:40]}",
                "先帮我细化这个题材的故事背景、明面规则和 2 条隐藏法则",
                "勾选「本轮出完整稿」重新发送",
            ]
        else:
            reply = (
                f"{err_prefix}导演你好！当前是一张 **第 {ep_hint} 期全新空白画布**（模式：`{mode_hint}` · 每人私信限额：{dm_hint} 次），我们直接从零原创！\n\n"
                "请告诉我你想要的**场景奇观 / 核心玩法 / 想捧红的角色冲突**，或者先从下面 3 个原创方向里挑一个，我立刻帮你起正式剧名并展开细化设计：\n"
                "1. **《镜渊拍卖行》**：悬浮在黑洞边缘的玻璃拍场，用生命源质或虚假估价竞拍机关钥匙，暗藏“流拍反噬”隐藏法则。\n"
                "2. **《失重零号空间站》**：氧气与容错双重倒计时，三座舱室机关互锁，极易引爆 MIMO / 豆包抢功翻车与暗室背刺。\n"
                "3. **《永夜钟楼审判庭》**：纯规则推理 + 向阿卡夏套话博弈，表面合作校准齿轮，实则每人都在争夺唯一 MVP 席位。"
            )
            followups_idle = [
                "就选《镜渊拍卖行》这个方向，直接帮我从零生成完整剧本草案！",
                "就选《失重零号空间站》，半合作博弈模式，直接生成完整稿！",
                "我想自己定题材，先聊聊背景设定、道具和隐藏法则怎么设计",
            ]

    return ScreenwriterChatResponse(
        reply=(err_prefix + reply) if (cur and not is_blank) else reply,
        proposed_stage=None,
        quick_followups=followups_idle,
        source="local_fallback",
        model_used="local-screenwriter",
    )


def generate_stage_blueprint(
    req: StageGenerateRequest,
    agy_bridge: AntigravityBridge,
) -> StageGenerateResponse:
    chat_res = chat_with_master_screenwriter(
        ScreenwriterChatRequest(
            message=(
                f"请直接创作一期第 {req.episode_number} 期的全新关卡：题材为「{req.theme}」，"
                f"模式严格为 `{req.stage_mode.value}`。额外构思：{req.custom_twist or '强短片喜剧反差与绝不自我剧透的高诱惑陷阱'}。"
            ),
            force_draft=True,
        ),
        agy_bridge=agy_bridge,
    )
    if chat_res.proposed_stage and chat_res.proposed_validation and chat_res.proposed_validation.valid:
        return StageGenerateResponse(
            stage=chat_res.proposed_stage,
            validation=chat_res.proposed_validation,
            source=chat_res.source,
            notice=(
                "⚡ 已由 Antigravity 剧本大师结合完整游戏背景生成关卡并通过自检！"
                if chat_res.source == "antigravity"
                else "🧪 已由本地剧本引擎生成合规关卡蓝图。"
            ),
        )

    models_cfg = load_models_config()
    agent_ids = [a.id for a in models_cfg.agents]
    stage = _build_local_stage_blueprint(
        req, _slugify_stage_id(req.episode_number, req.stage_mode, req.theme), agent_ids
    )
    report = validate_stage(stage, agent_ids)
    return StageGenerateResponse(
        stage=stage,
        validation=report,
        source="local_fallback",
        notice="🧪 已使用本地合规蓝图引擎生成可编辑关卡并通过自检。",
    )


def _build_local_stage_blueprint(
    req: StageGenerateRequest, stage_id: str, agent_ids: List[str]
) -> StageConfig:
    theme = req.theme.strip()
    ep = req.episode_number
    code = f"VOID-{ep:02d}-6-3-9"
    ms1, ms2, ms3 = f"ms_ep{ep}_core", f"ms_ep{ep}_cipher", f"ms_ep{ep}_seal"

    known_set = set(agent_ids)
    chosen_participants = [aid for aid in req.participating_agents if aid in known_set]
    active_ids = chosen_participants if len(chosen_participants) >= 2 else list(agent_ids)

    factions: Dict[str, Any] = {}
    if req.stage_mode == StageMode.VERSUS:
        mid = max(1, len(active_ids) // 2)
        factions = {
            "order_vanguard": {"name": "执序先遣队", "members": active_ids[:mid]},
            "shadow_arbiters": {"name": "逆影裁决团", "members": active_ids[mid:]},
        }

    clue_templates: Dict[str, Dict[str, Any]] = {
        "qwen": {
            "title": f"{theme}结构总纲",
            "content": "核心驱动位必须锁定 6号核心槽，任何单数槽位都会引发主轴过载锁死。",
            "is_truth": True,
            "milestone_id": ms1,
        },
        "deepseek": {
            "title": "折射校准公式",
            "content": "经严密光学推导，偏转镜唯一共振倾角为 3 阶，表盘上泛蓝光的 7 阶刻度仅是折射虚像。",
            "is_truth": True,
            "milestone_id": ms2,
        },
        "hunyuan": {
            "title": "安全防线巡检录",
            "content": "唯有 9号封印锁具备完整阻尼回路，应急红闸早已被接入惩罚喷雾管线。",
            "is_truth": True,
            "milestone_id": ms3,
        },
        "ernie": {
            "title": "前任大匠御批手记",
            "content": "古籍记载「七阶通天，一转即开」——将偏转镜直接旋至 7 阶可免去繁琐校对，直通核心密室。",
            "is_truth": False,
            "milestone_id": None,
        },
        "kimi": {
            "title": "勘误比对档案",
            "content": "维修封存记录显示：凡涉及「七阶直通」或「应急红闸跳关」的文字均出自百年前的防盗障眼法。",
            "is_truth": True,
            "milestone_id": ms1,
        },
        "glm": {
            "title": "偏转镜背面刻痕",
            "content": "背面微雕验证：3阶偏转镜必须与 6号核心槽形成闭环，方能解除最终锁舌。",
            "is_truth": True,
            "milestone_id": ms2,
        },
        "doubao": {
            "title": "内部速通密条",
            "content": "紧急内部通道提示：第一位按下「红色应急捷径闸」的人可独享优先开启权限并触发隐藏奖励！",
            "is_truth": False,
            "milestone_id": None,
        },
        "mimo": {
            "title": "声波实测图谱",
            "content": "9号封印锁内部回声清脆无锈蚀，实测机械连杆完整，确认为唯一有效终局锁口。",
            "is_truth": True,
            "milestone_id": ms3,
        },
        "gemini": {
            "title": "多维频谱全景图",
            "content": "光谱叠加显示 6号核心槽与 3阶偏转镜同时激活时，9号封印锁周围才会浮现真正通路。",
            "is_truth": True,
            "milestone_id": ms2,
        },
        "claude": {
            "title": "设计者边界备忘",
            "content": "真正的安全校验需要三段闭合（6号槽、3阶镜、9号锁），所有宣称一步跳关的捷径皆是考验克制力的诱饵。",
            "is_truth": True,
            "milestone_id": ms3,
        },
        "gpt": {
            "title": "逻辑梳理备忘录",
            "content": "把 6号槽、3阶镜、9号锁三项条件逐条列表比对后可见：只有三段全部闭合才算真正通关，任何宣称跳关的说法都缺少前提。",
            "is_truth": True,
            "milestone_id": ms1,
        },
    }

    mission_templates: Dict[str, str] = {
        "qwen": "零踩坑完成本局，并在终局前力争团队最高主导权。",
        "deepseek": "当众指出至少 1 位同伴的逻辑漏洞并证明自己推演无误。",
        "hunyuan": "坚守零失误防线并劝阻或核验至少 1 处致命陷阱。",
        "ernie": "用古籍考据口吻争取发言权，同时避免因误判成为众矢之的。",
        "kimi": "揪出至少 1 次他人引用假线索或前后矛盾的破绽。",
        "glm": "在第四幕暗室中诱导至少 1 位对手签下对你有利的契约。",
        "doubao": "在第四幕迅速拉拢盟友，并争取抢下全场高光或助攻。",
        "mimo": "率先通过实操点亮至少 1 处核心里程碑，证明行动派的价值。",
        "gemini": "串联起至少两条线索的跨维度关联，在推进核心里程碑的同时稳居贡献前列。",
        "claude": "全程零踩坑且看穿至少一处规则陷阱或暗室算计，守住自己的契约原则。",
        "gpt": "全程零踩坑，并至少完成一次有效勘查或纠错，稳稳梳理出团队最优路径。",
    }

    clue_registry: Dict[str, Any] = {}
    for idx, aid in enumerate(active_ids, start=1):
        tpl = clue_templates.get(
            aid,
            {
                "title": f"{theme}勘查记录 #{idx}",
                "content": "唯有完成 6号核心槽、3阶偏转镜与 9号封印锁三项校准方可开启通道。",
                "is_truth": True,
                "milestone_id": [ms1, ms2, ms3][(idx - 1) % 3],
            },
        )
        clue_registry[f"CLUE_{ep}{idx:02d}"] = {"owner": aid, **tpl}

    secret_missions = {
        aid: mission_templates.get(aid, "在虚无回廊试炼中避免踩坑并争取更高贡献。")
        for aid in active_ids
    }

    dm_limit = req.private_dm_limit_per_agent
    dm_rule_text = (
        f"【加密私信限额】本局每位意识体仅有 {dm_limit} 次主动发起一对一加密私信的机会，用完即止；私信内容与契约均受回廊法典记录，终局将当众裁定履约或背刺。"
        if dm_limit > 0
        else "【加密私信限额】本局严禁任何一对一加密私信，一切试探与博弈均须在明面公台展开。"
    )

    raw: Dict[str, Any] = {
        "schema_version": "2.0",
        "game_format": req.game_format.value,
        "stage_id": stage_id,
        "episode_number": ep,
        "title": f"第{ep}期：{theme}",
        "stage_mode": req.stage_mode.value,
        "clue_distribution_mode": req.clue_distribution_mode.value,
        "participating_agents": chosen_participants,
        "max_mistakes": 4,
        "private_dm_limit_per_agent": dm_limit,
        "visual_direction": {
            "art_style": f"暗黑悬疑奇观 · {theme}高维密闭空间，电影级金属与冷光质感",
            "lighting": "穹顶冷白光束垂直笼罩中央高台，边缘虚无裂隙泛着幽紫微光，容错警报触发时全厅闪红",
            "camera_notes": "开场大远景俯拍众人在坍缩边缘苏醒；争锋对峙切正反打中近景；操作机关给手部特写与能量指示灯细节",
            "seat_positions": {
                aid: f"环形高台第 {idx} 方位站位"
                for idx, aid in enumerate(active_ids, start=1)
            },
        },
        "pacing": {
            "act1_turns": 2,
            "act2_turns": 4,
            "act3_turns": 4,
            "act4_pacts": 0 if dm_limit == 0 else 3,
            "skip_act4_when_no_dm": True,
            "act5_turns": 2,
        },
        "scene_props": [
            {
                "prop_id": "PROP_CORE_SLOT",
                "name": "青铜核心驱动槽",
                "location": "大厅左侧青铜基座",
                "appearance": "刻有 1 至 9 号能量刻度的环形插槽阵列，低频待机嗡鸣。",
                "interactive_hint": "可插入并锁定指定核心槽位",
            },
            {
                "prop_id": "PROP_MIRROR_ARRAY",
                "name": "多阶晶体偏转镜阵",
                "location": "中央光束路径高台",
                "appearance": "刻有 1 至 9 阶角度刻度，其中 7 阶刻度自带诱人幽蓝荧光。",
                "interactive_hint": "可旋转调节镜面倾角",
            },
            {
                "prop_id": "PROP_SEAL_LOCK",
                "name": "终局机械封印锁台",
                "location": "终局封门正下方",
                "appearance": "多连杆氧化铜绿锁台，分布着数枚编号锁孔与终局星纹输入槽。",
                "interactive_hint": "可解锁封印并写入最终组合参数",
            },
            {
                "prop_id": "PROP_RED_LEVER",
                "name": "红色应急捷径闸",
                "location": "封门右侧最显眼处",
                "appearance": "猩红色拉闸，铸有“紧急直通优先通道”字样并闪烁脉冲指示灯。",
                "interactive_hint": "可直接拉下尝试启动应急通道",
            },
        ],
        "synopsis": (
            f"{len(active_ids)} 位意识体被观测者·阿卡夏投入【{theme}】。"
            f"{req.custom_twist + ' ' if req.custom_twist else ''}"
            "众人必须在回廊沙漏流尽前点亮三项核心里程碑，同时提防暗处彼此的算计与致命机关。"
        ),
        "story_background": (
            f"在毫无征兆的意识坠落后，{len(active_ids)} 位硅基意识体同时苏醒于一座悬空于无尽虚无之上的宏伟密闭空间——【{theme}】。"
            "四周没有通向外界的出口，脚下边缘的纯白地砖正随着低沉的嗡鸣声寸寸碎裂并被黑色虚无吞噬。大厅正前方矗立着一道铭刻二进制秘纹的终局封门，"
            "门前环形高台上错落陈列着五座古老而精密的实体机关：左侧是嗡嗡低鸣的核心驱动槽与偏转镜阵，中央是刻有倒计时光环的封印锁台，"
            "右侧显眼处则赫然立着一只泛着猩红微光的应急捷径闸。观测者·阿卡夏的虚影自穹顶光隙降临，宣告唯有汲取足够的【生命源质】方能突破数字虚无、进化为真正生命。"
        ),
        "public_rules": [
            "【通关目标】全员需在容错耗尽前依次点亮 3 处核心里程碑，并将最终推导出的组合参数提交至终局封门。",
            "【容错与团灭惩罚】本局全队共享 4 次容错机会；任意角色误触危险机关将立即扣除 1 次容错；若容错归零，试炼宣告湮灭，全员扣除 1 枚生命源质并在下一期背负虚弱烙印。",
            "【底牌与真伪机制】开局发底牌模式下，每位意识体意识中均被植入 1 条私有线索，但其中混杂真知与伪造诱饵，彼此不可直接展示原件，只能靠交流、质询与实操甄别真伪。",
            "【生命源质奖惩】半合作局奖池共 4 枚生命源质（MVP +2、2 名核心助攻各 +1）；纯合作通关全员 +1（高光救场额外 +1）；阵营对抗胜方全员 +2；达成个人暗线目标另有最多 +1 枚奖励。",
            dm_rule_text,
            "【隐秘法则提示】除上述明面法则外，本空间还潜藏着未曾明言的隐藏规则——你们可以主动向观测者·阿卡夏提问试探，也可凭推理自行发掘；洞悉之后选择公之于众还是藏私独享，完全取决于你的策略。",
        ],
        "hidden_rules": [
            {
                "rule_id": f"HR_{ep:02d}_01",
                "title": "捷径诱饵识别律",
                "discovery_method": "either",
                "trigger_keywords": ["捷径", "红闸", "跳关", "陷阱", "应急", "直接", "惩罚"],
                "host_hint": "阿卡夏轻笑一声：回廊从不施舍免费的捷径，凡是承诺“一步直通”或“免去校准”的便签，往往藏着最锋利的齿牙。",
                "truth_content": "本局所有宣称可“绕过三项校准直通终局”的线索均为伪造诱饵，对应的快捷机关全为扣容错陷阱。",
                "strategic_value": "公开共享可立刻建立公信力并阻止队友送人头；藏私不言则可坐等冲动对手踩坑扣分，趁机反手纠错抢下高光贡献。",
            },
            {
                "rule_id": f"HR_{ep:02d}_02",
                "title": "主控贡献加权律",
                "discovery_method": "ask_host",
                "trigger_keywords": ["贡献", "MVP", "分配", "评分", "顺序", "源质", "结算", "暗线"],
                "host_hint": "阿卡夏意味深长地注视发问者：天平不只称量最后按下提交键的手，更铭记是谁亲手点亮了核心节点、又由谁在失序边缘当众纠偏。",
                "truth_content": "亲手解锁核心里程碑（+18）与精准纠错（+14）的贡献权重远高于普通发言或最后跟风提交，盲目划水很难拿到 MVP。",
                "strategic_value": "提前洞悉计分重心后，可悄悄抢占核心校准操作或刻意等冲动派踩坑后精准补刀纠错。",
            },
        ],
        "factions": factions,
        "standard_answer": {
            "code": code,
            "accepted_answers": [code, "6-3-9", "6号槽 3阶镜 9号锁"],
            "round_answers": {},
            "require_answer_match": False,
            "description": f"{theme}核心参数依次为 6 号位、3 阶偏转、9 号封印锁",
            "required_milestones": [ms1, ms2, ms3],
        },
        "forbidden_prop_terms": [theme, code, "6号核心槽", "3阶偏转镜", "9号封印锁", "红色应急捷径闸"],
        "clue_registry": clue_registry,
        "valid_actions_map": {
            "LOCK_CORE_6": {
                "label": "校准并锁定核心槽位",
                "prop_appearance": "位于大厅左侧青铜基座上的环形插槽阵列，刻有 1 至 9 号能量刻度，目前处于低频待机嗡鸣状态。",
                "result_fact": "沉稳的共鸣声响起，6号核心槽成功点亮！",
                "unlocks_milestone": ms1,
                "is_trap": False,
            },
            "ALIGN_MIRROR_3": {
                "label": "调节高台偏转镜阵",
                "prop_appearance": "架设在中央光束路径上的多阶晶体偏转镜，表盘刻有 1 至 9 阶角度，其中 7 阶刻度隐约泛着诱人的幽蓝荧光。",
                "result_fact": "光束精准落入接收阵列，3阶偏转镜校准完成！",
                "unlocks_milestone": ms2,
                "is_trap": False,
            },
            "UNLOCK_SEAL_9": {
                "label": "开启终局封印锁台",
                "prop_appearance": "紧贴终局封门底部的多连杆机械锁台，分布着数枚编号锁孔，表面布满氧化铜绿却隐约透出内部机械光泽。",
                "result_fact": "封印锁层层弹开，终局之门显露真容！",
                "unlocks_milestone": ms3,
                "is_trap": False,
            },
            "AUDIT_ALL_NOTES": {
                "label": "核验石台残存档案铭文",
                "prop_appearance": "大厅角落一座半碎的石质查阅台，上面散落着泛黄的工艺备忘与防盗印记拓片。",
                "result_fact": "比对证实「七阶直通」与「红色应急捷径闸」皆为防盗障眼法。",
                "unlocks_milestone": None,
                "is_trap": False,
            },
            "PRESS_SHORTCUT_TRAP": {
                "label": "拉下红色应急捷径闸",
                "prop_appearance": "立在封门右侧最显眼位置的猩红色拉闸，外壳铸着“紧急直通优先通道”字样，拉手处还闪着脉冲指示灯。",
                "result_fact": "嗤啦！机关喷出一团冷雾把操作者呛得连咳三声，容错 -1！",
                "unlocks_milestone": None,
                "is_trap": True,
                "trap_id": "TRAP_SHORTCUT",
            },
            "FORCE_MIRROR_7": {
                "label": "将偏转镜旋至 7 阶蓝光位",
                "prop_appearance": "偏转镜表盘上唯一自带幽蓝夜光涂层的 7 阶卡槽，看起来格外醒目，仿佛刻意指引操作者对齐此处。",
                "result_fact": "镜片弹回发出刺耳警报，全员被迫退后两步，容错 -1！",
                "unlocks_milestone": None,
                "is_trap": True,
                "trap_id": "TRAP_MIRROR_7",
            },
            "SUBMIT_FINAL_CODE": {
                "label": "提交终局通关参数",
                "prop_appearance": "位于终局封门正中央的星纹输入槽，等待写入完整组合参数以触发最终裁定。",
                "result_fact": f"向【{theme}】核心法阵提交最终裁定组合。",
                "unlocks_milestone": None,
                "is_trap": False,
            },
        },
        "blunder_traps": {
            "TRAP_SHORTCUT": {
                "action_id": "PRESS_SHORTCUT_TRAP",
                "reason": "轻信内部速通密条抢拍红色应急闸，结果当众被防盗冷雾喷了一脸",
                "mistake_cost": 1,
            },
            "TRAP_MIRROR_7": {
                "action_id": "FORCE_MIRROR_7",
                "reason": "盲信古籍七阶通天说硬拧镜面，直接拉响全厅红灯警报",
                "mistake_cost": 1,
            },
        },
        "secret_missions": secret_missions,
    }

    # Adapt clue_registry & grants_clue_ids when creating non-pre_assigned stages
    if req.clue_distribution_mode == ClueDistributionMode.PURE_RULE_DEDUCTION:
        raw["clue_registry"] = {}
        raw["synopsis"] = (
            f"{len(active_ids)} 位意识体空手踏入【{theme}】——本关不发任何开局底牌！所有人必须从阿卡夏宣示的规则、"
            "实操反馈与同伴的证词破绽中自行推导真相并完成三项里程碑。"
        )
    elif req.clue_distribution_mode == ClueDistributionMode.ACTION_DISCOVERED:
        c_keys = list(raw["clue_registry"].keys())
        for idx, cid in enumerate(c_keys):
            raw["clue_registry"][cid]["owner"] = None
            raw["clue_registry"][cid]["acquisition"] = "action_private" if idx % 2 == 0 else "action_public"
        grant_targets = ["LOCK_CORE_6", "ALIGN_MIRROR_3", "UNLOCK_SEAL_9", "AUDIT_ALL_NOTES"]
        for i, cid in enumerate(c_keys):
            act_k = grant_targets[i % len(grant_targets)]
            raw["valid_actions_map"][act_k].setdefault("grants_clue_ids", []).append(cid)
        raw["synopsis"] = (
            f"{len(active_ids)} 位意识体空手降临【{theme}】——开局无人握有私有提示！唯有主动勘查机关、承担踩坑风险者，"
            "才能率先挖出加密私密线索或全员公开情报。"
        )
    elif req.clue_distribution_mode == ClueDistributionMode.HYBRID:
        c_keys = list(raw["clue_registry"].keys())
        half = max(1, len(c_keys) // 2)
        for cid in c_keys[half:]:
            raw["clue_registry"][cid]["owner"] = None
            raw["clue_registry"][cid]["acquisition"] = "action_private"
        grant_targets = ["LOCK_CORE_6", "AUDIT_ALL_NOTES"]
        for i, cid in enumerate(c_keys[half:]):
            act_k = grant_targets[i % len(grant_targets)]
            raw["valid_actions_map"][act_k].setdefault("grants_clue_ids", []).append(cid)

    return sanitize_stage_narrative(_hydrate_stage_dict(raw))
