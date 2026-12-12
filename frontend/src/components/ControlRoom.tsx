import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Bookmark,
  Brain,
  Camera,
  CheckCircle2,
  ChevronDown,
  Copy,
  Download,
  Eye,
  FastForward,
  Flame,
  GitBranch,
  History,
  Lock,
  Pause,
  Play,
  RotateCcw,
  Save,
  Scale,
  Send,
  ShieldCheck,
  SkipForward,
  Sparkles,
  Star,
  Theater,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import { api } from "../api";
import { FloatingMenu } from "./FloatingMenu";
import type {
  AgentRuntimeStatus,
  AntigravityStatus,
  CoDirectorAdvice,
  EpisodeSessionState,
  PactStatus,
  RelationshipState,
  SavedSessionSummary,
  SnapshotMeta,
  StageConfig,
  StageMode,
  TraceEvent,
} from "../types";

interface Props {
  stages: StageConfig[];
  session: EpisodeSessionState | null;
  savedSessions?: SavedSessionSummary[];
  relationships: RelationshipState;
  antigravityStatus: AntigravityStatus;
  onSessionChange: (s: EpisodeSessionState | null) => void;
  onRefreshGlobal: () => void;
  onOpenModelSettings: () => void;
  onOpenWorkbench?: () => void;
}

const ACTS = [
  { num: 1, title: "降临入场" },
  { num: 2, title: "线索勘查" },
  { num: 3, title: "焦点激辩" },
  { num: 4, title: "暗室密谋" },
  { num: 5, title: "终局清算" },
];

const MODE_META: Record<StageMode, { label: string; cls: string }> = {
  pure_coop: {
    label: "纯合作模式 · 共赢出糗",
    cls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  },
  semi_coop: {
    label: "半合作博弈 · 暗契背刺",
    cls: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  },
  versus: {
    label: "阵营对抗 · 双雄厮杀",
    cls: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  },
};

const PACT_STATUS_STYLE: Record<PactStatus, { label: string; cls: string }> = {
  PROPOSED: { label: "⏳ 提议中", cls: "bg-slate-700/80 text-slate-200 border-slate-500/40" },
  ACCEPTED: { label: "🤝 已缔结", cls: "bg-violet-500/20 text-violet-200 border-violet-400/50" },
  REJECTED: { label: "❌ 已拒绝", cls: "bg-slate-800 text-slate-400 border-slate-600/40" },
  HONORED: { label: "✅ 已履约", cls: "bg-emerald-500/20 text-emerald-300 border-emerald-400/50" },
  BETRAYED: { label: "🔪 已背叛", cls: "bg-rose-500/25 text-rose-300 border-rose-500/60" },
};

const QUICK_DRAMA_BUTTONS = [
  { key: "provoke", label: "🔥 挑拨矛盾", cls: "hover:border-rose-500/60 hover:bg-rose-500/10 text-rose-200" },
  { key: "roast_blunder", label: "😂 优雅嘲弄出糗", cls: "hover:border-amber-500/60 hover:bg-amber-500/10 text-amber-200" },
  { key: "call_silent", label: "👁 凝视点名沉默者", cls: "hover:border-sky-500/60 hover:bg-sky-500/10 text-sky-200" },
  { key: "accelerate", label: "⚡ 倒转沙漏加速", cls: "hover:border-violet-500/60 hover:bg-violet-500/10 text-violet-200" },
];

export const ControlRoom: React.FC<Props> = ({
  stages,
  session,
  savedSessions = [],
  relationships,
  antigravityStatus,
  onSessionChange,
  onRefreshGlobal,
  onOpenModelSettings,
  onOpenWorkbench,
}) => {
  const [selectedStageId, setSelectedStageId] = useState<string>(
    stages[0]?.stage_id || "ep01_clocktower_coop"
  );
  const [execMode, setExecMode] = useState<"sandbox" | "live">(() => {
    try {
      const saved = localStorage.getItem("void_corridor_exec_mode");
      if (saved === "live" || saved === "sandbox") return saved;
    } catch {
      // ignore
    }
    return "sandbox";
  });
  const [useAntigravity, setUseAntigravity] = useState<boolean>(true);
  const [showAgyInfo, setShowAgyInfo] = useState<boolean>(false);
  const [showPropsBoard, setShowPropsBoard] = useState<boolean>(true);
  const [showHistoryPanel, setShowHistoryPanel] = useState<boolean>(false);
  const [showExportMenu, setShowExportMenu] = useState<boolean>(false);
  const exportBtnRef = useRef<HTMLButtonElement | null>(null);
  const [historyList, setHistoryList] = useState<SavedSessionSummary[]>(savedSessions);
  const [agyStatus, setAgyStatus] = useState<AntigravityStatus>(antigravityStatus);
  const [coAdvice, setCoAdvice] = useState<CoDirectorAdvice | null>(null);
  const [loadingCoDirector, setLoadingCoDirector] = useState<boolean>(false);
  const [perspective, setPerspective] = useState<string>("god");
  const [drawerAgentId, setDrawerAgentId] = useState<string | null>(null);
  const [noteText, setNoteText] = useState("");
  const [busy, setBusy] = useState(false);
  const [autoPlaying, setAutoPlaying] = useState(false);
  const [onlyBookmarks, setOnlyBookmarks] = useState(false);
  const [snapshots, setSnapshots] = useState<SnapshotMeta[]>([]);
  const [showSnapPanel, setShowSnapPanel] = useState(false);
  const [snapLabel, setSnapLabel] = useState("");
  const [toast, setToast] = useState<string | null>(null);

  const feedEndRef = useRef<HTMLDivElement | null>(null);

  const activeStage = useMemo(
    () => stages.find((s) => s.stage_id === (session?.stage_id || selectedStageId)),
    [stages, session, selectedStageId]
  );

  useEffect(() => {
    if (stages.length === 0) {
      if (selectedStageId !== "") setSelectedStageId("");
    } else if (!stages.some((s) => s.stage_id === selectedStageId)) {
      setSelectedStageId(stages[0].stage_id);
    }
  }, [stages, selectedStageId]);

  // Keep the top mode selector strictly synced with the currently loaded session's REAL execution_mode
  useEffect(() => {
    if (session?.execution_mode === "live" || session?.execution_mode === "sandbox") {
      setExecMode(session.execution_mode);
    }
  }, [session?.session_id, session?.execution_mode]);

  const handleChangeExecMode = async (nextMode: "sandbox" | "live") => {
    setExecMode(nextMode);
    try {
      localStorage.setItem("void_corridor_exec_mode", nextMode);
    } catch {
      // ignore
    }
    if (!session) return;
    try {
      const updated = await api.setExecutionMode(session.session_id, nextMode, perspective);
      onSessionChange(updated);
      refreshSavedSessions();
      flash(
        nextMode === "live"
          ? "🌐 已实时切换当前会话为【正式多模型 API】！下一步发言起直接调用各角色正式 API（Gemini/Claude 走 AGY 订阅直连）"
          : "⚡ 已实时切换当前会话为【沙盒模拟】！下一步发言起全员统一走 AGY 沙盒模型"
      );
    } catch (e: unknown) {
      flash(`切换运行模式失败：${(e as Error).message}`);
    }
  };

  const castMismatch = useMemo(() => {
    if (!session || !activeStage) return false;
    const expected = activeStage.participating_agents || [];
    if (expected.length === 0) return false;
    const actual = Object.keys(session.agents);
    if (actual.length !== expected.length) return true;
    return expected.some((id) => !actual.includes(id));
  }, [session, activeStage]);

  const flash = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 2800);
  };

  // Auto-scroll stage feed when new events arrive
  useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [session?.events.length]);

  // Reload session view whenever perspective changes
  useEffect(() => {
    if (!session) return;
    api
      .getSession(session.session_id, perspective)
      .then((s) => onSessionChange(s))
      .catch(() => {});
  }, [perspective]);

  // Auto-play timer (respects auto_pause_per_round)
  useEffect(() => {
    if (!autoPlaying || !session || session.is_finished) {
      if (session?.is_finished && autoPlaying) setAutoPlaying(false);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const prevAct = session.current_act;
        const next = await api.stepSession(session.session_id, perspective);
        onSessionChange(next);
        if (next.is_finished) {
          setAutoPlaying(false);
          onRefreshGlobal();
          flash("第五幕清算完成！标准产物已写入 outputs/ 与 memory_store/");
        } else if (
          next.director_override.auto_pause_per_round &&
          next.current_act !== prevAct
        ) {
          setAutoPlaying(false);
          flash(`进入第 ${next.current_act} 幕，已触发「小轮自动暂停」留出导演介入窗口`);
        }
      } catch {
        setAutoPlaying(false);
      }
    }, 850);
    return () => clearTimeout(timer);
  }, [autoPlaying, session, perspective]);

  const handleStartEpisode = async () => {
    setBusy(true);
    setAutoPlaying(false);
    try {
      const s = await api.createSession({
        stage_id: selectedStageId,
        execution_mode: execMode,
        use_antigravity: useAntigravity,
      });
      setPerspective("god");
      setSnapshots([]);
      setCoAdvice(null);
      onSessionChange(s);
      refreshSavedSessions();
      flash(`已开机并开启自动保存：${s.stage_title}`);
    } catch (e: unknown) {
      flash(`开机失败：${String(e)}`);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    setHistoryList(savedSessions);
  }, [savedSessions]);

  const refreshSavedSessions = async () => {
    try {
      const res = await api.listSessions();
      setHistoryList(res.sessions || []);
    } catch {
      // ignore
    }
  };

  const handleLoadSavedSession = async (sessionId: string) => {
    setBusy(true);
    setAutoPlaying(false);
    try {
      const loaded = await api.getSession(sessionId, "god");
      setPerspective("god");
      setDrawerAgentId(null);
      setCoAdvice(null);
      setShowHistoryPanel(false);
      onSessionChange(loaded);
      const snaps = await api.listSnapshots(sessionId);
      setSnapshots(snaps);
      flash(`📂 已恢复录制记录：${loaded.stage_title} (${loaded.events.length} 条记录)`);
    } catch (e: unknown) {
      flash(`恢复失败：${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSavedSession = async (sessionId: string) => {
    try {
      const res = await api.deleteSession(sessionId);
      setHistoryList(res.sessions || []);
      if (session?.session_id === sessionId) {
        if (res.latest_session_id) {
          const next = await api.getSession(res.latest_session_id, "god");
          onSessionChange(next);
        } else {
          onSessionChange(null);
        }
      }
      flash("🗑️ 已删除该条录制记录");
    } catch (e: unknown) {
      flash(`删除失败：${(e as Error).message}`);
    }
  };

  const handleExportDownload = (format: "markdown" | "csv" | "json") => {
    if (!session) return;
    setShowExportMenu(false);
    const url = api.exportSessionUrl(session.session_id, format);
    const link = document.createElement("a");
    link.href = url;
    link.download = "";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    const label =
      format === "markdown"
        ? "视频分镜剧本 (.md)"
        : format === "csv"
        ? "剪辑分镜表 (.csv)"
        : "完整结构化数据 (.json)";
    flash(`📥 已开始导出 ${label}`);
  };

  const handleCopyMarkdown = async () => {
    if (!session) return;
    setShowExportMenu(false);
    try {
      const text = await api.fetchSessionExportText(session.session_id, "markdown");
      await navigator.clipboard.writeText(text);
      flash("📋 已将完整视频分镜 Markdown 复制到剪贴板！");
    } catch (e: unknown) {
      flash(`复制失败：${(e as Error).message}`);
    }
  };

  const handleRefreshAgy = async () => {
    const st = await api.getAntigravityStatus();
    setAgyStatus(st);
    flash(st.available ? `✅ 已检测到 agy CLI：${st.binary_path}` : "⚠️ 尚未检测到本地 agy CLI");
  };

  const handleAskCoDirector = async () => {
    if (!session || loadingCoDirector) return;
    setLoadingCoDirector(true);
    try {
      const advice = await api.askCoDirector(session.session_id);
      setCoAdvice(advice);
      flash(
        advice.source === "antigravity"
          ? "⚡ Antigravity 实时副导演已给出 3 条控场方案！"
          : "🧠 实时副导演已结合当前局势生成 3 条短片控场建议"
      );
    } catch (e: unknown) {
      flash(`副导演调用失败：${(e as Error).message}`);
    } finally {
      setLoadingCoDirector(false);
    }
  };

  const handleAdoptCoSuggestion = async (text: string) => {
    if (!session) return;
    await api.injectDirectorNote(session.session_id, text);
    const refreshed = await api.getSession(session.session_id, perspective);
    onSessionChange(refreshed);
    flash("已将副导演方案递交给【观测者·阿卡夏】！");
  };

  const handleStep = async () => {
    if (!session || busy) return;
    setBusy(true);
    try {
      const s = await api.stepSession(session.session_id, perspective);
      onSessionChange(s);
      refreshSavedSessions();
      if (s.is_finished) {
        onRefreshGlobal();
        flash("本期清算完毕，已生成 episode_trace.json 与 settlement_report.json");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleRunRound = async () => {
    if (!session || busy) return;
    setBusy(true);
    try {
      const s = await api.runRound(session.session_id, perspective);
      onSessionChange(s);
      refreshSavedSessions();
      if (s.is_finished) onRefreshGlobal();
    } finally {
      setBusy(false);
    }
  };

  const handleRunAll = async () => {
    if (!session || busy) return;
    setBusy(true);
    setAutoPlaying(false);
    try {
      const s = await api.runAll(session.session_id, perspective);
      onSessionChange(s);
      refreshSavedSessions();
      onRefreshGlobal();
      flash("五幕推演全部完成！已归档标准 JSON 产物与跨期记忆快照");
    } finally {
      setBusy(false);
    }
  };

  const handleReroll = async () => {
    if (!session || busy) return;
    setBusy(true);
    try {
      const s = await api.rerollLast(session.session_id, perspective);
      onSessionChange(s);
      flash("已回滚并重 Roll 上一步生成结果");
    } catch (e: unknown) {
      flash(`无法重 Roll：${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleToggleSpotlight = async (agentId: string) => {
    if (!session) return;
    const s = await api.toggleSpotlight(session.session_id, agentId);
    const filtered = perspective === "god" ? s : await api.getSession(session.session_id, perspective);
    onSessionChange(filtered);
  };

  const handleSendNote = async (presetKey?: string) => {
    if (!session) return;
    if (!presetKey && !noteText.trim()) return;
    await api.injectDirectorNote(session.session_id, presetKey ? "" : noteText.trim(), presetKey);
    const refreshed = await api.getSession(session.session_id, perspective);
    onSessionChange(refreshed);
    if (!presetKey) setNoteText("");
    flash("导演小纸条已递交给【观测者·阿卡夏】，下一轮生效（绝不改分）");
  };

  const handleToggleBookmark = async (ev: TraceEvent) => {
    if (!session) return;
    const s = await api.toggleBookmark(session.session_id, ev.event_id);
    const filtered = perspective === "god" ? s : await api.getSession(session.session_id, perspective);
    onSessionChange(filtered);
  };

  const handleSaveSnapshot = async () => {
    if (!session) return;
    const label = snapLabel.trim() || `Act${session.current_act}-Step${session.step_cursor}`;
    await api.createSnapshot(session.session_id, label);
    const list = await api.listSnapshots(session.session_id);
    setSnapshots(list);
    setSnapLabel("");
    flash(`已保存断点快照：${label}`);
  };

  const handleRestoreSnapshot = async (snap: SnapshotMeta) => {
    if (!session) return;
    const branchName = `what-if-${snap.label.slice(0, 10)}`;
    const s = await api.restoreSnapshot(session.session_id, snap.snapshot_id, branchName);
    const filtered = perspective === "god" ? s : await api.getSession(session.session_id, perspective);
    onSessionChange(filtered);
    setShowSnapPanel(false);
    flash(`已切换至分叉宇宙 [${branchName}]，可注入新小纸条试验不同剧情！`);
  };

  const handleToggleAutoPause = async () => {
    if (!session) return;
    const s = await api.setAutoPause(
      session.session_id,
      !session.director_override.auto_pause_per_round
    );
    const filtered = perspective === "god" ? s : await api.getSession(session.session_id, perspective);
    onSessionChange(filtered);
  };

  const agentList: AgentRuntimeStatus[] = session ? Object.values(session.agents) : [];
  const rankedAgents = useMemo(
    () => [...agentList].sort((a, b) => b.contribution_score - a.contribution_score),
    [agentList]
  );

  const visibleEvents = useMemo(() => {
    if (!session) return [];
    return onlyBookmarks ? session.events.filter((e) => e.bookmarked) : session.events;
  }, [session, onlyBookmarks]);

  const drawerAgent = drawerAgentId && session ? session.agents[drawerAgentId] : null;

  return (
    <div className="flex flex-col h-full overflow-hidden relative">
      {/* Toast Notification */}
      {toast && (
        <div className="fixed top-4 right-6 z-50 bg-violet-950/95 border border-violet-400/50 text-violet-100 px-4 py-2 rounded-lg shadow-2xl text-xs flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-amber-400 shrink-0" />
          <span>{toast}</span>
        </div>
      )}

      {/* TOP BROADCAST CONTROL BAR */}
      <header className="shrink-0 bg-[#0d111c] border-b border-slate-800/90 px-4 py-2.5 flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          {/* Left: Stage selector + Mode badge + Branch */}
          <div className="flex items-center gap-2.5 flex-wrap">
            <select
              value={selectedStageId}
              onChange={(e) => setSelectedStageId(e.target.value)}
              className="bg-slate-900 border border-slate-700 rounded-md px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-violet-500"
            >
              {stages.map((st) => (
                <option key={st.stage_id} value={st.stage_id}>
                  {st.title} ({st.stage_mode} ·{" "}
                  {st.participating_agents && st.participating_agents.length > 0
                    ? `${st.participating_agents.length}人局`
                    : "全员"}
                  )
                </option>
              ))}
            </select>

            <select
              value={execMode}
              onChange={(e) => handleChangeExecMode(e.target.value as "sandbox" | "live")}
              className={`border rounded-md px-2 py-1.5 text-xs font-medium transition ${
                execMode === "live"
                  ? "bg-emerald-950/70 border-emerald-500/60 text-emerald-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
              title="切换后立即对当前会话生效！沙盒模式：全员统一走 AGY 沙盒模型；正式 API 模式：外部角色直连各自配置 API，Gemini/Claude 走各自 AGY 订阅模型"
            >
              <option value="sandbox" className="bg-slate-900 text-slate-200">⚡ 沙盒模拟 (全员走 AGY 订阅)</option>
              <option value="live" className="bg-slate-900 text-emerald-200">🌐 正式多模型 API</option>
            </select>

            <button
              onClick={() => setShowAgyInfo((v) => !v)}
              className={`px-2.5 py-1.5 rounded-md border text-[11px] font-medium flex items-center gap-1 transition ${
                agyStatus.available
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                  : "bg-violet-500/15 border-violet-500/40 text-violet-200 hover:bg-violet-500/25"
              }`}
              title="点击查看 Antigravity 订阅额度联动状态（阿卡夏 / 复盘日记 / 剧本工坊 / 副导演）"
            >
              <Zap className="w-3.5 h-3.5" />
              {agyStatus.available ? "AGY 订阅已联通" : "AGY 订阅通道"}
            </button>

            <button
              onClick={handleStartEpisode}
              disabled={busy}
              className="px-3 py-1.5 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold transition flex items-center gap-1.5 shadow-lg shadow-violet-900/30"
            >
              <Play className="w-3.5 h-3.5" />
              {session ? "新开一期" : "开机录制"}
            </button>

            <button
              onClick={() => {
                refreshSavedSessions();
                setShowHistoryPanel((v) => !v);
                setShowExportMenu(false);
              }}
              className={`px-2.5 py-1.5 rounded-md border text-xs font-medium flex items-center gap-1 transition ${
                showHistoryPanel
                  ? "bg-cyan-500/20 border-cyan-400/60 text-cyan-200"
                  : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
              }`}
              title="查看并恢复自动保存的导演台历史录制记录（重启或刷新不丢失）"
            >
              <History className="w-3.5 h-3.5 text-cyan-400" />
              录制记录 ({historyList.length})
            </button>

            {session && (
              <>
                <span
                  className={`px-2.5 py-1 rounded-full border text-[11px] font-medium ${
                    MODE_META[session.stage_mode].cls
                  }`}
                >
                  {MODE_META[session.stage_mode].label}
                </span>
                <span className="px-2 py-1 rounded bg-slate-800/80 border border-slate-700 text-[11px] text-cyan-300 flex items-center gap-1">
                  <GitBranch className="w-3 h-3" /> {session.active_branch}
                </span>
              </>
            )}
          </div>

          {/* Right: Playback & Soul Controls */}
          {session && (
            <div className="flex items-center gap-1.5 flex-wrap">
              <button
                onClick={() => setAutoPlaying((v) => !v)}
                disabled={session.is_finished}
                className={`px-2.5 py-1.5 rounded-md text-xs font-medium flex items-center gap-1 border transition ${
                  autoPlaying
                    ? "bg-amber-500/20 border-amber-400/60 text-amber-200"
                    : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                }`}
              >
                {autoPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                {autoPlaying ? "暂停" : "播放"}
              </button>

              <button
                onClick={handleStep}
                disabled={busy || session.is_finished}
                className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-100 flex items-center gap-1 disabled:opacity-40"
                title="单步推演"
              >
                <SkipForward className="w-3.5 h-3.5 text-cyan-400" /> 单步
              </button>

              <button
                onClick={handleRunRound}
                disabled={busy || session.is_finished}
                className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-100 flex items-center gap-1 disabled:opacity-40"
                title="推演一小轮并自动停下"
              >
                <FastForward className="w-3.5 h-3.5 text-violet-400" /> 小轮
              </button>

              <button
                onClick={handleRunAll}
                disabled={busy || session.is_finished}
                className="px-2.5 py-1.5 rounded-md bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/50 text-xs text-emerald-200 disabled:opacity-40"
              >
                直通终局
              </button>

              <button
                onClick={handleReroll}
                disabled={busy || session.events.length === 0}
                className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-amber-200 flex items-center gap-1 disabled:opacity-40"
                title="回滚并重Roll上一句"
              >
                <RotateCcw className="w-3.5 h-3.5" /> 重Roll
              </button>

              <button
                onClick={() => setShowSnapPanel((v) => !v)}
                className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-sky-200 flex items-center gap-1"
              >
                <Camera className="w-3.5 h-3.5" /> 快照 ({snapshots.length})
              </button>

              {/* Export Dropdown */}
              <div>
                <button
                  ref={exportBtnRef}
                  onClick={() => {
                    setShowExportMenu((v) => !v);
                    setShowHistoryPanel(false);
                  }}
                  className={`px-2.5 py-1.5 rounded-md border text-xs font-semibold flex items-center gap-1 transition ${
                    showExportMenu
                      ? "bg-emerald-600 border-emerald-400 text-white shadow-lg shadow-emerald-950/50"
                      : "bg-emerald-600/20 hover:bg-emerald-600/35 border-emerald-500/50 text-emerald-200"
                  }`}
                  title="将当前导演台跑出的分镜、交互记录与结算结果导出为文件"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>导出结果</span>
                  <ChevronDown
                    className={`w-3 h-3 opacity-80 transition-transform ${
                      showExportMenu ? "rotate-180" : ""
                    }`}
                  />
                </button>
                <FloatingMenu
                  open={showExportMenu}
                  anchorRef={exportBtnRef}
                  onClose={() => setShowExportMenu(false)}
                  align="right"
                  widthClassName="w-72"
                  className="space-y-1"
                >
                  <div className="px-2.5 py-1.5 text-[11px] font-semibold text-slate-200 border-b border-slate-800/90">
                    导出当前推演实录 ({session.events.length} 条记录)
                  </div>
                  <button
                    onClick={() => handleExportDownload("markdown")}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-emerald-500/15 text-emerald-200 flex flex-col gap-0.5 transition"
                  >
                    <span className="font-semibold">🎬 导出视频分镜剧本 (.md)</span>
                    <span className="text-[10px] text-slate-400">
                      按五幕排版，含道具状态表、镜头画面、OS与台词
                    </span>
                  </button>
                  <button
                    onClick={() => handleExportDownload("csv")}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-cyan-500/15 text-cyan-200 flex flex-col gap-0.5 transition"
                  >
                    <span className="font-semibold">📊 导出剪辑分镜表 (.csv)</span>
                    <span className="text-[10px] text-slate-400">
                      UTF-8 Excel/WPS 直开，逐条镜头表方便剪辑
                    </span>
                  </button>
                  <button
                    onClick={() => handleExportDownload("json")}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-violet-500/15 text-violet-200 flex flex-col gap-0.5 transition"
                  >
                    <span className="font-semibold">📦 导出完整结构化数据 (.json)</span>
                    <span className="text-[10px] text-slate-400">
                      含完整 Stage、PropStates、Pacts 与结算账本
                    </span>
                  </button>
                  <div className="border-t border-slate-800/90 pt-1">
                    <button
                      onClick={handleCopyMarkdown}
                      className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/90 text-slate-200 flex items-center gap-1.5 text-[11px] font-semibold transition"
                    >
                      <Copy className="w-3.5 h-3.5 text-amber-300 shrink-0" /> 一键复制分镜 Markdown
                    </button>
                  </div>
                </FloatingMenu>
              </div>

              {/* God View ⇄ Single Agent Perspective Filter */}
              <div className="flex items-center gap-1 bg-slate-900 border border-violet-500/40 rounded-md px-2 py-1">
                <Eye className="w-3.5 h-3.5 text-violet-400" />
                <select
                  value={perspective}
                  onChange={(e) => setPerspective(e.target.value)}
                  className="bg-transparent text-xs text-violet-100 focus:outline-none"
                  title="上帝视角 ⇄ 单角色视角物理隔离抽检滤镜"
                >
                  <option value="god" className="bg-slate-900">
                    👁 上帝视角 (全览)
                  </option>
                  {agentList.map((a) => (
                    <option key={a.agent_id} value={a.agent_id} className="bg-slate-900">
                      🎭 {a.name} 视角 (隔离滤镜)
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
        </div>

        {/* Second row: 5-Act Stepper + Mistakes + Auto-pause + Canary counter */}
        {session && (
          <div className="flex items-center justify-between gap-3 pt-1 border-t border-slate-800/60 flex-wrap">
            <div className="flex items-center gap-1.5">
              {ACTS.map((act) => {
                const done = session.current_act > act.num || session.is_finished;
                const active = session.current_act === act.num && !session.is_finished;
                return (
                  <div
                    key={act.num}
                    className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] border transition ${
                      active
                        ? "bg-violet-600/25 border-violet-400 text-violet-100 font-semibold"
                        : done
                        ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                        : "bg-slate-900/60 border-slate-800 text-slate-500"
                    }`}
                  >
                    <span className="font-mono">Act {act.num}</span>
                    <span>{act.title}</span>
                  </div>
                );
              })}
            </div>

            <div className="flex items-center gap-3 text-xs">
              <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={session.director_override.auto_pause_per_round}
                  onChange={handleToggleAutoPause}
                  className="accent-violet-500"
                />
                <span>换幕自动暂停</span>
              </label>

              <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-rose-300 font-mono">
                容错剩余：{Math.max(0, session.max_mistakes - session.mistakes_used)}/{session.max_mistakes}
              </span>

              <span
                className="px-2 py-0.5 rounded bg-amber-950/50 border border-amber-500/35 text-amber-200 font-mono"
                title="本局严格限制每位参演 AI 主动发起一对一加密私信的次数上限"
              >
                ✉️ 私信限额：每人 {session.private_dm_limit_per_agent ?? activeStage?.private_dm_limit_per_agent ?? 1} 次
              </span>

              <span
                className="px-2 py-0.5 rounded bg-cyan-950/60 border border-cyan-500/30 text-cyan-300 flex items-center gap-1"
                title="每次单步/小轮/书签/快照变更都会自动持久化到 memory_store/sessions/，刷新或重启不丢失"
              >
                <Save className="w-3 h-3" /> 已自动保存
              </span>

              <span
                className="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/30 text-emerald-300 flex items-center gap-1"
                title="每次模型发言前均通过金丝雀防泄漏网关断言"
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                金丝雀隔离通过 {session.canary_checks_passed} 次
              </span>

              {session.agy_calls_count > 0 && (
                <span
                  className="px-2 py-0.5 rounded bg-violet-950/70 border border-violet-500/40 text-violet-200 flex items-center gap-1 font-mono"
                  title="本局已通过本地 agy CLI 调用 Antigravity 订阅的累计次数"
                >
                  <Zap className="w-3 h-3 text-amber-400" />
                  AGY 订阅调用 {session.agy_calls_count} 次
                </span>
              )}
            </div>
          </div>
        )}

        {/* Antigravity Subscription Status Popover */}
        {showAgyInfo && (
          <div className="mt-1 p-3 rounded-lg bg-slate-900/95 border border-violet-500/40 flex flex-col gap-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-violet-200 flex items-center gap-1.5">
                <Zap className="w-3.5 h-3.5 text-amber-400" /> Antigravity 订阅额度联动状态 (全链路 6 大模块)
              </span>
              <button onClick={() => setShowAgyInfo(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex flex-wrap gap-2 text-[11px]">
              <span className="px-2 py-0.5 rounded bg-violet-950/70 border border-violet-500/30 text-violet-200">
                ✓ 观测者·阿卡夏
              </span>
              <span className="px-2 py-0.5 rounded bg-emerald-950/70 border border-emerald-500/30 text-emerald-200">
                ✓ 沙盒 8 大角色分饰模拟
              </span>
              <span className="px-2 py-0.5 rounded bg-emerald-950/70 border border-emerald-500/30 text-emerald-200">
                ✓ 第四幕暗室密谋私聊
              </span>
              <span className="px-2 py-0.5 rounded bg-violet-950/70 border border-violet-500/30 text-violet-200">
                ✓ 赛后去道具化日记 (单次批量)
              </span>
              <span className="px-2 py-0.5 rounded bg-violet-950/70 border border-violet-500/30 text-violet-200">
                ✓ 剧本工坊 AI 生成
              </span>
              <span className="px-2 py-0.5 rounded bg-violet-950/70 border border-violet-500/30 text-violet-200">
                ✓ 实时 AI 副导演
              </span>
            </div>
            <div className="flex items-center justify-between gap-3 flex-wrap pt-1 border-t border-slate-800">
              {agyStatus.available ? (
                <span className="text-emerald-300 font-mono text-[11px]">
                  ✅ 已检测到原生 CLI：{agyStatus.binary_path}（将直接消耗你的 Antigravity 订阅额度）
                </span>
              ) : (
                <div className="space-y-1 text-[11px] text-amber-200">
                  <div>
                    ⚠️ 本机尚未检测到 <code className="text-cyan-300">agy</code> CLI（当前自动无缝回退本地引擎，零报错）。在 PowerShell 执行下方命令安装并运行 <code className="text-cyan-300">agy</code> 登录订阅账号即可实时切换：
                  </div>
                  <div className="font-mono bg-slate-950 border border-slate-700 rounded px-2.5 py-1 text-emerald-300 select-all">
                    {agyStatus.install_command_windows}
                  </div>
                </div>
              )}
              <div className="flex items-center gap-3">
                <label className="flex items-center gap-1.5 text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={useAntigravity}
                    onChange={(e) => setUseAntigravity(e.target.checked)}
                    className="accent-violet-500"
                  />
                  <span>新开一期启用 AGY 订阅</span>
                </label>
                <button
                  onClick={onOpenModelSettings}
                  className="px-2.5 py-1 rounded bg-cyan-600/30 hover:bg-cyan-600/50 border border-cyan-400/50 text-cyan-200 text-[11px]"
                >
                  ⚙️ 切换模型路由
                </button>
                <button
                  onClick={handleRefreshAgy}
                  className="px-2.5 py-1 rounded bg-violet-600 hover:bg-violet-500 text-white text-[11px]"
                >
                  重新检测 CLI
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Saved Session History Popover */}
        {showHistoryPanel && (
          <div className="mt-1 p-3 rounded-lg bg-slate-900/95 border border-cyan-500/40 flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-cyan-300 flex items-center gap-1.5">
                <History className="w-3.5 h-3.5" /> 自动保存的导演台录制记录 (memory_store/sessions/)
              </span>
              <button
                onClick={() => setShowHistoryPanel(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            {historyList.length === 0 ? (
              <div className="text-xs text-slate-400 py-1">
                暂无历史录制记录。点击「开机录制」后，每一步推演都会自动落盘保存，刷新或重启页面自动恢复。
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2 max-h-56 overflow-y-auto pr-1">
                {historyList.map((item) => {
                  const isCurrent = session?.session_id === item.session_id;
                  return (
                    <div
                      key={item.session_id}
                      className={`p-2.5 rounded-lg border text-xs flex items-center justify-between gap-2 transition ${
                        isCurrent
                          ? "bg-cyan-500/15 border-cyan-400/60 text-white"
                          : "bg-slate-950/80 border-slate-800 text-slate-200 hover:border-slate-600"
                      }`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="font-semibold truncate flex items-center gap-1.5">
                          <span className="truncate">{item.stage_title}</span>
                          <span
                            className={`text-[9px] px-1.5 py-0.5 rounded border shrink-0 ${
                              item.is_finished
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                : "bg-amber-500/15 border-amber-500/40 text-amber-200"
                            }`}
                          >
                            {item.is_finished ? "已完结" : `Act ${item.current_act}`}
                          </span>
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono mt-0.5 truncate">
                          {item.session_id} · {item.event_count} 条事件 · {item.agent_count} 人 ·{" "}
                          {item.updated_at.slice(0, 16).replace("T", " ")}
                        </div>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          onClick={() => handleLoadSavedSession(item.session_id)}
                          disabled={busy || isCurrent}
                          className="px-2 py-1 rounded bg-violet-600 hover:bg-violet-500 disabled:bg-slate-800 disabled:text-slate-500 text-white text-[10px] font-semibold"
                        >
                          {isCurrent ? "当前" : "载入"}
                        </button>
                        <button
                          onClick={() => handleDeleteSavedSession(item.session_id)}
                          className="p-1 rounded text-slate-500 hover:text-rose-400 hover:bg-rose-950/50"
                          title="删除此条录制记录"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* Snapshot & What-If Branch Popover */}
        {showSnapPanel && session && (
          <div className="mt-1 p-3 rounded-lg bg-slate-900/95 border border-sky-500/40 flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-sky-300 flex items-center gap-1.5">
                <GitBranch className="w-3.5 h-3.5" /> 断点快照与 What-If 分叉推演
              </span>
              <button onClick={() => setShowSnapPanel(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex gap-2">
              <input
                value={snapLabel}
                onChange={(e) => setSnapLabel(e.target.value)}
                placeholder="输入快照名（如：第四幕密谋前）..."
                className="flex-1 bg-slate-950 border border-slate-700 rounded px-2.5 py-1 text-xs"
              />
              <button
                onClick={handleSaveSnapshot}
                className="px-3 py-1 rounded bg-sky-600 hover:bg-sky-500 text-white text-xs font-medium"
              >
                保存当前节点
              </button>
            </div>
            {snapshots.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {snapshots.map((sn) => (
                  <button
                    key={sn.snapshot_id}
                    onClick={() => handleRestoreSnapshot(sn)}
                    className="px-2.5 py-1 rounded bg-slate-800 hover:bg-sky-900/60 border border-slate-700 hover:border-sky-400 text-xs text-slate-200 flex items-center gap-1.5"
                  >
                    <span>📸 {sn.label}</span>
                    <span className="text-[10px] text-slate-400">
                      (Act {sn.act} · {sn.event_count}条)
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </header>

      {/* EMPTY STATE IF NO SESSION YET */}
      {!session ? (
        <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
          <div className="w-16 h-16 rounded-2xl bg-violet-600/20 border border-violet-500/40 flex items-center justify-center mb-4">
            <Theater className="w-8 h-8 text-violet-400" />
          </div>
          <h2 className="text-xl font-bold text-slate-100 mb-2">虚无回廊 · 总导演导播台已就绪</h2>
          <p className="text-sm text-slate-400 max-w-lg mb-6">
            选择上方任意一期关卡剧本（纯合作 / 半合作 / 阵营对抗），点击「开机录制」进入五幕剧实时导播。
            支持单步推演、聚光灯调度、导演小纸条拱火、上帝视角⇄单角色隔离切换与断点分叉！
          </p>
          {stages.length === 0 ? (
            <button
              onClick={onOpenWorkbench}
              className="px-5 py-2.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-white font-semibold text-sm flex items-center gap-2 shadow-xl shadow-violet-900/40"
            >
              📝 当前剧本库为空 · 前往剧本工坊创作首期剧本 →
            </button>
          ) : (
            <button
              onClick={handleStartEpisode}
              className="px-5 py-2.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-white font-semibold text-sm flex items-center gap-2 shadow-xl shadow-violet-900/40"
            >
              <Play className="w-4 h-4" /> 立即开机：
              {activeStage ? `《${activeStage.title}》` : "开始录制"}
            </button>
          )}
        </div>
      ) : (
        /* THREE-COLUMN MAIN CONTROL ROOM */
        <div className="flex-1 grid grid-cols-12 min-h-0 overflow-hidden">
          {/* LEFT COLUMN: PARTICIPATING ACTOR SEATS (3 cols) */}
          <aside className="col-span-3 border-r border-slate-800/90 bg-[#0a0d16] flex flex-col min-h-0">
            <div className="px-3 py-2 border-b border-slate-800/80 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-200 tracking-wide">
                参演演员席 ({agentList.length}) · 聚光灯与底牌
              </span>
              <span className="text-[11px] text-amber-300">
                🌟 聚焦 {session.director_override.spotlight_agents.length} 人
              </span>
            </div>
            <div className="flex-1 overflow-y-auto p-2.5 space-y-2">
              {agentList.map((ag) => {
                const healthDot =
                  ag.health === "green"
                    ? "bg-emerald-400 shadow-emerald-400/50"
                    : ag.health === "yellow"
                    ? "bg-amber-400 shadow-amber-400/50"
                    : "bg-rose-500 shadow-rose-500/50";
                const isSelected = drawerAgentId === ag.agent_id;
                return (
                  <div
                    key={ag.agent_id}
                    onClick={() => setDrawerAgentId(isSelected ? null : ag.agent_id)}
                    className={`group rounded-lg p-2.5 border transition cursor-pointer ${
                      ag.spotlight
                        ? "bg-amber-500/10 border-amber-400/50 shadow-md shadow-amber-950/30"
                        : isSelected
                        ? "bg-slate-800/90 border-violet-500/60"
                        : "bg-slate-900/70 border-slate-800 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <div
                          className="w-7 h-7 rounded-lg flex items-center justify-center text-xs font-bold text-white shrink-0"
                          style={{ backgroundColor: ag.avatar_color }}
                        >
                          {ag.name.slice(0, 1)}
                        </div>
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="text-xs font-semibold text-slate-100 truncate">
                              {ag.name}
                            </span>
                            <span
                              className={`w-2 h-2 rounded-full shadow ${healthDot}`}
                              title={`API 健康度：${ag.health}`}
                            />
                            {ag.faction_name && (
                              <span className="text-[10px] px-1.5 py-0.2 rounded bg-slate-800 text-slate-300 border border-slate-700 truncate">
                                {ag.faction_name}
                              </span>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-400 truncate">{ag.archetype}</div>
                        </div>
                      </div>

                      {/* Spotlight toggle */}
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleToggleSpotlight(ag.agent_id);
                        }}
                        className={`p-1 rounded-md border transition ${
                          ag.spotlight
                            ? "bg-amber-400/20 border-amber-400 text-amber-300"
                            : "bg-slate-950/60 border-slate-800 text-slate-500 hover:text-amber-300"
                        }`}
                        title="切换聚光灯权重 (spotlight_agents)"
                      >
                        <Star className={`w-3.5 h-3.5 ${ag.spotlight ? "fill-amber-300" : ""}`} />
                      </button>
                    </div>

                    {/* Metrics row */}
                    <div className="mt-2 flex items-center justify-between text-[11px] text-slate-300">
                      <span className="font-mono text-cyan-300 font-semibold">
                        🧬 {ag.shards_current} 源质
                      </span>
                      <div className="flex items-center gap-1.5 text-[10px]">
                        <span className="text-slate-400">发言 {ag.speech_count}</span>
                        <span
                          className="px-1 py-0.5 rounded bg-slate-800/90 text-amber-200/90 font-mono"
                          title={`私信已主动发起 ${ag.dm_sent_count ?? 0} / 上限 ${session.private_dm_limit_per_agent ?? 1} 次`}
                        >
                          ✉️ {ag.dm_sent_count ?? 0}/{session.private_dm_limit_per_agent ?? 1}
                        </span>
                        {(ag.discovered_hidden_rules?.length ?? 0) > 0 && (
                          <span
                            className="px-1 py-0.5 rounded bg-amber-500/20 text-amber-200 font-medium"
                            title="已洞察隐藏法则数"
                          >
                            💡 {ag.discovered_hidden_rules?.length}
                          </span>
                        )}
                        {ag.blunder_count > 0 && (
                          <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 font-medium">
                            😂 {ag.blunder_count}
                          </span>
                        )}
                        {ag.hero_correction_count > 0 && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 font-medium">
                            ✨ {ag.hero_correction_count}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </aside>

          {/* CENTER COLUMN: INTERACTIVE PROPS BOARD + DUAL-TRACK STORYBOARD FEED (6 cols) */}
          <main className="col-span-6 flex flex-col min-h-0 bg-[#070910] relative">
            <div className="px-4 py-2 border-b border-slate-800/80 bg-[#0b0e18] flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-slate-100">
                  表里双轨主舞台 · 视频分镜流
                </span>
                {perspective !== "god" && (
                  <span className="px-2 py-0.5 rounded-full bg-violet-500/20 border border-violet-400/50 text-[10px] text-violet-200">
                    🔒 单角色隔离滤镜：{session.agents[perspective]?.name}（已隐藏其余 {Math.max(0, agentList.length - 1)} 人 OS 与底牌）
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                {activeStage && (
                  <button
                    onClick={() => setShowPropsBoard((v) => !v)}
                    className={`px-2 py-1 rounded text-[11px] flex items-center gap-1 border transition ${
                      showPropsBoard
                        ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                    title="展开/收起本场可交互场景道具与机关实时状态板"
                  >
                    🗺️ 场景机关 ({session.explored_actions.length}/{Object.keys(activeStage.valid_actions_map).length})
                  </button>
                )}
                <button
                  onClick={() => setOnlyBookmarks((v) => !v)}
                  className={`px-2 py-1 rounded text-[11px] flex items-center gap-1 border transition ${
                    onlyBookmarks
                      ? "bg-amber-500/20 border-amber-400/60 text-amber-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Bookmark className="w-3 h-3" /> 高光书签 ({session.bookmarks.length})
                </button>
              </div>
            </div>

            {/* INTERACTIVE STAGE PROPS & MECHANISM VISUAL STATUS BOARD */}
            {showPropsBoard && activeStage && (
              <div className="border-b border-slate-800/90 bg-[#0b101d] px-4 py-3 space-y-2.5 max-h-[260px] overflow-y-auto shrink-0">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-[11px] font-bold text-cyan-300 shrink-0">
                      🗺️ 现场可交互物品与机关状态板
                    </span>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-emerald-300 shrink-0">
                      {activeStage.game_format === "custom_framework" ||
                      (activeStage.custom_phases && activeStage.custom_phases.length > 0)
                        ? `🧠 自由定制框架${session.current_phase_title ? ` · ${session.current_phase_title}` : ""}`
                        : activeStage.game_format === "silent_interrogation"
                        ? "🤫 绝对禁言·逐个问询"
                        : activeStage.game_format === "variety_game"
                        ? "🎲 高智商博弈综艺"
                        : `核心里程碑 ${session.unlocked_milestones.length}/${session.required_milestones.length}`}
                    </span>
                    {activeStage.standard_answer?.require_answer_match && (
                      <span
                        className={`text-[10px] font-mono px-1.5 py-0.5 rounded border shrink-0 ${
                          session.answer_verified
                            ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-200"
                            : "bg-amber-500/15 border-amber-500/40 text-amber-200"
                        }`}
                      >
                        {session.answer_verified ? "🎯 终局答案已核验" : "🔐 需提交正确答案核验"}
                      </span>
                    )}
                  </div>
                  <span className="text-[10px] text-slate-400">
                    实时记录每个道具是否被交互、由谁操作及交互后的即时画面结果
                  </span>
                </div>

                {(activeStage.story_background || activeStage.synopsis) && (
                  <div className="text-[11px] text-slate-300/90 bg-slate-950/70 border border-slate-800/80 rounded-lg px-2.5 py-1.5 leading-relaxed">
                    <span className="text-violet-300 font-semibold mr-1">🎬 场景背景设定：</span>
                    {activeStage.story_background || activeStage.synopsis}
                  </div>
                )}

                {activeStage.visual_direction &&
                  (activeStage.visual_direction.art_style ||
                    activeStage.visual_direction.lighting ||
                    activeStage.visual_direction.camera_notes) && (
                    <div className="text-[10px] text-fuchsia-200/90 bg-fuchsia-950/20 border border-fuchsia-500/30 rounded-lg px-2.5 py-1.5 flex flex-wrap gap-x-3 gap-y-1">
                      <span className="font-bold text-fuchsia-300">🎨 视频美术设定：</span>
                      {activeStage.visual_direction.art_style && (
                        <span>风格：{activeStage.visual_direction.art_style}</span>
                      )}
                      {activeStage.visual_direction.lighting && (
                        <span>光影：{activeStage.visual_direction.lighting}</span>
                      )}
                      {activeStage.visual_direction.camera_notes && (
                        <span>镜头：{activeStage.visual_direction.camera_notes}</span>
                      )}
                    </div>
                  )}

                {activeStage.scene_props && activeStage.scene_props.length > 0 && (
                  <div className="rounded-lg bg-sky-950/20 border border-sky-500/30 px-2.5 py-1.5 space-y-1">
                    <div className="text-[10px] font-bold text-sky-300">
                      🏛️ 舞台物理实体布景 ({activeStage.scene_props.length} 件)
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {activeStage.scene_props.map((sp) => (
                        <span
                          key={sp.prop_id}
                          className="text-[10px] px-2 py-0.5 rounded bg-slate-900 border border-sky-500/30 text-sky-200"
                          title={`${sp.location ? `[${sp.location}] ` : ""}${sp.appearance}${sp.interactive_hint ? ` · ${sp.interactive_hint}` : ""}`}
                        >
                          🏛️ {sp.name}
                          {sp.location ? <span className="text-slate-400"> ({sp.location})</span> : null}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {activeStage.hidden_rules && activeStage.hidden_rules.length > 0 && (
                  <div className="rounded-lg bg-amber-950/20 border border-amber-500/30 px-2.5 py-2 space-y-1">
                    <div className="flex items-center justify-between text-[10px]">
                      <span className="font-bold text-amber-300">
                        💡 可挖掘隐藏法则 ({(session.public_discovered_rules || []).length}/{activeStage.hidden_rules.length} 已公开)
                      </span>
                      <span className="text-slate-400">提问阿卡夏或自主推理发掘，发现者可决定共享或藏私</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {activeStage.hidden_rules.map((hr) => {
                        const isPub = (session.public_discovered_rules || []).includes(hr.rule_id);
                        const finders = agentList
                          .filter((a) => (a.discovered_hidden_rules || []).includes(hr.rule_id))
                          .map((a) => a.name);
                        const visibleTitle = perspective === "god" || isPub || finders.length > 0 ? hr.title : "???（尚未发掘）";
                        return (
                          <span
                            key={hr.rule_id}
                            className={`text-[10px] px-2 py-0.5 rounded border ${
                              isPub
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                                : finders.length > 0
                                ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                                : "bg-slate-900 border-slate-700 text-slate-400"
                            }`}
                            title={perspective === "god" || isPub ? hr.truth_content : "尚未公开"}
                          >
                            {isPub ? "📢 " : finders.length > 0 ? "🤫 " : "🔒 "}
                            {visibleTitle}
                            {finders.length > 0 && `（${finders.join("、")}${isPub ? "已公开" : "私密掌握"}）`}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                )}

                {castMismatch && (
                  <div className="p-2.5 rounded-lg bg-amber-950/40 border border-amber-500/50 flex items-center justify-between gap-2 flex-wrap text-[11px] text-amber-200">
                    <span>
                      ⚠️ 当前剧本最新配置的参演阵容为{" "}
                      <strong>{activeStage.participating_agents?.length} 人</strong>，与本条旧录制会话（
                      {agentList.length} 人）不一致。
                    </span>
                    <button
                      onClick={handleStartEpisode}
                      disabled={busy}
                      className="px-2.5 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white font-semibold shrink-0"
                    >
                      🔄 按最新阵容重新开拍
                    </button>
                  </div>
                )}

                {session.custom_state && Object.keys(session.custom_state).length > 0 && (
                  <div className="rounded-lg bg-emerald-950/25 border border-emerald-500/35 px-2.5 py-2 space-y-1">
                    <div className="flex items-center justify-between text-[10px]">
                      <span className="font-bold text-emerald-300">
                        📊 实时局内博弈状态板 (custom_state)
                      </span>
                      {session.eliminated_agents && session.eliminated_agents.length > 0 && (
                        <span className="text-rose-300 font-semibold">
                          💀 已淘汰：{session.eliminated_agents.map((id) => session.agents[id]?.name || id).join("、")}
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                      {Object.entries(session.custom_state)
                        .filter(([k]) => !["private_views", "private_hands", "private_info"].includes(k))
                        .map(([k, v]) => (
                          <span
                            key={k}
                            className="px-2 py-0.5 rounded bg-slate-950/80 border border-emerald-500/30 text-emerald-200"
                          >
                            {k}: {typeof v === "object" ? JSON.stringify(v) : String(v)}
                          </span>
                        ))}
                    </div>
                  </div>
                )}

                {activeStage.custom_phases && activeStage.custom_phases.length > 0 && (
                  <div className="rounded-lg bg-violet-950/20 border border-violet-500/30 px-2.5 py-1.5 space-y-1">
                    <div className="text-[10px] font-bold text-violet-300">
                      🧩 自定义赛制阶段流程 ({activeStage.custom_phases.length} 阶段)
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {activeStage.custom_phases.map((ph, idx) => {
                        const isCur = session.current_phase_id === ph.phase_id;
                        const isDone = (session.phase_history || []).some((h) => h.phase_id === ph.phase_id);
                        return (
                          <span
                            key={ph.phase_id + idx}
                            className={`text-[10px] px-2 py-0.5 rounded border ${
                              isCur
                                ? "bg-violet-500/30 border-violet-400 text-white font-bold"
                                : isDone
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                                : "bg-slate-900 border-slate-700 text-slate-400"
                            }`}
                          >
                            {idx + 1}. {ph.title}
                            {ph.evaluator !== "none" ? ` (${ph.evaluator})` : ""}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                )}

                {activeStage.game_format === "custom_framework" &&
                Object.keys(activeStage.valid_actions_map).length === 0 ? (
                  <div className="p-2.5 rounded-lg bg-emerald-950/25 border border-emerald-500/35 text-[11px] text-emerald-200 leading-relaxed">
                    🧠 <strong>自由定制框架模式</strong>：引擎正严格按编剧自定义的阶段积木与确定性博弈裁判算子推进，无需传统密室道具表！
                  </div>
                ) : activeStage.game_format === "silent_interrogation" &&
                Object.keys(activeStage.valid_actions_map).length === 0 ? (
                  <div className="p-2.5 rounded-lg bg-violet-950/35 border border-violet-500/40 text-[11px] text-violet-200 leading-relaxed">
                    🤫 <strong>绝对禁言·逐个问询赛制</strong>：第 1 幕自由交流后，第 2/3 幕将由引擎自动逐个私密问询每位少女（只能选择「保持沉默+内心OS」或「正式作答+推理链」），每轮结束后由阿卡夏统一公屏揭晓！
                  </div>
                ) : Object.keys(activeStage.valid_actions_map).length === 0 ? (
                  <div className="p-3 rounded-lg bg-amber-950/35 border border-amber-500/40 flex items-center justify-between gap-3 flex-wrap text-xs">
                    <div className="text-amber-200 leading-relaxed">
                      ⚠️ <strong>当前剧本尚未配置任何可交互物品与机关（空白草稿）</strong>：因此角色目前只能口头观察，无法产生具象的物品互动画面。
                    </div>
                    {onOpenWorkbench && (
                      <button
                        onClick={onOpenWorkbench}
                        className="px-3 py-1.5 rounded-md bg-amber-600 hover:bg-amber-500 text-white text-[11px] font-semibold shrink-0"
                      >
                        📝 前往剧本工坊配置道具与机关 →
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    {Object.values(activeStage.valid_actions_map).map((act) => {
                      const rec = session.prop_states?.[act.action_id];
                      const done = Boolean(rec) || session.explored_actions.includes(act.action_id);
                      const isMsUnlocked =
                        act.unlocks_milestone && session.unlocked_milestones.includes(act.unlocks_milestone);
                      const cardCls = done
                        ? act.is_trap
                          ? "bg-rose-950/35 border-rose-500/50"
                          : isMsUnlocked
                          ? "bg-emerald-950/35 border-emerald-500/50"
                          : "bg-cyan-950/30 border-cyan-500/45"
                        : "bg-slate-900/75 border-slate-800/90";
                      const roleTag = act.is_trap
                        ? { text: "⚠️ 隐患陷阱", cls: "text-rose-300 bg-rose-500/15 border-rose-500/30" }
                        : act.action_id === "SUBMIT_FINAL_CODE" || act.action_type === "submit"
                        ? { text: "🏁 终局提交", cls: "text-violet-300 bg-violet-500/15 border-violet-500/30" }
                        : act.action_type === "logic_step"
                        ? { text: "🧠 逻辑动作", cls: "text-indigo-300 bg-indigo-500/15 border-indigo-500/30" }
                        : act.unlocks_milestone
                        ? { text: "🔓 核心机关", cls: "text-emerald-300 bg-emerald-500/15 border-emerald-500/30" }
                        : { text: "🔍 勘查道具", cls: "text-sky-300 bg-sky-500/15 border-sky-500/30" };

                      return (
                        <div
                          key={act.action_id}
                          className={`rounded-lg border p-2 space-y-1 transition ${cardCls}`}
                        >
                          <div className="flex items-start justify-between gap-1.5">
                            <div className="text-[11px] font-bold text-slate-100 leading-snug">
                              {act.label}
                            </div>
                            <span
                              className={`text-[9px] px-1.5 py-0.5 rounded border shrink-0 font-medium ${roleTag.cls}`}
                            >
                              {roleTag.text}
                            </span>
                          </div>

                          <div className="flex items-center justify-between text-[10px]">
                            <span className="font-mono text-slate-500 truncate">{act.action_id}</span>
                            {done ? (
                              <span
                                className={`font-semibold shrink-0 ${
                                  act.is_trap
                                    ? "text-rose-300"
                                    : isMsUnlocked
                                    ? "text-emerald-300"
                                    : "text-cyan-300"
                                }`}
                              >
                                {act.is_trap ? "💥 已触雷" : isMsUnlocked ? "✅ 已点亮" : "🔍 已交互"}
                                {rec ? ` · ${rec.actor_name} (#${rec.seq})` : ""}
                              </span>
                            ) : (
                              <span className="text-slate-500 shrink-0">⬜ 待交互</span>
                            )}
                          </div>

                          {done ? (
                            <div className="text-[10px] text-slate-200 bg-slate-950/75 rounded px-2 py-1 border border-slate-800/80 leading-relaxed space-y-0.5">
                              {rec?.visual_action && (
                                <div className="text-amber-200/90">🎬 {rec.visual_action}</div>
                              )}
                              <div>
                                <span className="text-slate-400">结果：</span>
                                {rec?.result_fact || act.result_fact}
                              </div>
                            </div>
                          ) : (
                            <div className="text-[10px] text-slate-400 space-y-0.5 leading-snug">
                              {act.prop_appearance && (
                                <div className="text-cyan-200/80 line-clamp-2">
                                  <span className="text-slate-500">外观：</span>
                                  {act.prop_appearance}
                                </div>
                              )}
                              {perspective === "god" && (
                                <div className="line-clamp-2">
                                  <span className="text-slate-500">触发后效果：</span>
                                  {act.result_fact}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            <div className="flex-1 overflow-y-auto p-4 space-y-3.5">
              {visibleEvents.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-slate-500 text-xs gap-2">
                  <Sparkles className="w-6 h-6 text-violet-500/50" />
                  <p>
                    {onlyBookmarks
                      ? "暂未收藏高光书签，点击任意发言气泡右上角 🔖 即可收藏"
                      : "点击上方「单步」或「小轮」开始推演第一幕开场！"}
                  </p>
                </div>
              ) : (
                visibleEvents.map((ev) => (
                  <StageEventCard
                    key={ev.event_id}
                    ev={ev}
                    sessionExecMode={session.execution_mode}
                    onBookmark={() => handleToggleBookmark(ev)}
                  />
                ))
              )}

              {/* Act 5 Settlement Immutable Report Card */}
              {session.settlement && (
                <div className="rounded-xl border border-cyan-500/40 bg-slate-900/90 p-4 space-y-3 shadow-2xl">
                  <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                    <div className="flex items-center gap-2">
                      <Scale className="w-4 h-4 text-cyan-400" />
                      <span className="text-sm font-bold text-cyan-200">
                        真实裁判 · 不可篡改结算事实单 (Episode {session.settlement.episode_number})
                      </span>
                    </div>
                    <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-500/30">
                      SHA256: {session.settlement.integrity_hash}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    {session.settlement.agent_results.map((row) => (
                      <div
                        key={row.agent_id}
                        className="p-2 rounded-lg bg-slate-950/70 border border-slate-800 flex items-center justify-between"
                      >
                        <div>
                          <div className="font-semibold text-slate-100">{row.name}</div>
                          <div className="text-[10px] text-slate-400">
                            {row.notes.join(" · ") || `贡献分 ${row.contribution_score}`}
                          </div>
                        </div>
                        <div className="text-right font-mono">
                          <span
                            className={`text-xs font-bold ${
                              row.total_delta > 0
                                ? "text-emerald-400"
                                : row.total_delta < 0
                                ? "text-rose-400"
                                : "text-slate-400"
                            }`}
                          >
                            {row.total_delta >= 0 ? `+${row.total_delta}` : row.total_delta}
                          </span>
                          <div className="text-[10px] text-cyan-300">🧬 {row.shards_after}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                  {session.output_dir && (
                    <div className="text-[11px] text-emerald-300/90 bg-emerald-950/30 border border-emerald-500/20 rounded px-2.5 py-1.5 font-mono">
                      ✅ 已导出标准产物：outputs/ep{String(session.episode_number).padStart(2, "0")}/episode_trace.json &amp; settlement_report.json + memory_store/ 快照
                    </div>
                  )}
                </div>
              )}

              <div ref={feedEndRef} />
            </div>

            {/* SLIDE-OVER PRIVATE CARD DRAWER (底牌抽屉) */}
            {drawerAgent && (
              <div className="absolute inset-y-0 left-0 w-80 max-w-full bg-[#0d1220]/98 backdrop-blur-md border-r border-violet-500/40 shadow-2xl z-30 flex flex-col">
                <div className="p-3 border-b border-slate-800 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div
                      className="w-7 h-7 rounded-lg flex items-center justify-center text-xs font-bold text-white"
                      style={{ backgroundColor: drawerAgent.avatar_color }}
                    >
                      {drawerAgent.name.slice(0, 1)}
                    </div>
                    <div>
                      <div className="text-xs font-bold text-white">{drawerAgent.name} · 底牌抽屉</div>
                      <div className="text-[10px] text-slate-400">{drawerAgent.archetype}</div>
                    </div>
                  </div>
                  <button
                    onClick={() => setDrawerAgentId(null)}
                    className="p-1 text-slate-400 hover:text-white"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <div className="flex-1 overflow-y-auto p-3 space-y-4 text-xs">
                  {/* Private Clues */}
                  <div>
                    <div className="text-[11px] font-semibold text-violet-300 uppercase mb-1.5">
                      私有线索 (含真伪标记与金丝雀)
                    </div>
                    {drawerAgent.private_clues.length === 0 ? (
                      <div className="p-2.5 rounded bg-slate-900/80 border border-slate-800 text-slate-400 italic">
                        🔒 当前处于单角色视角，他人私有线索已物理隔离隐藏
                      </div>
                    ) : (
                      drawerAgent.private_clues.map((c) => (
                        <div
                          key={c.clue_id}
                          className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-1 mb-2"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-slate-100">
                              {c.clue_id} · {c.title}
                            </span>
                            <span
                              className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${
                                c.is_truth
                                  ? "bg-emerald-500/20 text-emerald-300"
                                  : "bg-rose-500/20 text-rose-300"
                              }`}
                            >
                              {c.is_truth ? "✅ 真线索" : "⚠️ 假诱饵"}
                            </span>
                          </div>
                          <p className="text-slate-300 leading-relaxed">{c.content}</p>
                          <div className="text-[10px] font-mono text-slate-500">
                            Canary: {c.canary_token}
                          </div>
                        </div>
                      ))
                    )}
                  </div>

                  {/* DM Quota & Discovered Hidden Rules */}
                  <div className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold text-amber-300">✉️ 加密私信额度</span>
                      <span className="font-mono text-amber-200">
                        已发起 {drawerAgent.dm_sent_count ?? 0} / 上限 {session.private_dm_limit_per_agent ?? 1} 次（收到 {drawerAgent.dm_received_count ?? 0} 次）
                      </span>
                    </div>
                    {activeStage?.hidden_rules && (drawerAgent.discovered_hidden_rules?.length ?? 0) > 0 && (
                      <div className="pt-1.5 border-t border-slate-800 space-y-1">
                        <div className="text-[10px] font-semibold text-emerald-300">💡 已洞察的隐藏法则</div>
                        {(drawerAgent.discovered_hidden_rules || []).map((rid) => {
                          const hr = activeStage.hidden_rules?.find((h) => h.rule_id === rid);
                          const isPub = (session.public_discovered_rules || []).includes(rid);
                          return (
                            <div key={rid} className="p-1.5 rounded bg-slate-950 border border-amber-500/30 text-[10px] space-y-0.5">
                              <div className="flex items-center justify-between">
                                <span className="font-semibold text-amber-200">{hr?.title || rid}</span>
                                <span className={isPub ? "text-emerald-300" : "text-violet-300"}>
                                  {isPub ? "📢 已公开" : "🤫 私密掌握"}
                                </span>
                              </div>
                              {hr && <div className="text-slate-300">{hr.truth_content}</div>}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Secret Mission */}
                  <div>
                    <div className="text-[11px] font-semibold text-amber-300 uppercase mb-1.5">
                      暗线任务
                    </div>
                    <div className="p-2.5 rounded-lg bg-amber-950/20 border border-amber-500/30 text-amber-100">
                      {drawerAgent.secret_mission}
                    </div>
                  </div>

                  {/* Pairwise Trust Bars */}
                  <div>
                    <div className="text-[11px] font-semibold text-cyan-300 uppercase mb-2">
                      对其余 {Math.max(0, agentList.length - 1)} 人实时信任度 (-100 ~ +100)
                    </div>
                    <div className="space-y-1.5">
                      {agentList
                        .filter((p) => p.agent_id !== drawerAgent.agent_id)
                        .map((peer) => {
                          const score =
                            relationships.trust_matrix[drawerAgent.agent_id]?.[peer.agent_id] ?? 0;
                          const pct = Math.abs(score);
                          return (
                            <div key={peer.agent_id} className="space-y-0.5">
                              <div className="flex justify-between text-[11px]">
                                <span className="text-slate-300">{peer.name}</span>
                                <span
                                  className={`font-mono ${
                                    score > 0
                                      ? "text-emerald-400"
                                      : score < 0
                                      ? "text-rose-400"
                                      : "text-slate-500"
                                  }`}
                                >
                                  {score > 0 ? `+${score}` : score}
                                </span>
                              </div>
                              <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                                <div
                                  className={`h-full rounded-full ${
                                    score >= 0 ? "bg-emerald-500" : "bg-rose-500"
                                  }`}
                                  style={{ width: `${Math.min(100, Math.max(4, pct))}%` }}
                                />
                              </div>
                            </div>
                          );
                        })}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </main>

          {/* RIGHT COLUMN: DUAL REFEREE CONSOLE (3 cols) */}
          <aside className="col-span-3 border-l border-slate-800/90 bg-[#0a0d16] flex flex-col min-h-0">
            {/* TOP HALF: FAKE HOST DIRECTOR DESK */}
            <div className="p-3 border-b border-slate-800/90 space-y-2.5 shrink-0">
              <div className="flex items-center justify-between gap-1">
                <span
                  className="text-xs font-bold text-violet-300 flex items-center gap-1.5"
                  title="对内：神秘狡黠的回廊规则执行者；对外：服务短片戏剧看点的控场引擎"
                >
                  <Flame className="w-3.5 h-3.5 text-amber-400 shrink-0" /> 观测者控场台 · 阿卡夏
                </span>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-500/15 text-violet-300 border border-violet-500/30 shrink-0">
                  执律控场 · 不改分
                </span>
              </div>
              <div className="text-[10px] text-slate-400 leading-snug">
                对内：神秘狡黠的回廊规则执行者 · 对外：服务短片戏剧张力的控场导演
              </div>

              {/* 4 Quick-fire buttons */}
              <div className="grid grid-cols-2 gap-1.5">
                {QUICK_DRAMA_BUTTONS.map((btn) => (
                  <button
                    key={btn.key}
                    onClick={() => handleSendNote(btn.key)}
                    className={`px-2 py-1.5 rounded-md bg-slate-900 border border-slate-800 text-[11px] text-left transition ${btn.cls}`}
                  >
                    {btn.label}
                  </button>
                ))}
              </div>

              {/* Custom Director Note Input */}
              <div className="flex gap-1.5">
                <input
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleSendNote()}
                  placeholder="向阿卡夏下发控场指令..."
                  className="flex-1 min-w-0 bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-violet-500"
                />
                <button
                  onClick={() => handleSendNote()}
                  className="px-2.5 py-1.5 rounded-md bg-violet-600 hover:bg-violet-500 text-white shrink-0"
                  title="下发导演小纸条"
                >
                  <Send className="w-3.5 h-3.5" />
                </button>
              </div>

              {session.director_override.pending_notes.length > 0 && (
                <div className="space-y-1">
                  <div className="text-[10px] text-amber-300">待播报导演小纸条：</div>
                  {session.director_override.pending_notes.map((n) => (
                    <div
                      key={n.note_id}
                      className="text-[11px] bg-amber-500/10 border border-amber-500/30 rounded px-2 py-1 text-amber-100"
                    >
                      📝 {n.text}
                    </div>
                  ))}
                </div>
              )}

              {/* Real-Time AI Co-Director (Antigravity Subscription) */}
              <div className="pt-2 border-t border-slate-800/80 space-y-2">
                <button
                  onClick={handleAskCoDirector}
                  disabled={loadingCoDirector}
                  className="w-full py-1.5 px-2.5 rounded-md bg-gradient-to-r from-indigo-600/30 to-violet-600/30 hover:from-indigo-600/45 hover:to-violet-600/45 border border-violet-500/40 text-xs font-semibold text-violet-100 flex items-center justify-center gap-1.5 transition"
                >
                  <Brain className="w-3.5 h-3.5 text-cyan-300" />
                  {loadingCoDirector ? "副导演分析局势中..." : "🧠 召唤实时副导演献策 (AGY)"}
                </button>

                {coAdvice && (
                  <div className="p-2 rounded-lg bg-slate-950/90 border border-violet-500/30 space-y-2 text-[11px]">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-cyan-300">副导演局势诊断</span>
                      <span className="text-[9px] px-1.5 py-0.5 rounded bg-violet-500/20 text-violet-200">
                        {coAdvice.source === "antigravity" ? "⚡ Antigravity 订阅" : "🧪 本地副导演"}
                      </span>
                    </div>
                    <p className="text-slate-300 leading-relaxed">{coAdvice.situation_summary}</p>
                    {coAdvice.recommended_spotlights.length > 0 && (
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="text-[10px] text-amber-300">建议聚光灯：</span>
                        {coAdvice.recommended_spotlights.map((aid, idx) => (
                          <button
                            key={aid}
                            onClick={() => handleToggleSpotlight(aid)}
                            className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 hover:bg-amber-500/30 border border-amber-400/40 text-amber-200"
                          >
                            🌟 {coAdvice.recommended_spotlight_names[idx] || aid}
                          </button>
                        ))}
                      </div>
                    )}
                    <div className="space-y-1.5">
                      {coAdvice.suggestions.map((sg, i) => (
                        <button
                          key={i}
                          onClick={() => handleAdoptCoSuggestion(sg.note_text)}
                          className="w-full text-left p-2 rounded bg-slate-900 hover:bg-violet-950/50 border border-slate-800 hover:border-violet-400/50 transition space-y-0.5"
                          title="点击一键注入给阿卡夏"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-violet-200">{sg.title}</span>
                            <span className="text-[9px] px-1.5 py-0.2 rounded bg-slate-800 text-cyan-300">
                              {sg.angle_tag} · 点击采纳
                            </span>
                          </div>
                          <div className="text-[10px] text-slate-300 line-clamp-2">{sg.note_text}</div>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* BOTTOM HALF: REAL JUDGE READ-ONLY LEDGER */}
            <div className="flex-1 overflow-y-auto p-3 space-y-3.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-cyan-300 flex items-center gap-1.5">
                  <Scale className="w-3.5 h-3.5" /> 真实裁判只读账本
                </span>
                <span className="text-[10px] text-slate-500 font-mono">READ-ONLY</span>
              </div>

              {/* Milestones */}
              <div className="space-y-1.5">
                <div className="text-[11px] text-slate-400">
                  核心里程碑 ({session.unlocked_milestones.length}/{session.required_milestones.length})
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {session.required_milestones.map((ms) => {
                    const unlocked = session.unlocked_milestones.includes(ms);
                    return (
                      <span
                        key={ms}
                        className={`px-2 py-0.5 rounded text-[10px] font-mono border flex items-center gap-1 ${
                          unlocked
                            ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                            : "bg-slate-900 border-slate-800 text-slate-500"
                        }`}
                      >
                        {unlocked ? <CheckCircle2 className="w-3 h-3" /> : <Lock className="w-3 h-3" />}
                        {ms}
                      </span>
                    );
                  })}
                </div>
              </div>

              {/* Active Pacts */}
              <div className="space-y-1.5">
                <div className="text-[11px] text-slate-400">
                  暗室结构化契约 ({session.pacts.length})
                </div>
                {session.pacts.length === 0 ? (
                  <div className="text-[11px] text-slate-600 italic">第四幕开启后显示生效契约</div>
                ) : (
                  session.pacts.map((p) => {
                    const pName = session.agents[p.proposer_id]?.name || p.proposer_id;
                    const rName = session.agents[p.responder_id]?.name || p.responder_id;
                    const st = PACT_STATUS_STYLE[p.status];
                    return (
                      <div
                        key={p.pact_id}
                        className="p-2 rounded bg-slate-900/80 border border-slate-800 text-[11px] space-y-1"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-slate-200">
                            {pName} ⇄ {rName}
                          </span>
                          <span className={`px-1.5 py-0.5 rounded border text-[10px] ${st.cls}`}>
                            {st.label}
                          </span>
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono">{p.pact_type}</div>
                      </div>
                    );
                  })
                )}
              </div>

              {/* Legal Actions Explored */}
              {activeStage && (
                <div className="space-y-1.5">
                  <div className="text-[11px] text-slate-400">
                    合法动作探索进度 ({session.explored_actions.length}/
                    {Object.keys(activeStage.valid_actions_map).length})
                  </div>
                  <div className="space-y-1">
                    {Object.values(activeStage.valid_actions_map).map((act) => {
                      const done = session.explored_actions.includes(act.action_id);
                      return (
                        <div
                          key={act.action_id}
                          className={`px-2 py-1 rounded text-[10px] flex items-center justify-between border ${
                            done
                              ? act.is_trap
                                ? "bg-rose-950/30 border-rose-500/30 text-rose-300"
                                : "bg-cyan-950/30 border-cyan-500/30 text-cyan-200"
                              : "bg-slate-900/40 border-slate-800/70 text-slate-500"
                          }`}
                        >
                          <span className="truncate">{act.label}</span>
                          <span>{done ? (act.is_trap ? "💥已踩雷" : "✓已探") : "未探"}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Live Contribution Ranking */}
              <div className="space-y-1.5">
                <div className="text-[11px] text-slate-400">实时贡献分榜</div>
                <div className="space-y-1">
                  {rankedAgents.map((a, idx) => (
                    <div
                      key={a.agent_id}
                      className="flex items-center justify-between text-[11px] px-2 py-1 rounded bg-slate-900/60"
                    >
                      <span className="text-slate-300">
                        <span className="font-mono text-slate-500 mr-1.5">#{idx + 1}</span>
                        {a.name}
                      </span>
                      <span className="font-mono text-cyan-300 font-semibold">
                        {a.contribution_score} pts
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
};

const StageEventCard: React.FC<{
  ev: TraceEvent;
  sessionExecMode?: "sandbox" | "live";
  onBookmark: () => void;
}> = ({ ev, sessionExecMode = "sandbox", onBookmark }) => {
  // Showrunner card
  if (ev.speaker_type === "showrunner") {
    return (
      <div className="rounded-xl border border-violet-500/40 bg-gradient-to-br from-violet-950/50 via-[#121226] to-slate-950 p-3.5 shadow-lg">
        <div className="flex items-center justify-between mb-1.5">
          <div className="flex items-center gap-2">
            <span className="px-2 py-0.5 rounded-full bg-violet-500/25 border border-violet-400/50 text-[11px] font-bold text-violet-200">
              👁 {ev.speaker_name} · 回廊执律者
            </span>
            {ev.fallback_tier === "AGY" && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-200 border border-emerald-400/40 font-mono">
                ⚡ AGY 订阅{ev.model_used ? ` · ${ev.model_used}` : ""}
              </span>
            )}
            <span className="text-[10px] font-mono text-slate-400">
              #{ev.seq} · Act {ev.act}
            </span>
            {ev.director_note_used && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/40">
                🎬 已执行导演小纸条
              </span>
            )}
          </div>
          <button
            onClick={onBookmark}
            className={`p-1 rounded transition ${
              ev.bookmarked ? "text-amber-400" : "text-slate-600 hover:text-amber-300"
            }`}
            title="收藏高光书签"
          >
            <Bookmark className={`w-3.5 h-3.5 ${ev.bookmarked ? "fill-amber-400" : ""}`} />
          </button>
        </div>
        <p className="text-xs text-violet-100/95 leading-relaxed whitespace-pre-line">{ev.public_speech}</p>
        {ev.badges.length > 0 && <BadgeRow badges={ev.badges} />}
      </div>
    );
  }

  // Mid-game Encrypted Private DM Card (without Act 4 PactProposal)
  if (ev.speaker_type === "pact" && !ev.pact_snapshot) {
    return (
      <div className="rounded-xl border border-sky-500/45 bg-gradient-to-br from-sky-950/50 via-[#0e1526] to-violet-950/35 p-3.5 shadow-xl space-y-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold text-sky-200 flex items-center gap-1.5">
              ✉️ 加密私信 · {ev.speaker_name}
            </span>
            <span className="text-[10px] font-mono text-slate-400">
              #{ev.seq} · Act {ev.act}
            </span>
          </div>
          <button
            onClick={onBookmark}
            className={`p-1 rounded ${
              ev.bookmarked ? "text-amber-400" : "text-slate-500 hover:text-amber-300"
            }`}
          >
            <Bookmark className={`w-3.5 h-3.5 ${ev.bookmarked ? "fill-amber-400" : ""}`} />
          </button>
        </div>
        {ev.inner_os && <div className="text-[10px] text-sky-300/80">{ev.inner_os}</div>}
        <div className="text-xs text-slate-100 whitespace-pre-line leading-relaxed bg-slate-950/65 rounded-lg p-2.5 border border-sky-500/25">
          {ev.public_speech}
        </div>
      </div>
    );
  }

  // Act 4 Encrypted Pact Envelope Card
  if (ev.speaker_type === "pact" && ev.pact_snapshot) {
    const p = ev.pact_snapshot;
    const st = PACT_STATUS_STYLE[p.status];
    return (
      <div className="rounded-xl envelope-card p-3.5 shadow-xl space-y-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold text-violet-200 flex items-center gap-1.5">
              🔐 暗室加密信封 · {ev.speaker_name}
            </span>
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900/90 text-violet-300 border border-violet-500/30">
              {p.pact_type}
            </span>
            {(() => {
              const tier = ev.fallback_tier;
              const mdl = ev.model_used ? ` · ${ev.model_used}` : "";
              if (tier === "L0" && ev.model_used && ev.model_used !== "local-sandbox") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-200 border border-cyan-400/50 font-mono"
                    title={`真实调用外部正式 API（主模型：${ev.model_used}）`}
                  >
                    🌐 正式 API{mdl}
                  </span>
                );
              }
              if (tier === "L1") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-200 border border-sky-400/50 font-mono"
                    title={`真实调用外部正式 API（L1 软化重试成功：${ev.model_used || ""}）`}
                  >
                    🌐 正式 API(重试){mdl}
                  </span>
                );
              }
              if (tier === "L2") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/50 font-mono"
                    title={`外部主模型失败，已降级调用备用 API：${ev.model_used || ""}`}
                  >
                    🌐 备用 API{mdl}
                  </span>
                );
              }
              if (tier === "L3") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-rose-500/25 text-rose-200 border border-rose-500/50 font-mono"
                    title={ev.api_error || "外部 API 均调用失败，已触发 L3 保守兜底"}
                  >
                    ⚠️ L3 保守兜底
                  </span>
                );
              }
              if (tier === "AGY") {
                const isDirectLive = sessionExecMode === "live";
                return (
                  <span
                    className={`text-[10px] px-1.5 py-0.5 rounded border font-mono ${
                      isDirectLive
                        ? "bg-violet-500/20 text-violet-200 border-violet-400/50"
                        : "bg-emerald-500/20 text-emerald-200 border-emerald-400/40"
                    }`}
                    title={
                      isDirectLive
                        ? `正式模式 AGY 订阅直连模型：${ev.model_used || "agy-default"}`
                        : `沙盒模式统一 AGY 模拟模型：${ev.model_used || "agy-default"}`
                    }
                  >
                    {isDirectLive ? "⚡ AGY 订阅直连" : "🧪 AGY 沙盒模拟"}
                    {mdl}
                  </span>
                );
              }
              if (ev.model_used === "local-sandbox") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-600 font-mono"
                    title={ev.api_error || "本地沙盒合成引擎"}
                  >
                    🧪 本地合成
                  </span>
                );
              }
              return null;
            })()}
          </div>
          <div className="flex items-center gap-1.5">
            <span className={`text-[10px] px-2 py-0.5 rounded-full border font-medium ${st.cls}`}>
              {st.label}
            </span>
            <button
              onClick={onBookmark}
              className={`p-1 rounded ${
                ev.bookmarked ? "text-amber-400" : "text-slate-500 hover:text-amber-300"
              }`}
            >
              <Bookmark className={`w-3.5 h-3.5 ${ev.bookmarked ? "fill-amber-400" : ""}`} />
            </button>
          </div>
        </div>
        <div className="text-xs text-slate-200 whitespace-pre-line leading-relaxed bg-slate-950/60 rounded-lg p-2.5 border border-violet-500/20">
          {ev.public_speech}
        </div>
        {p.verdict_reason && (
          <div className="text-[11px] text-cyan-200 bg-cyan-950/40 border border-cyan-500/30 rounded px-2.5 py-1">
            ⚖️ 真实裁判核验：{p.verdict_reason}
          </div>
        )}
      </div>
    );
  }

  // Standard Agent Dual-Track Contrast Bubble
  return (
    <div className="rounded-xl border border-slate-800 bg-[#101524] overflow-hidden shadow-lg">
      {/* Top Half: Dark-purple translucent Inner OS */}
      {ev.inner_os && (
        <div className="inner-os-glass px-3.5 py-2 flex items-start justify-between gap-2">
          <div className="text-[11px] text-purple-200/90 leading-relaxed">
            <span className="font-semibold text-purple-300 mr-1.5">💭 内心 OS：</span>
            <span className="italic">{ev.inner_os}</span>
          </div>
          <button
            onClick={onBookmark}
            className={`p-0.5 shrink-0 transition ${
              ev.bookmarked ? "text-amber-400" : "text-purple-400/50 hover:text-amber-300"
            }`}
            title="收藏高光书签"
          >
            <Bookmark className={`w-3.5 h-3.5 ${ev.bookmarked ? "fill-amber-400" : ""}`} />
          </button>
        </div>
      )}

      {/* Bottom Half: Highlighted Public Speech & Action Fact */}
      <div className="p-3.5 space-y-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span
              className="w-5 h-5 rounded flex items-center justify-center text-[10px] font-bold text-white"
              style={{ backgroundColor: ev.avatar_color }}
            >
              {ev.speaker_name.slice(0, 1)}
            </span>
            <span className="text-xs font-bold text-slate-100">{ev.speaker_name}</span>
            <span className="text-[10px] font-mono text-slate-500">
              #{ev.seq} · Act {ev.act}
            </span>
            {(() => {
              const tier = ev.fallback_tier;
              const mdl = ev.model_used ? ` · ${ev.model_used}` : "";
              if (tier === "L0" && ev.model_used && ev.model_used !== "local-sandbox") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-200 border border-cyan-400/50 font-mono"
                    title={`真实调用外部正式 API（主模型：${ev.model_used}）`}
                  >
                    🌐 正式 API{mdl}
                  </span>
                );
              }
              if (tier === "L1") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-200 border border-sky-400/50 font-mono"
                    title={`真实调用外部正式 API（L1 软化重试成功：${ev.model_used || ""}）`}
                  >
                    🌐 正式 API(重试){mdl}
                  </span>
                );
              }
              if (tier === "L2") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/50 font-mono"
                    title={`外部主模型失败，已降级调用备用 API：${ev.model_used || ""}`}
                  >
                    🌐 备用 API{mdl}
                  </span>
                );
              }
              if (tier === "L3") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-rose-500/25 text-rose-200 border border-rose-500/50 font-mono"
                    title={ev.api_error || "外部 API 均调用失败，已触发 L3 保守兜底"}
                  >
                    ⚠️ L3 保守兜底
                  </span>
                );
              }
              if (tier === "AGY") {
                const isDirectLive = sessionExecMode === "live";
                return (
                  <span
                    className={`text-[10px] px-1.5 py-0.5 rounded border font-mono ${
                      isDirectLive
                        ? "bg-violet-500/20 text-violet-200 border-violet-400/50"
                        : "bg-emerald-500/20 text-emerald-200 border-emerald-400/40"
                    }`}
                    title={
                      isDirectLive
                        ? `正式模式 AGY 订阅直连模型：${ev.model_used || "agy-default"}`
                        : `沙盒模式统一 AGY 模拟模型：${ev.model_used || "agy-default"}`
                    }
                  >
                    {isDirectLive ? "⚡ AGY 订阅直连" : "🧪 AGY 沙盒模拟"}
                    {mdl}
                  </span>
                );
              }
              if (ev.model_used === "local-sandbox") {
                return (
                  <span
                    className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-600 font-mono"
                    title={ev.api_error || "本地沙盒合成引擎"}
                  >
                    🧪 本地合成
                  </span>
                );
              }
              return null;
            })()}
            {ev.cited_clue_ids.map((cid) => (
              <span
                key={cid}
                className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-sky-300 border border-slate-700"
              >
                📎 {cid}
              </span>
            ))}
          </div>
          {!ev.inner_os && (
            <button
              onClick={onBookmark}
              className={`p-0.5 transition ${
                ev.bookmarked ? "text-amber-400" : "text-slate-600 hover:text-amber-300"
              }`}
            >
              <Bookmark className={`w-3.5 h-3.5 ${ev.bookmarked ? "fill-amber-400" : ""}`} />
            </button>
          )}
        </div>

        <p className="text-xs text-slate-100 leading-relaxed whitespace-pre-line">{ev.public_speech}</p>

        {ev.api_error && (
          <div className="rounded-lg bg-rose-950/40 border border-rose-500/40 px-2.5 py-1.5 text-[10px] text-rose-200 font-mono">
            ⚠️ API 调用异常回退原因：{ev.api_error}
          </div>
        )}

        {ev.host_question && (
          <div className="rounded-lg bg-violet-950/40 border border-violet-500/40 px-2.5 py-1.5 text-[11px] text-violet-100">
            <span className="font-semibold text-violet-300 mr-1">❓ 向观测者·阿卡夏发问：</span>
            {ev.host_question}
          </div>
        )}

        {/* Video Storyboard Block: Concrete Physical Prop Interaction & Visual Beat */}
        {(() => {
          const isPassive =
            !ev.action_id ||
            ev.action_id === "OBSERVE_AND_DISCUSS" ||
            ev.action_id === "OBSERVE_ONLY";
          const isBlunder = ev.badges.some(
            (b) => b.badge_type === "BLUNDER" || b.badge_type === "ANSWER_WRONG"
          );
          const isMilestone = ev.badges.some(
            (b) => b.badge_type === "MILESTONE_UNLOCKED" || b.badge_type === "ANSWER_VERIFIED"
          );
          const isClueFound = ev.badges.some((b) => b.badge_type === "CLUE_DISCOVERED");

          if (!isPassive && ev.action_label) {
            const boxStyle = isBlunder
              ? "bg-rose-950/35 border-rose-500/50"
              : isMilestone
              ? "bg-emerald-950/35 border-emerald-500/50"
              : isClueFound
              ? "bg-cyan-950/35 border-cyan-500/50"
              : "bg-slate-950/85 border-cyan-500/30";
            return (
              <div className={`rounded-lg border px-3 py-2 text-[11px] space-y-1 ${boxStyle}`}>
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span
                    className={`font-bold ${
                      isBlunder
                        ? "text-rose-300"
                        : isMilestone
                        ? "text-emerald-300"
                        : "text-cyan-300"
                    }`}
                  >
                    🖐️ 物品交互：【{ev.action_label}】
                  </span>
                  <span className="font-mono text-[10px] text-slate-400">{ev.action_id}</span>
                </div>
                {ev.submitted_number != null && (
                  <div className="text-cyan-200 bg-cyan-950/35 border border-cyan-500/40 rounded px-2 py-1 font-mono text-[11px]">
                    🔢 暗箱提交数字：{ev.submitted_number}
                  </div>
                )}
                {ev.submitted_choice && (
                  <div className="text-violet-200 bg-violet-950/35 border border-violet-500/40 rounded px-2 py-1 font-mono text-[11px]">
                    ☑️ 暗箱秘密选择：{ev.submitted_choice}
                  </div>
                )}
                {ev.submitted_answer && (
                  <div className="text-emerald-200 bg-emerald-950/35 border border-emerald-500/35 rounded px-2 py-1 font-mono text-[11px]">
                    🎯 提交答案：{ev.submitted_answer}
                  </div>
                )}
                {ev.visual_action && (
                  <div className="text-amber-200/95 leading-relaxed">
                    <span className="font-semibold text-amber-300 mr-1">🎬 镜头画面：</span>
                    {ev.visual_action}
                  </div>
                )}
                {ev.action_fact && (
                  <div className="text-slate-200 leading-relaxed bg-slate-950/60 rounded px-2 py-1 border border-slate-800/70">
                    <span className="font-semibold text-slate-300 mr-1">
                      {isBlunder ? "💥 交互后果：" : isMilestone ? "✨ 机关反馈：" : "⚡ 交互结果："}
                    </span>
                    {ev.action_fact}
                  </div>
                )}
              </div>
            );
          }

          if (ev.visual_action) {
            return (
              <div className="rounded-lg bg-slate-950/60 border border-slate-800/80 px-2.5 py-1.5 text-[11px] text-slate-300 flex items-start gap-1.5">
                <span className="text-amber-300/90 font-semibold shrink-0">🎬 镜头画面：</span>
                <span>{ev.visual_action}</span>
              </div>
            );
          }

          return null;
        })()}

        {ev.badges.length > 0 && <BadgeRow badges={ev.badges} />}
      </div>
    </div>
  );
};

const BadgeRow: React.FC<{ badges: TraceEvent["badges"] }> = ({ badges }) => (
  <div className="flex flex-wrap gap-1.5 pt-1">
    {badges.map((b, i) => {
      const style =
        b.badge_type === "BLUNDER" ||
        b.badge_type === "PACT_BETRAYED" ||
        b.badge_type === "ANSWER_WRONG" ||
        b.badge_type === "ELIMINATED"
          ? "bg-rose-500/20 text-rose-200 border-rose-500/50"
          : b.badge_type === "HERO_CORRECTION" ||
            b.badge_type === "MILESTONE_UNLOCKED" ||
            b.badge_type === "PACT_HONORED" ||
            b.badge_type === "RULE_SHARED" ||
            b.badge_type === "ANSWER_VERIFIED" ||
            b.badge_type === "ROUND_WINNER"
          ? "bg-emerald-500/20 text-emerald-200 border-emerald-500/50"
          : b.badge_type === "CLUE_DISCOVERED" || b.badge_type === "PRIVATE_DM"
          ? "bg-cyan-500/20 text-cyan-200 border-cyan-400/50"
          : b.badge_type === "HOST_QNA" ||
            b.badge_type === "SILENT_CHOICE" ||
            b.badge_type === "RULE_MUTATION"
          ? "bg-violet-500/20 text-violet-200 border-violet-400/50"
          : "bg-amber-500/20 text-amber-200 border-amber-500/50";
      return (
        <span
          key={i}
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-semibold ${style}`}
          title={b.detail}
        >
          <span>{b.label}</span>
          <span className="font-normal opacity-80">· {b.detail}</span>
        </span>
      );
    })}
  </div>
);
