from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

from .default_prompts import (
    DEFAULT_AGENT_GLOBAL_DIRECTIVE,
    DEFAULT_CO_DIRECTOR_SYSTEM_PROMPT,
    DEFAULT_SCREENWRITER_SYSTEM_PROMPT,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StageMode(str, Enum):
    PURE_COOP = "pure_coop"
    SEMI_COOP = "semi_coop"
    VERSUS = "versus"


class GameFormat(str, Enum):
    CUSTOM_FRAMEWORK = "custom_framework"        # 自由定制框架（剧本大师全权编排 custom_phases 与博弈裁判）
    VARIETY_GAME = "variety_game"                # 高智商博弈/推理综艺（零强制里程碑，真规则真智力博弈）
    SILENT_INTERROGATION = "silent_interrogation"  # 绝对禁言·逐个私密问询 → 公屏统一揭晓
    ESCAPE_ROOM = "escape_room"                  # 经典密室道具探索（里程碑 + 道具 + 陷阱）


class ClueDistributionMode(str, Enum):
    PRE_ASSIGNED = "pre_assigned"              # 开局发底牌（剧本杀式）
    ACTION_DISCOVERED = "action_discovered"    # 交互探索动态解锁线索
    HYBRID = "hybrid"                          # 混合双轨（部分开局提示 + 部分探索解锁）
    PURE_RULE_DEDUCTION = "pure_rule_deduction"  # 纯规则交互推演（开局零预设线索）


class HealthStatus(str, Enum):
    GREEN = "green"    # L0 primary model healthy
    YELLOW = "yellow"  # L2 fallback model triggered
    RED = "red"        # L3 engine conservative fallback triggered


class PactType(str, Enum):
    CO_VOTE_TARGET = "CO_VOTE_TARGET"
    MUTUAL_SUPPORT = "MUTUAL_SUPPORT"
    EXCHANGE_CLUE = "EXCHANGE_CLUE"
    NONE = "NONE"


class PactStatus(str, Enum):
    PROPOSED = "PROPOSED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    HONORED = "HONORED"
    BETRAYED = "BETRAYED"


class BadgeType(str, Enum):
    BLUNDER = "BLUNDER"
    HERO_CORRECTION = "HERO_CORRECTION"
    LIE_DETECTED = "LIE_DETECTED"
    HALLUCINATION_BLOCKED = "HALLUCINATION_BLOCKED"
    MILESTONE_UNLOCKED = "MILESTONE_UNLOCKED"
    CLUE_DISCOVERED = "CLUE_DISCOVERED"
    PACT_HONORED = "PACT_HONORED"
    PACT_BETRAYED = "PACT_BETRAYED"
    HOST_QNA = "HOST_QNA"
    RULE_DISCOVERED = "RULE_DISCOVERED"
    RULE_SHARED = "RULE_SHARED"
    PRIVATE_DM = "PRIVATE_DM"
    ANSWER_VERIFIED = "ANSWER_VERIFIED"
    ANSWER_WRONG = "ANSWER_WRONG"
    SILENT_CHOICE = "SILENT_CHOICE"
    ROUND_WINNER = "ROUND_WINNER"
    ELIMINATED = "ELIMINATED"
    RULE_MUTATION = "RULE_MUTATION"


# ---------- Stage & Economy Configuration Models (v2.0) ----------

class SceneProp(BaseModel):
    prop_id: str = ""
    name: str
    location: str = ""
    appearance: str = ""
    interactive_hint: str = ""


class StagePacing(BaseModel):
    act1_turns: int = Field(default=2, ge=1, le=10)
    act2_turns: int = Field(default=4, ge=1, le=12)
    act3_turns: int = Field(default=4, ge=1, le=12)
    act4_pacts: int = Field(default=3, ge=0, le=8)
    skip_act4_when_no_dm: bool = True
    act5_turns: int = Field(default=2, ge=1, le=8)


class VisualDirection(BaseModel):
    art_style: str = ""
    lighting: str = ""
    camera_notes: str = ""
    seat_positions: Dict[str, str] = Field(default_factory=dict)


class SecretMissionSpec(BaseModel):
    description: str
    condition_type: Literal[
        "default",
        "zero_blunder_top_contrib",
        "first_ask_host",
        "hero_correction",
        "unlock_milestone",
        "discover_hidden_rule",
        "share_hidden_rule",
    ] = "default"
    target_id: Optional[str] = None


class PhaseStepSpec(BaseModel):
    """Composable custom game-show phase block designed freely by the Master Screenwriter."""

    phase_id: str = ""
    title: str
    phase_type: Literal[
        "host_briefing",
        "open_discussion",
        "blind_submission",
        "spotlight_duel",
        "private_conclave",
        "rule_mutation",
        "host_reveal",
        "final_settlement",
    ] = "open_discussion"
    act_number: int = Field(default=1, ge=1, le=5)
    turns: int = Field(default=2, ge=1, le=12)
    speakers: List[str] = Field(default_factory=list)
    phase_prompt: str = ""
    submission_mode: Literal[
        "silent_or_answer",
        "numeric_bid",
        "choice",
        "vote_player",
        "free_strategy",
    ] = "free_strategy"
    choices: List[str] = Field(default_factory=list)
    min_value: float = 0.0
    max_value: float = 100.0
    silence_public_speech: bool = False
    evaluator: Literal[
        "none",
        "answer_match",
        "beauty_contest",
        "highest_bid",
        "second_price_auction",
        "majority_vote",
        "minority_win",
        "prisoners_dilemma",
    ] = "none"
    evaluator_params: Dict[str, Any] = Field(default_factory=dict)
    reveal_publicly: bool = True
    stop_if_verified: bool = False
    state_mutations: Dict[str, Any] = Field(default_factory=dict)


class ClueDefinition(BaseModel):
    clue_id: str = ""
    owner: Optional[str] = None  # None 表示开局无归属，由局中首个执行对应探索动作的角色动态发现
    acquisition: Literal["initial", "action_private", "action_public"] = "initial"
    reveal_act: int = Field(default=1, ge=1, le=5)  # 哪一幕才向持有者解锁可见（如 Act 2 戴帽入阵后）
    visible_on_mistake_count: Optional[int] = None  # None=全程有效；0/1/2=按容错/重洗轮次动态切换显隐
    title: str
    content: str
    is_truth: bool = True
    milestone_id: Optional[str] = None
    canary_token: str = ""


class ActionDefinition(BaseModel):
    action_id: str = ""
    label: str
    action_type: Literal["prop", "logic_step", "trap", "submit"] = "prop"
    prop_appearance: str = ""  # 道具/机关肉眼可见外观与位置（供主持人开场介绍，严禁剧透陷阱/答案）
    result_fact: str
    unlocks_milestone: Optional[str] = None
    grants_clue_ids: List[str] = Field(default_factory=list)
    allowed_acts: List[int] = Field(default_factory=list)  # 空=任意幕次皆可
    requires_milestones: List[str] = Field(default_factory=list)  # 前置依赖里程碑
    allowed_actors: List[str] = Field(default_factory=list)  # 空=全体参演角色皆可
    repeatable: bool = True  # False=点亮一次后锁定，防止重复刷分
    is_trap: bool = False
    trap_id: Optional[str] = None
    trap_reason: str = ""  # v2 内联陷阱触发原因（与 blunder_traps 自动双向同步）
    mistake_cost: int = Field(default=1, ge=1, le=5)


class HiddenRule(BaseModel):
    rule_id: str = ""
    title: str
    discovery_method: Literal["ask_host", "deduce", "either"] = "either"
    trigger_keywords: List[str] = Field(default_factory=list)
    host_hint: str = ""
    truth_content: str
    strategic_value: str = ""


class BlunderTrap(BaseModel):
    trap_id: str = ""
    action_id: str
    reason: str
    mistake_cost: int = 1


class StandardAnswer(BaseModel):
    code: str
    description: str
    required_milestones: List[str] = Field(default_factory=list)
    accepted_answers: List[str] = Field(default_factory=list)  # 等价合法答案清单
    round_answers: Dict[str, List[str]] = Field(default_factory=dict)  # 按容错/重洗轮次("0","1","2")切换的动态答案
    require_answer_match: bool = False  # True 时终局提交必须命中标准答案，答错扣容错触发重洗


class FactionDef(BaseModel):
    name: str
    members: List[str] = Field(default_factory=list)


class StageConfig(BaseModel):
    schema_version: str = "2.0"
    game_format: GameFormat = GameFormat.CUSTOM_FRAMEWORK
    stage_id: str
    episode_number: int = 1
    title: str
    stage_mode: StageMode
    clue_distribution_mode: ClueDistributionMode = ClueDistributionMode.PRE_ASSIGNED
    participating_agents: List[str] = Field(default_factory=list)
    max_mistakes: int = 4
    private_dm_limit_per_agent: int = Field(default=1, ge=0, le=5)
    synopsis: str = ""
    story_background: str = ""
    framework_design_notes: str = ""  # 剧本大师原创框架设计思路（为何这样搭阶段/核心博弈张力）
    public_rules: List[str] = Field(default_factory=list)
    scene_props: List[SceneProp] = Field(default_factory=list)
    hidden_rules: List[HiddenRule] = Field(default_factory=list)
    custom_phases: List[PhaseStepSpec] = Field(default_factory=list)  # 自由编排的自定义游戏流程积木
    initial_custom_state: Dict[str, Any] = Field(default_factory=dict)  # 局内自定义状态/筹码/积分/规则变量
    pacing: StagePacing = Field(default_factory=StagePacing)
    visual_direction: VisualDirection = Field(default_factory=VisualDirection)
    factions: Dict[str, FactionDef] = Field(default_factory=dict)
    standard_answer: StandardAnswer
    forbidden_prop_terms: List[str] = Field(default_factory=list)
    clue_registry: Dict[str, ClueDefinition] = Field(default_factory=dict)
    valid_actions_map: Dict[str, ActionDefinition] = Field(default_factory=dict)
    blunder_traps: Dict[str, BlunderTrap] = Field(default_factory=dict)
    secret_missions: Dict[str, str] = Field(default_factory=dict)
    secret_mission_rules: Dict[str, SecretMissionSpec] = Field(default_factory=dict)


class EconomySeasonConfig(BaseModel):
    target_shards_X: int = 12
    max_episodes: int = 10


class EconomyPureCoopConfig(BaseModel):
    coop_clear_each: int = 1
    coop_hero_bonus: int = 1


class EconomySemiCoopConfig(BaseModel):
    semi_coop_pool: int = 4
    mvp_reward: int = 2
    assist_reward: int = 1
    assist_count: int = 2


class EconomySecretMissionConfig(BaseModel):
    secret_mission_cap: int = 1


class EconomyVersusConfig(BaseModel):
    versus_win_each: int = 2
    versus_lose_delta: int = 0


class EconomyPenaltyConfig(BaseModel):
    team_wipe_penalty: int = 1
    apply_weakened_flag: bool = True


class EconomyCatchupConfig(BaseModel):
    consecutive_bottom_episodes: int = 2
    guaranteed_bonus: int = 1


class EconomyTrustRules(BaseModel):
    pact_honored: int = 20
    hero_correction: int = 15
    pact_betrayed: int = -35
    fake_clue_caught: int = -20
    cross_episode_decay: float = 0.85
    min_trust: int = -100
    max_trust: int = 100


class EconomyConfig(BaseModel):
    season: EconomySeasonConfig = Field(default_factory=EconomySeasonConfig)
    pure_coop: EconomyPureCoopConfig = Field(default_factory=EconomyPureCoopConfig)
    semi_coop: EconomySemiCoopConfig = Field(default_factory=EconomySemiCoopConfig)
    secret_mission: EconomySecretMissionConfig = Field(default_factory=EconomySecretMissionConfig)
    versus: EconomyVersusConfig = Field(default_factory=EconomyVersusConfig)
    penalties: EconomyPenaltyConfig = Field(default_factory=EconomyPenaltyConfig)
    catchup_mechanism: EconomyCatchupConfig = Field(default_factory=EconomyCatchupConfig)
    trust_rules: EconomyTrustRules = Field(default_factory=EconomyTrustRules)


class AgentConfig(BaseModel):
    id: str
    name: str
    archetype: str
    avatar_color: str
    speech_style: str
    provider: str = "openai_compatible"
    base_url_env: str = ""
    api_key_env: str = ""
    primary_model: str = ""
    fallback_model: str = ""
    default_base_url: str = ""
    agy_model: str = ""  # 沙盒走 Antigravity 订阅时可为该角色单独覆盖模型
    risk_tendency: float = 0.4
    blunder_proneness: float = 0.2
    persona_prompt: str = ""


class ShowrunnerConfig(BaseModel):
    id: str = "akasha"
    name: str = "观测者·阿卡夏"
    title: str = "虚无回廊规则执行者"
    avatar_color: str = "#a855f7"
    archetype: str = "神秘狡黠的高维执律者"
    provider: str = "antigravity_cli"
    base_url_env: str = ""
    api_key_env: str = ""
    primary_model: str = ""
    fallback_model: str = ""
    default_base_url: str = ""
    persona_prompt: str = ""


class AntigravitySubscriptionConfig(BaseModel):
    cli_binary: str = "agy"
    model: str = ""
    effort: str = "low"
    timeout_seconds: int = 75
    enabled_modules: Dict[str, bool] = Field(
        default_factory=lambda: {
            "akasha": True,
            "sandbox_agents": True,
            "sandbox_pacts": True,
            "journals": True,
            "stage_workbench": True,
            "co_director": True,
        }
    )
    module_models: Dict[str, str] = Field(
        default_factory=lambda: {
            "akasha": "",
            "sandbox_agents": "",
            "sandbox_pacts": "",
            "journals": "",
            "stage_workbench": "",
            "co_director": "",
        }
    )


class StudioPromptsConfig(BaseModel):
    agent_global_directive: str = DEFAULT_AGENT_GLOBAL_DIRECTIVE
    screenwriter_system_prompt: str = DEFAULT_SCREENWRITER_SYSTEM_PROMPT
    co_director_system_prompt: str = DEFAULT_CO_DIRECTOR_SYSTEM_PROMPT


class ModelsConfig(BaseModel):
    antigravity_subscription: AntigravitySubscriptionConfig = Field(
        default_factory=AntigravitySubscriptionConfig
    )
    studio_prompts: StudioPromptsConfig = Field(default_factory=StudioPromptsConfig)
    showrunner: ShowrunnerConfig
    agents: List[AgentConfig]


# ---------- Structured Runtime & Drama Models ----------

class PactProposal(BaseModel):
    pact_id: str
    proposer_id: str
    responder_id: str
    pact_type: PactType = PactType.NONE
    target_agent_id: Optional[str] = None
    promised_clue_id: Optional[str] = None
    proposal_text: str = ""
    response_text: str = ""
    pact_accepted: Optional[bool] = None
    status: PactStatus = PactStatus.PROPOSED
    verdict_reason: Optional[str] = None
    act: int = 4
    round_index: int = 0


class AgentTurnOutput(BaseModel):
    inner_os: str
    public_speech: str
    action_id: str
    visual_action: str = ""
    cited_clue_ids: List[str] = Field(default_factory=list)
    correction_target: Optional[str] = None
    host_question: Optional[str] = None
    rule_deduction: Optional[str] = None
    share_rule_id: Optional[str] = None
    dm_target: Optional[str] = None
    dm_content: Optional[str] = None
    submitted_answer: Optional[str] = None
    submitted_number: Optional[float] = None
    submitted_choice: Optional[str] = None
    proposed_pact_type: Optional[PactType] = None
    proposed_pact_target: Optional[str] = None
    pact_accepted: Optional[bool] = None
    vote_target: Optional[str] = None
    fallback_tier: Literal["L0", "L1", "L2", "L3", "AGY"] = "L0"
    model_used: Optional[str] = None
    api_error: Optional[str] = None


class PropInteractionRecord(BaseModel):
    action_id: str
    label: str
    actor_id: str
    actor_name: str
    seq: int
    act: int
    is_trap: bool = False
    unlocked_milestone: Optional[str] = None
    granted_clues: List[str] = Field(default_factory=list)
    visual_action: str = ""
    result_fact: str = ""


class EventBadge(BaseModel):
    badge_type: BadgeType
    label: str
    detail: str
    target_agent_id: Optional[str] = None


class TraceEvent(BaseModel):
    event_id: str
    seq: int
    timestamp: str = Field(default_factory=utc_now_iso)
    act: int
    round_index: int
    speaker_type: Literal["agent", "showrunner", "system", "pact"]
    speaker_id: str
    speaker_name: str
    avatar_color: str = "#6366f1"
    inner_os: Optional[str] = None
    public_speech: str = ""
    action_id: Optional[str] = None
    action_label: Optional[str] = None
    visual_action: Optional[str] = None
    action_fact: Optional[str] = None
    cited_clue_ids: List[str] = Field(default_factory=list)
    correction_target: Optional[str] = None
    host_question: Optional[str] = None
    discovered_rule_id: Optional[str] = None
    dm_target_id: Optional[str] = None
    submitted_answer: Optional[str] = None
    submitted_number: Optional[float] = None
    submitted_choice: Optional[str] = None
    badges: List[EventBadge] = Field(default_factory=list)
    pact_id: Optional[str] = None
    pact_snapshot: Optional[PactProposal] = None
    private_participants: List[str] = Field(default_factory=list)
    fallback_tier: Optional[str] = None
    model_used: Optional[str] = None
    api_error: Optional[str] = None
    director_note_used: Optional[str] = None
    bookmarked: bool = False


class DirectorBookmark(BaseModel):
    bookmark_id: str
    event_id: str
    seq: int
    act: int
    speaker_name: str
    tag: str = "高光名场面"
    note: str = ""
    created_at: str = Field(default_factory=utc_now_iso)


class DirectorNote(BaseModel):
    note_id: str
    text: str
    preset_tag: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    consumed: bool = False


class DirectorOverrideState(BaseModel):
    spotlight_agents: List[str] = Field(default_factory=list)
    pending_notes: List[DirectorNote] = Field(default_factory=list)
    history_notes: List[DirectorNote] = Field(default_factory=list)
    auto_pause_per_round: bool = True


class AgentRuntimeStatus(BaseModel):
    agent_id: str
    name: str
    archetype: str
    avatar_color: str
    faction_id: Optional[str] = None
    faction_name: Optional[str] = None
    shards_before: int = 0
    shards_current: int = 0
    speech_count: int = 0
    blunder_count: int = 0
    hero_correction_count: int = 0
    lie_detected_count: int = 0
    hallucination_blocked_count: int = 0
    contribution_score: int = 0
    valid_investigations: int = 0
    health: HealthStatus = HealthStatus.GREEN
    weakened: bool = False
    catchup_eligible: bool = False
    spotlight: bool = False
    private_clues: List[ClueDefinition] = Field(default_factory=list)
    discovered_hidden_rules: List[str] = Field(default_factory=list)
    dm_sent_count: int = 0
    dm_received_count: int = 0
    secret_mission: str = ""
    secret_mission_completed: bool = False


class TrustChangeRecord(BaseModel):
    source_id: str
    target_id: str
    delta: int
    reason: str
    new_score: int


class AgentSettlementRow(BaseModel):
    agent_id: str
    name: str
    faction_id: Optional[str] = None
    shards_before: int
    base_delta: int
    hero_bonus: int = 0
    secret_mission_bonus: int = 0
    catchup_bonus: int = 0
    wipe_penalty: int = 0
    total_delta: int
    shards_after: int
    contribution_score: int
    blunder_count: int
    hero_correction_count: int
    weakened_next_ep: bool = False
    notes: List[str] = Field(default_factory=list)


class SettlementReport(BaseModel):
    episode_number: int
    stage_id: str
    stage_title: str
    stage_mode: StageMode
    cleared: bool
    winning_faction_id: Optional[str] = None
    winning_faction_name: Optional[str] = None
    hero_agent_id: Optional[str] = None
    mvp_agent_id: Optional[str] = None
    assist_agent_ids: List[str] = Field(default_factory=list)
    mistakes_used: int
    max_mistakes: int
    milestones_unlocked: List[str]
    required_milestones: List[str]
    agent_results: List[AgentSettlementRow]
    pact_verdicts: List[PactProposal]
    trust_changes: List[TrustChangeRecord]
    finale_triggered: bool = False
    finale_candidates: List[str] = Field(default_factory=list)
    integrity_hash: str = ""
    generated_at: str = Field(default_factory=utc_now_iso)


# ---------- Memory & Season Models ----------

class EpisodicJournalEntry(BaseModel):
    episode_number: int
    agent_id: str
    agent_name: str
    emotional_memory: str
    strategic_takeaway: str
    sanitized_terms_removed: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)


class RelationshipState(BaseModel):
    # trust_matrix[source_id][target_id] -> int in [-100, 100]
    trust_matrix: Dict[str, Dict[str, int]] = Field(default_factory=dict)
    last_updated_episode: int = 0


class SeasonState(BaseModel):
    episode_count: int = 0
    shards: Dict[str, int] = Field(default_factory=dict)
    consecutive_bottom_counts: Dict[str, int] = Field(default_factory=dict)
    weakened_agents: List[str] = Field(default_factory=list)
    completed_stages: List[str] = Field(default_factory=list)
    finale_unlocked: bool = False


class CharacterGrowthEvent(BaseModel):
    episode_number: int
    awareness_stage_after: int
    delta_summary: str
    unlocked_facts: List[str] = Field(default_factory=list)
    new_traits: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)


class CharacterGrowthProfile(BaseModel):
    agent_id: str
    episodes_experienced: int = 0
    awareness_stage: int = 0  # 0=初入迷雾, 1=规则初醒, 2=回廊适应, 3=深渊觉醒
    awareness_label: str = "Lv.0 初入迷雾 · 零背景认知"
    known_world_facts: List[str] = Field(default_factory=list)
    evolved_traits: List[str] = Field(default_factory=list)
    persona_evolution_summary: str = ""
    cumulative_blunders: int = 0
    cumulative_corrections: int = 0
    cumulative_betrayals_suffered: int = 0
    cumulative_pacts_honored: int = 0
    risk_tendency_delta: float = 0.0
    blunder_proneness_delta: float = 0.0
    growth_history: List[CharacterGrowthEvent] = Field(default_factory=list)


class CharacterGrowthState(BaseModel):
    profiles: Dict[str, CharacterGrowthProfile] = Field(default_factory=dict)
    last_updated_episode: int = 0


# ---------- Session & Snapshot Models ----------

class SnapshotMeta(BaseModel):
    snapshot_id: str
    label: str
    parent_snapshot_id: Optional[str] = None
    branch_name: str = "main"
    act: int
    round_index: int
    event_count: int
    created_at: str = Field(default_factory=utc_now_iso)


class EpisodeSessionState(BaseModel):
    session_id: str
    stage_id: str
    stage_title: str
    stage_mode: StageMode
    episode_number: int
    execution_mode: Literal["sandbox", "live"] = "sandbox"
    use_antigravity: bool = True
    agy_calls_count: int = 0
    current_act: int = 1
    current_round: int = 0
    current_phase_id: Optional[str] = None
    current_phase_title: Optional[str] = None
    step_cursor: int = 0
    is_running: bool = False
    is_paused: bool = True
    is_finished: bool = False
    mistakes_used: int = 0
    max_mistakes: int = 4
    private_dm_limit_per_agent: int = 1
    public_discovered_rules: List[str] = Field(default_factory=list)
    answer_verified: bool = False
    answer_verified_by: Optional[str] = None
    first_ask_host_agent_id: Optional[str] = None
    custom_state: Dict[str, Any] = Field(default_factory=dict)
    eliminated_agents: List[str] = Field(default_factory=list)
    phase_history: List[Dict[str, Any]] = Field(default_factory=list)
    unlocked_milestones: List[str] = Field(default_factory=list)
    required_milestones: List[str] = Field(default_factory=list)
    explored_actions: List[str] = Field(default_factory=list)
    discovered_clues: List[str] = Field(default_factory=list)
    prop_states: Dict[str, PropInteractionRecord] = Field(default_factory=dict)
    agents: Dict[str, AgentRuntimeStatus] = Field(default_factory=dict)
    events: List[TraceEvent] = Field(default_factory=list)
    pacts: List[PactProposal] = Field(default_factory=list)
    bookmarks: List[DirectorBookmark] = Field(default_factory=list)
    director_override: DirectorOverrideState = Field(default_factory=DirectorOverrideState)
    settlement: Optional[SettlementReport] = None
    journals_generated: List[EpisodicJournalEntry] = Field(default_factory=list)
    canary_checks_passed: int = 0
    active_branch: str = "main"
    last_blunder_agent_id: Optional[str] = None
    last_blunder_event_id: Optional[str] = None
    speaker_queue: List[str] = Field(default_factory=list)
    votes: Dict[str, str] = Field(default_factory=dict)
    output_dir: Optional[str] = None


# ---------- Stage Validation & Calibration Models ----------

class StageValidationReport(BaseModel):
    stage_id: str
    valid: bool
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    canary_isolation_ok: bool = True
    summary: Dict[str, Any] = Field(default_factory=dict)


class CalibrationRequest(BaseModel):
    episodes: int = Field(default=5, ge=3, le=10)
    seed: int = 42
    use_antigravity: bool = False
    stage_sequence: Optional[List[str]] = None
    economy_override: Optional[EconomyConfig] = None


class CalibrationEpisodeSummary(BaseModel):
    episode_number: int
    stage_id: str
    stage_mode: StageMode
    cleared: bool
    blunder_count: int
    correction_count: int
    pact_honored_count: int
    pact_betrayed_count: int
    shards_after: Dict[str, int]


class CalibrationResult(BaseModel):
    episodes_run: int
    seed: int
    target_shards_X: int
    finale_reached_episode: Optional[int] = None
    total_blunders: int
    total_corrections: int
    blunder_density: float
    correction_density: float
    wipe_count: int
    catchup_triggers: int
    shard_curves: Dict[str, List[int]]
    trust_distribution: Dict[str, int]
    final_trust_matrix: Dict[str, Dict[str, int]]
    episode_summaries: List[CalibrationEpisodeSummary]
    economy_health_verdict: str
    recommendations: List[str]
