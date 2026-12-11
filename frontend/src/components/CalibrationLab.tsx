import React, { useState } from "react";
import { Activity, Play, Save, Sparkles } from "lucide-react";
import { api } from "../api";
import type { AgentConfig, CalibrationResult, EconomyConfig } from "../types";

interface Props {
  agents: AgentConfig[];
  economy: EconomyConfig;
  onEconomySaved: (cfg: EconomyConfig) => void;
}

export const CalibrationLab: React.FC<Props> = ({ agents, economy, onEconomySaved }) => {
  const [cfg, setCfg] = useState<EconomyConfig>(economy);
  const [episodes, setEpisodes] = useState<number>(5);
  const [seed, setSeed] = useState<number>(42);
  const [useAgyCal, setUseAgyCal] = useState<boolean>(false);
  const [running, setRunning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [result, setResult] = useState<CalibrationResult | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const agentColor = (id: string) =>
    agents.find((a) => a.id === id)?.avatar_color || "#8b5cf6";
  const agentName = (id: string) => agents.find((a) => a.id === id)?.name || id;

  const handleRun = async () => {
    setRunning(true);
    setMsg(null);
    try {
      const res = await api.runCalibration({
        episodes,
        seed,
        use_antigravity: useAgyCal,
        economy_override: cfg,
      });
      setResult(res);
    } catch (e: unknown) {
      setMsg(`❌ 压测失败：${(e as Error).message}`);
    } finally {
      setRunning(false);
    }
  };

  const handleSaveEconomy = async () => {
    setSaving(true);
    try {
      const saved = await api.saveEconomy(cfg);
      onEconomySaved(saved);
      setMsg("✅ 已写入 config/economy.yaml！");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="h-full flex flex-col overflow-hidden bg-[#070910]">
      <div className="px-5 py-3 border-b border-slate-800 bg-[#0d111c] flex items-center justify-between flex-wrap gap-2">
        <div>
          <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
            <Activity className="w-4 h-4 text-emerald-400" /> 沙盒压测面板 (Calibration Lab)
          </h2>
          <p className="text-[11px] text-slate-400">
            单模型沙盒分饰八角连跑 3~10 期混合关卡，校准纯合作/半合作/对抗出分节奏，防止过早满源质或全员零分僵局
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <label className="text-slate-400">连跑期数</label>
          <input
            type="number"
            min={3}
            max={10}
            value={episodes}
            onChange={(e) => setEpisodes(Math.max(3, Math.min(10, Number(e.target.value) || 5)))}
            className="w-16 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-center font-mono"
          />
          <label className="text-slate-400">随机种子</label>
          <input
            type="number"
            value={seed}
            onChange={(e) => setSeed(Number(e.target.value) || 42)}
            className="w-20 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-center font-mono"
          />
          <label
            className="flex items-center gap-1.5 text-violet-200 bg-violet-950/50 border border-violet-500/30 rounded px-2 py-1 cursor-pointer select-none"
            title="开启后将通过 Antigravity 订阅真实生成每期语料（耗时较长）；关闭则用本地高速规则引擎秒出数值曲线"
          >
            <input
              type="checkbox"
              checked={useAgyCal}
              onChange={(e) => setUseAgyCal(e.target.checked)}
              className="accent-violet-500"
            />
            <span>⚡ AGY 真实语料压测</span>
          </label>
          <button
            onClick={handleRun}
            disabled={running}
            className="px-3.5 py-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center gap-1.5"
          >
            <Play className="w-3.5 h-3.5" /> {running ? "沙盒演练中..." : "一键启动多期压测"}
          </button>
          <button
            onClick={handleSaveEconomy}
            disabled={saving}
            className="px-3 py-1.5 rounded-md bg-violet-600 hover:bg-violet-500 text-white font-semibold flex items-center gap-1.5"
          >
            <Save className="w-3.5 h-3.5" /> 保存 economy.yaml
          </button>
        </div>
      </div>

      {msg && (
        <div className="px-5 py-2 bg-slate-900 border-b border-slate-800 text-xs text-emerald-300">
          {msg}
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-5 grid grid-cols-12 gap-5">
        {/* Left: Economy Parameter Editor (4 cols) */}
        <div className="col-span-4 space-y-3">
          <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-3 text-xs">
            <div className="font-bold text-violet-300">赛季生命源质经济参数 (config/economy.yaml)</div>

            <ParamRow
              label="终局资格阈值 (target_shards_X)"
              value={cfg.season.target_shards_X}
              onChange={(v) => setCfg({ ...cfg, season: { ...cfg.season, target_shards_X: v } })}
            />
            <ParamRow
              label="纯合作通关每人奖励 (coop_clear_each)"
              value={cfg.pure_coop.coop_clear_each}
              onChange={(v) => setCfg({ ...cfg, pure_coop: { ...cfg.pure_coop, coop_clear_each: v } })}
            />
            <ParamRow
              label="纯合作高光救场奖 (coop_hero_bonus)"
              value={cfg.pure_coop.coop_hero_bonus}
              onChange={(v) => setCfg({ ...cfg, pure_coop: { ...cfg.pure_coop, coop_hero_bonus: v } })}
            />
            <ParamRow
              label="半合作 MVP 奖励 (mvp_reward)"
              value={cfg.semi_coop.mvp_reward}
              onChange={(v) => setCfg({ ...cfg, semi_coop: { ...cfg.semi_coop, mvp_reward: v } })}
            />
            <ParamRow
              label="半合作核心助攻奖 (assist_reward)"
              value={cfg.semi_coop.assist_reward}
              onChange={(v) => setCfg({ ...cfg, semi_coop: { ...cfg.semi_coop, assist_reward: v } })}
            />
            <ParamRow
              label="暗线契约上限 (secret_mission_cap)"
              value={cfg.secret_mission.secret_mission_cap}
              onChange={(v) =>
                setCfg({ ...cfg, secret_mission: { ...cfg.secret_mission, secret_mission_cap: v } })
              }
            />
            <ParamRow
              label="阵营对抗胜方每人 (versus_win_each)"
              value={cfg.versus.versus_win_each}
              onChange={(v) => setCfg({ ...cfg, versus: { ...cfg.versus, versus_win_each: v } })}
            />
            <ParamRow
              label="团灭惩罚扣分 (team_wipe_penalty)"
              value={cfg.penalties.team_wipe_penalty}
              onChange={(v) =>
                setCfg({ ...cfg, penalties: { ...cfg.penalties, team_wipe_penalty: v } })
              }
            />
            <ParamRow
              label="绝境救济触发连败期数"
              value={cfg.catchup_mechanism.consecutive_bottom_episodes}
              onChange={(v) =>
                setCfg({
                  ...cfg,
                  catchup_mechanism: { ...cfg.catchup_mechanism, consecutive_bottom_episodes: v },
                })
              }
            />
          </div>
        </div>

        {/* Right: Charts & Diagnostics (8 cols) */}
        <div className="col-span-8 space-y-4">
          {!result ? (
            <div className="h-96 rounded-xl bg-slate-900/50 border border-slate-800 flex flex-col items-center justify-center text-slate-400 text-xs gap-3">
              <Sparkles className="w-8 h-8 text-emerald-500/50" />
              <p>调整左侧经济参数后，点击右上角「一键启动多期压测」生成生命源质收敛曲线与戏剧指标报告。</p>
            </div>
          ) : (
            <>
              {/* Verdict Banner */}
              <div className="p-4 rounded-xl bg-slate-900/90 border border-emerald-500/40 space-y-2">
                <div className="text-sm font-bold text-emerald-200">{result.economy_health_verdict}</div>
                <div className="flex flex-wrap gap-2 text-[11px] text-slate-300">
                  {result.recommendations.map((r, i) => (
                    <span key={i} className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700">
                      💡 {r}
                    </span>
                  ))}
                </div>
              </div>

              {/* KPI Cards */}
              <div className="grid grid-cols-4 gap-3 text-xs">
                <KpiCard label="平均每期出糗密度" value={`${result.blunder_density} 次/期`} color="text-rose-300" />
                <KpiCard label="平均每期高光纠错" value={`${result.correction_density} 次/期`} color="text-emerald-300" />
                <KpiCard label="团灭次数" value={`${result.wipe_count} 次`} color="text-amber-300" />
                <KpiCard label="绝境救济触发" value={`${result.catchup_triggers} 人次`} color="text-cyan-300" />
              </div>

              {/* Shard Convergence Line Chart (SVG) */}
              <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2">
                <div className="text-xs font-bold text-slate-200">
                  {agents.length} 位常驻角色生命源质收敛曲线 (进化终局线 X = {result.target_shards_X})
                </div>
                <ShardLineChart
                  curves={result.shard_curves}
                  targetX={result.target_shards_X}
                  episodes={result.episodes_run}
                  agentColor={agentColor}
                  agentName={agentName}
                />
              </div>

              {/* Trust Distribution & Episode Table */}
              <div className="grid grid-cols-2 gap-4">
                <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2 text-xs">
                  <div className="font-bold text-violet-300">跨期信任度分布 (56 条有向边)</div>
                  {Object.entries(result.trust_distribution).map(([bucket, count]) => (
                    <div key={bucket} className="space-y-0.5">
                      <div className="flex justify-between text-[11px]">
                        <span className="text-slate-300">{bucket}</span>
                        <span className="font-mono text-slate-400">{count}</span>
                      </div>
                      <div className="h-2 bg-slate-950 rounded-full overflow-hidden">
                        <div
                          className="h-full bg-violet-500 rounded-full"
                          style={{ width: `${Math.min(100, (count / 56) * 100)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>

                <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2 text-xs">
                  <div className="font-bold text-cyan-300">逐期演练战报</div>
                  <div className="space-y-1.5 max-h-48 overflow-y-auto">
                    {result.episode_summaries.map((ep) => (
                      <div
                        key={ep.episode_number}
                        className="p-2 rounded bg-slate-950/70 border border-slate-800 flex items-center justify-between text-[11px]"
                      >
                        <div>
                          <span className="font-mono text-cyan-300 mr-1.5">EP{ep.episode_number}</span>
                          <span className="text-slate-300">{ep.stage_mode}</span>
                        </div>
                        <div className="flex items-center gap-2 font-mono">
                          <span className={ep.cleared ? "text-emerald-400" : "text-rose-400"}>
                            {ep.cleared ? "通关" : "团灭"}
                          </span>
                          <span className="text-rose-300">😂{ep.blunder_count}</span>
                          <span className="text-emerald-300">✨{ep.correction_count}</span>
                          <span className="text-amber-300">🔪{ep.pact_betrayed_count}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

const ParamRow: React.FC<{ label: string; value: number; onChange: (v: number) => void }> = ({
  label,
  value,
  onChange,
}) => (
  <div className="flex items-center justify-between gap-2">
    <span className="text-slate-300">{label}</span>
    <input
      type="number"
      value={value}
      onChange={(e) => onChange(Number(e.target.value) || 0)}
      className="w-16 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-right font-mono text-cyan-300"
    />
  </div>
);

const KpiCard: React.FC<{ label: string; value: string; color: string }> = ({
  label,
  value,
  color,
}) => (
  <div className="p-3 rounded-xl bg-slate-900/80 border border-slate-800">
    <div className="text-[10px] text-slate-400">{label}</div>
    <div className={`text-base font-bold font-mono mt-1 ${color}`}>{value}</div>
  </div>
);

const ShardLineChart: React.FC<{
  curves: Record<string, number[]>;
  targetX: number;
  episodes: number;
  agentColor: (id: string) => string;
  agentName: (id: string) => string;
}> = ({ curves, targetX, episodes, agentColor, agentName }) => {
  const W = 560;
  const H = 220;
  const padL = 36;
  const padR = 16;
  const padT = 16;
  const padB = 28;

  const maxVal = Math.max(
    targetX + 1,
    ...Object.values(curves).flatMap((arr) => arr)
  );
  const xFor = (ep: number) => padL + (ep / Math.max(1, episodes)) * (W - padL - padR);
  const yFor = (val: number) => H - padB - (val / maxVal) * (H - padT - padB);

  return (
    <div className="space-y-2">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56 bg-slate-950/70 rounded-lg border border-slate-800">
        {/* Horizontal grid */}
        {[0, Math.round(targetX / 2), targetX].map((v) => (
          <g key={v}>
            <line
              x1={padL}
              y1={yFor(v)}
              x2={W - padR}
              y2={yFor(v)}
              stroke={v === targetX ? "#f59e0b" : "#1e293b"}
              strokeDasharray={v === targetX ? "4 4" : undefined}
            />
            <text x={padL - 6} y={yFor(v) + 3} textAnchor="end" fill="#94a3b8" fontSize="9.5">
              {v}
            </text>
          </g>
        ))}

        {/* X ticks */}
        {Array.from({ length: episodes + 1 }, (_, i) => (
          <text
            key={i}
            x={xFor(i)}
            y={H - 8}
            textAnchor="middle"
            fill="#94a3b8"
            fontSize="9.5"
          >
            {i === 0 ? "开局" : `EP${i}`}
          </text>
        ))}

        {/* Curves */}
        {Object.entries(curves).map(([aid, vals]) => {
          const pts = vals.map((v, idx) => `${xFor(idx)},${yFor(v)}`).join(" ");
          return (
            <polyline
              key={aid}
              fill="none"
              stroke={agentColor(aid)}
              strokeWidth={2.2}
              strokeOpacity={0.9}
              points={pts}
            />
          );
        })}
      </svg>

      {/* Legend */}
      <div className="flex flex-wrap gap-2 text-[11px]">
        {Object.entries(curves).map(([aid, vals]) => (
          <span
            key={aid}
            className="flex items-center gap-1.5 px-2 py-0.5 rounded bg-slate-950 border border-slate-800"
          >
            <span
              className="w-2.5 h-2.5 rounded-full"
              style={{ backgroundColor: agentColor(aid) }}
            />
            <span className="text-slate-200">{agentName(aid)}</span>
            <span className="font-mono text-cyan-300">{vals[vals.length - 1]}</span>
          </span>
        ))}
      </div>
    </div>
  );
};
