import React, { useEffect, useState } from "react";
import { Activity, Clapperboard, Cpu, FileCode2, Network, Sparkles } from "lucide-react";
import { api } from "./api";
import { CalibrationLab } from "./components/CalibrationLab";
import { ControlRoom } from "./components/ControlRoom";
import { MemoryGraph } from "./components/MemoryGraph";
import { ModelSettings } from "./components/ModelSettings";
import { StageWorkbench } from "./components/StageWorkbench";
import type { BootstrapPayload, EpisodeSessionState } from "./types";

type NavTab = "control_room" | "workbench" | "memory" | "calibration" | "models";

const TAB_STORAGE_KEY = "void_corridor_active_tab";
const LAST_SESSION_KEY = "void_corridor_last_session_id";
const VALID_TABS: NavTab[] = ["control_room", "workbench", "memory", "calibration", "models"];

function loadSavedTab(): NavTab {
  try {
    const raw = localStorage.getItem(TAB_STORAGE_KEY) as NavTab | null;
    if (raw && VALID_TABS.includes(raw)) return raw;
  } catch {
    // ignore storage errors
  }
  return "control_room";
}

export default function App() {
  const [tab, setTab] = useState<NavTab>(loadSavedTab);
  const [boot, setBoot] = useState<BootstrapPayload | null>(null);
  const [session, setSession] = useState<EpisodeSessionState | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSelectTab = (next: NavTab) => {
    setTab(next);
    try {
      localStorage.setItem(TAB_STORAGE_KEY, next);
    } catch {
      // ignore
    }
  };

  const handleSessionChange = (next: EpisodeSessionState | null) => {
    setSession(next);
    try {
      if (next?.session_id) {
        localStorage.setItem(LAST_SESSION_KEY, next.session_id);
      } else {
        localStorage.removeItem(LAST_SESSION_KEY);
      }
    } catch {
      // ignore
    }
  };

  const loadBootstrap = async () => {
    try {
      const data = await api.bootstrap();
      setBoot(data);
      setError(null);
      if (!session) {
        let preferredSid: string | null = null;
        try {
          preferredSid = localStorage.getItem(LAST_SESSION_KEY);
        } catch {
          preferredSid = null;
        }
        const candidates = [preferredSid, data.latest_session_id].filter(Boolean) as string[];
        for (const sid of candidates) {
          try {
            const existing = await api.getSession(sid);
            handleSessionChange(existing);
            break;
          } catch {
            // try next candidate
          }
        }
      }
    } catch (e: unknown) {
      setError(`无法连接虚无回廊引擎后端 (${(e as Error).message})，请确认 FastAPI 服务已启动。`);
    }
  };

  useEffect(() => {
    loadBootstrap();
  }, []);

  const navItems: Array<{ id: NavTab; label: string; icon: React.ReactNode }> = [
    { id: "control_room", label: "实时导播台", icon: <Clapperboard className="w-4 h-4" /> },
    { id: "workbench", label: "剧本工坊", icon: <FileCode2 className="w-4 h-4" /> },
    { id: "memory", label: "恩怨与成长", icon: <Network className="w-4 h-4" /> },
    { id: "calibration", label: "沙盒压测", icon: <Activity className="w-4 h-4" /> },
    { id: "models", label: "模型与人设", icon: <Cpu className="w-4 h-4" /> },
  ];

  if (error) {
    return (
      <div className="h-screen w-screen flex flex-col items-center justify-center bg-[#070910] text-slate-200 p-6 gap-4">
        <div className="text-rose-400 font-semibold text-sm">{error}</div>
        <button
          onClick={loadBootstrap}
          className="px-4 py-2 rounded-lg bg-violet-600 hover:bg-violet-500 text-xs font-semibold"
        >
          重新连接后端
        </button>
      </div>
    );
  }

  if (!boot) {
    return (
      <div className="h-screen w-screen flex items-center justify-center bg-[#070910] text-violet-300 text-sm gap-2">
        <Sparkles className="w-5 h-5 animate-pulse" /> 正在接入【虚无回廊】总导演中枢...
      </div>
    );
  }

  return (
    <div className="h-screen w-screen flex overflow-hidden bg-[#070910] text-slate-100">
      {/* Left Studio Navigation Rail */}
      <nav className="w-20 shrink-0 bg-[#0a0d16] border-r border-slate-800/90 flex flex-col items-center py-3 gap-2">
        <div
          className="w-11 h-11 rounded-xl bg-gradient-to-br from-violet-600 to-indigo-700 flex items-center justify-center shadow-lg shadow-violet-900/40 mb-3"
          title="Project: 虚无回廊 (The Void Corridor) v2.3"
        >
          <Sparkles className="w-5 h-5 text-white" />
        </div>

        {navItems.map((item) => {
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => handleSelectTab(item.id)}
              className={`w-16 py-2.5 rounded-xl flex flex-col items-center justify-center gap-1 transition border ${
                active
                  ? "bg-violet-600/20 border-violet-500/60 text-violet-200 shadow-md"
                  : "bg-transparent border-transparent text-slate-500 hover:text-slate-200 hover:bg-slate-900"
              }`}
            >
              {item.icon}
              <span className="text-[10px] font-medium">{item.label}</span>
            </button>
          );
        })}

        <div className="mt-auto text-center px-1">
          <div className="text-[9px] font-mono text-slate-500">VOID</div>
          <div className="text-[9px] font-mono text-violet-400">v2.3</div>
        </div>
      </nav>

      {/* Main Content View — Keep all tabs mounted via CSS so switching tabs NEVER loses state or in-flight AI work */}
      <div className="flex-1 min-w-0 h-full overflow-hidden relative">
        <div className={tab === "control_room" ? "h-full w-full" : "hidden"}>
          <ControlRoom
            stages={boot.stages}
            session={session}
            savedSessions={boot.saved_sessions || []}
            relationships={boot.relationships}
            antigravityStatus={boot.antigravity_status}
            onSessionChange={handleSessionChange}
            onRefreshGlobal={loadBootstrap}
            onOpenModelSettings={() => handleSelectTab("models")}
            onOpenWorkbench={() => handleSelectTab("workbench")}
          />
        </div>
        <div className={tab === "workbench" ? "h-full w-full" : "hidden"}>
          <StageWorkbench
            stages={boot.stages}
            agents={boot.models.agents}
            antigravityStatus={boot.antigravity_status}
            onStagesUpdated={loadBootstrap}
          />
        </div>
        <div className={tab === "memory" ? "h-full w-full" : "hidden"}>
          <MemoryGraph
            agents={boot.models.agents}
            relationships={boot.relationships}
            characterGrowth={boot.character_growth}
            awarenessStages={boot.awareness_stages}
            journals={boot.journals}
            season={boot.season}
            onRefresh={loadBootstrap}
          />
        </div>
        <div className={tab === "calibration" ? "h-full w-full" : "hidden"}>
          <CalibrationLab
            agents={boot.models.agents}
            economy={boot.economy}
            onEconomySaved={(cfg) => setBoot({ ...boot, economy: cfg })}
          />
        </div>
        <div className={tab === "models" ? "h-full w-full" : "hidden"}>
          <ModelSettings
            antigravityStatus={boot.antigravity_status}
            characterGrowth={boot.character_growth}
            onOpenGrowthArchive={() => handleSelectTab("memory")}
            onSaved={loadBootstrap}
          />
        </div>
      </div>
    </div>
  );
}
