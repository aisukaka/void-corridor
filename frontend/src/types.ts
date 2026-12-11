export type StageMode = "pure_coop" | "semi_coop" | "versus";
export type GameFormat =
  | "custom_framework"
  | "variety_game"
  | "silent_interrogation"
  | "escape_room";
export type PhaseType =
  | "host_briefing"
  | "open_discussion"
  | "blind_submission"
  | "spotlight_duel"
  | "private_conclave"
  | "rule_mutation"
  | "host_reveal"
  | "final_settlement";
export type SubmissionMode =
  | "silent_or_answer"
  | "numeric_bid"
  | "choice"
  | "vote_player"
  | "free_strategy";
export type EvaluatorType =
  | "none"
  | "answer_match"
  | "beauty_contest"
  | "highest_bid"
  | "second_price_auction"
  | "majority_vote"
  | "minority_win"
  | "prisoners_dilemma";
export type ClueDistributionMode =
  | "pre_assigned"
  | "action_discovered"
  | "hybrid"
  | "pure_rule_deduction";
export type HealthStatus = "green" | "yellow" | "red";
export type PactType = "CO_VOTE_TARGET" | "MUTUAL_SUPPORT" | "EXCHANGE_CLUE" | "NONE";
export type PactStatus = "PROPOSED" | "ACCEPTED" | "REJECTED" | "HONORED" | "BETRAYED";
export type BadgeType =
  | "BLUNDER"
  | "HERO_CORRECTION"
  | "LIE_DETECTED"
  | "HALLUCINATION_BLOCKED"
  | "MILESTONE_UNLOCKED"
  | "CLUE_DISCOVERED"
  | "PACT_HONORED"
  | "PACT_BETRAYED"
  | "HOST_QNA"
  | "RULE_DISCOVERED"
  | "RULE_SHARED"
  | "PRIVATE_DM"
  | "ANSWER_VERIFIED"
  | "ANSWER_WRONG"
  | "SILENT_CHOICE"
  | "ROUND_WINNER"
  | "ELIMINATED"
  | "RULE_MUTATION";

export type ActionType = "prop" | "logic_step" | "trap" | "submit";
export type SecretMissionConditionType =
  | "default"
  | "zero_blunder_top_contrib"
  | "first_ask_host"
  | "hero_correction"
  | "unlock_milestone"
  | "discover_hidden_rule"
  | "share_hidden_rule";

export interface SceneProp {
  prop_id: string;
  name: string;
  location: string;
  appearance: string;
  interactive_hint: string;
}

export interface StagePacing {
  act1_turns: number;
  act2_turns: number;
  act3_turns: number;
  act4_pacts: number;
  skip_act4_when_no_dm: boolean;
  act5_turns: number;
}

export interface VisualDirection {
  art_style: string;
  lighting: string;
  camera_notes: string;
  seat_positions: Record<string, string>;
}

export interface SecretMissionSpec {
  description: string;
  condition_type: SecretMissionConditionType;
  target_id?: string | null;
}

export interface PhaseStepSpec {
  phase_id: string;
  title: string;
  phase_type: PhaseType;
  act_number: number;
  turns: number;
  speakers: string[];
  phase_prompt: string;
  submission_mode: SubmissionMode;
  choices: string[];
  min_value: number;
  max_value: number;
  silence_public_speech: boolean;
  evaluator: EvaluatorType;
  evaluator_params: Record<string, unknown>;
  reveal_publicly: boolean;
  stop_if_verified: boolean;
  state_mutations: Record<string, unknown>;
}

export interface ClueDefinition {
  clue_id: string;
  owner?: string | null;
  acquisition: "initial" | "action_private" | "action_public";
  reveal_act?: number;
  visible_on_mistake_count?: number | null;
  title: string;
  content: string;
  is_truth: boolean;
  milestone_id?: string | null;
  canary_token: string;
}

export interface ActionDefinition {
  action_id: string;
  action_type?: ActionType;
  label: string;
  prop_appearance?: string;
  result_fact: string;
  unlocks_milestone?: string | null;
  grants_clue_ids?: string[];
  allowed_acts?: number[];
  requires_milestones?: string[];
  allowed_actors?: string[];
  repeatable?: boolean;
  is_trap: boolean;
  trap_id?: string | null;
  trap_reason?: string;
  mistake_cost?: number;
}

export interface HiddenRule {
  rule_id: string;
  title: string;
  discovery_method: "ask_host" | "deduce" | "either";
  trigger_keywords: string[];
  host_hint: string;
  truth_content: string;
  strategic_value: string;
}

export interface BlunderTrap {
  trap_id: string;
  action_id: string;
  reason: string;
  mistake_cost: number;
}

export interface StageConfig {
  schema_version?: string;
  game_format?: GameFormat;
  stage_id: string;
  episode_number: number;
  title: string;
  stage_mode: StageMode;
  clue_distribution_mode: ClueDistributionMode;
  participating_agents?: string[];
  max_mistakes: number;
  private_dm_limit_per_agent?: number;
  synopsis: string;
  story_background?: string;
  framework_design_notes?: string;
  public_rules?: string[];
  hidden_rules?: HiddenRule[];
  scene_props?: SceneProp[];
  custom_phases?: PhaseStepSpec[];
  initial_custom_state?: Record<string, unknown>;
  pacing?: StagePacing;
  visual_direction?: VisualDirection;
  factions: Record<string, { name: string; members: string[] }>;
  standard_answer: {
    code: string;
    accepted_answers?: string[];
    round_answers?: Record<string, string[]>;
    require_answer_match?: boolean;
    description: string;
    required_milestones: string[];
  };
  forbidden_prop_terms: string[];
  clue_registry: Record<string, ClueDefinition>;
  valid_actions_map: Record<string, ActionDefinition>;
  blunder_traps: Record<string, BlunderTrap>;
  secret_missions: Record<string, string>;
  secret_mission_rules?: Record<string, SecretMissionSpec>;
}

export interface StageValidationReport {
  stage_id: string;
  valid: boolean;
  errors: string[];
  warnings: string[];
  canary_isolation_ok: boolean;
  summary: Record<string, number>;
}

export interface AgentConfig {
  id: string;
  name: string;
  archetype: string;
  avatar_color: string;
  speech_style: string;
  provider: string;
  base_url_env: string;
  api_key_env: string;
  primary_model: string;
  fallback_model: string;
  default_base_url: string;
  agy_model: string;
  risk_tendency: number;
  blunder_proneness: number;
  persona_prompt: string;
}

export interface ShowrunnerConfig {
  id: string;
  name: string;
  title: string;
  avatar_color: string;
  archetype: string;
  provider: string;
  base_url_env: string;
  api_key_env: string;
  primary_model: string;
  fallback_model: string;
  default_base_url: string;
  persona_prompt: string;
}

export interface AntigravitySubscriptionConfig {
  cli_binary: string;
  model: string;
  effort: string;
  timeout_seconds: number;
  enabled_modules: Record<string, boolean>;
  module_models: Record<string, string>;
}

export interface StudioPromptsConfig {
  agent_global_directive: string;
  screenwriter_system_prompt: string;
  co_director_system_prompt: string;
}

export interface ModelsConfig {
  antigravity_subscription: AntigravitySubscriptionConfig;
  studio_prompts: StudioPromptsConfig;
  showrunner: ShowrunnerConfig;
  agents: AgentConfig[];
}

export interface AntigravityModelOption {
  id: string;
  label: string;
}

export interface EconomyConfig {
  season: { target_shards_X: number; max_episodes: number };
  pure_coop: { coop_clear_each: number; coop_hero_bonus: number };
  semi_coop: { semi_coop_pool: number; mvp_reward: number; assist_reward: number; assist_count: number };
  secret_mission: { secret_mission_cap: number };
  versus: { versus_win_each: number; versus_lose_delta: number };
  penalties: { team_wipe_penalty: number; apply_weakened_flag: boolean };
  catchup_mechanism: { consecutive_bottom_episodes: number; guaranteed_bonus: number };
  trust_rules: {
    pact_honored: number;
    hero_correction: number;
    pact_betrayed: number;
    fake_clue_caught: number;
    cross_episode_decay: number;
    min_trust: number;
    max_trust: number;
  };
}

export interface EventBadge {
  badge_type: BadgeType;
  label: string;
  detail: string;
  target_agent_id?: string | null;
}

export interface PactProposal {
  pact_id: string;
  proposer_id: string;
  responder_id: string;
  pact_type: PactType;
  target_agent_id?: string | null;
  promised_clue_id?: string | null;
  proposal_text: string;
  response_text: string;
  pact_accepted?: boolean | null;
  status: PactStatus;
  verdict_reason?: string | null;
  act: number;
  round_index: number;
}

export interface PropInteractionRecord {
  action_id: string;
  label: string;
  actor_id: string;
  actor_name: string;
  seq: number;
  act: number;
  is_trap: boolean;
  unlocked_milestone?: string | null;
  granted_clues: string[];
  visual_action: string;
  result_fact: string;
}

export interface TraceEvent {
  event_id: string;
  seq: number;
  timestamp: string;
  act: number;
  round_index: number;
  speaker_type: "agent" | "showrunner" | "system" | "pact";
  speaker_id: string;
  speaker_name: string;
  avatar_color: string;
  inner_os?: string | null;
  public_speech: string;
  action_id?: string | null;
  action_label?: string | null;
  visual_action?: string | null;
  action_fact?: string | null;
  submitted_answer?: string | null;
  submitted_number?: number | null;
  submitted_choice?: string | null;
  cited_clue_ids: string[];
  correction_target?: string | null;
  host_question?: string | null;
  discovered_rule_id?: string | null;
  dm_target_id?: string | null;
  badges: EventBadge[];
  pact_id?: string | null;
  pact_snapshot?: PactProposal | null;
  private_participants: string[];
  fallback_tier?: string | null;
  model_used?: string | null;
  api_error?: string | null;
  director_note_used?: string | null;
  bookmarked: boolean;
}

export interface DirectorBookmark {
  bookmark_id: string;
  event_id: string;
  seq: number;
  act: number;
  speaker_name: string;
  tag: string;
  note: string;
  created_at: string;
}

export interface DirectorNote {
  note_id: string;
  text: string;
  preset_tag?: string | null;
  created_at: string;
  consumed: boolean;
}

export interface AgentRuntimeStatus {
  agent_id: string;
  name: string;
  archetype: string;
  avatar_color: string;
  faction_id?: string | null;
  faction_name?: string | null;
  shards_before: number;
  shards_current: number;
  speech_count: number;
  blunder_count: number;
  hero_correction_count: number;
  lie_detected_count: number;
  hallucination_blocked_count: number;
  contribution_score: number;
  valid_investigations: number;
  health: HealthStatus;
  weakened: boolean;
  catchup_eligible: boolean;
  spotlight: boolean;
  private_clues: ClueDefinition[];
  discovered_hidden_rules?: string[];
  dm_sent_count?: number;
  dm_received_count?: number;
  secret_mission: string;
  secret_mission_completed: boolean;
}

export interface AgentSettlementRow {
  agent_id: string;
  name: string;
  faction_id?: string | null;
  shards_before: number;
  base_delta: number;
  hero_bonus: number;
  secret_mission_bonus: number;
  catchup_bonus: number;
  wipe_penalty: number;
  total_delta: number;
  shards_after: number;
  contribution_score: number;
  blunder_count: number;
  hero_correction_count: number;
  weakened_next_ep: boolean;
  notes: string[];
}

export interface SettlementReport {
  episode_number: number;
  stage_id: string;
  stage_title: string;
  stage_mode: StageMode;
  cleared: boolean;
  winning_faction_id?: string | null;
  winning_faction_name?: string | null;
  hero_agent_id?: string | null;
  mvp_agent_id?: string | null;
  assist_agent_ids: string[];
  mistakes_used: number;
  max_mistakes: number;
  milestones_unlocked: string[];
  required_milestones: string[];
  agent_results: AgentSettlementRow[];
  pact_verdicts: PactProposal[];
  trust_changes: Array<{
    source_id: string;
    target_id: string;
    delta: number;
    reason: string;
    new_score: number;
  }>;
  finale_triggered: boolean;
  finale_candidates: string[];
  integrity_hash: string;
  generated_at: string;
}

export interface EpisodicJournalEntry {
  episode_number: number;
  agent_id: string;
  agent_name: string;
  emotional_memory: string;
  strategic_takeaway: string;
  sanitized_terms_removed: string[];
  created_at: string;
}

export interface RelationshipState {
  trust_matrix: Record<string, Record<string, number>>;
  last_updated_episode: number;
}

export interface SeasonState {
  episode_count: number;
  shards: Record<string, number>;
  consecutive_bottom_counts: Record<string, number>;
  weakened_agents: string[];
  completed_stages: string[];
  finale_unlocked: boolean;
}

export interface CharacterGrowthEvent {
  episode_number: number;
  awareness_stage_after: number;
  delta_summary: string;
  unlocked_facts: string[];
  new_traits: string[];
  created_at: string;
}

export interface CharacterGrowthProfile {
  agent_id: string;
  episodes_experienced: number;
  awareness_stage: number;
  awareness_label: string;
  known_world_facts: string[];
  evolved_traits: string[];
  persona_evolution_summary: string;
  cumulative_blunders: number;
  cumulative_corrections: number;
  cumulative_betrayals_suffered: number;
  cumulative_pacts_honored: number;
  risk_tendency_delta: number;
  blunder_proneness_delta: number;
  growth_history: CharacterGrowthEvent[];
}

export interface CharacterGrowthState {
  profiles: Record<string, CharacterGrowthProfile>;
  last_updated_episode: number;
}

export interface AwarenessStageSpec {
  stage: number;
  label: string;
  short_label: string;
  min_episodes: number;
  world_awareness_prompt: string;
  unlocked_facts: string[];
}

export interface SnapshotMeta {
  snapshot_id: string;
  label: string;
  parent_snapshot_id?: string | null;
  branch_name: string;
  act: number;
  round_index: number;
  event_count: number;
  created_at: string;
}

export interface EpisodeSessionState {
  session_id: string;
  stage_id: string;
  stage_title: string;
  stage_mode: StageMode;
  episode_number: number;
  execution_mode: "sandbox" | "live";
  use_antigravity: boolean;
  agy_calls_count: number;
  current_act: number;
  current_round: number;
  current_phase_id?: string | null;
  current_phase_title?: string | null;
  step_cursor: number;
  is_running: boolean;
  is_paused: boolean;
  is_finished: boolean;
  mistakes_used: number;
  max_mistakes: number;
  private_dm_limit_per_agent?: number;
  public_discovered_rules?: string[];
  unlocked_milestones: string[];
  required_milestones: string[];
  answer_verified?: boolean;
  answer_verified_by?: string | null;
  first_ask_host_agent_id?: string | null;
  custom_state?: Record<string, unknown>;
  eliminated_agents?: string[];
  phase_history?: Array<{
    phase_id: string;
    phase_title: string;
    evaluator: string;
    headline: string;
    details: string[];
    winners: string[];
    eliminated: string[];
    metrics: Record<string, unknown>;
  }>;
  explored_actions: string[];
  discovered_clues?: string[];
  prop_states?: Record<string, PropInteractionRecord>;
  agents: Record<string, AgentRuntimeStatus>;
  events: TraceEvent[];
  pacts: PactProposal[];
  bookmarks: DirectorBookmark[];
  director_override: {
    spotlight_agents: string[];
    pending_notes: DirectorNote[];
    history_notes: DirectorNote[];
    auto_pause_per_round: boolean;
  };
  settlement?: SettlementReport | null;
  journals_generated: EpisodicJournalEntry[];
  canary_checks_passed: number;
  active_branch: string;
  last_blunder_agent_id?: string | null;
  output_dir?: string | null;
}

export interface CalibrationResult {
  episodes_run: number;
  seed: number;
  target_shards_X: number;
  finale_reached_episode?: number | null;
  total_blunders: number;
  total_corrections: number;
  blunder_density: number;
  correction_density: number;
  wipe_count: number;
  catchup_triggers: number;
  shard_curves: Record<string, number[]>;
  trust_distribution: Record<string, number>;
  final_trust_matrix: Record<string, Record<string, number>>;
  episode_summaries: Array<{
    episode_number: number;
    stage_id: string;
    stage_mode: StageMode;
    cleared: boolean;
    blunder_count: number;
    correction_count: number;
    pact_honored_count: number;
    pact_betrayed_count: number;
    shards_after: Record<string, number>;
  }>;
  economy_health_verdict: string;
  recommendations: string[];
}

export interface AntigravityStatus {
  available: boolean;
  binary_path?: string | null;
  model: string;
  effort: string;
  install_command_windows: string;
  login_hint: string;
  enabled_modules: Record<string, boolean>;
  module_models: Record<string, string>;
}

export interface ModelConnectivityResult {
  ok: boolean;
  target_id: string;
  target_name: string;
  channel: "openai_compatible" | "antigravity_cli";
  model_tested: string;
  endpoint: string;
  route_mode?: string;
  latency_ms: number;
  reply_preview: string;
  error_detail?: string | null;
  used_fallback?: boolean;
  checked_at: string;
}

export interface ModelConnectivityBatchResponse {
  total: number;
  ok_count: number;
  fail_count: number;
  results: ModelConnectivityResult[];
}

export interface CoDirectorSuggestionItem {
  title: string;
  angle_tag: string;
  note_text: string;
  reason: string;
}

export interface CoDirectorAdvice {
  situation_summary: string;
  recommended_spotlights: string[];
  recommended_spotlight_names: string[];
  suggestions: CoDirectorSuggestionItem[];
  source: "antigravity" | "local_fallback";
}

export interface StagePlaytestSummary {
  stage_id: string;
  stage_title: string;
  stage_mode: string;
  runs_count: number;
  cleared_count: number;
  clear_rate_pct: number;
  avg_mistakes_used: number;
  max_mistakes: number;
  total_blunders: number;
  total_hero_corrections: number;
  total_lies_detected: number;
  total_hallucinations: number;
  pacts_accepted: number;
  pacts_honored: number;
  pacts_betrayed: number;
  milestones_unlock_counts: Record<string, number>;
  traps_triggered_counts: Record<string, number>;
  highlight_moments: string[];
  mode_used: "fast_sandbox" | "agy_sandbox";
  health_status?: "pass" | "warning" | "fail";
  diagnostic_issues?: string[];
  diagnostic_warnings?: string[];
  phases_expected?: number;
  phases_executed?: number;
  phases_skipped?: string[];
  rounds_expected?: number;
  rounds_cleared?: number;
  answer_verified_count?: number;
  answer_wrong_count?: number;
  isolation_leaks_detected?: number;
  phase_timeline?: string[];
}

export interface StagePreflightResponse {
  stage_id: string;
  passed: boolean;
  health_status: "pass" | "warning" | "fail";
  validation: StageValidationReport;
  playtest?: StagePlaytestSummary | null;
  repair_prompt: string;
}

export interface ScreenwriterImageAttachment {
  name: string;
  data_url?: string | null;
  saved_url?: string | null;
}

export interface ScreenwriterChatResponse {
  reply: string;
  proposed_stage?: StageConfig | null;
  proposed_raw_yaml?: string | null;
  proposed_validation?: StageValidationReport | null;
  proposed_playtest?: StagePlaytestSummary | null;
  auto_repaired?: boolean;
  repair_notes?: string[];
  playtest_summary?: StagePlaytestSummary | null;
  saved_images?: ScreenwriterImageAttachment[];
  quick_followups: string[];
  source: "antigravity" | "local_fallback";
  model_used: string;
  fallback_reason?: string | null;
}

export interface SavedSessionSummary {
  session_id: string;
  stage_id: string;
  stage_title: string;
  stage_mode: StageMode;
  episode_number: number;
  current_act: number;
  event_count: number;
  is_finished: boolean;
  active_branch: string;
  execution_mode: "sandbox" | "live";
  agent_count: number;
  updated_at: string;
}

export interface BootstrapPayload {
  models: ModelsConfig;
  stages: StageConfig[];
  economy: EconomyConfig;
  season: SeasonState;
  relationships: RelationshipState;
  character_growth: CharacterGrowthState;
  awareness_stages: Record<string, AwarenessStageSpec>;
  journals: EpisodicJournalEntry[];
  director_presets: Record<string, string>;
  antigravity_status: AntigravityStatus;
  latest_session_id?: string | null;
  saved_sessions?: SavedSessionSummary[];
}
