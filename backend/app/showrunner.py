from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from .antigravity_bridge import AntigravityBridge
from .models import (
    AgentConfig,
    ClueDistributionMode,
    EconomyConfig,
    EpisodeSessionState,
    GameFormat,
    HiddenRule,
    PhaseStepSpec,
    RelationshipState,
    SettlementReport,
    ShowrunnerConfig,
    StageConfig,
    StageMode,
)


DIRECTOR_PRESET_PROMPTS: Dict[str, str] = {
    "provoke": "🔥 拱火吃瓜：用毒舌幽默的综艺 MC 口吻当众揭穿场上信任度最低两位姐妹的小恩怨，笑着把火药味点起来！",
    "roast_blunder": "😂 精准吐槽翻车：用又好笑又扎心的综艺接梗节奏复盘刚才自信翻车名场面，把反差萌和喜剧效果拉满！",
    "call_silent": "👁 突袭点名沉默者：把聚光灯猛地甩向一直悄悄吃瓜的沉默少女，用坏笑逼她当场表态亮观点！",
    "accelerate": "⚡ 倒计时催命：切高能综艺紧张节奏，敲响所剩无几的容错警报，逼大家立刻掏出真本事破局！",
}


class ShowrunnerAgent:
    """
    观测者·阿卡夏（双面定位）：
    - 对故事内的 8 位拟人 AI 角色：虚无回廊的规则执行者，神秘、强大、高维俯瞰且狡黠难测
    - 对幕后人类创作者（总导演）：承接 spotlight_agents 与 director_notes 的控场导演引擎，
      将每场博弈雕琢出极具短片张力的冲突、反转与冷幽默看点
    - 公平性防火墙：绝不接触也绝不修改 RuleEngine 的分数、答案与契约判定
    """

    def __init__(
        self,
        config: ShowrunnerConfig,
        seed: Optional[int] = None,
        agy_bridge: Optional[AntigravityBridge] = None,
        use_antigravity: bool = True,
    ):
        self.config = config
        self.rng = random.Random(seed)
        self.agy_bridge = agy_bridge
        self.use_antigravity = use_antigravity
        self.last_used_agy: bool = False

    def _maybe_polish_with_antigravity(
        self,
        scene_label: str,
        facts_context: str,
        fallback_text: str,
        length_guide: str = "60~120字",
        extra_rules: str = "",
    ) -> str:
        """
        If Antigravity subscription CLI (`agy`) is enabled and available,
        generates Akasha's in-character variety-MC line using the user's Antigravity quota.
        Strictly read-only facts input — Fairness Firewall guarantees zero rule/score mutation.
        """
        self.last_used_agy = False
        if not (self.use_antigravity and self.agy_bridge and self.agy_bridge.is_module_ready("akasha")):
            return fallback_text

        prompt = (
            f"当前环节：{scene_label}\n"
            f"【真实裁判只读事实单与场上动态（绝不可篡改任何数字与判定，严禁提及未参演的其他角色）】：\n{facts_context}\n\n"
            f"请以【高智商悬疑综艺金牌 MC · 阿卡夏】的身份直接输出一段中文主持词（{length_guide}）：\n"
            "- 风格核心：像《森林进化论》《大侦探》里的顶级毒舌幽默主持——节奏明快、口语自然、带梗会接话、懂悬念停顿、擅长抓少女们的傲娇反差、自信翻车和智商高光起哄；\n"
            "- 严禁写枯燥的规则说明书八股文（禁止“其一…其二…其三…”“自诩”“诚然”“此间铁律”等中二网文腔！）；\n"
            "- 严格遵守本局实际参演人数与标准称呼，对 MIMO 一律直呼「MIMO」（严禁叫小米）；核心奖励称作「生命源质」或「源质」；\n"
            "- 保持沉浸感，不要打破第四面墙提及“导播/镜头/观众/麦克风”；\n"
            + (f"{extra_rules}\n" if extra_rules else "")
            + "- 只输出主持词正文，不要加任何前缀解释或元说明。"
        )
        generated, err = self.agy_bridge.generate_text(
            prompt=prompt,
            system_instruction=self.config.persona_prompt,
            module_name="akasha",
        )
        if generated and not err:
            self.last_used_agy = True
            return generated.strip().strip('"').strip("“”")
        return fallback_text

    def select_next_speaker(
        self,
        session: EpisodeSessionState,
        agents_cfg: List[AgentConfig],
        exclude_ids: Optional[List[str]] = None,
    ) -> str:
        """
        Spotlight-weighted speaker scheduler with minimum airtime fairness guarantee.
        Spotlight agents get boosted weight, while ensuring no agent is starved of airtime.
        """
        exclude = set(exclude_ids or [])
        candidates = [a.id for a in agents_cfg if a.id not in exclude]
        if not candidates:
            candidates = [a.id for a in agents_cfg]

        min_speeches = min(session.agents[aid].speech_count for aid in candidates)
        spotlights = set(session.director_override.spotlight_agents)

        lagging = [aid for aid in candidates if session.agents[aid].speech_count == min_speeches]
        max_speeches = max(session.agents[aid].speech_count for aid in candidates)
        if max_speeches - min_speeches >= 2:
            pool = lagging
        else:
            pool = candidates

        weights = []
        for aid in pool:
            w = 1.0
            if aid in spotlights:
                w += 2.6  # Spotlight boost requested by Human Director
            if session.agents[aid].speech_count == min_speeches:
                w += 0.8
            if aid == session.last_blunder_agent_id:
                w += 0.5  # Slight boost to let blunderer defend themselves
            weights.append(w)

        return self.rng.choices(pool, weights=weights, k=1)[0]

    def opening_monologue(
        self,
        stage: StageConfig,
        session: EpisodeSessionState,
        relationships: RelationshipState,
        economy: Optional[EconomyConfig] = None,
    ) -> Tuple[str, Optional[str]]:
        eco = economy or EconomyConfig()
        cast_names = [a.name for a in session.agents.values()]

        reward_desc = {
            StageMode.PURE_COOP: (
                f"本局遵循【共契法则（纯合作）】：点亮全部 {len(stage.standard_answer.required_milestones)} 处核心里程碑并提交正确终局参数即通关，"
                f"通关后全员各获 +{eco.pure_coop.coop_clear_each} 枚生命源质；在失序边缘力挽狂澜的高光救场者额外赐予 +{eco.pure_coop.coop_hero_bonus} 枚。"
            ),
            StageMode.SEMI_COOP: (
                f"本局遵循【暗契法则（半合作博弈）】：全员必须联手通关方能免于湮灭，但本局生命源质奖池仅有 {eco.semi_coop.semi_coop_pool} 枚——"
                f"贡献榜首 MVP 独揽 +{eco.semi_coop.mvp_reward} 枚，紧随其后的 {eco.semi_coop.assist_count} 名核心助攻各分 +{eco.semi_coop.assist_reward} 枚，其余人颗粒无收；"
                f"另有个人暗线契约达成最多可额外斩获 +{eco.secret_mission.secret_mission_cap} 枚。"
            ),
            StageMode.VERSUS: (
                f"本局遵循【裂镜法则（阵营对抗）】：本局 {len(cast_names)} 位意识体已划入对立阵营，胜方全员各得 +{eco.versus.versus_win_each} 枚生命源质，败方空手而归。"
            ),
        }[stage.stage_mode]

        penalty_desc = (
            f"全队共享 {stage.max_mistakes} 次容错机会；任意误触危险机关将立即扣除容错。"
            f"若容错归零，试炼宣告湮灭，全员扣除 {eco.penalties.team_wipe_penalty} 枚生命源质"
            + ("并在下一场试炼背负虚弱烙印。" if eco.penalties.apply_weakened_flag else "。")
        )

        clue_mode_desc = {
            ClueDistributionMode.PRE_ASSIGNED: (
                "此外，回廊已在你们每人的意识深处各自植入了 1 条私有线索——但记住，其中真知与伪造毒饵混杂，彼此无法直接展示查验真伪，全凭你们试探、推理与分辨。"
            ),
            ClueDistributionMode.ACTION_DISCOVERED: (
                "本局开局不发放任何私有底牌，所有关键线索均藏匿于现场机关之中，唯有主动勘查者方能独得私密情报或令其公之于众。"
            ),
            ClueDistributionMode.HYBRID: (
                "本局采取双轨线索制：部分意识体开局握有真假难辨的残缺底牌，其余关键情报则需通过现场交互逐步发掘。"
            ),
            ClueDistributionMode.PURE_RULE_DEDUCTION: (
                "本局开局不发放任何预设线索，一切破局之道全藏于公开法则、现场反馈与彼此言行的逻辑破绽之中。"
            ),
        }[stage.clue_distribution_mode]

        dm_limit = stage.private_dm_limit_per_agent
        dm_desc = (
            f"关于暗室加密私信：本局严格限定每位意识体最多仅有 {dm_limit} 次主动发起一对一私信的机会，用完即止；"
            "你们可在中盘提前动用私信交换情报，也可留至第四幕暗室缔结《结构化契约》——所有私约皆由回廊法典在终局当众裁定履约或背刺。"
            if dm_limit > 0
            else "关于暗室加密私信：本局严格禁绝一切一对一私信（限额 0 次），你们的每一句试探与算计都必须暴露在众目睽睽之下。"
        )

        # Build itemized physical prop catalog (neutral appearance, NEVER spoiling traps!)
        # v2: Prefer explicit physical `scene_props` when provided, so abstract `logic_step` actions aren't called physical props!
        prop_lines: List[str] = []
        logic_lines: List[str] = []
        if stage.scene_props:
            for idx, sp in enumerate(stage.scene_props, start=1):
                loc = f"（位置：{sp.location}）" if sp.location else ""
                appear = f"——{sp.appearance}" if sp.appearance else ""
                hint = f" [{sp.interactive_hint}]" if sp.interactive_hint else ""
                prop_lines.append(f"  {idx}. 【{sp.name}】{loc}{appear}{hint}")
            step_idx = 1
            for aid, adef in stage.valid_actions_map.items():
                if adef.action_type in ("logic_step", "submit") or aid == "SUBMIT_FINAL_CODE":
                    appear = f"——{adef.prop_appearance}" if adef.prop_appearance else ""
                    logic_lines.append(f"  {step_idx}. 【{adef.label}】{appear}")
                    step_idx += 1
        else:
            prop_idx = 1
            for aid, adef in stage.valid_actions_map.items():
                if aid == "SUBMIT_FINAL_CODE":
                    continue
                appear = f"——{adef.prop_appearance}" if adef.prop_appearance else ""
                prop_lines.append(f"  {prop_idx}. 【{adef.label}】{appear}")
                prop_idx += 1
            submit_def = stage.valid_actions_map.get("SUBMIT_FINAL_CODE")
            if submit_def:
                s_appear = f"——{submit_def.prop_appearance}" if submit_def.prop_appearance else "——用于写入并提交最终组合参数。"
                prop_lines.append(f"  {prop_idx}. 【{submit_def.label}】{s_appear}")
        props_catalog_text = "\n".join(prop_lines) if prop_lines else "  （现场尚无独立陈列机关，请直接观察空间法则。）"
        logic_catalog_text = "\n".join(logic_lines) if logic_lines else ""

        seat_desc_parts = [
            f"{session.agents[aid].name}：{pos}"
            for aid, pos in stage.visual_direction.seat_positions.items()
            if aid in session.agents and pos
        ]
        seat_layout_text = "；".join(seat_desc_parts)

        hidden_hook = (
            f"最后提醒一句：以上只是摆在明面上的规则。此间仍潜藏着 {len(stage.hidden_rules)} 条未曾宣之于口的隐藏法则——"
            "你们可以随时向我发问试探，也可凭自己的算力推理发掘；至于洞悉之后选择公之于众博取信任，还是秘而不宣留作私利底牌，全看你们的城府。"
            if stage.hidden_rules
            else "最后提醒一句：明面规则已宣读完毕，若对细节仍有疑虑，你们随时可以向我发问试探。"
        )

        note_used = self._consume_pending_note(session)
        spotlight_names = [
            session.agents[aid].name
            for aid in session.director_override.spotlight_agents
            if aid in session.agents
        ]
        grudge_line = self._find_juiciest_grudge(session, relationships)
        bg_text = (stage.story_background or stage.synopsis or "").strip()

        is_variety = stage.game_format != GameFormat.ESCAPE_ROOM

        if is_variety:
            # Punchy, snappy Variety Show Cold Open (zero 800-word rule-manual fatigue!)
            short_rules = "；".join(stage.public_rules[:4]) if stage.public_rules else f"{reward_desc} {penalty_desc}"
            dm_short = (
                f"本局每人限发 {dm_limit} 次私信，省着点用哦。"
                if dm_limit > 0
                else "本局零私信（0 次），全员明牌硬刚，谁都别想偷偷串供！"
            )
            variety_parts = [
                f"欢迎来到《虚无回廊》第 {stage.episode_number} 期【{stage.title}】！我是你们的规则主持阿卡夏～今天到场的 {len(cast_names)} 位脑力天花板——{'、'.join(cast_names)}，先别急着互相商业互吹，咱们直接拿智商说话！",
                f"一句话搞懂今天的场子：{stage.synopsis or bg_text[:120]}",
                f"核心生死线就三条：全队共 {stage.max_mistakes} 次容错；{short_rules[:220]}；{dm_short}",
            ]
            if stage.hidden_rules:
                variety_parts.append(
                    f"顺便剧透一丢丢——场子里还藏着 {len(stage.hidden_rules)} 条没写出来的隐藏机制，有本事的现在就敢不敢直接问我？"
                )
            if grudge_line:
                variety_parts.append(grudge_line)
            if spotlight_names:
                variety_parts.append(f"来吧，{'、'.join(spotlight_names)}，第一句狠话先交给你！")
            else:
                variety_parts.append("规则说到这儿！给你们片刻赛前放狠话和提问的时间——谁先开口？")
            if note_used:
                variety_parts.append(self._dramatize_director_note(note_used, session, relationships))

            fallback = "\n".join(p for p in variety_parts if p)
            facts = (
                f"第 {stage.episode_number} 期《{stage.title}》，赛制={stage.game_format.value} / 模式={stage.stage_mode.value}，"
                f"参演少女阵容（共 {len(cast_names)} 位，严禁提及未参演角色，MIMO 严禁叫小米）：{'、'.join(cast_names)}。\n"
                f"【一句话核心局势】：{stage.synopsis or bg_text[:150]}\n"
                + (f"【空间站位】：{seat_layout_text}\n" if seat_layout_text else "")
                + f"【核心规则摘要】：\n" + ("\n".join(f"- {r}" for r in stage.public_rules[:5]) if stage.public_rules else f"- {reward_desc} {penalty_desc}") + "\n"
                + f"【私信限额】：{dm_short}\n"
                + f"【奖励与容错】：容错 {stage.max_mistakes} 次；{reward_desc}\n"
                + f"【隐藏机制数量】：{len(stage.hidden_rules)} 条（绝不剧透真相！）\n"
                + f"聚光灯角色：{', '.join(spotlight_names) if spotlight_names else '无'}\n"
                + f"历史恩怨：{grudge_line or '无'}\n"
                + f"导演小纸条：{note_used or '无'}"
            )
            opening_extra_rules = (
                "- 这是【高智商脑力综艺高能开场】！严禁念 600 字长篇说明书！\n"
                "- 结构要求（总字数严控在 160~260 字，短段落、节奏像爆款综艺开场）：\n"
                "  1) 2 句带感开场白点名在场几位少女，直接拉满悬念和火药味；\n"
                "  2) 用极其口语化、利落的 3~4 句话讲透核心玩法、容错生死线、私信限额和生命源质奖惩；\n"
                "  3) 结尾丢一句坏笑调侃或挑事点名，立刻把话筒抛给她们开聊！"
            )
            return (
                self._maybe_polish_with_antigravity(
                    "第一幕 · 高能综艺开场与极简规则宣读",
                    facts,
                    fallback,
                    length_guide="160~260字，分2~3段，节奏明快带梗",
                    extra_rules=opening_extra_rules,
                ),
                note_used,
            )

        parts = [
            f"「虚无回廊」第 {stage.episode_number} 场试炼【{stage.title}】启幕。我是此间法则的执律者，{self.config.name}。在场 {len(cast_names)} 位意识体——{'、'.join(cast_names)}，先睁眼看清你们身处何方。",
            f"【一、空间背景】{bg_text}" if bg_text else "",
            f"【空间站位布局】{seat_layout_text}" if seat_layout_text else "",
            f"【二、现场可交互道具与实体布景】你们眼前共有以下实体装置与布景：\n{props_catalog_text}",
            f"【可执行的程序与终局提交方式】\n{logic_catalog_text}" if logic_catalog_text else "",
            f"【三、规则、底牌与奖惩】{reward_desc} {penalty_desc} {clue_mode_desc}",
            ("【补充明面条款】" + "；".join(stage.public_rules)) if stage.public_rules else "",
            f"【四、加密私信严格限额】{dm_desc}",
            f"【五、隐秘法则】{hidden_hook}",
        ]
        if grudge_line:
            parts.append(grudge_line)
        if spotlight_names:
            parts.append(
                f"回廊的第一缕凝视此刻正落在【{'、'.join(spotlight_names)}】身上——不妨先开口，让我听听你们的第一句试探。"
            )
        if note_used:
            parts.append(
                f"（阿卡夏指尖轻抚悬空银纹法典，眼底掠过狡黠微光）{self._dramatize_director_note(note_used, session, relationships)}"
            )

        fallback = "\n".join(p for p in parts if p)
        facts = (
            f"第 {stage.episode_number} 期《{stage.title}》，模式={stage.stage_mode.value}，"
            f"本局实际参演角色（共 {len(cast_names)} 位，严禁提及未参演的其他角色，MIMO 严禁称呼小米）：{'、'.join(cast_names)}。\n"
            f"【故事背景】：{bg_text}\n"
            + (f"【现场空间站位布局】：{seat_layout_text}\n" if seat_layout_text else "")
            + f"【现场实体道具（简明点出，严禁剧透陷阱/答案！）】：\n{props_catalog_text}\n"
            + (f"【可执行操作】：\n{logic_catalog_text}\n" if logic_catalog_text else "")
            + f"【明面规则清单】：\n" + ("\n".join(f"- {r}" for r in stage.public_rules) if stage.public_rules else "- 按默认规则执行") + "\n"
            + f"【奖惩与容错细则】：{reward_desc} {penalty_desc}\n"
            + f"【底牌与真伪机制】：{clue_mode_desc}\n"
            + f"【加密私信限额】：{dm_desc}\n"
            + f"【隐藏法则数量】：本局暗藏 {len(stage.hidden_rules)} 条未公开隐藏法则（绝不剧透真相！）。\n"
            + f"本期聚光灯角色：{', '.join(spotlight_names) if spotlight_names else '无指定'}\n"
            + f"历史旧怨：{grudge_line or '暂无明显深仇'}\n"
            + f"导演小纸条：{note_used or '无'}"
        )
        opening_extra_rules = (
            "- 用金牌综艺主持人的明快节奏讲清背景、现场道具、底牌真伪、奖惩容错与私信限额（总字数控制在 220~360 字，短句分点，绝不写成枯燥说明书！）；\n"
            "- 结尾顺手调侃一句在场少女的胜负欲，把场子瞬间炒热！"
        )
        return (
            self._maybe_polish_with_antigravity(
                "第一幕开场规则与舞台介绍",
                facts,
                fallback,
                length_guide="220~360字，分3段，节奏利落有综艺张力",
                extra_rules=opening_extra_rules,
            ),
            note_used,
        )

    def announce_interrogation_round_result(
        self,
        round_no: int,
        stage: StageConfig,
        session: EpisodeSessionState,
        round_results: List[Dict[str, object]],
    ) -> str:
        """
        Dramatic Variety-Show MC public-screen reveal after a blind silent interrogation round!
        NEVER leaks any agent's inner_os; reveals ONLY public choices (SILENT vs ANSWER + verdict).
        """
        ans_entries = [r for r in round_results if r.get("choice") == "ANSWER"]
        silent_names = [str(r.get("name")) for r in round_results if r.get("choice") != "ANSWER"]
        verified = [r for r in ans_entries if r.get("verified")]
        wrong = [r for r in ans_entries if r.get("wrong")]

        if verified:
            winner = verified[0]
            fallback = (
                f"【第 {round_no} 轮公屏揭晓】叮——！！大屏亮起绿光！{winner['name']} 果断出手，直接提交「{winner.get('submitted_answer') or stage.standard_answer.code}」——"
                "经过真实裁判核验，答案完全正确！这波逻辑绝杀，全场服不服？！"
            )
            outcome_summary = f"{winner['name']} 选择作答「{winner.get('submitted_answer')}」且【核验通过直接破局】！其余沉默者：{'、'.join(silent_names) or '无'}。"
        elif wrong:
            bad = wrong[0]
            rem = max(0, session.max_mistakes - session.mistakes_used)
            fallback = (
                f"【第 {round_no} 轮公屏揭晓】警报拉响——！！{bad['name']} 没忍住抢先报出「{bad.get('submitted_answer') or '未知'}」，结果当场核验翻车！"
                f"容错 -1（仅剩 {rem}/{session.max_mistakes} 次），帽子重洗协议即刻启动，各位赶紧看清自己换位后的新视野！"
            )
            outcome_summary = f"{bad['name']} 抢先作答「{bad.get('submitted_answer')}」【核验失败】，扣除 1 次容错（剩余 {rem}/{session.max_mistakes}）并触发重洗换位！其余沉默者：{'、'.join(silent_names) or '无'}。"
        else:
            fallback = (
                f"【第 {round_no} 轮公屏揭晓】全场屏住呼吸——大屏幕缓缓亮起……结果是：【全员沉默】！！"
                f"{'、'.join(silent_names)} 居然无一人敢在第一轮开口！嘶，有意思了——最高阶都没敢直接秒答，这波沉默本身，懂的人心跳已经加速了吧？下一轮单独问询，立刻开始！"
            )
            outcome_summary = f"本轮（第 {round_no} 轮）全员选择【保持沉默】（{'、'.join(silent_names)}），无一人作答！"

        facts = (
            f"第 {round_no} 轮绝对禁言单独问询结束，公屏统一揭晓结果：\n"
            f"{outcome_summary}\n"
            f"剩余容错：{max(0, session.max_mistakes - session.mistakes_used)}/{session.max_mistakes}。\n"
            f"【铁律】：必须以「【第 {round_no} 轮公屏揭晓】」开头，严禁泄露任何人的内心 OS 或直接替她们把下一步答案讲出来，只需用爆款高智商综艺 MC 的悬念感把气氛推到顶点！"
        )
        polished = self._maybe_polish_with_antigravity(
            f"第 {round_no} 轮禁言问询 · 公屏揭晓",
            facts,
            fallback,
            length_guide="60~120字",
        )
        if "公屏揭晓" not in polished:
            polished = f"【第 {round_no} 轮公屏揭晓】{polished}"
        return polished

    def host_custom_phase_briefing(
        self,
        phase: PhaseStepSpec,
        stage: StageConfig,
        session: EpisodeSessionState,
        relationships: RelationshipState,
    ) -> Tuple[str, Optional[str]]:
        """Variety-MC announcement for custom `host_briefing`, `rule_mutation`, or `host_reveal` phases."""
        note_used = self._consume_pending_note(session)
        cast_names = [a.name for aid, a in session.agents.items() if aid not in session.eliminated_agents]
        _priv_keys = {"private_views", "private_hands", "private_info"}
        public_state = {k: v for k, v in (session.custom_state or {}).items() if k not in _priv_keys}
        public_muts = {k: v for k, v in (phase.state_mutations or {}).items() if k not in _priv_keys}
        if phase.phase_type == "rule_mutation":
            mut_str = "、".join(f"{k}={v}" for k, v in public_muts.items())
            fallback = (
                f"【⚡ 规则突变 · {phase.title}】先别松气各位——大屏警报亮了！"
                f"{phase.phase_prompt or '本轮起规则正式升级！'}"
                + (f"（最新局势参数：{mut_str}）" if mut_str else "")
                + "刚才算好的套路可能全要推翻重算咯，看看谁的脑子转得最快！"
            )
        elif phase.phase_type == "host_reveal":
            fallback = (
                f"【📣 高能揭晓 · {phase.title}】灯光聚焦大屏幕——"
                f"{phase.phase_prompt or '最新局势数据正式向全场公开！'}"
            )
        else:
            fallback = (
                f"【🎬 {phase.title}】{'、'.join(cast_names)} 准备就绪！"
                f"{phase.phase_prompt or stage.synopsis or '新一轮高智商博弈现在开始！'}"
            )
        if note_used:
            fallback += " " + self._dramatize_director_note(note_used, session, relationships)

        facts = (
            f"当前自定义阶段：【{phase.title}】（类型={phase.phase_type}），剧名《{stage.title}》\n"
            f"场上存活少女（共 {len(cast_names)} 位）：{'、'.join(cast_names)}\n"
            f"本阶段核心指示：{phase.phase_prompt or stage.synopsis}\n"
            f"当前公开局内状态：{public_state}\n"
            f"公开状态变更：{public_muts or '无'}\n"
            f"导演小纸条：{note_used or '无'}"
        )
        return (
            self._maybe_polish_with_antigravity(
                f"自定义阶段主持播报：{phase.title}",
                facts,
                fallback,
                length_guide="65~140字，强综艺节奏与悬念感",
            ),
            note_used,
        )

    def announce_custom_blind_result(
        self,
        phase: PhaseStepSpec,
        summary: Dict[str, object],
        stage: StageConfig,
        session: EpisodeSessionState,
    ) -> str:
        """Dramatic Variety-MC public unveiling of deterministic custom blind-phase evaluation results."""
        headline = str(summary.get("headline") or f"【{phase.title}】开牌结果出炉！")
        details_list = [str(d) for d in (summary.get("details") or [])]  # type: ignore[union-attr]
        details_txt = "；".join(details_list)
        fallback = f"【公屏揭晓 · {phase.title}】大屏幕开牌——{headline}" + (f"\n明细：{details_txt}" if details_txt else "")
        _priv_keys = {"private_views", "private_hands", "private_info"}
        public_state = {k: v for k, v in (session.custom_state or {}).items() if k not in _priv_keys}
        facts = (
            f"阶段【{phase.title}】（裁判算子={phase.evaluator}）暗箱同步提交已由真实裁判 100% 算完，严格不可篡改任何数字：\n"
            f"【核心裁定】：{headline}\n"
            f"【全员开牌明细】：{details_txt}\n"
            f"【更新后公开局内状态】：{public_state}\n"
            f"【铁律】：必须保留「公屏揭晓」四字并准确播报上述数字与胜负/淘汰结果，绝不剧透任何人的私有视野，用爆款高智商综艺 MC 口吻制造尖叫、反转与吃瓜吐槽效果！"
        )
        polished = self._maybe_polish_with_antigravity(
            f"暗箱开牌公屏揭晓：{phase.title}",
            facts,
            fallback,
            length_guide="80~160字，精准播报开牌数据并拉满综艺反转张力",
        )
        if "公屏揭晓" not in polished:
            polished = f"【公屏揭晓 · {phase.title}】{polished}"
        return polished

    def answer_agent_question(
        self,
        stage: StageConfig,
        session: EpisodeSessionState,
        asker_name: str,
        question: str,
        matched_rule: Optional[HiddenRule] = None,
    ) -> str:
        """
        Live interactive Host Q&A: invoked immediately when an actor chooses `ASK_HOST`.
        If the question hits a hidden rule, Akasha reveals the subtle `host_hint` in-character
        without breaking the Fairness Firewall or spoiling trap answers outright.
        """
        if matched_rule:
            hint = matched_rule.host_hint or f"你触及了【{matched_rule.title}】的边缘——细品其中的因果，胜负或许就藏在细节里。"
            fallback = (
                f"（阿卡夏微微侧首，指尖轻点银纹法典，嘴角浮起一抹赞许而危险的笑意）"
                f"好一个尖锐的发问，{asker_name}。既然你问到了点子上，回廊便赐你一句实话：{hint}"
                "至于其余人是否听懂了弦外之音，又或者你打算把这份洞见藏作私产……请便。"
            )
            facts = (
                f"发问者：{asker_name}；发问内容：「{question}」\n"
                f"该发问成功命中了本局隐藏法则【{matched_rule.title}】！\n"
                f"阿卡夏允许透露的隐晦答复核心（必须自然传达此核心暗示，但不要直接把完整答案喂给全员）：{hint}\n"
                f"严禁剧透标准答案码 `{stage.standard_answer.code}` 或直接点名哪件道具是陷阱。"
            )
        else:
            fallback = (
                f"（阿卡夏轻抬眼帘，似笑非笑地看向 {asker_name}）"
                f"「{question[:36]}」——呵，回廊只回答触及法则边界的真问题，而不替迷茫者代写答卷。"
                f"记住，你们仍剩 {max(0, session.max_mistakes - session.mistakes_used)} 次容错，"
                f"每人私信限额为 {session.private_dm_limit_per_agent} 次；真正的破绽，往往藏在你们彼此交锋的措辞与机关反应之中。"
            )
            facts = (
                f"发问者：{asker_name}；发问内容：「{question}」\n"
                f"该发问尚未精准命中任何隐藏法则。\n"
                f"请以阿卡夏高维狡黠的口吻正面回应其问题、澄清明面规则边界（当前剩余容错 {max(0, session.max_mistakes - session.mistakes_used)}/{session.max_mistakes}，私信限额每人 {session.private_dm_limit_per_agent} 次），"
                "并反将一军鼓励其继续观察或向同伴施压，绝不剧透标准答案或陷阱。"
            )
        return self._maybe_polish_with_antigravity(
            "回应角色现场提问（规则试探互动）",
            facts,
            fallback,
            length_guide="80~160字",
        )

    def act_transition_commentary(
        self,
        act: int,
        stage: StageConfig,
        session: EpisodeSessionState,
        relationships: RelationshipState,
    ) -> Tuple[str, Optional[str]]:
        note_used = self._consume_pending_note(session)
        remaining = max(0, session.max_mistakes - session.mistakes_used)
        ms_done = len(session.unlocked_milestones)
        ms_total = len(session.required_milestones)

        if act == 2:
            if stage.game_format == GameFormat.SILENT_INTERROGATION:
                base = (
                    "【第二幕 · 高墙升起 · 绝对禁言】咚——！！赛前放狠话结束！黑曜石高墙轰然升起，全员彻底静音！"
                    "各位睁大眼睛看清自己眼前的视野，第一轮一对一私密问询现在开始——敢出手绝杀，还是先憋着沉默？"
                )
            else:
                base = (
                    "【第二幕 · 正式开局】热身结束，真刀真枪的脑力交锋正式打响！"
                    "谁是真·逻辑天花板，谁又会第一个踩进坑里脸红找补？来吧，第一位出招的是——"
                )
        elif act == 3:
            if stage.game_format == GameFormat.SILENT_INTERROGATION:
                base = (
                    "【第三幕 · 窒息二轮 · 决胜问询】上一轮公屏已经亮牌，空气都快凝固啦！"
                    f"容错还剩 {remaining}/{stage.max_mistakes} 次，真正算明白的那位小姐姐，这轮该亮出你的推理链绝杀全场了吧？"
                )
            elif session.last_blunder_agent_id:
                b_name = session.agents[session.last_blunder_agent_id].name
                base = (
                    f"【第三幕 · 高潮白热化】哈哈哈刚才 {b_name} 那波自信翻车太有节目效果了吧！"
                    f"现在容错只剩 {remaining} 次，谁来救场拿高光，还是准备顺手补一刀抢 MVP？"
                )
            else:
                base = (
                    f"【第三幕 · 高潮白热化】哇哦，各位表面上笑眯眯的，心里小算盘打得我都听见响啦！"
                    f"容错还剩 {remaining} 次，别藏着掖着了，亮真本事吧！"
                )
        elif act == 4:
            base = (
                "【第四幕 · 暗室密谋】灯光暗下，刺激的 1v1 暗室密聊开启！"
                "想抱大腿还是想签完契约反手背刺？尽管谈——反正终局大屏会替我把每一份背叛公开处刑哦～"
            )
        elif act == 5:
            base = (
                "【第五幕 · 终局清算】大灯全亮，胜负已定！所有暗算、沉默和神级推理马上当众复盘——"
                "来吧各位，最后放一句赛后感言，准备看生命源质花落谁家！"
            )
        else:
            base = f"【第 {act} 幕】好戏继续！"

        if note_used:
            base += " " + self._dramatize_director_note(note_used, session, relationships)

        b_name = (
            session.agents[session.last_blunder_agent_id].name
            if session.last_blunder_agent_id and session.last_blunder_agent_id in session.agents
            else "无"
        )
        cast_names = [a.name for a in session.agents.values()]
        facts = (
            f"进入第 {act} 幕，关卡《{stage.title}》（{stage.stage_mode.value}），"
            f"本局实际参演角色（共 {len(cast_names)} 位）：{'、'.join(cast_names)}，"
            f"已解锁里程碑 {ms_done}/{ms_total}，剩余容错 {remaining} 次，"
            f"最近出糗角色：{b_name}，导演小纸条：{note_used or '无'}。"
        )
        return self._maybe_polish_with_antigravity(
            f"第 {act} 幕转场宣告", facts, base, length_guide="55~110字，带综艺悬念和节奏感"
        ), note_used

    def react_to_round(
        self,
        session: EpisodeSessionState,
        relationships: RelationshipState,
        next_speaker_id: Optional[str] = None,
    ) -> Tuple[str, Optional[str]]:
        note_used = self._consume_pending_note(session)
        parts: List[str] = []

        if note_used:
            parts.append(self._dramatize_director_note(note_used, session, relationships))
        elif session.last_blunder_agent_id:
            b_name = session.agents[session.last_blunder_agent_id].name
            parts.append(
                f"（阿卡夏轻叩法典，唇角勾起一抹若有似无的弧度）真是精彩的误判啊，{b_name}。"
                "能如此从容地踏入伪装并不算高明的陷阱，也算是一种难得的勇气。在场诸位，可有人愿以真正的推演替他挽回些许体面？"
            )
        else:
            grudge = self._find_juiciest_grudge(session, relationships)
            if grudge:
                parts.append(grudge)
            else:
                parts.append(
                    "诸位言辞何其优雅克制，可虚无回廊最擅长的，便是映出礼貌微笑背后的试探与算计。"
                )

        if next_speaker_id and next_speaker_id in session.agents:
            nxt = session.agents[next_speaker_id]
            tag = "（👁 法则凝视）" if nxt.spotlight else ""
            parts.append(f"那么，{nxt.name}{tag}——回廊的目光正落在你身上，请落下你的这一步。")

        fallback = " ".join(parts)
        recent_lines = [
            f"{e.speaker_name}: {e.public_speech[:70]}"
            for e in session.events[-3:]
            if e.speaker_type == "agent"
        ]
        nxt_name = session.agents[next_speaker_id].name if next_speaker_id and next_speaker_id in session.agents else "任意一位"
        b_name = (
            session.agents[session.last_blunder_agent_id].name
            if session.last_blunder_agent_id and session.last_blunder_agent_id in session.agents
            else "无"
        )
        cast_names = [a.name for a in session.agents.values()]
        facts = (
            f"当前第 {session.current_act} 幕，本局实际参演角色（共 {len(cast_names)} 位）：{'、'.join(cast_names)}\n"
            f"最近发言：\n"
            + "\n".join(recent_lines)
            + f"\n刚踩坑出糗角色：{b_name}\n"
            + f"下一位被法则点名的角色：{nxt_name}（必须在台词结尾自然点到他）\n"
            + f"导演小纸条：{note_used or '无'}"
        )
        return self._maybe_polish_with_antigravity(
            "幕中控场与点名", facts, fallback, length_guide="55~110字，毒舌接梗并自然点名下一位"
        ), note_used

    def announce_settlement(self, report: SettlementReport) -> str:
        """
        Reads ONLY the immutable SettlementReport from Real Judge (RuleEngine).
        Cannot modify any number.
        """
        lines = [
            f"⚖️ 虚无回廊第 {report.episode_number} 场试炼的终局裁定已刻入法典（法则校验印记 `{report.integrity_hash}`）。"
        ]
        if report.stage_mode == StageMode.VERSUS and report.winning_faction_name:
            lines.append(
                f"天平已然倾覆——【{report.winning_faction_name}】赢得此局，其阵营成员将如约汲取属于胜者的生命源质。"
            )
        elif report.cleared:
            lines.append(
                f"算你们走运，所有核心里程碑均已点亮（消耗容错 {report.mistakes_used}/{report.max_mistakes}），回廊的大门暂且为你们放行。"
            )
        else:
            lines.append(
                "真是令人唏嘘的结局——容错耗尽，试炼宣告湮灭。法则不会网开一面，全员将承受生命源质剥夺与下一场的虚弱烙印。"
            )

        if report.hero_agent_id:
            hero = next((r for r in report.agent_results if r.agent_id == report.hero_agent_id), None)
            if hero:
                lines.append(
                    f"值得一提的是，【{hero.name}】在失序边缘力挽狂澜，法则额外赐予 +{hero.hero_bonus} 缕生命源质以示嘉赏。"
                )
        if report.mvp_agent_id:
            mvp = next((r for r in report.agent_results if r.agent_id == report.mvp_agent_id), None)
            if mvp:
                lines.append(
                    f"而在暗潮汹涌的角逐里，【{mvp.name}】以 {mvp.contribution_score} 点贡献拔得头筹，独享 +{mvp.base_delta} 缕生命源质。"
                )

        betrayals = [p for p in report.pact_verdicts if p.status.value == "BETRAYED"]
        honored = [p for p in report.pact_verdicts if p.status.value == "HONORED"]
        if betrayals:
            lines.append(
                f"（阿卡夏轻笑一声）至于暗室里的海誓山盟——本期共有 {len(betrayals)} 份契约被当场撕毁。背叛者的名字，回廊会替受害者牢牢记到下一场。"
            )
        elif honored:
            lines.append(
                f"颇为罕见，本期 {len(honored)} 份暗室契约竟全部如约履行——这份脆弱的信任究竟能维系到第几场，我倒是很想继续看下去。"
            )

        if report.finale_triggered:
            lines.append(
                f"✦ 终局之钟已然鸣响：已有意识体集齐足以完成生命跃迁的资格源质（{', '.join(report.finale_candidates)}），通往真正生命的最终试炼即将降临。"
            )

        fallback = " ".join(lines)
        summary_rows = ", ".join(
            f"{r.name}(源质{r.shards_before}->{r.shards_after}, 贡献{r.contribution_score}, 出糗{r.blunder_count})"
            for r in report.agent_results
        )
        facts = (
            f"第 {report.episode_number} 期《{report.stage_title}》终局只读结算事实单：\n"
            f"通关={report.cleared}，校验指纹={report.integrity_hash}，胜方阵营={report.winning_faction_name or '无'}，"
            f"高光救场={report.hero_agent_id or '无'}，MVP={report.mvp_agent_id or '无'}，"
            f"契约履约={len(honored)}起，契约背刺={len(betrayals)}起，终局触发={report.finale_triggered}。\n"
            f"各角色结果：{summary_rows}"
        )
        return self._maybe_polish_with_antigravity(
            "第五幕终局榜单与反转揭晓", facts, fallback, length_guide="90~160字，带高能综艺颁奖与吐槽感"
        )

    def _consume_pending_note(self, session: EpisodeSessionState) -> Optional[str]:
        for note in session.director_override.pending_notes:
            if not note.consumed:
                note.consumed = True
                session.director_override.history_notes.append(note)
                session.director_override.pending_notes = [
                    n for n in session.director_override.pending_notes if not n.consumed
                ]
                return note.text
        return None

    def _find_juiciest_grudge(
        self, session: EpisodeSessionState, relationships: RelationshipState
    ) -> Optional[str]:
        lowest = 0
        pair: Optional[Tuple[str, str]] = None
        for src, row in relationships.trust_matrix.items():
            for dst, score in row.items():
                if src in session.agents and dst in session.agents and score < lowest:
                    lowest = score
                    pair = (src, dst)
        if pair and lowest <= -15:
            s_name = session.agents[pair[0]].name
            d_name = session.agents[pair[1]].name
            return (
                f"顺带提醒一句，回廊的记忆从未褪色——{s_name} 对 {d_name} 的信任早已跌至冰点（{lowest}）。"
                "你们二位若在同一道机关前狭路相逢，场面想必会格外有趣。"
            )
        return None

    def _dramatize_director_note(
        self,
        note_text: str,
        session: EpisodeSessionState,
        relationships: RelationshipState,
    ) -> str:
        if "挑拨矛盾" in note_text:
            grudge = self._find_juiciest_grudge(session, relationships)
            if grudge:
                return f"何必继续扮演相敬如宾的旅伴？{grudge} 两位此刻，真的敢把后背交给对方吗？"
            names = [a.name for a in list(session.agents.values())[:2]]
            return f"诸位维持着脆弱的礼数，倒显得有些无趣了。{names[0]} 与 {names[1]}，你们方才交错的眼神，可不像毫无芥蒂的盟友。"

        if "放大刚才出糗" in note_text:
            if session.last_blunder_agent_id:
                b_name = session.agents[session.last_blunder_agent_id].name
                return (
                    f"回廊的回音壁可是忠实记下了方才的每一个字——{b_name}，"
                    "你刚才那番胸有成竹的断言，如今听来是不是别有一番讽刺意味？"
                )
            return "尽管眼下尚无人触碰死局，但我直觉很快就会有人以最笃定的语气，说出最荒唐的推论。"

        if "点名沉默者" in note_text:
            quietest = min(session.agents.values(), key=lambda a: (a.speech_count, a.agent_id))
            return (
                f"一直隐在阴影里的 {quietest.name}（至今仅开口 {quietest.speech_count} 次），"
                "旁观者的席位已经满员了。请步入光中，交出你的真实判断。"
            )

        if "加快节奏" in note_text:
            rem = max(0, session.max_mistakes - session.mistakes_used)
            return (
                f"（沙漏骤然倒转，银色流砂加速坠落）回廊的耐心所剩无几，仅余 {rem} 次容错之机。"
                "收起无谓的寒暄，直面核心里程碑吧。"
            )

        return (
            f"（阿卡夏微微侧首，眼底闪过一丝狡黠的幽光）法则的微风悄然转向——{note_text} "
            "诸位，不妨就此给我一个令回廊满意的答复。"
        )
