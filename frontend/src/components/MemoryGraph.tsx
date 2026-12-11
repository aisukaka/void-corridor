import React, { useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  Plus,
  RefreshCw,
  Save,
  Sliders,
  Sparkles,
  Sprout,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  AgentConfig,
  AwarenessStageSpec,
  CharacterGrowthProfile,
  CharacterGrowthState,
  EpisodicJournalEntry,
  RelationshipState,
  SeasonState,
} from "../types";

interface Props {
  agents: AgentConfig[];
  relationships: RelationshipState;
  characterGrowth?: CharacterGrowthState;
  awarenessStages?: Record<string, AwarenessStageSpec>;
  journals: EpisodicJournalEntry[];
  season: SeasonState;
  onRefresh: () => void;
}

const STAGE_BADGE_STYLE: Record<number, string> = {
  0: "bg-slate-800 border-slate-600 text-slate-200",
  1: "bg-cyan-500/15 border-cyan-500/40 text-cyan-200",
  2: "bg-violet-500/15 border-violet-500/40 text-violet-200",
  3: "bg-amber-500/15 border-amber-500/40 text-amber-200",
};

const STAGE_SHORT_NAMES: Record<number, string> = {
  0: "Lv.0 初入迷雾",
  1: "Lv.1 规则初醒",
  2: "Lv.2 回廊适应",
  3: "Lv.3 深渊觉醒",
};

export const MemoryGraph: React.FC<Props> = ({
  agents,
  relationships,
  characterGrowth,
  awarenessStages,
  journals,
  season,
  onRefresh,
}) => {
  const [selectedPair, setSelectedPair] = useState<[string, string] | null>(null);
  const [selectedAgentId, setSelectedAgentId] = useState<string>(agents[0]?.id || "qwen");
  const [rightTab, setRightTab] = useState<"growth" | "trust">("growth");
  const [adjustValue, setAdjustValue] = useState<number>(0);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  // Editable draft of the selected agent's growth profile
  const currentProfile: CharacterGrowthProfile | undefined =
    characterGrowth?.profiles?.[selectedAgentId];
  const [draftSummary, setDraftSummary] = useState<string>("");
  const [draftFacts, setDraftFacts] = useState<string[]>([]);
  const [draftTraits, setDraftTraits] = useState<string[]>([]);
  const [newFactInput, setNewFactInput] = useState<string>("");
  const [newTraitInput, setNewTraitInput] = useState<string>("");

  useEffect(() => {
    if (currentProfile) {
      setDraftSummary(currentProfile.persona_evolution_summary || "");
      setDraftFacts(currentProfile.known_world_facts || []);
      setDraftTraits(currentProfile.evolved_traits || []);
    } else {
      setDraftSummary("");
      setDraftFacts([]);
      setDraftTraits([]);
    }
  }, [selectedAgentId, currentProfile]);

  // Arrange 8 nodes in a crisp circular/orbital layout
  const nodePositions = useMemo(() => {
    const cx = 270;
    const cy = 225;
    const r = 160;
    const map: Record<string, { x: number; y: number; agent: AgentConfig }> = {};
    agents.forEach((ag, i) => {
      const angle = (Math.PI * 2 * i) / Math.max(1, agents.length) - Math.PI / 2;
      map[ag.id] = {
        x: cx + r * Math.cos(angle),
        y: cy + r * Math.sin(angle),
        agent: ag,
      };
    });
    return map;
  }, [agents]);

  // Compute unique undirected edges with averaged/directional trust for visual clarity
  const edges = useMemo(() => {
    const list: Array<{
      a: string;
      b: string;
      ab: number;
      ba: number;
      avg: number;
    }> = [];
    for (let i = 0; i < agents.length; i++) {
      for (let j = i + 1; j < agents.length; j++) {
        const a = agents[i].id;
        const b = agents[j].id;
        const ab = relationships.trust_matrix[a]?.[b] ?? 0;
        const ba = relationships.trust_matrix[b]?.[a] ?? 0;
        list.push({ a, b, ab, ba, avg: Math.round((ab + ba) / 2) });
      }
    }
    return list;
  }, [agents, relationships]);

  const handleSelectPair = (a: string, b: string) => {
    setSelectedPair([a, b]);
    setSelectedAgentId(a);
    setAdjustValue(relationships.trust_matrix[a]?.[b] ?? 0);
    setRightTab("trust");
  };

  const handleSaveTrust = async () => {
    if (!selectedPair) return;
    setSaving(true);
    setNotice(null);
    try {
      await api.adjustTrust(selectedPair[0], selectedPair[1], adjustValue);
      onRefresh();
      setNotice("✅ 信任度微调已保存。");
    } finally {
      setSaving(false);
    }
  };

  const handleSetAllStage = async (stageLvl: number) => {
    setSaving(true);
    setNotice(null);
    try {
      await api.setAllGrowthStage(stageLvl);
      onRefresh();
      setNotice(`✅ 已将全员 8 位角色统一切换至【${STAGE_SHORT_NAMES[stageLvl]}】并热生效！`);
    } catch (e: unknown) {
      setNotice(`❌ 切换失败：${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleSetSingleStage = async (stageLvl: number) => {
    setSaving(true);
    setNotice(null);
    try {
      await api.updateCharacterGrowth(selectedAgentId, {
        awareness_stage: stageLvl,
        reset_facts_to_stage_default: true,
      });
      onRefresh();
      setNotice(
        `✅ 已将【${agentById[selectedAgentId]?.name}】切换为【${STAGE_SHORT_NAMES[stageLvl]}】并同步对应世界观认知！`
      );
    } catch (e: unknown) {
      setNotice(`❌ 更新失败：${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleSaveGrowthProfile = async () => {
    setSaving(true);
    setNotice(null);
    try {
      await api.updateCharacterGrowth(selectedAgentId, {
        known_world_facts: draftFacts,
        evolved_traits: draftTraits,
        persona_evolution_summary: draftSummary,
      });
      onRefresh();
      setNotice(`✅ 【${agentById[selectedAgentId]?.name}】的成长档案已保存并热生效到实时提示词！`);
    } catch (e: unknown) {
      setNotice(`❌ 保存失败：${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    if (!confirm("确认重置跨期记忆库（清空所有生命源质、信任度、日记，并将全员还原为 Lv.0 初入迷雾）吗？"))
      return;
    await api.resetMemory();
    onRefresh();
    setNotice("✅ 已重置跨期记忆库，全员已回归【Lv.0 初入迷雾 · 零背景认知】状态！");
  };

  const agentJournals = useMemo(() => {
    if (selectedPair) {
      return journals
        .filter((j) => j.agent_id === selectedPair[0] || j.agent_id === selectedPair[1])
        .reverse();
    }
    return journals.filter((j) => j.agent_id === selectedAgentId).reverse();
  }, [journals, selectedAgentId, selectedPair]);

  const agentById = useMemo(
    () => Object.fromEntries(agents.map((a) => [a.id, a])),
    [agents]
  );

  const selectedAgent = agentById[selectedAgentId];
  const stageSpec = awarenessStages?.[String(currentProfile?.awareness_stage ?? 0)];

  return (
    <div className="h-full flex flex-col overflow-hidden bg-[#070910]">
      <div className="px-5 py-3 border-b border-slate-800 bg-[#0d111c] flex items-center justify-between flex-wrap gap-2">
        <div>
          <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
            <Sprout className="w-4 h-4 text-emerald-400" />
            跨期恩怨图谱 · 角色认知成长与去道具化记忆库 (memory_store/)
          </h2>
          <p className="text-[11px] text-slate-400">
            角色从 Lv.0「初入迷雾 · 零背景认知」起步，随亲历期数自动解锁回廊世界观、演化性格特质与动态行为倾向，亦可由导演手动设定阶段
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {/* Quick Set-All Cognitive Stage Bar */}
          <div className="flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg px-2 py-1 text-[11px]">
            <span className="text-slate-400 mr-1">全员一键设定阶段:</span>
            {[0, 1, 2, 3].map((lvl) => (
              <button
                key={lvl}
                disabled={saving}
                onClick={() => handleSetAllStage(lvl)}
                className={`px-2 py-0.5 rounded border text-[10px] font-medium transition hover:brightness-125 ${STAGE_BADGE_STYLE[lvl]}`}
                title={`将全员 8 位角色统一切换为 ${STAGE_SHORT_NAMES[lvl]}`}
              >
                {STAGE_SHORT_NAMES[lvl]}
              </button>
            ))}
          </div>

          <button
            onClick={onRefresh}
            className="px-3 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" /> 刷新
          </button>
          <button
            onClick={handleReset}
            className="px-3 py-1.5 rounded-md bg-rose-600/20 hover:bg-rose-600/35 border border-rose-500/40 text-xs text-rose-200 flex items-center gap-1.5"
          >
            <Trash2 className="w-3.5 h-3.5" /> 重置赛季记忆
          </button>
        </div>
      </div>

      {notice && (
        <div className="px-5 py-1.5 bg-slate-900 border-b border-slate-800 text-xs text-emerald-300">
          {notice}
        </div>
      )}

      <div className="flex-1 grid grid-cols-12 min-h-0 overflow-hidden">
        {/* Left: Interactive 8-Node Relationship & Growth Level SVG Graph (6 cols) */}
        <div className="col-span-6 border-r border-slate-800 flex flex-col p-4 min-h-0">
          <div className="flex items-center justify-between text-xs mb-2 flex-wrap gap-2">
            <span className="text-slate-300 font-semibold">
              已演进期数：第 {season.episode_count} 期（点击节点查看/编辑角色成长档案，点击连线微调恩怨）
            </span>
            <div className="flex items-center gap-3 text-[11px]">
              <span className="flex items-center gap-1 text-emerald-400">
                <span className="w-3 h-0.5 bg-emerald-400 inline-block" /> 盟友 (&gt;+10)
              </span>
              <span className="flex items-center gap-1 text-slate-500">
                <span className="w-3 h-0.5 bg-slate-600 inline-block" /> 中立
              </span>
              <span className="flex items-center gap-1 text-rose-400">
                <span className="w-3 h-0.5 bg-rose-400 inline-block" /> 死敌 (&lt;-10)
              </span>
            </div>
          </div>

          <div className="flex-1 rounded-xl bg-[#0b0f1b] border border-slate-800/90 flex items-center justify-center relative overflow-hidden">
            <svg viewBox="0 0 540 450" className="w-full h-full max-w-[660px]">
              {/* Edges */}
              {edges.map((ed) => {
                const p1 = nodePositions[ed.a];
                const p2 = nodePositions[ed.b];
                if (!p1 || !p2) return null;
                const isSelected =
                  selectedPair &&
                  ((selectedPair[0] === ed.a && selectedPair[1] === ed.b) ||
                    (selectedPair[0] === ed.b && selectedPair[1] === ed.a));
                const stroke =
                  ed.avg >= 10 ? "#10b981" : ed.avg <= -10 ? "#f43f5e" : "#334155";
                const opacity = isSelected ? 1 : Math.abs(ed.avg) >= 10 ? 0.72 : 0.25;
                const width = isSelected ? 4 : Math.min(4, 1.2 + Math.abs(ed.avg) / 25);
                return (
                  <g
                    key={`${ed.a}-${ed.b}`}
                    className="cursor-pointer"
                    onClick={() => handleSelectPair(ed.a, ed.b)}
                  >
                    <line
                      x1={p1.x}
                      y1={p1.y}
                      x2={p2.x}
                      y2={p2.y}
                      stroke={stroke}
                      strokeOpacity={opacity}
                      strokeWidth={width}
                    />
                    <line
                      x1={p1.x}
                      y1={p1.y}
                      x2={p2.x}
                      y2={p2.y}
                      stroke="transparent"
                      strokeWidth={12}
                    />
                  </g>
                );
              })}

              {/* 8 Agent Nodes with Growth Level Badge */}
              {Object.values(nodePositions).map(({ x, y, agent }) => {
                const isSelected = selectedAgentId === agent.id;
                const shards = season.shards[agent.id] ?? 0;
                const lv = characterGrowth?.profiles?.[agent.id]?.awareness_stage ?? 0;
                const lvColor =
                  lv === 0 ? "#64748b" : lv === 1 ? "#06b6d4" : lv === 2 ? "#8b5cf6" : "#f59e0b";
                return (
                  <g
                    key={agent.id}
                    transform={`translate(${x}, ${y})`}
                    className="cursor-pointer"
                    onClick={() => {
                      setSelectedAgentId(agent.id);
                      setSelectedPair(null);
                      setRightTab("growth");
                    }}
                  >
                    <circle
                      r={isSelected ? 31 : 27}
                      fill="#0f172a"
                      stroke={isSelected ? "#a855f7" : agent.avatar_color}
                      strokeWidth={isSelected ? 3.5 : 2.5}
                    />
                    <circle r={21} fill={agent.avatar_color} fillOpacity={0.22} />
                    <text
                      y={-2}
                      textAnchor="middle"
                      fill="#f8fafc"
                      fontSize="11"
                      fontWeight="700"
                    >
                      {agent.name}
                    </text>
                    <text y={12} textAnchor="middle" fill="#67e8f9" fontSize="9.5" fontFamily="monospace">
                      🧬{shards}
                    </text>
                    {/* Mini Cognitive Level Pill */}
                    <g transform="translate(18, -22)">
                      <rect
                        x={-13}
                        y={-8}
                        width={26}
                        height={15}
                        rx={7}
                        fill="#090d16"
                        stroke={lvColor}
                        strokeWidth={1.3}
                      />
                      <text
                        y={3}
                        textAnchor="middle"
                        fill={lvColor}
                        fontSize="8.5"
                        fontWeight="700"
                        fontFamily="monospace"
                      >
                        Lv.{lv}
                      </text>
                    </g>
                  </g>
                );
              })}
            </svg>
          </div>
        </div>

        {/* Right: Tabbed Character Growth Archive + Trust Calibration & Journals (6 cols) */}
        <div className="col-span-6 flex flex-col min-h-0 overflow-hidden">
          {/* Right Header Tabs */}
          <div className="px-4 pt-3 pb-2 border-b border-slate-800 flex items-center justify-between bg-[#0a0e19]">
            <div className="flex items-center gap-2">
              {selectedAgent && (
                <span
                  className="w-6 h-6 rounded-md flex items-center justify-center text-xs font-bold text-white"
                  style={{ backgroundColor: selectedAgent.avatar_color }}
                >
                  {selectedAgent.name.slice(0, 1)}
                </span>
              )}
              <span className="text-xs font-bold text-slate-100">
                {selectedAgent?.name} ({selectedAgent?.archetype})
              </span>
            </div>
            <div className="flex items-center bg-slate-950 border border-slate-800 rounded-lg p-0.5 text-[11px]">
              <button
                onClick={() => setRightTab("growth")}
                className={`px-2.5 py-1 rounded-md font-medium flex items-center gap-1 transition ${
                  rightTab === "growth"
                    ? "bg-emerald-600 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Sprout className="w-3.5 h-3.5" /> 角色成长与认知档案
              </button>
              <button
                onClick={() => setRightTab("trust")}
                className={`px-2.5 py-1 rounded-md font-medium flex items-center gap-1 transition ${
                  rightTab === "trust"
                    ? "bg-violet-600 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <BookOpen className="w-3.5 h-3.5" /> 恩怨纠偏与日记
              </button>
            </div>
          </div>

          {rightTab === "growth" ? (
            <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
              {/* 1. Cognitive Awareness Stage Switcher */}
              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-emerald-300 flex items-center gap-1.5">
                    <Sparkles className="w-3.5 h-3.5" /> 当前世界观认知阶段
                  </span>
                  <span className="text-[11px] font-mono text-slate-400">
                    已亲历 {currentProfile?.episodes_experienced ?? 0} 期试炼
                  </span>
                </div>

                <div className="grid grid-cols-4 gap-1.5">
                  {[0, 1, 2, 3].map((lvl) => {
                    const active = (currentProfile?.awareness_stage ?? 0) === lvl;
                    return (
                      <button
                        key={lvl}
                        disabled={saving}
                        onClick={() => handleSetSingleStage(lvl)}
                        className={`px-2 py-1.5 rounded-lg border text-[11px] font-semibold transition ${
                          active
                            ? "bg-emerald-600/25 border-emerald-400 text-emerald-100 shadow"
                            : "bg-slate-950 border-slate-800 text-slate-400 hover:border-slate-600"
                        }`}
                      >
                        {STAGE_SHORT_NAMES[lvl]}
                      </button>
                    );
                  })}
                </div>

                {stageSpec && (
                  <div className="p-2.5 rounded-lg bg-slate-950/90 border border-slate-800/80 text-[11px] text-slate-300 leading-relaxed">
                    <span className="text-emerald-400 font-semibold">自动注入提示词边界：</span>
                    {stageSpec.world_awareness_prompt}
                  </div>
                )}

                {/* Cumulative Stats & Dynamic Behavioral Deltas */}
                {currentProfile && (
                  <div className="grid grid-cols-4 gap-2 pt-1 text-[10px]">
                    <div className="p-2 rounded bg-slate-950 border border-slate-800">
                      <div className="text-slate-500">累计踩坑 / 纠错</div>
                      <div className="font-mono font-bold text-slate-200 mt-0.5">
                        🤡{currentProfile.cumulative_blunders} / ⚡{currentProfile.cumulative_corrections}
                      </div>
                    </div>
                    <div className="p-2 rounded bg-slate-950 border border-slate-800">
                      <div className="text-slate-500">履约 / 遭背刺</div>
                      <div className="font-mono font-bold text-slate-200 mt-0.5">
                        🤝{currentProfile.cumulative_pacts_honored} / 🔪{currentProfile.cumulative_betrayals_suffered}
                      </div>
                    </div>
                    <div className="p-2 rounded bg-slate-950 border border-slate-800">
                      <div className="text-slate-500">冒险倾向成长</div>
                      <div className="font-mono font-bold text-amber-300 mt-0.5">
                        {currentProfile.risk_tendency_delta >= 0 ? "+" : ""}
                        {Math.round(currentProfile.risk_tendency_delta * 100)}%
                      </div>
                    </div>
                    <div className="p-2 rounded bg-slate-950 border border-slate-800">
                      <div className="text-slate-500">踩坑倾向成长</div>
                      <div className="font-mono font-bold text-cyan-300 mt-0.5">
                        {currentProfile.blunder_proneness_delta >= 0 ? "+" : ""}
                        {Math.round(currentProfile.blunder_proneness_delta * 100)}%
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* 2. Known World Facts */}
              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2">
                <div className="font-bold text-cyan-300">
                  已解锁的世界观认知 ({draftFacts.length})
                </div>
                {draftFacts.length === 0 ? (
                  <div className="p-2.5 rounded-lg bg-slate-950/70 border border-dashed border-slate-700 text-[11px] text-slate-400">
                    【空白状态】该角色目前完全不知道「虚无回廊」、观测者阿卡夏或同伴背景，将在首局实战中从零摸索。
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    {draftFacts.map((fact, idx) => (
                      <div
                        key={idx}
                        className="flex items-start justify-between gap-2 p-2 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-200"
                      >
                        <span>• {fact}</span>
                        <button
                          onClick={() => setDraftFacts(draftFacts.filter((_, i) => i !== idx))}
                          className="text-slate-500 hover:text-rose-400 shrink-0"
                          title="删除该条认知"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
                <div className="flex gap-1.5 pt-1">
                  <input
                    value={newFactInput}
                    onChange={(e) => setNewFactInput(e.target.value)}
                    placeholder="手动补充该角色已了解的背景认知..."
                    className="flex-1 bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1 text-[11px] text-slate-100"
                  />
                  <button
                    onClick={() => {
                      if (!newFactInput.trim()) return;
                      setDraftFacts([...draftFacts, newFactInput.trim()]);
                      setNewFactInput("");
                    }}
                    className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-cyan-300 text-[11px] flex items-center gap-1"
                  >
                    <Plus className="w-3 h-3" /> 添加
                  </button>
                </div>
              </div>

              {/* 3. Evolved Persona Traits & Growth Arc Summary */}
              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2.5">
                <div className="font-bold text-violet-300">
                  动态演化出的人设特质 ({draftTraits.length})
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {draftTraits.length === 0 ? (
                    <span className="text-[11px] text-slate-500">
                      尚未经过试炼锤炼，暂未长出额外性格特质（将在每局结算后自动演化）。
                    </span>
                  ) : (
                    draftTraits.map((tr, idx) => (
                      <span
                        key={idx}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-violet-500/15 border border-violet-500/40 text-violet-200 text-[11px]"
                      >
                        {tr}
                        <button
                          onClick={() => setDraftTraits(draftTraits.filter((_, i) => i !== idx))}
                          className="text-violet-400 hover:text-rose-300"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))
                  )}
                </div>
                <div className="flex gap-1.5">
                  <input
                    value={newTraitInput}
                    onChange={(e) => setNewTraitInput(e.target.value)}
                    placeholder="添加演化特质，如：对口头承诺高度警觉..."
                    className="flex-1 bg-slate-950 border border-slate-700 rounded-md px-2.5 py-1 text-[11px] text-slate-100"
                  />
                  <button
                    onClick={() => {
                      if (!newTraitInput.trim()) return;
                      setDraftTraits([...draftTraits, newTraitInput.trim()]);
                      setNewTraitInput("");
                    }}
                    className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-violet-300 text-[11px] flex items-center gap-1"
                  >
                    <Plus className="w-3 h-3" /> 添加
                  </button>
                </div>

                <div className="space-y-1 pt-1">
                  <label className="text-[11px] font-semibold text-slate-300 block">
                    当前个人成长弧光小结（自动注入该角色 System Prompt）
                  </label>
                  <textarea
                    rows={3}
                    value={draftSummary}
                    onChange={(e) => setDraftSummary(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-[11px] text-slate-100 leading-relaxed"
                  />
                </div>

                <button
                  onClick={handleSaveGrowthProfile}
                  disabled={saving}
                  className="w-full py-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center justify-center gap-1.5"
                >
                  <Save className="w-3.5 h-3.5" /> {saving ? "保存中..." : "保存该角色成长档案并热生效"}
                </button>
              </div>

              {/* 4. Episode-by-Episode Growth Timeline */}
              {currentProfile && currentProfile.growth_history.length > 0 && (
                <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                  <div className="font-bold text-amber-300">
                    跨期成长轨迹 ({currentProfile.growth_history.length})
                  </div>
                  <div className="space-y-2">
                    {[...currentProfile.growth_history].reverse().map((ev, i) => (
                      <div
                        key={i}
                        className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] space-y-1"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-amber-200">
                            第 {ev.episode_number} 期结算后
                          </span>
                          <span className="font-mono text-[10px] text-emerald-300">
                            {STAGE_SHORT_NAMES[ev.awareness_stage_after]}
                          </span>
                        </div>
                        <div className="text-slate-300">{ev.delta_summary}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            /* Tab 2: Trust Fine-Tuning & De-Propped Journals */
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2.5">
                <div className="text-xs font-bold text-cyan-300 flex items-center gap-1.5">
                  <Sliders className="w-3.5 h-3.5" /> 开拍前人工纠偏：信任度微调
                </div>
                {selectedPair ? (
                  <div className="space-y-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="text-slate-200 font-semibold">
                        {agentById[selectedPair[0]]?.name} → {agentById[selectedPair[1]]?.name}
                      </span>
                      <button
                        onClick={() => handleSelectPair(selectedPair[1], selectedPair[0])}
                        className="text-[11px] text-violet-300 hover:underline"
                      >
                        ⇄ 切换反向 ({agentById[selectedPair[1]]?.name} → {agentById[selectedPair[0]]?.name})
                      </button>
                    </div>
                    <div className="flex items-center gap-3">
                      <input
                        type="range"
                        min={-100}
                        max={100}
                        value={adjustValue}
                        onChange={(e) => setAdjustValue(Number(e.target.value))}
                        className="flex-1 accent-violet-500"
                      />
                      <span className="font-mono w-12 text-right font-bold text-cyan-300">
                        {adjustValue > 0 ? `+${adjustValue}` : adjustValue}
                      </span>
                    </div>
                    <button
                      onClick={handleSaveTrust}
                      disabled={saving}
                      className="w-full py-1.5 rounded-md bg-violet-600 hover:bg-violet-500 text-white font-semibold"
                    >
                      保存该方向信任值
                    </button>
                  </div>
                ) : (
                  <div className="text-xs text-slate-400">
                    点击左侧任意两角色之间的连线，即可查看双向信任度并进行人工微调。
                  </div>
                )}
              </div>

              <div className="space-y-2">
                <div className="text-xs font-bold text-amber-300 flex items-center gap-1.5">
                  <BookOpen className="w-3.5 h-3.5" />
                  {selectedPair
                    ? `${agentById[selectedPair[0]]?.name} / ${agentById[selectedPair[1]]?.name} 的去道具化跨期日记`
                    : `${agentById[selectedAgentId]?.name || selectedAgentId} 的去道具化跨期日记`}
                </div>
                {agentJournals.length === 0 ? (
                  <div className="p-4 rounded-xl bg-slate-900/50 border border-slate-800 text-xs text-slate-500">
                    暂无跨期日记记录。请在「实时导播台」跑完至少一期试炼，系统将自动经过 MemorySanitizer 清洗道具词后落盘。
                  </div>
                ) : (
                  agentJournals.map((j, idx) => (
                    <div
                      key={`${j.episode_number}-${j.agent_id}-${idx}`}
                      className="p-3 rounded-xl bg-slate-900/75 border border-slate-800 text-xs space-y-1.5"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-violet-300">
                          第 {j.episode_number} 期 · {j.agent_name}
                        </span>
                        {j.sanitized_terms_removed.length > 0 && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                            已清洗 {j.sanitized_terms_removed.length} 个道具词
                          </span>
                        )}
                      </div>
                      <p className="text-slate-200 leading-relaxed">
                        <span className="text-slate-400">情绪记忆：</span>
                        {j.emotional_memory}
                      </p>
                      <p className="text-cyan-200/90 leading-relaxed">
                        <span className="text-slate-400">策略心得：</span>
                        {j.strategic_takeaway}
                      </p>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
