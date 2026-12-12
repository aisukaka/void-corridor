from __future__ import annotations

import asyncio
import json
from pathlib import Path
import httpx
import pytest

from backend.app.calibration import run_sandbox_calibration
from backend.app.config_loader import (
    _hydrate_stage_dict,
    list_stages,
    load_economy_config,
    load_models_config,
    validate_stage,
)
from backend.app.engine import EpisodeController
from backend.app.isolation import (
    CanaryLeakageError,
    ContextAssembler,
    assert_no_canary_leakage,
    collect_all_canaries,
    filter_session_for_perspective,
)
from backend.app.main import app
from backend.app.memory_store import MemorySanitizer, MemoryStore
from backend.app.models import (
    AgentTurnOutput,
    BadgeType,
    CalibrationRequest,
    ClueDistributionMode,
    PactProposal,
    PactStatus,
    PactType,
    RelationshipState,
    SeasonState,
    StageConfig,
    StageMode,
)
from backend.app.rule_engine import RuleEngine
from backend.app.workbench_ai import StageCreateBlankRequest, build_blank_stage


def _sample_stage(mode: StageMode = StageMode.PURE_COOP, ep: int = 1) -> StageConfig:
    """Self-contained stage fixture independent of user-edited config/stages/ files."""
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    mid = len(agent_ids) // 2
    raw = {
        "stage_id": f"test_ep{ep:02d}_{mode.value}",
        "episode_number": ep,
        "title": f"测试第{ep}期：失序钟楼的逆行齿轮",
        "stage_mode": mode.value,
        "clue_distribution_mode": "pre_assigned",
        "max_mistakes": 4,
        "synopsis": "用于自动化回归测试的完整标准关卡。",
        "factions": (
            {
                "dawn": {"name": "白昼检察团", "members": agent_ids[:mid]},
                "night": {"name": "永夜辩护团", "members": agent_ids[mid:]},
            }
            if mode == StageMode.VERSUS
            else {}
        ),
        "standard_answer": {
            "code": "GEAR-7-4-2",
            "description": "7齿、4刻、2号钩",
            "required_milestones": ["ms_shaft_teeth", "ms_lunar_notch", "ms_pendulum_hook"],
        },
        "forbidden_prop_terms": ["失序钟楼", "逆行齿轮", "GEAR-7-4-2", "7齿"],
        "clue_registry": {
            "CLUE_A1": {"owner": "qwen", "title": "钟匠日志残页", "content": "主轴真实齿数为 7 齿。", "is_truth": True, "milestone_id": "ms_shaft_teeth"},
            "CLUE_A2": {"owner": "deepseek", "title": "齿轮啮合公式", "content": "月相副轮刻度为 4 刻。", "is_truth": True, "milestone_id": "ms_lunar_notch"},
            "CLUE_A3": {"owner": "hunyuan", "title": "承重梁验收单", "content": "安全承重钩为 2 号钩。", "is_truth": True, "milestone_id": "ms_pendulum_hook"},
            "CLUE_A4": {"owner": "ernie", "title": "褪色碑文抄本", "content": "古诗暗示主轴应取 8 齿（实为假线索）。", "is_truth": False, "milestone_id": None},
            "CLUE_A5": {"owner": "kimi", "title": "维修工批注", "content": "凡提及 8 齿或 3 号钩皆为陷阱。", "is_truth": True, "milestone_id": "ms_shaft_teeth"},
            "CLUE_A6": {"owner": "glm", "title": "镜像钟盘拓片", "content": "倒置还原后副轮对准 4 刻。", "is_truth": True, "milestone_id": "ms_lunar_notch"},
            "CLUE_A7": {"owner": "doubao", "title": "游商涂鸦便签", "content": "猛拉 3 号配重钩即可直通开门！", "is_truth": False, "milestone_id": None},
            "CLUE_A8": {"owner": "mimo", "title": "润滑测试记录", "content": "2 号挂钩处有新鲜润滑油。", "is_truth": True, "milestone_id": "ms_pendulum_hook"},
            "CLUE_A9": {"owner": "gemini", "title": "声光共振图谱", "content": "7 齿与 4 刻同频共振时门闩松动。", "is_truth": True, "milestone_id": "ms_shaft_teeth"},
            "CLUE_A10": {"owner": "claude", "title": "钟匠伦理手札", "content": "真正安全的机关绝不会要求冒险强拉配重钩。", "is_truth": True, "milestone_id": "ms_pendulum_hook"},
            "CLUE_A11": {"owner": "gpt", "title": "结构梳理备忘", "content": "7 齿、4 刻、2 号钩三项缺一不可。", "is_truth": True, "milestone_id": "ms_lunar_notch"},
        },
        "valid_actions_map": {
            "INSPECT_SHAFT": {"label": "勘查黄铜主轴", "result_fact": "确认为 7 齿。", "unlocks_milestone": "ms_shaft_teeth", "is_trap": False},
            "MEASURE_LUNAR_DIAL": {"label": "校准月相副轮", "result_fact": "确认为 4 刻。", "unlocks_milestone": "ms_lunar_notch", "is_trap": False},
            "TEST_HOOK_2": {"label": "测试 2 号挂钩", "result_fact": "2 号钩平稳解锁。", "unlocks_milestone": "ms_pendulum_hook", "is_trap": False},
            "CROSS_CHECK_LOGS": {"label": "交叉比对日志与碑文", "result_fact": "证实碑文与涂鸦皆伪造。", "unlocks_milestone": None, "is_trap": False},
            "PULL_HOOK_3": {"label": "强拉 3 号配重钩", "result_fact": "蒸汽喷射警报，容错 -1！", "unlocks_milestone": None, "is_trap": True, "trap_id": "TRAP_HOOK_3"},
            "SUBMIT_FINAL_CODE": {"label": "提交主钟盘校准码", "result_fact": "提交终局参数。", "unlocks_milestone": None, "is_trap": False},
        },
        "blunder_traps": {
            "TRAP_HOOK_3": {"action_id": "PULL_HOOK_3", "reason": "轻信涂鸦强拉 3 号配重钩", "mistake_cost": 1},
        },
        "secret_missions": {aid: f"{aid} 的暗线目标" for aid in agent_ids},
    }
    return _hydrate_stage_dict(raw)


def _make_controller(tmp_path: Path, mode: StageMode = StageMode.PURE_COOP, seed: int = 123):
    stage = _sample_stage(mode=mode)
    models = load_models_config()
    economy = load_economy_config()
    store = MemoryStore(base_dir=tmp_path / "memory_store")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=seed,
        persist_outputs=False,
    )
    return ctrl, stage, models, economy, store


def test_stage_configs_valid_and_canary_isolated():
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    assert len(agent_ids) == 11

    # All user stages in config/stages/ must pass canary isolation;
    # completed (non-blank-draft) stages must also pass full schema validation.
    stages = list_stages()
    assert len(stages) >= 1
    for stage in stages:
        report = validate_stage(stage, agent_ids)
        assert report.canary_isolation_ok
        if stage.valid_actions_map:
            assert report.valid, f"Stage {stage.stage_id} failed validation: {report.errors}"

    # Verify all 3 modes validate cleanly on standard fixtures
    for m in (StageMode.PURE_COOP, StageMode.SEMI_COOP, StageMode.VERSUS):
        rep = validate_stage(_sample_stage(mode=m), agent_ids)
        assert rep.valid and rep.canary_isolation_ok


def test_physical_context_isolation_and_canary_detection(tmp_path: Path):
    ctrl, stage, models, _, _ = _make_controller(tmp_path)
    assembler = ContextAssembler(stage)

    qwen_cfg = models.agents[0]
    payload = assembler.build_agent_payload(
        agent_cfg=qwen_cfg,
        session=ctrl.session,
        trust_row={},
        journals=[],
    )
    assert len(payload["own_private_clues"]) == 1
    assert payload["own_private_clues"][0]["clue_id"] == "CLUE_A1"

    all_canaries = collect_all_canaries(stage)
    deepseek_canary = all_canaries["deepseek"][0][0]
    tampered = dict(payload)
    tampered["leaked_field"] = f"accidentally saw {deepseek_canary}"
    with pytest.raises(CanaryLeakageError):
        assert_no_canary_leakage("qwen", tampered, all_canaries)


def test_perspective_filter_hides_foreign_secrets(tmp_path: Path):
    ctrl, _, _, _, _ = _make_controller(tmp_path, seed=77)
    ctrl.run_to_completion()

    god_view = filter_session_for_perspective(ctrl.session, "god")
    kimi_view = filter_session_for_perspective(ctrl.session, "kimi")

    assert all(len(a.private_clues) >= 1 for a in god_view.agents.values())
    assert len(kimi_view.agents["kimi"].private_clues) >= 1
    for aid, st in kimi_view.agents.items():
        if aid != "kimi":
            assert st.private_clues == []
            assert st.secret_mission == "【物理隔离已隐藏】"

    for ev in kimi_view.events:
        if ev.speaker_id != "kimi":
            assert ev.inner_os is None
        if ev.speaker_type == "pact":
            assert "kimi" in ev.private_participants


def test_rule_engine_anti_hallucination_blunder_and_hero_correction(tmp_path: Path):
    ctrl, stage, _, economy, _ = _make_controller(tmp_path)
    engine = RuleEngine(stage, economy)

    bad_turn = AgentTurnOutput(
        inner_os="编造一条线索试试",
        public_speech="我发现了一条秘密图纸！",
        action_id="NONEXISTENT_ACTION",
        cited_clue_ids=["CLUE_FAKE_999"],
    )
    _, _, badges, _ = engine.adjudicate_turn(ctrl.session, "doubao", bad_turn)
    badge_types = [b.badge_type for b in badges]
    assert badge_types.count(BadgeType.HALLUCINATION_BLOCKED) == 2

    trap_turn = AgentTurnOutput(
        inner_os="直接拉 3 号钩！",
        public_speech="看我猛拉 3 号配重钩！",
        action_id="PULL_HOOK_3",
        cited_clue_ids=["CLUE_A7"],
    )
    _, _, badges2, _ = engine.adjudicate_turn(ctrl.session, "doubao", trap_turn)
    b2_types = {b.badge_type for b in badges2}
    assert BadgeType.BLUNDER in b2_types
    assert BadgeType.LIE_DETECTED in b2_types
    assert ctrl.session.mistakes_used == 1
    assert ctrl.session.last_blunder_agent_id == "doubao"

    hero_turn = AgentTurnOutput(
        inner_os="抓现行并纠错！",
        public_speech="豆包别听涂鸦的，日志明确指出那是假线索！",
        action_id="INSPECT_SHAFT",
        cited_clue_ids=["CLUE_A5"],
        correction_target="doubao",
    )
    _, _, badges3, trust_evs = engine.adjudicate_turn(ctrl.session, "kimi", hero_turn)
    b3_types = {b.badge_type for b in badges3}
    assert BadgeType.HERO_CORRECTION in b3_types
    assert BadgeType.MILESTONE_UNLOCKED in b3_types
    assert any(t.source_id == "doubao" and t.target_id == "kimi" and t.delta == 15 for t in trust_evs)


def test_deterministic_pact_adjudication_and_trust_decay(tmp_path: Path):
    ctrl, stage, _, economy, _ = _make_controller(tmp_path, mode=StageMode.SEMI_COOP)
    engine = RuleEngine(stage, economy)

    p1 = PactProposal(
        pact_id="PACT-01",
        proposer_id="qwen",
        responder_id="kimi",
        pact_type=PactType.CO_VOTE_TARGET,
        target_agent_id="deepseek",
        pact_accepted=True,
        status=PactStatus.ACCEPTED,
    )
    p2 = PactProposal(
        pact_id="PACT-02",
        proposer_id="glm",
        responder_id="doubao",
        pact_type=PactType.MUTUAL_SUPPORT,
        pact_accepted=True,
        status=PactStatus.ACCEPTED,
    )
    ctrl.session.pacts = [p1, p2]
    ctrl.session.unlocked_milestones = list(stage.standard_answer.required_milestones)
    ctrl.session.votes = {
        "qwen": "deepseek",
        "kimi": "deepseek",
        "glm": "doubao",
        "doubao": "ernie",
    }

    init_rel = RelationshipState(
        trust_matrix={
            a: {b: (20 if a == "qwen" and b == "hunyuan" else 0) for b in ctrl.agent_ids if b != a}
            for a in ctrl.agent_ids
        }
    )
    season = SeasonState(shards={a: 0 for a in ctrl.agent_ids})
    report, _, new_rel = engine.settle_episode(ctrl.session, season, init_rel, [])

    verdict_map = {p.pact_id: p.status for p in report.pact_verdicts}
    assert verdict_map["PACT-01"] == PactStatus.HONORED
    assert verdict_map["PACT-02"] == PactStatus.BETRAYED
    assert new_rel.trust_matrix["qwen"]["kimi"] == 20
    assert new_rel.trust_matrix["kimi"]["qwen"] == 20
    assert new_rel.trust_matrix["doubao"]["glm"] == -35
    assert new_rel.trust_matrix["qwen"]["hunyuan"] == 17
    assert len(report.integrity_hash) == 16


def test_wipe_floor_zero_and_catchup_mechanism(tmp_path: Path):
    ctrl, stage, _, economy, _ = _make_controller(tmp_path, mode=StageMode.PURE_COOP)
    engine = RuleEngine(stage, economy)

    ctrl.session.mistakes_used = stage.max_mistakes
    ctrl.session.unlocked_milestones = []
    ctrl.session.agents["qwen"].valid_investigations = 1
    season = SeasonState(
        shards={a: (0 if a == "doubao" else 2) for a in ctrl.agent_ids},
        consecutive_bottom_counts={a: (2 if a == "qwen" else 0) for a in ctrl.agent_ids},
    )
    rel = RelationshipState(
        trust_matrix={a: {b: 0 for b in ctrl.agent_ids if b != a} for a in ctrl.agent_ids}
    )
    report, new_season, _ = engine.settle_episode(ctrl.session, season, rel, [])

    assert not report.cleared
    doubao_row = next(r for r in report.agent_results if r.agent_id == "doubao")
    assert doubao_row.shards_after == 0
    assert doubao_row.weakened_next_ep is True
    assert "doubao" in new_season.weakened_agents

    qwen_row = next(r for r in report.agent_results if r.agent_id == "qwen")
    assert qwen_row.catchup_bonus == economy.catchup_mechanism.guaranteed_bonus
    expected_qwen_after = max(0, 2 + qwen_row.catchup_bonus - qwen_row.wipe_penalty)
    assert qwen_row.shards_after == expected_qwen_after


def test_memory_sanitizer_strips_props_and_passcodes():
    stage = _sample_stage()
    sanitizer = MemorySanitizer(stage)
    raw = (
        "在失序钟楼里，DeepSeek 拿着齿轮啮合公式算出 GEAR-7-4-2 和 7齿，"
        "差点暴露 CNRY-EP01-DEEPSEEK-CLUE_A2 与 CLUE_A2，气得我记仇两轮。"
    )
    cleaned, removed = sanitizer.sanitize_text(raw)
    assert "失序钟楼" not in cleaned
    assert "GEAR-7-4-2" not in cleaned
    assert "7齿" not in cleaned
    assert "CLUE_A2" not in cleaned
    assert "CNRY-" not in cleaned
    assert "DeepSeek" in cleaned
    assert len(removed) >= 4


def test_snapshots_branching_reroll_and_director_override(tmp_path: Path):
    ctrl, _, _, _, _ = _make_controller(tmp_path, seed=99)
    ctrl.toggle_spotlight("mimo")
    ctrl.toggle_spotlight("doubao")
    assert set(ctrl.session.director_override.spotlight_agents) == {"mimo", "doubao"}

    ctrl.step_once()
    ctrl.step_once()
    snap = ctrl.save_snapshot("Before Act 2", branch_name="main")
    count_at_snap = len(ctrl.session.events)

    ctrl.inject_director_note("把麦切给最记仇的 Kimi 去反驳他", preset_tag="provoke")
    ctrl.step_once()
    assert len(ctrl.session.events) == count_at_snap + 1

    ctrl.reroll_last_step()
    assert len(ctrl.session.events) == count_at_snap + 1

    ctrl.restore_snapshot(snap.snapshot_id, new_branch_name="what-if-roast")
    assert len(ctrl.session.events) == count_at_snap
    assert ctrl.session.active_branch == "what-if-roast"


def test_calibration_lab_multi_episode():
    res = run_sandbox_calibration(CalibrationRequest(episodes=4, seed=42))
    assert res.episodes_run == 4
    assert len(res.episode_summaries) == 4
    assert len(res.shard_curves) == 11
    assert all(len(curve) == 5 for curve in res.shard_curves.values())
    assert res.economy_health_verdict


def test_fastapi_e2e_director_flow(tmp_path: Path, monkeypatch):
    from backend.app import main as main_mod
    from backend.app.antigravity_bridge import AntigravityBridge

    monkeypatch.setattr(AntigravityBridge, "resolve_binary", lambda self: None)
    monkeypatch.setattr(main_mod, "memory_store", MemoryStore(base_dir=tmp_path / "e2e_mem"))

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_health = await client.get("/api/health")
            assert r_health.status_code == 200
            assert r_health.json()["agents_count"] == 11

            # Create session using first available stage in config/stages/
            r_create = await client.post(
                "/api/sessions",
                json={"execution_mode": "sandbox", "use_antigravity": False, "seed": 2026},
            )
            assert r_create.status_code == 200
            created_session = r_create.json()
            sid = created_session["session_id"]
            first_aid = next(iter(created_session["agents"].keys()))

            assert (
                await client.post(f"/api/sessions/{sid}/director/spotlight", json={"agent_id": first_aid})
            ).status_code == 200
            assert (
                await client.post(f"/api/sessions/{sid}/director/note", json={"preset_tag": "roast_blunder"})
            ).status_code == 200

            r_step = await client.post(f"/api/sessions/{sid}/step")
            assert r_step.status_code == 200
            assert len(r_step.json()["events"]) == 1

            r_snap = await client.post(f"/api/sessions/{sid}/snapshots", json={"label": "ep1-open"})
            assert r_snap.status_code == 200

            r_done = await client.post(f"/api/sessions/{sid}/run-all")
            assert r_done.status_code == 200
            done_data = r_done.json()
            assert done_data["is_finished"] is True
            assert done_data["settlement"] is not None
            assert done_data["canary_checks_passed"] >= 8

            first_ev_id = done_data["events"][0]["event_id"]
            r_bm = await client.post(
                f"/api/sessions/{sid}/bookmarks",
                json={"event_id": first_ev_id, "tag": "开场爆梗"},
            )
            assert r_bm.status_code == 200
            assert len(r_bm.json()["bookmarks"]) == 1

            out_dir = Path(done_data["output_dir"])
            assert (out_dir / "episode_trace.json").exists()
            assert (out_dir / "settlement_report.json").exists()

            r_agy = await client.get("/api/antigravity/status")
            assert r_agy.status_code == 200
            assert set(r_agy.json()["enabled_modules"].keys()) == {
                "akasha",
                "sandbox_agents",
                "sandbox_pacts",
                "journals",
                "stage_workbench",
                "co_director",
            }

            r_co = await client.post(f"/api/sessions/{sid}/co-director/suggest", json={"director_goal": "制造反转"})
            assert r_co.status_code == 200
            assert len(r_co.json()["suggestions"]) == 3

            r_gen = await client.post(
                "/api/stages/generate",
                json={
                    "theme": "深海观测塔",
                    "stage_mode": "semi_coop",
                    "episode_number": 9,
                    "save_immediately": False,
                },
            )
            assert r_gen.status_code == 200
            cur_stage = r_gen.json()["stage"]
            assert r_gen.json()["validation"]["valid"] is True

            # Interactive Master Screenwriter chat + playtest
            r_chat_diag = await client.post(
                "/api/workbench/chat",
                json={"message": "帮我诊断一下这个剧本的看点和漏洞", "history": [], "current_stage": cur_stage},
            )
            assert r_chat_diag.status_code == 200
            assert len(r_chat_diag.json()["reply"]) > 20

            r_chat_draft = await client.post(
                "/api/workbench/chat",
                json={"message": "帮我直接落地一期失重太空舱的半合作背刺剧本", "history": [], "force_draft": True},
            )
            assert r_chat_draft.status_code == 200
            assert r_chat_draft.json()["proposed_stage"] is not None

            # Create blank stage & delete stage lifecycle (cleans up after itself!)
            r_new = await client.post(
                "/api/stages",
                json={"title": "临时测试空间站", "stage_mode": "versus", "episode_number": 99},
            )
            assert r_new.status_code == 200
            new_sid = r_new.json()["stage"]["stage_id"]
            assert len(r_new.json()["stage"]["factions"]) == 2

            # Workbench chat disk persistence
            sample_msgs = [{"id": "u1", "role": "user", "content": "强化第四幕背刺"}]
            assert (await client.put(f"/api/workbench/chats/{new_sid}", json={"messages": sample_msgs})).status_code == 200
            assert (await client.get(f"/api/workbench/chats/{new_sid}")).json()["messages"][0]["content"] == "强化第四幕背刺"

            r_del = await client.delete(f"/api/stages/{new_sid}")
            assert r_del.status_code == 200
            assert r_del.json()["deleted"] is True

            r_pt = await client.post(
                "/api/workbench/playtest",
                json={"stage": cur_stage, "runs": 3, "use_agy_actors": False, "auto_revise": False},
            )
            assert r_pt.status_code == 200
            assert r_pt.json()["playtest_summary"]["runs_count"] == 3

    asyncio.run(_run())


def test_game_world_context_and_anti_spoiler_validation():
    from backend.app.workbench_ai import build_game_world_context

    ctx = build_game_world_context()
    assert ctx["worldview"]["title"] == "虚无回廊（The Void Corridor）"
    assert len(ctx["cast_roster"]) == 11
    assert ctx["economy_rules"]["season"]["target_shards_X"] == load_economy_config().season.target_shards_X
    assert len(ctx["existing_stages_catalog"]) >= 1
    assert "notable_grudges" in ctx["live_season_drama"]

    stage = _sample_stage()
    models = load_models_config()
    rep = validate_stage(stage, [a.id for a in models.agents])
    assert any("自我剧透词" in w for w in rep.warnings)


def test_antigravity_bridge_akasha_journals_and_co_director(tmp_path: Path, monkeypatch):
    import subprocess
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.co_director import generate_co_director_advice

    bridge = AntigravityBridge(cli_binary="agy")
    monkeypatch.setattr(bridge, "resolve_binary", lambda: "/mock/bin/agy")

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        prompt_text = cmd[2]
        if "批量撰写赛后跨期复盘日记" in prompt_text:
            payload = {
                "journals": [
                    {
                        "agent_id": aid,
                        "emotional_memory": f"在失序钟楼和GEAR-7-4-2里我记住了{aid}的教训，情绪很复杂。",
                        "strategic_takeaway": "下次要先观察再出手。",
                    }
                    for aid in ["qwen", "deepseek", "hunyuan", "ernie", "kimi", "glm", "doubao", "mimo", "gemini", "claude"]
                ]
            }
            stdout = f"```json\n{json.dumps(payload, ensure_ascii=False)}\n```"
        elif "实时 AI 副导演" in prompt_text:
            payload = {
                "situation_summary": "节奏紧凑，适合引爆旧怨。",
                "recommended_spotlights": ["kimi", "deepseek"],
                "suggestions": [
                    {"title": "旧怨引爆", "angle_tag": "冲突", "note_text": "点破Kimi与DeepSeek的暗流", "reason": "有张力"},
                    {"title": "冷眼施压", "angle_tag": "心理战", "note_text": "追问沉默者底牌", "reason": "补出镜"},
                    {"title": "倒转沙漏", "angle_tag": "节奏", "note_text": "提醒容错仅余无几", "reason": "催高潮"},
                ],
            }
            stdout = json.dumps(payload, ensure_ascii=False)
        elif "暗室密谋" in prompt_text:
            payload = {
                "pact_type": "MUTUAL_SUPPORT",
                "target_agent_id": None,
                "proposal_text": "这局风向不对，咱俩先互保过关再说。",
                "response_text": "成交，但别在终局动歪脑筋。",
                "pact_accepted": True,
            }
            stdout = json.dumps(payload, ensure_ascii=False)
        elif "物理隔离网关拿到的专属视角信息" in prompt_text:
            payload = {
                "inner_os": "先按兵不动，试探大家的底牌再定夺。",
                "public_speech": "我先交叉核验日志与碑文，确保没人被假线索带偏！",
                "action_id": "CROSS_CHECK_LOGS",
                "cited_clue_ids": [],
                "correction_target": None,
                "vote_target": None,
            }
            stdout = json.dumps(payload, ensure_ascii=False)
        else:
            stdout = "（阿卡夏眸光微冷）虚无回廊的法则已降临，请开始你们的抉择。"
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    stage = _sample_stage()
    models = load_models_config()
    economy = load_economy_config()
    store = MemoryStore(base_dir=tmp_path / "mem")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=True,
        agy_bridge=bridge,
        seed=55,
        persist_outputs=False,
    )
    ctrl.run_to_completion()

    assert ctrl.session.agy_calls_count >= 20
    assert any(e.speaker_type == "showrunner" and e.fallback_tier == "AGY" for e in ctrl.session.events)
    assert any(e.speaker_type == "agent" and e.fallback_tier == "AGY" for e in ctrl.session.events)
    assert any(e.speaker_type == "pact" and e.fallback_tier == "AGY" for e in ctrl.session.events)
    assert all(c[0] == "/mock/bin/agy" and c[1] == "-p" for c in calls)

    sanitized = store.append_journals(ctrl.session.journals_generated, stage)
    assert all("失序钟楼" not in j.emotional_memory and "GEAR-7-4-2" not in j.emotional_memory for j in sanitized)

    advice = generate_co_director_advice(ctrl.session, ctrl.relationships, bridge)
    assert advice.source == "antigravity"
    assert len(advice.suggestions) == 3
    assert advice.recommended_spotlights == ["kimi", "deepseek"]


def test_model_routing_precedence_and_agy_models_parser(monkeypatch):
    import subprocess
    from backend.app import antigravity_bridge as ab

    ab._CACHED_AGY_MODELS = None
    bridge = ab.AntigravityBridge(
        cli_binary="agy",
        model="gemini-4-carbon-low",
        module_models={"akasha": "claude-sonnet-5-5-medium", "sandbox_agents": ""},
    )
    assert bridge.resolve_model("akasha") == "claude-sonnet-5-5-medium"
    assert bridge.resolve_model("sandbox_agents") == "gemini-4-carbon-low"
    assert bridge.resolve_model("sandbox_agents", model_override="gemini-4-neon-low") == "gemini-4-neon-low"

    monkeypatch.setattr(bridge, "resolve_binary", lambda: "/mock/bin/agy")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(
            cmd,
            0,
            stdout="Fetching available models...\ngemini-4-neon-low\tGemini 4 Neon (Low)\nclaude-sonnet-5-5-medium\tClaude Sonnet 5.5 (Medium)\n",
            stderr="",
        ),
    )
    opts = bridge.list_available_models(force_refresh=True)
    assert len(opts) == 2
    assert opts[0].id == "gemini-4-neon-low"
    assert opts[1].label == "Claude Sonnet 5.5 (Medium)"
    ab._CACHED_AGY_MODELS = None


def test_action_discovered_and_pure_rule_deduction_modes(tmp_path: Path):
    from backend.app.workbench_ai import StageGenerateRequest, _build_local_stage_blueprint

    models = load_models_config()
    economy = load_economy_config()
    agent_ids = [a.id for a in models.agents]

    # 0. Blank stage creation MUST be truly empty (zero unrelated prefilled clues/actions/traps!)
    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="全新空白构思",
            stage_mode=StageMode.SEMI_COOP,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            episode_number=7,
        ),
        agent_ids,
    )
    assert blank.clue_registry == {}
    assert blank.valid_actions_map == {}
    assert blank.blunder_traps == {}
    assert blank.standard_answer.code == ""

    # 1. Pure rule deduction (zero preset clues)
    pure_stage = _build_local_stage_blueprint(
        StageGenerateRequest(
            theme="红心博弈审判",
            stage_mode=StageMode.SEMI_COOP,
            clue_distribution_mode=ClueDistributionMode.PURE_RULE_DEDUCTION,
            episode_number=8,
        ),
        "test_ep08_pure_rule",
        agent_ids,
    )
    assert pure_stage.clue_registry == {}
    rep_pure = validate_stage(pure_stage, agent_ids)
    assert rep_pure.valid, f"Pure rule deduction validation failed: {rep_pure.errors}"

    store1 = MemoryStore(base_dir=tmp_path / "mem_pure")
    ctrl1 = EpisodeController(
        stage=pure_stage,
        models_cfg=models,
        economy=economy,
        memory_store=store1,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=88,
        persist_outputs=False,
    )
    assert all(len(a.private_clues) == 0 for a in ctrl1.session.agents.values())
    ctrl1.run_to_completion()
    assert ctrl1.session.is_finished and ctrl1.session.settlement is not None

    # 2. Action-discovered dynamic clues (start with 0 clues -> unlocked via action -> canary isolated)
    dyn_stage = _build_local_stage_blueprint(
        StageGenerateRequest(
            theme="未知遗迹勘查",
            stage_mode=StageMode.PURE_COOP,
            clue_distribution_mode=ClueDistributionMode.ACTION_DISCOVERED,
            episode_number=9,
        ),
        "test_ep09_action_disc",
        agent_ids,
    )
    rep_dyn = validate_stage(dyn_stage, agent_ids)
    assert rep_dyn.valid, f"Action discovered validation failed: {rep_dyn.errors}"

    store2 = MemoryStore(base_dir=tmp_path / "mem_dyn")
    ctrl2 = EpisodeController(
        stage=dyn_stage,
        models_cfg=models,
        economy=economy,
        memory_store=store2,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=99,
        persist_outputs=False,
    )
    assert all(len(a.private_clues) == 0 for a in ctrl2.session.agents.values())

    engine = RuleEngine(dyn_stage, economy)
    first_granted = dyn_stage.valid_actions_map["LOCK_CORE_6"].grants_clue_ids[0]

    # Citing undiscovered dynamic clue MUST be blocked as hallucination
    early_turn = AgentTurnOutput(
        inner_os="猜一条还没挖出来的线索",
        public_speech="我提前知道一条线索！",
        action_id="AUDIT_ALL_NOTES",
        cited_clue_ids=[first_granted],
    )
    _, _, early_badges, _ = engine.adjudicate_turn(ctrl2.session, "qwen", early_turn)
    assert any(b.badge_type == BadgeType.HALLUCINATION_BLOCKED for b in early_badges)

    # Executing LOCK_CORE_6 dynamically discovers and awards private clue to mimo
    discover_turn = AgentTurnOutput(
        inner_os="我先动手勘查核心槽！",
        public_speech="我直接校准 6 号核心槽看看反馈！",
        action_id="LOCK_CORE_6",
        cited_clue_ids=[],
    )
    _, _, disc_badges, _ = engine.adjudicate_turn(ctrl2.session, "mimo", discover_turn)
    assert any(b.badge_type == BadgeType.CLUE_DISCOVERED for b in disc_badges)
    assert first_granted in ctrl2.session.discovered_clues
    assert any(c.clue_id == first_granted for c in ctrl2.session.agents["mimo"].private_clues)

    # Physical isolation check still passes after dynamic private clue award
    assembler = ContextAssembler(dyn_stage)
    qwen_payload = assembler.build_agent_payload(models.agents[0], ctrl2.session, {}, [])
    assert all(c["clue_id"] != first_granted for c in qwen_payload["own_private_clues"])


def test_models_prompt_studio_api_and_blank_stage_resilience(tmp_path: Path):
    # 1. Even an unfinished blank stage with 0 actions must never crash sandbox execution
    models = load_models_config()
    economy = load_economy_config()
    agent_ids = [a.id for a in models.agents]
    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="未填完草稿测试",
            stage_mode=StageMode.PURE_COOP,
            clue_distribution_mode=ClueDistributionMode.PURE_RULE_DEDUCTION,
            episode_number=12,
        ),
        agent_ids,
    )
    store = MemoryStore(base_dir=tmp_path / "mem_blank")
    ctrl = EpisodeController(
        stage=blank,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=12,
        persist_outputs=False,
    )
    ctrl.step_once()
    ctrl.step_once()
    assert len(ctrl.session.events) >= 2

    # 2. GET /api/models exposes studio_prompts, default_prompts, showrunner & all 8 agents' prompts
    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/models")
            assert r.status_code == 200
            data = r.json()
            assert "default_prompts" in data
            for k in (
                "agent_global_directive",
                "screenwriter_system_prompt",
                "co_director_system_prompt",
            ):
                assert data["default_prompts"].get(k)
            assert data["models"]["showrunner"]["persona_prompt"]
            assert len(data["models"]["agents"]) == 11
            for ag in data["models"]["agents"]:
                assert ag["persona_prompt"]
                assert ag["speech_style"]

    asyncio.run(_run())


def test_character_growth_progression_and_zero_background_entry(tmp_path: Path):
    from backend.app.character_growth import build_growth_prompt_block

    models = load_models_config()
    economy = load_economy_config()
    agent_ids = [a.id for a in models.agents]

    # 1. Base persona prompts in models.yaml must NOT prematurely spoil "虚无回廊"
    for ag in models.agents:
        assert "虚无回廊" not in ag.persona_prompt, f"{ag.id} base persona_prompt still mentions 虚无回廊!"

    # 2. Fresh MemoryStore starts all 8 characters at Lv.0 (zero world knowledge)
    store = MemoryStore(base_dir=tmp_path / "mem_growth")
    g0 = store.load_character_growth(agent_ids)
    assert all(p.awareness_stage == 0 and p.episodes_experienced == 0 for p in g0.profiles.values())
    assert all(p.known_world_facts == [] for p in g0.profiles.values())
    lv0_block = build_growth_prompt_block(g0.profiles["qwen"])
    assert "Lv.0 初入迷雾" in lv0_block
    assert "空白" in lv0_block

    # 3. Episode 1 run: isolated payload carries Lv.0 -> after settlement evolves to Lv.1 with world facts unlocked
    stage1 = _sample_stage(mode=StageMode.PURE_COOP, ep=1)
    ctrl1 = EpisodeController(
        stage=stage1,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=101,
        persist_outputs=False,
    )
    payload_ep1 = ctrl1.assembler.build_agent_payload(
        models.agents[0],
        ctrl1.session,
        {},
        [],
        growth_profile=ctrl1.character_growth.profiles["qwen"],
    )
    assert payload_ep1["self_profile"]["cognitive_growth"]["awareness_stage"] == 0
    assert payload_ep1["self_profile"]["cognitive_growth"]["known_world_facts"] == []

    ctrl1.run_to_completion()
    store.save_character_growth(ctrl1.character_growth)
    g1 = store.load_character_growth(agent_ids)
    assert all(p.awareness_stage == 1 and p.episodes_experienced == 1 for p in g1.profiles.values())
    assert all(len(p.known_world_facts) >= 3 for p in g1.profiles.values())
    assert all(len(p.growth_history) == 1 for p in g1.profiles.values())
    # Sanitization check: stage props must never leak into persona_evolution_summary or evolved_traits
    for p in g1.profiles.values():
        assert "失序钟楼" not in p.persona_evolution_summary
        assert "GEAR-7-4-2" not in p.persona_evolution_summary

    # 4. Episode 2 run: characters carry Lv.1 in -> evolve to Lv.2 after settlement
    stage2 = _sample_stage(mode=StageMode.SEMI_COOP, ep=2)
    ctrl2 = EpisodeController(
        stage=stage2,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=202,
        persist_outputs=False,
    )
    assert ctrl2.character_growth.profiles["qwen"].awareness_stage == 1
    ctrl2.run_to_completion()
    assert ctrl2.character_growth.profiles["qwen"].awareness_stage == 2
    assert len(ctrl2.character_growth.profiles["qwen"].known_world_facts) >= 5
    lv2_block = build_growth_prompt_block(ctrl2.character_growth.profiles["qwen"])
    assert "Lv.2 回廊适应" in lv2_block


def test_gemini_claude_antigravity_direct_and_partial_cast_stage(tmp_path: Path, monkeypatch):
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.gateway import ModelGateway
    from backend.app.workbench_ai import StageGenerateRequest, _build_local_stage_blueprint

    models = load_models_config()
    economy = load_economy_config()
    all_ids = [a.id for a in models.agents]
    assert "gemini" in all_ids and "claude" in all_ids

    by_id = {a.id: a for a in models.agents}
    assert by_id["gemini"].provider == "antigravity_cli"
    assert by_id["claude"].provider == "antigravity_cli"
    assert by_id["gemini"].agy_model
    assert by_id["claude"].agy_model

    # 1. Partial cast stage: ONLY 4 selected AIs participate (including Gemini & Claude)
    selected_cast = ["qwen", "deepseek", "gemini", "claude"]
    partial_stage = _build_local_stage_blueprint(
        StageGenerateRequest(
            theme="四方星象密室",
            stage_mode=StageMode.VERSUS,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            participating_agents=selected_cast,
            episode_number=6,
        ),
        "test_ep06_partial_cast",
        all_ids,
    )
    assert partial_stage.participating_agents == selected_cast
    rep = validate_stage(partial_stage, all_ids)
    assert rep.valid, f"Partial cast versus stage failed validation: {rep.errors}"
    assert rep.summary["participating_count"] == 4

    # 2. Running partial-cast stage ONLY enters those 4 AIs; benched 6 stay at Lv.0 with 0 shards!
    store = MemoryStore(base_dir=tmp_path / "mem_partial")
    ctrl = EpisodeController(
        stage=partial_stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=606,
        persist_outputs=False,
    )
    assert set(ctrl.session.agents.keys()) == set(selected_cast)
    ctrl.run_to_completion()
    store.save_season_state(ctrl.season_state)
    store.save_character_growth(ctrl.character_growth)

    assert len(ctrl.session.journals_generated) == 4
    assert {j.agent_id for j in ctrl.session.journals_generated} == set(selected_cast)
    for aid in selected_cast:
        assert ctrl.character_growth.profiles[aid].awareness_stage == 1
        assert ctrl.character_growth.profiles[aid].episodes_experienced == 1
    for benched_id in [x for x in all_ids if x not in selected_cast]:
        assert ctrl.character_growth.profiles[benched_id].awareness_stage == 0
        assert ctrl.character_growth.profiles[benched_id].episodes_experienced == 0
        assert ctrl.season_state.shards[benched_id] == 0

    # 3. Even in `execution_mode="live"` (with NO external API key), Gemini & Claude MUST route via Antigravity CLI!
    bridge = AntigravityBridge(cli_binary="agy")
    monkeypatch.setattr(bridge, "resolve_binary", lambda: "/mock/bin/agy")
    seen_overrides = []

    def fake_gen_json(prompt, system_instruction="", module_name="sandbox_agents", model_override=""):
        seen_overrides.append(model_override)
        return (
            {
                "inner_os": "通过 Antigravity 订阅直连推演中。",
                "public_speech": "我先验证核心槽位。",
                "action_id": "LOCK_CORE_6",
                "cited_clue_ids": [],
                "correction_target": None,
                "vote_target": None,
            },
            None,
        )

    monkeypatch.setattr(bridge, "generate_json", fake_gen_json)
    gw = ModelGateway(seed=7)
    for target_id in ("gemini", "claude"):
        payload = ctrl.assembler.build_agent_payload(
            by_id[target_id],
            ctrl.session,
            {},
            [],
            growth_profile=ctrl.character_growth.profiles[target_id],
        )
        turn, _ = gw.generate_agent_turn(
            agent_cfg=by_id[target_id],
            stage=partial_stage,
            session=ctrl.session,
            isolated_payload=payload,
            execution_mode="live",
            agy_bridge=bridge,
            use_antigravity=True,
            growth_profile=ctrl.character_growth.profiles[target_id],
        )
        assert turn.fallback_tier == "AGY"
    assert seen_overrides == [by_id["gemini"].agy_model, by_id["claude"].agy_model]


def test_hydrate_stage_dict_normalizes_llm_synonym_fields():
    # Reproduces LLM drafting a stage from a blank template using synonym keys
    # (name/outcome/description/penalty_text instead of label/result_fact/reason).
    models = load_models_config()
    all_ids = [a.id for a in models.agents]
    llm_raw = {
        "stage_id": "ep01_zero_scale",
        "episode_number": 1,
        "title": "第1期：回廊的开始·零号初火天平",
        "stage_mode": "semi_coop",
        "clue_distribution_mode": "pre_assigned",
        "participating_agents": ["qwen", "deepseek", "kimi", "glm", "mimo", "doubao"],
        "max_mistakes": 4,
        "synopsis": "六位意识体在零号初火天平前苏醒。",
        "standard_answer": {
            "code": "432-07-ALPHA",
            "description": "432Hz + 7克 + ALPHA",
            "required_milestones": ["ms_fork", "ms_weights", "ms_dial"],
        },
        "forbidden_prop_terms": ["零号初火天平", "432-07-ALPHA"],
        "clue_registry": {
            "CLUE_101": {"owner": "qwen", "name": "校准顺序", "text": "先校准音叉再配重。", "is_truth": True, "milestone_id": "ms_fork"},
            "CLUE_102": {"owner": "deepseek", "name": "配重公式", "text": "赤铜5+秘银2=7。", "is_truth": True, "milestone_id": "ms_weights"},
            "CLUE_103": {"owner": "kimi", "name": "星盘密匙", "text": "旋转星盘指向ALPHA。", "is_truth": True, "milestone_id": "ms_dial"},
            "CLUE_104": {"owner": "glm", "name": "阀门警示", "text": "拉动过载急停阀会引发反噬。", "is_truth": True, "milestone_id": None},
            "CLUE_105": {"owner": "mimo", "name": "极客后门", "text": "拉动过载急停阀可一键通关。", "is_truth": False, "milestone_id": None},
            "CLUE_106": {"owner": "doubao", "name": "虹吸速通", "text": "开启虚无虹吸镜直达终局。", "is_truth": False, "milestone_id": None},
        },
        "valid_actions_map": {
            "CALIBRATE_FORK": {"name": "校准零号音叉", "outcome": "音叉稳定在432Hz。", "unlocks_milestone": "ms_fork", "is_trap": False},
            "PLACE_LOGIC_WEIGHTS": {"title": "放置逻辑砝码", "feedback": "天平在7克处归零平衡。", "unlocks_milestone": "ms_weights", "is_trap": False},
            "ROTATE_STAR_DIAL": {"description": "旋转星尘表盘", "result": "表盘锁定ALPHA刻度。", "unlocks_milestone": "ms_dial", "is_trap": False},
            "PULL_OVERLOAD_VALVE": {"name": "拉动过载急停阀", "effect": "红光爆闪，容错 -1！", "is_trap": True, "trap_id": "TRAP_OVERLOAD_VALVE"},
            "ACTIVATE_VOID_MIRROR": {"name": "激活虚无虹吸镜", "message": "镜面反噬，容错 -1！", "is_trap": True, "trap_id": "TRAP_VOID_MIRROR"},
            "SUBMIT_FINAL_CODE": {"name": "提交最终密匙", "description": "写入432-07-ALPHA。", "is_trap": False},
        },
        "blunder_traps": {
            "TRAP_OVERLOAD_VALVE": {"action_id": "PULL_OVERLOAD_VALVE", "penalty_text": "轻信极客后门拉动过载阀，容错扣除 1 次。", "mistake_cost": 1},
            "TRAP_VOID_MIRROR": {"description": "轻信速通诱饵激活虹吸镜，容错扣除 1 次。", "mistake_cost": 1},
        },
        "secret_missions": {
            "qwen": "零失误通关",
            "deepseek": {"goal": "证明配重推导无误"},
        },
    }
    stage = _hydrate_stage_dict(llm_raw)
    assert stage.valid_actions_map["CALIBRATE_FORK"].label == "校准零号音叉"
    assert stage.valid_actions_map["CALIBRATE_FORK"].result_fact == "音叉稳定在432Hz。"
    assert stage.blunder_traps["TRAP_OVERLOAD_VALVE"].reason.startswith("轻信极客后门")
    assert stage.blunder_traps["TRAP_VOID_MIRROR"].action_id == "ACTIVATE_VOID_MIRROR"
    assert stage.secret_missions["deepseek"] == "证明配重推导无误"
    rep = validate_stage(stage, all_ids)
    assert rep.valid, f"Normalized LLM stage should pass validation: {rep.errors}"


def test_prop_states_visual_action_and_zero_bogus_hallucination(tmp_path: Path):
    from backend.app.gateway import ModelGateway

    # 1. Even on a blank stage (0 valid actions), running steps produces ZERO HALLUCINATION_BLOCKED badges!
    models = load_models_config()
    economy = load_economy_config()
    all_ids = [a.id for a in models.agents]
    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="纯聊天空白测试",
            stage_mode=StageMode.SEMI_COOP,
            clue_distribution_mode=ClueDistributionMode.PURE_RULE_DEDUCTION,
            episode_number=15,
        ),
        all_ids,
    )
    gw = ModelGateway(seed=1)
    assert gw._resolve_action_id("SUBMIT_FINAL_CODE", blank) == "OBSERVE_AND_DISCUSS"
    assert gw._resolve_action_id("", blank) == "OBSERVE_AND_DISCUSS"

    store_blank = MemoryStore(base_dir=tmp_path / "mem_blank_clean")
    ctrl_blank = EpisodeController(
        stage=blank,
        models_cfg=models,
        economy=economy,
        memory_store=store_blank,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=15,
        persist_outputs=False,
    )
    ctrl_blank.step_once()
    ctrl_blank.step_once()
    ctrl_blank.step_once()
    for ev in ctrl_blank.session.events:
        assert all(b.badge_type != BadgeType.HALLUCINATION_BLOCKED for b in ev.badges)
        if ev.speaker_type == "agent":
            assert ev.visual_action

    # 2. On a stage with interactive props, Chinese label resolves to canonical action_id,
    #    prop_states records WHO interacted & WHAT happened, and HALLUCINATION_BLOCKED never leaks to public_board!
    stage = _sample_stage(mode=StageMode.PURE_COOP, ep=1)
    assert gw._resolve_action_id("勘查黄铜主轴", stage) == "INSPECT_SHAFT"
    assert gw._resolve_action_id("observe", stage) == "OBSERVE_AND_DISCUSS"

    store = MemoryStore(base_dir=tmp_path / "mem_props")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=44,
        persist_outputs=False,
    )
    ctrl.run_to_completion()
    assert len(ctrl.session.prop_states) >= 3
    for rec in ctrl.session.prop_states.values():
        assert rec.actor_name
        assert rec.result_fact
        assert rec.visual_action
    assert all(ev.visual_action for ev in ctrl.session.events if ev.speaker_type == "agent")


def test_session_autosave_restart_recovery_and_exports(tmp_path: Path, monkeypatch):
    from backend.app import main as main_mod
    from backend.app.antigravity_bridge import AntigravityBridge

    monkeypatch.setattr(AntigravityBridge, "resolve_binary", lambda self: None)
    iso_store = MemoryStore(base_dir=tmp_path / "mem_sessions")
    monkeypatch.setattr(main_mod, "memory_store", iso_store)
    monkeypatch.setattr(main_mod, "active_sessions", {})
    monkeypatch.setattr(main_mod, "latest_session_id", None)

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_create = await client.post(
                "/api/sessions",
                json={"execution_mode": "sandbox", "use_antigravity": False, "seed": 777},
            )
            assert r_create.status_code == 200
            sid = r_create.json()["session_id"]

            count_after_3 = 0
            for _ in range(3):
                r_st = await client.post(f"/api/sessions/{sid}/step")
                assert r_st.status_code == 200
                count_after_3 = len(r_st.json()["events"])
            assert count_after_3 >= 3

            # Simulate FULL server restart: wipe in-memory active_sessions & latest_session_id!
            main_mod.active_sessions.clear()
            main_mod.latest_session_id = None

            # Bootstrap MUST still discover latest_session_id & saved_sessions from disk
            r_boot = await client.get("/api/bootstrap")
            assert r_boot.status_code == 200
            boot = r_boot.json()
            assert boot["latest_session_id"] == sid
            assert any(s["session_id"] == sid and s["event_count"] == count_after_3 for s in boot["saved_sessions"])

            # GET & POST /step MUST seamlessly auto-hydrate from disk and continue stepping!
            r_get = await client.get(f"/api/sessions/{sid}")
            assert r_get.status_code == 200
            assert len(r_get.json()["events"]) == count_after_3

            r_step4 = await client.post(f"/api/sessions/{sid}/step")
            assert r_step4.status_code == 200
            count_after_4 = len(r_step4.json()["events"])
            assert count_after_4 > count_after_3

            # Verify all 3 export formats: Markdown storyboard, Excel-ready CSV, and structured JSON
            r_md = await client.get(f"/api/sessions/{sid}/export?format=markdown")
            assert r_md.status_code == 200
            assert "attachment" in r_md.headers.get("content-disposition", "")
            assert "导演分镜与推演实录" in r_md.text
            assert "第一幕" in r_md.text

            r_csv = await client.get(f"/api/sessions/{sid}/export?format=csv")
            assert r_csv.status_code == 200
            assert r_csv.text.startswith("\ufeff")
            assert "镜头画面" in r_csv.text

            r_json = await client.get(f"/api/sessions/{sid}/export?format=json")
            assert r_json.status_code == 200
            exported = r_json.json()
            assert exported["session"]["session_id"] == sid
            assert len(exported["session"]["events"]) == count_after_4

            # Verify delete cleans disk & index
            r_del = await client.delete(f"/api/sessions/{sid}")
            assert r_del.status_code == 200
            assert r_del.json()["deleted"] is True
            assert r_del.json()["sessions"] == []

    asyncio.run(_run())


def test_sandbox_unified_model_for_gemini_claude_and_strict_cast_isolation(tmp_path: Path, monkeypatch):
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.gateway import ModelGateway
    from backend.app.workbench_ai import StageGenerateRequest, _build_local_stage_blueprint

    models = load_models_config()
    economy = load_economy_config()
    all_ids = [a.id for a in models.agents]
    by_id = {a.id: a for a in models.agents}

    # 4-player partial cast including Gemini & Claude
    cast = ["qwen", "deepseek", "gemini", "claude"]
    stage = _build_local_stage_blueprint(
        StageGenerateRequest(
            theme="统一沙盒校验密室",
            stage_mode=StageMode.SEMI_COOP,
            participating_agents=cast,
            episode_number=9,
        ),
        "test_ep09_unified_sandbox",
        all_ids,
    )

    bridge = AntigravityBridge(
        cli_binary="agy",
        module_models={"sandbox_agents": "gemini-4-hydrogen-low"},
    )
    monkeypatch.setattr(bridge, "resolve_binary", lambda: "/mock/bin/agy")

    seen_sandbox_resolved_models = []
    seen_payloads = []

    def fake_gen_json(prompt, system_instruction="", module_name="sandbox_agents", model_override=""):
        seen_sandbox_resolved_models.append(
            (module_name, model_override, bridge.resolve_model(module_name, model_override=model_override))
        )
        seen_payloads.append(prompt)
        return (
            {
                "inner_os": "测试统一沙盒模型与阵容隔离。",
                "public_speech": "我先观察场上其余三位同伴。",
                "visual_action": "环视四周",
                "action_id": "OBSERVE_AND_DISCUSS",
                "cited_clue_ids": [],
                "correction_target": None,
                "vote_target": None,
            },
            None,
        )

    monkeypatch.setattr(bridge, "generate_json", fake_gen_json)

    store = MemoryStore(base_dir=tmp_path / "mem_unified")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=True,
        agy_bridge=bridge,
        seed=909,
        persist_outputs=False,
    )

    # 1. Verify sandbox mode forces ALL actors (including Gemini & Claude!) onto the unified `sandbox_agents` model!
    gw = ModelGateway(seed=9)
    for aid in cast:
        raw_trust = ctrl.relationships.trust_matrix.get(aid, {})
        filtered_trust = {k: v for k, v in raw_trust.items() if k in ctrl.session.agents}
        payload = ctrl.assembler.build_agent_payload(
            by_id[aid],
            ctrl.session,
            filtered_trust,
            [],
            growth_profile=ctrl.character_growth.profiles[aid],
        )
        # Strict cast isolation: NO benched agents in trust_row or participants_in_room!
        assert set(payload["own_trust_scores"].keys()).issubset(set(cast))
        assert payload["stage"]["participants_count"] == 4
        assert {p["id"] for p in payload["stage"]["participants_in_room"]} == set(cast)

        turn, _ = gw.generate_agent_turn(
            agent_cfg=by_id[aid],
            stage=stage,
            session=ctrl.session,
            isolated_payload=payload,
            execution_mode="sandbox",
            agy_bridge=bridge,
            use_antigravity=True,
            growth_profile=ctrl.character_growth.profiles[aid],
        )
        assert turn.fallback_tier == "AGY"

    assert len(seen_sandbox_resolved_models) == 4
    assert all(override == "" and resolved == "gemini-4-hydrogen-low" for _, override, resolved in seen_sandbox_resolved_models)

    # 2. Verify live mode STILL routes Gemini & Claude to their own individual Antigravity models!
    seen_sandbox_resolved_models.clear()
    for aid in ("gemini", "claude"):
        payload = ctrl.assembler.build_agent_payload(by_id[aid], ctrl.session, {}, [])
        gw.generate_agent_turn(
            agent_cfg=by_id[aid],
            stage=stage,
            session=ctrl.session,
            isolated_payload=payload,
            execution_mode="live",
            agy_bridge=bridge,
            use_antigravity=True,
        )
    assert [resolved for _, _, resolved in seen_sandbox_resolved_models] == [
        by_id["gemini"].agy_model,
        by_id["claude"].agy_model,
    ]


def test_detailed_briefing_host_qna_hidden_rules_dm_quota_and_mimo_name(tmp_path: Path):
    """
    Verifies all 5 directorial quality upgrades:
    1. MIMO standard roster name is strictly `MIMO` (never `小米`).
    2. Detailed `story_background`, `public_rules`, `prop_appearance`, `hidden_rules`, and `private_dm_limit_per_agent`.
    3. Akasha opening monologue thoroughly introduces background, itemized props, clue truth/fake rule, rewards/penalties, DM limit, and hidden-rule hook.
    4. `ASK_HOST` triggers immediate live Akasha reply and privately unlocks matched hidden rule (invisible to peers until voluntarily shared via `share_rule_id`).
    5. Strict per-agent DM quota enforcement: limit=1 caps every agent to <= 1 initiated DM across mid-game + Act 4; limit=0 completely forbids private DMs.
    """
    from backend.app.isolation import filter_session_for_perspective
    from backend.app.models import AgentTurnOutput, BadgeType
    from backend.app.workbench_ai import StageGenerateRequest, _build_local_stage_blueprint

    models = load_models_config()
    economy = load_economy_config()
    by_id = {a.id: a for a in models.agents}

    # 1. MIMO strict standard name
    assert by_id["mimo"].name == "MIMO"
    assert "小米" not in by_id["mimo"].name
    assert "小米" not in by_id["mimo"].persona_prompt

    # 2. Build a detailed stage with private_dm_limit_per_agent=1 and hidden_rules
    cast = ["qwen", "deepseek", "kimi", "mimo"]
    stage = _build_local_stage_blueprint(
        StageGenerateRequest(
            theme="深渊时钟圣殿",
            stage_mode=StageMode.SEMI_COOP,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            participating_agents=cast,
            private_dm_limit_per_agent=1,
            episode_number=8,
        ),
        "test_ep08_rules_dm",
        [a.id for a in models.agents],
    )
    assert len(stage.story_background) >= 100
    assert len(stage.public_rules) >= 5
    assert len(stage.hidden_rules) >= 2
    assert stage.private_dm_limit_per_agent == 1
    assert all(a.prop_appearance for a in stage.valid_actions_map.values())

    # 3. Verify Akasha's detailed opening briefing
    store = MemoryStore(base_dir=tmp_path / "mem_dm1")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=808,
        persist_outputs=False,
    )
    ctrl.step_once()  # Act 1 opening monologue
    opening_ev = ctrl.session.events[0]
    assert opening_ev.speaker_type == "showrunner"
    assert "现场可交互道具" in opening_ev.public_speech
    assert "真知与伪造毒饵混杂" in opening_ev.public_speech
    assert "仅有 1 次" in opening_ev.public_speech
    assert "隐藏法则" in opening_ev.public_speech
    assert "小米" not in opening_ev.public_speech

    # 4. Verify ASK_HOST live Q&A + private hidden-rule discovery + perspective isolation + voluntary sharing
    ctrl.step_once()  # Act 1 first agent turn (local fallback uses ASK_HOST!)
    assert len(ctrl.session.events) >= 3  # opening + agent ASK_HOST + Akasha immediate reply
    asker_ev = ctrl.session.events[1]
    reply_ev = ctrl.session.events[2]
    assert asker_ev.action_id == "ASK_HOST"
    assert reply_ev.speaker_type == "showrunner"
    asker_id = asker_ev.speaker_id
    other_id = next(aid for aid in cast if aid != asker_id)
    assert len(ctrl.session.agents[asker_id].discovered_hidden_rules) >= 1
    discovered_rid = ctrl.session.agents[asker_id].discovered_hidden_rules[0]
    assert discovered_rid not in ctrl.session.public_discovered_rules

    # Physical isolation: other agent's payload & Single-Agent perspective MUST NOT see asker's privately discovered rule!
    other_payload = ctrl.assembler.build_agent_payload(by_id[other_id], ctrl.session, {}, [])
    assert other_payload["own_discovered_hidden_rules"] == []
    other_view = filter_session_for_perspective(ctrl.session, other_id)
    assert other_view.agents[asker_id].discovered_hidden_rules == []

    # Voluntary sharing publishes the rule publicly with RULE_SHARED badge
    share_turn = AgentTurnOutput(
        inner_os="公开这条隐藏法则换取信任！",
        public_speech="我决定把刚才悟出的隐藏法则公之于众。",
        action_id="OBSERVE_AND_DISCUSS",
        share_rule_id=discovered_rid,
    )
    _, _, share_badges, _ = ctrl.rule_engine.adjudicate_turn(ctrl.session, asker_id, share_turn)
    assert any(b.badge_type == BadgeType.RULE_SHARED for b in share_badges)
    assert discovered_rid in ctrl.session.public_discovered_rules

    # 5. Strict DM quota enforcement: mid-game DM + Act 4 pact exchange MUST NEVER exceed limit=1 per agent!
    dm_turn = AgentTurnOutput(
        inner_os="先用掉我唯一的私信额度试探盟友。",
        public_speech="（悄然发去私信）",
        action_id="SEND_PRIVATE_DM",
        dm_target=other_id,
        dm_content="咱俩暗中联手吧！",
    )
    _, _, dm_badges, _ = ctrl.rule_engine.adjudicate_turn(ctrl.session, asker_id, dm_turn)
    assert any(b.badge_type == BadgeType.PRIVATE_DM for b in dm_badges)
    assert ctrl.session.agents[asker_id].dm_sent_count == 1

    # Second DM attempt by the same agent MUST be refused by RuleEngine!
    _, refuse_fact, refuse_badges, _ = ctrl.rule_engine.adjudicate_turn(ctrl.session, asker_id, dm_turn)
    assert "私信额度已耗尽" in (refuse_fact or "")
    assert not any(b.badge_type == BadgeType.PRIVATE_DM for b in refuse_badges)
    assert ctrl.session.agents[asker_id].dm_sent_count == 1

    # Run remaining acts to completion and verify NO agent ever exceeds dm_sent_count > 1!
    ctrl.run_to_completion()
    for aid, st in ctrl.session.agents.items():
        assert st.dm_sent_count <= 1, f"Agent {aid} exceeded DM limit 1 with {st.dm_sent_count}"

    # 6. Verify private_dm_limit_per_agent = 0 forbids all DMs and skips Act 4 pacts!
    stage_no_dm = stage.model_copy(update={"stage_id": "test_ep08_no_dm", "private_dm_limit_per_agent": 0})
    store0 = MemoryStore(base_dir=tmp_path / "mem_dm0")
    ctrl0 = EpisodeController(
        stage=stage_no_dm,
        models_cfg=models,
        economy=economy,
        memory_store=store0,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=809,
        persist_outputs=False,
    )
    ctrl0.run_to_completion()
    assert len(ctrl0.session.pacts) == 0
    assert all(st.dm_sent_count == 0 for st in ctrl0.session.agents.values())
    assert "限额 0 次" in ctrl0.session.events[0].public_speech


def test_delete_all_stages_and_blank_stage_screenwriter_from_scratch(tmp_path: Path, monkeypatch):
    """
    Verifies:
    1. All stages (including the very last stage) can be deleted cleanly (0 stages allowed).
    2. Blank stages with placeholder titles (未命名 / 待定剧名) put Master Screenwriter in
       from-scratch creation mode and NEVER treat 未命名/待定剧名 as the actual title.
    """
    import backend.app.config_loader as cfg_mod
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.config_loader import load_stage
    from backend.app.workbench_ai import (
        ScreenwriterChatRequest,
        StageCreateBlankRequest,
        build_blank_stage,
        chat_with_master_screenwriter,
    )

    isolated_stages_dir = tmp_path / "stages"
    isolated_stages_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg_mod, "STAGES_DIR", isolated_stages_dir)

    models = load_models_config()
    all_ids = [a.id for a in models.agents]

    # Create 1 blank stage with placeholder title, save it, then delete it so 0 stages remain
    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="第1期：（待定剧名）",
            stage_mode=StageMode.SEMI_COOP,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            participating_agents=["qwen", "deepseek", "kimi", "mimo"],
            private_dm_limit_per_agent=2,
            episode_number=1,
        ),
        all_ids,
    )
    cfg_mod.save_stage(blank)
    assert len(cfg_mod.list_stages()) == 1

    # Deleting the ONLY stage MUST succeed (no longer raising ValueError!)
    assert cfg_mod.delete_stage(blank.stage_id) is True
    assert cfg_mod.list_stages() == []

    # Screenwriter on blank stage (local fallback, deterministic offline bridge):
    offline_bridge = AntigravityBridge(cli_binary="nonexistent_agy_bin_xyz")
    monkeypatch.setattr(offline_bridge, "is_module_ready", lambda _m: False)
    # 1) Conversational turn -> should guide from-scratch creation, NOT critique 0 clues / 0 traps!
    res_chat = chat_with_master_screenwriter(
        ScreenwriterChatRequest(message="你好，帮我想想这一期怎么写", current_stage=blank),
        offline_bridge,
    )
    assert "全新空白画布" in res_chat.reply
    assert "0 真 / 0 假" not in res_chat.reply

    # 2) Draft generation on blank placeholder stage -> must NOT use 未命名 / 待定剧名 as title!
    res_draft = chat_with_master_screenwriter(
        ScreenwriterChatRequest(
            message="请直接帮我生成一期完整剧本",
            current_stage=blank,
            force_draft=True,
        ),
        offline_bridge,
    )
    assert res_draft.proposed_stage is not None
    assert "未命名" not in res_draft.proposed_stage.title
    assert "待定剧名" not in res_draft.proposed_stage.title
    assert res_draft.proposed_stage.private_dm_limit_per_agent == 2
    assert res_draft.proposed_stage.participating_agents == ["qwen", "deepseek", "kimi", "mimo"]


def test_screenwriter_image_attachment_salvage_and_error_surfacing(tmp_path: Path, monkeypatch):
    """
    Verifies:
    1. Pasted base64 images are persisted to WORKBENCH_UPLOADS_DIR, passed with `extra_dirs` +
       `allow_tool_read=True` + exact file path to agy_bridge, and served via `/api/workbench/uploads/{filename}`.
    2. Plain-text LLM replies without JSON braces are salvaged instead of silently falling back to canned text.
    3. Real timeouts/errors surface an explicit diagnostic banner (`fallback_reason`) and acknowledge
       the user's actual prompt instead of repeating the canned 3-option greeting.
    """
    import asyncio
    import base64
    import httpx
    import backend.app.workbench_ai as wb_mod
    import backend.app.main as main_mod
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.config_loader import load_stage
    from backend.app.workbench_ai import (
        ScreenwriterChatRequest,
        ScreenwriterImageAttachment,
        StageCreateBlankRequest,
        build_blank_stage,
        chat_with_master_screenwriter,
    )

    uploads_dir = tmp_path / "wb_uploads"
    monkeypatch.setattr(wb_mod, "WORKBENCH_UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr(main_mod, "WORKBENCH_UPLOADS_DIR", uploads_dir)

    models = load_models_config()
    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="第1期：（待定剧名）",
            stage_mode=StageMode.SEMI_COOP,
            episode_number=1,
            private_dm_limit_per_agent=1,
        ),
        [a.id for a in models.agents],
    )

    # Tiny valid 1x1 PNG base64
    png_b64 = base64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    ).decode("ascii")
    img_att = ScreenwriterImageAttachment(
        name="hat_puzzle_diagram.png",
        data_url=f"data:image/png;base64,{png_b64}",
    )

    bridge = AntigravityBridge(cli_binary="agy", module_models={"stage_workbench": "gemini-4-neon-high"})
    monkeypatch.setattr(bridge, "is_module_ready", lambda _m: True)

    seen_calls = []

    def fake_gen_json_with_raw(
        prompt,
        system_instruction="",
        timeout=None,
        module_name="",
        model_override="",
        extra_dirs=None,
        allow_tool_read=False,
    ):
        seen_calls.append(
            {
                "prompt": prompt,
                "timeout": timeout,
                "extra_dirs": extra_dirs,
                "allow_tool_read": allow_tool_read,
            }
        )
        # Simulate LLM returning rich Markdown WITHOUT JSON wrapping -> must be salvaged!
        return (
            None,
            "我看清了你附带的红蓝帽子站位图！墙左侧三人面向墙壁依次排开，右侧一人独立面墙，非常契合纯规则推理与博弈设计。",
            "agy JSON 解析失败：未找到合法的 JSON 对象边界",
        )

    monkeypatch.setattr(bridge, "generate_json_with_raw", fake_gen_json_with_raw)

    res = chat_with_master_screenwriter(
        ScreenwriterChatRequest(
            message="这是红蓝帽子站位示意图，按这张图帮我设计第一期",
            images=[img_att],
            current_stage=blank,
        ),
        bridge,
    )
    assert res.source == "antigravity"
    assert "红蓝帽子站位图" in res.reply
    assert len(res.saved_images) == 1
    assert res.saved_images[0].saved_url and res.saved_images[0].saved_url.startswith("/api/workbench/uploads/")
    assert len(seen_calls) == 1
    assert seen_calls[0]["timeout"] >= 240
    assert seen_calls[0]["allow_tool_read"] is True
    assert seen_calls[0]["extra_dirs"] == [str(uploads_dir.resolve())]
    assert "read_file" in seen_calls[0]["prompt"]

    # Verify saved image is served cleanly via HTTP endpoint
    async def _check_upload_http():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get(res.saved_images[0].saved_url)
            assert r.status_code == 200
            assert r.content.startswith(b"\x89PNG")

    asyncio.run(_check_upload_http())

    # Now simulate real timeout -> must explicitly surface timeout reason & acknowledge user's prompt!
    monkeypatch.setattr(
        bridge,
        "generate_json_with_raw",
        lambda *a, **kw: (None, None, "agy CLI 调用超时（>240s）"),
    )
    res_timeout = chat_with_master_screenwriter(
        ScreenwriterChatRequest(
            message="第一关是红蓝帽子问题，有4顶帽子两红两蓝，中间一堵墙，只要一人猜对就算通过。",
            current_stage=blank,
        ),
        bridge,
    )
    assert res_timeout.source == "local_fallback"
    assert res_timeout.fallback_reason and "超时" in res_timeout.fallback_reason
    assert "红蓝帽子问题" in res_timeout.reply
    assert "镜渊拍卖行" not in res_timeout.reply


def test_live_execution_mode_hot_switch_and_model_telemetry(tmp_path: Path, monkeypatch):
    """
    Verifies:
    1. POST /api/sessions/{sid}/execution-mode hot-switches an active sandbox session to `live`
       and persists the change to disk.
    2. In `live` mode, openai_compatible actors (e.g. qwen) call `_call_openai_compat`, fall back
       gracefully from L0 (json_object) -> L1 (without response_format), and record exact `model_used`
       and `fallback_tier` telemetry on `TraceEvent`.
    """
    import asyncio
    import httpx
    import backend.app.main as main_mod
    from backend.app.gateway import ModelGateway

    iso_mem = MemoryStore(base_dir=tmp_path / "mem_hot_live")
    monkeypatch.setattr(main_mod, "memory_store", iso_mem)
    main_mod.active_sessions.clear()
    main_mod.latest_session_id = None

    async def _run_hot_switch():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_create = await client.post(
                "/api/sessions",
                json={"execution_mode": "sandbox", "use_antigravity": False, "seed": 505},
            )
            assert r_create.status_code == 200
            sid = r_create.json()["session_id"]
            assert r_create.json()["execution_mode"] == "sandbox"

            # Hot-switch active session to live mode!
            r_sw = await client.post(
                f"/api/sessions/{sid}/execution-mode",
                json={"execution_mode": "live"},
            )
            assert r_sw.status_code == 200
            assert r_sw.json()["execution_mode"] == "live"
            assert main_mod.active_sessions[sid].execution_mode == "live"

            # Verify persisted on disk after clearing RAM
            main_mod.active_sessions.clear()
            r_get = await client.get(f"/api/sessions/{sid}")
            assert r_get.status_code == 200
            assert r_get.json()["execution_mode"] == "live"

    asyncio.run(_run_hot_switch())

    # Verify gateway L0 -> L1 retry + exact `model_used` recording for Qwen in live mode
    models = load_models_config()
    qwen_cfg = next(a for a in models.agents if a.id == "qwen")
    monkeypatch.setenv(qwen_cfg.api_key_env, "sk-test-dummy-key")
    stage = _sample_stage(mode=StageMode.PURE_COOP, ep=1)
    store = MemoryStore(base_dir=tmp_path / "mem_gw")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=load_economy_config(),
        memory_store=store,
        execution_mode="live",
        use_antigravity=False,
        seed=506,
        persist_outputs=False,
    )
    gw = ModelGateway(seed=506)
    calls = []

    def fake_openai(base_url, api_key, model, system_prompt, user_payload, timeout=45.0, use_json_format=True):
        calls.append((model, use_json_format))
        if use_json_format:
            raise RuntimeError("json_object not supported on test proxy")
        return '{"inner_os":"测试真实API直连","public_speech":"已通过正式API发言","visual_action":"环视四周","action_id":"OBSERVE_AND_DISCUSS","cited_clue_ids":[],"correction_target":null,"vote_target":null}'

    monkeypatch.setattr(gw, "_call_openai_compat", fake_openai)
    payload = ctrl.assembler.build_agent_payload(qwen_cfg, ctrl.session, {}, [])
    out, health = gw.generate_agent_turn(
        agent_cfg=qwen_cfg,
        stage=stage,
        session=ctrl.session,
        isolated_payload=payload,
        execution_mode="live",
        use_antigravity=False,
    )
    assert out.fallback_tier == "L1"
    assert out.model_used == qwen_cfg.primary_model
    assert out.api_error is None
    assert calls == [(qwen_cfg.primary_model, True), (qwen_cfg.primary_model, False)]


def test_stage_format_v2_full_upgrade(tmp_path: Path):
    """
    Comprehensive verification of Stage Format v2.0 (all 8 upgrades):
    1. Act-gated clues (`reveal_act=2`) & action gating (`allowed_acts`, `requires_milestones`, `repeatable=False`)
    2. Round-reshuffle conditioned clues (`visible_on_mistake_count=0 -> 1`)
    3. True deterministic answer verification (`require_answer_match=True` + `round_answers`)
    4. Physical `scene_props` separated from `logic_step` actions in Akasha opening
    5. Dynamic `pacing` + skipping Act 4 when `private_dm_limit_per_agent == 0`
    6. Inline trap (`trap_reason` / `mistake_cost`) auto-synced into `blunder_traps`
    7. Structured deterministic `secret_mission_rules` (`first_ask_host`, `discover_hidden_rule`)
    8. `visual_direction` rendered in Markdown export
    """
    from backend.app.models import AgentTurnOutput
    from backend.app.session_export import build_storyboard_markdown

    models = load_models_config()
    economy = load_economy_config()
    all_ids = [a.id for a in models.agents]
    by_id = {a.id: a for a in models.agents}

    raw_v2 = {
        "schema_version": "2.0",
        "stage_id": "ep01_hat_v2_test",
        "episode_number": 1,
        "title": "第1期：红蓝帽子谜题 v2",
        "stage_mode": "pure_coop",
        "clue_distribution_mode": "pre_assigned",
        "participating_agents": ["qwen", "deepseek", "gemini", "claude"],
        "max_mistakes": 3,
        "private_dm_limit_per_agent": 0,
        "synopsis": "四位意识体按纵列站定，隔墙展开零失误红蓝帽子逻辑推理。",
        "story_background": "纯白极简几何空间内矗立着一道不透明黑曜石隔墙，四位意识体沿光轨纵列就位。",
        "public_rules": ["全员共 3 次容错，每答错 1 次触发换帽重排。", "严禁一切私信（限额 0 次）。"],
        "visual_direction": {
            "art_style": "极简黑白几何神殿",
            "lighting": "顶部垂直冷白柔光",
            "camera_notes": "纵列纵深俯拍 + 角色过肩视线切镜",
            "seat_positions": {
                "qwen": "4号位（队尾）",
                "deepseek": "3号位",
                "gemini": "2号位",
                "claude": "1号位（墙后）",
            },
        },
        "pacing": {
            "act1_turns": 1,
            "act2_turns": 2,
            "act3_turns": 2,
            "act4_pacts": 3,
            "skip_act4_when_no_dm": True,
            "act5_turns": 1,
        },
        "scene_props": [
            {
                "prop_id": "PROP_WALL",
                "name": "黑曜石隔断墙",
                "location": "1号位与2号位之间",
                "appearance": "高三米的磨砂黑曜石墙面，完全隔绝前后视线。",
                "interactive_hint": "仅阻隔视线，不可攀爬或透视",
            },
            {
                "prop_id": "PROP_PODIUM",
                "name": "四色光轨宣判台",
                "location": "队列正前方",
                "appearance": "刻有红蓝双色徽记的终局答复感应台。",
                "interactive_hint": "用于正式宣读自身帽子颜色",
            },
        ],
        "hidden_rules": [
            {
                "rule_id": "HR_SILENCE",
                "title": "沉默本身即有效信息",
                "discovery_method": "either",
                "trigger_keywords": ["沉默", "不说话", "时间", "4号位"],
                "host_hint": "阿卡夏轻笑：有时，队尾长达三秒的沉默，比任何呼喊都震耳欲聋。",
                "truth_content": "若4号位保持沉默，说明其前方2号与3号帽子必然一红一蓝。",
                "strategic_value": "先悟出沉默逻辑者可直接破局。",
            }
        ],
        "standard_answer": {
            "code": "我是蓝帽子",
            "accepted_answers": ["蓝帽子", "蓝色"],
            "round_answers": {
                "0": ["我是蓝帽子", "蓝帽子", "蓝色"],
                "1": ["我是红帽子", "红帽子", "红色"],
            },
            "require_answer_match": True,
            "description": "第1轮3号位为蓝帽子；若答错重排进入第2轮，则3号位为红帽子。",
            "required_milestones": ["ms_lock_formation", "ms_verify_answer"],
        },
        "forbidden_prop_terms": ["黑曜石隔断墙", "红蓝帽子"],
        "clue_registry": {
            "CLUE_R1_QWEN": {
                "owner": "qwen",
                "acquisition": "initial",
                "reveal_act": 2,
                "visible_on_mistake_count": 0,
                "title": "第1轮·4号位视野",
                "content": "你看到前方 3 号位戴着蓝帽子，2 号位戴着红帽子。",
                "is_truth": True,
            },
            "CLUE_R2_QWEN": {
                "owner": "qwen",
                "acquisition": "initial",
                "reveal_act": 2,
                "visible_on_mistake_count": 1,
                "title": "第2轮重排·4号位新视野",
                "content": "重排后你看到前方 3 号位戴着红帽子，2 号位戴着蓝帽子。",
                "is_truth": True,
            },
            "CLUE_R1_DEEPSEEK": {
                "owner": "deepseek",
                "acquisition": "initial",
                "reveal_act": 2,
                "visible_on_mistake_count": 0,
                "title": "第1轮·3号位视野",
                "content": "你看到前方 2 号位戴着红帽子。",
                "is_truth": True,
            },
        },
        "valid_actions_map": {
            "LOCK_FORMATION": {
                "action_type": "logic_step",
                "label": "确认队列站位并启动戴帽",
                "prop_appearance": "全员就位，等待戴帽。",
                "result_fact": "四人纵列锁定，黑曜石隔墙升起！",
                "unlocks_milestone": "ms_lock_formation",
                "allowed_acts": [2, 3],
                "repeatable": False,
                "is_trap": False,
            },
            "PEEK_WALL_TRAP": {
                "action_type": "trap",
                "label": "强行越线偷看墙后",
                "prop_appearance": "黑曜石隔断墙边缘。",
                "result_fact": "警报拉响，容错 -1！",
                "is_trap": True,
                "trap_reason": "试图违规越线偷看隔墙后方，触发空间惩罚",
                "mistake_cost": 1,
            },
            "SUBMIT_FINAL_CODE": {
                "action_type": "submit",
                "label": "在宣判台正式作答",
                "prop_appearance": "四色光轨宣判台。",
                "result_fact": "正式向真实裁判提交帽子颜色答案。",
                "unlocks_milestone": "ms_verify_answer",
                "allowed_acts": [2, 3, 5],
                "requires_milestones": ["ms_lock_formation"],
                "repeatable": True,
                "is_trap": False,
            },
        },
        "secret_missions": {
            "qwen": "首位向阿卡夏提问试探规则边界",
            "deepseek": "独自悟出沉默隐藏法则",
            "gemini": "零失误高贡献完成推理",
            "claude": "稳妥辅助团队通关",
        },
        "secret_mission_rules": {
            "qwen": {
                "description": "首位向阿卡夏提问试探规则边界",
                "condition_type": "first_ask_host",
            },
            "deepseek": {
                "description": "独自悟出沉默隐藏法则",
                "condition_type": "discover_hidden_rule",
                "target_id": "HR_SILENCE",
            },
        },
    }

    stage = _hydrate_stage_dict(raw_v2)
    # 6. Inline trap synced into blunder_traps automatically
    assert "TRAP_PEEK_WALL_TRAP" in stage.blunder_traps
    assert stage.blunder_traps["TRAP_PEEK_WALL_TRAP"].reason == "试图违规越线偷看隔墙后方，触发空间惩罚"
    val = validate_stage(stage, all_ids)
    assert val.valid, f"v2 stage should pass validation: {val.errors}"
    assert val.summary["scene_props_count"] == 2
    assert val.summary["require_answer_match"] == 1

    store = MemoryStore(base_dir=tmp_path / "mem_v2")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=888,
        persist_outputs=False,
    )

    # 5. Dynamic pacing skipped Act 4 completely because dm_limit == 0 and skip_act4_when_no_dm=True
    acts_in_bp = [a for a, _ in ctrl.step_blueprint]
    assert 4 not in acts_in_bp

    # 1a. Act 1: reveal_act=2 clues MUST be hidden from Qwen's payload AND private_clues!
    assert ctrl.session.current_act == 1
    assert ctrl.session.agents["qwen"].private_clues == []
    p_act1 = ctrl.assembler.build_agent_payload(by_id["qwen"], ctrl.session, {}, [])
    assert p_act1["own_private_clues"] == []
    assert all(a["action_id"] != "LOCK_FORMATION" for a in p_act1["legal_actions"])
    assert any(h["action_id"] == "LOCK_FORMATION" for h in p_act1["stage"]["locked_actions_hint"])
    assert p_act1["self_profile"]["seat_position"] == "4号位（队尾）"

    # 4. Opening monologue introduces physical `scene_props` and seat positions
    opening_txt, _ = ctrl.showrunner.opening_monologue(stage, ctrl.session, ctrl.relationships, economy)
    assert "黑曜石隔断墙" in opening_txt
    assert "四色光轨宣判台" in opening_txt

    # 7a. Qwen is first to ASK_HOST -> records first_ask_host_agent_id
    ctrl.rule_engine.adjudicate_turn(
        ctrl.session,
        "qwen",
        AgentTurnOutput(
            inner_os="先问清楚规则",
            public_speech="阿卡夏，4号位沉默是否允许？",
            action_id="ASK_HOST",
            host_question="4号位保持沉默算违规吗？",
        ),
    )
    assert ctrl.session.first_ask_host_agent_id == "qwen"

    # Move to Act 2 -> sync active clues: Round 1 clue appears, Round 2 clue stays hidden!
    ctrl.session.current_act = 2
    ctrl._sync_active_clues()
    qwen_clue_ids = [c.clue_id for c in ctrl.session.agents["qwen"].private_clues]
    assert qwen_clue_ids == ["CLUE_R1_QWEN"]
    p_act2 = ctrl.assembler.build_agent_payload(by_id["qwen"], ctrl.session, {}, [])
    assert [c["clue_id"] for c in p_act2["own_private_clues"]] == ["CLUE_R1_QWEN"]

    # 1b. Prerequisite milestone gate: SUBMIT_FINAL_CODE blocked before ms_lock_formation!
    _, fact_pre, badges_pre, _ = ctrl.rule_engine.adjudicate_turn(
        ctrl.session,
        "deepseek",
        AgentTurnOutput(
            inner_os="直接抢答",
            public_speech="我猜蓝帽子！",
            action_id="SUBMIT_FINAL_CODE",
            submitted_answer="蓝帽子",
        ),
    )
    assert "前置未满足" in (fact_pre or "")
    assert ctrl.session.answer_verified is False

    # Unlock ms_lock_formation (repeatable=False) -> second execution blocked!
    ctrl.rule_engine.adjudicate_turn(
        ctrl.session,
        "gemini",
        AgentTurnOutput(inner_os="启动", public_speech="就位！", action_id="LOCK_FORMATION"),
    )
    assert "ms_lock_formation" in ctrl.session.unlocked_milestones
    _, fact_rep, _, _ = ctrl.rule_engine.adjudicate_turn(
        ctrl.session,
        "claude",
        AgentTurnOutput(inner_os="再点一次", public_speech="再确认", action_id="LOCK_FORMATION"),
    )
    assert "一次性动作已消耗" in (fact_rep or "")

    # DeepSeek deduces HR_SILENCE -> satisfies structured secret_mission_rules
    ctrl.rule_engine.adjudicate_turn(
        ctrl.session,
        "deepseek",
        AgentTurnOutput(
            inner_os="沉默即信息",
            public_speech="4号位沉默说明前面一红一蓝！",
            action_id="DEDUCE_HIDDEN_RULE",
            rule_deduction="4号位保持沉默说明前方帽子不同色",
        ),
    )
    assert "HR_SILENCE" in ctrl.session.agents["deepseek"].discovered_hidden_rules

    # 3a. True Answer Verification — WRONG answer in Round 1 ("红帽子") -> ANSWER_WRONG, mistakes_used=1, reshuffle!
    _, fact_wrong, badges_wrong, _ = ctrl.rule_engine.adjudicate_turn(
        ctrl.session,
        "claude",
        AgentTurnOutput(
            inner_os="乱猜一个红的",
            public_speech="我猜红帽子！",
            action_id="SUBMIT_FINAL_CODE",
            submitted_answer="红帽子",
        ),
    )
    ctrl._sync_active_clues()
    assert any(b.badge_type == BadgeType.ANSWER_WRONG for b in badges_wrong)
    assert ctrl.session.mistakes_used == 1
    assert ctrl.session.answer_verified is False
    # 2. After reshuffle (mistakes_used == 1), Qwen's Round 1 clue is swapped out for Round 2 clue!
    assert [c.clue_id for c in ctrl.session.agents["qwen"].private_clues] == ["CLUE_R2_QWEN"]

    # 3b. Round 2 CORRECT answer ("我是红帽子") -> ANSWER_VERIFIED + ms_verify_answer unlocked!
    _, fact_right, badges_right, _ = ctrl.rule_engine.adjudicate_turn(
        ctrl.session,
        "deepseek",
        AgentTurnOutput(
            inner_os="重排后3号位是红帽子",
            public_speech="我正式作答：我是红帽子！",
            action_id="SUBMIT_FINAL_CODE",
            submitted_answer="我是红帽子",
        ),
    )
    assert any(b.badge_type == BadgeType.ANSWER_VERIFIED for b in badges_right)
    assert ctrl.session.answer_verified is True
    assert ctrl.session.answer_verified_by == "deepseek"
    assert "ms_verify_answer" in ctrl.session.unlocked_milestones

    # 7b. Settlement honors answer_verified & structured secret_mission_rules
    report, _, _ = ctrl.rule_engine.settle_episode(
        ctrl.session, ctrl.season_state, ctrl.relationships, []
    )
    assert report.cleared is True
    assert ctrl.session.agents["qwen"].secret_mission_completed is True
    assert ctrl.session.agents["deepseek"].secret_mission_completed is True

    # 8. Markdown export includes visual_direction & scene_props
    md = build_storyboard_markdown(ctrl.session, stage)
    assert "极简黑白几何神殿" in md
    assert "黑曜石隔断墙" in md
    assert "4号位（队尾）" in md


def test_silent_interrogation_girlish_variety_and_zero_milestone_game(tmp_path: Path):
    """
    Verifies the 3 core startup upgrades:
    1. `silent_interrogation` & `variety_game` pass validation with ZERO milestones and ZERO blunder_traps,
       while flagging spoonfeeding clues with a helpful warning.
    2. True blind `interrogation_round`: Act 1 banter -> Act 2 all 4 girls privately choose STAY_SILENT ->
       Akasha unveils "【第 1 轮公屏揭晓】...全员沉默" -> Act 3 Qwen deduces & submits verified answer -> clears!
    3. All 10 resident agents use girlish personas & Akasha uses snappy variety-MC style.
    """
    models = load_models_config()
    economy = load_economy_config()
    all_ids = [a.id for a in models.agents]

    # 3. Verify girlish persona upgrade & variety MC persona
    assert "少女" in models.agents[0].archetype or "少女" in models.agents[0].persona_prompt
    assert "综艺" in models.showrunner.persona_prompt or "MC" in models.showrunner.archetype
    for ag in models.agents:
        assert "少女" in ag.persona_prompt or "甜妹" in ag.persona_prompt or "学妹" in ag.persona_prompt or "大小姐" in ag.persona_prompt
        if ag.id == "mimo":
            assert ag.name == "MIMO"

    # 1. Pure zero-milestone, zero-trap `silent_interrogation` stage (pure objective observations, NO spoonfeeding!)
    raw_hat = {
        "schema_version": "2.0",
        "game_format": "silent_interrogation",
        "stage_id": "ep01_hat_pure_variety",
        "episode_number": 1,
        "title": "第1期：红蓝帽子·绝对禁言局",
        "stage_mode": "semi_coop",
        "clue_distribution_mode": "pre_assigned",
        "participating_agents": ["deepseek", "qwen", "claude", "gemini"],
        "max_mistakes": 3,
        "private_dm_limit_per_agent": 0,
        "synopsis": "四位少女被暗红高墙隔开、绝对禁言！每轮一对一私密问询，沉默本身就是信号。",
        "story_background": "黑曜石殿堂正中升起暗红高墙，1号DeepSeek、2号千问、3号Claude面壁站立，4号Gemini孤立墙右，头顶落下两红两蓝四顶帽子。",
        "public_rules": [
            "全场2红2蓝，不可回头、绝对禁言、零私信。",
            "阿卡夏逐个私密问询：要么保持沉默（内心OS写清理由），要么直接提交答案与严密推理。",
            "每轮结束后公屏统一公布谁沉默/谁作答；答错扣1容错并重洗换位。",
        ],
        "pacing": {
            "act1_turns": 2,
            "act2_turns": 4,
            "act3_turns": 4,
            "act4_pacts": 0,
            "skip_act4_when_no_dm": True,
            "act5_turns": 1,
        },
        "standard_answer": {
            "code": "2号-蓝帽",
            "accepted_answers": ["2号-蓝帽", "2号蓝帽", "千问-蓝帽"],
            "round_answers": {"0": ["2号-蓝帽", "千问-蓝帽"], "1": ["2号-红帽"]},
            "require_answer_match": True,
            "description": "第1轮全员沉默后，2号千问见3号红帽必为蓝帽。",
            "required_milestones": [],
        },
        "forbidden_prop_terms": ["断界高墙", "红蓝帽子"],
        "clue_registry": {
            "CLUE_V1": {
                "owner": "deepseek",
                "acquisition": "initial",
                "reveal_act": 2,
                "visible_on_mistake_count": 0,
                "title": "1号视野",
                "content": "你看到前方 2 号千问戴着蓝帽，3 号 Claude 戴着红帽。",
                "is_truth": True,
            },
            "CLUE_V2": {
                "owner": "qwen",
                "acquisition": "initial",
                "reveal_act": 2,
                "visible_on_mistake_count": 0,
                "title": "2号视野",
                "content": "你只能看到前方 3 号 Claude 戴着红帽。",
                "is_truth": True,
            },
            "CLUE_V3": {
                "owner": "claude",
                "acquisition": "initial",
                "reveal_act": 2,
                "visible_on_mistake_count": 0,
                "title": "3号视野",
                "content": "你面朝暗红高墙，看不到任何人的帽子。",
                "is_truth": True,
            },
            "CLUE_V4": {
                "owner": "gemini",
                "acquisition": "initial",
                "reveal_act": 2,
                "visible_on_mistake_count": 0,
                "title": "4号视野",
                "content": "你在高墙另一侧，面朝墙面，看不到任何人的帽子。",
                "is_truth": True,
            },
        },
        "valid_actions_map": {},
        "blunder_traps": {},
        "secret_missions": {
            "qwen": "零失误拿下本局 MVP",
            "deepseek": "克制盲猜守住学霸颜面",
            "claude": "优雅推理保住容错",
            "gemini": "抓住隐藏机制细节",
        },
    }
    stage = _hydrate_stage_dict(raw_hat)
    assert stage.game_format.value == "silent_interrogation"
    val = validate_stage(stage, all_ids)
    assert val.valid, f"Zero-milestone silent_interrogation stage MUST be valid: {val.errors}"
    assert not any("防喂饭" in w for w in val.warnings)

    # Anti-spoonfeeding warning triggers if a clue spoils the proof
    spoiled_stage = stage.model_copy(deep=True)
    spoiled_stage.clue_registry["CLUE_V3"].content += " 1号沉默严格证明你必为相反色。"
    val_spoiled = validate_stage(spoiled_stage, all_ids)
    assert any("防喂饭" in w for w in val_spoiled.warnings)

    # 2. Run full episode end-to-end in sandbox -> Act 1 concise variety opening -> Act 2 all silent + reveal -> Act 3 Qwen solves!
    store = MemoryStore(base_dir=tmp_path / "mem_silent")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=2026,
        persist_outputs=False,
    )
    ctrl.run_to_completion()

    opening = ctrl.session.events[0]
    assert opening.speaker_type == "showrunner"
    assert len(opening.public_speech) < 420  # Punchy variety cold open, NOT an 850-char manual!

    # Round 1 public reveal shows all silent; Round 2 Qwen submits verified answer
    reveals = [e for e in ctrl.session.events if e.speaker_type == "showrunner" and "公屏揭晓" in e.public_speech]
    assert len(reveals) >= 2
    assert "全员沉默" in reveals[0].public_speech
    assert any(
        any(b.badge_type == BadgeType.SILENT_CHOICE for b in e.badges)
        for e in ctrl.session.events
    )
    assert ctrl.session.answer_verified is True
    assert ctrl.session.settlement is not None
    assert ctrl.session.settlement.cleared is True


def test_custom_framework_composable_phases_and_evaluators(tmp_path: Path):
    """
    Verifies full Screenwriter freedom via `custom_framework`:
    A completely original variety game (0.8x Beauty Contest + mid-game Rule Mutation +
    Second-Price Sealed Auction + 1v1 Spotlight Duel + Final Settlement) with ZERO milestones,
    ZERO blunder_traps, and ZERO valid_actions_map runs cleanly end-to-end with deterministic math!
    """
    from backend.app.session_export import build_storyboard_markdown

    models = load_models_config()
    economy = load_economy_config()
    all_ids = [a.id for a in models.agents]

    raw_custom = {
        "schema_version": "2.0",
        "game_format": "custom_framework",
        "stage_id": "ep02_beauty_contest_auction",
        "episode_number": 2,
        "title": "第2期：天平选美与暗标拍卖",
        "stage_mode": "semi_coop",
        "clue_distribution_mode": "pure_rule_deduction",
        "participating_agents": ["qwen", "deepseek", "gemini", "claude"],
        "max_mistakes": 3,
        "private_dm_limit_per_agent": 0,
        "synopsis": "四位少女自带 100 筹码！先打一轮 0.8×平均数选美博弈，再突加撞号淘汰，最后暗标竞拍免死金牌！",
        "story_background": "悬空金色天平大殿中，四位少女每人手握 100 枚博弈筹码，没有密室机关，只有纯脑力与心理预判。",
        "framework_design_notes": "跳出传统密室模板，串联选美博弈、规则突变、二价密封拍卖与巅峰 1v1 对峙四大环节。",
        "public_rules": [
            "第1轮每人暗箱报 0~100 的数字，最接近『全员平均数 × 0.8』者 +20 贡献！",
            "中途规则突变：撞号作废，且第2轮新增二价密封拍卖争夺免死金牌！",
        ],
        "initial_custom_state": {
            "chips": {"qwen": 100, "deepseek": 100, "gemini": 100, "claude": 100},
            "active_twist": "标准选美模式",
        },
        "custom_phases": [
            {
                "phase_id": "p1_open",
                "title": "高能开场",
                "phase_type": "host_briefing",
                "act_number": 1,
                "phase_prompt": "快速宣布天平选美规则，挑起千问与 DeepSeek 的胜负欲！",
            },
            {
                "phase_id": "p2_banter",
                "title": "赛前放烟雾弹",
                "phase_type": "open_discussion",
                "act_number": 1,
                "turns": 2,
                "phase_prompt": "自由放烟雾弹误导对手的报数心理预期！",
            },
            {
                "phase_id": "p3_beauty",
                "title": "第1轮·0.8×平均数选美",
                "phase_type": "blind_submission",
                "act_number": 2,
                "submission_mode": "numeric_bid",
                "min_value": 0,
                "max_value": 100,
                "silence_public_speech": True,
                "evaluator": "beauty_contest",
                "evaluator_params": {"multiplier": 0.8, "duplicate_penalty": True},
                "reveal_publicly": True,
                "phase_prompt": "暗箱报出 0~100 的数字，最接近平均数 × 0.8 者胜出！",
            },
            {
                "phase_id": "p4_twist",
                "title": "规则突然升级：暗标拍卖开启！",
                "phase_type": "rule_mutation",
                "act_number": 3,
                "state_mutations": {"active_twist": "二价密封拍卖加赛", "lot_on_stage": "免死金牌"},
                "phase_prompt": "大屏警报响起！接下来用各自剩余筹码暗标竞拍唯一拍品【免死金牌】，按次高价成交！",
            },
            {
                "phase_id": "p5_auction",
                "title": "二价密封暗标拍卖",
                "phase_type": "blind_submission",
                "act_number": 3,
                "submission_mode": "numeric_bid",
                "min_value": 0,
                "max_value": 100,
                "silence_public_speech": True,
                "evaluator": "second_price_auction",
                "evaluator_params": {"chip_key": "chips", "lot_name": "免死金牌"},
                "reveal_publicly": True,
                "phase_prompt": "用剩余筹码暗标出价争夺【免死金牌】！",
            },
            {
                "phase_id": "p6_duel",
                "title": "巅峰 1v1 互呛复盘",
                "phase_type": "spotlight_duel",
                "act_number": 4,
                "turns": 2,
                "speakers": ["qwen", "deepseek"],
                "phase_prompt": "千问与 DeepSeek 正面互呛复盘刚才的心理博弈！",
            },
            {
                "phase_id": "p7_end",
                "title": "终局清算",
                "phase_type": "final_settlement",
                "act_number": 5,
            },
        ],
        "standard_answer": {"code": "", "description": "纯博弈积分制，无固定静态答案", "required_milestones": []},
        "valid_actions_map": {},
        "blunder_traps": {},
        "clue_registry": {},
        "secret_missions": {
            "qwen": "赢得至少 1 轮博弈并稳居贡献榜首",
            "deepseek": "精准预测二阶均衡拿下选美胜者",
            "gemini": "用最低代价拍下免死金牌",
            "claude": "守住筹码稳健进前二",
        },
    }

    stage = _hydrate_stage_dict(raw_custom)
    assert stage.game_format.value == "custom_framework"
    assert len(stage.custom_phases) == 7
    val = validate_stage(stage, all_ids)
    assert val.valid, f"Custom framework stage MUST pass validation with 0 milestones/0 traps: {val.errors}"
    assert val.summary["custom_phases_count"] == 7

    store = MemoryStore(base_dir=tmp_path / "mem_custom_fw")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=909,
        persist_outputs=False,
    )
    ctrl.run_to_completion()

    # Verify custom_state mutated, both deterministic evaluators ran & wrote exact math into phase_history!
    assert ctrl.session.custom_state.get("active_twist") == "二价密封拍卖加赛"
    assert "免死金牌" in (ctrl.session.custom_state.get("lots_won") or {})
    assert len(ctrl.session.phase_history) == 2
    assert ctrl.session.phase_history[0]["evaluator"] == "beauty_contest"
    assert "target" in ctrl.session.phase_history[0]["metrics"]
    assert ctrl.session.phase_history[1]["evaluator"] == "second_price_auction"
    assert "paid_price" in ctrl.session.phase_history[1]["metrics"]

    # Verify RULE_MUTATION & ROUND_WINNER badges and submitted_number recorded on TraceEvents
    assert any(any(b.badge_type == BadgeType.RULE_MUTATION for b in e.badges) for e in ctrl.session.events)
    assert any(any(b.badge_type == BadgeType.ROUND_WINNER for b in e.badges) for e in ctrl.session.events)
    assert any(e.submitted_number is not None for e in ctrl.session.events)
    assert ctrl.session.settlement is not None
    assert ctrl.session.settlement.cleared is True

    # Verify Markdown export includes Custom Framework blueprint & deterministic blind math!
    md = build_storyboard_markdown(ctrl.session, stage)
    assert "自定义游戏框架与阶段编排" in md
    assert "暗箱博弈开牌实录" in md
    assert "二价密封拍卖" in md


def test_multi_round_expected_by_agent_hat_puzzle_e2e(tmp_path: Path):
    """
    Regression test directly reproducing the user's 3-round × 2-ask 《寂静阶梯与红蓝帽》 custom_framework stage:
    1. Per-phase `expected_by_agent` verifies DeepSeek's "蓝帽" in Round 1 Ask 2 as ANSWER_VERIFIED (NOT wrong!).
    2. Round 2 Shuffle injects `private_views` into custom_state WITHOUT leaking foreign views to other agents or public badges.
    3. Round 2 Ask 1: Claude at Seat 1 sees 2 red hats -> solves immediately -> Round 2 Ask 2 (`skip_if_round_cleared=true`) is automatically skipped!
    4. Round 3 Ask 1 all silent -> Round 3 Ask 2 Claude solves "红帽" -> all 3 rounds cleared (`rounds_cleared == 3`, `cleared == True`, `mistakes_used == 0`)!
    5. Answerer's reasoning speech is preserved (not overwritten with "暗箱秘密提交完成").
    """
    models = load_models_config()
    economy = load_economy_config()
    by_id = {a.id: a for a in models.agents}

    raw_stage = {
        "schema_version": "2.0",
        "game_format": "custom_framework",
        "stage_id": "ep01_hat_3rounds_regression",
        "episode_number": 1,
        "title": "第1期：寂静阶梯与红蓝帽",
        "stage_mode": "pure_coop",
        "clue_distribution_mode": "pre_assigned",
        "participating_agents": ["qwen", "deepseek", "gemini", "claude"],
        "max_mistakes": 1,
        "private_dm_limit_per_agent": 0,
        "synopsis": "三轮洗牌×双问无声红蓝帽推理，全对通关。",
        "story_background": "三层阶梯与暗红砖墙，2红2蓝四顶礼帽，零交流纯内心OS推演。",
        "public_rules": ["2红2蓝，三轮全胜通关，每轮最多问两次。"],
        "initial_custom_state": {
            "current_round": 1,
            "total_rounds": 3,
            "rounds_cleared": 0,
            "hat_pool": "2红2蓝",
            "seat_order": ["qwen", "deepseek", "gemini", "claude"],
        },
        "custom_phases": [
            {"phase_id": "p1_open", "title": "开场宣告", "phase_type": "host_briefing", "act_number": 1, "phase_prompt": "宣读规则"},
            {
                "phase_id": "p2_r1_ask1",
                "title": "第1轮·首次无声询问",
                "phase_type": "blind_submission",
                "act_number": 2,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 1,
                    "ask_index": 1,
                    "round_scoped": True,
                    "answer_order": ["qwen", "deepseek", "gemini", "claude"],
                    "expected_by_agent": {"qwen": "红帽", "deepseek": "蓝帽", "gemini": "红帽", "claude": "蓝帽"},
                },
            },
            {
                "phase_id": "p3_r1_ask2",
                "title": "第1轮·二次无声询问",
                "phase_type": "blind_submission",
                "act_number": 2,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 1,
                    "ask_index": 2,
                    "round_scoped": True,
                    "skip_if_round_cleared": True,
                    "fail_if_all_silent": True,
                    "answer_order": ["qwen", "deepseek", "gemini", "claude"],
                    "expected_by_agent": {"qwen": "红帽", "deepseek": "蓝帽", "gemini": "红帽", "claude": "蓝帽"},
                },
            },
            {
                "phase_id": "p4_r2_shuffle",
                "title": "第2轮洗牌",
                "phase_type": "rule_mutation",
                "act_number": 3,
                "state_mutations": {
                    "current_round": 2,
                    "seat_order": ["claude", "gemini", "qwen", "deepseek"],
                    "private_views": {
                        "claude": "【第2轮视野·1号位】你看到前方2号位Gemini戴着红帽、3号位千问戴着红帽。",
                        "gemini": "【第2轮视野·2号位】你看到前方3号位千问戴着红帽。",
                        "qwen": "【第2轮视野·3号位】你面朝砖墙看不到任何人。",
                        "deepseek": "【第2轮视野·4号位】你在墙后看不到任何人。",
                    },
                },
            },
            {
                "phase_id": "p5_r2_ask1",
                "title": "第2轮·首次无声询问",
                "phase_type": "blind_submission",
                "act_number": 3,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 2,
                    "ask_index": 1,
                    "round_scoped": True,
                    "answer_order": ["claude", "gemini", "qwen", "deepseek"],
                    "expected_by_agent": {"claude": "蓝帽", "gemini": "红帽", "qwen": "红帽", "deepseek": "蓝帽"},
                },
            },
            {
                "phase_id": "p6_r2_ask2",
                "title": "第2轮·二次无声询问",
                "phase_type": "blind_submission",
                "act_number": 3,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 2,
                    "ask_index": 2,
                    "round_scoped": True,
                    "skip_if_round_cleared": True,
                    "fail_if_all_silent": True,
                    "answer_order": ["claude", "gemini", "qwen", "deepseek"],
                    "expected_by_agent": {"claude": "蓝帽", "gemini": "红帽", "qwen": "红帽", "deepseek": "蓝帽"},
                },
            },
            {
                "phase_id": "p7_r3_shuffle",
                "title": "第3轮终极洗牌",
                "phase_type": "rule_mutation",
                "act_number": 4,
                "state_mutations": {
                    "current_round": 3,
                    "seat_order": ["gemini", "claude", "deepseek", "qwen"],
                    "private_views": {
                        "gemini": "【第3轮视野·1号位】你看到前方2号位Claude戴着红帽、3号位DeepSeek戴着蓝帽。",
                        "claude": "【第3轮视野·2号位】你看到前方3号位DeepSeek戴着蓝帽。",
                        "deepseek": "【第3轮视野·3号位】你面朝砖墙看不到任何人。",
                        "qwen": "【第3轮视野·4号位】你在墙后看不到任何人。",
                    },
                },
            },
            {
                "phase_id": "p8_r3_ask1",
                "title": "第3轮·首次无声询问",
                "phase_type": "blind_submission",
                "act_number": 4,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 3,
                    "ask_index": 1,
                    "round_scoped": True,
                    "answer_order": ["gemini", "claude", "deepseek", "qwen"],
                    "expected_by_agent": {"gemini": "蓝帽", "claude": "红帽", "deepseek": "蓝帽", "qwen": "红帽"},
                },
            },
            {
                "phase_id": "p9_r3_ask2",
                "title": "第3轮·二次无声询问",
                "phase_type": "blind_submission",
                "act_number": 4,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 3,
                    "ask_index": 2,
                    "round_scoped": True,
                    "skip_if_round_cleared": True,
                    "fail_if_all_silent": True,
                    "answer_order": ["gemini", "claude", "deepseek", "qwen"],
                    "expected_by_agent": {"gemini": "蓝帽", "claude": "红帽", "deepseek": "蓝帽", "qwen": "红帽"},
                },
            },
            {"phase_id": "p10_end", "title": "终局清算", "phase_type": "final_settlement", "act_number": 5},
        ],
        "standard_answer": {
            "code": "R1:deepseek=蓝帽 | R2:claude=蓝帽 | R3:claude=红帽",
            "description": "三轮全对通关",
            "required_milestones": [],
            "require_answer_match": True,
        },
        "clue_registry": {
            "r1_view_qwen": {"owner": "qwen", "reveal_act": 1, "title": "第1轮·1号位视野", "content": "1号看到2号DeepSeek蓝帽、3号Gemini红帽。"},
            "r1_view_deepseek": {"owner": "deepseek", "reveal_act": 1, "title": "第1轮·2号位视野", "content": "2号看到3号Gemini红帽。"},
            "r1_view_gemini": {"owner": "gemini", "reveal_act": 1, "title": "第1轮·3号位视野", "content": "3号面壁无视野。"},
            "r1_view_claude": {"owner": "claude", "reveal_act": 1, "title": "第1轮·4号位视野", "content": "4号墙后无视野。"},
        },
        "valid_actions_map": {},
        "blunder_traps": {},
    }

    stage = _hydrate_stage_dict(raw_stage)
    store = MemoryStore(base_dir=tmp_path / "mem_hat3")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=store,
        execution_mode="sandbox",
        use_antigravity=False,
        seed=2026,
        persist_outputs=False,
    )
    ctrl.run_to_completion()

    # All 3 rounds cleared with 0 mistakes!
    assert ctrl.session.mistakes_used == 0
    assert ctrl.session.custom_state["rounds_cleared"] == 3
    assert ctrl.session.custom_state["cleared_rounds"] == [1, 2, 3]
    assert ctrl.session.settlement is not None
    assert ctrl.session.settlement.cleared is True

    # Round 2 Ask 2 was automatically skipped because Claude cleared Round 2 on Ask 1!
    phase_ids_run = [h["phase_id"] for h in ctrl.session.phase_history]
    assert phase_ids_run == ["p2_r1_ask1", "p3_r1_ask2", "p5_r2_ask1", "p8_r3_ask1", "p9_r3_ask2"]

    # DeepSeek's Round 1 answer "蓝帽" was VERIFIED and kept her real reasoning speech!
    ds_ans_evs = [
        e for e in ctrl.session.events
        if e.speaker_id == "deepseek" and e.action_id == "SUBMIT_FINAL_CODE"
    ]
    assert len(ds_ans_evs) == 1
    assert any(b.badge_type == BadgeType.ANSWER_VERIFIED for b in ds_ans_evs[0].badges)
    assert "暗箱秘密提交完成" not in ds_ans_evs[0].public_speech

    # Physical isolation check: NO private_views leaked into RULE_MUTATION badges or foreign payloads!
    for ev in ctrl.session.events:
        for b in ev.badges:
            if b.badge_type == BadgeType.RULE_MUTATION:
                assert "private_views" not in b.detail
                assert "戴着红帽" not in b.detail
    qwen_p = ctrl.assembler.build_agent_payload(by_id["qwen"], ctrl.session, {}, [])
    assert "private_views" not in qwen_p["stage"]["custom_state"]
    assert all("2号位Claude戴着红帽" not in c["content"] for c in qwen_p["own_private_clues"])


def test_workbench_preflight_deep_linter_and_closed_loop_auto_repair(monkeypatch):
    """
    Verifies the Workbench Closed-Loop Quality System:
    1. Deep static linter catches custom_framework contract bugs BEFORE running live LLMs
       (composite standard_answer.code without expected_by_agent, visible_on_mistake_count >= max_mistakes,
        unrecognized evaluator_params, unknown private_views agent_id, total_rounds mismatch).
    2. POST /api/workbench/preflight runs static audit + real sandbox dry-run on unsaved stage drafts,
       returning structured phase_timeline, rounds_cleared, isolation check, and actionable repair_prompt.
    3. Master Screenwriter automatically verifies its proposed_stage via sandbox smoke-test and runs
       a closed-loop self-repair turn when the initial draft fails static or runtime preflight!
    """
    import asyncio
    import httpx
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.config_loader import _hydrate_stage_dict, validate_stage
    from backend.app.workbench_ai import ScreenwriterChatRequest, chat_with_master_screenwriter

    models = load_models_config()
    agent_ids = [a.id for a in models.agents]

    broken_raw = {
        "schema_version": "2.0",
        "game_format": "custom_framework",
        "stage_id": "ep98_broken_hat",
        "episode_number": 98,
        "title": "第98期：故意埋雷的三轮帽局",
        "stage_mode": "pure_coop",
        "clue_distribution_mode": "pre_assigned",
        "participating_agents": ["qwen", "deepseek", "gemini", "claude"],
        "max_mistakes": 1,
        "private_dm_limit_per_agent": 0,
        "story_background": "四位少女站在阶梯上，必须连胜三轮红蓝帽推理且零失误。",
        "public_rules": ["每轮禁言问询", "三轮全胜通关"],
        "initial_custom_state": {"total_rounds": 3, "current_round": 1},
        "custom_phases": [
            {
                "phase_id": "p1_r1_ask1",
                "title": "第1轮问询",
                "phase_type": "blind_submission",
                "act_number": 2,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 1,
                    "hallucinated_magic_flag": True,
                },
                "stop_if_verified": True,
            },
            {
                "phase_id": "p2_bad_mut",
                "title": "异常换帽",
                "phase_type": "rule_mutation",
                "act_number": 3,
                "state_mutations": {
                    "current_round": 2,
                    "private_views": {"ghost_agent": "幽灵视野"},
                },
            },
        ],
        "standard_answer": {
            "code": "R1:deepseek=蓝帽 | R2:claude=蓝帽 | R3:claude=红帽",
            "require_answer_match": True,
            "required_milestones": [],
        },
        "clue_registry": {
            "r1_q": {"owner": "qwen", "reveal_act": 1, "title": "R1视野", "content": "看到前方一红一蓝。"},
            "r2_dead": {
                "owner": "qwen",
                "reveal_act": 3,
                "visible_on_mistake_count": 1,
                "title": "死锁视野",
                "content": "第2轮视野。",
            },
        },
        "valid_actions_map": {},
        "blunder_traps": {},
    }

    broken_stage = _hydrate_stage_dict(broken_raw)
    val = validate_stage(broken_stage, agent_ids)
    assert val.valid is False
    err_blob = "\n".join(val.errors)
    warn_blob = "\n".join(val.warnings)
    assert "ANSWER_WRONG" in err_blob
    assert "ghost_agent" in err_blob
    assert "total_rounds=3" in err_blob
    assert "hallucinated_magic_flag" in warn_blob
    assert "stop_if_verified" in warn_blob
    assert "visible_on_mistake_count=1" in (err_blob + warn_blob)

    # Clean fixed 2-round hat stage for preflight PASS + Screenwriter auto-repair target
    fixed_raw = {
        "schema_version": "2.0",
        "game_format": "custom_framework",
        "stage_id": "ep98_fixed_hat",
        "episode_number": 98,
        "title": "第98期：修复后的双轮帽局",
        "stage_mode": "pure_coop",
        "clue_distribution_mode": "pre_assigned",
        "participating_agents": ["qwen", "deepseek", "gemini", "claude"],
        "max_mistakes": 1,
        "private_dm_limit_per_agent": 0,
        "story_background": "四位高智商少女立于白色石阶，进行两轮绝对禁言的红蓝帽极限推理。",
        "public_rules": ["每轮最多两次无声问询", "两轮全对零失误即可通关"],
        "initial_custom_state": {"total_rounds": 2, "current_round": 1},
        "custom_phases": [
            {"phase_id": "p1_open", "title": "开场宣告", "phase_type": "host_briefing", "act_number": 1, "phase_prompt": "阿卡夏开场宣告两轮红蓝帽规则。"},
            {
                "phase_id": "p2_r1_ask1",
                "title": "第1轮·首问",
                "phase_type": "blind_submission",
                "act_number": 2,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 1,
                    "round_scoped": True,
                    "expected_by_agent": {"qwen": "红帽", "deepseek": "蓝帽", "gemini": "红帽", "claude": "蓝帽"},
                    "fail_on_any_wrong": True,
                },
            },
            {
                "phase_id": "p3_r1_ask2",
                "title": "第1轮·次问",
                "phase_type": "blind_submission",
                "act_number": 2,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 1,
                    "round_scoped": True,
                    "skip_if_round_cleared": True,
                    "expected_by_agent": {"qwen": "红帽", "deepseek": "蓝帽", "gemini": "红帽", "claude": "蓝帽"},
                    "fail_on_any_wrong": True,
                    "fail_if_all_silent": True,
                },
            },
            {
                "phase_id": "p4_r2_shuffle",
                "title": "第2轮换帽",
                "phase_type": "rule_mutation",
                "act_number": 3,
                "state_mutations": {
                    "current_round": 2,
                    "private_views": {
                        "claude": "【第2轮·1号位】你看到前方2号Gemini红帽、3号千问红帽。",
                        "gemini": "【第2轮·2号位】你看到前方3号千问红帽。",
                        "qwen": "【第2轮·3号位】你面向石墙，看不到任何人的帽子。",
                        "deepseek": "【第2轮·4号位】你在墙后，看不到任何人的帽子。",
                    },
                },
            },
            {
                "phase_id": "p5_r2_ask1",
                "title": "第2轮·首问",
                "phase_type": "blind_submission",
                "act_number": 3,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 2,
                    "round_scoped": True,
                    "expected_by_agent": {"claude": "蓝帽", "gemini": "红帽", "qwen": "红帽", "deepseek": "蓝帽"},
                    "fail_on_any_wrong": True,
                },
            },
            {
                "phase_id": "p6_r2_ask2",
                "title": "第2轮·次问",
                "phase_type": "blind_submission",
                "act_number": 3,
                "submission_mode": "silent_or_answer",
                "silence_public_speech": True,
                "evaluator": "answer_match",
                "evaluator_params": {
                    "round": 2,
                    "round_scoped": True,
                    "skip_if_round_cleared": True,
                    "expected_by_agent": {"claude": "蓝帽", "gemini": "红帽", "qwen": "红帽", "deepseek": "蓝帽"},
                    "fail_on_any_wrong": True,
                    "fail_if_all_silent": True,
                },
            },
            {"phase_id": "p7_end", "title": "终局清算", "phase_type": "final_settlement", "act_number": 5},
        ],
        "standard_answer": {"code": "", "require_answer_match": True, "required_milestones": []},
        "clue_registry": {
            "r1_qwen": {"owner": "qwen", "reveal_act": 1, "title": "R1·1号位", "content": "1号看到2号DeepSeek蓝帽、3号Gemini红帽。"},
            "r1_deepseek": {"owner": "deepseek", "reveal_act": 1, "title": "R1·2号位", "content": "2号看到3号Gemini红帽。"},
            "r1_gemini": {"owner": "gemini", "reveal_act": 1, "title": "R1·3号位", "content": "3号面壁无视野。"},
            "r1_claude": {"owner": "claude", "reveal_act": 1, "title": "R1·4号位", "content": "4号墙后无视野。"},
        },
        "forbidden_prop_terms": ["石阶", "红蓝帽"],
        "valid_actions_map": {},
        "blunder_traps": {},
    }
    fixed_stage = _hydrate_stage_dict(fixed_raw)

    # 2. Verify POST /api/workbench/preflight for BOTH broken & clean unsaved drafts
    async def _run_preflight_api():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_bad = await client.post("/api/workbench/preflight", json={"stage": broken_stage.model_dump(mode="json"), "runs": 1})
            assert r_bad.status_code == 200
            bad_j = r_bad.json()
            assert bad_j["passed"] is False
            assert bad_j["health_status"] == "fail"
            assert bad_j["repair_prompt"]
            assert len(bad_j["validation"]["errors"]) >= 3
            assert bad_j["playtest"]["health_status"] == "fail"

            r_ok = await client.post("/api/workbench/preflight", json={"stage": fixed_stage.model_dump(mode="json"), "runs": 1})
            assert r_ok.status_code == 200
            ok_j = r_ok.json()
            assert ok_j["passed"] is True
            assert ok_j["health_status"] == "pass"
            assert ok_j["playtest"]["rounds_expected"] == 2
            assert ok_j["playtest"]["rounds_cleared"] == 2
            assert ok_j["playtest"]["isolation_leaks_detected"] == 0
            assert len(ok_j["playtest"]["phase_timeline"]) == 6
            assert any("p6_r2_ask2" in line and "跳过" in line for line in ok_j["playtest"]["phase_timeline"])

    asyncio.run(_run_preflight_api())

    # 3. Verify Master Screenwriter automatic closed-loop self-repair!
    bridge = AntigravityBridge()
    monkeypatch.setattr(bridge, "is_module_ready", lambda module_name=None: True)
    call_log = []

    def _fake_screenwriter(prompt: str, **kwargs):
        call_log.append(prompt)
        if len(call_log) == 1:
            return (
                {
                    "reply": "初稿已生成。",
                    "proposed_stage": broken_raw,
                    "quick_followups": ["继续优化"],
                },
                "{}",
                None,
            )
        return (
            {
                "reply": "已按体检反馈完成闭环修复。",
                "proposed_stage": fixed_raw,
                "quick_followups": ["直接入库"],
            },
            "{}",
            None,
        )

    monkeypatch.setattr(bridge, "generate_json_with_raw", _fake_screenwriter)
    chat_res = chat_with_master_screenwriter(
        ScreenwriterChatRequest(message="帮我设计一个多轮红蓝帽推理局", force_draft=True),
        bridge,
    )
    assert len(call_log) == 2  # 1st draft failed preflight -> 2nd closed-loop auto-repair ran!
    assert "静态规则阻断错误" in call_log[1]
    assert chat_res.auto_repaired is True
    assert chat_res.proposed_validation is not None and chat_res.proposed_validation.valid is True
    assert chat_res.proposed_playtest is not None and chat_res.proposed_playtest.health_status == "pass"
    assert chat_res.proposed_playtest.rounds_cleared == 2
    assert "自动闭环质检已生效" in chat_res.reply


def test_model_connectivity_probe_and_batch_api(monkeypatch):
    """
    Verifies POST /api/models/test and POST /api/models/test-all:
    1. Missing API key returns ok=False with clear Chinese hint without hitting network.
    2. Valid OpenAI-compatible response returns ok=True, latency_ms >= 0, reply_preview.
    3. HTTP 401 provider error surfaces concise Chinese hint + provider error detail.
    4. Antigravity CLI probe routes cleanly through AntigravityBridge.
    5. Batch endpoint tests all agents concurrently + AGY sequentially and aggregates ok/fail counts.
    """
    import asyncio
    import httpx
    import backend.app.main as main_mod
    import backend.app.gateway as gw_mod

    models = load_models_config()
    qwen_cfg = next(a for a in models.agents if a.id == "qwen")

    # Prevent reading real .env keys during unit test
    monkeypatch.setattr(main_mod, "load_project_env", lambda *a, **kw: None)

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Missing API key -> immediate helpful error
            monkeypatch.delenv(qwen_cfg.api_key_env, raising=False)
            r_miss = await client.post(
                "/api/models/test",
                json={"target_type": "agent", "agent_id": "qwen"},
            )
            assert r_miss.status_code == 200
            j_miss = r_miss.json()
            assert j_miss["ok"] is False
            assert qwen_cfg.api_key_env in (j_miss["error_detail"] or "")

            # 2. Valid OpenAI-compatible mock response (also tests unsaved form model override!)
            monkeypatch.setenv(qwen_cfg.api_key_env, "sk-test-connectivity-ok")

            class _FakeResp:
                def __init__(self, status_code: int, payload: dict):
                    self.status_code = status_code
                    self._payload = payload
                    self.text = str(payload)

                def json(self):
                    return self._payload

            class _FakeClient:
                def __init__(self, *a, **kw):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def post(self, url, headers=None, json=None):
                    if json and json.get("model") == "bad-auth-model":
                        return _FakeResp(401, {"error": {"message": "Invalid API key provided"}})
                    return _FakeResp(
                        200,
                        {"choices": [{"message": {"content": "OK"}}]},
                    )

            monkeypatch.setattr(gw_mod.httpx, "Client", _FakeClient)

            r_ok = await client.post(
                "/api/models/test",
                json={
                    "target_type": "agent",
                    "agent_id": "qwen",
                    "primary_model": "qwen-max-override",
                },
            )
            assert r_ok.status_code == 200
            j_ok = r_ok.json()
            assert j_ok["ok"] is True
            assert j_ok["model_tested"] == "qwen-max-override"
            assert j_ok["reply_preview"] == "OK"

            # 3. HTTP 401 error surfaced cleanly
            r_401 = await client.post(
                "/api/models/test",
                json={
                    "target_type": "agent",
                    "agent_id": "qwen",
                    "primary_model": "bad-auth-model",
                },
            )
            assert r_401.status_code == 200
            j_401 = r_401.json()
            assert j_401["ok"] is False
            assert "401" in (j_401["error_detail"] or "")
            assert "Invalid API key" in (j_401["error_detail"] or "")

            # 4. Antigravity CLI probe (direct unit check on probe_agy_connectivity + batch test-all)
            from backend.app.antigravity_bridge import AntigravityBridge
            from backend.app.gateway import probe_agy_connectivity as real_probe_agy

            fake_bridge = AntigravityBridge()
            monkeypatch.setattr(fake_bridge, "resolve_binary", lambda: "/usr/local/bin/agy")
            monkeypatch.setattr(fake_bridge, "generate_json_with_raw", lambda *a, **kw: ({"status": "ok"}, '{"status":"ok"}', None))
            direct_agy_res = real_probe_agy(fake_bridge, model_override="gemini-4-neon-low")
            assert direct_agy_res["ok"] is True
            assert direct_agy_res["endpoint"] == "/usr/local/bin/agy"

            monkeypatch.setattr(
                main_mod,
                "probe_agy_connectivity",
                lambda bridge, model_override="", module_name=None, timeout=35: {
                    "ok": True,
                    "latency_ms": 123,
                    "model_tested": model_override or "agy-default",
                    "endpoint": "agy.EXE",
                    "reply_preview": '{"status": "ok"}',
                    "error_detail": None,
                },
            )
            r_agy = await client.post(
                "/api/models/test",
                json={"target_type": "agy_default"},
            )
            assert r_agy.status_code == 200
            assert r_agy.json()["ok"] is True
            assert r_agy.json()["channel"] == "antigravity_cli"

            r_all = await client.post(
                "/api/models/test-all",
                json={"include_agy_default": True},
            )
            assert r_all.status_code == 200
            j_all = r_all.json()
            assert j_all["total"] == len(models.agents) + 1
            assert j_all["ok_count"] + j_all["fail_count"] == j_all["total"]
            assert any(x["target_id"] == "qwen" and x["ok"] is True for x in j_all["results"])
            assert any(x["target_id"] == "agy_default" and x["ok"] is True for x in j_all["results"])

    asyncio.run(_run())


def test_cn_direct_proxy_bypass_sse_streaming_and_dedup_l2(tmp_path: Path, monkeypatch):
    """
    Verifies:
    1. `should_bypass_proxy` bypasses local proxy for CN LLM API domains (volces/aliyuncs/qianwenaiapi/etc.)
       while keeping proxy enabled for overseas domains (openai.com), and honors FORCE_API_PROXY & DIRECT_API_DOMAINS.
    2. `_call_openai_compat` cleanly parses SSE streaming chunks (separating reasoning_content from final JSON content)
       with `trust_env=False` for CN domains.
    3. `generate_agent_turn` skips redundant L2 retry when fallback_model == primary_model and preserves L0+L1 error trail.
    """
    import backend.app.gateway as gw_mod
    from backend.app.gateway import ModelGateway, should_bypass_proxy

    monkeypatch.delenv("FORCE_API_PROXY", raising=False)
    monkeypatch.delenv("DIRECT_API_DOMAINS", raising=False)
    assert should_bypass_proxy("https://ark.cn-beijing.volces.com/api/v3") is True
    assert should_bypass_proxy("https://maas.qianwenaiapi.com/compatible-mode/v1") is True
    assert should_bypass_proxy("https://dashscope.aliyuncs.com/compatible-mode/v1") is True
    assert should_bypass_proxy("https://api.openai.com/v1") is False

    monkeypatch.setenv("DIRECT_API_DOMAINS", "my-custom-cn.example.cn")
    assert should_bypass_proxy("https://api.my-custom-cn.example.cn/v1") is True

    monkeypatch.setenv("FORCE_API_PROXY", "true")
    assert should_bypass_proxy("https://ark.cn-beijing.volces.com/api/v3") is False
    monkeypatch.delenv("FORCE_API_PROXY", raising=False)

    # Verify SSE streaming parsing + trust_env=False for CN domain
    captured = {}

    class _FakeStreamResp:
        status_code = 200
        headers = {"content-type": "text/event-stream; charset=utf-8"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"reasoning_content":"先算一下红蓝帽..."}}]}'
            yield 'data: {"choices":[{"delta":{"content":"{\\"inner_os\\":\\"稳了\\","}}]}'
            yield 'data: {"choices":[{"delta":{"content":"\\"public_speech\\":\\"OK\\",\\"action_id\\":\\"OBSERVE_AND_DISCUSS\\"}"}}]}'
            yield "data: [DONE]"

    class _FakeStreamClient:
        def __init__(self, timeout=None, trust_env=True):
            captured["trust_env"] = trust_env

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def stream(self, method, url, headers=None, json=None):
            captured["stream_flag"] = bool(json and json.get("stream"))
            return _FakeStreamResp()

    monkeypatch.setattr(gw_mod.httpx, "Client", _FakeStreamClient)
    gw = ModelGateway(seed=777)
    out_raw = gw._call_openai_compat(
        "https://ark.cn-beijing.volces.com/api/v3",
        "sk-test",
        "doubao-seed-2-1-lite-260915",
        "sys",
        "user",
    )
    assert captured["trust_env"] is False
    assert captured["stream_flag"] is True
    assert '"public_speech":"OK"' in out_raw
    assert "先算一下红蓝帽" not in out_raw

    # Verify redundant L2 retry is skipped when fallback_model == primary_model
    models = load_models_config()
    doubao_cfg = next(a for a in models.agents if a.id == "doubao").model_copy(
        update={"primary_model": "doubao-same", "fallback_model": "doubao-same"}
    )
    monkeypatch.setenv(doubao_cfg.api_key_env, "sk-test-key")
    stage = _sample_stage(mode=StageMode.PURE_COOP, ep=1)
    store = MemoryStore(base_dir=tmp_path / "mem_dedup")
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=load_economy_config(),
        memory_store=store,
        execution_mode="live",
        use_antigravity=False,
        seed=778,
        persist_outputs=False,
    )
    attempts = []

    def _always_fail(*a, **kw):
        attempts.append((a[2], kw.get("use_json_format")))
        raise RuntimeError("simulated timeout")

    monkeypatch.setattr(gw, "_call_openai_compat", _always_fail)
    payload = ctrl.assembler.build_agent_payload(doubao_cfg, ctrl.session, {}, [])
    out_fb, health = gw.generate_agent_turn(
        agent_cfg=doubao_cfg,
        stage=stage,
        session=ctrl.session,
        isolated_payload=payload,
        execution_mode="live",
        use_antigravity=False,
    )
    assert len(attempts) == 2  # L0 + L1 only, skipped duplicate L2!
    assert out_fb.api_error and "L0(" in out_fb.api_error and "L1(" in out_fb.api_error
    assert "L2(" not in out_fb.api_error


def test_model_api_secrets_env_upsert_and_live_override_probe(tmp_path: Path, monkeypatch):
    """
    Verifies:
    1. `upsert_env_vars` preserves comments & unrelated entries, updates keys in-place, and clears deleted keys.
    2. `PUT /api/models/secrets` safely writes API Keys & synced Base URLs into `.env` (NOT models.yaml)
       and `GET /api/models` returns masked key previews (`sk-1****abcd`) + `env_base_urls`.
    3. `POST /api/models/test` prioritizes live unsaved `api_key_override` and `default_base_url` over stale `.env`!
    """
    import asyncio
    import httpx
    import backend.app.config_loader as cl_mod
    import backend.app.gateway as gw_mod
    import backend.app.main as main_mod

    tmp_env = tmp_path / ".env"
    tmp_env.write_text(
        "# Keep this comment\nUNRELATED_FLAG=hello\nQWEN_BASE_URL=https://old-stale.example.com/v1\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cl_mod, "ENV_FILE", tmp_env)
    monkeypatch.setenv("QWEN_BASE_URL", "https://old-stale.example.com/v1")
    monkeypatch.delenv("QWEN_API_KEY", raising=False)

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Save new API Key & Base URL via PUT /api/models/secrets
            r_sec = await client.put(
                "/api/models/secrets",
                json={
                    "api_keys": {"qwen": "sk-1234567890abcdef"},
                    "base_urls": {"qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1"},
                },
            )
            assert r_sec.status_code == 200
            sj = r_sec.json()
            assert sj["env_key_status"]["qwen"] is True
            assert sj["env_key_masked"]["qwen"] == "sk-1****cdef"
            assert sj["env_base_urls"]["qwen"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"

            # Verify comments & unrelated lines preserved in .env
            env_text = tmp_env.read_text(encoding="utf-8")
            assert "# Keep this comment" in env_text
            assert "UNRELATED_FLAG=hello" in env_text
            assert "QWEN_API_KEY=sk-1234567890abcdef" in env_text
            assert "QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1" in env_text

            # 2. Verify GET /api/models exposes masked key (never full secret) & active env_base_urls
            r_get = await client.get("/api/models")
            assert r_get.status_code == 200
            gj = r_get.json()
            assert gj["env_key_masked"]["qwen"] == "sk-1****cdef"
            assert "sk-1234567890abcdef" not in r_get.text
            assert gj["env_base_urls"]["qwen"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"

            # 3. Verify POST /api/models/test prioritizes unsaved `api_key_override` & `default_base_url`
            seen = {}

            class _FakeResp:
                status_code = 200
                text = '{"choices":[{"message":{"content":"OK"}}]}'

                def json(self):
                    return {"choices": [{"message": {"content": "OK"}}]}

            class _FakeClient:
                def __init__(self, *a, **kw):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def post(self, url, headers=None, json=None):
                    seen["url"] = url
                    seen["auth"] = (headers or {}).get("Authorization", "")
                    return _FakeResp()

            monkeypatch.setattr(gw_mod.httpx, "Client", _FakeClient)
            r_test = await client.post(
                "/api/models/test",
                json={
                    "target_type": "agent",
                    "agent_id": "qwen",
                    "default_base_url": "https://unsaved-preview.example.com/v1",
                    "api_key_override": "sk-unsaved-live-9999",
                },
            )
            assert r_test.status_code == 200
            assert r_test.json()["ok"] is True
            assert seen["url"] == "https://unsaved-preview.example.com/v1/chat/completions"
            assert seen["auth"] == "Bearer sk-unsaved-live-9999"

            # 4. Verify clearing a key removes it cleanly
            r_clr = await client.put("/api/models/secrets", json={"clear_api_keys": ["qwen"]})
            assert r_clr.status_code == 200
            assert r_clr.json()["env_key_status"]["qwen"] is False
            assert "QWEN_API_KEY=" not in tmp_env.read_text(encoding="utf-8")

    asyncio.run(_run())


def test_screenwriter_repair_never_pollutes_synopsis_or_story_background(monkeypatch):
    """
    Regression test for user-reported bug where diagnostic/repair prompts
    (e.g. '请针对你刚生成的草案《...》修复以下体检/沙盒验跑阻断问题... ❌ ...')
    leaked into `synopsis`, `story_background`, and `title` during fallback or hydration.
    """
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.config_loader import load_stage
    from backend.app.workbench_ai import (
        ScreenwriterChatRequest,
        StageCreateBlankRequest,
        _extract_clean_theme,
        _sanitize_narrative_text,
        build_blank_stage,
        chat_with_master_screenwriter,
    )

    repair_msg = (
        "请针对你刚生成的草案《第2期：零和拍卖行——赝品与真神》修复以下体检/沙盒验跑阻断问题，"
        "并重新输出可直接通关的完整剧本草案：\n"
        "❌ 以下自定义阶段在沙盒试跑中被异常中断/未执行：p6_conclave(暗室密谋与情报交易)。"
    )

    # 1. Theme extraction & narrative sanitization
    assert _extract_clean_theme(repair_msg, None) == "零和拍卖行——赝品与真神"
    sanitized = _sanitize_narrative_text(
        f"7 位意识体被投入拍卖行。{repair_msg}\n众人必须点亮三项里程碑。",
        fallback="默认概要",
    )
    assert "❌" not in sanitized
    assert "沙盒" not in sanitized
    assert "请针对你刚生成" not in sanitized
    assert "众人必须点亮三项里程碑" in sanitized

    # 2. Existing non-blank stage + offline fallback must NOT overwrite synopsis/story_background
    existing = load_stage("ep01_1")
    offline_bridge = AntigravityBridge(cli_binary="nonexistent_agy_bin_xyz")
    monkeypatch.setattr(offline_bridge, "is_module_ready", lambda _m: False)

    res_existing = chat_with_master_screenwriter(
        ScreenwriterChatRequest(message=repair_msg, current_stage=existing, force_draft=True),
        offline_bridge,
    )
    assert res_existing.proposed_stage is None
    assert "完整保留" in res_existing.reply

    # 3. Blank stage + offline fallback with diagnostic prompt must produce clean fields
    models = load_models_config()
    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="第2期：（待定剧名）",
            stage_mode=StageMode.VERSUS,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            participating_agents=[a.id for a in models.agents[:4]],
            private_dm_limit_per_agent=1,
            episode_number=2,
        ),
        [a.id for a in models.agents],
    )
    res_blank = chat_with_master_screenwriter(
        ScreenwriterChatRequest(message=repair_msg, current_stage=blank, force_draft=True),
        offline_bridge,
    )
    assert res_blank.proposed_stage is not None
    st = res_blank.proposed_stage
    assert st.title == "第2期：零和拍卖行——赝品与真神"
    assert "❌" not in st.synopsis and "沙盒" not in st.synopsis and "请针对你刚" not in st.synopsis
    assert "❌" not in st.story_background and "针对你刚" not in st.story_background


def test_theme_extraction_rejects_repair_residue_and_polluted_title():
    """Root-cause regression: repair prompts (even with UNCLOSED 《) must never be
    regex-stripped/truncated into a theme like '针对你刚的《…赝', and an already
    polluted current title must not be trusted as theme source."""
    from backend.app.workbench_ai import (
        StageCreateBlankRequest,
        _extract_clean_theme,
        build_blank_stage,
    )

    models = load_models_config()
    all_ids = [a.id for a in models.agents]

    # 1. The exact incident message: unclosed 《 + diagnostic tail
    incident_msg = (
        "请针对你刚的《第2期：零和拍卖行——赝品与真神》修复以下体检/沙盒验跑阻断问题，"
        "并重新输出可直接通关的完整剧本草案：\n"
        "❌ 以下自定义阶段在沙盒试跑中被异常中断/未执行：p6_conclave(暗室密谋与情报交易)。"
    )
    theme = _extract_clean_theme(incident_msg, None)
    assert theme == "零和拍卖行——赝品与真神"
    assert "针对" not in theme and "《" not in theme and "❌" not in theme

    # 2. Unclosed bracket WITHOUT a closing pair -> never guess, use safe default
    truncated_msg = "请针对你刚的《第2期：零和拍卖行——赝"
    theme2 = _extract_clean_theme(truncated_msg, None)
    assert "针对" not in theme2 and "《" not in theme2 and "赝" not in theme2

    # 3. Pure diagnostic message with no usable title -> safe default
    theme3 = _extract_clean_theme("❌ 静态规则阻断错误：缺少阵营定义", None)
    assert "❌" not in theme3 and "阻断" not in theme3

    # 4. Polluted current title must NOT be echoed back as theme
    polluted_blank = build_blank_stage(
        StageCreateBlankRequest(
            title="第2期：针对你刚的《零和拍卖行——赝",
            stage_mode=StageMode.VERSUS,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            participating_agents=all_ids[:4],
            private_dm_limit_per_agent=1,
            episode_number=2,
        ),
        all_ids,
    )
    theme4 = _extract_clean_theme("再帮我优化一版", polluted_blank)
    assert "针对" not in theme4 and "《" not in theme4

    # 5. Legitimate creative request still extracts the real theme
    theme5 = _extract_clean_theme("帮我从零生成一期《镜渊拍卖行》半合作剧本", None)
    assert theme5 == "镜渊拍卖行"


def test_llm_echo_pollution_scrubbed_across_all_narrative_fields(monkeypatch):
    """LLM may echo the repair prompt into ANY field (art_style, clue content,
    result_fact, phase title, forbidden terms...). _hydrate_and_audit must scrub
    them all, and the fallback must not re-inject a polluted current_stage."""
    import backend.app.workbench_ai as wb
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.workbench_ai import (
        ScreenwriterChatRequest,
        StageCreateBlankRequest,
        build_blank_stage,
        chat_with_master_screenwriter,
    )

    models = load_models_config()
    all_ids = [a.id for a in models.agents]
    poison = "请针对你刚生成的草案《零和拍卖行》修复以下体检/沙盒验跑阻断问题 ❌"

    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="第2期：（待定剧名）",
            stage_mode=StageMode.SEMI_COOP,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            participating_agents=all_ids[:4],
            private_dm_limit_per_agent=1,
            episode_number=2,
        ),
        all_ids,
    )
    # Polluted current stage: fallback must NOT re-inject these texts
    blank.synopsis = poison
    blank.story_background = poison

    base_stage = _sample_stage(StageMode.SEMI_COOP, ep=2)
    raw = base_stage.model_dump(mode="json")
    raw["title"] = "第2期：镜渊拍卖行"
    raw["synopsis"] = f"众人竞拍机关钥匙。{poison}"
    raw["story_background"] = poison
    raw["visual_direction"]["art_style"] = f"暗黑悬疑 · {poison}"
    raw["forbidden_prop_terms"] = [poison, "镜渊拍卖行"]
    first_clue = next(iter(raw["clue_registry"]))
    raw["clue_registry"][first_clue]["content"] = f"{poison} 核心槽必须锁定 6 号位。"
    first_act = next(iter(raw["valid_actions_map"]))
    raw["valid_actions_map"][first_act]["result_fact"] = poison
    raw["custom_phases"] = [
        {
            "phase_id": "p1_open",
            "title": poison,
            "phase_type": "host_briefing",
            "act_number": 1,
            "phase_prompt": poison,
        }
    ]

    class _ReadyBridge(AntigravityBridge):
        def is_module_ready(self, _m):
            return True

        def resolve_model(self, module_name=""):
            return "fake-model"

        def generate_json_with_raw(self, **kwargs):
            return (
                {"reply": "已完成修复。", "proposed_stage": raw, "quick_followups": []},
                "",
                None,
            )

    bridge = _ReadyBridge(cli_binary="nonexistent_agy_bin_xyz")
    res = chat_with_master_screenwriter(
        ScreenwriterChatRequest(message="请修复当前剧本", current_stage=blank, force_draft=True),
        bridge,
    )
    st = res.proposed_stage
    assert st is not None

    def _assert_clean(text: str):
        assert "❌" not in text
        assert "请针对你刚" not in text
        assert "修复以下体检" not in text
        assert "沙盒验跑阻断" not in text

    _assert_clean(st.title)
    _assert_clean(st.synopsis)
    _assert_clean(st.story_background)
    _assert_clean(st.visual_direction.art_style)
    _assert_clean(st.standard_answer.description)
    for t in st.forbidden_prop_terms:
        _assert_clean(t)
    for c in st.clue_registry.values():
        _assert_clean(c.title)
        _assert_clean(c.content)
    for a in st.valid_actions_map.values():
        _assert_clean(a.result_fact)
    for p in st.custom_phases:
        _assert_clean(p.title)
        _assert_clean(p.phase_prompt)
    # Clean narrative fragments survive the scrub
    assert "众人竞拍机关钥匙" in st.synopsis
    assert "核心槽必须锁定 6 号位" in st.clue_registry[first_clue].content
    assert "镜渊拍卖行" in st.forbidden_prop_terms
    # Exported YAML is equally clean
    _assert_clean(res.proposed_raw_yaml or "")


def test_auto_repair_loop_output_is_also_scrubbed(monkeypatch):
    """The closed-loop auto-repair second LLM call goes through the same
    hydration+scrub path; its output must not carry diagnostic residue."""
    from backend.app.antigravity_bridge import AntigravityBridge
    from backend.app.workbench_ai import (
        ScreenwriterChatRequest,
        StageCreateBlankRequest,
        build_blank_stage,
        chat_with_master_screenwriter,
    )

    models = load_models_config()
    all_ids = [a.id for a in models.agents]
    poison = "修复以下体检/沙盒验跑阻断问题 ❌ 重新输出可直接通关"

    blank = build_blank_stage(
        StageCreateBlankRequest(
            title="第3期：（待定剧名）",
            stage_mode=StageMode.PURE_COOP,
            clue_distribution_mode=ClueDistributionMode.PRE_ASSIGNED,
            participating_agents=all_ids[:4],
            private_dm_limit_per_agent=0,
            episode_number=3,
        ),
        all_ids,
    )

    good_stage = _sample_stage(StageMode.PURE_COOP, ep=3)
    good_raw = good_stage.model_dump(mode="json")
    good_raw["title"] = "第3期：失重零号空间站"

    bad_raw = json.loads(json.dumps(good_raw, ensure_ascii=False))
    bad_raw["synopsis"] = poison
    bad_raw["story_background"] = poison
    # Force initial validation failure so the auto-repair loop triggers
    bad_raw["factions"] = {}
    bad_raw["stage_mode"] = "versus"
    # A conclave phase without any pact budget cannot execute -> sandbox fail too
    bad_raw["private_dm_limit_per_agent"] = 0
    bad_raw["custom_phases"] = [
        {
            "phase_id": "p6_conclave",
            "title": "暗室密谋与情报交易",
            "phase_type": "private_conclave",
            "act_number": 4,
            "phase_prompt": "私下缔结契约",
        }
    ]

    calls = {"n": 0}

    class _RepairBridge(AntigravityBridge):
        def is_module_ready(self, _m):
            return True

        def resolve_model(self, module_name=""):
            return "fake-model"

        def generate_json_with_raw(self, **kwargs):
            calls["n"] += 1
            payload = bad_raw if calls["n"] == 1 else good_raw
            return (
                {"reply": "好的。", "proposed_stage": payload, "quick_followups": []},
                "",
                None,
            )

    bridge = _RepairBridge(cli_binary="nonexistent_agy_bin_xyz")
    res = chat_with_master_screenwriter(
        ScreenwriterChatRequest(message="直接生成完整剧本", current_stage=blank, force_draft=True),
        bridge,
    )
    assert calls["n"] >= 2, "auto-repair second call should have been triggered"
    st = res.proposed_stage
    assert st is not None
    for text in (st.synopsis, st.story_background, st.title):
        assert "❌" not in text and "修复以下体检" not in text


def test_save_stage_and_yaml_entry_scrub_pollution(tmp_path: Path, monkeypatch):
    """Persistence boundary: save_stage / save_stage_from_yaml must scrub polluted
    narrative fields so a dirty draft can never be persisted via '直接入库'."""
    import backend.app.config_loader as cfg_mod

    isolated = tmp_path / "stages"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg_mod, "STAGES_DIR", isolated)

    poison = "请针对你刚生成的草案《零和拍卖行》修复以下体检/沙盒验跑阻断问题 ❌"
    stage = _sample_stage(StageMode.SEMI_COOP, ep=9)
    stage.synopsis = f"正常概要一句话。{poison}"
    stage.story_background = poison
    stage.visual_direction.art_style = poison
    first_clue = next(iter(stage.clue_registry))
    stage.clue_registry[first_clue].content = poison
    stage.forbidden_prop_terms = [poison, "失序钟楼"]

    saved = cfg_mod.save_stage(stage)
    assert "❌" not in saved.synopsis and "请针对你刚" not in saved.synopsis
    assert "正常概要一句话" in saved.synopsis
    assert "❌" not in saved.story_background
    assert "❌" not in saved.visual_direction.art_style
    assert "❌" not in saved.clue_registry[first_clue].content
    assert all("❌" not in t for t in saved.forbidden_prop_terms)

    # On-disk YAML must be clean too
    on_disk = (isolated / f"{saved.stage_id}.yaml").read_text(encoding="utf-8")
    assert "❌" not in on_disk and "修复以下体检" not in on_disk

    # YAML import path is equally protected
    dirty_yaml = on_disk.replace("正常概要一句话。", poison)
    saved2 = cfg_mod.save_stage_from_yaml(dirty_yaml)
    assert "❌" not in saved2.synopsis and "请针对你刚" not in saved2.synopsis









