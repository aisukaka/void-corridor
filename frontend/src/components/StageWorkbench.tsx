import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Code2,
  Copy,
  Download,
  Feather,
  FileText,
  FlaskConical,
  ImagePlus,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Save,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  Users,
  Wrench,
  X,
  Zap,
} from "lucide-react";
import { api } from "../api";
import { FloatingMenu } from "./FloatingMenu";
import type {
  ActionType,
  AgentConfig,
  AntigravityStatus,
  ClueDistributionMode,
  EvaluatorType,
  GameFormat,
  PhaseType,
  ScreenwriterImageAttachment,
  SecretMissionConditionType,
  StageConfig,
  StageMode,
  StagePlaytestSummary,
  StagePreflightResponse,
  StageValidationReport,
  SubmissionMode,
} from "../types";

interface Props {
  stages: StageConfig[];
  agents: AgentConfig[];
  antigravityStatus: AntigravityStatus;
  onStagesUpdated: () => void;
}

interface ChatItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  images?: ScreenwriterImageAttachment[];
  proposedStage?: StageConfig | null;
  proposedRawYaml?: string | null;
  proposedValidation?: StageValidationReport | null;
  proposedPlaytest?: StagePlaytestSummary | null;
  autoRepaired?: boolean;
  repairNotes?: string[];
  playtest?: StagePlaytestSummary | null;
  quickFollowups?: string[];
  source?: "antigravity" | "local_fallback";
  modelUsed?: string;
  applied?: boolean;
}

const QUICK_EDIT_STARTERS = [
  { label: "🧠 跳出模板：自由重构全新赛制框架", text: "不要被任何固定模板限制！请你以最高权限游戏制作人身份，根据当前剧本的核心创意彻底重新搭建一套专属的 custom_framework（自定义 custom_phases 阶段积木 + initial_custom_state 局内变量 + 对应确定性博弈裁判算子），去掉一切“演戏式”伪里程碑和喂饭线索，让少女们真正拼高智商！直接输出完整可落地草案！", forceDraft: true },
  { label: "🎲 改成 0.8×平均数选美博弈", text: "请用 custom_framework 从零搭建一期高燃《0.8×平均数·天平选美博弈》：含自由放烟雾弹 → 第1轮暗箱报数（beauty_contest 0.8×平均数）→ 中途 rule_mutation 宣布「撞号双双判负+淘汰最远者」→ 第2轮暗箱决胜 → 巅峰 1v1 互呛 → 终局清算！直接输出完整剧本草案！", forceDraft: true },
  { label: "🔍 诊断框架自由度与智商看点", text: "请以游戏制作人视角犀利诊断当前剧本：哪些地方限制过死像在演戏？有没有把推理喂给模型？你会如何用 custom_phases 重新搭建更刺激的赛制框架？", forceDraft: false },
];

const QUICK_CREATE_STARTERS = [
  { label: "🧠 从零自由搭建全新博弈框架", text: "你拥有最高框架设计权！请结合左侧我选好的参演少女阵容，给我设计 3 个完全不套老模板的原创高智商综艺赛制框架（如 0.8×平均数选美、二价密封拍卖、少数决、海盗分金、囚徒困境突变赛等，各自说明 custom_phases 怎么编排），让我挑一个立刻落地！", forceDraft: false },
  { label: "⚖️ 从零生成《0.8×平均数选美博弈》", text: "请直接用 custom_framework + custom_phases 从零生成一期完整《0.8×平均数选美博弈》高智商少女综艺剧本（含开场炸场、自由忽悠、多轮 beauty_contest 暗箱报数、中途撞号罚分 rule_mutation 突变与 1v1 对峙），直接输出可落地草案！", forceDraft: true },
  { label: "🔨 从零生成《二价密封生命源质拍卖》", text: "请直接用 custom_framework + custom_phases + initial_custom_state(每人100筹码) 从零生成一期《暗标生命源质拍卖行》剧本（含自由试探、多轮 second_price_auction / highest_bid 暗标出价、私密结盟与终局清算），直接输出完整草案！", forceDraft: true },
  { label: "🤫 从零生成《绝对禁言逻辑推理局》", text: "请用 custom_framework 自由搭建一期反背题的绝对禁言逻辑推理局（只给纯客观视野、零喂饭、零假里程碑按钮，用 blind_submission + answer_match 实现真沉默OS与真核验重洗），直接输出完整草案！", forceDraft: true },
];

const INITIAL_EDIT_GREETING: ChatItem = {
  id: "welcome",
  role: "assistant",
  content:
    "导演你好，我是《虚无回廊》专属【剧本大师】。\n\n" +
    "我已经同步接入左侧剧本内容——你可以让我犀利诊断当前剧本的看点、细化背景/规则/隐藏法则、沙盒试跑复盘，也可以随时让我按你的修改意见直接输出升级稿！",
  quickFollowups: [
    "诊断当前剧本哪里还不够抓人",
    "帮我细化当前剧本的故事背景、明面规则和隐藏法则",
    "设计两个不剧透、专门坑豆包和 MIMO 的爆笑假线索",
  ],
};

const INITIAL_CREATE_GREETING: ChatItem = {
  id: "welcome_create",
  role: "assistant",
  content:
    "导演你好，我是《虚无回廊》专属【剧本大师】。\n\n" +
    "当前是一张**从零创作的全新空白画布**！你可以直接告诉我你想拍的题材奇观、核心博弈玩法或角色冲突，我会结合你左侧选好的参演阵容和私信限额，为你**原创正式剧名**并落地完整剧本（含详尽背景、细化明面规则、道具外观与可挖掘隐藏法则）。\n\n" +
    "想先聊聊创意方向，还是直接让我从零出一版完整草案？",
  quickFollowups: [
    "给我 3 个脑洞大开的全新短片题材方向挑一挑",
    "按左侧选好的阵容和模式，从零写一期「海底沉船拍卖会」完整剧本",
    "我想做一期「失重空间站」半合作背刺局，先聊聊核心机关和隐藏法则",
  ],
};

const WORKBENCH_STAGE_KEY = "void_corridor_workbench_stage_id";
const WORKBENCH_CHAT_PREFIX = "void_corridor_workbench_chat_";
const WORKBENCH_SIDEBAR_COLLAPSED_KEY = "void_corridor_workbench_sidebar_collapsed";

function readLocalChat(stageId: string): ChatItem[] | null {
  try {
    const raw = localStorage.getItem(WORKBENCH_CHAT_PREFIX + stageId);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) && parsed.length > 0 ? parsed : null;
  } catch {
    return null;
  }
}

function writeLocalChat(stageId: string, items: ChatItem[]) {
  try {
    localStorage.setItem(WORKBENCH_CHAT_PREFIX + stageId, JSON.stringify(items));
  } catch {
    // ignore quota errors
  }
}

export const StageWorkbench: React.FC<Props> = ({
  stages,
  agents,
  antigravityStatus,
  onStagesUpdated,
}) => {
  const [selectedId, setSelectedId] = useState<string>(() => {
    try {
      const saved = localStorage.getItem(WORKBENCH_STAGE_KEY);
      if (saved && stages.some((s) => s.stage_id === saved)) return saved;
    } catch {
      // ignore
    }
    return stages[0]?.stage_id || "";
  });
  const [stage, setStage] = useState<StageConfig | null>(null);
  const [rawYaml, setRawYaml] = useState<string>("");
  const [validation, setValidation] = useState<StageValidationReport | null>(null);
  const [preflight, setPreflight] = useState<StagePreflightResponse | null>(null);
  const [preflightLoading, setPreflightLoading] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(WORKBENCH_SIDEBAR_COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const toggleSidebarCollapsed = (next?: boolean) => {
    setSidebarCollapsed((prev) => {
      const val = typeof next === "boolean" ? next : !prev;
      try {
        localStorage.setItem(WORKBENCH_SIDEBAR_COLLAPSED_KEY, val ? "1" : "0");
      } catch {
        // ignore
      }
      return val;
    });
  };
  const [editTab, setEditTab] = useState<"form" | "yaml">("form");
  const [showValDetails, setShowValDetails] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Create new stage modal/popover state
  const [showCreateBox, setShowCreateBox] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newMode, setNewMode] = useState<StageMode>("semi_coop");
  const [newClueMode, setNewClueMode] = useState<ClueDistributionMode>("pre_assigned");
  const [newDmLimit, setNewDmLimit] = useState<number>(1);
  const [newParticipants, setNewParticipants] = useState<string[]>(() => agents.map((a) => a.id));
  const [newEpNum, setNewEpNum] = useState<number>(stages.length + 1);
  const [creatingStage, setCreatingStage] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [confirmClearContent, setConfirmClearContent] = useState(false);
  const [showExportMenu, setShowExportMenu] = useState(false);
  const exportBtnRef = useRef<HTMLButtonElement | null>(null);

  // Resizable Screenwriter composer height (default 150px ≈ 3x the old 2-row box!)
  const [composerHeight, setComposerHeight] = useState<number>(150);
  const dragStartRef = useRef<{ y: number; h: number } | null>(null);

  const isStageBlank = (st: StageConfig | null) =>
    !st ||
    (Object.keys(st.valid_actions_map || {}).length === 0 &&
      Object.keys(st.clue_registry || {}).length === 0 &&
      !(st.story_background || "").trim() &&
      !(st.synopsis || "").trim() &&
      (st.public_rules || []).length === 0 &&
      (st.hidden_rules || []).length === 0);

  const isBlankStage = isStageBlank(stage);

  // Master Screenwriter interactive chat state (persisted per stage in backend disk + localStorage)
  const [messages, setMessages] = useState<ChatItem[]>(() => {
    const initId = selectedId || stages[0]?.stage_id || "";
    return (initId && readLocalChat(initId)) || [stages.length === 0 ? INITIAL_CREATE_GREETING : INITIAL_EDIT_GREETING];
  });
  const [chatInput, setChatInput] = useState("");
  const [pendingImages, setPendingImages] = useState<ScreenwriterImageAttachment[]>([]);
  const [isDraggingImg, setIsDraggingImg] = useState(false);
  const [previewImageUrl, setPreviewImageUrl] = useState<string | null>(null);
  const [includeStageCtx, setIncludeStageCtx] = useState(true);
  const [forceDraft, setForceDraft] = useState(false);
  const [runPlaytestWithChat, setRunPlaytestWithChat] = useState(false);
  const [chatLoading, setChatLoading] = useState(false);

  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const appendImageFiles = (fileList: FileList | File[]) => {
    const files = Array.from(fileList).filter((f) => f.type.startsWith("image/"));
    if (files.length === 0) return;
    files.forEach((file) => {
      if (file.size > 10 * 1024 * 1024) {
        setStatusMsg(`⚠️ 图片「${file.name}」超过 10MB，已跳过。`);
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        const dataUrl = typeof reader.result === "string" ? reader.result : "";
        if (!dataUrl) return;
        setPendingImages((prev) => {
          if (prev.length >= 4) {
            setStatusMsg("⚠️ 单条消息最多附带 4 张参考图片。");
            return prev;
          }
          return [
            ...prev,
            {
              name: file.name || `粘贴图片_${prev.length + 1}.png`,
              data_url: dataUrl,
            },
          ];
        });
      };
      reader.readAsDataURL(file);
    });
  };

  const handleComposerPaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const imgFiles: File[] = [];
    for (let i = 0; i < items.length; i++) {
      const it = items[i];
      if (it.kind === "file" && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (f) imgFiles.push(f);
      }
    }
    if (imgFiles.length > 0) {
      e.preventDefault();
      appendImageFiles(imgFiles);
    }
  };

  const handleComposerDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDraggingImg(false);
    if (e.dataTransfer?.files && e.dataTransfer.files.length > 0) {
      appendImageFiles(e.dataTransfer.files);
    }
  };

  const handleComposerResizeMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    dragStartRef.current = { y: e.clientY, h: composerHeight };
    const onMove = (ev: MouseEvent) => {
      if (!dragStartRef.current) return;
      const delta = dragStartRef.current.y - ev.clientY;
      const next = Math.max(96, Math.min(440, dragStartRef.current.h + delta));
      setComposerHeight(next);
    };
    const onUp = () => {
      dragStartRef.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const persistMessages = (stageId: string, nextItems: ChatItem[]) => {
    if (!stageId) return;
    writeLocalChat(stageId, nextItems);
    api.saveWorkbenchChat(stageId, nextItems).catch(() => {});
  };

  const loadDetail = async (id: string) => {
    if (!id) {
      setStage(null);
      setRawYaml("");
      setValidation(null);
      return;
    }
    try {
      const res = await api.getStageDetail(id);
      setStage(res.stage);
      setRawYaml(res.raw_yaml);
      setValidation(res.validation);
      setPreflight(null);
      setConfirmClearContent(false);
    } catch {
      // ignore if stage not yet saved on disk
    }
  };

  const loadStageChat = async (id: string, blankHint?: boolean) => {
    const defaultGreeting = blankHint ? INITIAL_CREATE_GREETING : INITIAL_EDIT_GREETING;
    if (!id) {
      setMessages([INITIAL_CREATE_GREETING]);
      return;
    }
    const localCached = readLocalChat(id);
    if (localCached) {
      setMessages(localCached);
    } else {
      setMessages([defaultGreeting]);
    }
    try {
      const res = await api.getWorkbenchChat(id);
      if (Array.isArray(res.messages) && res.messages.length > 0) {
        const loaded = res.messages as ChatItem[];
        setMessages(loaded);
        writeLocalChat(id, loaded);
      } else if (!localCached) {
        setMessages([defaultGreeting]);
      }
    } catch {
      // keep local cache if backend unavailable
    }
  };

  useEffect(() => {
    if (!selectedId) {
      try {
        localStorage.removeItem(WORKBENCH_STAGE_KEY);
      } catch {
        // ignore
      }
      setStage(null);
      setRawYaml("");
      setValidation(null);
      setMessages([INITIAL_CREATE_GREETING]);
      return;
    }
    try {
      localStorage.setItem(WORKBENCH_STAGE_KEY, selectedId);
    } catch {
      // ignore
    }
    const matchedMeta = stages.find((s) => s.stage_id === selectedId) || null;
    loadDetail(selectedId);
    loadStageChat(selectedId, matchedMeta ? isStageBlank(matchedMeta) : false);
  }, [selectedId]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, chatLoading]);

  const handleSave = async (overrideStage?: StageConfig, overrideYaml?: string) => {
    setSaving(true);
    setStatusMsg(null);
    try {
      const res =
        overrideStage
          ? await api.saveStageForm(overrideStage)
          : editTab === "yaml"
          ? await api.saveStageYaml(overrideYaml ?? rawYaml)
          : await api.saveStageForm(stage!);
      setStage(res.stage);
      setRawYaml(res.raw_yaml);
      setValidation(res.validation);
      setSelectedId(res.stage.stage_id);
      onStagesUpdated();
      setStatusMsg(`✅ 剧本《${res.stage.title}》已保存入库并通过规则与防泄漏自检！`);
    } catch (e: unknown) {
      setStatusMsg(`❌ 保存失败：${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleCreateBlankStage = async () => {
    const title = newTitle.trim() || `第${newEpNum}期：（待定剧名）`;
    if (newParticipants.length > 0 && newParticipants.length < 2) {
      setStatusMsg("⚠️ 请至少选择 2 位参演 AI 角色（或留空默认全员参演）。");
      return;
    }
    setCreatingStage(true);
    setStatusMsg(null);
    try {
      const allIds = agents.map((a) => a.id);
      const isAllSelected =
        newParticipants.length === allIds.length && allIds.every((id) => newParticipants.includes(id));
      const res = await api.createBlankStage({
        title,
        stage_mode: newMode,
        clue_distribution_mode: newClueMode,
        participating_agents: isAllSelected ? [] : newParticipants,
        private_dm_limit_per_agent: newDmLimit,
        episode_number: newEpNum,
      });
      setStage(res.stage);
      setRawYaml(res.raw_yaml);
      setValidation(res.validation);
      setSelectedId(res.stage.stage_id);
      setMessages([INITIAL_CREATE_GREETING]);
      setShowCreateBox(false);
      setNewTitle("");
      setNewParticipants(agents.map((a) => a.id));
      setNewEpNum(stages.length + 2);
      onStagesUpdated();
      setStatusMsg(`✅ 已新建空白画布《${res.stage.title}》！右侧「剧本大师」已切换为从零原创模式，会自动为你起正式剧名并生成完整剧本。`);
    } catch (e: unknown) {
      setStatusMsg(`❌ 新建失败：${(e as Error).message}`);
    } finally {
      setCreatingStage(false);
    }
  };

  const handleDeleteStage = async (stageId: string, title: string) => {
    setStatusMsg(null);
    try {
      const res = await api.deleteStage(stageId);
      setConfirmDeleteId(null);
      onStagesUpdated();
      if (selectedId === stageId || stage?.stage_id === stageId) {
        const nextId = res.remaining_stages[0] || "";
        setSelectedId(nextId);
        if (!nextId) {
          setStage(null);
          setRawYaml("");
          setValidation(null);
          setMessages([INITIAL_CREATE_GREETING]);
        }
      }
      setStatusMsg(
        res.remaining_stages.length === 0
          ? `🗑️ 已删除剧本《${title}》，当前剧本库为空。可点击左侧「+ 新建」或直接在右侧让「剧本大师」从零原创并入库！`
          : `🗑️ 已删除剧本《${title}》。`
      );
    } catch (e: unknown) {
      setStatusMsg(`❌ 删除失败：${(e as Error).message}`);
    }
  };

  const handleClearStageContent = () => {
    if (!stage) return;
    if (!confirmClearContent) {
      setConfirmClearContent(true);
      setTimeout(() => setConfirmClearContent(false), 4500);
      return;
    }
    const cleared: StageConfig = {
      ...stage,
      schema_version: "2.0",
      title: `第${stage.episode_number}期：（待定剧名）`,
      synopsis: "",
      story_background: "",
      public_rules: [],
      hidden_rules: [],
      scene_props: [],
      visual_direction: {
        art_style: "",
        lighting: "",
        camera_notes: "",
        seat_positions: {},
      },
      standard_answer: {
        code: "",
        accepted_answers: [],
        round_answers: {},
        require_answer_match: false,
        description: "",
        required_milestones: [],
      },
      forbidden_prop_terms: [],
      clue_registry: {},
      valid_actions_map: {},
      blunder_traps: {},
      secret_missions: {},
      secret_mission_rules: {},
    };
    setStage(cleared);
    setRawYaml("");
    setValidation(null);
    setConfirmClearContent(false);
    setStatusMsg("🧹 已一键清空当前剧本内容（保留期数/模式/参演阵容/私信限额骨架，尚未覆盖磁盘；右侧剧本大师已自动切回「从零原创」模式）。");
  };

  const handleExportStageJson = () => {
    if (!stage) return;
    setShowExportMenu(false);
    const jsonText = JSON.stringify(stage, null, 2);
    const blob = new Blob([jsonText], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${stage.stage_id || `ep${stage.episode_number}_stage`}.json`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    setStatusMsg(`📥 已导出剧本 JSON 文件：${stage.stage_id || "stage"}.json`);
  };

  const handleExportStageYaml = () => {
    if (!stage) return;
    setShowExportMenu(false);
    const content = rawYaml.trim() || JSON.stringify(stage, null, 2);
    const blob = new Blob([content], { type: "text/yaml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${stage.stage_id || `ep${stage.episode_number}_stage`}.yaml`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    setStatusMsg(`📥 已导出剧本 YAML 文件：${stage.stage_id || "stage"}.yaml`);
  };

  const handleCopyStageJson = async () => {
    if (!stage) return;
    setShowExportMenu(false);
    try {
      await navigator.clipboard.writeText(JSON.stringify(stage, null, 2));
      setStatusMsg("📋 已将当前剧本完整 JSON 复制到剪贴板！");
    } catch (e: unknown) {
      setStatusMsg(`❌ 复制失败：${(e as Error).message}`);
    }
  };

  const handleValidate = async () => {
    if (!stage) return;
    setPreflightLoading(true);
    setStatusMsg("🔬 正在执行深度静态自检 + 沙盒引擎实跑验真（不消耗大模型额度）…");
    try {
      const pf = await api.preflightStage(stage, 1);
      setPreflight(pf);
      setValidation(pf.validation);
      setShowValDetails(true);
      if (pf.health_status === "pass") {
        const pt = pf.playtest;
        const roundHint =
          pt && pt.rounds_expected && pt.rounds_expected > 1
            ? ` · ${pt.rounds_cleared}/${pt.rounds_expected} 轮全通`
            : "";
        setStatusMsg(
          `✅ 工作台体检 + 沙盒验跑全部通过${roundHint}（通关率 ${pt?.clear_rate_pct ?? 100}% · 零视野泄露）！可直接去导演控制台开拍。`
        );
      } else if (pf.health_status === "warning") {
        setStatusMsg(
          `⚠️ 体检通过但检测到 ${pf.validation.warnings.length + (pf.playtest?.diagnostic_warnings?.length || 0)} 项配置隐患，可展开详情或一键交给剧本大师优化。`
        );
      } else {
        const errCnt = pf.validation.errors.length + (pf.playtest?.diagnostic_issues?.length || 0);
        setStatusMsg(
          `❌ 体检/沙盒试跑捕获 ${errCnt} 项阻断问题！请点击下方「🔧 一键交给剧本大师自动修复」完成闭环。`
        );
      }
    } catch (e: unknown) {
      setStatusMsg(`❌ 体检执行失败：${(e as Error).message}`);
    } finally {
      setPreflightLoading(false);
    }
  };

  const handleSendRepairToScreenwriter = (customRepairPrompt?: string) => {
    const promptToSend = (customRepairPrompt || preflight?.repair_prompt || "").trim();
    if (!promptToSend || chatLoading) return;
    setIncludeStageCtx(true);
    sendChat(promptToSend, true, false);
  };

  const sendChat = async (
    textOverride?: string,
    draftOverride?: boolean,
    playtestOverride?: boolean
  ) => {
    const rawText = (textOverride ?? chatInput).trim();
    const attachedNow = textOverride ? [] : [...pendingImages];
    if ((!rawText && attachedNow.length === 0) || chatLoading) return;

    const text =
      rawText ||
      "请仔细查看我附带的参考图片，理解图片里的结构/规则/布局与意图，结合图片内容帮我构思或设计这期剧本！";

    const shouldPlaytest = playtestOverride ?? runPlaytestWithChat;
    const userMsgId = `u_${Date.now()}`;
    const userMsg: ChatItem = {
      id: userMsgId,
      role: "user",
      content: shouldPlaytest ? `🧪 [附带3局沙盒试跑] ${text}` : text,
      images: attachedNow.length > 0 ? attachedNow : undefined,
    };

    const targetStageId = selectedId || stage?.stage_id || "default";
    const historyForApi = messages
      .filter((m) => m.id !== "welcome" && m.id !== "welcome_create")
      .map((m) => ({ role: m.role, content: m.content }));

    const afterUser = [...messages, userMsg];
    setMessages(afterUser);
    // Avoid writing large base64 data URLs into localStorage before backend saves lightweight URLs
    if (attachedNow.length === 0) {
      persistMessages(targetStageId, afterUser);
    }
    if (!textOverride) {
      setChatInput("");
      setPendingImages([]);
    }
    setChatLoading(true);

    try {
      const res = await api.chatWithScreenwriter({
        message: text,
        history: historyForApi,
        images: attachedNow.length > 0 ? attachedNow : undefined,
        current_stage: includeStageCtx || shouldPlaytest ? stage : null,
        current_validation: includeStageCtx ? validation : null,
        force_draft: draftOverride ?? forceDraft,
        run_playtest: shouldPlaytest,
        playtest_runs: 3,
      });

      const persistedUserMsg: ChatItem =
        res.saved_images && res.saved_images.length > 0
          ? {
              ...userMsg,
              images: res.saved_images.map((im) => ({ name: im.name, saved_url: im.saved_url })),
            }
          : { ...userMsg, images: undefined };

      const assistantMsg: ChatItem = {
        id: `a_${Date.now()}`,
        role: "assistant",
        content: res.reply,
        proposedStage: res.proposed_stage,
        proposedRawYaml: res.proposed_raw_yaml,
        proposedValidation: res.proposed_validation,
        proposedPlaytest: res.proposed_playtest,
        autoRepaired: res.auto_repaired,
        repairNotes: res.repair_notes,
        playtest: res.playtest_summary,
        quickFollowups: res.quick_followups,
        source: res.source,
        modelUsed: res.model_used,
      };
      const afterReply = [...messages, persistedUserMsg, assistantMsg];
      setMessages(afterReply);
      persistMessages(targetStageId, afterReply);
      if (forceDraft) setForceDraft(false);
      if (runPlaytestWithChat) setRunPlaytestWithChat(false);
    } catch (e: unknown) {
      const errReply: ChatItem = {
        id: `err_${Date.now()}`,
        role: "assistant",
        content: `❌ 剧本大师连接异常：${(e as Error).message}，请稍后重试。`,
      };
      const strippedUser: ChatItem = { ...userMsg, images: undefined };
      const afterErr = [...messages, strippedUser, errReply];
      setMessages(afterErr);
      persistMessages(targetStageId, afterErr);
    } finally {
      setChatLoading(false);
    }
  };

  const applyDraftToEditor = (msgId: string, draft: StageConfig, draftYaml?: string | null, draftVal?: StageValidationReport | null) => {
    setStage(draft);
    if (draftYaml) setRawYaml(draftYaml);
    if (draftVal) setValidation(draftVal);
    setMessages((prev) => {
      const next = prev.map((m) => (m.id === msgId ? { ...m, applied: true } : m));
      persistMessages(selectedId || draft.stage_id, next);
      return next;
    });
    setStatusMsg(`⚡ 已将剧本大师草案《${draft.title}》载入左侧编辑器！确认无误后点击「保存生效」入库。`);
  };

  const handleClearChat = async () => {
    const targetStageId = selectedId || stage?.stage_id || "";
    setMessages([isBlankStage ? INITIAL_CREATE_GREETING : INITIAL_EDIT_GREETING]);
    if (targetStageId) {
      try {
        localStorage.removeItem(WORKBENCH_CHAT_PREFIX + targetStageId);
      } catch {
        // ignore
      }
      await api.clearWorkbenchChat(targetStageId).catch(() => {});
    }
  };

  const saveDraftDirectly = async (msgId: string, draft: StageConfig, draftYaml?: string | null, draftVal?: StageValidationReport | null) => {
    applyDraftToEditor(msgId, draft, draftYaml, draftVal);
    await handleSave(draft);
  };

  const agyModelLabel =
    antigravityStatus.module_models?.stage_workbench ||
    antigravityStatus.model ||
    "AGY 订阅默认模型";

  return (
    <div className="flex h-full overflow-hidden bg-[#070910]">
      {/* PANE 1: LEFT STAGE LIBRARY (w-56, collapsible) */}
      {!sidebarCollapsed && (
      <aside className="w-56 border-r border-slate-800 bg-[#0a0d16] p-3 flex flex-col gap-2 shrink-0 overflow-y-auto">
        <div className="flex items-center justify-between gap-1 px-0.5 mb-1">
          <span className="text-xs font-bold text-slate-200 truncate">剧本关卡库 ({stages.length})</span>
          <div className="flex items-center gap-1 shrink-0">
            <button
              onClick={() => {
                setNewEpNum(stages.length + 1);
                setShowCreateBox((v) => !v);
              }}
              className="px-2 py-1 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-[11px] font-semibold flex items-center gap-1 transition"
              title="新增一期空白剧本模板"
            >
              <Plus className="w-3 h-3" /> 新建
            </button>
            <button
              onClick={() => toggleSidebarCollapsed(true)}
              className="p-1 rounded-md bg-slate-800/80 hover:bg-slate-700 text-slate-400 hover:text-slate-100 border border-slate-700/70 transition"
              title="折叠左侧剧本列表，释放编排视野"
              aria-label="折叠左侧剧本列表"
            >
              <PanelLeftClose className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Inline New Stage Creator Box */}
        {showCreateBox && (
          <div className="p-2.5 rounded-lg bg-slate-900/95 border border-violet-500/50 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-violet-200 text-[11px]">新增剧本</span>
              <button
                onClick={() => setShowCreateBox(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <input
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder={`剧名（可留空，由剧本大师正式起名）`}
              className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-slate-100"
            />
            <div className="grid grid-cols-3 gap-1.5">
              <select
                value={newMode}
                onChange={(e) => setNewMode(e.target.value as StageMode)}
                className="col-span-2 bg-slate-950 border border-slate-700 rounded px-1.5 py-1 text-[11px] text-slate-200"
              >
                <option value="pure_coop">纯合作</option>
                <option value="semi_coop">半合作</option>
                <option value="versus">阵营对抗</option>
              </select>
              <input
                type="number"
                min={1}
                max={99}
                value={newEpNum}
                onChange={(e) => setNewEpNum(Number(e.target.value) || 4)}
                className="bg-slate-950 border border-slate-700 rounded px-1.5 py-1 text-[11px] text-center font-mono text-cyan-300"
                title="期数"
              />
            </div>
            <select
              value={newClueMode}
              onChange={(e) => setNewClueMode(e.target.value as ClueDistributionMode)}
              className="w-full bg-slate-950 border border-slate-700 rounded px-1.5 py-1 text-[11px] text-cyan-200"
              title="线索获取机制"
            >
              <option value="pre_assigned">🃏 开局发底牌</option>
              <option value="action_discovered">🔍 交互探索动态解锁</option>
              <option value="hybrid">🔀 混合（底牌+探索）</option>
              <option value="pure_rule_deduction">♟️ 纯规则推演（零预设线索）</option>
            </select>
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <span className="text-slate-400 shrink-0">✉️ 私信限额</span>
              <select
                value={newDmLimit}
                onChange={(e) => setNewDmLimit(Number(e.target.value))}
                className="flex-1 bg-slate-950 border border-slate-700 rounded px-1.5 py-1 text-[11px] text-amber-200"
              >
                <option value={0}>0 次（禁用私信）</option>
                <option value={1}>每人 1 次（推荐）</option>
                <option value={2}>每人 2 次</option>
                <option value={3}>每人 3 次</option>
                <option value={4}>每人 4 次</option>
                <option value={5}>每人 5 次</option>
              </select>
            </div>
            {/* Participating Cast Picker */}
            <div className="space-y-1 pt-0.5">
              <div className="flex items-center justify-between text-[10px] text-slate-400">
                <span>参演 AI ({newParticipants.length}/{agents.length})</span>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => setNewParticipants(agents.map((a) => a.id))}
                    className="text-violet-300 hover:underline"
                  >
                    全选
                  </button>
                  <button
                    type="button"
                    onClick={() => setNewParticipants([])}
                    className="text-slate-400 hover:underline"
                  >
                    清空
                  </button>
                </div>
              </div>
              <div className="flex flex-wrap gap-1">
                {agents.map((ag) => {
                  const picked = newParticipants.includes(ag.id);
                  return (
                    <button
                      type="button"
                      key={ag.id}
                      onClick={() =>
                        setNewParticipants((prev) =>
                          prev.includes(ag.id)
                            ? prev.filter((x) => x !== ag.id)
                            : [...prev, ag.id]
                        )
                      }
                      className={`px-1.5 py-0.5 rounded text-[10px] border transition ${
                        picked
                          ? "bg-violet-600/30 border-violet-400 text-white font-semibold"
                          : "bg-slate-950 border-slate-800 text-slate-500 hover:text-slate-300"
                      }`}
                    >
                      {ag.name}
                    </button>
                  );
                })}
              </div>
            </div>
            <button
              onClick={handleCreateBlankStage}
              disabled={creatingStage}
              className="w-full py-1.5 rounded bg-violet-600 hover:bg-violet-500 text-white text-[11px] font-semibold disabled:opacity-50"
            >
              {creatingStage ? "创建中..." : "创建并载入编辑"}
            </button>
          </div>
        )}

        {stages.length === 0 && (
          <div className="p-3 rounded-lg bg-slate-900/60 border border-dashed border-slate-700 text-[11px] text-slate-400 leading-relaxed text-center">
            📭 当前剧本库为空
            <div className="mt-1 text-[10px] text-slate-500">
              点上方「+ 新建」或直接在右侧让剧本大师从零创作并入库
            </div>
          </div>
        )}

        {stages.map((st) => {
          const isCurrent = stage?.stage_id === st.stage_id;
          const isConfirming = confirmDeleteId === st.stage_id;
          return (
            <div
              key={st.stage_id}
              onClick={() => {
                setConfirmDeleteId(null);
                setSelectedId(st.stage_id);
              }}
              className={`group rounded-lg p-2.5 border transition cursor-pointer ${
                isCurrent
                  ? "bg-violet-600/20 border-violet-500/60 text-white"
                  : "bg-slate-900/60 border-slate-800 text-slate-300 hover:border-slate-700"
              }`}
            >
              <div className="flex items-start justify-between gap-1.5">
                <div className="text-xs font-semibold line-clamp-2 flex-1">{st.title}</div>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    setConfirmDeleteId(isConfirming ? null : st.stage_id);
                  }}
                  className="p-1 rounded text-slate-500 hover:text-rose-400 hover:bg-rose-950/50 transition shrink-0"
                  title="删除此剧本"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
              <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400">
                <span className="font-mono">{st.stage_mode}</span>
                <span>
                  👥{" "}
                  {st.participating_agents && st.participating_agents.length > 0
                    ? `${st.participating_agents.length}/${agents.length}人`
                    : `全员(${agents.length})`}
                  {" · "}容错 {st.max_mistakes}
                </span>
              </div>

              {isConfirming && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  className="mt-2 pt-2 border-t border-rose-500/30 flex items-center justify-between gap-1.5"
                >
                  <span className="text-[10px] text-rose-300">确认删除？</span>
                  <div className="flex gap-1">
                    <button
                      onClick={() => setConfirmDeleteId(null)}
                      className="px-2 py-0.5 rounded bg-slate-800 text-[10px] text-slate-300"
                    >
                      取消
                    </button>
                    <button
                      onClick={() => handleDeleteStage(st.stage_id, st.title)}
                      className="px-2 py-0.5 rounded bg-rose-600 hover:bg-rose-500 text-[10px] text-white font-semibold"
                    >
                      删除
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </aside>
      )}

      {/* PANE 2: CENTER STAGE EDITOR (flex-1) */}
      <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden border-r border-slate-800">
        {/* Toolbar */}
        <div className="px-4 py-2.5 border-b border-slate-800 bg-[#0d111c] flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-1.5">
            {sidebarCollapsed && (
              <button
                onClick={() => toggleSidebarCollapsed(false)}
                className="px-2 py-1.5 rounded-md text-xs font-medium flex items-center gap-1 bg-slate-800/90 hover:bg-slate-700 text-slate-200 border border-slate-700 transition"
                title={`展开左侧剧本关卡库 (${stages.length})`}
                aria-label="展开左侧剧本列表"
              >
                <PanelLeftOpen className="w-3.5 h-3.5 text-violet-400" />
                <span className="hidden sm:inline">剧本库</span>
                <span className="text-[10px] font-mono text-slate-400">({stages.length})</span>
              </button>
            )}
            <button
              onClick={() => setEditTab("form")}
              className={`px-2.5 py-1.5 rounded-md text-xs font-medium flex items-center gap-1 ${
                editTab === "form"
                  ? "bg-violet-600 text-white"
                  : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              <FileText className="w-3.5 h-3.5" /> 表单编排
            </button>
            <button
              onClick={() => setEditTab("yaml")}
              className={`px-2.5 py-1.5 rounded-md text-xs font-medium flex items-center gap-1 ${
                editTab === "yaml"
                  ? "bg-violet-600 text-white"
                  : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              <Code2 className="w-3.5 h-3.5" /> YAML 源码
            </button>

            {(preflight || validation) && (() => {
              const status = preflight
                ? preflight.health_status
                : validation?.valid
                ? (validation.warnings.length > 0 ? "warning" : "pass")
                : "fail";
              const totalBlocking =
                (validation?.errors.length || 0) + (preflight?.playtest?.diagnostic_issues?.length || 0);
              const totalWarnings =
                (validation?.warnings.length || 0) + (preflight?.playtest?.diagnostic_warnings?.length || 0);
              return (
                <button
                  onClick={() => setShowValDetails((v) => !v)}
                  className={`px-2.5 py-1.5 rounded-md text-[11px] border flex items-center gap-1 transition ${
                    status === "pass"
                      ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                      : status === "warning"
                      ? "bg-amber-500/15 border-amber-500/45 text-amber-200"
                      : "bg-rose-500/15 border-rose-500/45 text-rose-300"
                  }`}
                  title="点击展开/收起深度静态体检与沙盒实跑验真详情"
                >
                  {status === "pass" ? (
                    <CheckCircle2 className="w-3.5 h-3.5" />
                  ) : (
                    <AlertTriangle className="w-3.5 h-3.5" />
                  )}
                  {status === "fail"
                    ? `${totalBlocking} 项阻断异常`
                    : preflight?.playtest
                    ? `验跑全通${
                        preflight.playtest.rounds_expected && preflight.playtest.rounds_expected > 1
                          ? ` (${preflight.playtest.rounds_cleared}/${preflight.playtest.rounds_expected}轮)`
                          : ""
                      }${totalWarnings > 0 ? ` · ${totalWarnings}隐患` : ""}`
                    : `静态通过${totalWarnings > 0 ? ` · ${totalWarnings}提示` : ""}`}
                </button>
              );
            })()}
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            {stage && (
              <button
                onClick={handleClearStageContent}
                className={`px-2.5 py-1.5 rounded-md border text-xs flex items-center gap-1 transition ${
                  confirmClearContent
                    ? "bg-rose-600 hover:bg-rose-500 border-rose-400 text-white font-semibold"
                    : "bg-slate-800 hover:bg-rose-950/60 border-slate-700 hover:border-rose-500/50 text-slate-300 hover:text-rose-200"
                }`}
                title="一键清空当前剧本的全部背景、规则、线索、道具、陷阱与暗线内容（保留期数/模式/参演阵容/私信限额骨架）"
              >
                <Trash2 className="w-3.5 h-3.5" />
                {confirmClearContent ? "确认清空？" : "清空内容"}
              </button>
            )}
            {stage && (
              <div>
                <button
                  ref={exportBtnRef}
                  onClick={() => setShowExportMenu((v) => !v)}
                  className={`px-2.5 py-1.5 rounded-md border text-xs flex items-center gap-1 transition ${
                    showExportMenu
                      ? "bg-emerald-600 border-emerald-400 text-white font-semibold shadow-lg shadow-emerald-950/50"
                      : "bg-emerald-600/20 hover:bg-emerald-600/35 border-emerald-500/45 text-emerald-200"
                  }`}
                  title="导出当前剧本为 JSON / YAML 文件或复制 JSON"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>导出</span>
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
                  align="left"
                  widthClassName="w-72"
                  className="space-y-1"
                >
                  <div className="px-2.5 py-1.5 border-b border-slate-800/90">
                    <div className="text-[11px] font-semibold text-slate-200 leading-snug line-clamp-2">
                      导出《{stage.title}》
                    </div>
                    {stage.stage_id && (
                      <div className="text-[10px] text-slate-500 font-mono truncate mt-0.5">
                        {stage.stage_id}
                      </div>
                    )}
                  </div>
                  <button
                    onClick={handleExportStageJson}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-emerald-500/15 text-emerald-200 flex flex-col gap-0.5 transition"
                  >
                    <span className="font-semibold flex items-center gap-1.5">
                      <span>📦</span>
                      <span>导出剧本 JSON (.json)</span>
                    </span>
                    <span className="text-[10px] text-slate-400 leading-relaxed">
                      含完整背景、规则、隐藏法则、线索与机关
                    </span>
                  </button>
                  <button
                    onClick={handleExportStageYaml}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-cyan-500/15 text-cyan-200 flex flex-col gap-0.5 transition"
                  >
                    <span className="font-semibold flex items-center gap-1.5">
                      <FileText className="w-3.5 h-3.5 shrink-0" />
                      <span>导出剧本 YAML (.yaml)</span>
                    </span>
                    <span className="text-[10px] text-slate-400 leading-relaxed">
                      易读配置源码，适合手工精修与版本归档
                    </span>
                  </button>
                  <div className="border-t border-slate-800/90 pt-1">
                    <button
                      onClick={handleCopyStageJson}
                      className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/90 text-slate-200 flex flex-col gap-0.5 transition"
                    >
                      <span className="font-semibold flex items-center gap-1.5">
                        <Copy className="w-3.5 h-3.5 text-amber-300 shrink-0" />
                        <span>一键复制剧本 JSON</span>
                      </span>
                      <span className="text-[10px] text-slate-400">
                        直接复制完整 JSON 结构到剪贴板
                      </span>
                    </button>
                  </div>
                </FloatingMenu>
              </div>
            )}
            <button
              onClick={handleValidate}
              disabled={!stage || preflightLoading}
              className="px-2.5 py-1.5 rounded-md bg-cyan-600/20 hover:bg-cyan-600/35 border border-cyan-500/45 text-cyan-200 text-xs font-medium flex items-center gap-1 disabled:opacity-40 transition"
              title="对当前编辑器剧本（无需先保存）执行静态规则深度自检 + 沙盒引擎实跑全流程验真，0 大模型消耗"
            >
              <ShieldCheck className="w-3.5 h-3.5" /> {preflightLoading ? "验跑中..." : "体检并验跑"}
            </button>
            <button
              onClick={() => handleSave()}
              disabled={saving || (!stage && editTab !== "yaml")}
              className="px-3 py-1.5 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold flex items-center gap-1 disabled:opacity-40"
            >
              <Save className="w-3.5 h-3.5" /> {saving ? "保存中..." : "保存生效"}
            </button>
          </div>
        </div>

        {statusMsg && (
          <div className="px-4 py-1.5 bg-slate-900 border-b border-slate-800 text-[11px] text-cyan-200">
            {statusMsg}
          </div>
        )}

        {/* Expandable Preflight Audit & Sandbox Dry-Run Drawer */}
        {showValDetails && (preflight || validation) && (() => {
          const valNow = preflight?.validation || validation!;
          const pt = preflight?.playtest;
          const canAutoFix =
            Boolean(preflight?.repair_prompt) ||
            valNow.errors.length > 0 ||
            valNow.warnings.length > 0;
          const fallbackRepairText =
            preflight?.repair_prompt ||
            `请帮我修复当前剧本《${stage?.title || ""}》的以下自检问题并直接输出完整可落地草案：\n${[
              ...valNow.errors.map((e) => `❌ ${e}`),
              ...valNow.warnings.map((w) => `💡 ${w}`),
            ].join("\n")}`;
          return (
            <div className="px-4 py-3 bg-[#0c1220] border-b border-slate-700/80 text-xs space-y-2.5 max-h-72 overflow-y-auto">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-slate-100">
                    🔬 工作台闭环体检报告
                  </span>
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full border font-semibold ${
                      valNow.canary_isolation_ok && (pt?.isolation_leaks_detected ?? 0) === 0
                        ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                        : "bg-rose-500/20 border-rose-500/50 text-rose-300"
                    }`}
                  >
                    {valNow.canary_isolation_ok && (pt?.isolation_leaks_detected ?? 0) === 0
                      ? "🛡️ 物理隔离与金丝雀 0 泄露"
                      : "🚨 检测到视野/金丝雀泄露风险"}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {canAutoFix && (
                    <button
                      disabled={chatLoading}
                      onClick={() => handleSendRepairToScreenwriter(fallbackRepairText)}
                      className="px-2.5 py-1 rounded-md bg-amber-500/20 hover:bg-amber-500/35 border border-amber-400/50 text-amber-200 text-[11px] font-semibold flex items-center gap-1 transition disabled:opacity-40"
                    >
                      <Wrench className="w-3 h-3" /> 一键交给剧本大师自动修复
                    </button>
                  )}
                  <button
                    onClick={() => setShowValDetails(false)}
                    className="text-[11px] text-slate-400 hover:text-white"
                  >
                    收起
                  </button>
                </div>
              </div>

              {/* Sandbox Dry-Run Telemetry Strip */}
              {pt && (
                <div className="p-2.5 rounded-lg bg-slate-950/90 border border-slate-800 space-y-2">
                  <div className="grid grid-cols-5 gap-1.5 text-[10px] font-mono">
                    <div className="p-1.5 rounded bg-slate-900 border border-slate-800 text-center">
                      <div className="text-slate-400">沙盒通关</div>
                      <div className={pt.clear_rate_pct > 0 ? "text-emerald-300 font-bold" : "text-rose-300 font-bold"}>
                        {pt.clear_rate_pct}%
                      </div>
                    </div>
                    <div className="p-1.5 rounded bg-slate-900 border border-slate-800 text-center">
                      <div className="text-slate-400">轮次完成</div>
                      <div className="text-cyan-300 font-bold">
                        {pt.rounds_expected && pt.rounds_expected > 0
                          ? `${pt.rounds_cleared ?? 0}/${pt.rounds_expected}`
                          : "单轮/标准"}
                      </div>
                    </div>
                    <div className="p-1.5 rounded bg-slate-900 border border-slate-800 text-center">
                      <div className="text-slate-400">阶段执行</div>
                      <div className="text-violet-200 font-bold">
                        {pt.phases_expected && pt.phases_expected > 0
                          ? `${pt.phases_executed ?? 0}/${pt.phases_expected}`
                          : "预设五幕"}
                      </div>
                    </div>
                    <div className="p-1.5 rounded bg-slate-900 border border-slate-800 text-center">
                      <div className="text-slate-400">答案核验</div>
                      <div className="font-bold">
                        <span className="text-emerald-300">✓{pt.answer_verified_count ?? 0}</span>
                        {" / "}
                        <span className={(pt.answer_wrong_count ?? 0) > 0 ? "text-rose-300" : "text-slate-400"}>
                          ✗{pt.answer_wrong_count ?? 0}
                        </span>
                      </div>
                    </div>
                    <div className="p-1.5 rounded bg-slate-900 border border-slate-800 text-center">
                      <div className="text-slate-400">容错消耗</div>
                      <div className="text-amber-300 font-bold">
                        {pt.avg_mistakes_used}/{pt.max_mistakes}
                      </div>
                    </div>
                  </div>

                  {pt.diagnostic_issues && pt.diagnostic_issues.length > 0 && (
                    <div className="space-y-1">
                      {pt.diagnostic_issues.map((iss, idx) => (
                        <div key={idx} className="text-[11px] text-rose-300">
                          • ❌ [沙盒实跑] {iss}
                        </div>
                      ))}
                    </div>
                  )}

                  {pt.phase_timeline && pt.phase_timeline.length > 0 && (
                    <details className="text-[10px] text-slate-300">
                      <summary className="cursor-pointer text-cyan-300 hover:text-cyan-200 select-none">
                        📋 查看沙盒逐阶段执行轨迹（共 {pt.phase_timeline.length} 步）
                      </summary>
                      <div className="mt-1.5 pl-2 border-l border-slate-700 space-y-0.5 font-mono text-[10px] text-slate-300">
                        {pt.phase_timeline.map((line, i) => (
                          <div key={i}>{line}</div>
                        ))}
                      </div>
                    </details>
                  )}
                </div>
              )}

              {valNow.errors.map((err, i) => (
                <div key={`e-${i}`} className="text-rose-300 text-[11px]">
                  • ❌ [静态规则] {err}
                </div>
              ))}
              {valNow.warnings.map((w, i) => (
                <div key={`w-${i}`} className="text-amber-300 text-[11px]">
                  • 💡 [配置建议] {w}
                </div>
              ))}
              {valNow.errors.length === 0 &&
                valNow.warnings.length === 0 &&
                (!pt || (pt.health_status === "pass" && !(pt.diagnostic_issues?.length))) && (
                  <div className="text-emerald-300 text-[11px]">
                    ✅ 静态契约、物理隔离与沙盒全流程实跑均无异常，可以直接保存并前往导演台开拍！
                  </div>
                )}
            </div>
          );
        })()}

        {/* Editor Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {editTab === "yaml" ? (
            <textarea
              value={rawYaml}
              onChange={(e) => setRawYaml(e.target.value)}
              spellCheck={false}
              className="w-full h-full min-h-[580px] bg-slate-950 border border-slate-700 rounded-xl p-4 font-mono text-xs text-emerald-200 leading-relaxed focus:outline-none focus:border-violet-500"
            />
          ) : stage ? (
            <div className="space-y-4">
              {/* Basic Metadata */}
              <div className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 grid grid-cols-2 gap-3 text-xs">
                <div className="col-span-2 grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-slate-400 block mb-1">关卡标题</label>
                    <input
                      value={stage.title}
                      onChange={(e) => setStage({ ...stage, title: e.target.value })}
                      className="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="text-emerald-300 font-semibold block mb-1">
                      🎮 底层游戏引擎形态 (game_format · 去演戏核心)
                    </label>
                    <select
                      value={stage.game_format || "custom_framework"}
                      onChange={(e) =>
                        setStage({ ...stage, game_format: e.target.value as GameFormat })
                      }
                      className="w-full bg-slate-950 border border-emerald-500/40 rounded px-2.5 py-1.5 text-emerald-200 font-semibold"
                    >
                      <option value="custom_framework">🧠 自由定制框架 (custom_framework · 大师全权搭积木)</option>
                      <option value="variety_game">🎲 高智商博弈综艺 (variety_game · 快捷预设)</option>
                      <option value="silent_interrogation">🤫 绝对禁言·逐个问询 (silent_interrogation · 快捷预设)</option>
                      <option value="escape_room">🗝️ 经典密室探索 (escape_room · 道具/里程碑/陷阱)</option>
                    </select>
                  </div>
                </div>
                <div className="col-span-2 grid grid-cols-3 gap-2">
                  <div>
                    <label className="text-slate-400 block mb-1">模式 (stage_mode)</label>
                    <select
                      value={stage.stage_mode}
                      onChange={(e) =>
                        setStage({ ...stage, stage_mode: e.target.value as StageMode })
                      }
                      className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1.5 text-slate-100"
                    >
                      <option value="pure_coop">pure_coop (纯合作)</option>
                      <option value="semi_coop">semi_coop (半合作)</option>
                      <option value="versus">versus (阵营对抗)</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1">最大容错</label>
                    <input
                      type="number"
                      min={1}
                      max={10}
                      value={stage.max_mistakes}
                      onChange={(e) =>
                        setStage({ ...stage, max_mistakes: Number(e.target.value) || 4 })
                      }
                      className="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1" title="每位参演 AI 本局最多可主动发起的加密私信次数，主持人开场会明确宣读并由规则引擎严格执行">
                      ✉️ 每人私信上限
                    </label>
                    <select
                      value={stage.private_dm_limit_per_agent ?? 1}
                      onChange={(e) =>
                        setStage({
                          ...stage,
                          private_dm_limit_per_agent: Number(e.target.value),
                        })
                      }
                      className="w-full bg-slate-950 border border-amber-500/40 rounded px-2 py-1.5 text-amber-200"
                    >
                      <option value={0}>0 次（禁用）</option>
                      <option value={1}>每人 1 次</option>
                      <option value={2}>每人 2 次</option>
                      <option value={3}>每人 3 次</option>
                      <option value={4}>每人 4 次</option>
                      <option value={5}>每人 5 次</option>
                    </select>
                  </div>
                </div>
                <div className="col-span-2">
                  <label className="text-slate-400 block mb-1">一句话卖点概要 (synopsis)</label>
                  <textarea
                    rows={2}
                    value={stage.synopsis}
                    onChange={(e) => setStage({ ...stage, synopsis: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-slate-200"
                  />
                </div>
                <div className="col-span-2">
                  <label className="text-violet-300 font-semibold block mb-1">
                    📖 详尽故事背景与场景奇观 (story_background · 主持人开场详尽宣读依据)
                  </label>
                  <textarea
                    rows={4}
                    value={stage.story_background || ""}
                    onChange={(e) => setStage({ ...stage, story_background: e.target.value })}
                    placeholder="细致描绘空间奇观、光影声效、压迫感、机关方位以及众人苏醒后的处境（建议 250~450 字）..."
                    className="w-full bg-slate-950 border border-violet-500/35 rounded px-2.5 py-1.5 text-slate-200 leading-relaxed"
                  />
                </div>
                <div className="col-span-2">
                  <label className="text-cyan-300 font-semibold block mb-1">
                    📜 细化明面规则清单 (public_rules · 每行一条，由主持人开场逐条宣读)
                  </label>
                  <textarea
                    rows={4}
                    value={(stage.public_rules || []).join("\n")}
                    onChange={(e) =>
                      setStage({
                        ...stage,
                        public_rules: e.target.value
                          .split("\n")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }
                    placeholder={"每行一条规则，例如：\n【通关目标】点亮 3 处核心里程碑并提交终局激活码。\n【底牌真伪】每人意识中植入 1 条私有线索，真假混杂不可直接查验。\n【加密私信限额】每人本局最多主动发起 1 次一对一加密私信，用完即止。"}
                    className="w-full bg-slate-950 border border-cyan-500/35 rounded px-2.5 py-1.5 text-slate-200 leading-relaxed"
                  />
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">线索获取机制 (clue_distribution_mode)</label>
                  <select
                    value={stage.clue_distribution_mode || "pre_assigned"}
                    onChange={(e) =>
                      setStage({
                        ...stage,
                        clue_distribution_mode: e.target.value as ClueDistributionMode,
                      })
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-cyan-200"
                  >
                    <option value="pre_assigned">🃏 pre_assigned · 开局自带私有提示</option>
                    <option value="action_discovered">🔍 action_discovered · 交互探索动态解锁</option>
                    <option value="hybrid">🔀 hybrid · 混合（部分底牌 + 部分探索）</option>
                    <option value="pure_rule_deduction">♟️ pure_rule_deduction · 纯规则推演（无预设线索）</option>
                  </select>
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">标准答案主码 (standard_answer.code)</label>
                  <input
                    value={stage.standard_answer.code}
                    onChange={(e) =>
                      setStage({
                        ...stage,
                        standard_answer: { ...stage.standard_answer, code: e.target.value },
                      })
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 font-mono text-cyan-300"
                  />
                </div>
                <div className="col-span-2 grid grid-cols-2 gap-2.5 p-2.5 rounded-lg bg-slate-950/75 border border-cyan-500/25">
                  <div>
                    <label className="text-cyan-300 font-semibold block mb-1">
                      🎯 等价可接受答案集 (accepted_answers · 逗号分隔)
                    </label>
                    <input
                      value={(stage.standard_answer.accepted_answers || []).join(", ")}
                      onChange={(e) =>
                        setStage({
                          ...stage,
                          standard_answer: {
                            ...stage.standard_answer,
                            accepted_answers: e.target.value
                              .split(/[,，]/)
                              .map((s) => s.trim())
                              .filter(Boolean),
                          },
                        })
                      }
                      placeholder="例如：我是蓝帽子, 蓝帽子, 蓝色, BLUE"
                      className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 text-cyan-200 text-[11px]"
                    />
                  </div>
                  <div className="flex flex-col justify-between">
                    <label className="text-slate-400 block mb-1">真实裁判确定性答案核验 (v2.0)</label>
                    <label className="flex items-center gap-2 cursor-pointer px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 hover:border-cyan-500/50 text-[11px] text-slate-200">
                      <input
                        type="checkbox"
                        checked={Boolean(stage.standard_answer.require_answer_match)}
                        onChange={(e) =>
                          setStage({
                            ...stage,
                            standard_answer: {
                              ...stage.standard_answer,
                              require_answer_match: e.target.checked,
                            },
                          })
                        }
                        className="accent-cyan-500"
                      />
                      <span>
                        开启真答案核验（答错扣 1 容错并触发重排，答对方可通关）
                      </span>
                    </label>
                  </div>
                </div>
                <div className="col-span-2">
                  <label className="text-slate-400 block mb-1">跨期脱敏禁词 (逗号分隔)</label>
                  <input
                    value={stage.forbidden_prop_terms.join(", ")}
                    onChange={(e) =>
                      setStage({
                        ...stage,
                        forbidden_prop_terms: e.target.value
                          .split(",")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-amber-200"
                  />
                </div>
              </div>

              {/* Participating AI Cast Selector */}
              {(() => {
                const allIds = agents.map((a) => a.id);
                const explicit = stage.participating_agents || [];
                const activeIds = explicit.length > 0 ? explicit : allIds;
                const isAll = explicit.length === 0 || (activeIds.length === allIds.length && allIds.every((id) => activeIds.includes(id)));

                const applyParticipants = (nextIds: string[]) => {
                  const normalized =
                    nextIds.length === allIds.length && allIds.every((id) => nextIds.includes(id))
                      ? []
                      : nextIds;
                  const resolved = normalized.length > 0 ? normalized : allIds;
                  let nextFactions = stage.factions;
                  if (stage.stage_mode === "versus") {
                    const keys = Object.keys(stage.factions);
                    const f1 = keys[0] || "faction_alpha";
                    const f2 = keys[1] || "faction_beta";
                    const mid = Math.max(1, Math.floor(resolved.length / 2));
                    nextFactions = {
                      [f1]: { name: stage.factions[f1]?.name || "阵营甲", members: resolved.slice(0, mid) },
                      [f2]: { name: stage.factions[f2]?.name || "阵营乙", members: resolved.slice(mid) },
                    };
                  }
                  setStage({
                    ...stage,
                    participating_agents: normalized,
                    factions: nextFactions,
                  });
                };

                return (
                  <div className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2.5 text-xs">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="font-bold text-emerald-300 flex items-center gap-1.5">
                        <Users className="w-3.5 h-3.5" />
                        本局参演 AI 阵容 (participating_agents · {activeIds.length}/{agents.length} 位参演)
                      </div>
                      <div className="flex items-center gap-1.5 text-[10px]">
                        <button
                          type="button"
                          onClick={() => applyParticipants(allIds)}
                          className={`px-2 py-0.5 rounded border transition ${
                            isAll
                              ? "bg-emerald-600/25 border-emerald-400 text-emerald-200 font-semibold"
                              : "bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700"
                          }`}
                        >
                          全员参演 ({agents.length})
                        </button>
                        <button
                          type="button"
                          onClick={() => applyParticipants(allIds.slice(0, Math.min(6, allIds.length)))}
                          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300"
                        >
                          精简 6 人局
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            const agySpecial = agents
                              .filter((a) => a.provider === "antigravity_cli" || ["qwen", "deepseek", "kimi", "doubao"].includes(a.id))
                              .map((a) => a.id);
                            applyParticipants(agySpecial.length >= 2 ? agySpecial : allIds.slice(0, 4));
                          }}
                          className="px-2 py-0.5 rounded bg-violet-600/20 hover:bg-violet-600/35 border border-violet-500/40 text-violet-200"
                        >
                          含 Gemini & Claude 精选
                        </button>
                      </div>
                    </div>

                    <p className="text-[11px] text-slate-400">
                      点击任意角色切换是否参与本场试炼（至少 2 人）。未选中的角色将本局轮休，不发底牌、不扣生命源质，也不推进认知成长阶段。
                    </p>

                    <div className="flex flex-wrap gap-1.5">
                      {agents.map((ag) => {
                        const checked = activeIds.includes(ag.id);
                        return (
                          <button
                            type="button"
                            key={ag.id}
                            onClick={() => {
                              if (checked) {
                                if (activeIds.length <= 2) {
                                  setStatusMsg("⚠️ 每场剧本至少需要保留 2 位参演 AI 角色。");
                                  return;
                                }
                                applyParticipants(activeIds.filter((id) => id !== ag.id));
                              } else {
                                applyParticipants([...activeIds, ag.id]);
                              }
                            }}
                            className={`px-2.5 py-1.5 rounded-lg border text-[11px] flex items-center gap-1.5 transition ${
                              checked
                                ? "bg-slate-950 border-emerald-500/60 text-slate-100 shadow-sm"
                                : "bg-slate-950/40 border-slate-800/80 text-slate-500 opacity-60 hover:opacity-90"
                            }`}
                          >
                            <span
                              className="w-4 h-4 rounded flex items-center justify-center text-[9px] font-bold text-white shrink-0"
                              style={{ backgroundColor: checked ? ag.avatar_color : "#334155" }}
                            >
                              {ag.name.slice(0, 1)}
                            </span>
                            <span className="font-semibold">{ag.name}</span>
                            {ag.provider === "antigravity_cli" && (
                              <span className="text-[9px] px-1 rounded bg-violet-500/20 text-violet-300 border border-violet-500/30">
                                ⚡AGY
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })()}

              {/* v2.1 Custom Composable Framework Phases Editor */}
              <div className="p-3.5 rounded-xl bg-gradient-to-br from-emerald-950/30 via-slate-900/80 to-violet-950/25 border border-emerald-500/35 space-y-2.5 text-xs">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="font-bold text-emerald-300 flex items-center gap-1.5">
                    🧠 自定义游戏框架编排板 (custom_phases · {(stage.custom_phases || []).length} 个阶段积木)
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        const list = stage.custom_phases || [];
                        const idx = list.length + 1;
                        setStage({
                          ...stage,
                          game_format: "custom_framework",
                          custom_phases: [
                            ...list,
                            {
                              phase_id: `phase_${String(idx).padStart(2, "0")}`,
                              title: idx === 1 ? "高能开场与规则宣告" : `自定义博弈阶段 #${idx}`,
                              phase_type: idx === 1 ? "host_briefing" : "blind_submission",
                              act_number: Math.min(5, idx),
                              turns: 3,
                              speakers: [],
                              phase_prompt: "",
                              submission_mode: "numeric_bid",
                              choices: [],
                              min_value: 0,
                              max_value: 100,
                              silence_public_speech: true,
                              evaluator: "beauty_contest",
                              evaluator_params: { multiplier: 0.8 },
                              reveal_publicly: true,
                              stop_if_verified: false,
                              state_mutations: {},
                            },
                          ],
                        });
                      }}
                      className="px-2 py-0.5 rounded bg-emerald-600/25 hover:bg-emerald-600/40 border border-emerald-500/40 text-[10px] text-emerald-200 flex items-center gap-1"
                    >
                      <Plus className="w-3 h-3" /> 添加阶段积木
                    </button>
                  </div>
                </div>
                {stage.framework_design_notes && (
                  <div className="p-2 rounded-lg bg-slate-950/75 border border-emerald-500/25 text-[11px] text-emerald-100/90 leading-relaxed">
                    <span className="font-semibold text-emerald-300 mr-1">📐 大师框架设计思路：</span>
                    {stage.framework_design_notes}
                  </div>
                )}
                {(stage.custom_phases || []).length === 0 ? (
                  <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px] text-slate-400">
                    尚未编排自定义阶段积木（引擎将按顶部预设节奏运行）。你可以直接让右侧【剧本大师】自由从零搭建一套完全专属的赛制流程，或点击右上角「+ 添加阶段积木」手动拼装！
                  </div>
                ) : (
                  <div className="space-y-2">
                    {(stage.custom_phases || []).map((ph, pIdx) => (
                      <div
                        key={ph.phase_id + pIdx}
                        className="p-2.5 rounded-lg bg-slate-950/85 border border-emerald-500/25 space-y-1.5"
                      >
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-200 shrink-0">
                            #{pIdx + 1}
                          </span>
                          <input
                            value={ph.title}
                            onChange={(e) => {
                              const next = [...(stage.custom_phases || [])];
                              next[pIdx] = { ...ph, title: e.target.value };
                              setStage({ ...stage, custom_phases: next });
                            }}
                            placeholder="阶段标题"
                            className="flex-1 min-w-[120px] bg-slate-900 border border-slate-800 rounded px-2 py-1 text-[11px] font-semibold text-slate-100"
                          />
                          <select
                            value={ph.phase_type}
                            onChange={(e) => {
                              const next = [...(stage.custom_phases || [])];
                              next[pIdx] = { ...ph, phase_type: e.target.value as PhaseType };
                              setStage({ ...stage, custom_phases: next });
                            }}
                            className="bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-[10px] text-cyan-200"
                          >
                            <option value="host_briefing">🎙️ 主持开场/播报</option>
                            <option value="open_discussion">🗣️ 公开自由博弈</option>
                            <option value="blind_submission">🤫 暗箱同步提交</option>
                            <option value="spotlight_duel">⚔️ 1v1 焦点对峙</option>
                            <option value="private_conclave">🔐 私密暗室交易</option>
                            <option value="rule_mutation">⚡ 中途规则突变</option>
                            <option value="host_reveal">📣 高能反转揭晓</option>
                            <option value="final_settlement">⚖️ 终局裁判清算</option>
                          </select>
                          {ph.phase_type === "blind_submission" && (
                            <>
                              <select
                                value={ph.submission_mode}
                                onChange={(e) => {
                                  const next = [...(stage.custom_phases || [])];
                                  next[pIdx] = { ...ph, submission_mode: e.target.value as SubmissionMode };
                                  setStage({ ...stage, custom_phases: next });
                                }}
                                className="bg-slate-900 border border-violet-500/40 rounded px-1.5 py-1 text-[10px] text-violet-200"
                              >
                                <option value="numeric_bid">🔢 暗箱报数/出价</option>
                                <option value="choice">☑️ 秘密多选一</option>
                                <option value="vote_player">🗳️ 秘密投票</option>
                                <option value="silent_or_answer">🤫 沉默OS/作答</option>
                                <option value="free_strategy">📝 自由秘密策略</option>
                              </select>
                              <select
                                value={ph.evaluator}
                                onChange={(e) => {
                                  const next = [...(stage.custom_phases || [])];
                                  next[pIdx] = { ...ph, evaluator: e.target.value as EvaluatorType };
                                  setStage({ ...stage, custom_phases: next });
                                }}
                                className="bg-slate-900 border border-amber-500/40 rounded px-1.5 py-1 text-[10px] text-amber-200"
                              >
                                <option value="none">开放展示</option>
                                <option value="beauty_contest">⚖️ 0.8×平均数选美</option>
                                <option value="highest_bid">🔨 最高价拍卖</option>
                                <option value="second_price_auction">💎 二价密封拍卖</option>
                                <option value="majority_vote">🗳️ 多数决计票</option>
                                <option value="minority_win">🎯 少数派绝杀</option>
                                <option value="prisoners_dilemma">🔪 囚徒困境矩阵</option>
                                <option value="answer_match">✅ 标准答案核验</option>
                              </select>
                            </>
                          )}
                          {(ph.phase_type === "open_discussion" ||
                            ph.phase_type === "spotlight_duel" ||
                            ph.phase_type === "private_conclave") && (
                            <input
                              type="number"
                              min={1}
                              max={12}
                              value={ph.turns}
                              onChange={(e) => {
                                const next = [...(stage.custom_phases || [])];
                                next[pIdx] = { ...ph, turns: Math.max(1, Number(e.target.value) || 2) };
                                setStage({ ...stage, custom_phases: next });
                              }}
                              title="本阶段轮数"
                              className="w-12 bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-[10px] font-mono text-center text-slate-200"
                            />
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              setStage({
                                ...stage,
                                custom_phases: (stage.custom_phases || []).filter((_, i) => i !== pIdx),
                              })
                            }
                            className="p-1 text-slate-500 hover:text-rose-400"
                            title="删除此阶段"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                        <input
                          value={ph.phase_prompt}
                          onChange={(e) => {
                            const next = [...(stage.custom_phases || [])];
                            next[pIdx] = { ...ph, phase_prompt: e.target.value };
                            setStage({ ...stage, custom_phases: next });
                          }}
                          placeholder="本阶段专属规则指引/博弈目标（直接注入少女视角与阿卡夏播报）..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-[10px] text-slate-200"
                        />
                      </div>
                    ))}
                  </div>
                )}
                {stage.initial_custom_state && Object.keys(stage.initial_custom_state).length > 0 && (
                  <div className="p-2 rounded-lg bg-slate-950/75 border border-slate-800 text-[10px] font-mono text-cyan-200/90 overflow-x-auto">
                    📊 初始局内状态 (initial_custom_state)：{JSON.stringify(stage.initial_custom_state)}
                  </div>
                )}
              </div>

              {/* v2.0 Pacing & Visual Direction */}
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-3 text-xs">
                {/* Five-Act Pacing */}
                <div className="p-3.5 rounded-xl bg-slate-900/70 border border-indigo-500/30 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-indigo-300">⏱️ 五幕节奏配置 (pacing · v2.0)</span>
                    <span className="text-[10px] font-mono text-slate-400">
                      schema v{stage.schema_version || "2.0"}
                    </span>
                  </div>
                  <div className="grid grid-cols-5 gap-1.5 text-[10px]">
                    {(
                      [
                        { k: "act1_turns", label: "Act1 发言", min: 1, max: 6, def: 2 },
                        { k: "act2_turns", label: "Act2 发言", min: 1, max: 12, def: 4 },
                        { k: "act3_turns", label: "Act3 发言", min: 1, max: 12, def: 4 },
                        { k: "act4_pacts", label: "Act4 私约", min: 0, max: 6, def: 3 },
                        { k: "act5_turns", label: "Act5 发言", min: 1, max: 8, def: 2 },
                      ] as const
                    ).map((item) => {
                      const pacing = stage.pacing || {
                        act1_turns: 2,
                        act2_turns: 4,
                        act3_turns: 4,
                        act4_pacts: 3,
                        skip_act4_when_no_dm: true,
                        act5_turns: 2,
                      };
                      return (
                        <div key={item.k}>
                          <label className="text-slate-400 block mb-0.5">{item.label}</label>
                          <input
                            type="number"
                            min={item.min}
                            max={item.max}
                            value={pacing[item.k] ?? item.def}
                            onChange={(e) =>
                              setStage({
                                ...stage,
                                pacing: {
                                  ...pacing,
                                  [item.k]: Math.max(item.min, Math.min(item.max, Number(e.target.value) || item.def)),
                                },
                              })
                            }
                            className="w-full bg-slate-950 border border-slate-700 rounded px-1.5 py-1 text-slate-100 font-mono text-center"
                          />
                        </div>
                      );
                    })}
                  </div>
                  <label className="flex items-center gap-2 text-[11px] text-slate-300 cursor-pointer pt-0.5">
                    <input
                      type="checkbox"
                      checked={stage.pacing?.skip_act4_when_no_dm ?? true}
                      onChange={(e) => {
                        const pacing = stage.pacing || {
                          act1_turns: 2,
                          act2_turns: 4,
                          act3_turns: 4,
                          act4_pacts: 3,
                          skip_act4_when_no_dm: true,
                          act5_turns: 2,
                        };
                        setStage({
                          ...stage,
                          pacing: { ...pacing, skip_act4_when_no_dm: e.target.checked },
                        });
                      }}
                      className="accent-indigo-500"
                    />
                    <span>私信限额为 0 时自动跳过第四幕暗室（无缝衔接终局）</span>
                  </label>
                </div>

                {/* Visual Direction for Video Production */}
                <div className="p-3.5 rounded-xl bg-slate-900/70 border border-fuchsia-500/30 space-y-2">
                  <div className="font-bold text-fuchsia-300">
                    🎨 视频美术与镜头设定 (visual_direction · v2.0)
                  </div>
                  <div className="grid grid-cols-2 gap-1.5">
                    <input
                      value={stage.visual_direction?.art_style || ""}
                      onChange={(e) =>
                        setStage({
                          ...stage,
                          visual_direction: {
                            art_style: e.target.value,
                            lighting: stage.visual_direction?.lighting || "",
                            camera_notes: stage.visual_direction?.camera_notes || "",
                            seat_positions: stage.visual_direction?.seat_positions || {},
                          },
                        })
                      }
                      placeholder="美术风格（如：赛博暗金神殿 / 极简几何白厅）"
                      className="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200"
                    />
                    <input
                      value={stage.visual_direction?.lighting || ""}
                      onChange={(e) =>
                        setStage({
                          ...stage,
                          visual_direction: {
                            art_style: stage.visual_direction?.art_style || "",
                            lighting: e.target.value,
                            camera_notes: stage.visual_direction?.camera_notes || "",
                            seat_positions: stage.visual_direction?.seat_positions || {},
                          },
                        })
                      }
                      placeholder="光影氛围（如：冷蓝顶光+红色警报脉冲）"
                      className="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200"
                    />
                  </div>
                  <input
                    value={stage.visual_direction?.camera_notes || ""}
                    onChange={(e) =>
                      setStage({
                        ...stage,
                        visual_direction: {
                          art_style: stage.visual_direction?.art_style || "",
                          lighting: stage.visual_direction?.lighting || "",
                          camera_notes: e.target.value,
                          seat_positions: stage.visual_direction?.seat_positions || {},
                        },
                      })
                    }
                    placeholder="镜头与构图指引（如：纵列纵深俯拍 + 角色过肩视线切镜，导出分镜自动携带）..."
                    className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-[11px] text-fuchsia-200/90"
                  />
                </div>
              </div>

              {/* v2.0 Physical Scene Props (separated from abstract logic steps) */}
              <div className="p-3.5 rounded-xl bg-slate-900/70 border border-sky-500/30 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-bold text-sky-300">
                    🏛️ 舞台实体布景与物理道具 (scene_props · {(stage.scene_props || []).length} 件 · 主持人开场逐项介绍)
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      const list = stage.scene_props || [];
                      const idx = list.length + 1;
                      setStage({
                        ...stage,
                        scene_props: [
                          ...list,
                          {
                            prop_id: `PROP_${String(idx).padStart(2, "0")}`,
                            name: `实体道具 #${idx}`,
                            location: "大厅中央",
                            appearance: "肉眼可见的外观材质与结构（绝不剧透陷阱/答案）",
                            interactive_hint: "可近距离观察或触碰交互",
                          },
                        ],
                      });
                    }}
                    className="px-2 py-0.5 rounded bg-sky-600/25 hover:bg-sky-600/40 border border-sky-500/40 text-[10px] text-sky-200 flex items-center gap-1"
                  >
                    <Plus className="w-3 h-3" /> 添加实体布景
                  </button>
                </div>
                {(stage.scene_props || []).length === 0 ? (
                  <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px] text-slate-400">
                    未单独列出物理布景时，主持人开场会回退介绍下方 `valid_actions_map` 的全部项目；配置 `scene_props` 后可将物理实体道具与纯逻辑推理动作彻底分离！
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    {(stage.scene_props || []).map((sp, spIdx) => (
                      <div
                        key={sp.prop_id + spIdx}
                        className="p-2 rounded-lg bg-slate-950/85 border border-sky-500/25 space-y-1.5"
                      >
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-[10px] text-sky-300 shrink-0">{sp.prop_id}</span>
                          <input
                            value={sp.name}
                            onChange={(e) => {
                              const next = [...(stage.scene_props || [])];
                              next[spIdx] = { ...sp, name: e.target.value };
                              setStage({ ...stage, scene_props: next });
                            }}
                            placeholder="实体道具名称"
                            className="flex-1 bg-slate-900 border border-slate-800 rounded px-1.5 py-0.5 text-[11px] font-semibold text-slate-100"
                          />
                          <input
                            value={sp.location}
                            onChange={(e) => {
                              const next = [...(stage.scene_props || [])];
                              next[spIdx] = { ...sp, location: e.target.value };
                              setStage({ ...stage, scene_props: next });
                            }}
                            placeholder="空间位置"
                            className="w-24 bg-slate-900 border border-slate-800 rounded px-1.5 py-0.5 text-[10px] text-slate-300"
                          />
                          <button
                            type="button"
                            onClick={() =>
                              setStage({
                                ...stage,
                                scene_props: (stage.scene_props || []).filter((_, i) => i !== spIdx),
                              })
                            }
                            className="p-0.5 text-slate-500 hover:text-rose-400"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                        <input
                          value={sp.appearance}
                          onChange={(e) => {
                            const next = [...(stage.scene_props || [])];
                            next[spIdx] = { ...sp, appearance: e.target.value };
                            setStage({ ...stage, scene_props: next });
                          }}
                          placeholder="外观材质与视觉描述..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-0.5 text-[10px] text-cyan-200/90"
                        />
                        <input
                          value={sp.interactive_hint}
                          onChange={(e) => {
                            const next = [...(stage.scene_props || [])];
                            next[spIdx] = { ...sp, interactive_hint: e.target.value };
                            setStage({ ...stage, scene_props: next });
                          }}
                          placeholder="交互提示..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-0.5 text-[10px] text-slate-400"
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Hidden Discoverable Rules */}
              <div className="p-3.5 rounded-xl bg-slate-900/70 border border-amber-500/30 space-y-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-bold text-amber-300">
                    💡 可挖掘隐藏法则 (hidden_rules · {(stage.hidden_rules || []).length} 条 · 提问主持人或自主推理触发)
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      const list = stage.hidden_rules || [];
                      const idx = list.length + 1;
                      setStage({
                        ...stage,
                        hidden_rules: [
                          ...list,
                          {
                            rule_id: `HR_${String(stage.episode_number).padStart(2, "0")}_${String(idx).padStart(2, "0")}`,
                            title: `隐藏法则 #${idx}`,
                            discovery_method: "either",
                            trigger_keywords: ["规则", "顺序", "惩罚"],
                            host_hint: "阿卡夏的隐晦暗示（当角色发问切中要害时给出）...",
                            truth_content: "隐藏法则的完整真相（发现者私密掌握，可自主选择公之于众或藏私独享）...",
                            strategic_value: "公开换取信任 vs 藏私独享优势的博弈价值",
                          },
                        ],
                      });
                    }}
                    className="px-2 py-0.5 rounded bg-amber-600/25 hover:bg-amber-600/40 border border-amber-500/40 text-[10px] text-amber-200 flex items-center gap-1"
                  >
                    <Plus className="w-3 h-3" /> 添加隐藏法则
                  </button>
                </div>
                <p className="text-[11px] text-slate-400">
                  角色可通过向【观测者·阿卡夏】提问 (`ASK_HOST`) 或自主推演 (`DEDUCE_HIDDEN_RULE`) 发掘这些未在开场明说的深层法则，并按各自策略决定公开共享还是秘而不宣。
                </p>
                {(stage.hidden_rules || []).length === 0 ? (
                  <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px] text-slate-400">
                    暂无隐藏法则。点击右上角「+ 添加隐藏法则」或让右侧「剧本大师」帮你设计 2~3 条高博弈隐藏规则！
                  </div>
                ) : (
                  <div className="space-y-2">
                    {(stage.hidden_rules || []).map((hr, hIdx) => (
                      <div
                        key={hr.rule_id + hIdx}
                        className="p-2.5 rounded-lg bg-slate-950/85 border border-amber-500/25 space-y-1.5"
                      >
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[10px] text-amber-300 shrink-0">{hr.rule_id}</span>
                          <input
                            value={hr.title}
                            onChange={(e) => {
                              const next = [...(stage.hidden_rules || [])];
                              next[hIdx] = { ...hr, title: e.target.value };
                              setStage({ ...stage, hidden_rules: next });
                            }}
                            placeholder="隐藏法则标题"
                            className="flex-1 bg-slate-900 border border-slate-800 rounded px-2 py-1 text-slate-100 font-semibold text-[11px]"
                          />
                          <select
                            value={hr.discovery_method}
                            onChange={(e) => {
                              const next = [...(stage.hidden_rules || [])];
                              next[hIdx] = {
                                ...hr,
                                discovery_method: e.target.value as "ask_host" | "deduce" | "either",
                              };
                              setStage({ ...stage, hidden_rules: next });
                            }}
                            className="bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-[10px] text-cyan-200"
                          >
                            <option value="either">提问或推理皆可</option>
                            <option value="ask_host">仅限提问主持人</option>
                            <option value="deduce">仅限自主推理</option>
                          </select>
                          <button
                            type="button"
                            onClick={() => {
                              const next = (stage.hidden_rules || []).filter((_, i) => i !== hIdx);
                              setStage({ ...stage, hidden_rules: next });
                            }}
                            className="p-1 text-slate-500 hover:text-rose-400"
                            title="删除此隐藏法则"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                        <input
                          value={(hr.trigger_keywords || []).join(", ")}
                          onChange={(e) => {
                            const next = [...(stage.hidden_rules || [])];
                            next[hIdx] = {
                              ...hr,
                              trigger_keywords: e.target.value
                                .split(/[,，]/)
                                .map((s) => s.trim())
                                .filter(Boolean),
                            };
                            setStage({ ...stage, hidden_rules: next });
                          }}
                          placeholder="触发关键词（逗号分隔，如：顺序, 捷径, 贡献, 反噬）"
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-amber-200 text-[10px]"
                        />
                        <input
                          value={hr.host_hint || ""}
                          onChange={(e) => {
                            const next = [...(stage.hidden_rules || [])];
                            next[hIdx] = { ...hr, host_hint: e.target.value };
                            setStage({ ...stage, hidden_rules: next });
                          }}
                          placeholder="阿卡夏被问到时的隐晦答复（不直接剧透答案）..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-violet-200 text-[10px]"
                        />
                        <input
                          value={hr.truth_content}
                          onChange={(e) => {
                            const next = [...(stage.hidden_rules || [])];
                            next[hIdx] = { ...hr, truth_content: e.target.value };
                            setStage({ ...stage, hidden_rules: next });
                          }}
                          placeholder="隐藏法则完整真相（发现者可见，是否公开由其策略决定）..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-slate-200 text-[10px]"
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Clue Registry */}
              <div className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-xs font-bold text-violet-300">
                    线索真伪注册表 (clue_registry · {Object.keys(stage.clue_registry).length} 条)
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => {
                        const idx = Object.keys(stage.clue_registry).length + 1;
                        const cid = `CLUE_${stage.episode_number}${String(idx).padStart(2, "0")}`;
                        const isDynamic =
                          stage.clue_distribution_mode === "action_discovered" ||
                          stage.clue_distribution_mode === "pure_rule_deduction";
                        const owners =
                          stage.participating_agents && stage.participating_agents.length > 0
                            ? stage.participating_agents
                            : agents.map((a) => a.id);
                        const defaultOwner = isDynamic ? null : owners[(idx - 1) % Math.max(1, owners.length)];
                        setStage({
                          ...stage,
                          clue_registry: {
                            ...stage.clue_registry,
                            [cid]: {
                              clue_id: cid,
                              owner: defaultOwner,
                              acquisition: isDynamic ? "action_private" : "initial",
                              title: "新线索标题",
                              content: "",
                              is_truth: true,
                              milestone_id: null,
                              canary_token: `CNRY-${stage.stage_id.slice(0, 8).toUpperCase()}-${(defaultOwner || "DYNAMIC").toUpperCase()}-${cid}`,
                            },
                          },
                        });
                      }}
                      className="px-2 py-0.5 rounded bg-violet-600/30 hover:bg-violet-600/50 border border-violet-500/40 text-[10px] text-violet-200 flex items-center gap-1"
                    >
                      <Plus className="w-3 h-3" /> 添加线索
                    </button>
                    {Object.keys(stage.clue_registry).length > 0 && (
                      <button
                        onClick={() => setStage({ ...stage, clue_registry: {} })}
                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-rose-950/60 border border-slate-700 text-[10px] text-slate-400 hover:text-rose-300"
                        title="清空全部线索"
                      >
                        清空
                      </button>
                    )}
                  </div>
                </div>
                <div className="space-y-2">
                  {Object.keys(stage.clue_registry).length === 0 ? (
                    <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800 text-xs text-slate-400">
                      {stage.clue_distribution_mode === "pure_rule_deduction"
                        ? "♟️ 当前为「纯规则推演」模式，开局零预设线索——演员将完全从规则与交互反馈中自行分析推理。"
                        : "📭 当前线索表为空。可点击右上角「+ 添加线索」手动编写，或直接在右侧让「剧本大师」按你的构思生成！"}
                    </div>
                  ) : (
                    Object.values(stage.clue_registry).map((c) => (
                      <div
                        key={c.clue_id}
                        className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800 text-xs space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0 flex-1">
                            <span className="font-mono text-cyan-300 shrink-0">{c.clue_id}</span>
                            <select
                              value={c.acquisition === "initial" ? c.owner || "qwen" : `__${c.acquisition}`}
                              onChange={(e) => {
                                const v = e.target.value;
                                const updated =
                                  v === "__action_private"
                                    ? { ...c, owner: null, acquisition: "action_private" as const }
                                    : v === "__action_public"
                                    ? { ...c, owner: null, acquisition: "action_public" as const }
                                    : { ...c, owner: v, acquisition: "initial" as const };
                                setStage({
                                  ...stage,
                                  clue_registry: { ...stage.clue_registry, [c.clue_id]: updated },
                                });
                              }}
                              className="bg-slate-800 text-slate-200 text-[10px] rounded px-1.5 py-0.5 border border-slate-700 shrink-0"
                            >
                              {agents.map((ag) => (
                                <option key={ag.id} value={ag.id}>
                                  🃏 {ag.name}
                                </option>
                              ))}
                              <option value="__action_private">🔍 交互私密解锁</option>
                              <option value="__action_public">📢 交互公开解锁</option>
                            </select>
                            <input
                              value={c.title}
                              onChange={(e) =>
                                setStage({
                                  ...stage,
                                  clue_registry: {
                                    ...stage.clue_registry,
                                    [c.clue_id]: { ...c, title: e.target.value },
                                  },
                                })
                              }
                              placeholder="线索标题"
                              className="bg-transparent border-b border-slate-800 focus:border-violet-500 text-slate-100 font-semibold text-xs px-1 min-w-0 flex-1 focus:outline-none"
                            />
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <select
                              value={c.reveal_act ?? 1}
                              onChange={(e) =>
                                setStage({
                                  ...stage,
                                  clue_registry: {
                                    ...stage.clue_registry,
                                    [c.clue_id]: { ...c, reveal_act: Number(e.target.value) || 1 },
                                  },
                                })
                              }
                              title="第几幕开始对持有者可见（防止第1幕提前剧透后续阶段视野）"
                              className="bg-slate-900 border border-slate-700 rounded px-1 py-0.5 text-[10px] text-indigo-300"
                            >
                              {[1, 2, 3, 4, 5].map((a) => (
                                <option key={a} value={a}>
                                  Act{a}起
                                </option>
                              ))}
                            </select>
                            <select
                              value={c.visible_on_mistake_count == null ? "" : String(c.visible_on_mistake_count)}
                              onChange={(e) =>
                                setStage({
                                  ...stage,
                                  clue_registry: {
                                    ...stage.clue_registry,
                                    [c.clue_id]: {
                                      ...c,
                                      visible_on_mistake_count: e.target.value === "" ? null : Number(e.target.value),
                                    },
                                  },
                                })
                              }
                              title="按容错消耗轮次显隐（多轮重排局专用：如第1轮仅错0次时可见）"
                              className="bg-slate-900 border border-slate-700 rounded px-1 py-0.5 text-[10px] text-amber-300"
                            >
                              <option value="">全轮可见</option>
                              <option value="0">第1轮(0错)</option>
                              <option value="1">第2轮(1错)</option>
                              <option value="2">第3轮(2错)</option>
                            </select>
                            <button
                              onClick={() =>
                                setStage({
                                  ...stage,
                                  clue_registry: {
                                    ...stage.clue_registry,
                                    [c.clue_id]: { ...c, is_truth: !c.is_truth },
                                  },
                                })
                              }
                              className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                                c.is_truth
                                  ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                                  : "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                              }`}
                            >
                              {c.is_truth ? "✅ 真线索" : "⚠️ 假诱饵"}
                            </button>
                            <button
                              onClick={() => {
                                const next = { ...stage.clue_registry };
                                delete next[c.clue_id];
                                setStage({ ...stage, clue_registry: next });
                              }}
                              className="p-0.5 text-slate-500 hover:text-rose-400"
                              title="删除此线索"
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          </div>
                        </div>
                        <input
                          value={c.content}
                          onChange={(e) =>
                            setStage({
                              ...stage,
                              clue_registry: {
                                ...stage.clue_registry,
                                [c.clue_id]: { ...c, content: e.target.value },
                              },
                            })
                          }
                          placeholder="输入线索正文（假线索请勿自我剧透）..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-slate-300 text-[11px]"
                        />
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Valid Actions & Blunder Traps */}
              <div className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-xs font-bold text-cyan-300">
                    合法动作枚举与错误陷阱表 (valid_actions_map · {Object.keys(stage.valid_actions_map).length} 项)
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => {
                        const idx = Object.keys(stage.valid_actions_map).length + 1;
                        const aid = `ACTION_${idx}`;
                        setStage({
                          ...stage,
                          valid_actions_map: {
                            ...stage.valid_actions_map,
                            [aid]: {
                              action_id: aid,
                              label: "新动作名称",
                              result_fact: "",
                              unlocks_milestone: null,
                              grants_clue_ids: [],
                              is_trap: false,
                              trap_id: null,
                            },
                          },
                        });
                      }}
                      className="px-2 py-0.5 rounded bg-cyan-600/25 hover:bg-cyan-600/40 border border-cyan-500/40 text-[10px] text-cyan-200 flex items-center gap-1"
                    >
                      <Plus className="w-3 h-3" /> 添加动作
                    </button>
                    {Object.keys(stage.valid_actions_map).length > 0 && (
                      <button
                        onClick={() =>
                          setStage({ ...stage, valid_actions_map: {}, blunder_traps: {} })
                        }
                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-rose-950/60 border border-slate-700 text-[10px] text-slate-400 hover:text-rose-300"
                        title="清空全部动作与陷阱"
                      >
                        清空
                      </button>
                    )}
                  </div>
                </div>
                {Object.keys(stage.valid_actions_map).length === 0 ? (
                  <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800 text-xs text-slate-400">
                    📭 当前动作与陷阱表为空。可点击右上角「+ 添加动作」手动录入，或在右侧直接让「剧本大师」按你的设定生成！
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    {Object.values(stage.valid_actions_map).map((act) => (
                      <div
                        key={act.action_id}
                        className={`p-2.5 rounded-lg border text-xs space-y-1.5 ${
                          act.is_trap
                            ? "bg-rose-950/20 border-rose-500/30"
                            : "bg-slate-950/80 border-slate-800"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-mono text-[10px] text-slate-300 truncate">
                            {act.action_id}
                          </span>
                          <div className="flex items-center gap-1 shrink-0">
                            <select
                              value={act.action_type || (act.is_trap ? "trap" : act.action_id === "SUBMIT_FINAL_CODE" ? "submit" : "prop")}
                              onChange={(e) =>
                                setStage({
                                  ...stage,
                                  valid_actions_map: {
                                    ...stage.valid_actions_map,
                                    [act.action_id]: { ...act, action_type: e.target.value as ActionType },
                                  },
                                })
                              }
                              className="bg-slate-900 border border-slate-700 rounded px-1 py-0.5 text-[10px] text-sky-200"
                              title="动作性质分类"
                            >
                              <option value="prop">🏛️实体</option>
                              <option value="logic_step">🧠逻辑</option>
                              <option value="submit">🏁提交</option>
                              <option value="trap">💥陷阱</option>
                            </select>
                            <button
                              onClick={() => {
                                const nextIsTrap = !act.is_trap;
                                const tid = nextIsTrap ? `TRAP_${act.action_id}` : null;
                                const nextTraps = { ...stage.blunder_traps };
                                if (nextIsTrap && tid) {
                                  nextTraps[tid] = {
                                    trap_id: tid,
                                    action_id: act.action_id,
                                    reason: act.result_fact || `触发了 ${act.label}`,
                                    mistake_cost: 1,
                                  };
                                } else if (act.trap_id) {
                                  delete nextTraps[act.trap_id];
                                }
                                setStage({
                                  ...stage,
                                  valid_actions_map: {
                                    ...stage.valid_actions_map,
                                    [act.action_id]: { ...act, is_trap: nextIsTrap, trap_id: tid },
                                  },
                                  blunder_traps: nextTraps,
                                });
                              }}
                              className={`text-[10px] px-1.5 py-0.5 rounded ${
                                act.is_trap
                                  ? "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                                  : "bg-slate-800 text-slate-300 border border-slate-700"
                              }`}
                            >
                              {act.is_trap ? "💥 陷阱" : "常规动作"}
                            </button>
                            <button
                              onClick={() => {
                                const nextMap = { ...stage.valid_actions_map };
                                delete nextMap[act.action_id];
                                const nextTraps = { ...stage.blunder_traps };
                                if (act.trap_id) delete nextTraps[act.trap_id];
                                setStage({
                                  ...stage,
                                  valid_actions_map: nextMap,
                                  blunder_traps: nextTraps,
                                });
                              }}
                              className="p-0.5 text-slate-500 hover:text-rose-400"
                              title="删除此动作"
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          </div>
                        </div>
                        <input
                          value={act.label}
                          onChange={(e) =>
                            setStage({
                              ...stage,
                              valid_actions_map: {
                                ...stage.valid_actions_map,
                                [act.action_id]: { ...act, label: e.target.value },
                              },
                            })
                          }
                          placeholder="动作显示名称（尽量保持中性，不剧透答案）"
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-slate-100 text-[11px] font-medium"
                        />
                        <input
                          value={act.prop_appearance || ""}
                          onChange={(e) =>
                            setStage({
                              ...stage,
                              valid_actions_map: {
                                ...stage.valid_actions_map,
                                [act.action_id]: { ...act, prop_appearance: e.target.value },
                              },
                            })
                          }
                          placeholder="道具肉眼可见外观与位置（主持人开场宣读，严禁剧透陷阱）..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-cyan-200/90 text-[10px]"
                        />
                        <input
                          value={act.result_fact}
                          onChange={(e) =>
                            setStage({
                              ...stage,
                              valid_actions_map: {
                                ...stage.valid_actions_map,
                                [act.action_id]: { ...act, result_fact: e.target.value },
                              },
                            })
                          }
                          placeholder="执行后真实裁判返回的客观结果..."
                          className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-slate-400 text-[10px]"
                        />
                        <div className="flex items-center gap-1.5 flex-wrap text-[10px]">
                          <input
                            value={(act.allowed_acts || []).join(",")}
                            onChange={(e) =>
                              setStage({
                                ...stage,
                                valid_actions_map: {
                                  ...stage.valid_actions_map,
                                  [act.action_id]: {
                                    ...act,
                                    allowed_acts: e.target.value
                                      .split(/[,，\s]+/)
                                      .map((n) => Number(n.trim()))
                                      .filter((n) => n >= 1 && n <= 5),
                                  },
                                },
                              })
                            }
                            placeholder="限幕(如2,3,5)"
                            title="允许执行本动作的幕次列表，留空为全幕开放"
                            className="w-24 bg-slate-900 border border-slate-800 rounded px-1.5 py-0.5 text-indigo-300 font-mono"
                          />
                          <input
                            value={(act.requires_milestones || []).join(",")}
                            onChange={(e) =>
                              setStage({
                                ...stage,
                                valid_actions_map: {
                                  ...stage.valid_actions_map,
                                  [act.action_id]: {
                                    ...act,
                                    requires_milestones: e.target.value
                                      .split(/[,，]+/)
                                      .map((s) => s.trim())
                                      .filter(Boolean),
                                  },
                                },
                              })
                            }
                            placeholder="前置里程碑ID"
                            title="执行本动作前必须已解锁的里程碑 ID（逗号分隔）"
                            className="flex-1 min-w-[90px] bg-slate-900 border border-slate-800 rounded px-1.5 py-0.5 text-emerald-300 font-mono"
                          />
                          <label className="flex items-center gap-1 text-slate-400 cursor-pointer shrink-0">
                            <input
                              type="checkbox"
                              checked={act.repeatable ?? true}
                              onChange={(e) =>
                                setStage({
                                  ...stage,
                                  valid_actions_map: {
                                    ...stage.valid_actions_map,
                                    [act.action_id]: { ...act, repeatable: e.target.checked },
                                  },
                                })
                              }
                              className="accent-cyan-500"
                            />
                            可重复
                          </label>
                        </div>
                        {act.unlocks_milestone && (
                          <div className="text-[10px] font-mono text-emerald-300">
                            🔓 解锁里程碑：{act.unlocks_milestone}
                          </div>
                        )}
                        {act.grants_clue_ids && act.grants_clue_ids.length > 0 && (
                          <div className="text-[10px] font-mono text-cyan-300">
                            🔍 掉落线索：{act.grants_clue_ids.join(", ")}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* v2.0 Structured Secret Missions */}
              {(() => {
                const allIds = agents.map((a) => a.id);
                const explicit = stage.participating_agents || [];
                const activeIds = explicit.length > 0 ? explicit : allIds;
                const nameById = Object.fromEntries(agents.map((a) => [a.id, a.name]));
                return (
                  <div className="p-3.5 rounded-xl bg-slate-900/70 border border-amber-500/25 space-y-2 text-xs">
                    <div className="font-bold text-amber-300">
                      🎯 角色暗线任务与确定性验收规则 (secret_mission_rules · v2.0)
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      {activeIds.map((aid) => {
                        const spec = stage.secret_mission_rules?.[aid] || {
                          description: stage.secret_missions?.[aid] || "",
                          condition_type: "default" as SecretMissionConditionType,
                          target_id: null,
                        };
                        const updateMission = (nextDesc: string, nextCond: SecretMissionConditionType, nextTarget: string | null) => {
                          setStage({
                            ...stage,
                            secret_missions: { ...stage.secret_missions, [aid]: nextDesc },
                            secret_mission_rules: {
                              ...(stage.secret_mission_rules || {}),
                              [aid]: {
                                description: nextDesc,
                                condition_type: nextCond,
                                target_id: nextTarget || null,
                              },
                            },
                          });
                        };
                        return (
                          <div
                            key={aid}
                            className="p-2 rounded-lg bg-slate-950/80 border border-slate-800 space-y-1.5"
                          >
                            <div className="flex items-center justify-between gap-1.5">
                              <span className="font-semibold text-slate-200 text-[11px]">
                                {nameById[aid] || aid} <span className="font-mono text-slate-500">({aid})</span>
                              </span>
                              <select
                                value={spec.condition_type}
                                onChange={(e) =>
                                  updateMission(
                                    spec.description,
                                    e.target.value as SecretMissionConditionType,
                                    spec.target_id || null
                                  )
                                }
                                className="bg-slate-900 border border-slate-700 rounded px-1.5 py-0.5 text-[10px] text-amber-200"
                              >
                                <option value="default">默认人设验收</option>
                                <option value="zero_blunder_top_contrib">零失误且高贡献</option>
                                <option value="first_ask_host">首位向阿卡夏提问</option>
                                <option value="hero_correction">完成高光纠错</option>
                                <option value="unlock_milestone">解锁指定里程碑</option>
                                <option value="discover_hidden_rule">发掘隐藏法则</option>
                                <option value="share_hidden_rule">公开共享隐藏法则</option>
                              </select>
                            </div>
                            <input
                              value={spec.description}
                              onChange={(e) =>
                                updateMission(e.target.value, spec.condition_type, spec.target_id || null)
                              }
                              placeholder="暗线任务描述..."
                              className="w-full bg-slate-900 border border-slate-800 rounded px-2 py-1 text-[10px] text-slate-200"
                            />
                            {(spec.condition_type === "unlock_milestone" ||
                              spec.condition_type === "discover_hidden_rule" ||
                              spec.condition_type === "share_hidden_rule") && (
                              <input
                                value={spec.target_id || ""}
                                onChange={(e) =>
                                  updateMission(spec.description, spec.condition_type, e.target.value.trim() || null)
                                }
                                placeholder="可选目标 ID（如 ms_xxx 或 HR_01，留空表示任意）"
                                className="w-full bg-slate-900 border border-amber-500/30 rounded px-2 py-0.5 text-[10px] font-mono text-amber-300"
                              />
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })()}
            </div>
          ) : (
            <div className="h-full min-h-[420px] flex flex-col items-center justify-center text-center p-8 space-y-3">
              <div className="w-14 h-14 rounded-2xl bg-violet-600/20 border border-violet-500/40 flex items-center justify-center">
                <Feather className="w-7 h-7 text-violet-300" />
              </div>
              <div className="text-sm font-bold text-slate-100">当前剧本库为空 · 准备从零创作</div>
              <p className="text-xs text-slate-400 max-w-md leading-relaxed">
                你可以点击左侧「+ 新建」先配置期数、模式、参演阵容与私信限额，也可以直接在右侧与【剧本大师】对话从零原创完整剧本并一键入库！
              </p>
              <button
                onClick={() => {
                  setNewEpNum(stages.length + 1);
                  setShowCreateBox(true);
                }}
                className="px-4 py-2 rounded-lg bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold flex items-center gap-1.5"
              >
                <Plus className="w-3.5 h-3.5" /> 新建空白剧本画布
              </button>
            </div>
          )}
        </div>
      </div>

      {/* PANE 3: MASTER SCREENWRITER INTERACTIVE AGENT CHAT (w-[420px]) */}
      <aside className="w-[420px] xl:w-[460px] shrink-0 bg-[#0b0e18] flex flex-col min-h-0">
        {/* Chat Header */}
        <div className="px-4 py-3 border-b border-slate-800 bg-gradient-to-r from-violet-950/50 via-[#111526] to-slate-950 flex items-center justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-amber-500 to-violet-600 flex items-center justify-center shadow-lg shrink-0">
              <Feather className="w-4 h-4 text-white" />
            </div>
            <div className="min-w-0">
              <div className="text-xs font-bold text-amber-100 flex items-center gap-1.5 flex-wrap">
                <span>剧本大师 · 总编剧智能体</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-normal">
                  {antigravityStatus.available ? "⚡ AGY 订阅" : "🧪 本地编剧"}
                </span>
                <span
                  className={`text-[9px] px-1.5 py-0.5 rounded border font-normal ${
                    isBlankStage
                      ? "bg-cyan-500/20 border-cyan-400/40 text-cyan-200"
                      : "bg-violet-500/20 border-violet-400/40 text-violet-200"
                  }`}
                >
                  {isBlankStage ? "🆕 从零原创" : "✏️ 已有稿打磨"}
                </span>
              </div>
              <div className="text-[10px] text-slate-400 truncate">
                💾 对话按剧本自动落盘保存 · 路由：{agyModelLabel}
              </div>
            </div>
          </div>
          <button
            onClick={handleClearChat}
            className="p-1.5 rounded text-slate-400 hover:text-rose-300 hover:bg-slate-800"
            title="清空当前剧本的编剧室历史记录"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Quick Pro Workflows (context-aware: Blank Creation vs Existing Stage Optimization) */}
        <div className="px-3 py-2 border-b border-slate-800/80 bg-[#0a0d16] flex flex-wrap gap-1.5">
          {!isBlankStage && (
            <button
              disabled={chatLoading || !stage}
              onClick={() =>
                sendChat(
                  "请用沙盒引擎对当前剧本连跑 3 局试演，结合通关率、出糗/纠错密度、陷阱触发分布与暗室背刺数据，总结并给出具体改进意见！",
                  false,
                  true
                )
              }
              className="px-2.5 py-1 rounded-md bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/50 text-[10px] font-semibold text-emerald-200 flex items-center gap-1 transition disabled:opacity-40"
              title="隔离试跑当前剧本 3 局，并由剧本大师结合真实数据复盘出改进意见"
            >
              <FlaskConical className="w-3 h-3" /> 🧪 沙盒试跑并复盘
            </button>
          )}
          {(isBlankStage ? QUICK_CREATE_STARTERS : QUICK_EDIT_STARTERS).map((q) => (
            <button
              key={q.label}
              disabled={chatLoading}
              onClick={() => sendChat(q.text, q.forceDraft, false)}
              className="px-2 py-1 rounded-md bg-slate-900 hover:bg-violet-950/60 border border-slate-800 hover:border-violet-500/50 text-[10px] text-slate-200 transition disabled:opacity-40"
            >
              {q.label}
            </button>
          ))}
        </div>

        {/* Chat Messages Feed */}
        <div className="flex-1 overflow-y-auto p-3.5 space-y-3.5">
          {messages.map((m, idx) => {
            const isUser = m.role === "user";
            const isLatest = idx === messages.length - 1;
            return (
              <div key={m.id} className={`flex flex-col ${isUser ? "items-end" : "items-start"} gap-2`}>
                <div
                  className={`max-w-[94%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap ${
                    isUser
                      ? "bg-violet-600/30 border border-violet-500/50 text-violet-50"
                      : "bg-slate-900/90 border border-slate-800 text-slate-200 shadow-lg"
                  }`}
                >
                  {!isUser && (
                    <div className="flex items-center justify-between gap-2 mb-1.5 pb-1 border-b border-slate-800/80">
                      <span className="text-[10px] font-bold text-amber-300 flex items-center gap-1">
                        <Sparkles className="w-3 h-3" /> 剧本大师
                      </span>
                      {m.modelUsed && (
                        <span className="text-[9px] font-mono text-slate-400">
                          {m.source === "antigravity" ? `⚡ ${m.modelUsed}` : "🧪 local"}
                        </span>
                      )}
                    </div>
                  )}
                  {/* Embedded Playtest Telemetry Card when sandbox playtest ran */}
                  {m.playtest && (
                    <div className="mb-3 p-2.5 rounded-lg bg-emerald-950/35 border border-emerald-500/40 space-y-2">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-bold text-emerald-300 flex items-center gap-1">
                          <FlaskConical className="w-3.5 h-3.5" /> 沙盒试跑实测战报 ({m.playtest.runs_count} 局隔离演练)
                        </span>
                        <span className="font-mono text-[10px] text-cyan-300">
                          通关率 {m.playtest.clear_rate_pct}%
                        </span>
                      </div>
                      <div className="grid grid-cols-4 gap-1.5 text-[10px] font-mono">
                        <div className="p-1.5 rounded bg-slate-950/80 border border-slate-800 text-center">
                          <div className="text-slate-400">均耗容错</div>
                          <div className="text-amber-300 font-bold">
                            {m.playtest.avg_mistakes_used}/{m.playtest.max_mistakes}
                          </div>
                        </div>
                        <div className="p-1.5 rounded bg-slate-950/80 border border-slate-800 text-center">
                          <div className="text-slate-400">出糗 / 纠错</div>
                          <div className="text-rose-300 font-bold">
                            😂{m.playtest.total_blunders} / ✨{m.playtest.total_hero_corrections}
                          </div>
                        </div>
                        <div className="p-1.5 rounded bg-slate-950/80 border border-slate-800 text-center">
                          <div className="text-slate-400">假线索抓包</div>
                          <div className="text-amber-200 font-bold">🤥 {m.playtest.total_lies_detected}</div>
                        </div>
                        <div className="p-1.5 rounded bg-slate-950/80 border border-slate-800 text-center">
                          <div className="text-slate-400">履约 / 背刺</div>
                          <div className="text-violet-200 font-bold">
                            🤝{m.playtest.pacts_honored} / 🔪{m.playtest.pacts_betrayed}
                          </div>
                        </div>
                      </div>
                      {Object.keys(m.playtest.traps_triggered_counts).length > 0 && (
                        <div className="flex flex-wrap gap-1 text-[10px]">
                          {Object.entries(m.playtest.traps_triggered_counts).map(([tid, cnt]) => (
                            <span
                              key={tid}
                              className={`px-1.5 py-0.5 rounded font-mono border ${
                                cnt === 0
                                  ? "bg-rose-950/40 border-rose-500/40 text-rose-300"
                                  : "bg-slate-900 border-slate-700 text-emerald-300"
                              }`}
                            >
                              {tid}: {cnt}次{cnt === 0 ? " (冷门)" : ""}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {m.images && m.images.length > 0 && (
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {m.images.map((im, imIdx) => {
                        const src = im.saved_url || im.data_url || "";
                        if (!src) return null;
                        return (
                          <button
                            type="button"
                            key={imIdx}
                            onClick={() => setPreviewImageUrl(src)}
                            className="group relative rounded-lg overflow-hidden border border-violet-400/50 bg-slate-950 hover:border-cyan-400 transition"
                            title={`点击放大查看：${im.name}`}
                          >
                            <img
                              src={src}
                              alt={im.name}
                              className="w-20 h-20 object-cover block"
                            />
                          </button>
                        );
                      })}
                    </div>
                  )}

                  <div>{m.content}</div>

                  {/* Embedded Interactive Draft Card when Master Screenwriter produces a stage */}
                  {m.proposedStage && (
                    <div className="mt-3 p-3 rounded-lg bg-gradient-to-br from-indigo-950/80 to-slate-950 border border-indigo-400/50 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-indigo-100 text-xs">
                          📜 草案：{m.proposedStage.title}
                        </span>
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 text-cyan-300">
                          {m.proposedStage.stage_mode}
                        </span>
                      </div>

                      {m.autoRepaired && (
                        <div className="text-[10px] px-2 py-1 rounded border bg-cyan-500/15 border-cyan-400/45 text-cyan-200">
                          🔄 出稿后自动沙盒验跑捕获隐患并已完成自愈闭环修复！
                        </div>
                      )}

                      {m.proposedValidation && (
                        <div
                          className={`text-[10px] px-2 py-1 rounded border ${
                            m.proposedValidation.valid
                              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                              : "bg-rose-500/15 border-rose-500/40 text-rose-300"
                          }`}
                        >
                          {m.proposedValidation.valid
                            ? `✅ 静态契约与金丝雀自检通过${
                                m.proposedValidation.warnings.length > 0
                                  ? `（${m.proposedValidation.warnings.length} 条优化建议）`
                                  : ""
                              }`
                            : `❌ 静态待修复：${m.proposedValidation.errors.join("；")}`}
                        </div>
                      )}

                      {m.proposedPlaytest && (
                        <div
                          className={`text-[10px] px-2 py-1.5 rounded border space-y-1 ${
                            m.proposedPlaytest.health_status === "fail"
                              ? "bg-rose-500/15 border-rose-500/45 text-rose-200"
                              : m.proposedPlaytest.health_status === "warning"
                              ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                              : "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 font-semibold">
                            <span>
                              {m.proposedPlaytest.health_status === "fail"
                                ? "❌ 自动沙盒验跑发现阻断异常"
                                : "🧪 自动沙盒验跑通过"}
                            </span>
                            <span className="font-mono text-[9px]">
                              通关 {m.proposedPlaytest.clear_rate_pct}%
                              {m.proposedPlaytest.rounds_expected && m.proposedPlaytest.rounds_expected > 1
                                ? ` · ${m.proposedPlaytest.rounds_cleared ?? 0}/${m.proposedPlaytest.rounds_expected}轮`
                                : ""}
                              {" · "}隔离{(m.proposedPlaytest.isolation_leaks_detected ?? 0) === 0 ? "0泄" : "异常"}
                            </span>
                          </div>
                          {m.proposedPlaytest.diagnostic_issues && m.proposedPlaytest.diagnostic_issues.length > 0 && (
                            <div className="text-[10px] text-rose-300">
                              {m.proposedPlaytest.diagnostic_issues.join("；")}
                            </div>
                          )}
                        </div>
                      )}

                      <div className="flex flex-wrap gap-2 pt-1">
                        <button
                          onClick={() =>
                            applyDraftToEditor(
                              m.id,
                              m.proposedStage!,
                              m.proposedRawYaml,
                              m.proposedValidation
                            )
                          }
                          className="flex-1 py-1.5 px-2.5 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-[11px] font-semibold flex items-center justify-center gap-1"
                        >
                          <Zap className="w-3 h-3" />
                          {m.applied ? "已载入左侧 ✓" : "载入左侧编辑器"}
                        </button>
                        {((m.proposedValidation && !m.proposedValidation.valid) ||
                          m.proposedPlaytest?.health_status === "fail") && (
                          <button
                            disabled={chatLoading}
                            onClick={() => {
                              applyDraftToEditor(
                                m.id,
                                m.proposedStage!,
                                m.proposedRawYaml,
                                m.proposedValidation
                              );
                              const issues = [
                                ...(m.proposedValidation?.errors || []).map((x) => `❌ ${x}`),
                                ...(m.proposedPlaytest?.diagnostic_issues || []).map((x) => `❌ ${x}`),
                              ].join("\n");
                              sendChat(
                                `请针对你刚生成的草案《${m.proposedStage!.title}》修复以下体检/沙盒验跑阻断问题，并重新输出可直接通关的完整剧本草案：\n${issues}`,
                                true,
                                false
                              );
                            }}
                            className="py-1.5 px-2.5 rounded-md bg-amber-500/25 hover:bg-amber-500/40 border border-amber-400/50 text-amber-200 text-[11px] font-semibold flex items-center gap-1 disabled:opacity-40"
                          >
                            <Wrench className="w-3 h-3" /> 让大师修复
                          </button>
                        )}
                        <button
                          onClick={() =>
                            saveDraftDirectly(
                              m.id,
                              m.proposedStage!,
                              m.proposedRawYaml,
                              m.proposedValidation
                            )
                          }
                          className="py-1.5 px-2.5 rounded-md bg-emerald-600/25 hover:bg-emerald-600/40 border border-emerald-500/50 text-emerald-200 text-[11px] font-semibold flex items-center gap-1"
                        >
                          <Save className="w-3 h-3" /> 直接入库
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                {/* Contextual Follow-up Chips on latest assistant message */}
                {!isUser && isLatest && m.quickFollowups && m.quickFollowups.length > 0 && !chatLoading && (
                  <div className="flex flex-wrap gap-1.5 max-w-[95%]">
                    {m.quickFollowups.map((fu, i) => (
                      <button
                        key={i}
                        onClick={() => sendChat(fu)}
                        className="text-left px-2.5 py-1 rounded-full bg-slate-900/90 hover:bg-violet-950/70 border border-slate-700 hover:border-violet-400/60 text-[10px] text-violet-200 transition"
                      >
                        ↳ {fu}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}

          {chatLoading && (
            <div className="flex items-center gap-2 text-xs text-amber-300 bg-slate-900/80 border border-amber-500/30 rounded-xl px-3.5 py-2.5">
              <Sparkles className="w-3.5 h-3.5 animate-spin shrink-0" />
              <span>
                剧本大师正在深度思考（{agyModelLabel}）并校验规则闭环… 若附带图片或使用 high 思考模型，通常需 30~120 秒，请稍候
              </span>
            </div>
          )}
          <div ref={chatEndRef} />
        </div>

        {/* Bottom Chat Composer (3x default height + drag-resizable + Ctrl+V / upload / drag-drop images!) */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!isDraggingImg) setIsDraggingImg(true);
          }}
          onDragLeave={() => setIsDraggingImg(false)}
          onDrop={handleComposerDrop}
          className={`border-t bg-[#0d111c] flex flex-col shrink-0 transition ${
            isDraggingImg ? "border-cyan-400 bg-cyan-950/25" : "border-slate-800"
          }`}
        >
          {/* Drag-to-resize top handle */}
          <div
            onMouseDown={handleComposerResizeMouseDown}
            className="h-2.5 w-full cursor-row-resize flex items-center justify-center hover:bg-violet-500/20 transition group"
            title="按住上下拖动，自由调节输入框高度"
          >
            <div className="w-12 h-1 rounded-full bg-slate-700 group-hover:bg-violet-400 transition" />
          </div>

          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files) appendImageFiles(e.target.files);
              e.target.value = "";
            }}
          />

          <div className="px-3 pb-3 pt-1 space-y-2">
            <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400 flex-wrap">
              <div className="flex items-center gap-2.5">
                <label className="flex items-center gap-1 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={includeStageCtx}
                    onChange={(e) => setIncludeStageCtx(e.target.checked)}
                    className="accent-violet-500"
                  />
                  <span>📎 {isBlankStage ? "携带骨架设置" : "携带剧本上下文"}</span>
                </label>
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={chatLoading || pendingImages.length >= 4}
                  className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-cyan-950/70 border border-slate-700 hover:border-cyan-500/50 text-cyan-200 flex items-center gap-1 transition disabled:opacity-40"
                  title="上传参考图片（也支持直接在输入框按 Ctrl+V 粘贴截图，或直接拖入图片）"
                >
                  <ImagePlus className="w-3 h-3" /> 传图 ({pendingImages.length}/4)
                </button>
              </div>
              <div className="flex items-center gap-2.5">
                {!isBlankStage && (
                  <label
                    className="flex items-center gap-1 cursor-pointer select-none text-emerald-300"
                    title="勾选后，发送本轮消息前会自动用沙盒引擎隔离试跑当前剧本 3 局，并把试跑数据交给剧本大师复盘"
                  >
                    <input
                      type="checkbox"
                      checked={runPlaytestWithChat}
                      onChange={(e) => setRunPlaytestWithChat(e.target.checked)}
                      className="accent-emerald-500"
                    />
                    <span>🧪 附带沙盒试跑</span>
                  </label>
                )}
                <label className="flex items-center gap-1 cursor-pointer select-none text-amber-300">
                  <input
                    type="checkbox"
                    checked={forceDraft}
                    onChange={(e) => setForceDraft(e.target.checked)}
                    className="accent-amber-500"
                  />
                  <span>✨ 本轮出完整稿</span>
                </label>
              </div>
            </div>

            {/* Pending pasted/uploaded image thumbnails */}
            {pendingImages.length > 0 && (
              <div className="flex flex-wrap gap-2 p-2 rounded-lg bg-slate-950/90 border border-cyan-500/35">
                {pendingImages.map((im, idx) => (
                  <div
                    key={idx}
                    className="relative group w-16 h-16 rounded-md overflow-hidden border border-slate-700 bg-slate-900"
                  >
                    <img
                      src={im.data_url || im.saved_url || ""}
                      alt={im.name}
                      onClick={() => setPreviewImageUrl(im.data_url || im.saved_url || null)}
                      className="w-full h-full object-cover cursor-pointer"
                      title={im.name}
                    />
                    <button
                      type="button"
                      onClick={() => setPendingImages((prev) => prev.filter((_, i) => i !== idx))}
                      className="absolute top-0.5 right-0.5 w-4 h-4 rounded-full bg-slate-950/85 hover:bg-rose-600 text-white flex items-center justify-center text-[10px]"
                      title="移除此图片"
                    >
                      <X className="w-2.5 h-2.5" />
                    </button>
                  </div>
                ))}
                <div className="self-center text-[10px] text-cyan-300/80 pl-1">
                  已附带 {pendingImages.length} 张参考图，发送后剧本大师会先看图再创作
                </div>
              </div>
            )}

            <div className="flex gap-2 items-end">
              <textarea
                rows={6}
                style={{ height: `${composerHeight}px` }}
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                onPaste={handleComposerPaste}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    sendChat();
                  }
                }}
                placeholder={
                  isBlankStage
                    ? "描述你想从零创作的新剧本题材、场景奇观、机关玩法、隐藏法则或角色矛盾…\n(支持 Ctrl+V 直接粘贴截图 / 拖入参考图；Shift+Enter 换行，Enter 发送；拖动上方横条可自由调高)"
                    : "和剧本大师讨论新创意、挑刺当前剧本、或直接要求生成完整关卡…\n(支持 Ctrl+V 直接粘贴截图 / 拖入参考图；Shift+Enter 换行，Enter 发送；拖动上方横条可自由调高)"
                }
                className="flex-1 min-w-0 min-h-[96px] max-h-[440px] bg-slate-950 border border-slate-700 rounded-lg px-3 py-2.5 text-xs text-slate-100 leading-relaxed resize-y focus:outline-none focus:border-violet-500"
              />
              <button
                onClick={() => sendChat()}
                disabled={chatLoading || (!chatInput.trim() && pendingImages.length === 0)}
                className="h-11 px-3.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-40 text-white flex items-center justify-center shrink-0 transition"
                title="发送给剧本大师"
              >
                <Send className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </aside>

      {/* Full-size Image Lightbox Modal */}
      {previewImageUrl && (
        <div
          onClick={() => setPreviewImageUrl(null)}
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-6 cursor-zoom-out"
        >
          <div className="relative max-w-4xl max-h-[90vh]" onClick={(e) => e.stopPropagation()}>
            <button
              onClick={() => setPreviewImageUrl(null)}
              className="absolute -top-3 -right-3 w-7 h-7 rounded-full bg-slate-900 border border-slate-600 text-slate-200 hover:bg-rose-600 flex items-center justify-center shadow-xl"
              title="关闭预览"
            >
              <X className="w-4 h-4" />
            </button>
            <img
              src={previewImageUrl}
              alt="参考图放大预览"
              className="max-w-full max-h-[85vh] rounded-xl border border-slate-700 shadow-2xl object-contain"
            />
          </div>
        </div>
      )}
    </div>
  );
};
