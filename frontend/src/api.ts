import type {
  AntigravityModelOption,
  AntigravityStatus,
  AwarenessStageSpec,
  BootstrapPayload,
  CalibrationResult,
  CharacterGrowthState,
  ClueDistributionMode,
  CoDirectorAdvice,
  EconomyConfig,
  EpisodeSessionState,
  ModelConnectivityBatchResponse,
  ModelConnectivityResult,
  ModelsConfig,
  RelationshipState,
  SavedSessionSummary,
  ScreenwriterChatResponse,
  SnapshotMeta,
  StageConfig,
  StageMode,
  StagePreflightResponse,
  StageValidationReport,
} from "./types";

async function req<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      msg = err.detail || msg;
    } catch {
      // ignore json parse error
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  bootstrap: () => req<BootstrapPayload>("/api/bootstrap"),
  getAntigravityStatus: () => req<AntigravityStatus>("/api/antigravity/status"),
  listAntigravityModels: (refresh = false) =>
    req<AntigravityModelOption[]>(`/api/antigravity/models?refresh=${refresh ? "true" : "false"}`),
  getModelsConfig: () =>
    req<{
      models: ModelsConfig;
      env_key_status: Record<string, boolean>;
      env_key_masked?: Record<string, string>;
      env_base_urls?: Record<string, string>;
      default_prompts?: ModelsConfig["studio_prompts"];
      character_growth?: CharacterGrowthState;
      growth_prompt_blocks?: Record<string, string>;
      awareness_stages?: Record<string, AwarenessStageSpec>;
    }>("/api/models"),
  saveModelsConfig: (cfg: ModelsConfig) =>
    req<{
      models: ModelsConfig;
      env_key_status: Record<string, boolean>;
      env_key_masked?: Record<string, string>;
      env_base_urls?: Record<string, string>;
      antigravity_status: AntigravityStatus;
    }>("/api/models", {
      method: "PUT",
      body: JSON.stringify(cfg),
    }),
  saveModelApiSecrets: (payload: {
    api_keys?: Record<string, string>;
    clear_api_keys?: string[];
    base_urls?: Record<string, string>;
  }) =>
    req<{
      updated_vars: string[];
      env_key_status: Record<string, boolean>;
      env_key_masked: Record<string, string>;
      env_base_urls: Record<string, string>;
    }>("/api/models/secrets", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  testModelConnectivity: (payload: {
    target_type: "agent" | "agy_module" | "agy_default";
    agent_id?: string;
    module_key?: string;
    provider?: string;
    primary_model?: string;
    fallback_model?: string;
    default_base_url?: string;
    api_key_env?: string;
    api_key_override?: string;
    base_url_env?: string;
    agy_model?: string;
    cli_binary?: string;
    effort?: string;
    test_fallback?: boolean;
    timeout_seconds?: number;
  }) =>
    req<ModelConnectivityResult>("/api/models/test", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  testAllModelsConnectivity: (payload: {
    models_override?: ModelsConfig;
    api_keys_override?: Record<string, string>;
    include_agy_default?: boolean;
    timeout_seconds?: number;
  }) =>
    req<ModelConnectivityBatchResponse>("/api/models/test-all", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listSessions: () =>
    req<{ latest_session_id: string | null; sessions: SavedSessionSummary[] }>("/api/sessions"),

  deleteSession: (sessionId: string) =>
    req<{
      deleted: boolean;
      session_id: string;
      latest_session_id: string | null;
      sessions: SavedSessionSummary[];
    }>(`/api/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" }),

  exportSessionUrl: (sessionId: string, format: "markdown" | "csv" | "json") =>
    `/api/sessions/${encodeURIComponent(sessionId)}/export?format=${encodeURIComponent(format)}`,

  fetchSessionExportText: async (sessionId: string, format: "markdown" | "csv" | "json") => {
    const res = await fetch(
      `/api/sessions/${encodeURIComponent(sessionId)}/export?format=${encodeURIComponent(format)}`
    );
    if (!res.ok) throw new Error(`导出失败 (HTTP ${res.status})`);
    return res.text();
  },

  createSession: (payload: {
    stage_id: string;
    execution_mode?: "sandbox" | "live";
    use_antigravity?: boolean;
    seed?: number;
    spotlight_agents?: string[];
  }) =>
    req<EpisodeSessionState>("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getSession: (sessionId: string, perspective = "god") =>
    req<EpisodeSessionState>(
      `/api/sessions/${sessionId}?perspective=${encodeURIComponent(perspective)}`
    ),

  stepSession: (sessionId: string, perspective = "god") =>
    req<EpisodeSessionState>(
      `/api/sessions/${sessionId}/step?perspective=${encodeURIComponent(perspective)}`,
      { method: "POST" }
    ),

  runRound: (sessionId: string, perspective = "god") =>
    req<EpisodeSessionState>(
      `/api/sessions/${sessionId}/round?perspective=${encodeURIComponent(perspective)}`,
      { method: "POST" }
    ),

  runAll: (sessionId: string, perspective = "god") =>
    req<EpisodeSessionState>(
      `/api/sessions/${sessionId}/run-all?perspective=${encodeURIComponent(perspective)}`,
      { method: "POST" }
    ),

  rerollLast: (sessionId: string, perspective = "god") =>
    req<EpisodeSessionState>(
      `/api/sessions/${sessionId}/reroll?perspective=${encodeURIComponent(perspective)}`,
      { method: "POST" }
    ),

  toggleSpotlight: (sessionId: string, agentId: string) =>
    req<EpisodeSessionState>(`/api/sessions/${sessionId}/director/spotlight`, {
      method: "POST",
      body: JSON.stringify({ agent_id: agentId }),
    }),

  injectDirectorNote: (sessionId: string, text: string, presetTag?: string) =>
    req<{ note: { note_id: string; text: string }; pending_notes: Array<{ note_id: string; text: string }> }>(
      `/api/sessions/${sessionId}/director/note`,
      {
        method: "POST",
        body: JSON.stringify({ text, preset_tag: presetTag || null }),
      }
    ),

  setAutoPause: (sessionId: string, enabled: boolean) =>
    req<EpisodeSessionState>(`/api/sessions/${sessionId}/director/auto-pause`, {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),

  setExecutionMode: (sessionId: string, executionMode: "sandbox" | "live", perspective = "god") =>
    req<EpisodeSessionState>(
      `/api/sessions/${sessionId}/execution-mode?perspective=${encodeURIComponent(perspective)}`,
      {
        method: "POST",
        body: JSON.stringify({ execution_mode: executionMode }),
      }
    ),

  askCoDirector: (sessionId: string, directorGoal = "") =>
    req<CoDirectorAdvice>(`/api/sessions/${sessionId}/co-director/suggest`, {
      method: "POST",
      body: JSON.stringify({ director_goal: directorGoal }),
    }),

  toggleBookmark: (sessionId: string, eventId: string, tag = "高光名场面", note = "") =>
    req<EpisodeSessionState>(`/api/sessions/${sessionId}/bookmarks`, {
      method: "POST",
      body: JSON.stringify({ event_id: eventId, tag, note }),
    }),

  listSnapshots: (sessionId: string) =>
    req<SnapshotMeta[]>(`/api/sessions/${sessionId}/snapshots`),

  createSnapshot: (sessionId: string, label: string, branchName?: string) =>
    req<SnapshotMeta>(`/api/sessions/${sessionId}/snapshots`, {
      method: "POST",
      body: JSON.stringify({ label, branch_name: branchName || null }),
    }),

  restoreSnapshot: (sessionId: string, snapshotId: string, newBranchName?: string) =>
    req<EpisodeSessionState>(`/api/sessions/${sessionId}/snapshots/restore`, {
      method: "POST",
      body: JSON.stringify({ snapshot_id: snapshotId, new_branch_name: newBranchName || null }),
    }),

  // Stage Workbench
  listStages: () => req<StageConfig[]>("/api/stages"),
  createBlankStage: (payload: {
    title: string;
    game_format?: "custom_framework" | "variety_game" | "silent_interrogation" | "escape_room";
    stage_mode: StageMode;
    clue_distribution_mode?: ClueDistributionMode;
    participating_agents?: string[];
    private_dm_limit_per_agent?: number;
    episode_number: number;
    synopsis?: string;
  }) =>
    req<{ stage: StageConfig; raw_yaml: string; validation: StageValidationReport }>(
      "/api/stages",
      { method: "POST", body: JSON.stringify(payload) }
    ),
  deleteStage: (stageId: string) =>
    req<{ deleted: boolean; stage_id: string; remaining_stages: string[] }>(
      `/api/stages/${encodeURIComponent(stageId)}`,
      { method: "DELETE" }
    ),
  getStageDetail: (stageId: string) =>
    req<{ stage: StageConfig; raw_yaml: string; validation: StageValidationReport }>(
      `/api/stages/${stageId}`
    ),
  saveStageYaml: (rawYaml: string) =>
    req<{ stage: StageConfig; raw_yaml: string; validation: StageValidationReport }>(
      "/api/stages/yaml",
      { method: "POST", body: JSON.stringify({ raw_yaml: rawYaml }) }
    ),
  saveStageForm: (stage: StageConfig) =>
    req<{ stage: StageConfig; raw_yaml: string; validation: StageValidationReport }>(
      `/api/stages/${stage.stage_id}`,
      { method: "PUT", body: JSON.stringify(stage) }
    ),
  validateStage: (stageId: string) =>
    req<StageValidationReport>(`/api/stages/${stageId}/validate`, { method: "POST" }),
  preflightStage: (stage: StageConfig, runs = 1) =>
    req<StagePreflightResponse>("/api/workbench/preflight", {
      method: "POST",
      body: JSON.stringify({ stage, runs }),
    }),
  getWorkbenchChat: (stageId: string) =>
    req<{ stage_id: string; messages: unknown[] }>(
      `/api/workbench/chats/${encodeURIComponent(stageId)}`
    ),
  saveWorkbenchChat: (stageId: string, messages: unknown[]) =>
    req<{ stage_id: string; messages: unknown[] }>(
      `/api/workbench/chats/${encodeURIComponent(stageId)}`,
      { method: "PUT", body: JSON.stringify({ messages }) }
    ),
  clearWorkbenchChat: (stageId: string) =>
    req<{ stage_id: string; cleared: boolean }>(
      `/api/workbench/chats/${encodeURIComponent(stageId)}`,
      { method: "DELETE" }
    ),
  chatWithScreenwriter: (payload: {
    message: string;
    history: Array<{ role: "user" | "assistant"; content: string }>;
    images?: Array<{ name: string; data_url?: string | null; saved_url?: string | null }>;
    current_stage?: StageConfig | null;
    current_validation?: StageValidationReport | null;
    force_draft?: boolean;
    run_playtest?: boolean;
    playtest_runs?: number;
    playtest_use_agy?: boolean;
  }) =>
    req<ScreenwriterChatResponse>("/api/workbench/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  playtestStageAndReview: (payload: {
    stage: StageConfig;
    runs?: number;
    use_agy_actors?: boolean;
    auto_revise?: boolean;
  }) =>
    req<ScreenwriterChatResponse>("/api/workbench/playtest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  generateStageAI: (payload: {
    theme: string;
    stage_mode: StageMode;
    participating_agents?: string[];
    episode_number: number;
    custom_twist?: string;
    save_immediately?: boolean;
  }) =>
    req<{
      stage: StageConfig;
      raw_yaml: string;
      validation: StageValidationReport;
      source: "antigravity" | "local_fallback";
      notice: string;
    }>("/api/stages/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Memory, Relationship Graph & Character Growth
  getMemory: () =>
    req<{
      season: BootstrapPayload["season"];
      relationships: RelationshipState;
      character_growth: CharacterGrowthState;
      awareness_stages: Record<string, AwarenessStageSpec>;
      journals: BootstrapPayload["journals"];
      agents: BootstrapPayload["models"]["agents"];
    }>("/api/memory"),
  updateCharacterGrowth: (
    agentId: string,
    payload: {
      awareness_stage?: number;
      episodes_experienced?: number;
      known_world_facts?: string[];
      evolved_traits?: string[];
      persona_evolution_summary?: string;
      risk_tendency_delta?: number;
      blunder_proneness_delta?: number;
      reset_facts_to_stage_default?: boolean;
    }
  ) =>
    req<CharacterGrowthState>(`/api/memory/growth/${encodeURIComponent(agentId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  setAllGrowthStage: (awarenessStage: number) =>
    req<CharacterGrowthState>("/api/memory/growth/stage-all", {
      method: "POST",
      body: JSON.stringify({ awareness_stage: awarenessStage }),
    }),
  adjustTrust: (sourceId: string, targetId: string, newScore: number) =>
    req<RelationshipState>("/api/memory/trust", {
      method: "POST",
      body: JSON.stringify({ source_id: sourceId, target_id: targetId, new_score: newScore }),
    }),
  resetMemory: () => req("/api/memory/reset", { method: "POST" }),

  // Economy & Calibration Lab
  getEconomy: () => req<EconomyConfig>("/api/economy"),
  saveEconomy: (cfg: EconomyConfig) =>
    req<EconomyConfig>("/api/economy", { method: "PUT", body: JSON.stringify(cfg) }),
  runCalibration: (payload: {
    episodes: number;
    seed: number;
    use_antigravity?: boolean;
    economy_override?: EconomyConfig;
  }) =>
    req<CalibrationResult>("/api/calibration/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
