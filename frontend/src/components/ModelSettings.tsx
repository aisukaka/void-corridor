import React, { useEffect, useState } from "react";
import {
  Activity,
  Brain,
  CheckCircle2,
  Cpu,
  Eye,
  EyeOff,
  Feather,
  KeyRound,
  Loader2,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Users,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import { api } from "../api";
import type {
  AntigravityModelOption,
  AntigravityStatus,
  CharacterGrowthState,
  ModelConnectivityResult,
  ModelsConfig,
  StudioPromptsConfig,
} from "../types";

interface Props {
  antigravityStatus: AntigravityStatus;
  characterGrowth?: CharacterGrowthState;
  onOpenGrowthArchive?: () => void;
  onSaved: () => void;
}

type SettingsTab = "prompts" | "routing";
type SelectedPersonaKey =
  | "akasha"
  | "screenwriter"
  | "co_director"
  | "global_directive"
  | string; // agent.id

const AGY_MODULES: Array<{ key: string; label: string; desc: string }> = [
  { key: "akasha", label: "👁 观测者·阿卡夏", desc: "开场、换幕、控场点名与终局裁定宣读" },
  { key: "sandbox_agents", label: "🎭 沙盒全员统一模拟模型", desc: "沙盒模式下全部角色（含 Gemini、Claude）统一调用此模型" },
  { key: "sandbox_pacts", label: "🔐 第四幕暗室 1v1 密谋", desc: "暗室加密私聊与结构化 PactProposal" },
  { key: "journals", label: "📓 第五幕赛后复盘日记", desc: "单次批量生成 8 人去道具化情绪与策略日记" },
  { key: "stage_workbench", label: "📝 剧本工坊 AI 生成", desc: "剧本大师多轮对话与一键出稿" },
  { key: "co_director", label: "🧠 实时 AI 副导演", desc: "局势诊断、聚光灯推荐与 3 条控场建议" },
];

export const ModelSettings: React.FC<Props> = ({
  antigravityStatus,
  characterGrowth,
  onOpenGrowthArchive,
  onSaved,
}) => {
  const [subTab, setSubTab] = useState<SettingsTab>("prompts");
  const [selectedKey, setSelectedKey] = useState<SelectedPersonaKey>("akasha");
  const [cfg, setCfg] = useState<ModelsConfig | null>(null);
  const [defaultPrompts, setDefaultPrompts] = useState<StudioPromptsConfig | null>(null);
  const [growthPromptBlocks, setGrowthPromptBlocks] = useState<Record<string, string>>({});
  const [envStatus, setEnvStatus] = useState<Record<string, boolean>>({});
  const [envKeyMasked, setEnvKeyMasked] = useState<Record<string, string>>({});
  const [apiKeyDrafts, setApiKeyDrafts] = useState<Record<string, string>>({});
  const [clearApiKeys, setClearApiKeys] = useState<Record<string, boolean>>({});
  const [revealedKeys, setRevealedKeys] = useState<Record<string, boolean>>({});
  const [agyModels, setAgyModels] = useState<AntigravityModelOption[]>([]);
  const [showFullPreview, setShowFullPreview] = useState(true);
  const [loadingModels, setLoadingModels] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [probeResults, setProbeResults] = useState<Record<string, ModelConnectivityResult>>({});
  const [probingKeys, setProbingKeys] = useState<Record<string, boolean>>({});
  const [batchProbing, setBatchProbing] = useState(false);

  const hydrateEffectiveUrls = (
    models: ModelsConfig,
    envUrls?: Record<string, string>
  ): ModelsConfig => {
    if (!envUrls) return models;
    return {
      ...models,
      agents: models.agents.map((ag) =>
        ag.provider !== "antigravity_cli" && envUrls[ag.id]
          ? { ...ag, default_base_url: envUrls[ag.id] }
          : ag
      ),
    };
  };

  const loadAll = async (refreshAgy = false) => {
    setLoadingModels(true);
    try {
      const [mRes, agyList] = await Promise.all([
        api.getModelsConfig(),
        api.listAntigravityModels(refreshAgy),
      ]);
      setCfg(hydrateEffectiveUrls(mRes.models, mRes.env_base_urls));
      setEnvStatus(mRes.env_key_status);
      setEnvKeyMasked(mRes.env_key_masked || {});
      setApiKeyDrafts({});
      setClearApiKeys({});
      if (mRes.default_prompts) setDefaultPrompts(mRes.default_prompts);
      if (mRes.growth_prompt_blocks) setGrowthPromptBlocks(mRes.growth_prompt_blocks);
      setAgyModels(agyList);
    } catch (e: unknown) {
      setNotice(`❌ 加载模型与人设配置失败：${(e as Error).message}`);
    } finally {
      setLoadingModels(false);
    }
  };

  useEffect(() => {
    loadAll(false);
  }, []);

  // Refresh live growth prompt blocks whenever cross-episode character growth updates
  useEffect(() => {
    if (!characterGrowth) return;
    api
      .getModelsConfig()
      .then((mRes) => {
        if (mRes.growth_prompt_blocks) setGrowthPromptBlocks(mRes.growth_prompt_blocks);
      })
      .catch(() => {});
  }, [characterGrowth]);

  const handleSave = async () => {
    if (!cfg) return;
    setSaving(true);
    setNotice(null);
    try {
      const res = await api.saveModelsConfig(cfg);
      // Persist any edited API Keys & synced Base URLs securely into `.env` (never into Git-tracked YAML)
      const pendingKeys: Record<string, string> = {};
      for (const [aid, val] of Object.entries(apiKeyDrafts)) {
        if (val.trim()) pendingKeys[aid] = val.trim();
      }
      const pendingClears = Object.entries(clearApiKeys)
        .filter(([, flag]) => flag)
        .map(([aid]) => aid);
      const baseUrlsSync: Record<string, string> = {};
      for (const ag of cfg.agents) {
        if (ag.provider !== "antigravity_cli" && ag.base_url_env && ag.default_base_url.trim()) {
          baseUrlsSync[ag.id] = ag.default_base_url.trim();
        }
      }

      let finalStatus = res.env_key_status;
      let finalMasked = res.env_key_masked || envKeyMasked;
      let finalEnvUrls = res.env_base_urls;
      let secretVarsCount = 0;

      if (
        Object.keys(pendingKeys).length > 0 ||
        pendingClears.length > 0 ||
        Object.keys(baseUrlsSync).length > 0
      ) {
        const secRes = await api.saveModelApiSecrets({
          api_keys: pendingKeys,
          clear_api_keys: pendingClears,
          base_urls: baseUrlsSync,
        });
        finalStatus = secRes.env_key_status;
        finalMasked = secRes.env_key_masked;
        finalEnvUrls = secRes.env_base_urls;
        secretVarsCount = Object.keys(pendingKeys).length + pendingClears.length;
      }

      setCfg(hydrateEffectiveUrls(res.models, finalEnvUrls));
      setEnvStatus(finalStatus);
      setEnvKeyMasked(finalMasked);
      setApiKeyDrafts({});
      setClearApiKeys({});
      onSaved();
      setNotice(
        secretVarsCount > 0
          ? `✅ 已保存模型路由、Base URL 及 ${secretVarsCount} 项 API Key（安全写入 .env，不进 Git），全部即时热生效！`
          : "✅ 全部模型路由、Base URL、角色人设与提示词已保存并热生效（当前会话下一步即生效）！"
      );
    } catch (e: unknown) {
      setNotice(`❌ 保存失败：${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const runProbe = async (
    resultKey: string,
    payload: Parameters<typeof api.testModelConnectivity>[0]
  ) => {
    setProbingKeys((prev) => ({ ...prev, [resultKey]: true }));
    try {
      const res = await api.testModelConnectivity(payload);
      setProbeResults((prev) => ({ ...prev, [resultKey]: res }));
    } catch (e: unknown) {
      setProbeResults((prev) => ({
        ...prev,
        [resultKey]: {
          ok: false,
          target_id: resultKey,
          target_name: resultKey,
          channel: payload.provider === "antigravity_cli" || payload.target_type !== "agent" ? "antigravity_cli" : "openai_compatible",
          model_tested: payload.primary_model || payload.agy_model || "",
          endpoint: payload.default_base_url || "",
          latency_ms: 0,
          reply_preview: "",
          error_detail: (e as Error).message,
          checked_at: new Date().toISOString(),
        },
      }));
    } finally {
      setProbingKeys((prev) => ({ ...prev, [resultKey]: false }));
    }
  };

  const handleTestAgyDefault = () => {
    if (!cfg) return;
    runProbe("agy_default", {
      target_type: "agy_default",
      agy_model: cfg.antigravity_subscription.model,
      cli_binary: cfg.antigravity_subscription.cli_binary,
      effort: cfg.antigravity_subscription.effort,
      timeout_seconds: Math.min(45, Math.max(20, cfg.antigravity_subscription.timeout_seconds)),
    });
  };

  const handleTestAgyModule = (modKey: string) => {
    if (!cfg) return;
    runProbe(`agy_module:${modKey}`, {
      target_type: "agy_module",
      module_key: modKey,
      agy_model: cfg.antigravity_subscription.module_models?.[modKey] || "",
      cli_binary: cfg.antigravity_subscription.cli_binary,
      effort: cfg.antigravity_subscription.effort,
      timeout_seconds: Math.min(45, Math.max(20, cfg.antigravity_subscription.timeout_seconds)),
    });
  };

  const handleTestAgent = (ag: ModelsConfig["agents"][number], testFallback = false) => {
    if (!cfg) return;
    const key = testFallback ? `${ag.id}:fallback` : ag.id;
    const draftKey = (apiKeyDrafts[ag.id] || "").trim();
    runProbe(key, {
      target_type: "agent",
      agent_id: ag.id,
      provider: ag.provider || "openai_compatible",
      primary_model: ag.primary_model,
      fallback_model: ag.fallback_model,
      default_base_url: ag.default_base_url,
      api_key_env: ag.api_key_env,
      api_key_override: draftKey || undefined,
      base_url_env: ag.base_url_env,
      agy_model: ag.agy_model || "",
      cli_binary: cfg.antigravity_subscription.cli_binary,
      effort: cfg.antigravity_subscription.effort,
      test_fallback: testFallback,
      timeout_seconds: 25,
    });
  };

  const handleTestAllModels = async () => {
    if (!cfg || batchProbing) return;
    setBatchProbing(true);
    setNotice("⚡ 正在并发探测全部常驻模型与 Antigravity 订阅连通性（按当前页面最新表单配置实测）…");
    const busyMap: Record<string, boolean> = { agy_default: true };
    cfg.agents.forEach((a) => {
      busyMap[a.id] = true;
    });
    setProbingKeys((prev) => ({ ...prev, ...busyMap }));
    try {
      const cleanOverrides: Record<string, string> = {};
      for (const [aid, val] of Object.entries(apiKeyDrafts)) {
        if (val.trim()) cleanOverrides[aid] = val.trim();
      }
      const res = await api.testAllModelsConnectivity({
        models_override: cfg,
        api_keys_override: cleanOverrides,
        include_agy_default: true,
        timeout_seconds: 25,
      });
      setProbeResults((prev) => {
        const next = { ...prev };
        for (const r of res.results) {
          next[r.target_id] = r;
        }
        return next;
      });
      setNotice(
        res.fail_count === 0
          ? `✅ 全量连通性检测通过：${res.ok_count}/${res.total} 个模型通道均可正常调用！`
          : `⚠️ 连通性检测完成：${res.ok_count} 个正常 · ${res.fail_count} 个异常（请在下方列表中查看具体报错原因）。`
      );
    } catch (e: unknown) {
      setNotice(`❌ 批量连通测试失败：${(e as Error).message}`);
    } finally {
      setBatchProbing(false);
      setProbingKeys((prev) => {
        const next = { ...prev };
        delete next["agy_default"];
        cfg.agents.forEach((a) => {
          delete next[a.id];
        });
        return next;
      });
    }
  };

  if (!cfg) {
    return (
      <div className="h-full flex items-center justify-center bg-[#070910] text-slate-400 text-xs">
        正在加载模型路由、角色人设与提示词配置...
      </div>
    );
  }

  const agy = cfg.antigravity_subscription;
  const prompts = cfg.studio_prompts;

  const updateAgy = (patch: Partial<typeof agy>) => {
    setCfg({ ...cfg, antigravity_subscription: { ...agy, ...patch } });
  };

  const updatePrompts = (patch: Partial<StudioPromptsConfig>) => {
    setCfg({ ...cfg, studio_prompts: { ...prompts, ...patch } });
  };

  const updateShowrunner = (patch: Partial<ModelsConfig["showrunner"]>) => {
    setCfg({ ...cfg, showrunner: { ...cfg.showrunner, ...patch } });
  };

  const updateAgent = (idx: number, patch: Partial<ModelsConfig["agents"][number]>) => {
    const next = [...cfg.agents];
    next[idx] = { ...next[idx], ...patch };
    setCfg({ ...cfg, agents: next });
  };

  const selectedAgentIdx = cfg.agents.findIndex((a) => a.id === selectedKey);
  const selectedAgent = selectedAgentIdx >= 0 ? cfg.agents[selectedAgentIdx] : null;

  return (
    <div className="h-full flex flex-col overflow-hidden bg-[#070910]">
      {/* Top Header */}
      <div className="px-5 py-3 border-b border-slate-800 bg-[#0d111c] flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-4 flex-wrap">
          <div>
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-violet-400" /> 模型路由 · 角色人设与提示词中心
            </h2>
            <p className="text-[11px] text-slate-400">
              透明查看并手动调整全部 {cfg.agents.length + 3} 位智能体的提示词、人设性格参数及模型路由（保存至 config/models.yaml 实时热生效）
            </p>
          </div>

          {/* 2-Tab Switcher */}
          <div className="flex items-center bg-slate-950 border border-slate-800 rounded-lg p-0.5 text-xs">
            <button
              onClick={() => setSubTab("prompts")}
              className={`px-3 py-1.5 rounded-md font-medium flex items-center gap-1.5 transition ${
                subTab === "prompts"
                  ? "bg-violet-600 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Users className="w-3.5 h-3.5" /> 角色人设与提示词 ({cfg.agents.length + 3})
            </button>
            <button
              onClick={() => setSubTab("routing")}
              className={`px-3 py-1.5 rounded-md font-medium flex items-center gap-1.5 transition ${
                subTab === "routing"
                  ? "bg-violet-600 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Zap className="w-3.5 h-3.5" /> 模型路由与 API
            </button>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => loadAll(true)}
            disabled={loadingModels}
            className="px-3 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingModels ? "animate-spin" : ""}`} />
            刷新模型 ({agyModels.length})
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="px-4 py-1.5 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold flex items-center gap-1.5 shadow-lg shadow-violet-900/30"
          >
            <Save className="w-3.5 h-3.5" /> {saving ? "保存中..." : "保存配置并热生效"}
          </button>
        </div>
      </div>

      {notice && (
        <div className="px-5 py-2 bg-slate-900 border-b border-slate-800 text-xs text-emerald-300">
          {notice}
        </div>
      )}

      {/* TAB 1: PERSONA & SYSTEM PROMPT STUDIO */}
      {subTab === "prompts" ? (
        <div className="flex-1 flex min-h-0 overflow-hidden">
          {/* Left Selector List */}
          <aside className="w-64 border-r border-slate-800 bg-[#0a0d16] p-3 overflow-y-auto space-y-4 shrink-0">
            {/* Director / Enforcer Agents */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-bold text-slate-500 uppercase px-1">
                幕后与执律智能体 (3)
              </div>
              <button
                onClick={() => setSelectedKey("akasha")}
                className={`w-full text-left px-2.5 py-2 rounded-lg border text-xs flex items-center gap-2 transition ${
                  selectedKey === "akasha"
                    ? "bg-violet-600/20 border-violet-500/60 text-white"
                    : "bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <Eye className="w-4 h-4 text-violet-400 shrink-0" />
                <div className="min-w-0">
                  <div className="font-semibold truncate">{cfg.showrunner.name}</div>
                  <div className="text-[10px] text-slate-400 truncate">{cfg.showrunner.title}</div>
                </div>
              </button>

              <button
                onClick={() => setSelectedKey("screenwriter")}
                className={`w-full text-left px-2.5 py-2 rounded-lg border text-xs flex items-center gap-2 transition ${
                  selectedKey === "screenwriter"
                    ? "bg-violet-600/20 border-violet-500/60 text-white"
                    : "bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <Feather className="w-4 h-4 text-amber-400 shrink-0" />
                <div className="min-w-0">
                  <div className="font-semibold truncate">剧本大师</div>
                  <div className="text-[10px] text-slate-400 truncate">剧本工坊总编剧智能体</div>
                </div>
              </button>

              <button
                onClick={() => setSelectedKey("co_director")}
                className={`w-full text-left px-2.5 py-2 rounded-lg border text-xs flex items-center gap-2 transition ${
                  selectedKey === "co_director"
                    ? "bg-violet-600/20 border-violet-500/60 text-white"
                    : "bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <Brain className="w-4 h-4 text-cyan-400 shrink-0" />
                <div className="min-w-0">
                  <div className="font-semibold truncate">实时 AI 副导演</div>
                  <div className="text-[10px] text-slate-400 truncate">导播台实时控场献策</div>
                </div>
              </button>
            </div>

            {/* Global Actor Directive */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-bold text-slate-500 uppercase px-1">
                全员通用演戏引导前缀
              </div>
              <button
                onClick={() => setSelectedKey("global_directive")}
                className={`w-full text-left px-2.5 py-2 rounded-lg border text-xs flex items-center gap-2 transition ${
                  selectedKey === "global_directive"
                    ? "bg-violet-600/20 border-violet-500/60 text-white"
                    : "bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
                <div className="min-w-0">
                  <div className="font-semibold truncate">全员通用安全与戏剧指引</div>
                  <div className="text-[10px] text-slate-400 truncate">注入全部 8 位演员顶部</div>
                </div>
              </button>
            </div>

            {/* Resident AI Actors */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-bold text-slate-500 uppercase px-1">
                常驻 AI 演员 ({cfg.agents.length})
              </div>
              {cfg.agents.map((ag) => {
                const gProf = characterGrowth?.profiles?.[ag.id];
                const lv = gProf?.awareness_stage ?? 0;
                return (
                  <button
                    key={ag.id}
                    onClick={() => setSelectedKey(ag.id)}
                    className={`w-full text-left px-2.5 py-2 rounded-lg border text-xs flex items-center gap-2 transition ${
                      selectedKey === ag.id
                        ? "bg-violet-600/20 border-violet-500/60 text-white"
                        : "bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700"
                    }`}
                  >
                    <span
                      className="w-6 h-6 rounded flex items-center justify-center text-[11px] font-bold text-white shrink-0"
                      style={{ backgroundColor: ag.avatar_color }}
                    >
                      {ag.name.slice(0, 1)}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-semibold truncate">{ag.name}</span>
                        <span
                          className={`text-[9px] font-mono px-1.5 py-0.5 rounded border shrink-0 ${
                            lv === 0
                              ? "bg-slate-800 border-slate-700 text-slate-300"
                              : lv === 1
                              ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                              : lv === 2
                              ? "bg-violet-500/15 border-violet-500/40 text-violet-300"
                              : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                          }`}
                        >
                          Lv.{lv}
                        </span>
                      </div>
                      <div className="text-[10px] text-slate-400 truncate">{ag.archetype}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </aside>

          {/* Right Detailed Prompt Editor */}
          <main className="flex-1 overflow-y-auto p-6 space-y-5">
            {/* Case 1: Akasha */}
            {selectedKey === "akasha" && (
              <div className="max-w-4xl space-y-4">
                <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                  <div>
                    <h3 className="text-base font-bold text-violet-200">
                      👁 {cfg.showrunner.name} · 提示词与双重定位配置
                    </h3>
                    <p className="text-xs text-slate-400 mt-0.5">
                      对内是神秘狡黠的回廊规则执行者，对外服务短片看点与控场节奏（严守公平性防火墙，绝不改分）。
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3 text-xs">
                  <div>
                    <label className="text-slate-400 block mb-1">角色名称</label>
                    <input
                      value={cfg.showrunner.name}
                      onChange={(e) => updateShowrunner({ name: e.target.value })}
                      className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1">头衔</label>
                    <input
                      value={cfg.showrunner.title}
                      onChange={(e) => updateShowrunner({ title: e.target.value })}
                      className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1">人设原型标签</label>
                    <input
                      value={cfg.showrunner.archetype}
                      onChange={(e) => updateShowrunner({ archetype: e.target.value })}
                      className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-100"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-violet-300 block">
                    系统引导提示词 (`showrunner.persona_prompt`)
                  </label>
                  <textarea
                    rows={12}
                    value={cfg.showrunner.persona_prompt}
                    onChange={(e) => updateShowrunner({ persona_prompt: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3.5 text-xs text-slate-100 leading-relaxed focus:outline-none focus:border-violet-500 font-mono"
                  />
                </div>
              </div>
            )}

            {/* Case 2: Master Screenwriter */}
            {selectedKey === "screenwriter" && (
              <div className="max-w-4xl space-y-4">
                <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                  <div>
                    <h3 className="text-base font-bold text-amber-200">
                      🖋️ 剧本大师 · 总编剧智能体系统提示词
                    </h3>
                    <p className="text-xs text-slate-400 mt-0.5">
                      决定剧本工坊中「剧本大师」的创作审美、短片张力标准、反剧透红线与 JSON 出稿规范。
                    </p>
                  </div>
                  {defaultPrompts && (
                    <button
                      onClick={() =>
                        updatePrompts({
                          screenwriter_system_prompt: defaultPrompts.screenwriter_system_prompt,
                        })
                      }
                      className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 flex items-center gap-1"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> 恢复默认
                    </button>
                  )}
                </div>

                <textarea
                  rows={22}
                  value={prompts.screenwriter_system_prompt}
                  onChange={(e) => updatePrompts({ screenwriter_system_prompt: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3.5 text-xs text-amber-100/95 leading-relaxed focus:outline-none focus:border-violet-500 font-mono"
                />
              </div>
            )}

            {/* Case 3: Co-Director */}
            {selectedKey === "co_director" && (
              <div className="max-w-4xl space-y-4">
                <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                  <div>
                    <h3 className="text-base font-bold text-cyan-200">
                      🧠 实时 AI 副导演 · 控场献策系统提示词
                    </h3>
                    <p className="text-xs text-slate-400 mt-0.5">
                      在实时导播台点击「召唤实时副导演献策」时使用，指导副导演分析局势并给阿卡夏递高燃小纸条。
                    </p>
                  </div>
                  {defaultPrompts && (
                    <button
                      onClick={() =>
                        updatePrompts({
                          co_director_system_prompt: defaultPrompts.co_director_system_prompt,
                        })
                      }
                      className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 flex items-center gap-1"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> 恢复默认
                    </button>
                  )}
                </div>

                <textarea
                  rows={12}
                  value={prompts.co_director_system_prompt}
                  onChange={(e) => updatePrompts({ co_director_system_prompt: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3.5 text-xs text-cyan-100/95 leading-relaxed focus:outline-none focus:border-violet-500 font-mono"
                />
              </div>
            )}

            {/* Case 4: Global Actor Directive */}
            {selectedKey === "global_directive" && (
              <div className="max-w-4xl space-y-4">
                <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                  <div>
                    <h3 className="text-base font-bold text-emerald-200">
                      🛡️ 8 大演员通用演戏引导前缀 (`agent_global_directive`)
                    </h3>
                    <p className="text-xs text-slate-400 mt-0.5">
                      每次 8 位演员发言时，会自动拼接在各自专属人设提示词之前，统一约束安全沙盒声明、字数节奏与双轨输出要求。
                    </p>
                  </div>
                  {defaultPrompts && (
                    <button
                      onClick={() =>
                        updatePrompts({
                          agent_global_directive: defaultPrompts.agent_global_directive,
                        })
                      }
                      className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 flex items-center gap-1"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> 恢复默认
                    </button>
                  )}
                </div>

                <textarea
                  rows={14}
                  value={prompts.agent_global_directive}
                  onChange={(e) => updatePrompts({ agent_global_directive: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3.5 text-xs text-emerald-100/95 leading-relaxed focus:outline-none focus:border-violet-500 font-mono"
                />
              </div>
            )}

            {/* Case 5: One of the 8 Resident AI Actors */}
            {selectedAgent && (
              <div className="max-w-4xl space-y-4">
                <div className="flex items-center justify-between border-b border-slate-800 pb-3 flex-wrap gap-2">
                  <div className="flex items-center gap-3">
                    <span
                      className="w-10 h-10 rounded-xl flex items-center justify-center text-base font-bold text-white shadow-lg"
                      style={{ backgroundColor: selectedAgent.avatar_color }}
                    >
                      {selectedAgent.name.slice(0, 1)}
                    </span>
                    <div>
                      <h3 className="text-base font-bold text-slate-100 flex items-center gap-2 flex-wrap">
                        <span>{selectedAgent.name} · 角色人设与引导提示词</span>
                        <span className="text-xs font-mono text-slate-500">
                          id: {selectedAgent.id}
                        </span>
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 font-medium">
                          🌱 {characterGrowth?.profiles?.[selectedAgent.id]?.awareness_label || "Lv.0 初入迷雾 · 零背景认知"}
                        </span>
                      </h3>
                      <p className="text-xs text-slate-400">
                        下方为基础底色人设（跨期成长与世界观认知会自动动态拼接注入，见底部零黑盒完整预览）。
                      </p>
                    </div>
                  </div>
                  {onOpenGrowthArchive && (
                    <button
                      onClick={onOpenGrowthArchive}
                      className="px-2.5 py-1.5 rounded-md bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/40 text-[11px] text-emerald-200 font-medium"
                    >
                      🌱 去调整认知阶段与成长记忆 →
                    </button>
                  )}
                </div>

                {/* Basic Identity Fields */}
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="text-slate-400 block mb-1">角色名称 (name)</label>
                    <input
                      value={selectedAgent.name}
                      onChange={(e) => updateAgent(selectedAgentIdx, { name: e.target.value })}
                      className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1">文学人设原型 (archetype)</label>
                    <input
                      value={selectedAgent.archetype}
                      onChange={(e) => updateAgent(selectedAgentIdx, { archetype: e.target.value })}
                      className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-100"
                    />
                  </div>
                  <div className="col-span-2">
                    <label className="text-slate-400 block mb-1">语言风格与口癖 (speech_style)</label>
                    <input
                      value={selectedAgent.speech_style}
                      onChange={(e) =>
                        updateAgent(selectedAgentIdx, { speech_style: e.target.value })
                      }
                      className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-200"
                    />
                  </div>
                </div>

                {/* Behavioral Sliders */}
                <div className="grid grid-cols-2 gap-4 p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 text-xs">
                  <div className="space-y-1.5">
                    <div className="flex justify-between">
                      <span className="text-slate-300">冒险 / 暗室背刺倾向 (risk_tendency)</span>
                      <span className="font-mono text-amber-300 font-bold">
                        {Math.round(selectedAgent.risk_tendency * 100)}%
                        {characterGrowth?.profiles?.[selectedAgent.id]?.risk_tendency_delta
                          ? ` (${characterGrowth.profiles[selectedAgent.id].risk_tendency_delta > 0 ? "+" : ""}${Math.round(characterGrowth.profiles[selectedAgent.id].risk_tendency_delta * 100)}%成长)`
                          : ""}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={100}
                      value={Math.round(selectedAgent.risk_tendency * 100)}
                      onChange={(e) =>
                        updateAgent(selectedAgentIdx, {
                          risk_tendency: Number(e.target.value) / 100,
                        })
                      }
                      className="w-full accent-amber-500"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <div className="flex justify-between">
                      <span className="text-slate-300">冲动踩坑出糗倾向 (blunder_proneness)</span>
                      <span className="font-mono text-rose-300 font-bold">
                        {Math.round(selectedAgent.blunder_proneness * 100)}%
                        {characterGrowth?.profiles?.[selectedAgent.id]?.blunder_proneness_delta
                          ? ` (${characterGrowth.profiles[selectedAgent.id].blunder_proneness_delta > 0 ? "+" : ""}${Math.round(characterGrowth.profiles[selectedAgent.id].blunder_proneness_delta * 100)}%成长)`
                          : ""}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={100}
                      value={Math.round(selectedAgent.blunder_proneness * 100)}
                      onChange={(e) =>
                        updateAgent(selectedAgentIdx, {
                          blunder_proneness: Number(e.target.value) / 100,
                        })
                      }
                      className="w-full accent-rose-500"
                    />
                  </div>
                </div>

                {/* Core Persona Prompt */}
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-violet-300 block">
                    角色初始核心底色提示词 (persona_prompt — 建议保持无剧透，世界观认知随局数自动注入)
                  </label>
                  <textarea
                    rows={6}
                    value={selectedAgent.persona_prompt}
                    onChange={(e) =>
                      updateAgent(selectedAgentIdx, { persona_prompt: e.target.value })
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3.5 text-xs text-slate-100 leading-relaxed focus:outline-none focus:border-violet-500 font-mono"
                  />
                </div>

                {/* Live Assembled System Prompt Preview */}
                <div className="rounded-xl bg-slate-900/60 border border-slate-800 overflow-hidden">
                  <button
                    onClick={() => setShowFullPreview((v) => !v)}
                    className="w-full px-3.5 py-2 bg-slate-900 flex items-center justify-between text-xs text-cyan-300 font-semibold"
                  >
                    <span className="flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5" /> 预览实际发给大模型的完整 System Prompt（零黑盒 · 含实时认知成长注入）
                    </span>
                    <span className="text-[10px] text-slate-400">
                      {showFullPreview ? "收起" : "展开"}
                    </span>
                  </button>
                  {showFullPreview && (
                    <pre className="p-3.5 text-[11px] font-mono text-slate-300 whitespace-pre-wrap leading-relaxed bg-slate-950/80 border-t border-slate-800">
{`${prompts.agent_global_directive.trim()}

你现在扮演角色【${selectedAgent.name}】（原型：${selectedAgent.archetype}）。
${selectedAgent.persona_prompt.trim()}
语言风格：${selectedAgent.speech_style.trim()}

${growthPromptBlocks[selectedAgent.id] || "【当前认知阶段与记忆成长状态】：Lv.0 初入迷雾 · 零背景认知（已亲历 0 期试炼）"}

严格只输出 JSON：{"inner_os": "...", "public_speech": "...", "visual_action": "15~40字的具体肢体/道具交互镜头动作", "action_id": "从legal_actions选ID或填OBSERVE_AND_DISCUSS", "cited_clue_ids": [], "correction_target": null, "vote_target": null}`}
                    </pre>
                  )}
                </div>
              </div>
            )}
          </main>
        </div>
      ) : (
        /* TAB 2: MODEL ROUTING & API CONFIG */
        <div className="flex-1 overflow-y-auto p-5 space-y-6">
          {/* SECTION 1: ANTIGRAVITY SUBSCRIPTION MODEL ROUTING */}
          <section className="rounded-xl bg-slate-900/75 border border-violet-500/30 p-4 space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-2 border-b border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <Zap className="w-4 h-4 text-amber-400" />
                <span className="text-xs font-bold text-violet-200">
                  一、Antigravity 订阅模型路由（通过本机 `agy.EXE` 直连）
                </span>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <span
                  className={`text-[11px] px-2.5 py-0.5 rounded-full border ${
                    antigravityStatus.available
                      ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                      : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                  }`}
                >
                  {antigravityStatus.available
                    ? `🟢 已拉取 ${agyModels.length} 个订阅可用模型`
                    : "⚠️ 未检测到 agy CLI"}
                </span>
                <button
                  onClick={handleTestAgyDefault}
                  disabled={!!probingKeys["agy_default"] || batchProbing}
                  className="px-2.5 py-1 rounded-md bg-violet-600/25 hover:bg-violet-600/40 border border-violet-500/50 text-violet-200 text-[11px] font-medium flex items-center gap-1 disabled:opacity-50 transition"
                  title="向本机 Antigravity 全局默认模型发起一次真实连通探测"
                >
                  {probingKeys["agy_default"] ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <Activity className="w-3 h-3" />
                  )}
                  {probingKeys["agy_default"] ? "测通中..." : "测试 AGY 连通"}
                </button>
              </div>
            </div>

            {probeResults["agy_default"] && (() => {
              const r = probeResults["agy_default"];
              return (
                <div
                  className={`px-3 py-2 rounded-lg border text-[11px] flex items-center justify-between gap-2 flex-wrap ${
                    r.ok
                      ? "bg-emerald-950/35 border-emerald-500/40 text-emerald-200"
                      : "bg-rose-950/35 border-rose-500/40 text-rose-200"
                  }`}
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    {r.ok ? (
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                    ) : (
                      <XCircle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                    )}
                    <span className="font-semibold">
                      {r.ok ? `AGY 全局默认连通正常（${r.latency_ms}ms）` : "AGY 全局默认调用失败"}
                    </span>
                    <span className="font-mono text-[10px] text-slate-300 truncate">
                      模型：{r.model_tested}
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-300 truncate max-w-md" title={r.error_detail || r.reply_preview}>
                    {r.ok ? `回复：${r.reply_preview}` : r.error_detail}
                  </span>
                </div>
              );
            })()}

            <div className="grid grid-cols-12 gap-3 text-xs">
              <div className="col-span-5">
                <label className="text-slate-400 block mb-1">
                  全局默认 Antigravity 模型（各环节留空时继承）
                </label>
                <select
                  value={agy.model}
                  onChange={(e) => updateAgy({ model: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-100 focus:outline-none focus:border-violet-500"
                >
                  <option value="">✨ 跟随本地 agy 默认模型</option>
                  {agyModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label} ({m.id})
                    </option>
                  ))}
                  {agy.model && !agyModels.some((m) => m.id === agy.model) && (
                    <option value={agy.model}>{agy.model} (自定义)</option>
                  )}
                </select>
              </div>

              <div className="col-span-3">
                <label className="text-slate-400 block mb-1">默认推理深度 (`--effort`)</label>
                <select
                  value={agy.effort}
                  onChange={(e) => updateAgy({ effort: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-slate-100"
                >
                  <option value="low">low（推荐：快且省额度）</option>
                  <option value="medium">medium（均衡深度）</option>
                  <option value="high">high（深度推演）</option>
                  <option value="">默认（不传 --effort）</option>
                </select>
              </div>

              <div className="col-span-2">
                <label className="text-slate-400 block mb-1">单次超时 (秒)</label>
                <input
                  type="number"
                  min={15}
                  max={300}
                  value={agy.timeout_seconds}
                  onChange={(e) =>
                    updateAgy({ timeout_seconds: Math.max(15, Number(e.target.value) || 75) })
                  }
                  className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 font-mono text-cyan-300"
                />
              </div>

              <div className="col-span-2">
                <label className="text-slate-400 block mb-1">CLI 命令名</label>
                <input
                  value={agy.cli_binary}
                  onChange={(e) => updateAgy({ cli_binary: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 font-mono text-slate-300"
                />
              </div>
            </div>

            <div className="space-y-2 pt-2">
              <div className="text-[11px] font-semibold text-slate-300">
                按环节独立指派 Antigravity 模型：
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                {AGY_MODULES.map((mod) => {
                  const enabled = agy.enabled_modules[mod.key] ?? true;
                  const chosen = agy.module_models?.[mod.key] ?? "";
                  const modProbeKey = `agy_module:${mod.key}`;
                  const modProbe = probeResults[modProbeKey];
                  const modProbing = !!probingKeys[modProbeKey];
                  return (
                    <div
                      key={mod.key}
                      className={`p-3 rounded-lg border text-xs space-y-2 transition ${
                        enabled
                          ? "bg-slate-950/80 border-slate-800"
                          : "bg-slate-950/30 border-slate-800/50 opacity-60"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <div className="font-semibold text-slate-100">{mod.label}</div>
                          <div className="text-[10px] text-slate-400">{mod.desc}</div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <button
                            type="button"
                            disabled={!enabled || modProbing || batchProbing}
                            onClick={() => handleTestAgyModule(mod.key)}
                            className="px-2 py-0.5 rounded bg-slate-800 hover:bg-violet-950/70 border border-slate-700 hover:border-violet-500/50 text-[10px] text-cyan-200 flex items-center gap-1 disabled:opacity-40 transition"
                            title={`测试「${mod.label}」所分配模型的连通性`}
                          >
                            {modProbing ? (
                              <Loader2 className="w-2.5 h-2.5 animate-spin" />
                            ) : (
                              <Activity className="w-2.5 h-2.5" />
                            )}
                            测通
                          </button>
                          <label className="flex items-center gap-1.5 text-[11px] text-violet-300 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={enabled}
                              onChange={(e) =>
                                updateAgy({
                                  enabled_modules: {
                                    ...agy.enabled_modules,
                                    [mod.key]: e.target.checked,
                                  },
                                })
                              }
                              className="accent-violet-500"
                            />
                            启用
                          </label>
                        </div>
                      </div>
                      <select
                        value={chosen}
                        disabled={!enabled}
                        onChange={(e) =>
                          updateAgy({
                            module_models: {
                              ...(agy.module_models || {}),
                              [mod.key]: e.target.value,
                            },
                          })
                        }
                        className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 text-[11px] text-cyan-200 focus:outline-none focus:border-violet-500"
                      >
                        <option value="">↳ 继承全局默认 AGY 模型</option>
                        {agyModels.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.label} ({m.id})
                          </option>
                        ))}
                        {chosen && !agyModels.some((m) => m.id === chosen) && (
                          <option value={chosen}>{chosen} (自定义)</option>
                        )}
                      </select>
                      {modProbe && (
                        <div
                          className={`text-[10px] px-2 py-1 rounded border truncate ${
                            modProbe.ok
                              ? "bg-emerald-950/35 border-emerald-500/35 text-emerald-300"
                              : "bg-rose-950/35 border-rose-500/40 text-rose-300"
                          }`}
                          title={modProbe.error_detail || `${modProbe.model_tested} · ${modProbe.reply_preview}`}
                        >
                          {modProbe.ok
                            ? `🟢 正常 (${modProbe.latency_ms}ms) · ${modProbe.model_tested}`
                            : `🔴 失败：${modProbe.error_detail}`}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* SECTION 2: RESIDENT AGENTS PROVIDER, AGY SUBSCRIPTION & API ROUTING TABLE */}
          <section className="rounded-xl bg-slate-900/75 border border-cyan-500/30 p-4 space-y-4">
            <div className="border-b border-slate-800 pb-3 flex items-start justify-between gap-3 flex-wrap">
              <div>
                <span className="text-xs font-bold text-cyan-200 flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4 text-cyan-400" />
                  二、{cfg.agents.length} 位常驻演员模型与接入方式配置（支持 Antigravity 订阅直连 / 外部 OpenAI-Compatible API）
                </span>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  沙盒模式下全部角色（含 Gemini、Claude）统一走上方「沙盒全员统一模拟模型」；仅在「正式多模型」模式下，AGY 订阅直连角色使用各自订阅模型，其余角色走 `.env` 外部 API。点击「测试」可按当前表单即时验通（无需先保存）。
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0 flex-wrap">
                {(() => {
                  const tested = cfg.agents.map((a) => probeResults[a.id]).filter(Boolean);
                  if (tested.length === 0) return null;
                  const okN = tested.filter((r) => r.ok).length;
                  const failN = tested.length - okN;
                  return (
                    <span className="text-[11px] font-mono px-2.5 py-1 rounded-full bg-slate-950 border border-slate-700 flex items-center gap-2">
                      <span className="text-emerald-300">✅ {okN}</span>
                      <span className={failN > 0 ? "text-rose-300" : "text-slate-500"}>❌ {failN}</span>
                    </span>
                  );
                })()}
                <button
                  onClick={handleTestAllModels}
                  disabled={batchProbing}
                  className="px-3 py-1.5 rounded-md bg-cyan-600/25 hover:bg-cyan-600/40 border border-cyan-500/50 text-cyan-100 text-xs font-semibold flex items-center gap-1.5 disabled:opacity-50 transition"
                  title="一键检测全部常驻角色模型与 AGY 全局订阅是否可正常调用"
                >
                  {batchProbing ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Activity className="w-3.5 h-3.5" />
                  )}
                  {batchProbing ? "全量测通中..." : "一键全量测通"}
                </button>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-slate-800 text-[11px] text-slate-400">
                    <th className="py-2 pr-3">角色</th>
                    <th className="py-2 pr-3">正式接入方式</th>
                    <th className="py-2 pr-3">正式 AGY 订阅模型</th>
                    <th className="py-2 pr-3">外部 API 主模型 (L0)</th>
                    <th className="py-2 pr-3">外部 API 备用模型 (L2)</th>
                    <th className="py-2 pr-3">API Base URL</th>
                    <th className="py-2 pr-3">API Key（自动写入 .env）</th>
                    <th className="py-2">连通测试</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {cfg.agents.map((ag, idx) => {
                    const isAgyDirect = ag.provider === "antigravity_cli";
                    const hasKey = envStatus[ag.id] ?? false;
                    return (
                      <tr key={ag.id} className="hover:bg-slate-800/30">
                        <td className="py-2.5 pr-3 whitespace-nowrap">
                          <div className="flex items-center gap-2">
                            <span
                              className="w-6 h-6 rounded flex items-center justify-center text-[11px] font-bold text-white shrink-0"
                              style={{ backgroundColor: ag.avatar_color }}
                            >
                              {ag.name.slice(0, 1)}
                            </span>
                            <div>
                              <div className="font-semibold text-slate-100">{ag.name}</div>
                              <div className="text-[10px] text-slate-500">{ag.archetype}</div>
                            </div>
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 whitespace-nowrap">
                          <select
                            value={ag.provider || "openai_compatible"}
                            onChange={(e) => updateAgent(idx, { provider: e.target.value })}
                            className={`bg-slate-950 border rounded px-2 py-1 text-[11px] font-medium ${
                              isAgyDirect
                                ? "border-violet-500/50 text-violet-200"
                                : "border-slate-700 text-slate-300"
                            }`}
                          >
                            <option value="antigravity_cli">⚡ AGY 订阅直连</option>
                            <option value="openai_compatible">🔑 外部 API</option>
                          </select>
                        </td>
                        <td className="py-2.5 pr-3 min-w-[185px]">
                          <select
                            value={ag.agy_model || ""}
                            disabled={!isAgyDirect}
                            onChange={(e) => updateAgent(idx, { agy_model: e.target.value })}
                            className={`w-full bg-slate-950 border rounded px-2 py-1 text-[11px] ${
                              isAgyDirect
                                ? "border-violet-500/40 text-violet-200"
                                : "border-slate-800 text-slate-600 opacity-50 cursor-not-allowed"
                            }`}
                          >
                            <option value="">
                              {isAgyDirect ? "↳ 继承全局默认 AGY 模型" : "— 沙盒统一走上方模块模型"}
                            </option>
                            {agyModels.map((m) => (
                              <option key={m.id} value={m.id}>
                                {m.label}
                              </option>
                            ))}
                            {ag.agy_model && !agyModels.some((m) => m.id === ag.agy_model) && (
                              <option value={ag.agy_model}>{ag.agy_model}</option>
                            )}
                          </select>
                        </td>
                        <td className="py-2.5 pr-3 min-w-[140px]">
                          <input
                            value={ag.primary_model}
                            disabled={isAgyDirect}
                            onChange={(e) => updateAgent(idx, { primary_model: e.target.value })}
                            className={`w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 font-mono text-[11px] ${
                              isAgyDirect ? "text-slate-600 opacity-50 cursor-not-allowed" : "text-cyan-200"
                            }`}
                          />
                        </td>
                        <td className="py-2.5 pr-3 min-w-[130px]">
                          <input
                            value={ag.fallback_model}
                            disabled={isAgyDirect}
                            onChange={(e) => updateAgent(idx, { fallback_model: e.target.value })}
                            className={`w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 font-mono text-[11px] ${
                              isAgyDirect ? "text-slate-600 opacity-50 cursor-not-allowed" : "text-slate-300"
                            }`}
                          />
                        </td>
                        <td className="py-2.5 pr-3 min-w-[205px]">
                          <input
                            value={ag.default_base_url}
                            disabled={isAgyDirect}
                            placeholder={isAgyDirect ? "走本机 AGY 订阅无需 Base URL" : "https://.../v1"}
                            onChange={(e) => updateAgent(idx, { default_base_url: e.target.value })}
                            className={`w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 font-mono text-[10px] ${
                              isAgyDirect ? "text-slate-600 opacity-50 cursor-not-allowed" : "text-slate-200 focus:border-cyan-500 focus:outline-none"
                            }`}
                          />
                        </td>
                        <td className="py-2.5 pr-3 min-w-[215px]">
                          {isAgyDirect ? (
                            <span className="text-[10px] text-slate-500 italic">
                              ⚡ 走本机 AGY 订阅，无需 Key
                            </span>
                          ) : (() => {
                            const draftVal = apiKeyDrafts[ag.id] || "";
                            const markedClear = !!clearApiKeys[ag.id];
                            const revealed = !!revealedKeys[ag.id];
                            const masked = envKeyMasked[ag.id] || "";
                            return (
                              <div className="space-y-1">
                                <div className="flex items-center gap-1">
                                  <div className="relative flex-1 min-w-0">
                                    <input
                                      type={revealed ? "text" : "password"}
                                      value={draftVal}
                                      autoComplete="new-password"
                                      placeholder={
                                        markedClear
                                          ? "已标记清除（点保存生效）"
                                          : hasKey
                                          ? `已配 ${masked || "****"} · 留空不变`
                                          : `粘贴 ${ag.api_key_env || "API Key"}...`
                                      }
                                      onChange={(e) => {
                                        const v = e.target.value;
                                        setApiKeyDrafts((prev) => ({ ...prev, [ag.id]: v }));
                                        if (v && markedClear) {
                                          setClearApiKeys((prev) => ({ ...prev, [ag.id]: false }));
                                        }
                                      }}
                                      className={`w-full bg-slate-950 border rounded pl-2 pr-6 py-1 font-mono text-[10px] focus:outline-none ${
                                        draftVal
                                          ? "border-amber-500/60 text-amber-200"
                                          : markedClear
                                          ? "border-rose-500/60 text-rose-300"
                                          : "border-slate-700 text-slate-200 focus:border-cyan-500"
                                      }`}
                                    />
                                    <button
                                      type="button"
                                      onClick={() =>
                                        setRevealedKeys((prev) => ({ ...prev, [ag.id]: !prev[ag.id] }))
                                      }
                                      className="absolute right-1.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-200"
                                      title={revealed ? "隐藏输入" : "显示输入"}
                                    >
                                      {revealed ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
                                    </button>
                                  </div>
                                  {(hasKey || draftVal || markedClear) && (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        if (draftVal) {
                                          setApiKeyDrafts((prev) => ({ ...prev, [ag.id]: "" }));
                                        } else {
                                          setClearApiKeys((prev) => ({ ...prev, [ag.id]: !prev[ag.id] }));
                                        }
                                      }}
                                      className={`p-1 rounded border text-[10px] transition ${
                                        markedClear
                                          ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
                                          : "bg-slate-900 border-slate-700 text-slate-400 hover:text-rose-300"
                                      }`}
                                      title={
                                        draftVal
                                          ? "撤销输入"
                                          : markedClear
                                          ? "取消清除"
                                          : "标记清除此 Key（保存后生效）"
                                      }
                                    >
                                      <X className="w-3 h-3" />
                                    </button>
                                  )}
                                </div>
                                <div className="flex items-center justify-between text-[9px] font-mono">
                                  <span className="text-slate-500 flex items-center gap-0.5 truncate">
                                    <KeyRound className="w-2.5 h-2.5 shrink-0" />
                                    {ag.api_key_env || `${ag.id.toUpperCase()}_API_KEY`}
                                  </span>
                                  {draftVal ? (
                                    <span className="text-amber-300 shrink-0">待保存(可直接测通)</span>
                                  ) : markedClear ? (
                                    <span className="text-rose-300 shrink-0">保存后清除</span>
                                  ) : hasKey ? (
                                    <span className="text-emerald-400 shrink-0">● 已配置</span>
                                  ) : (
                                    <span className="text-slate-500 shrink-0">○ 未配置</span>
                                  )}
                                </div>
                              </div>
                            );
                          })()}
                        </td>
                        <td className="py-2.5 min-w-[230px]">
                          {(() => {
                            const rMain = probeResults[ag.id];
                            const rFb = probeResults[`${ag.id}:fallback`];
                            const isProbingMain = !!probingKeys[ag.id];
                            const isProbingFb = !!probingKeys[`${ag.id}:fallback`];
                            return (
                              <div className="space-y-1.5">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  {isAgyDirect ? (
                                    <span className="px-2 py-0.5 rounded bg-violet-500/20 text-violet-200 border border-violet-500/40 text-[10px] font-medium">
                                      ⚡ AGY 直连
                                    </span>
                                  ) : (
                                    <span
                                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono border ${
                                        hasKey
                                          ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                          : "bg-slate-800 border-slate-700 text-slate-400"
                                      }`}
                                      title={`环境变量：${ag.api_key_env || "未配置"}`}
                                    >
                                      <span
                                        className={`w-1.5 h-1.5 rounded-full ${
                                          hasKey ? "bg-emerald-400" : "bg-slate-500"
                                        }`}
                                      />
                                      {hasKey ? "Key已配" : "未配Key"}
                                    </span>
                                  )}

                                  <button
                                    type="button"
                                    disabled={isProbingMain || batchProbing}
                                    onClick={() => handleTestAgent(ag, false)}
                                    className="px-2 py-0.5 rounded bg-cyan-600/20 hover:bg-cyan-600/35 border border-cyan-500/45 text-cyan-200 text-[10px] font-medium flex items-center gap-1 disabled:opacity-45 transition"
                                    title={`测试 ${ag.name} 当前配置的主模型连通性`}
                                  >
                                    {isProbingMain ? (
                                      <Loader2 className="w-2.5 h-2.5 animate-spin" />
                                    ) : (
                                      <Activity className="w-2.5 h-2.5" />
                                    )}
                                    {isProbingMain ? "测通中" : "测试连通"}
                                  </button>

                                  {!isAgyDirect && ag.fallback_model.trim() && (
                                    <button
                                      type="button"
                                      disabled={isProbingFb || batchProbing}
                                      onClick={() => handleTestAgent(ag, true)}
                                      className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 text-[10px] flex items-center gap-0.5 disabled:opacity-45 transition"
                                      title={`测试备用模型 L2：${ag.fallback_model}`}
                                    >
                                      {isProbingFb ? (
                                        <Loader2 className="w-2.5 h-2.5 animate-spin" />
                                      ) : (
                                        "测L2"
                                      )}
                                    </button>
                                  )}
                                </div>

                                {rMain && (
                                  <div
                                    className={`text-[10px] leading-snug px-2 py-1 rounded border max-w-[260px] ${
                                      rMain.ok
                                        ? "bg-emerald-950/35 border-emerald-500/35 text-emerald-300"
                                        : "bg-rose-950/35 border-rose-500/40 text-rose-300"
                                    }`}
                                    title={
                                      rMain.ok
                                        ? `模型：${rMain.model_tested}\n路由：${rMain.route_mode || "本机 CLI"}\n接口：${rMain.endpoint}\n回复：${rMain.reply_preview}`
                                        : `模型：${rMain.model_tested}\n路由：${rMain.route_mode || "本机 CLI"}\n接口：${rMain.endpoint}\n错误：${rMain.error_detail}`
                                    }
                                  >
                                    {rMain.ok ? (
                                      <span className="flex items-center gap-1">
                                        <CheckCircle2 className="w-3 h-3 shrink-0" />
                                        <span className="truncate">
                                          正常 · {rMain.latency_ms}ms{rMain.route_mode ? ` · ${rMain.route_mode}` : ""} · {rMain.reply_preview}
                                        </span>
                                      </span>
                                    ) : (
                                      <span className="flex items-start gap-1">
                                        <XCircle className="w-3 h-3 shrink-0 mt-0.5" />
                                        <span className="line-clamp-2">{rMain.error_detail}</span>
                                      </span>
                                    )}
                                  </div>
                                )}

                                {rFb && (
                                  <div
                                    className={`text-[10px] leading-snug px-2 py-0.5 rounded border max-w-[260px] ${
                                      rFb.ok
                                        ? "bg-emerald-950/25 border-emerald-500/30 text-emerald-300"
                                        : "bg-rose-950/25 border-rose-500/35 text-rose-300"
                                    }`}
                                    title={rFb.error_detail || `${rFb.model_tested} · ${rFb.reply_preview}`}
                                  >
                                    {rFb.ok
                                      ? `L2 正常 · ${rFb.latency_ms}ms (${rFb.model_tested})`
                                      : `L2 失败：${rFb.error_detail}`}
                                  </div>
                                )}
                              </div>
                            );
                          })()}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </div>
  );
};
