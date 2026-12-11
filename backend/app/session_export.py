from __future__ import annotations

import csv
import io
import json
from typing import Dict, List

from .models import EpisodeSessionState, StageConfig, utc_now_iso

MODE_CN: Dict[str, str] = {
    "pure_coop": "纯合作模式 (pure_coop)",
    "semi_coop": "半合作博弈 (semi_coop)",
    "versus": "阵营对抗 (versus)",
}

ACT_NAMES: Dict[int, str] = {
    1: "第一幕 · 降临入场",
    2: "第二幕 · 线索勘查与首轮交锋",
    3: "第三幕 · 迷局深水区与焦点激辩",
    4: "第四幕 · 暗室密谋与结构化契约",
    5: "第五幕 · 终局裁定与赛后复盘",
}


def build_storyboard_markdown(session: EpisodeSessionState, stage: StageConfig) -> str:
    """
    Exports a video-director-ready Markdown storyboard script organized by Act 1~5,
    complete with interactive prop outcomes, inner OS, spoken dialogue, visual camera beats,
    encrypted pacts, and settlement ledger.
    """
    lines: List[str] = []
    lines.append(f"# 《{session.stage_title}》· 导演分镜与推演实录")
    lines.append("")
    lines.append("## 剧集元信息")
    lines.append(f"- **期数**：第 {session.episode_number} 期 (`{session.stage_id}`)")
    lines.append(
        f"- **模式**：{MODE_CN.get(session.stage_mode.value, session.stage_mode.value)} · "
        f"运行通道：{'🌐 正式多模型 API (live)' if session.execution_mode == 'live' else '⚡ 沙盒 AGY 模拟 (sandbox)'}"
    )
    lines.append(f"- **会话 ID / 分支**：`{session.session_id}` / `{session.active_branch}`")
    lines.append(
        f"- **当前进度**：Act {session.current_act}（{'已完结' if session.is_finished else '进行中'}） · "
        f"共 {len(session.events)} 条事件 · 高光书签 {len(session.bookmarks)} 个"
    )
    lines.append(
        f"- **核心里程碑**：{len(session.unlocked_milestones)}/{len(session.required_milestones)} · "
        f"容错消耗：{session.mistakes_used}/{session.max_mistakes} · "
        f"加密私信限额：每人 {session.private_dm_limit_per_agent} 次"
    )
    cast_names = [f"{a.name}（{a.archetype}）" for a in session.agents.values()]
    lines.append(f"- **参演 AI 阵容 ({len(cast_names)})**：{'、'.join(cast_names)}")
    if stage.story_background or stage.synopsis:
        lines.append(f"- **故事背景与场景设定**：{stage.story_background or stage.synopsis}")
    if stage.public_rules:
        lines.append("- **明面公开规则**：")
        for idx, r in enumerate(stage.public_rules, start=1):
            lines.append(f"  {idx}. {r}")
    lines.append(f"- **导出时间**：{utc_now_iso()}")
    lines.append("")

    # Custom Framework Blueprint & Phase Results
    if stage.framework_design_notes or stage.custom_phases:
        lines.append("## 🧩 自定义游戏框架与阶段编排 (Custom Framework)")
        lines.append("")
        if stage.framework_design_notes:
            lines.append(f"- **框架设计思路**：{stage.framework_design_notes}")
        if stage.custom_phases:
            for idx, ph in enumerate(stage.custom_phases, start=1):
                ev_tag = f" · 裁判 `{ph.evaluator}`" if ph.evaluator != "none" else ""
                lines.append(f"  {idx}. **{ph.title}** (`{ph.phase_type}`{ev_tag}) — {ph.phase_prompt or '按阶段执行'}")
        lines.append("")

    if session.phase_history:
        lines.append("## ⚖️ 暗箱博弈开牌实录")
        lines.append("")
        for rec in session.phase_history:
            lines.append(f"- **{rec.get('phase_title', '阶段')}**：{rec.get('headline', '')}")
            for d in rec.get("details") or []:
                lines.append(f"  - {d}")
        lines.append("")

    # v2 Visual Direction (for Video Production)
    vd = stage.visual_direction
    if vd.art_style or vd.lighting or vd.camera_notes or vd.seat_positions:
        lines.append("## 🎨 视频美术与视觉导演设定 (Visual Direction)")
        lines.append("")
        if vd.art_style:
            lines.append(f"- **美术风格**：{vd.art_style}")
        if vd.lighting:
            lines.append(f"- **光影与色彩氛围**：{vd.lighting}")
        if vd.camera_notes:
            lines.append(f"- **运镜与构图提示**：{vd.camera_notes}")
        if vd.seat_positions:
            pos_str = "；".join(
                f"{session.agents[aid].name if aid in session.agents else aid}（{pos}）"
                for aid, pos in vd.seat_positions.items()
                if pos
            )
            if pos_str:
                lines.append(f"- **角色空间站位**：{pos_str}")
        lines.append("")

    # v2 Physical Scene Props Catalog
    if stage.scene_props:
        lines.append("## 🏛️ 舞台实体布景与物理道具清单")
        lines.append("")
        lines.append("| 实体道具 | 空间位置 | 外观视觉描述 | 交互提示 |")
        lines.append("| :--- | :--- | :--- | :--- |")
        for sp in stage.scene_props:
            lines.append(
                f"| **{sp.name}** (`{sp.prop_id}`) | {sp.location or '—'} | "
                f"{(sp.appearance or '—').replace('|', '\\|')} | {(sp.interactive_hint or '—').replace('|', '\\|')} |"
            )
        lines.append("")

    # Hidden Rules Overview
    if stage.hidden_rules:
        lines.append("## 💡 本局隐藏法则与发掘情况")
        lines.append("")
        lines.append("| 法则名称 | 发掘方式 | 发现者 | 是否已公开 | 完整真相 |")
        lines.append("| :--- | :--- | :--- | :---: | :--- |")
        for hr in stage.hidden_rules:
            finders = [
                a.name for a in session.agents.values() if hr.rule_id in a.discovered_hidden_rules
            ]
            is_pub = hr.rule_id in session.public_discovered_rules
            method_cn = {"ask_host": "向主持人提问", "deduce": "自主推理", "either": "提问或推理"}.get(
                hr.discovery_method, hr.discovery_method
            )
            lines.append(
                f"| **{hr.title}** (`{hr.rule_id}`) | {method_cn} | {'、'.join(finders) if finders else '无人发掘'} | "
                f"{'📢 已公开' if is_pub else ('🤫 私密掌握' if finders else '⬜ 未发现')} | {hr.truth_content.replace('|', '\\|')} |"
            )
        lines.append("")

    # Interactive Props Summary Table
    if stage.valid_actions_map:
        lines.append("## 现场可交互物品与机关状态总览")
        lines.append("")
        lines.append("| 道具 / 机关 | 类型 | 当前状态 | 操作角色 & 步数 | 交互结果 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for aid, act in stage.valid_actions_map.items():
            rec = session.prop_states.get(aid)
            role = (
                "⚠️ 陷阱机关"
                if act.is_trap
                else "🏁 终局提交"
                if aid == "SUBMIT_FINAL_CODE"
                else "🔓 核心机关"
                if act.unlocks_milestone
                else "🔍 勘查道具"
            )
            if rec:
                st_str = (
                    "💥 已触雷"
                    if act.is_trap
                    else "✅ 已点亮"
                    if act.unlocks_milestone in session.unlocked_milestones
                    else "🔍 已交互"
                )
                who = f"{rec.actor_name} (#{rec.seq})"
                outcome = rec.result_fact.replace("|", "\\|")
            else:
                st_str = "⬜ 未交互"
                who = "—"
                outcome = f"（未触发）{act.result_fact}".replace("|", "\\|")
            lines.append(f"| **{act.label}** (`{aid}`) | {role} | {st_str} | {who} | {outcome} |")
        lines.append("")

    # Bookmarks Quick Index
    if session.bookmarks:
        lines.append("## ⭐ 导演高光书签索引")
        lines.append("")
        for bm in session.bookmarks:
            lines.append(f"- **#{bm.seq} (Act {bm.act}) · {bm.speaker_name}** — [{bm.tag}] {bm.note or ''}".strip())
        lines.append("")

    # Five-Act Storyboard Script
    lines.append("## 🎬 分幕分镜脚本与舞台实录")
    lines.append("")

    current_act_header = None
    for ev in session.events:
        if ev.act != current_act_header:
            current_act_header = ev.act
            lines.append(f"### {ACT_NAMES.get(ev.act, f'Act {ev.act}')}")
            lines.append("")

        bm_mark = " ⭐【高光书签】" if ev.bookmarked else ""
        if ev.speaker_type == "showrunner":
            lines.append(f"#### #{ev.seq} 👁️ {ev.speaker_name}（回廊执律者）{bm_mark}")
            if ev.director_note_used:
                lines.append(f"> 🎬 导演小纸条：{ev.director_note_used}")
            lines.append(f"> {ev.public_speech}")
            if ev.badges:
                b_str = " | ".join(f"{b.label}: {b.detail}" for b in ev.badges)
                lines.append(f"- **执律裁定**：{b_str}")
            lines.append("")
        elif ev.speaker_type == "pact" and ev.pact_snapshot:
            p = ev.pact_snapshot
            lines.append(f"#### #{ev.seq} 🔐 暗室加密私聊 · {ev.speaker_name} (`{p.pact_type.value}` · {p.status.value}){bm_mark}")
            for ln in ev.public_speech.splitlines():
                if ln.strip():
                    lines.append(f"> {ln.strip()}")
            if p.verdict_reason:
                lines.append(f"- **⚖️ 真实裁判核验**：{p.verdict_reason}")
            lines.append("")
        elif ev.speaker_type == "pact":
            lines.append(f"#### #{ev.seq} ✉️ 加密私信 · {ev.speaker_name}{bm_mark}")
            if ev.inner_os:
                lines.append(f"- *{ev.inner_os}*")
            for ln in ev.public_speech.splitlines():
                if ln.strip():
                    lines.append(f"> {ln.strip()}")
            lines.append("")
        else:
            clues_tag = f" · 引用线索：`{', '.join(ev.cited_clue_ids)}`" if ev.cited_clue_ids else ""
            model_tag = f" · `{ev.fallback_tier or ''}{'/' if ev.fallback_tier and ev.model_used else ''}{ev.model_used or ''}`" if (ev.fallback_tier or ev.model_used) else ""
            lines.append(f"#### #{ev.seq} 🎭 {ev.speaker_name}{model_tag}{clues_tag}{bm_mark}")
            if ev.inner_os:
                lines.append(f"- **💭 内心 OS（画外音）**：*{ev.inner_os}*")
            lines.append(f"- **💬 角色台词**：「{ev.public_speech}」")
            if ev.host_question:
                lines.append(f"- **❓ 向执律者提问**：{ev.host_question}")
            if ev.visual_action:
                lines.append(f"- **🎬 镜头画面**：{ev.visual_action}")
            if ev.action_id and ev.action_id not in ("OBSERVE_AND_DISCUSS", "OBSERVE_ONLY") and ev.action_label:
                lines.append(f"- **🖐️ 交互动作**：【{ev.action_label}】(`{ev.action_id}`)")
                if ev.submitted_number is not None:
                    lines.append(f"- **🔢 暗箱提交数字**：`{ev.submitted_number}`")
                if ev.submitted_choice:
                    lines.append(f"- **☑️ 暗箱选择项**：`{ev.submitted_choice}`")
                if ev.submitted_answer:
                    lines.append(f"- **🎯 提交终局答案**：`{ev.submitted_answer}`")
                if ev.action_fact:
                    lines.append(f"- **⚡ 规则/机关反馈**：{ev.action_fact}")
            if ev.badges:
                b_str = " | ".join(f"**{b.label}**（{b.detail}）" for b in ev.badges)
                lines.append(f"- **🏷️ 戏剧事件**：{b_str}")
            lines.append("")

    # Settlement Table
    if session.settlement:
        rep = session.settlement
        lines.append("## ⚖️ 第五幕真实裁判结算账本")
        lines.append(f"- **通关判定**：{'✅ 成功通关' if rep.cleared else '💥 容错耗尽团灭'} · 指纹 `{rep.integrity_hash}`")
        if rep.winning_faction_name:
            lines.append(f"- **胜方阵营**：{rep.winning_faction_name}")
        lines.append("")
        lines.append("| 角色 | 本局源质变动 | 结算后源质 🧬 | 贡献分 | 踩坑 | 纠错 | 备注 |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :--- |")
        for r in rep.agent_results:
            delta_s = f"+{r.total_delta}" if r.total_delta > 0 else str(r.total_delta)
            notes_s = "；".join(r.notes).replace("|", "\\|")
            lines.append(
                f"| {r.name} | {delta_s} | {r.shards_after} | {r.contribution_score} | {r.blunder_count} | {r.hero_correction_count} | {notes_s} |"
            )
        lines.append("")

    # Post-episode Journals
    if session.journals_generated:
        lines.append("## 📓 赛后去道具化跨期复盘日记")
        lines.append("")
        for j in session.journals_generated:
            lines.append(f"- **{j.agent_name}**：")
            lines.append(f"  - 情绪记忆：{j.emotional_memory}")
            lines.append(f"  - 策略心得：{j.strategic_takeaway}")
        lines.append("")

    return "\n".join(lines)


def build_storyboard_csv(session: EpisodeSessionState, stage: StageConfig) -> str:
    """Exports UTF-8 BOM CSV shot-list table that opens cleanly in Excel / WPS / Feishu."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "序号",
            "幕数",
            "角色",
            "类型",
            "物品交互",
            "镜头画面",
            "交互结果",
            "内心OS",
            "公开发言",
            "引用线索",
            "戏剧标签",
            "高光书签",
        ]
    )
    for ev in session.events:
        is_passive = ev.action_id in (None, "", "OBSERVE_AND_DISCUSS", "OBSERVE_ONLY")
        prop_str = "" if is_passive else f"{ev.action_label or ''} ({ev.action_id})"
        fact_str = "" if is_passive else (ev.action_fact or "")
        badges_str = "; ".join(f"{b.label}:{b.detail}" for b in ev.badges)
        writer.writerow(
            [
                ev.seq,
                f"Act {ev.act}",
                ev.speaker_name,
                ev.speaker_type,
                prop_str,
                ev.visual_action or "",
                fact_str,
                ev.inner_os or "",
                ev.public_speech,
                ", ".join(ev.cited_clue_ids),
                badges_str,
                "⭐" if ev.bookmarked else "",
            ]
        )
    return "\ufeff" + buf.getvalue()


def build_structured_json(session: EpisodeSessionState, stage: StageConfig) -> str:
    payload = {
        "exported_at": utc_now_iso(),
        "project": "虚无回廊 (The Void Corridor)",
        "stage": stage.model_dump(mode="json"),
        "session": session.model_dump(mode="json"),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
