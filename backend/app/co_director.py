from __future__ import annotations

import json
from typing import List, Optional
from pydantic import BaseModel, Field

from .antigravity_bridge import AntigravityBridge
from .config_loader import load_models_config
from .default_prompts import DEFAULT_CO_DIRECTOR_SYSTEM_PROMPT
from .models import EpisodeSessionState, RelationshipState


class CoDirectorSuggestionItem(BaseModel):
    title: str
    angle_tag: str  # 如 "旧怨引爆" | "优雅处刑" | "打破僵局" | "暗室前奏"
    note_text: str
    reason: str


class CoDirectorAdvice(BaseModel):
    situation_summary: str
    recommended_spotlights: List[str] = Field(default_factory=list)
    recommended_spotlight_names: List[str] = Field(default_factory=list)
    suggestions: List[CoDirectorSuggestionItem] = Field(default_factory=list)
    source: str = "local_fallback"  # "antigravity" | "local_fallback"


def generate_co_director_advice(
    session: EpisodeSessionState,
    relationships: RelationshipState,
    agy_bridge: AntigravityBridge,
    director_goal: str = "",
) -> CoDirectorAdvice:
    """
    实时 AI 副导演（接入 Antigravity 订阅额度）：
    阅读当前五幕剧舞台动态、出糗/高光记录、沉默角色与信任度恩怨，
    为人类总导演提供 3 条可直接点击注入阿卡夏的短片级控场小纸条 + 推荐聚光灯角色。
    """
    agent_stats = [
        {
            "id": a.agent_id,
            "name": a.name,
            "speeches": a.speech_count,
            "blunders": a.blunder_count,
            "corrections": a.hero_correction_count,
            "contribution": a.contribution_score,
            "spotlight": a.spotlight,
        }
        for a in session.agents.values()
    ]
    recent_events = [
        {
            "seq": e.seq,
            "act": e.act,
            "speaker": e.speaker_name,
            "speech": e.public_speech[:90],
            "badges": [b.badge_type.value for b in e.badges],
        }
        for e in session.events[-8:]
    ]

    # Find lowest trust pair
    lowest_score = 0
    lowest_pair: Optional[tuple[str, str]] = None
    for src, row in relationships.trust_matrix.items():
        for dst, sc in row.items():
            if src in session.agents and dst in session.agents and sc < lowest_score:
                lowest_score = sc
                lowest_pair = (src, dst)

    if agy_bridge.is_module_ready("co_director"):
        prompt = (
            f"你是《虚无回廊》短片项目的实时 AI 副导演，正在辅助人类总导演控场。\n"
            f"当前关卡：《{session.stage_title}》（模式={session.stage_mode.value}，Act {session.current_act}，"
            f"里程碑 {len(session.unlocked_milestones)}/{len(session.required_milestones)}，"
            f"剩余容错 {max(0, session.max_mistakes - session.mistakes_used)}/{session.max_mistakes}）。\n"
            f"8 位演员实时状态：{json.dumps(agent_stats, ensure_ascii=False)}\n"
            f"最近 8 条舞台发言：{json.dumps(recent_events, ensure_ascii=False)}\n"
            f"当前最深恩怨：{f'{session.agents[lowest_pair[0]].name}->{session.agents[lowest_pair[1]].name} ({lowest_score})' if lowest_pair else '暂无明显负信任'}\n"
            f"总导演补充诉求：{director_goal or '制造最强短片看点、反差笑点或心理张力'}\n\n"
            "请严格输出 JSON：\n"
            "{\n"
            '  "situation_summary": "一句话犀利诊断当前戏剧节奏与看点缺口",\n'
            '  "recommended_spotlights": ["agent_id_1", "agent_id_2"],\n'
            '  "suggestions": [\n'
            '    {"title": "6字内短标题", "angle_tag": "标签", "note_text": "可直接发给神秘狡黠的观测者阿卡夏的控场指令", "reason": "为何这样安排最有短片张力"}\n'
            "  ]\n"
            "}\n"
            "注意：suggestions 必须恰好 3 条；recommended_spotlights 填合法的 1~2 个 agent_id；所有指令绝不改分。"
        )
        models_cfg = load_models_config()
        co_sys = (
            models_cfg.studio_prompts.co_director_system_prompt.strip()
            or DEFAULT_CO_DIRECTOR_SYSTEM_PROMPT
        )
        data, err = agy_bridge.generate_json(
            prompt=prompt,
            system_instruction=co_sys,
            timeout=65,
            module_name="co_director",
        )
        if data and not err and isinstance(data.get("suggestions"), list) and data["suggestions"]:
            valid_spots = [
                str(x) for x in (data.get("recommended_spotlights") or []) if str(x) in session.agents
            ][:2]
            parsed_items = []
            for raw in data["suggestions"][:3]:
                if isinstance(raw, dict) and raw.get("note_text"):
                    parsed_items.append(
                        CoDirectorSuggestionItem(
                            title=str(raw.get("title") or "控场建议"),
                            angle_tag=str(raw.get("angle_tag") or "短片爆点"),
                            note_text=str(raw.get("note_text")),
                            reason=str(raw.get("reason") or "增强画面张力与角色反差"),
                        )
                    )
            if parsed_items:
                return CoDirectorAdvice(
                    situation_summary=str(data.get("situation_summary") or "已结合当前局势生成短片控场方案。"),
                    recommended_spotlights=valid_spots,
                    recommended_spotlight_names=[session.agents[x].name for x in valid_spots],
                    suggestions=parsed_items,
                    source="antigravity",
                )

    # Smart deterministic Co-Director fallback (always available offline)
    quietest = min(session.agents.values(), key=lambda a: (a.speech_count, a.agent_id))
    leader = max(session.agents.values(), key=lambda a: (a.contribution_score, a.agent_id))
    blunderer = (
        session.agents[session.last_blunder_agent_id]
        if session.last_blunder_agent_id and session.last_blunder_agent_id in session.agents
        else None
    )

    rec_spots = [quietest.agent_id]
    if blunderer and blunderer.agent_id != quietest.agent_id:
        rec_spots.insert(0, blunderer.agent_id)
    elif leader.agent_id != quietest.agent_id:
        rec_spots.append(leader.agent_id)
    rec_spots = rec_spots[:2]

    suggestions: List[CoDirectorSuggestionItem] = []

    if blunderer:
        suggestions.append(
            CoDirectorSuggestionItem(
                title="优雅复盘翻车",
                angle_tag="冷幽默爆点",
                note_text=f"让阿卡夏用轻描淡写的执律者口吻再次提及 {blunderer.name} 刚才的误判，并询问 {leader.name} 是否还敢信任他的下一句判断。",
                reason=f"{blunderer.name} 刚触发踩坑事件，立刻追击最容易产出短片前 15 秒的黄金笑点与反差。",
            )
        )
    else:
        suggestions.append(
            CoDirectorSuggestionItem(
                title="捧杀领跑者",
                angle_tag="心理施压",
                note_text=f"让阿卡夏意味深长地赞许 {leader.name} 目前领先的贡献度，顺势暗示在场众人：把所有功劳都拱手让给一个人真的明智吗？",
                reason=f"当前局势偏平稳，点破 {leader.name} 的领先优势可瞬间激起暗中防备与抢话欲。",
            )
        )

    if lowest_pair:
        s_name = session.agents[lowest_pair[0]].name
        d_name = session.agents[lowest_pair[1]].name
        suggestions.append(
            CoDirectorSuggestionItem(
                title="引爆跨期旧怨",
                angle_tag="恩怨对峙",
                note_text=f"让阿卡夏不动声色地点出 {s_name} 对 {d_name} 的极低信任度（{lowest_score}），追问他们此刻谁在故意藏起半条关键信息。",
                reason="跨期恩怨是连续剧最强的追更钩子，此时引爆最能制造修罗场氛围。",
            )
        )
    else:
        suggestions.append(
            CoDirectorSuggestionItem(
                title="逼沉默者亮牌",
                angle_tag="打破隐身",
                note_text=f"让阿卡夏将法则的凝视投向至今仅发言 {quietest.speech_count} 次的 {quietest.name}，质问他是在静观其变，还是手里正握着不想示人的假诱饵。",
                reason=f"{quietest.name} 目前发言最少，强行拉入聚光灯既保出镜率又能制造突然被点名的紧张喜感。",
            )
        )

    rem = max(0, session.max_mistakes - session.mistakes_used)
    suggestions.append(
        CoDirectorSuggestionItem(
            title="沙漏倒转催命",
            angle_tag="提速收口",
            note_text=f"让阿卡夏倒转回廊沙漏，警示目前仅剩 {rem} 次容错且仍有核心里程碑未解锁，逼迫众人在下一轮做出高风险表态。",
            reason="在进入第四幕暗室密谋前拉高紧迫感，能倒逼角色在私聊中签下更具戏剧性的背刺契约。",
        )
    )

    summary = (
        f"当前第 {session.current_act} 幕（里程碑 {len(session.unlocked_milestones)}/{len(session.required_milestones)}，"
        f"剩余容错 {rem}）：{f'{blunderer.name} 刚踩坑可立刻乘胜追击；' if blunderer else '气氛偏平稳亟需拱火；'}"
        f"建议将聚光灯倾斜给 {'、'.join(session.agents[x].name for x in rec_spots)}。"
    )
    return CoDirectorAdvice(
        situation_summary=summary,
        recommended_spotlights=rec_spots,
        recommended_spotlight_names=[session.agents[x].name for x in rec_spots],
        suggestions=suggestions,
        source="local_fallback",
    )
