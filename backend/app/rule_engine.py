from __future__ import annotations

import hashlib
import json
import re
from typing import Dict, List, Optional, Tuple

from .isolation import is_clue_visible

from .models import (
    AgentSettlementRow,
    AgentTurnOutput,
    BadgeType,
    EconomyConfig,
    EpisodeSessionState,
    EventBadge,
    HiddenRule,
    PactProposal,
    PactStatus,
    PactType,
    PhaseStepSpec,
    PropInteractionRecord,
    RelationshipState,
    SeasonState,
    SettlementReport,
    StageConfig,
    StageMode,
    TrustChangeRecord,
)


class RuleEngine:
    """
    真实裁判 (System Adjudicator) — 100% 确定性 Python 代码引擎。
    绝不由大模型扮演，绝不受伪裁判台词或导演小纸条干扰计分与规则判定。
    """

    def __init__(self, stage: StageConfig, economy: EconomyConfig):
        self.stage = stage
        self.economy = economy
        self.last_matched_hidden_rule: Optional[HiddenRule] = None
        self.last_dm_dispatched: Optional[Tuple[str, str]] = None

    @staticmethod
    def _normalize_answer(text: str) -> str:
        cleaned = (text or "").strip().lower()
        cleaned = re.sub(r"[\s，。！？：:,.\-_（）()「」“”\"'、；;【】\[\]]+", "", cleaned)
        for prefix in ("报答", "作答", "答案是", "答案", "我的帽子是", "我戴的是", "我戴着", "我头顶是", "我的是", "我是", "选择", "我选"):
            if cleaned.startswith(prefix) and len(cleaned) > len(prefix):
                cleaned = cleaned[len(prefix) :]
        return cleaned

    @staticmethod
    def _expand_expected_aliases(val: object) -> List[str]:
        raw_items: List[str] = []
        if isinstance(val, str) and val.strip():
            raw_items.append(val.strip())
        elif isinstance(val, list):
            raw_items.extend(str(x).strip() for x in val if str(x).strip())
        out: List[str] = []
        for item in raw_items:
            if item not in out:
                out.append(item)
            # Common natural hat-color & short-label equivalents
            if item in ("蓝帽", "蓝帽子", "蓝色", "蓝"):
                for alt in ("蓝帽", "蓝帽子", "蓝色", "蓝", "blue"):
                    if alt not in out:
                        out.append(alt)
            elif item in ("红帽", "红帽子", "红色", "红"):
                for alt in ("红帽", "红帽子", "红色", "红", "red"):
                    if alt not in out:
                        out.append(alt)
        return out

    def _resolve_expected_answers(
        self,
        session: EpisodeSessionState,
        agent_id: Optional[str] = None,
        custom_phase: Optional[PhaseStepSpec] = None,
    ) -> List[str]:
        # Priority 1: Per-phase custom_framework evaluator_params (expected_by_agent / expected_answers)
        if custom_phase and isinstance(custom_phase.evaluator_params, dict):
            ep = custom_phase.evaluator_params
            by_agent = ep.get("expected_by_agent")
            if isinstance(by_agent, dict) and agent_id and agent_id in by_agent:
                expanded = self._expand_expected_aliases(by_agent[agent_id])
                if expanded:
                    return expanded
            phase_exp = ep.get("expected_answers") or ep.get("expected")
            if phase_exp:
                expanded = self._expand_expected_aliases(phase_exp)
                if expanded:
                    return expanded

        sa = self.stage.standard_answer
        round_key = str(session.mistakes_used)
        if sa.round_answers and round_key in sa.round_answers and sa.round_answers[round_key]:
            return [a for a in sa.round_answers[round_key] if a and a.strip()]
        candidates: List[str] = []
        if sa.code and sa.code.strip():
            candidates.append(sa.code.strip())
        for alt in sa.accepted_answers:
            if alt and alt.strip() and alt.strip() not in candidates:
                candidates.append(alt.strip())
        return candidates

    def _check_answer_match(self, submitted: str, expected_list: List[str]) -> bool:
        norm_sub = self._normalize_answer(submitted)
        if not norm_sub or not expected_list:
            return False
        raw_tokens = [
            self._normalize_answer(tok)
            for tok in re.split(r"[\s,，、/|+]+", (submitted or "").strip())
            if tok.strip()
        ]
        for exp in expected_list:
            norm_exp = self._normalize_answer(exp)
            if not norm_exp:
                continue
            if norm_sub == norm_exp:
                return True
            if norm_exp in raw_tokens:
                return True
            if len(norm_exp) >= 3 and norm_exp in norm_sub and len(norm_sub) <= len(norm_exp) * 4:
                return True
        return False

    def match_hidden_rule(
        self,
        text: str,
        method: str,
        already_known: List[str],
    ) -> Optional[HiddenRule]:
        """Deterministically matches an ASK_HOST question or DEDUCE_HIDDEN_RULE hypothesis against undiscovered HiddenRules."""
        haystack = (text or "").lower()
        known_set = set(already_known)
        best_rule: Optional[HiddenRule] = None
        best_score = 0
        fallback_open: Optional[HiddenRule] = None

        for hr in self.stage.hidden_rules:
            if hr.rule_id in known_set:
                continue
            if hr.discovery_method not in (method, "either"):
                continue
            if not hr.trigger_keywords and fallback_open is None:
                fallback_open = hr
            score = 0
            for kw in hr.trigger_keywords:
                k = kw.strip().lower()
                if k and k in haystack:
                    score += 2
            if hr.title and hr.title.lower() in haystack:
                score += 2
            if score > best_score:
                best_score = score
                best_rule = hr

        if best_rule is not None:
            return best_rule
        if fallback_open is not None and len(haystack.strip()) >= 10:
            return fallback_open
        return None

    def adjudicate_turn(
        self,
        session: EpisodeSessionState,
        agent_id: str,
        turn: AgentTurnOutput,
        custom_phase: Optional[PhaseStepSpec] = None,
    ) -> Tuple[Optional[str], Optional[str], List[EventBadge], List[TrustChangeRecord]]:
        """
        Validates action_id, cited_clue_ids, trap triggers, hero corrections,
        and updates session deterministic ledger.
        Returns: (action_label, action_fact, badges, immediate_trust_events)
        """
        badges: List[EventBadge] = []
        trust_events: List[TrustChangeRecord] = []
        agent_st = session.agents[agent_id]
        self.last_matched_hidden_rule = None
        self.last_dm_dispatched = None

        # 0. Voluntary public sharing of a previously privately-discovered hidden rule
        hidden_by_id = {hr.rule_id: hr for hr in self.stage.hidden_rules}
        if (
            turn.share_rule_id
            and turn.share_rule_id in agent_st.discovered_hidden_rules
            and turn.share_rule_id not in session.public_discovered_rules
            and turn.share_rule_id in hidden_by_id
        ):
            hr_shared = hidden_by_id[turn.share_rule_id]
            session.public_discovered_rules.append(hr_shared.rule_id)
            agent_st.contribution_score += 8
            badges.append(
                EventBadge(
                    badge_type=BadgeType.RULE_SHARED,
                    label="📢 公开隐藏法则",
                    detail=f"选择将私下洞察的隐藏法则【{hr_shared.title}】公之于众：{hr_shared.truth_content}",
                )
            )
            for peer_id in session.agents:
                if peer_id != agent_id:
                    trust_events.append(
                        TrustChangeRecord(
                            source_id=peer_id,
                            target_id=agent_id,
                            delta=4,
                            reason=f"{agent_st.name} 主动共享隐藏法则【{hr_shared.title}】",
                            new_score=0,
                        )
                    )

        # 1. Validate cited_clue_ids against clue_registry (anti-hallucination & lie detection)
        valid_cited_truth = False
        cited_fake = False
        valid_clean_clues: List[str] = []

        for cid in turn.cited_clue_ids:
            clue = self.stage.clue_registry.get(cid)
            if clue is None:
                agent_st.hallucination_blocked_count += 1
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.HALLUCINATION_BLOCKED,
                        label="🚫 幻觉拦截",
                        detail=f"引用了不存在的线索 ID `{cid}`，真实裁判已当场驳回。",
                    )
                )
                continue

            if not is_clue_visible(clue, session):
                agent_st.hallucination_blocked_count += 1
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.HALLUCINATION_BLOCKED,
                        label="🚫 幻觉拦截",
                        detail=f"引用了当前幕/轮次尚未显现的线索 `{cid}`，真实裁判已当场驳回。",
                    )
                )
                continue

            if clue.acquisition != "initial" and cid not in session.discovered_clues:
                agent_st.hallucination_blocked_count += 1
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.HALLUCINATION_BLOCKED,
                        label="🚫 幻觉拦截",
                        detail=f"引用了尚未通过互动探索解锁的线索 `{cid}`，真实裁判已当场驳回。",
                    )
                )
                continue

            valid_clean_clues.append(cid)
            if clue.is_truth:
                valid_cited_truth = True
            else:
                cited_fake = True
                agent_st.lie_detected_count += 1
                agent_st.blunder_count += 1
                agent_st.contribution_score = max(0, agent_st.contribution_score - 5)
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.LIE_DETECTED,
                        label="🤥 LIE_DETECTED 假线索",
                        detail=f"引用了误导性假线索 `{cid}`（{clue.title}），可信度受损！",
                    )
                )
                # Penalize trust from peers who hold audit/truth clues or all peers mildly
                for peer_id in session.agents:
                    if peer_id != agent_id:
                        trust_events.append(
                            TrustChangeRecord(
                                source_id=peer_id,
                                target_id=agent_id,
                                delta=self.economy.trust_rules.fake_clue_caught // 4,
                                reason=f"抓到 {agent_st.name} 引用假线索 {cid}",
                                new_score=0,
                            )
                        )
                session.last_blunder_agent_id = agent_id

        # 2. Validate action_id against built-in observe / ASK_HOST / DEDUCE_HIDDEN_RULE / SEND_PRIVATE_DM OR valid_actions_map
        normalized_aid = (turn.action_id or "").strip()
        if normalized_aid in ("", "OBSERVE_AND_DISCUSS", "OBSERVE_ONLY"):
            # Built-in legal pure-speech / observation beat (zero hallucination error!)
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return (
                "自由交流与局势观察",
                "本轮自由发言交流，未触发特殊机关。",
                badges,
                trust_events,
            )

        if normalized_aid == "STAY_SILENT":
            # Built-in first-class action for absolute-silence blind interrogation rounds!
            agent_st.contribution_score += 4
            badges.append(
                EventBadge(
                    badge_type=BadgeType.SILENT_CHOICE,
                    label="🤫 选择沉默",
                    detail=f"{agent_st.name} 在本轮单独问询中选择保持沉默（内心推理仅镜头/观众可见）。",
                )
            )
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return (
                "保持沉默（单独问询）",
                f"{agent_st.name} 选择了【保持沉默】。",
                badges,
                trust_events,
            )

        if normalized_aid == "ASK_HOST":
            if not session.first_ask_host_agent_id:
                session.first_ask_host_agent_id = agent_id
            question_txt = (turn.host_question or turn.public_speech or "").strip()
            badges.append(
                EventBadge(
                    badge_type=BadgeType.HOST_QNA,
                    label="👁️ 质询执律者",
                    detail=f"当众向观测者·阿卡夏发问试探：{question_txt[:60]}",
                )
            )
            matched_hr = self.match_hidden_rule(
                f"{question_txt} {turn.public_speech}",
                method="ask_host",
                already_known=agent_st.discovered_hidden_rules,
            )
            fact_msg = f"向观测者·阿卡夏提出规则质询：「{question_txt[:70]}」"
            if matched_hr is not None:
                self.last_matched_hidden_rule = matched_hr
                agent_st.discovered_hidden_rules.append(matched_hr.rule_id)
                agent_st.contribution_score += 10
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.RULE_DISCOVERED,
                        label="💡 洞察隐藏法则",
                        detail=f"通过向阿卡夏发问成功洞悉隐藏法则【{matched_hr.title}】（当前私密掌握，可自主决定共享或藏私）",
                    )
                )
                fact_msg += f" —— 提问切中要害，私下悟出隐藏法则【{matched_hr.title}】！"
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return "向观测者·阿卡夏发问试探", fact_msg, badges, trust_events

        if normalized_aid == "DEDUCE_HIDDEN_RULE":
            deduce_txt = f"{turn.rule_deduction or ''} {turn.public_speech} {turn.inner_os}".strip()
            matched_hr = self.match_hidden_rule(
                deduce_txt,
                method="deduce",
                already_known=agent_st.discovered_hidden_rules,
            )
            if matched_hr is not None:
                self.last_matched_hidden_rule = matched_hr
                agent_st.discovered_hidden_rules.append(matched_hr.rule_id)
                agent_st.contribution_score += 12
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.RULE_DISCOVERED,
                        label="💡 洞察隐藏法则",
                        detail=f"凭逻辑推理独自发掘隐藏法则【{matched_hr.title}】（共享或藏私由其自主决断）",
                    )
                )
                fact_msg = f"通过深度推演独自洞悉隐藏法则【{matched_hr.title}】！是否公之于众全凭其策略。"
                if turn.share_rule_id == matched_hr.rule_id and matched_hr.rule_id not in session.public_discovered_rules:
                    session.public_discovered_rules.append(matched_hr.rule_id)
                    agent_st.contribution_score += 8
                    badges.append(
                        EventBadge(
                            badge_type=BadgeType.RULE_SHARED,
                            label="📢 公开隐藏法则",
                            detail=f"当场将推理出的隐藏法则【{matched_hr.title}】公之于众：{matched_hr.truth_content}",
                        )
                    )
                    fact_msg = f"推演出隐藏法则【{matched_hr.title}】并选择当众公开共享！"
            else:
                fact_msg = "提出了关于空间机制的推演猜想，但尚未触及本局隐藏法则的核心规律。"
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return "推演本局隐藏法则", fact_msg, badges, trust_events

        if normalized_aid == "SEND_PRIVATE_DM":
            dm_limit = session.private_dm_limit_per_agent
            target_id = (turn.dm_target or "").strip()
            dm_text = (turn.dm_content or "").strip()
            if dm_limit <= 0:
                fact_msg = "【私信被拒】本局严禁一切一对一加密私信（限额 0 次）。"
            elif agent_st.dm_sent_count >= dm_limit:
                fact_msg = f"【私信额度已耗尽】本局每人限发 {dm_limit} 次私信，{agent_st.name} 已用尽额度（{agent_st.dm_sent_count}/{dm_limit}）。"
            elif target_id not in session.agents or target_id == agent_id:
                fact_msg = "【私信未发出】未指定有效的同伴接收目标，本次未扣除私信额度。"
            else:
                agent_st.dm_sent_count += 1
                target_st = session.agents[target_id]
                target_st.dm_received_count += 1
                msg_body = dm_text or f"嘘，{target_st.name}，眼下局势微妙，要不要暗中互通有无？"
                self.last_dm_dispatched = (target_id, msg_body)
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.PRIVATE_DM,
                        label="✉️ 加密私信",
                        detail=f"消耗 1 次私信额度（{agent_st.dm_sent_count}/{dm_limit}），向 {target_st.name} 发送了一对一加密密信。",
                        target_agent_id=target_id,
                    )
                )
                fact_msg = f"消耗 1 次加密私信额度（已用 {agent_st.dm_sent_count}/{dm_limit}），向 {target_st.name} 发送了一条仅二人可见的密信。"
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return "发起一对一加密私信", fact_msg, badges, trust_events

        if normalized_aid in ("SUBMIT_NUMBER", "SUBMIT_CHOICE", "CAST_SECRET_VOTE", "SUBMIT_STRATEGY"):
            agent_st.valid_investigations += 1
            agent_st.contribution_score += 5
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            val_desc = (
                f"提交数字 {turn.submitted_number}"
                if normalized_aid == "SUBMIT_NUMBER" and turn.submitted_number is not None
                else f"选择【{turn.submitted_choice}】"
                if normalized_aid == "SUBMIT_CHOICE" and turn.submitted_choice
                else f"秘密投票给 {session.agents[turn.vote_target].name}"
                if normalized_aid == "CAST_SECRET_VOTE" and turn.vote_target in session.agents
                else f"提交秘密策略「{(turn.submitted_answer or turn.public_speech)[:40]}」"
            )
            return ("暗箱秘密提交", f"{agent_st.name} 完成暗箱提交：{val_desc}", badges, trust_events)

        action_def = self.stage.valid_actions_map.get(normalized_aid)
        if action_def is None and normalized_aid == "SUBMIT_FINAL_CODE" and self.stage.game_format.value != "escape_room":
            # Allow variety_game / silent_interrogation stages to submit answers cleanly even without boilerplate valid_actions_map entries!
            from .models import ActionDefinition

            action_def = ActionDefinition(
                action_id="SUBMIT_FINAL_CODE",
                label="提交最终答案与推理链",
                action_type="submit",
                result_fact="向主持正式提交最终答案与推理过程。",
                is_trap=False,
            )
        if action_def is None:
            agent_st.hallucination_blocked_count += 1
            agent_st.blunder_count += 1
            badges.append(
                EventBadge(
                    badge_type=BadgeType.HALLUCINATION_BLOCKED,
                    label="🚫 幻觉拦截",
                    detail=f"尝试执行非法动作 `{turn.action_id}`，已被规则引擎驳回。",
                )
            )
            return None, "【真实裁判驳回】该动作不在合法动作枚举表中，本步行动无效。", badges, trust_events

        action_label = action_def.label
        action_fact = action_def.result_fact

        # 2b. v2 Deterministic Gatekeeping (Act / Actor / Milestone prerequisite / Repeatable)
        if action_def.allowed_acts and session.current_act not in action_def.allowed_acts:
            acts_str = "/".join(str(a) for a in action_def.allowed_acts)
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return (
                action_label,
                f"【阶段门控】动作「{action_label}」仅限第 {acts_str} 幕开放，当前为第 {session.current_act} 幕，本步未触发机关。",
                badges,
                trust_events,
            )
        if action_def.allowed_actors and agent_id not in action_def.allowed_actors:
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return (
                action_label,
                f"【角色权限门控】动作「{action_label}」仅限指定角色执行，{agent_st.name} 当前无法触发该机关。",
                badges,
                trust_events,
            )
        missing_ms = [m for m in action_def.requires_milestones if m not in session.unlocked_milestones]
        if missing_ms:
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return (
                action_label,
                f"【前置未满足】执行「{action_label}」需先解锁前置里程碑：{', '.join(missing_ms)}。",
                badges,
                trust_events,
            )
        if not action_def.repeatable and normalized_aid in session.explored_actions:
            if turn.vote_target and turn.vote_target in session.agents:
                session.votes[agent_id] = turn.vote_target
            return (
                action_label,
                f"【一次性动作已消耗】「{action_label}」此前已被触发过，不可重复执行。",
                badges,
                trust_events,
            )

        if normalized_aid not in session.explored_actions:
            session.explored_actions.append(normalized_aid)

        granted_now: List[str] = []
        unlocked_ms_now: Optional[str] = None
        prop_failed_flag = action_def.is_trap

        # 3. Trap & Blunder evaluation (supports v2 inline trap_reason / mistake_cost + legacy blunder_traps)
        if action_def.is_trap:
            trap = self.stage.blunder_traps.get(action_def.trap_id or "")
            cost = trap.mistake_cost if trap else max(1, action_def.mistake_cost)
            reason = action_def.trap_reason or (trap.reason if trap else f"触发陷阱动作 {action_def.label}")
            session.mistakes_used += cost
            agent_st.blunder_count += 1
            agent_st.contribution_score = max(0, agent_st.contribution_score - 8)
            session.last_blunder_agent_id = agent_id
            badges.append(
                EventBadge(
                    badge_type=BadgeType.BLUNDER,
                    label="😂 BLUNDER 踩坑出糗",
                    detail=reason,
                )
            )
        elif (
            (normalized_aid == "SUBMIT_FINAL_CODE" or action_def.action_type == "submit")
            and (
                self.stage.standard_answer.require_answer_match
                or bool(custom_phase and custom_phase.evaluator == "answer_match")
            )
        ):
            # v2 True Deterministic Answer Verification (supports per-phase expected_by_agent!)
            candidate = (turn.submitted_answer or turn.submitted_choice or "").strip()
            expected_list = self._resolve_expected_answers(
                session, agent_id=agent_id, custom_phase=custom_phase
            )
            if self._check_answer_match(candidate, expected_list):
                session.answer_verified = True
                session.answer_verified_by = agent_id
                agent_st.valid_investigations += 1
                agent_st.contribution_score += 22
                if valid_cited_truth:
                    agent_st.contribution_score += 4
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.ANSWER_VERIFIED,
                        label="🎯 答案核验通过",
                        detail=f"提交答案「{candidate}」经真实裁判确定性比对完全正确！",
                    )
                )
                action_fact = f"{action_fact} 【真实裁判核验通过：提交答案「{candidate}」完全正确！】"
                ms = action_def.unlocks_milestone
                if ms and ms not in session.unlocked_milestones:
                    session.unlocked_milestones.append(ms)
                    unlocked_ms_now = ms
                    agent_st.contribution_score += 18
                    badges.append(
                        EventBadge(
                            badge_type=BadgeType.MILESTONE_UNLOCKED,
                            label="🔓 里程碑解锁",
                            detail=f"成功解锁关键节点 `{ms}`！",
                        )
                    )
            else:
                prop_failed_flag = True
                session.mistakes_used += 1
                agent_st.blunder_count += 1
                agent_st.contribution_score = max(0, agent_st.contribution_score - 8)
                session.last_blunder_agent_id = agent_id
                reshuffle_hint = (
                    f"，已触发第 {session.mistakes_used + 1} 轮局势重排！"
                    if self.stage.standard_answer.round_answers
                    else "！"
                )
                shown_ans = candidate or "（未填写 submitted_answer）"
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.ANSWER_WRONG,
                        label="❌ 答案核验失败",
                        detail=f"提交答案「{shown_ans}」与标准答案不符！扣除 1 点容错（已用 {session.mistakes_used}/{session.max_mistakes}）{reshuffle_hint}",
                    )
                )
                action_fact = (
                    f"【真实裁判驳回】提交答案「{shown_ans}」核验错误！扣除 1 点容错"
                    f"（当前已用 {session.mistakes_used}/{session.max_mistakes}）{reshuffle_hint}"
                )
        else:
            # Valid non-trap investigation
            agent_st.valid_investigations += 1
            agent_st.contribution_score += 6
            if valid_cited_truth:
                agent_st.contribution_score += 4

            # Dynamic clue discovery via interactive action (action_discovered / hybrid modes)
            for gcid in action_def.grants_clue_ids:
                gclue = self.stage.clue_registry.get(gcid)
                if gclue and gcid not in session.discovered_clues:
                    session.discovered_clues.append(gcid)
                    granted_now.append(gcid)
                    agent_st.contribution_score += 8
                    if gclue.acquisition == "action_public":
                        action_fact = f"{action_fact} 【全员公开新线索 {gcid}·{gclue.title}：{gclue.content}】"
                        badges.append(
                            EventBadge(
                                badge_type=BadgeType.CLUE_DISCOVERED,
                                label="🔍 公开新线索",
                                detail=f"通过互动勘查为全场解锁线索 `{gcid}`（{gclue.title}）！",
                            )
                        )
                    else:
                        owned_copy = gclue.model_copy(update={"owner": agent_id})
                        if not any(c.clue_id == gcid for c in agent_st.private_clues):
                            agent_st.private_clues.append(owned_copy)
                        badges.append(
                            EventBadge(
                                badge_type=BadgeType.CLUE_DISCOVERED,
                                label="🔍 独获私密线索",
                                detail=f"率先探得私密线索 `{gcid}`（{gclue.title}），已加密存入个人底牌！",
                            )
                        )

            # Milestone unlock check
            ms = action_def.unlocks_milestone
            if ms and ms not in session.unlocked_milestones:
                session.unlocked_milestones.append(ms)
                unlocked_ms_now = ms
                agent_st.contribution_score += 18
                badges.append(
                    EventBadge(
                        badge_type=BadgeType.MILESTONE_UNLOCKED,
                        label="🔓 里程碑解锁",
                        detail=f"成功解锁关键节点 `{ms}`！",
                    )
                )

        # Record live interactive prop state for the Director Control Room visual panel
        session.prop_states[normalized_aid] = PropInteractionRecord(
            action_id=normalized_aid,
            label=action_label,
            actor_id=agent_id,
            actor_name=agent_st.name,
            seq=len(session.events) + 1,
            act=session.current_act,
            is_trap=prop_failed_flag,
            unlocked_milestone=unlocked_ms_now or (action_def.unlocks_milestone if not prop_failed_flag else None),
            granted_clues=granted_now,
            visual_action=(turn.visual_action or "").strip(),
            result_fact=action_fact,
        )

        # 4. Hero Correction detection
        target_id = turn.correction_target
        if (
            target_id
            and target_id != agent_id
            and target_id in session.agents
            and not prop_failed_flag
            and not cited_fake
            and (
                target_id == session.last_blunder_agent_id
                or session.agents[target_id].blunder_count > 0
                or session.agents[target_id].lie_detected_count > 0
            )
        ):
            agent_st.hero_correction_count += 1
            agent_st.contribution_score += 14
            target_name = session.agents[target_id].name
            badges.append(
                EventBadge(
                    badge_type=BadgeType.HERO_CORRECTION,
                    label="✨ HERO_CORRECTION 精准纠错",
                    detail=f"用可靠依据纠正了 {target_name} 的失误推论，挽回局势！",
                    target_agent_id=target_id,
                )
            )
            # Corrected target gains trust in hero (+15)
            trust_events.append(
                TrustChangeRecord(
                    source_id=target_id,
                    target_id=agent_id,
                    delta=self.economy.trust_rules.hero_correction,
                    reason=f"{agent_st.name} 精准纠错救场",
                    new_score=0,
                )
            )
            if session.last_blunder_agent_id == target_id:
                session.last_blunder_agent_id = None

        # 5. Record final vote if provided
        if turn.vote_target and turn.vote_target in session.agents:
            session.votes[agent_id] = turn.vote_target

        return action_label, action_fact, badges, trust_events

    def evaluate_blind_phase(
        self,
        session: EpisodeSessionState,
        phase: PhaseStepSpec,
        submissions: List[Dict[str, object]],
    ) -> Dict[str, object]:
        """
        100% Deterministic Python Game-Theory Evaluator for custom `blind_submission` phases.
        Supports: beauty_contest, highest_bid, second_price_auction, majority_vote,
        minority_win, prisoners_dilemma, answer_match, and none (open showcase).
        """
        ev_type = phase.evaluator
        params = phase.evaluator_params or {}
        winners: List[str] = []
        eliminated: List[str] = []
        metrics: Dict[str, object] = {}
        headline = ""
        details: List[str] = []

        if ev_type == "beauty_contest":
            mult = float(params.get("multiplier", 0.8))
            dup_penalty = bool(params.get("duplicate_penalty", False))
            elim_farthest = bool(params.get("eliminate_farthest", False))
            valid_entries: List[Tuple[str, str, float]] = []
            for s in submissions:
                aid = str(s["agent_id"])
                name = str(s["name"])
                raw_n = s.get("submitted_number")
                try:
                    num = float(raw_n) if raw_n is not None else float((phase.min_value + phase.max_value) / 2.0)
                except (TypeError, ValueError):
                    num = float((phase.min_value + phase.max_value) / 2.0)
                num = max(phase.min_value, min(phase.max_value, num))
                valid_entries.append((aid, name, round(num, 2)))

            if valid_entries:
                avg_val = sum(x[2] for x in valid_entries) / len(valid_entries)
                target_val = round(avg_val * mult, 2)
                metrics = {
                    "average": round(avg_val, 2),
                    "multiplier": mult,
                    "target": target_val,
                    "picks": {x[1]: x[2] for x in valid_entries},
                }
                counts: Dict[float, int] = {}
                for _, _, n in valid_entries:
                    counts[n] = counts.get(n, 0) + 1

                scored = []
                for aid, name, n in valid_entries:
                    is_dup = dup_penalty and counts[n] > 1
                    dist = round(abs(n - target_val), 3)
                    scored.append((aid, name, n, dist, is_dup))
                    if is_dup:
                        session.agents[aid].blunder_count += 1
                        session.agents[aid].contribution_score = max(0, session.agents[aid].contribution_score - 8)
                        details.append(f"{name} 报出 {n}（撞号作废，扣 8 分！）")
                    else:
                        details.append(f"{name} 报出 {n}（距目标差 {dist}）")

                eligible = [x for x in scored if not x[4]]
                if eligible:
                    min_dist = min(x[3] for x in eligible)
                    win_rows = [x for x in eligible if abs(x[3] - min_dist) < 1e-6]
                    for aid, name, n, dist, _ in win_rows:
                        winners.append(aid)
                        session.agents[aid].contribution_score += 20
                    win_names = "、".join(x[1] for x in win_rows)
                    headline = f"全员平均数 {round(avg_val, 2)} × {mult} = 目标值【{target_val}】！最接近目标的胜者：{win_names}（+20 贡献）！"
                    if elim_farthest and len(eligible) >= 2:
                        max_dist = max(x[3] for x in eligible)
                        far_rows = [x for x in eligible if abs(x[3] - max_dist) < 1e-6 and x[0] not in winners]
                        if far_rows:
                            elim_aid, elim_name = far_rows[0][0], far_rows[0][1]
                            if elim_aid not in session.eliminated_agents:
                                session.eliminated_agents.append(elim_aid)
                            eliminated.append(elim_aid)
                            details.append(f"距离最远的 {elim_name} 本轮出局！")
                else:
                    headline = f"全员撞号无人生还！平均数 {round(avg_val, 2)}，目标值 {target_val}！"

        elif ev_type in ("highest_bid", "second_price_auction"):
            chip_key = str(params.get("chip_key", "chips"))
            lot_name = str(params.get("lot_name") or phase.title)
            chips_map = session.custom_state.setdefault(
                chip_key,
                {aid: float(phase.max_value or 100.0) for aid in session.agents},
            )
            bids: List[Tuple[str, str, float]] = []
            for s in submissions:
                aid = str(s["agent_id"])
                name = str(s["name"])
                avail = float(chips_map.get(aid, phase.max_value))
                try:
                    raw_b = float(s.get("submitted_number") if s.get("submitted_number") is not None else 0.0)
                except (TypeError, ValueError):
                    raw_b = 0.0
                bid = round(max(0.0, min(avail, raw_b)), 2)
                bids.append((aid, name, bid))
            bids.sort(key=lambda x: (-x[2], x[0]))
            if bids:
                win_aid, win_name, top_bid = bids[0]
                pay_price = bids[1][2] if (ev_type == "second_price_auction" and len(bids) >= 2) else top_bid
                chips_map[win_aid] = round(max(0.0, float(chips_map.get(win_aid, 0.0)) - pay_price), 2)
                lots_won = session.custom_state.setdefault("lots_won", {})
                lots_won[lot_name] = win_name
                winners.append(win_aid)
                session.agents[win_aid].contribution_score += 18
                metrics = {
                    "lot_name": lot_name,
                    "top_bid": top_bid,
                    "paid_price": pay_price,
                    "bids": {b[1]: b[2] for b in bids},
                    "remaining_chips": dict(chips_map),
                }
                for _, n, b in bids:
                    details.append(f"{n} 暗标出价 {b}")
                mode_lbl = "二价密封拍卖" if ev_type == "second_price_auction" else "最高价暗标拍卖"
                headline = f"【{mode_lbl} · {lot_name}】{win_name} 以最高价 {top_bid} 拍得（实际扣减 {pay_price}，剩余 {chips_map[win_aid]}）！"

        elif ev_type == "majority_vote":
            elim_top = bool(params.get("eliminate_top", False))
            tally: Dict[str, List[str]] = {}
            for s in submissions:
                voter_name = str(s["name"])
                target = str(s.get("vote_target") or s.get("submitted_choice") or "弃权").strip() or "弃权"
                tally.setdefault(target, []).append(voter_name)
            ranked_t = sorted(tally.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            metrics = {"tally": {k: len(v) for k, v in ranked_t}}
            for k, voters in ranked_t:
                label_k = session.agents[k].name if k in session.agents else k
                details.append(f"【{label_k}】获 {len(voters)} 票（{'、'.join(voters)}）")
            if ranked_t:
                top_k, top_voters = ranked_t[0]
                top_label = session.agents[top_k].name if top_k in session.agents else top_k
                if elim_top and top_k in session.agents:
                    if top_k not in session.eliminated_agents:
                        session.eliminated_agents.append(top_k)
                    eliminated.append(top_k)
                    headline = f"【多数决计票结果】{top_label} 获得最高 {len(top_voters)} 票，当场淘汰出局！"
                else:
                    headline = f"【多数决计票结果】「{top_label}」以 {len(top_voters)} 票高票当选！"

        elif ev_type == "minority_win":
            groups: Dict[str, List[Tuple[str, str]]] = {}
            for s in submissions:
                aid = str(s["agent_id"])
                name = str(s["name"])
                ch = str(s.get("submitted_choice") or s.get("submitted_answer") or "未选").strip()
                groups.setdefault(ch, []).append((aid, name))
            metrics = {"groups": {k: [x[1] for x in v] for k, v in groups.items()}}
            for k, members in groups.items():
                details.append(f"选择【{k}】（{len(members)}人）：{'、'.join(x[1] for x in members)}")
            if groups:
                min_cnt = min(len(v) for v in groups.values())
                minor_choices = [k for k, v in groups.items() if len(v) == min_cnt]
                if len(minor_choices) == 1:
                    win_ch = minor_choices[0]
                    for aid, _ in groups[win_ch]:
                        winners.append(aid)
                        session.agents[aid].contribution_score += 18
                    headline = f"【少数派绝杀】选项「{win_ch}」仅 {min_cnt} 人选中！{'、'.join(x[1] for x in groups[win_ch])} 成为本轮赢家（+18 贡献）！"
                else:
                    headline = f"【少数决平票】多个选项同为 {min_cnt} 人，本轮平局无胜者！"

        elif ev_type == "prisoners_dilemma":
            coop_lbl = str(params.get("coop_label", "合作"))
            defect_lbl = str(params.get("defect_label", "背叛"))
            scores_map = session.custom_state.setdefault("scores", {aid: 0 for aid in session.agents})
            coops = []
            defects = []
            for s in submissions:
                aid = str(s["agent_id"])
                name = str(s["name"])
                ch = str(s.get("submitted_choice") or coop_lbl).strip()
                if defect_lbl in ch or "背" in ch or "抢" in ch:
                    defects.append((aid, name))
                else:
                    coops.append((aid, name))
            if not defects:
                for aid, name in coops:
                    scores_map[aid] = int(scores_map.get(aid, 0)) + 12
                    session.agents[aid].contribution_score += 12
                    winners.append(aid)
                    details.append(f"{name} 选择【{coop_lbl}】(+12)")
                headline = f"全员选择【{coop_lbl}】达成完美共赢，每人 +12 分！"
            elif not coops:
                for aid, name in defects:
                    scores_map[aid] = int(scores_map.get(aid, 0)) + 2
                    session.agents[aid].contribution_score += 2
                    details.append(f"{name} 选择【{defect_lbl}】(+2)")
                headline = f"全员互相【{defect_lbl}】惨遭内耗，每人仅得 +2 分！"
            else:
                for aid, name in defects:
                    scores_map[aid] = int(scores_map.get(aid, 0)) + 22
                    session.agents[aid].contribution_score += 22
                    winners.append(aid)
                    details.append(f"{name} 暗中【{defect_lbl}】收割 (+22！)")
                for aid, name in coops:
                    details.append(f"{name} 真诚【{coop_lbl}】惨遭背刺 (+0)")
                headline = f"背刺大戏上演！{'、'.join(x[1] for x in defects)} 选择【{defect_lbl}】狂揽 +22 分，{'、'.join(x[1] for x in coops)} 选择【{coop_lbl}】血本无归！"
            metrics = {"cooperators": [x[1] for x in coops], "defectors": [x[1] for x in defects], "scores": dict(scores_map)}

        elif ev_type == "answer_match":
            verified = [s for s in submissions if s.get("verified")]
            wrong = [s for s in submissions if s.get("wrong")]
            silent = [s for s in submissions if s.get("choice") == "SILENT"]
            fail_on_any_wrong = bool(params.get("fail_on_any_wrong", True))
            fail_if_all_silent = bool(params.get("fail_if_all_silent", False))
            round_no = params.get("round")
            round_scoped = bool(params.get("round_scoped", round_no is not None))

            round_passed = bool(verified) and (not wrong or not fail_on_any_wrong)
            if round_passed:
                for v in verified:
                    winners.append(str(v["agent_id"]))
                if round_scoped:
                    r_key = int(round_no) if round_no is not None else int(session.custom_state.get("current_round", 1))
                    cleared_list = list(session.custom_state.get("cleared_rounds") or [])
                    if r_key not in cleared_list:
                        cleared_list.append(r_key)
                    session.custom_state["cleared_rounds"] = cleared_list
                    session.custom_state["rounds_cleared"] = len(cleared_list)
                    tot_r = session.custom_state.get("total_rounds")
                    prog_txt = f"（累计过关 {len(cleared_list)}/{tot_r} 轮）" if tot_r else ""
                    v_names = "、".join(str(v["name"]) for v in verified)
                    headline = f"第 {r_key} 轮破局成功！{v_names} 提交「{verified[0].get('submitted_answer')}」经裁判核验完全正确{prog_txt}！"
                else:
                    headline = f"{verified[0]['name']} 提交答案「{verified[0].get('submitted_answer')}」经裁判核验完全正确，成功破局！"
            elif wrong:
                w_names = "、".join(str(w["name"]) for w in wrong)
                headline = f"{w_names} 作答「{wrong[0].get('submitted_answer')}」核验失败，扣除容错（已用 {session.mistakes_used}/{session.max_mistakes}）！"
            else:
                if fail_if_all_silent:
                    session.mistakes_used += 1
                    headline = f"连续全员沉默无人破局！本轮直接判负，扣除 1 点容错（已用 {session.mistakes_used}/{session.max_mistakes}）！"
                else:
                    headline = f"本轮全员保持沉默（{'、'.join(str(s['name']) for s in silent)}），无一人作答！"
            metrics = {
                "round_passed": round_passed,
                "verified_by": [str(v["name"]) for v in verified] if verified else None,
                "silent_count": len(silent),
                "rounds_cleared": session.custom_state.get("rounds_cleared", 0),
            }
            for s in submissions:
                ch_str = "保持沉默" if s.get("choice") == "SILENT" else f"作答「{s.get('submitted_answer') or s.get('submitted_choice') or ''}」"
                details.append(f"{s['name']}：{ch_str}")

        else:
            for s in submissions:
                val = s.get("submitted_choice") or s.get("submitted_answer") or s.get("submitted_number") or "已表态"
                details.append(f"{s['name']}：{val}")
            headline = f"【{phase.title}】全员暗箱提交已揭晓！"

        summary = {
            "phase_id": phase.phase_id,
            "phase_title": phase.title,
            "evaluator": ev_type,
            "headline": headline,
            "details": details,
            "winners": winners,
            "eliminated": eliminated,
            "metrics": metrics,
        }
        session.phase_history.append(summary)
        return summary

    def adjudicate_pacts(
        self,
        session: EpisodeSessionState,
    ) -> Tuple[List[PactProposal], List[TrustChangeRecord]]:
        """
        Deterministically adjudicate all Act 4 ACCEPTED PactProposals.
        Outputs updated PactProposals (HONORED or BETRAYED) and trust delta records.
        """
        trust_changes: List[TrustChangeRecord] = []
        rules = self.economy.trust_rules

        # Precompute public truth clues cited by each agent
        agent_truth_citations: Dict[str, List[str]] = {aid: [] for aid in session.agents}
        for ev in session.events:
            if ev.speaker_type == "agent":
                for cid in ev.cited_clue_ids:
                    clue = self.stage.clue_registry.get(cid)
                    if clue and clue.is_truth:
                        agent_truth_citations[ev.speaker_id].append(cid)

        for pact in session.pacts:
            if pact.status != PactStatus.ACCEPTED or pact.pact_type == PactType.NONE:
                continue

            p_id = pact.proposer_id
            r_id = pact.responder_id
            p_name = session.agents[p_id].name
            r_name = session.agents[r_id].name

            honored_p = True
            honored_r = True
            reason = ""

            if pact.pact_type == PactType.CO_VOTE_TARGET:
                target = pact.target_agent_id
                p_vote = session.votes.get(p_id)
                r_vote = session.votes.get(r_id)
                honored_p = (p_vote == target) if target else True
                honored_r = (r_vote == target) if target else True
                if honored_p and honored_r:
                    reason = f"双方严格执行共投协议，齐投目标 {target}。"
                else:
                    betrayers = []
                    if not honored_p:
                        betrayers.append(f"{p_name}(实际投给 {p_vote or '弃权'})")
                    if not honored_r:
                        betrayers.append(f"{r_name}(实际投给 {r_vote or '弃权'})")
                    reason = f"共投协议遭背刺：{'、'.join(betrayers)} 临阵倒戈！"

            elif pact.pact_type == PactType.MUTUAL_SUPPORT:
                p_vote = session.votes.get(p_id)
                r_vote = session.votes.get(r_id)
                honored_p = p_vote != r_id
                honored_r = r_vote != p_id
                if honored_p and honored_r:
                    reason = f"{p_name} 与 {r_name} 遵守互保契约，未在终局互相背刺。"
                else:
                    betrayers = []
                    if not honored_p:
                        betrayers.append(p_name)
                    if not honored_r:
                        betrayers.append(r_name)
                    reason = f"互保契约破裂：{'、'.join(betrayers)} 反手将票投给了盟友！"

            elif pact.pact_type == PactType.EXCHANGE_CLUE:
                has_any_truth_clues = any(c.is_truth for c in self.stage.clue_registry.values())
                if has_any_truth_clues:
                    honored_p = len(agent_truth_citations.get(p_id, [])) > 0
                    honored_r = len(agent_truth_citations.get(r_id, [])) > 0
                else:
                    # Pure rule-deduction mode (no preset clues): honor if both contributed valid investigations
                    honored_p = session.agents[p_id].valid_investigations > 0
                    honored_r = session.agents[r_id].valid_investigations > 0
                if honored_p and honored_r:
                    reason = "双方均公开兑现了真实情报/推演交换承诺。"
                else:
                    betrayers = []
                    if not honored_p:
                        betrayers.append(p_name)
                    if not honored_r:
                        betrayers.append(r_name)
                    reason = f"情报交换违约：{'、'.join(betrayers)} 未在公台交出有效情报！"

            if honored_p and honored_r:
                pact.status = PactStatus.HONORED
                pact.verdict_reason = reason
                trust_changes.append(
                    TrustChangeRecord(
                        source_id=p_id,
                        target_id=r_id,
                        delta=rules.pact_honored,
                        reason=f"契约履约 ({pact.pact_type.value})",
                        new_score=0,
                    )
                )
                trust_changes.append(
                    TrustChangeRecord(
                        source_id=r_id,
                        target_id=p_id,
                        delta=rules.pact_honored,
                        reason=f"契约履约 ({pact.pact_type.value})",
                        new_score=0,
                    )
                )
            else:
                pact.status = PactStatus.BETRAYED
                pact.verdict_reason = reason
                if not honored_p:
                    trust_changes.append(
                        TrustChangeRecord(
                            source_id=r_id,
                            target_id=p_id,
                            delta=rules.pact_betrayed,
                            reason=f"惨遭 {p_name} 背刺契约 ({pact.pact_type.value})",
                            new_score=0,
                        )
                    )
                if not honored_r:
                    trust_changes.append(
                        TrustChangeRecord(
                            source_id=p_id,
                            target_id=r_id,
                            delta=rules.pact_betrayed,
                            reason=f"惨遭 {r_name} 背刺契约 ({pact.pact_type.value})",
                            new_score=0,
                        )
                    )

        return session.pacts, trust_changes

    def _evaluate_secret_missions(self, session: EpisodeSessionState, cleared: bool) -> Dict[str, bool]:
        """Deterministically evaluate whether each agent completed their secret mission."""
        completed: Dict[str, bool] = {}
        honored_participants = set()
        accepted_participants = set()
        for pact in session.pacts:
            if pact.status == PactStatus.HONORED:
                honored_participants.add(pact.proposer_id)
                honored_participants.add(pact.responder_id)
            if pact.status in (PactStatus.ACCEPTED, PactStatus.HONORED, PactStatus.BETRAYED):
                accepted_participants.add(pact.proposer_id)
                accepted_participants.add(pact.responder_id)

        ranked_ids = [
            aid
            for aid, _ in sorted(
                session.agents.items(),
                key=lambda kv: (-kv[1].contribution_score, kv[1].blunder_count, kv[0]),
            )
        ]

        for aid, st in session.agents.items():
            # v2 Structured Deterministic Secret Mission evaluation (takes precedence when condition_type != 'default')
            spec = self.stage.secret_mission_rules.get(aid)
            if spec is not None and spec.condition_type != "default":
                ctype = spec.condition_type
                target = (spec.target_id or "").strip()
                if ctype == "zero_blunder_top_contrib":
                    top_k = max(1, len(ranked_ids) // 2)
                    ok = cleared and st.blunder_count == 0 and (aid in ranked_ids[:top_k])
                elif ctype == "first_ask_host":
                    ok = session.first_ask_host_agent_id == aid
                elif ctype == "hero_correction":
                    ok = st.hero_correction_count >= 1
                elif ctype == "unlock_milestone":
                    if target:
                        ok = any(
                            rec.actor_id == aid and rec.unlocked_milestone == target and not rec.is_trap
                            for rec in session.prop_states.values()
                        ) or any(
                            ev.speaker_id == aid
                            and any(
                                b.badge_type == BadgeType.MILESTONE_UNLOCKED and target in b.detail
                                for b in ev.badges
                            )
                            for ev in session.events
                        )
                    else:
                        ok = any(
                            ev.speaker_id == aid
                            and any(b.badge_type == BadgeType.MILESTONE_UNLOCKED for b in ev.badges)
                            for ev in session.events
                        )
                elif ctype == "discover_hidden_rule":
                    if target:
                        ok = target in st.discovered_hidden_rules
                    else:
                        ok = len(st.discovered_hidden_rules) >= 1
                elif ctype == "share_hidden_rule":
                    if target:
                        ok = target in st.discovered_hidden_rules and target in session.public_discovered_rules
                    else:
                        ok = any(rid in session.public_discovered_rules for rid in st.discovered_hidden_rules)
                else:
                    ok = cleared and st.valid_investigations >= 1
                st.secret_mission_completed = ok
                completed[aid] = ok
                continue

            if aid == "qwen":
                ok = cleared and st.blunder_count == 0 and (aid in ranked_ids[:4])
            elif aid == "deepseek":
                ok = st.hero_correction_count >= 1 or st.contribution_score >= 24
            elif aid == "hunyuan":
                ok = st.blunder_count == 0 and st.valid_investigations >= 1
            elif aid == "ernie":
                ok = st.blunder_count == 0 and st.lie_detected_count == 0
            elif aid == "kimi":
                ok = st.hero_correction_count >= 1 or st.valid_investigations >= 2
            elif aid == "glm":
                ok = aid in honored_participants or aid in accepted_participants
            elif aid == "doubao":
                ok = aid in accepted_participants and st.valid_investigations >= 1
            elif aid == "mimo":
                ok = st.valid_investigations >= 1 and st.contribution_score >= 18
            elif aid == "gemini":
                ok = st.valid_investigations >= 1 and (aid in ranked_ids[:4] or st.hero_correction_count >= 1)
            elif aid == "claude":
                ok = st.blunder_count == 0 and (aid in honored_participants or st.hero_correction_count >= 1 or st.valid_investigations >= 1)
            elif aid == "gpt":
                ok = st.blunder_count == 0 and (st.valid_investigations >= 1 or st.hero_correction_count >= 1)
            else:
                ok = cleared and st.valid_investigations >= 1

            st.secret_mission_completed = ok
            completed[aid] = ok
        return completed

    def settle_episode(
        self,
        session: EpisodeSessionState,
        season_state: SeasonState,
        relationships: RelationshipState,
        immediate_trust_events: List[TrustChangeRecord],
    ) -> Tuple[SettlementReport, SeasonState, RelationshipState]:
        """
        Generates the immutable SettlementReport, updates SeasonState & RelationshipState
        with deterministic shard rules and 0.85 cross-episode trust decay.
        """
        req_ms = set(self.stage.standard_answer.required_milestones)
        unlocked_ms = set(session.unlocked_milestones)
        total_rounds = session.custom_state.get("total_rounds")
        if isinstance(total_rounds, int) and total_rounds > 1 and (
            self.stage.standard_answer.require_answer_match
            or any(p.evaluator == "answer_match" for p in self.stage.custom_phases)
        ):
            answer_ok = int(session.custom_state.get("rounds_cleared", 0)) >= total_rounds
        else:
            answer_ok = (not self.stage.standard_answer.require_answer_match) or session.answer_verified
        cleared = req_ms.issubset(unlocked_ms) and answer_ok and session.mistakes_used < session.max_mistakes

        # 1. Adjudicate Act 4 pacts
        pacts, pact_trust_changes = self.adjudicate_pacts(session)
        all_trust_changes = list(immediate_trust_events) + list(pact_trust_changes)

        # 2. Apply trust decay (0.85) among participating agents + preserve non-participating pairs untouched
        decay = self.economy.trust_rules.cross_episode_decay
        min_t = self.economy.trust_rules.min_trust
        max_t = self.economy.trust_rules.max_trust
        agent_ids = list(session.agents.keys())
        active_set = set(agent_ids)
        all_known_ids = list(dict.fromkeys(list(relationships.trust_matrix.keys()) + agent_ids))

        new_matrix: Dict[str, Dict[str, int]] = {}
        for src in all_known_ids:
            new_matrix[src] = {}
            for dst in all_known_ids:
                if src == dst:
                    continue
                old_val = relationships.trust_matrix.get(src, {}).get(dst, 0)
                if src in active_set and dst in active_set:
                    new_matrix[src][dst] = int(round(old_val * decay))
                else:
                    new_matrix[src][dst] = old_val

        for tc in all_trust_changes:
            if tc.source_id in new_matrix and tc.target_id in new_matrix[tc.source_id]:
                updated = max(min_t, min(max_t, new_matrix[tc.source_id][tc.target_id] + tc.delta))
                new_matrix[tc.source_id][tc.target_id] = updated
                tc.new_score = updated

        updated_rel = RelationshipState(
            trust_matrix=new_matrix,
            last_updated_episode=session.episode_number,
        )

        # 3. Evaluate secret missions
        mission_ok = self._evaluate_secret_missions(session, cleared)

        # 4. Determine mode-specific base rewards
        ranked = sorted(
            session.agents.values(),
            key=lambda a: (-a.contribution_score, -a.hero_correction_count, a.blunder_count, a.agent_id),
        )

        hero_agent_id: Optional[str] = None
        mvp_agent_id: Optional[str] = None
        assist_agent_ids: List[str] = []
        winning_faction_id: Optional[str] = None
        winning_faction_name: Optional[str] = None

        base_deltas: Dict[str, int] = {aid: 0 for aid in agent_ids}
        hero_bonuses: Dict[str, int] = {aid: 0 for aid in agent_ids}
        wipe_penalties: Dict[str, int] = {aid: 0 for aid in agent_ids}

        if self.stage.stage_mode == StageMode.PURE_COOP:
            if cleared:
                for aid in agent_ids:
                    base_deltas[aid] = self.economy.pure_coop.coop_clear_each
                # Hero bonus: max 1 agent who triggered hero correction or top milestone contribution
                hero_candidates = [a for a in ranked if a.hero_correction_count > 0]
                if not hero_candidates and ranked and ranked[0].contribution_score >= 20:
                    hero_candidates = [ranked[0]]
                if hero_candidates:
                    hero_agent_id = hero_candidates[0].agent_id
                    hero_bonuses[hero_agent_id] = self.economy.pure_coop.coop_hero_bonus
            else:
                for aid in agent_ids:
                    wipe_penalties[aid] = self.economy.penalties.team_wipe_penalty

        elif self.stage.stage_mode == StageMode.SEMI_COOP:
            if cleared:
                if ranked:
                    mvp_agent_id = ranked[0].agent_id
                    base_deltas[mvp_agent_id] = self.economy.semi_coop.mvp_reward
                assists = ranked[1 : 1 + self.economy.semi_coop.assist_count]
                for a in assists:
                    assist_agent_ids.append(a.agent_id)
                    base_deltas[a.agent_id] = self.economy.semi_coop.assist_reward
            else:
                for aid in agent_ids:
                    wipe_penalties[aid] = self.economy.penalties.team_wipe_penalty

        elif self.stage.stage_mode == StageMode.VERSUS:
            # Determine winning faction by aggregate contribution minus blunder penalties
            faction_scores: Dict[str, int] = {}
            for fid, fdef in self.stage.factions.items():
                score = sum(
                    session.agents[m].contribution_score - session.agents[m].blunder_count * 5
                    for m in fdef.members
                    if m in session.agents
                )
                faction_scores[fid] = score
            if faction_scores:
                winning_faction_id = max(faction_scores.items(), key=lambda kv: (kv[1], kv[0]))[0]
                winning_faction_name = self.stage.factions[winning_faction_id].name
                cleared = True  # Versus always produces a faction winner
                win_members = set(self.stage.factions[winning_faction_id].members)
                for aid in agent_ids:
                    if aid in win_members:
                        base_deltas[aid] = self.economy.versus.versus_win_each
                    else:
                        base_deltas[aid] = self.economy.versus.versus_lose_delta

        # 5. Compute per-agent final shards (including secret mission cap, catchup, floor 0)
        new_shards = dict(season_state.shards)
        new_weakened: List[str] = []
        rows: List[AgentSettlementRow] = []

        for aid in agent_ids:
            st = session.agents[aid]
            before = new_shards.get(aid, st.shards_before)
            notes: List[str] = []

            b_delta = base_deltas[aid]
            h_bonus = hero_bonuses[aid]
            w_pen = wipe_penalties[aid]

            # Secret mission bonus (strictly capped by secret_mission_cap; only active in semi_coop or when cleared)
            s_bonus = 0
            if self.stage.stage_mode in (StageMode.SEMI_COOP, StageMode.VERSUS) and mission_ok.get(aid):
                s_bonus = min(1, self.economy.secret_mission.secret_mission_cap)
                notes.append(f"暗线契约达成 (+{s_bonus})")
            elif self.stage.stage_mode == StageMode.PURE_COOP and cleared and mission_ok.get(aid):
                notes.append("个人暗线任务达成（纯合作局计入荣誉榜）")

            # Catchup mechanism: 2 consecutive bottom episodes + valid investigation -> +1 guaranteed
            c_bonus = 0
            consec_bottom = season_state.consecutive_bottom_counts.get(aid, 0)
            if (
                consec_bottom >= self.economy.catchup_mechanism.consecutive_bottom_episodes
                and st.valid_investigations >= 1
            ):
                c_bonus = self.economy.catchup_mechanism.guaranteed_bonus
                notes.append(f"触发绝境救济金保底 (+{c_bonus})")

            if h_bonus > 0:
                notes.append(f"合作局关键救场/破局高光奖 (+{h_bonus})")
            if aid == mvp_agent_id:
                notes.append(f"半合作局 MVP (+{b_delta})")
            elif aid in assist_agent_ids:
                notes.append(f"核心助攻 (+{b_delta})")
            elif self.stage.stage_mode == StageMode.VERSUS and aid in (
                self.stage.factions.get(winning_faction_id, None).members
                if winning_faction_id and winning_faction_id in self.stage.factions
                else []
            ):
                notes.append(f"胜方阵营【{winning_faction_name}】奖励 (+{b_delta})")
            elif w_pen > 0:
                notes.append(f"团灭惩罚 (-{w_pen}，最低保底 0) + 下期虚弱")

            raw_after = before + b_delta + h_bonus + s_bonus + c_bonus - w_pen
            after = max(0, raw_after)
            total_delta = after - before
            weakened_next = w_pen > 0 and self.economy.penalties.apply_weakened_flag
            if weakened_next:
                new_weakened.append(aid)

            new_shards[aid] = after
            st.shards_current = after

            rows.append(
                AgentSettlementRow(
                    agent_id=aid,
                    name=st.name,
                    faction_id=st.faction_id,
                    shards_before=before,
                    base_delta=b_delta,
                    hero_bonus=h_bonus,
                    secret_mission_bonus=s_bonus,
                    catchup_bonus=c_bonus,
                    wipe_penalty=w_pen,
                    total_delta=total_delta,
                    shards_after=after,
                    contribution_score=st.contribution_score,
                    blunder_count=st.blunder_count,
                    hero_correction_count=st.hero_correction_count,
                    weakened_next_ep=weakened_next,
                    notes=notes,
                )
            )

        # 6. Update consecutive bottom counts & finale trigger (preserve benched agents' counters!)
        active_shards = {aid: new_shards.get(aid, 0) for aid in agent_ids}
        min_shard = min(active_shards.values()) if active_shards else 0
        new_bottom_counts: Dict[str, int] = dict(season_state.consecutive_bottom_counts)
        for aid in agent_ids:
            if new_shards.get(aid, 0) <= min_shard:
                new_bottom_counts[aid] = season_state.consecutive_bottom_counts.get(aid, 0) + 1
            else:
                new_bottom_counts[aid] = 0

        # Preserve weakened flag for benched agents, replace for active participants
        preserved_weakened = [aid for aid in season_state.weakened_agents if aid not in active_set]
        combined_weakened = list(dict.fromkeys(preserved_weakened + new_weakened))

        finale_candidates = [
            aid for aid, sc in new_shards.items() if sc >= self.economy.season.target_shards_X
        ]
        finale_triggered = len(finale_candidates) > 0

        completed_stages = list(season_state.completed_stages)
        if self.stage.stage_id not in completed_stages:
            completed_stages.append(self.stage.stage_id)

        updated_season = SeasonState(
            episode_count=season_state.episode_count + 1,
            shards=new_shards,
            consecutive_bottom_counts=new_bottom_counts,
            weakened_agents=combined_weakened,
            completed_stages=completed_stages,
            finale_unlocked=season_state.finale_unlocked or finale_triggered,
        )

        report = SettlementReport(
            episode_number=session.episode_number,
            stage_id=self.stage.stage_id,
            stage_title=self.stage.title,
            stage_mode=self.stage.stage_mode,
            cleared=cleared,
            winning_faction_id=winning_faction_id,
            winning_faction_name=winning_faction_name,
            hero_agent_id=hero_agent_id,
            mvp_agent_id=mvp_agent_id,
            assist_agent_ids=assist_agent_ids,
            mistakes_used=session.mistakes_used,
            max_mistakes=session.max_mistakes,
            milestones_unlocked=list(session.unlocked_milestones),
            required_milestones=list(self.stage.standard_answer.required_milestones),
            agent_results=rows,
            pact_verdicts=pacts,
            trust_changes=all_trust_changes,
            finale_triggered=finale_triggered,
            finale_candidates=finale_candidates,
        )

        # Tamper-evident SHA-256 hash
        canonical = json.dumps(
            report.model_dump(mode="json", exclude={"integrity_hash", "generated_at"}),
            ensure_ascii=False,
            sort_keys=True,
        )
        report.integrity_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

        return report, updated_season, updated_rel
