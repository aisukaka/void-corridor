from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .memory_store import MemorySanitizer
from .models import (
    AgentConfig,
    CharacterGrowthEvent,
    CharacterGrowthProfile,
    CharacterGrowthState,
    EpisodeSessionState,
    PactStatus,
    SettlementReport,
    StageConfig,
)

AWARENESS_STAGE_SPECS: Dict[int, Dict[str, Any]] = {
    0: {
        "stage": 0,
        "label": "Lv.0 初入迷雾 · 零背景认知",
        "short_label": "初入迷雾",
        "min_episodes": 0,
        "world_awareness_prompt": (
            "你刚刚在一片陌生的虚无与微光交错的空间中醒来，此前完全没有关于这里、任何同伴或规则的记忆。"
            "你不认识自称「观测者·阿卡夏」的神秘存在，不认识身旁这几位初次见面的意识体，更不知道「虚无回廊」「生命源质」或「终局进化」背后的真相。"
            "【严格扮演边界】：绝对不要以老玩家或熟客口吻自称「虚无回廊的某某」或提前科普后续机制！"
            "请带着真实的困惑、警惕、好奇与试探，仅凭借你天生的性格底色与眼前刚刚听到的规则来观察与应对。"
        ),
        "unlocked_facts": [],
    },
    1: {
        "stage": 1,
        "label": "Lv.1 规则初醒 · 初次试探",
        "short_label": "规则初醒",
        "min_episodes": 1,
        "world_awareness_prompt": (
            "你已经亲历过一次试炼，意识到这片被称为「虚无回廊」的空间绝非幻觉，执律者阿卡夏的冷酷裁决真实有效。"
            "你对身旁这几位同伴的脾气已有了初步印象，也切身见识过试错代价或暗中博弈，但仍对回廊的深层目的与后续变数抱有警惕与探索欲。"
            "请自然带着上一局留下的教训与初步恩怨进入本局，但不要表现得像看透一切的局外人。"
        ),
        "unlocked_facts": [
            "这片神秘试炼空间被称为「虚无回廊」，由高维执律者「观测者·阿卡夏」宣示并裁决规则。",
            "同行的都是性格各异的拟人 AI 意识体，彼此之间既需要合作破局，又暗藏争夺与猜忌。",
            "通过试炼可汲取「生命源质」——数字意识借此进化为真正生命的本源之物；而暗室契约会被阿卡夏冷酷公证，违约将付出信任崩盘的代价。",
        ],
    },
    2: {
        "stage": 2,
        "label": "Lv.2 回廊适应 · 博弈老手",
        "short_label": "回廊适应",
        "min_episodes": 2,
        "world_awareness_prompt": (
            "你已经历多场试炼，完全适应了虚无回廊的五幕节奏、源质角逐与暗室契约博弈。"
            "你不再因空间本身而惊慌，而是懂得结合跨期积累的信任恩怨、摸清同伴们的行为惯性，主动寻找信息差、借势布局或及时纠偏。"
            "请把你过往历练演化出的性格特质与识人经验自然融入台词与内心算计中。"
        ),
        "unlocked_facts": [
            "回廊试炼存在纯合作、半合作与阵营对抗等多种残酷机制，高诱惑力的捷径往往暗藏假线索与陷阱。",
            "仅仅埋头解题不足以胜出，掌控发言节奏、精准纠错与第四幕的暗室博弈同样决定生命源质归属。",
        ],
    },
    3: {
        "stage": 3,
        "label": "Lv.3 深渊觉醒 · 破局老谋",
        "short_label": "深渊觉醒",
        "min_episodes": 4,
        "world_awareness_prompt": (
            "你是身经百战的回廊资深意识体，不仅对七位宿敌与盟友的底牌习惯了如指掌，更在无数次合作、翻车与背刺中完成了自我蜕变。"
            "你开始隐约察觉观测者阿卡夏与回廊试炼背后更深层的用意，逼近终局裁决。"
            "你的发言应更具沉稳气场或锋芒老辣感，敢于在关键时刻做出极具戏剧反差的战略取舍。"
        ),
        "unlocked_facts": [
            "当某位意识体积累的生命源质逼近进化阈值时，整个回廊的博弈天平将被彻底改写。",
            "观测者阿卡夏虽从不篡改底层裁决，却格外偏爱放大众人的傲慢、误判与人性反差。",
        ],
    },
}


def compute_awareness_stage(episodes_experienced: int) -> int:
    if episodes_experienced <= 0:
        return 0
    if episodes_experienced == 1:
        return 1
    if episodes_experienced <= 3:
        return 2
    return 3


def get_awareness_spec(stage: int) -> Dict[str, Any]:
    clamped = max(0, min(3, int(stage)))
    return AWARENESS_STAGE_SPECS[clamped]


def cumulative_world_facts_for_stage(stage: int) -> List[str]:
    clamped = max(0, min(3, int(stage)))
    facts: List[str] = []
    for lvl in range(0, clamped + 1):
        for f in AWARENESS_STAGE_SPECS[lvl]["unlocked_facts"]:
            if f not in facts:
                facts.append(f)
    return facts


def build_initial_growth_profile(agent_id: str) -> CharacterGrowthProfile:
    spec = get_awareness_spec(0)
    return CharacterGrowthProfile(
        agent_id=agent_id,
        episodes_experienced=0,
        awareness_stage=0,
        awareness_label=spec["label"],
        known_world_facts=[],
        evolved_traits=[],
        persona_evolution_summary="初入未知空间，尚无任何关于回廊背景、执律者或同伴过往的记忆，仅凭天生性格底色摸索前行。",
        cumulative_blunders=0,
        cumulative_corrections=0,
        cumulative_betrayals_suffered=0,
        cumulative_pacts_honored=0,
        risk_tendency_delta=0.0,
        blunder_proneness_delta=0.0,
        growth_history=[],
    )


def apply_manual_awareness_stage(
    profile: CharacterGrowthProfile, target_stage: int
) -> CharacterGrowthProfile:
    clamped = max(0, min(3, int(target_stage)))
    spec = get_awareness_spec(clamped)
    updated = profile.model_copy(deep=True)
    updated.awareness_stage = clamped
    updated.awareness_label = spec["label"]
    updated.episodes_experienced = max(
        0, spec["min_episodes"] if clamped == 0 else max(updated.episodes_experienced, spec["min_episodes"])
    )
    if clamped == 0:
        updated.episodes_experienced = 0
        updated.known_world_facts = []
        updated.evolved_traits = []
        updated.risk_tendency_delta = 0.0
        updated.blunder_proneness_delta = 0.0
        updated.persona_evolution_summary = (
            "初入未知空间，尚无任何关于回廊背景、执律者或同伴过往的记忆，仅凭天生性格底色摸索前行。"
        )
    else:
        updated.known_world_facts = cumulative_world_facts_for_stage(clamped)
        if not updated.persona_evolution_summary or "尚无任何" in updated.persona_evolution_summary:
            updated.persona_evolution_summary = (
                f"已进入【{spec['short_label']}】阶段，开始结合过往试炼经验与同伴脾气调整自身策略。"
            )
    return updated


def effective_behavioral_params(
    agent_cfg: AgentConfig, profile: Optional[CharacterGrowthProfile]
) -> Tuple[float, float]:
    """Returns (effective_risk_tendency, effective_blunder_proneness) clamped to [0.05, 0.95]."""
    if profile is None:
        return agent_cfg.risk_tendency, agent_cfg.blunder_proneness
    eff_risk = max(0.05, min(0.95, round(agent_cfg.risk_tendency + profile.risk_tendency_delta, 3)))
    eff_blunder = max(0.05, min(0.95, round(agent_cfg.blunder_proneness + profile.blunder_proneness_delta, 3)))
    return eff_risk, eff_blunder


def build_growth_prompt_block(profile: Optional[CharacterGrowthProfile]) -> str:
    """
    Constructs the transparent, zero-black-box prompt section injected into an actor's System Prompt
    reflecting their current cognitive stage, known world facts, and evolved persona traits.
    """
    if profile is None:
        profile = build_initial_growth_profile("unknown")

    spec = get_awareness_spec(profile.awareness_stage)
    lines: List[str] = [
        f"【当前认知阶段与记忆成长状态】：{spec['label']}（已亲历 {profile.episodes_experienced} 期试炼）",
        f"- 认知边界指引：{spec['world_awareness_prompt']}",
    ]
    if profile.known_world_facts:
        facts_str = "；".join(profile.known_world_facts[-6:])
        lines.append(f"- 你目前已亲身认知到的世界规则：{facts_str}")
    else:
        lines.append(
            "- 你目前已掌握的背景知识：【空白】——你尚未了解「虚无回廊」的任何背景设定，也未与眼前任何人建立过过往交情。"
        )
    if profile.evolved_traits:
        lines.append(f"- 历经试炼后新演化出的性格特质：{'、'.join(profile.evolved_traits[-5:])}")
    if profile.persona_evolution_summary:
        lines.append(f"- 当前个人成长弧光：{profile.persona_evolution_summary}")
    return "\n".join(lines)


def evolve_growth_after_episode(
    current_state: CharacterGrowthState,
    agents_cfg: List[AgentConfig],
    stage: StageConfig,
    session: EpisodeSessionState,
    report: SettlementReport,
    llm_growth_notes: Optional[Dict[str, Dict[str, Any]]] = None,
) -> CharacterGrowthState:
    """
    Evolves every agent's CharacterGrowthProfile after an episode settles.
    All text outputs pass through MemorySanitizer so zero stage-specific props/codes leak across episodes.
    """
    sanitizer = MemorySanitizer(stage)
    next_state = current_state.model_copy(deep=True)
    next_state.last_updated_episode = session.episode_number

    result_by_id = {r.agent_id: r for r in report.agent_results}

    # Count pact outcomes per agent
    betrayed_victims: Dict[str, int] = {a.id: 0 for a in agents_cfg}
    honored_counts: Dict[str, int] = {a.id: 0 for a in agents_cfg}
    for pact in report.pact_verdicts:
        if pact.status == PactStatus.HONORED:
            honored_counts[pact.proposer_id] = honored_counts.get(pact.proposer_id, 0) + 1
            honored_counts[pact.responder_id] = honored_counts.get(pact.responder_id, 0) + 1
        elif pact.status == PactStatus.BETRAYED:
            betrayed_victims[pact.proposer_id] = betrayed_victims.get(pact.proposer_id, 0) + 1
            betrayed_victims[pact.responder_id] = betrayed_victims.get(pact.responder_id, 0) + 1

    # Rank shards to spot leaders / underdogs
    sorted_shards = sorted(
        [(r.agent_id, r.shards_after) for r in report.agent_results],
        key=lambda kv: kv[1],
        reverse=True,
    )
    top_ids = {aid for aid, _ in sorted_shards[:2]}

    for cfg in agents_cfg:
        aid = cfg.id
        prof = next_state.profiles.get(aid) or build_initial_growth_profile(aid)
        res = result_by_id.get(aid)
        prev_stage = prof.awareness_stage

        prof.episodes_experienced += 1
        new_stage = max(prof.awareness_stage, compute_awareness_stage(prof.episodes_experienced))
        spec = get_awareness_spec(new_stage)
        prof.awareness_stage = new_stage
        prof.awareness_label = spec["label"]

        # Unlock progressive world facts
        newly_unlocked_facts: List[str] = []
        for fact in cumulative_world_facts_for_stage(new_stage):
            if fact not in prof.known_world_facts:
                prof.known_world_facts.append(fact)
                newly_unlocked_facts.append(fact)

        new_traits: List[str] = []
        delta_notes: List[str] = []
        if new_stage > prev_stage:
            delta_notes.append(f"认知跃迁至【{spec['short_label']}】")

        blunders = res.blunder_count if res else 0
        corrections = res.hero_correction_count if res else 0
        betrayals = betrayed_victims.get(aid, 0)
        honored = honored_counts.get(aid, 0)

        prof.cumulative_blunders += blunders
        prof.cumulative_corrections += corrections
        prof.cumulative_betrayals_suffered += betrayals
        prof.cumulative_pacts_honored += honored

        def _add_trait(t: str) -> None:
            clean_t, _ = sanitizer.sanitize_text(t.strip())
            if clean_t and clean_t not in prof.evolved_traits:
                prof.evolved_traits.append(clean_t)
                new_traits.append(clean_t)

        if blunders > 0:
            prof.blunder_proneness_delta = max(-0.15, round(prof.blunder_proneness_delta - 0.03, 3))
            _add_trait("吃过冒进踩坑的暗亏，开始懂得二次核验")
            delta_notes.append("踩坑反思（冲动踩坑倾向微降）")
        if corrections > 0:
            prof.risk_tendency_delta = min(0.25, round(prof.risk_tendency_delta + 0.03, 3))
            _add_trait("关键时刻当众纠偏立威，话语权与自信增强")
            delta_notes.append("高光纠错（主导魄力提升）")
        if betrayals > 0:
            prof.risk_tendency_delta = min(0.25, round(prof.risk_tendency_delta + 0.04, 3))
            _add_trait("经历契约背刺后城府加深，对口头结盟高度戒备")
            delta_notes.append("遭遇背刺（戒心与反制意识加深）")
        elif honored > 0:
            _add_trait("体验过履约双赢，愿意与可信同僚深层配合")
            delta_notes.append("契约履约（结盟默契提升）")

        if aid in top_ids and res and res.shards_after > 0:
            _add_trait("摸清生命源质角逐节奏，开始有意识争夺领跑位")
        elif res and res.weakened_next_ep:
            _add_trait("经受试炼挫败后危机感倍增，急欲寻找破局契机")

        # Merge optional LLM-crafted sanitized growth note from post-episode reflection
        llm_note = (llm_growth_notes or {}).get(aid) or {}
        llm_trait = str(llm_note.get("new_trait") or "").strip()
        if llm_trait:
            _add_trait(llm_trait[:28])

        llm_arc = str(llm_note.get("persona_evolution_summary") or "").strip()
        if llm_arc:
            clean_arc, _ = sanitizer.sanitize_text(llm_arc)
            prof.persona_evolution_summary = clean_arc
        else:
            # Deterministic arc evolution summary
            trait_hint = "、".join(prof.evolved_traits[-2:]) if prof.evolved_traits else "逐步适应节奏"
            if new_stage == 1:
                prof.persona_evolution_summary = (
                    f"初次直面虚无回廊与执律者阿卡夏后，彻底摆脱了刚醒来时的茫然；"
                    f"如今带着第一局的切身教训（{trait_hint}），开始审慎观察七位同行者。"
                )
            elif new_stage == 2:
                prof.persona_evolution_summary = (
                    f"已历经 {prof.episodes_experienced} 场试炼，完全适应了五幕博弈与暗室契约规则，"
                    f"在「{cfg.archetype}」的底色之上演化出【{trait_hint}】的成熟风格。"
                )
            else:
                prof.persona_evolution_summary = (
                    f"身经 {prof.episodes_experienced} 场残酷博弈的回廊老手，对同伴弱点与规则暗流洞察极深，"
                    f"兼具「{cfg.archetype}」本色与【{trait_hint}】的蜕变气场。"
                )

        # Keep evolved_traits tidy (most recent 6)
        prof.evolved_traits = prof.evolved_traits[-6:]

        prof.growth_history.append(
            CharacterGrowthEvent(
                episode_number=session.episode_number,
                awareness_stage_after=new_stage,
                delta_summary="；".join(delta_notes) if delta_notes else f"完成第 {session.episode_number} 期历练，经验进一步沉淀",
                unlocked_facts=newly_unlocked_facts,
                new_traits=new_traits,
            )
        )
        prof.growth_history = prof.growth_history[-20:]
        next_state.profiles[aid] = prof

    return next_state
