from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from .config_loader import list_stages, load_economy_config, load_models_config, load_stage
from .engine import EpisodeController
from .memory_store import MemoryStore
from .models import (
    CalibrationEpisodeSummary,
    CalibrationRequest,
    CalibrationResult,
    PactStatus,
)


def run_sandbox_calibration(req: CalibrationRequest) -> CalibrationResult:
    """
    沙盒压测面板 (Calibration Lab)：
    在隔离临时记忆库中连跑 3~5 期混合关卡（纯合作 / 半合作 / 对抗），
    可视化呈现生命源质收敛曲线、出糗/纠错密度、团灭与追赶机制触发次数及信任度分布。
    """
    models_cfg = load_models_config()
    economy = req.economy_override or load_economy_config()
    all_stages = list_stages()
    if not all_stages:
        raise ValueError("No stage YAML files available for calibration.")

    # Build stage sequence cycling through playable (non-draft) stages by default
    playable_stages = [
        s for s in all_stages if s.valid_actions_map and s.standard_answer.required_milestones
    ]
    default_pool = playable_stages or all_stages
    stage_ids = req.stage_sequence or [s.stage_id for s in default_pool]
    agent_ids = [a.id for a in models_cfg.agents]

    shard_curves: Dict[str, List[int]] = {aid: [0] for aid in agent_ids}
    episode_summaries: List[CalibrationEpisodeSummary] = []

    total_blunders = 0
    total_corrections = 0
    wipe_count = 0
    catchup_triggers = 0
    finale_reached_ep: Optional[int] = None

    with tempfile.TemporaryDirectory(prefix="void_corridor_cal_") as tmpdir:
        temp_store = MemoryStore(base_dir=Path(tmpdir))
        temp_store.load_season_state(agent_ids)
        temp_store.load_relationships(agent_ids)

        for ep_idx in range(1, req.episodes + 1):
            sid = stage_ids[(ep_idx - 1) % len(stage_ids)]
            stage = load_stage(sid).model_copy(deep=True)
            stage.episode_number = ep_idx

            ctrl = EpisodeController(
                stage=stage,
                models_cfg=models_cfg,
                economy=economy,
                memory_store=temp_store,
                execution_mode="sandbox",
                use_antigravity=req.use_antigravity,
                seed=req.seed + ep_idx * 97,
                persist_outputs=False,
            )
            ctrl.run_to_completion()
            rep = ctrl.session.settlement
            assert rep is not None

            # Persist into temp_store so next episode inherits shards, catchup counters, decayed trust & character growth
            temp_store.save_season_state(ctrl.season_state)
            temp_store.save_relationships(ctrl.relationships)
            temp_store.save_character_growth(ctrl.character_growth)
            temp_store.append_journals(ctrl.session.journals_generated, stage)

            ep_blunders = sum(r.blunder_count for r in rep.agent_results)
            ep_corr = sum(r.hero_correction_count for r in rep.agent_results)
            ep_honored = sum(1 for p in rep.pact_verdicts if p.status == PactStatus.HONORED)
            ep_betrayed = sum(1 for p in rep.pact_verdicts if p.status == PactStatus.BETRAYED)

            total_blunders += ep_blunders
            total_corrections += ep_corr
            if not rep.cleared:
                wipe_count += 1
            catchup_triggers += sum(1 for r in rep.agent_results if r.catchup_bonus > 0)

            if rep.finale_triggered and finale_reached_ep is None:
                finale_reached_ep = ep_idx

            shards_after = {r.agent_id: r.shards_after for r in rep.agent_results}
            for aid in agent_ids:
                prev_val = shard_curves[aid][-1]
                shard_curves[aid].append(shards_after.get(aid, prev_val))

            episode_summaries.append(
                CalibrationEpisodeSummary(
                    episode_number=ep_idx,
                    stage_id=stage.stage_id,
                    stage_mode=stage.stage_mode,
                    cleared=rep.cleared,
                    blunder_count=ep_blunders,
                    correction_count=ep_corr,
                    pact_honored_count=ep_honored,
                    pact_betrayed_count=ep_betrayed,
                    shards_after=shards_after,
                )
            )

        final_rel = temp_store.load_relationships(agent_ids)

    # Trust distribution buckets
    buckets = {
        "死敌 (≤-30)": 0,
        "猜忌 (-29~-5)": 0,
        "中立 (-4~+14)": 0,
        "友好 (+15~+39)": 0,
        "死党 (≥+40)": 0,
    }
    for src, row in final_rel.trust_matrix.items():
        for dst, val in row.items():
            if val <= -30:
                buckets["死敌 (≤-30)"] += 1
            elif val <= -5:
                buckets["猜忌 (-29~-5)"] += 1
            elif val <= 14:
                buckets["中立 (-4~+14)"] += 1
            elif val <= 39:
                buckets["友好 (+15~+39)"] += 1
            else:
                buckets["死党 (≥+40)"] += 1

    max_shards = max((curve[-1] for curve in shard_curves.values()), default=0)
    min_shards = min((curve[-1] for curve in shard_curves.values()), default=0)
    spread = max_shards - min_shards

    recommendations: List[str] = []
    if finale_reached_ep is not None and finale_reached_ep <= 3:
        verdict = "⚠️ 出分过快：终局阈值在 3 期以内被提前击穿，建议提高 target_shards_X 或调低半合作/对抗奖励。"
        recommendations.append("建议将 target_shards_X 提高至 14 或下调 versus_win_each 至 1。")
    elif max_shards == 0:
        verdict = "⚠️ 僵局警告：全员零分停滞，建议放宽 max_mistakes 或检查团灭惩罚。"
        recommendations.append("建议增加关卡容错次数 max_mistakes 或开启绝境救济金。")
    else:
        verdict = (
            f"✅ 经济节奏健康：{req.episodes} 期后最高源质 {max_shards}/{economy.season.target_shards_X}，"
            f"头尾极差 {spread}，兼具悬念与追赶空间。"
        )
        if spread >= 6:
            recommendations.append("头尾分差较大，可考虑缩短 catchup_mechanism 触发期数至 1~2 期以增强翻盘悬念。")
        else:
            recommendations.append("生命源质梯度分布均衡，适合按纯合作 → 半合作 → 对抗的混排节奏进入正式录制。")

    if total_blunders == 0:
        recommendations.append("当前出糗密度偏低，可在剧本工坊中增加更具诱惑力的假线索与陷阱动作。")

    return CalibrationResult(
        episodes_run=req.episodes,
        seed=req.seed,
        target_shards_X=economy.season.target_shards_X,
        finale_reached_episode=finale_reached_ep,
        total_blunders=total_blunders,
        total_corrections=total_corrections,
        blunder_density=round(total_blunders / max(1, req.episodes), 2),
        correction_density=round(total_corrections / max(1, req.episodes), 2),
        wipe_count=wipe_count,
        catchup_triggers=catchup_triggers,
        shard_curves=shard_curves,
        trust_distribution=buckets,
        final_trust_matrix=final_rel.trust_matrix,
        episode_summaries=episode_summaries,
        economy_health_verdict=verdict,
        recommendations=recommendations,
    )
