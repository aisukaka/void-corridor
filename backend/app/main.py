from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import quote
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .antigravity_bridge import AntigravityBridge, AntigravityModelOption, AntigravityStatus
from .calibration import run_sandbox_calibration
from .character_growth import (
    AWARENESS_STAGE_SPECS,
    apply_manual_awareness_stage,
    build_growth_prompt_block,
    get_awareness_spec,
)
from .co_director import CoDirectorAdvice, generate_co_director_advice
from .config_loader import (
    OUTPUTS_DIR,
    PROJECT_ROOT,
    delete_stage,
    ensure_directories,
    list_stages,
    load_economy_config,
    load_models_config,
    load_project_env,
    load_stage,
    load_stage_raw_yaml,
    save_economy_config,
    save_models_config,
    save_stage,
    save_stage_from_yaml,
    upsert_env_vars,
    validate_stage,
)
from .default_prompts import (
    DEFAULT_AGENT_GLOBAL_DIRECTIVE,
    DEFAULT_CO_DIRECTOR_SYSTEM_PROMPT,
    DEFAULT_SCREENWRITER_SYSTEM_PROMPT,
)
from .engine import EpisodeController
from .gateway import probe_agy_connectivity, probe_openai_compat_connectivity
from .isolation import filter_session_for_perspective
from .memory_store import MemoryStore
from .models import (
    CalibrationRequest,
    CalibrationResult,
    CharacterGrowthProfile,
    CharacterGrowthState,
    EconomyConfig,
    EpisodeSessionState,
    ModelsConfig,
    RelationshipState,
    SeasonState,
    SnapshotMeta,
    StageConfig,
    StageValidationReport,
)
from .session_export import (
    build_storyboard_csv,
    build_storyboard_markdown,
    build_structured_json,
)
from .showrunner import DIRECTOR_PRESET_PROMPTS
from .workbench_ai import (
    WORKBENCH_UPLOADS_DIR,
    ScreenwriterChatRequest,
    ScreenwriterChatResponse,
    StageCreateBlankRequest,
    StageGenerateRequest,
    StageGenerateResponse,
    StagePlaytestRequest,
    StagePreflightRequest,
    StagePreflightResponse,
    build_blank_stage,
    chat_with_master_screenwriter,
    generate_stage_blueprint,
    run_stage_preflight_audit,
    stage_to_clean_yaml,
)

ensure_directories()

app = FastAPI(
    title="虚无回廊 (The Void Corridor) · 总导演导播台引擎 API",
    version="2.3.0",
    description="多模型异世界解谜连续剧前置推演链路与总导演交互控制系统 (PRD v2.3)",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

memory_store = MemoryStore()
active_sessions: Dict[str, EpisodeController] = {}
latest_session_id: Optional[str] = None


# ---------- Request Payloads ----------

class CreateSessionRequest(BaseModel):
    stage_id: Optional[str] = None
    execution_mode: str = "sandbox"  # "sandbox" | "live"
    use_antigravity: bool = True
    seed: Optional[int] = None
    spotlight_agents: List[str] = Field(default_factory=list)


class CoDirectorRequest(BaseModel):
    director_goal: str = ""


def _build_agy_bridge() -> AntigravityBridge:
    models = load_models_config()
    cfg = models.antigravity_subscription
    return AntigravityBridge(
        cli_binary=cfg.cli_binary,
        model=cfg.model,
        effort=cfg.effort,
        timeout_seconds=cfg.timeout_seconds,
        enabled_modules=cfg.enabled_modules,
        module_models=cfg.module_models,
    )


def _mask_secret(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}****{s[-4:]}"


def _env_api_meta(models: ModelsConfig) -> tuple[Dict[str, bool], Dict[str, str], Dict[str, str]]:
    load_project_env()
    status: Dict[str, bool] = {}
    masked: Dict[str, str] = {}
    env_urls: Dict[str, str] = {}

    sr_key = os.environ.get(models.showrunner.api_key_env, "").strip() if models.showrunner.api_key_env else ""
    status[models.showrunner.id] = bool(sr_key)
    masked[models.showrunner.id] = _mask_secret(sr_key)
    if models.showrunner.base_url_env:
        sr_u = os.environ.get(models.showrunner.base_url_env, "").strip()
        if sr_u:
            env_urls[models.showrunner.id] = sr_u

    for ag in models.agents:
        k_val = os.environ.get(ag.api_key_env, "").strip() if ag.api_key_env else ""
        status[ag.id] = bool(k_val)
        masked[ag.id] = _mask_secret(k_val)
        if ag.base_url_env:
            u_val = os.environ.get(ag.base_url_env, "").strip()
            if u_val:
                env_urls[ag.id] = u_val
    return status, masked, env_urls


def _env_key_status(models: ModelsConfig) -> Dict[str, bool]:
    status, _, _ = _env_api_meta(models)
    return status


class SpotlightUpdateRequest(BaseModel):
    agent_id: Optional[str] = None
    spotlight_agents: Optional[List[str]] = None


class DirectorNoteRequest(BaseModel):
    text: str = ""
    preset_tag: Optional[str] = None


class AutoPauseRequest(BaseModel):
    enabled: bool


class ExecutionModeRequest(BaseModel):
    execution_mode: str = Field(..., pattern="^(sandbox|live)$")


class BookmarkRequest(BaseModel):
    event_id: str
    tag: str = "高光名场面"
    note: str = ""


class SnapshotCreateRequest(BaseModel):
    label: str = ""
    branch_name: Optional[str] = None


class SnapshotRestoreRequest(BaseModel):
    snapshot_id: str
    new_branch_name: Optional[str] = None


class StageYamlSaveRequest(BaseModel):
    raw_yaml: str


class TrustAdjustRequest(BaseModel):
    source_id: str
    target_id: str
    new_score: int


class GrowthStageAllRequest(BaseModel):
    awareness_stage: int = Field(ge=0, le=3)


class GrowthProfilePatchRequest(BaseModel):
    awareness_stage: Optional[int] = Field(default=None, ge=0, le=3)
    episodes_experienced: Optional[int] = Field(default=None, ge=0, le=99)
    known_world_facts: Optional[List[str]] = None
    evolved_traits: Optional[List[str]] = None
    persona_evolution_summary: Optional[str] = None
    risk_tendency_delta: Optional[float] = Field(default=None, ge=-0.3, le=0.3)
    blunder_proneness_delta: Optional[float] = Field(default=None, ge=-0.25, le=0.25)
    reset_facts_to_stage_default: bool = False


def _persist_ctrl(ctrl: EpisodeController) -> None:
    global latest_session_id
    sid = ctrl.session.session_id
    latest_session_id = sid
    try:
        memory_store.save_session_record(sid, ctrl.to_persisted_dict(), ctrl.to_summary_dict())
    except Exception:
        # Never break live control room flow if disk persistence encounters transient IO issue
        pass


def _get_ctrl(session_id: str) -> EpisodeController:
    ctrl = active_sessions.get(session_id)
    if ctrl:
        return ctrl
    # Auto-restore persisted session from memory_store/sessions/<session_id>.json across restarts!
    saved_data = memory_store.load_session_record(session_id)
    if saved_data:
        try:
            models = load_models_config()
            economy = load_economy_config()
            ctrl = EpisodeController.from_persisted_dict(
                saved_data,
                models_cfg=models,
                economy=economy,
                memory_store=memory_store,
                agy_bridge=_build_agy_bridge(),
            )
            active_sessions[session_id] = ctrl
            return ctrl
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"恢复已保存会话 '{session_id}' 失败：{exc}")
    raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")


# ---------- Health & Bootstrap ----------

@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    models = load_models_config()
    return {
        "status": "ok",
        "project": "Void Corridor (虚无回廊)",
        "prd_version": "2.3",
        "agents_count": len(models.agents),
        "showrunner": models.showrunner.name,
        "stages_count": len(list_stages()),
    }


@app.get("/api/antigravity/status", response_model=AntigravityStatus)
def api_antigravity_status() -> AntigravityStatus:
    return _build_agy_bridge().get_status()


@app.get("/api/antigravity/models", response_model=List[AntigravityModelOption])
def api_antigravity_models(refresh: bool = Query(default=False)) -> List[AntigravityModelOption]:
    return _build_agy_bridge().list_available_models(force_refresh=refresh)


@app.get("/api/models")
def api_get_models() -> Dict[str, Any]:
    models = load_models_config()
    env_status, env_masked, env_base_urls = _env_api_meta(models)
    agent_ids = [a.id for a in models.agents]
    growth = memory_store.load_character_growth(agent_ids)
    growth_prompt_blocks = {
        aid: build_growth_prompt_block(growth.profiles.get(aid)) for aid in agent_ids
    }
    return {
        "models": models.model_dump(mode="json"),
        "env_key_status": env_status,
        "env_key_masked": env_masked,
        "env_base_urls": env_base_urls,
        "default_prompts": {
            "agent_global_directive": DEFAULT_AGENT_GLOBAL_DIRECTIVE,
            "screenwriter_system_prompt": DEFAULT_SCREENWRITER_SYSTEM_PROMPT,
            "co_director_system_prompt": DEFAULT_CO_DIRECTOR_SYSTEM_PROMPT,
        },
        "character_growth": growth.model_dump(mode="json"),
        "growth_prompt_blocks": growth_prompt_blocks,
        "awareness_stages": AWARENESS_STAGE_SPECS,
    }


class ModelApiSecretsUpdateRequest(BaseModel):
    api_keys: Dict[str, str] = Field(default_factory=dict)
    clear_api_keys: List[str] = Field(default_factory=list)
    base_urls: Dict[str, str] = Field(default_factory=dict)


@app.put("/api/models/secrets")
def api_save_model_secrets(req: ModelApiSecretsUpdateRequest) -> Dict[str, Any]:
    """
    Safely persists user-edited API Keys & synced Base URLs into project `.env`
    (never writing raw API keys into Git-tracked `config/models.yaml`), and immediately
    refreshes in-process `os.environ`.
    """
    models = load_models_config()
    by_id = {a.id: a for a in models.agents}
    updates: Dict[str, Optional[str]] = {}

    for aid in req.clear_api_keys:
        ag = by_id.get(aid)
        if ag and ag.api_key_env:
            updates[ag.api_key_env] = None

    for aid, raw_key in req.api_keys.items():
        ag = by_id.get(aid)
        key_val = (raw_key or "").strip()
        if ag and key_val:
            env_name = (ag.api_key_env or f"{aid.upper()}_API_KEY").strip()
            updates[env_name] = key_val

    for aid, raw_url in req.base_urls.items():
        ag = by_id.get(aid)
        if ag and ag.base_url_env:
            url_val = (raw_url or "").strip()
            updates[ag.base_url_env] = url_val if url_val else None

    if updates:
        upsert_env_vars(updates)

    env_status, env_masked, env_base_urls = _env_api_meta(models)
    return {
        "updated_vars": list(updates.keys()),
        "env_key_status": env_status,
        "env_key_masked": env_masked,
        "env_base_urls": env_base_urls,
    }


class ModelConnectivityRequest(BaseModel):
    target_type: Literal["agent", "agy_module", "agy_default"] = "agent"
    agent_id: Optional[str] = None
    module_key: Optional[str] = None
    # Optional live unsaved form overrides so users can verify BEFORE clicking Save
    provider: Optional[str] = None
    primary_model: Optional[str] = None
    fallback_model: Optional[str] = None
    default_base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    api_key_override: Optional[str] = None
    base_url_env: Optional[str] = None
    agy_model: Optional[str] = None
    cli_binary: Optional[str] = None
    effort: Optional[str] = None
    test_fallback: bool = False
    timeout_seconds: int = Field(default=25, ge=5, le=120)


class ModelConnectivityResult(BaseModel):
    ok: bool
    target_id: str
    target_name: str
    channel: Literal["openai_compatible", "antigravity_cli"]
    model_tested: str
    endpoint: str = ""
    route_mode: str = ""
    latency_ms: int = 0
    reply_preview: str = ""
    error_detail: Optional[str] = None
    used_fallback: bool = False
    checked_at: str


class ModelConnectivityBatchRequest(BaseModel):
    models_override: Optional[ModelsConfig] = None
    api_keys_override: Dict[str, str] = Field(default_factory=dict)
    include_agy_default: bool = True
    timeout_seconds: int = Field(default=25, ge=5, le=120)


class ModelConnectivityBatchResponse(BaseModel):
    total: int
    ok_count: int
    fail_count: int
    results: List[ModelConnectivityResult]


def _run_single_connectivity_probe(
    req: ModelConnectivityRequest,
    models_cfg: Optional[ModelsConfig] = None,
) -> ModelConnectivityResult:
    load_project_env()
    models = models_cfg or load_models_config()
    agy_cfg = models.antigravity_subscription
    now_iso = datetime.now(timezone.utc).isoformat()

    bridge = AntigravityBridge(
        cli_binary=(req.cli_binary if req.cli_binary is not None else agy_cfg.cli_binary),
        model=(req.agy_model if (req.target_type == "agy_default" and req.agy_model is not None) else agy_cfg.model),
        effort=(req.effort if req.effort is not None else agy_cfg.effort),
        timeout_seconds=max(req.timeout_seconds, agy_cfg.timeout_seconds),
        enabled_modules=dict(agy_cfg.enabled_modules),
        module_models=dict(agy_cfg.module_models),
    )

    if req.target_type == "agy_default":
        res = probe_agy_connectivity(
            bridge,
            model_override=req.agy_model or "",
            module_name=None,
            timeout=req.timeout_seconds,
        )
        return ModelConnectivityResult(
            ok=bool(res["ok"]),
            target_id="agy_default",
            target_name="Antigravity 全局默认订阅",
            channel="antigravity_cli",
            model_tested=str(res["model_tested"]),
            endpoint=str(res["endpoint"]),
            latency_ms=int(res["latency_ms"]),
            reply_preview=str(res["reply_preview"]),
            error_detail=res["error_detail"],
            checked_at=now_iso,
        )

    if req.target_type == "agy_module":
        mod_key = (req.module_key or "akasha").strip()
        if req.agy_model is not None:
            bridge.module_models[mod_key] = req.agy_model
        res = probe_agy_connectivity(
            bridge,
            model_override=req.agy_model or "",
            module_name=mod_key,
            timeout=req.timeout_seconds,
        )
        return ModelConnectivityResult(
            ok=bool(res["ok"]),
            target_id=f"agy_module:{mod_key}",
            target_name=f"AGY 模块 ({mod_key})",
            channel="antigravity_cli",
            model_tested=str(res["model_tested"]),
            endpoint=str(res["endpoint"]),
            latency_ms=int(res["latency_ms"]),
            reply_preview=str(res["reply_preview"]),
            error_detail=res["error_detail"],
            checked_at=now_iso,
        )

    # Default: resident agent connectivity probe
    ag = next((a for a in models.agents if a.id == req.agent_id), None)
    if ag is None:
        raise HTTPException(status_code=404, detail=f"未找到角色模型配置：'{req.agent_id}'")

    provider = (req.provider if req.provider is not None else ag.provider) or "openai_compatible"
    if provider == "antigravity_cli":
        eff_agy_model = (req.agy_model if req.agy_model is not None else ag.agy_model) or ag.primary_model
        res = probe_agy_connectivity(
            bridge,
            model_override=eff_agy_model,
            module_name="sandbox_agents",
            timeout=req.timeout_seconds,
        )
        return ModelConnectivityResult(
            ok=bool(res["ok"]),
            target_id=ag.id,
            target_name=ag.name,
            channel="antigravity_cli",
            model_tested=str(res["model_tested"]),
            endpoint=str(res["endpoint"]),
            latency_ms=int(res["latency_ms"]),
            reply_preview=str(res["reply_preview"]),
            error_detail=res["error_detail"],
            checked_at=now_iso,
        )

    api_key_env = (req.api_key_env if req.api_key_env is not None else ag.api_key_env).strip()
    base_url_env = (req.base_url_env if req.base_url_env is not None else ag.base_url_env).strip()
    override_url = (req.default_base_url or "").strip() if req.default_base_url is not None else ""
    model_name = (
        (req.fallback_model if req.fallback_model is not None else ag.fallback_model)
        if req.test_fallback
        else (req.primary_model if req.primary_model is not None else ag.primary_model)
    ).strip()

    api_key = (req.api_key_override or "").strip() or (os.environ.get(api_key_env, "").strip() if api_key_env else "")
    # Prioritize live unsaved Base URL typed in the UI over stale .env override
    base_url = override_url or (os.environ.get(base_url_env, "").strip() if base_url_env else "") or ag.default_base_url.strip()

    if not api_key:
        return ModelConnectivityResult(
            ok=False,
            target_id=ag.id,
            target_name=ag.name,
            channel="openai_compatible",
            model_tested=model_name or "(未配置)",
            endpoint=base_url,
            latency_ms=0,
            reply_preview="",
            error_detail=f"未在 .env 检测到 {api_key_env or 'API_KEY'}，请先补充有效密钥",
            used_fallback=req.test_fallback,
            checked_at=now_iso,
        )

    res = probe_openai_compat_connectivity(
        base_url=base_url,
        api_key=api_key,
        model=model_name,
        timeout=float(req.timeout_seconds),
    )
    return ModelConnectivityResult(
        ok=bool(res["ok"]),
        target_id=ag.id,
        target_name=ag.name,
        channel="openai_compatible",
        model_tested=model_name,
        endpoint=str(res["endpoint"]),
        route_mode=str(res.get("route_mode") or ""),
        latency_ms=int(res["latency_ms"]),
        reply_preview=str(res["reply_preview"]),
        error_detail=res["error_detail"],
        used_fallback=req.test_fallback,
        checked_at=now_iso,
    )


@app.post("/api/models/test", response_model=ModelConnectivityResult)
def api_test_model_connectivity(req: ModelConnectivityRequest) -> ModelConnectivityResult:
    return _run_single_connectivity_probe(req)


@app.post("/api/models/test-all", response_model=ModelConnectivityBatchResponse)
def api_test_all_models_connectivity(
    req: ModelConnectivityBatchRequest,
) -> ModelConnectivityBatchResponse:
    models = req.models_override or load_models_config()
    api_reqs: List[ModelConnectivityRequest] = []
    agy_reqs: List[ModelConnectivityRequest] = []

    if req.include_agy_default:
        agy_reqs.append(
            ModelConnectivityRequest(
                target_type="agy_default",
                timeout_seconds=req.timeout_seconds,
            )
        )

    for ag in models.agents:
        item = ModelConnectivityRequest(
            target_type="agent",
            agent_id=ag.id,
            provider=ag.provider,
            primary_model=ag.primary_model,
            fallback_model=ag.fallback_model,
            default_base_url=ag.default_base_url,
            api_key_env=ag.api_key_env,
            api_key_override=req.api_keys_override.get(ag.id),
            base_url_env=ag.base_url_env,
            agy_model=ag.agy_model,
            timeout_seconds=req.timeout_seconds,
        )
        if ag.provider == "antigravity_cli":
            agy_reqs.append(item)
        else:
            api_reqs.append(item)

    results_by_id: Dict[str, ModelConnectivityResult] = {}

    # Probe external OpenAI-compatible endpoints concurrently for snappy UX
    if api_reqs:
        with ThreadPoolExecutor(max_workers=min(6, len(api_reqs))) as pool:
            fut_map = {
                pool.submit(_run_single_connectivity_probe, item, models): item for item in api_reqs
            }
            for fut in as_completed(fut_map):
                r = fut.result()
                results_by_id[r.target_id] = r

    # Probe Antigravity CLI targets sequentially so subprocesses never contend
    for item in agy_reqs:
        r = _run_single_connectivity_probe(item, models)
        results_by_id[r.target_id] = r

    ordered: List[ModelConnectivityResult] = []
    if req.include_agy_default and "agy_default" in results_by_id:
        ordered.append(results_by_id["agy_default"])
    for ag in models.agents:
        if ag.id in results_by_id:
            ordered.append(results_by_id[ag.id])

    ok_cnt = sum(1 for r in ordered if r.ok)
    return ModelConnectivityBatchResponse(
        total=len(ordered),
        ok_count=ok_cnt,
        fail_count=len(ordered) - ok_cnt,
        results=ordered,
    )


@app.put("/api/models")
def api_save_models(cfg: ModelsConfig) -> Dict[str, Any]:
    # Guard against stale browser pages (loaded before a new agent was added server-side)
    # silently dropping agents: keep any existing agent missing from the submitted payload.
    try:
        incoming_ids = {a.id for a in cfg.agents}
        missing = [a for a in load_models_config().agents if a.id not in incoming_ids]
        if missing:
            cfg.agents = list(cfg.agents) + missing
    except Exception:
        pass
    saved = save_models_config(cfg)
    # Keep `.env` `<AGENT>_BASE_URL` aligned with UI-saved `default_base_url` when already present in `.env`,
    # so editing Base URL in the UI ALWAYS takes effect instead of being silently shadowed by old `.env`!
    load_project_env()
    url_sync: Dict[str, Optional[str]] = {}
    for ag in saved.agents:
        if ag.provider != "antigravity_cli" and ag.base_url_env:
            if os.environ.get(ag.base_url_env, "").strip() and ag.default_base_url.strip():
                url_sync[ag.base_url_env] = ag.default_base_url.strip()
    if url_sync:
        upsert_env_vars(url_sync)

    fresh_bridge = _build_agy_bridge()
    # Hot-reload active sessions so newly chosen models AND edited personas/prompts apply immediately
    for ctrl in active_sessions.values():
        ctrl.models_cfg = saved
        ctrl.agents_by_id = {a.id: a for a in saved.agents}
        ctrl.all_agent_ids = [a.id for a in saved.agents]
        ctrl.active_agents_cfg = [
            ctrl.agents_by_id[aid] for aid in ctrl.agent_ids if aid in ctrl.agents_by_id
        ]
        ctrl.agy_bridge = fresh_bridge
        ctrl.showrunner.config = saved.showrunner
        ctrl.showrunner.agy_bridge = fresh_bridge
        for a in saved.agents:
            if a.id in ctrl.session.agents:
                ctrl.session.agents[a.id].name = a.name
                ctrl.session.agents[a.id].archetype = a.archetype
    env_status, env_masked, env_base_urls = _env_api_meta(saved)
    return {
        "models": saved.model_dump(mode="json"),
        "env_key_status": env_status,
        "env_key_masked": env_masked,
        "env_base_urls": env_base_urls,
        "antigravity_status": fresh_bridge.get_status().model_dump(mode="json"),
    }


@app.get("/api/bootstrap")
def bootstrap_state() -> Dict[str, Any]:
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    stages = list_stages()
    economy = load_economy_config()
    season = memory_store.load_season_state(agent_ids)
    relationships = memory_store.load_relationships(agent_ids)
    character_growth = memory_store.load_character_growth(agent_ids)
    journals = memory_store.load_journals()
    agy_status = _build_agy_bridge().get_status()
    disk_latest, saved_sessions = memory_store.list_saved_sessions()
    effective_latest = latest_session_id or disk_latest
    return {
        "models": models.model_dump(mode="json"),
        "stages": [s.model_dump(mode="json") for s in stages],
        "economy": economy.model_dump(mode="json"),
        "season": season.model_dump(mode="json"),
        "relationships": relationships.model_dump(mode="json"),
        "character_growth": character_growth.model_dump(mode="json"),
        "awareness_stages": AWARENESS_STAGE_SPECS,
        "journals": [j.model_dump(mode="json") for j in journals],
        "director_presets": DIRECTOR_PRESET_PROMPTS,
        "antigravity_status": agy_status.model_dump(mode="json"),
        "latest_session_id": effective_latest,
        "saved_sessions": saved_sessions,
    }


# ---------- Session & Five-Act Control Room APIs ----------

@app.get("/api/sessions")
def list_sessions() -> Dict[str, Any]:
    disk_latest, saved_sessions = memory_store.list_saved_sessions()
    return {
        "latest_session_id": latest_session_id or disk_latest,
        "sessions": saved_sessions,
    }


@app.post("/api/sessions", response_model=EpisodeSessionState)
def create_session(req: CreateSessionRequest) -> EpisodeSessionState:
    global latest_session_id
    target_sid = req.stage_id
    if not target_sid:
        available = list_stages()
        if not available:
            raise HTTPException(status_code=404, detail="No stages available")
        playable = [s for s in available if s.valid_actions_map]
        target_sid = (playable[0] if playable else available[0]).stage_id
    try:
        stage = load_stage(target_sid)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    models = load_models_config()
    economy = load_economy_config()
    ctrl = EpisodeController(
        stage=stage,
        models_cfg=models,
        economy=economy,
        memory_store=memory_store,
        execution_mode=req.execution_mode,
        use_antigravity=req.use_antigravity,
        agy_bridge=_build_agy_bridge(),
        seed=req.seed,
        spotlight_agents=req.spotlight_agents,
        persist_outputs=True,
    )
    sid = ctrl.session.session_id
    active_sessions[sid] = ctrl
    _persist_ctrl(ctrl)
    return ctrl.session


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str) -> Dict[str, Any]:
    global latest_session_id
    active_sessions.pop(session_id, None)
    new_latest = memory_store.delete_saved_session(session_id)
    if latest_session_id == session_id:
        latest_session_id = new_latest
    _, remaining = memory_store.list_saved_sessions()
    return {
        "deleted": True,
        "session_id": session_id,
        "latest_session_id": latest_session_id or new_latest,
        "sessions": remaining,
    }


@app.get("/api/sessions/{session_id}", response_model=EpisodeSessionState)
def get_session(
    session_id: str,
    perspective: Optional[str] = Query(default="god", description="'god' or specific agent_id"),
) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    return filter_session_for_perspective(ctrl.session, perspective)


@app.get("/api/sessions/{session_id}/export")
def export_session(
    session_id: str,
    format: str = Query(default="markdown", pattern="^(markdown|md|csv|json)$"),
) -> Response:
    ctrl = _get_ctrl(session_id)
    safe_ep = f"ep{ctrl.session.episode_number:02d}_{ctrl.session.session_id}"
    if format in ("markdown", "md"):
        content = build_storyboard_markdown(ctrl.session, ctrl.stage)
        filename = f"{safe_ep}_storyboard.md"
        media_type = "text/markdown; charset=utf-8"
    elif format == "csv":
        content = build_storyboard_csv(ctrl.session, ctrl.stage)
        filename = f"{safe_ep}_shots.csv"
        media_type = "text/csv; charset=utf-8"
    else:
        content = build_structured_json(ctrl.session, ctrl.stage)
        filename = f"{safe_ep}_trace.json"
        media_type = "application/json; charset=utf-8"

    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}"
        },
    )


@app.post("/api/sessions/{session_id}/step", response_model=EpisodeSessionState)
def step_session(
    session_id: str,
    perspective: Optional[str] = Query(default="god"),
) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    ctrl.step_once()
    _persist_ctrl(ctrl)
    return filter_session_for_perspective(ctrl.session, perspective)


@app.post("/api/sessions/{session_id}/round", response_model=EpisodeSessionState)
def run_round(
    session_id: str,
    perspective: Optional[str] = Query(default="god"),
) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    ctrl.run_mini_round()
    _persist_ctrl(ctrl)
    return filter_session_for_perspective(ctrl.session, perspective)


@app.post("/api/sessions/{session_id}/run-all", response_model=EpisodeSessionState)
def run_all(
    session_id: str,
    perspective: Optional[str] = Query(default="god"),
) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    ctrl.run_to_completion()
    _persist_ctrl(ctrl)
    return filter_session_for_perspective(ctrl.session, perspective)


@app.post("/api/sessions/{session_id}/reroll", response_model=EpisodeSessionState)
def reroll_last(
    session_id: str,
    perspective: Optional[str] = Query(default="god"),
) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    try:
        ctrl.reroll_last_step()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _persist_ctrl(ctrl)
    return filter_session_for_perspective(ctrl.session, perspective)


# ---------- Director Override API (Fairness Firewalled) ----------

@app.post("/api/sessions/{session_id}/director/spotlight", response_model=EpisodeSessionState)
def update_spotlight(session_id: str, req: SpotlightUpdateRequest) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    try:
        if req.agent_id is not None:
            res = ctrl.toggle_spotlight(req.agent_id)
            _persist_ctrl(ctrl)
            return res
        if req.spotlight_agents is not None:
            res = ctrl.set_spotlights(req.spotlight_agents)
            _persist_ctrl(ctrl)
            return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return ctrl.session


@app.post("/api/sessions/{session_id}/director/note")
def inject_note(session_id: str, req: DirectorNoteRequest) -> Dict[str, Any]:
    ctrl = _get_ctrl(session_id)
    note = ctrl.inject_director_note(req.text, req.preset_tag)
    _persist_ctrl(ctrl)
    return {
        "note": note.model_dump(mode="json"),
        "pending_notes": [n.model_dump(mode="json") for n in ctrl.session.director_override.pending_notes],
    }


@app.post("/api/sessions/{session_id}/director/auto-pause", response_model=EpisodeSessionState)
def toggle_auto_pause(session_id: str, req: AutoPauseRequest) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    res = ctrl.set_auto_pause(req.enabled)
    _persist_ctrl(ctrl)
    return res


@app.post("/api/sessions/{session_id}/execution-mode", response_model=EpisodeSessionState)
def update_execution_mode(
    session_id: str,
    req: ExecutionModeRequest,
    perspective: Optional[str] = Query(default="god"),
) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    ctrl.set_execution_mode(req.execution_mode)
    _persist_ctrl(ctrl)
    return filter_session_for_perspective(ctrl.session, perspective)


@app.post("/api/sessions/{session_id}/co-director/suggest", response_model=CoDirectorAdvice)
def api_co_director_suggest(session_id: str, req: CoDirectorRequest) -> CoDirectorAdvice:
    ctrl = _get_ctrl(session_id)
    return generate_co_director_advice(
        session=ctrl.session,
        relationships=ctrl.relationships,
        agy_bridge=ctrl.agy_bridge,
        director_goal=req.director_goal,
    )


@app.post("/api/sessions/{session_id}/bookmarks", response_model=EpisodeSessionState)
def toggle_bookmark(session_id: str, req: BookmarkRequest) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    try:
        res = ctrl.toggle_bookmark(req.event_id, req.tag, req.note)
        _persist_ctrl(ctrl)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---------- Snapshots & What-If Branching ----------

@app.get("/api/sessions/{session_id}/snapshots", response_model=List[SnapshotMeta])
def get_snapshots(session_id: str) -> List[SnapshotMeta]:
    ctrl = _get_ctrl(session_id)
    return ctrl.list_snapshots()


@app.post("/api/sessions/{session_id}/snapshots", response_model=SnapshotMeta)
def create_snapshot(session_id: str, req: SnapshotCreateRequest) -> SnapshotMeta:
    ctrl = _get_ctrl(session_id)
    meta = ctrl.save_snapshot(req.label, req.branch_name)
    _persist_ctrl(ctrl)
    return meta


@app.post("/api/sessions/{session_id}/snapshots/restore", response_model=EpisodeSessionState)
def restore_snapshot(session_id: str, req: SnapshotRestoreRequest) -> EpisodeSessionState:
    ctrl = _get_ctrl(session_id)
    try:
        res = ctrl.restore_snapshot(req.snapshot_id, req.new_branch_name)
        _persist_ctrl(ctrl)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---------- Stage Workbench APIs ----------

@app.get("/api/stages", response_model=List[StageConfig])
def api_list_stages() -> List[StageConfig]:
    return list_stages()


@app.post("/api/stages")
def api_create_blank_stage(req: StageCreateBlankRequest) -> Dict[str, Any]:
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    stage = build_blank_stage(req, agent_ids)
    saved = save_stage(stage)
    report = validate_stage(saved, agent_ids)
    return {
        "stage": saved.model_dump(mode="json"),
        "raw_yaml": load_stage_raw_yaml(saved.stage_id),
        "validation": report.model_dump(mode="json"),
    }


@app.delete("/api/stages/{stage_id}")
def api_delete_stage(stage_id: str) -> Dict[str, Any]:
    try:
        delete_stage(stage_id)
        memory_store.delete_workbench_chat(stage_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"deleted": True, "stage_id": stage_id, "remaining_stages": [s.stage_id for s in list_stages()]}


@app.get("/api/stages/{stage_id}")
def api_get_stage(stage_id: str) -> Dict[str, Any]:
    try:
        stage = load_stage(stage_id)
        raw_yaml = load_stage_raw_yaml(stage_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    models = load_models_config()
    report = validate_stage(stage, [a.id for a in models.agents])
    return {
        "stage": stage.model_dump(mode="json"),
        "raw_yaml": raw_yaml,
        "validation": report.model_dump(mode="json"),
    }


@app.put("/api/stages/{stage_id}")
def api_save_stage(stage_id: str, stage: StageConfig) -> Dict[str, Any]:
    if stage.stage_id != stage_id:
        stage.stage_id = stage_id
    saved = save_stage(stage)
    models = load_models_config()
    report = validate_stage(saved, [a.id for a in models.agents])
    return {
        "stage": saved.model_dump(mode="json"),
        "raw_yaml": load_stage_raw_yaml(saved.stage_id),
        "validation": report.model_dump(mode="json"),
    }


@app.post("/api/stages/yaml")
def api_save_stage_yaml(req: StageYamlSaveRequest) -> Dict[str, Any]:
    try:
        saved = save_stage_from_yaml(req.raw_yaml)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"YAML 解析或校验失败：{exc}")
    models = load_models_config()
    report = validate_stage(saved, [a.id for a in models.agents])
    return {
        "stage": saved.model_dump(mode="json"),
        "raw_yaml": load_stage_raw_yaml(saved.stage_id),
        "validation": report.model_dump(mode="json"),
    }


class WorkbenchChatSaveRequest(BaseModel):
    messages: List[Dict[str, Any]] = Field(default_factory=list)


@app.get("/api/workbench/chats/{stage_id}")
def api_get_workbench_chat(stage_id: str) -> Dict[str, Any]:
    return {
        "stage_id": stage_id,
        "messages": memory_store.load_workbench_chat(stage_id),
    }


@app.put("/api/workbench/chats/{stage_id}")
def api_save_workbench_chat(stage_id: str, req: WorkbenchChatSaveRequest) -> Dict[str, Any]:
    saved = memory_store.save_workbench_chat(stage_id, req.messages)
    return {
        "stage_id": stage_id,
        "messages": saved,
    }


@app.delete("/api/workbench/chats/{stage_id}")
def api_delete_workbench_chat(stage_id: str) -> Dict[str, Any]:
    memory_store.delete_workbench_chat(stage_id)
    return {"stage_id": stage_id, "cleared": True}


@app.post("/api/workbench/chat", response_model=ScreenwriterChatResponse)
def api_workbench_chat(req: ScreenwriterChatRequest) -> ScreenwriterChatResponse:
    return chat_with_master_screenwriter(req, _build_agy_bridge())


@app.get("/api/workbench/uploads/{filename}")
def api_get_workbench_upload(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name:
        raise HTTPException(status_code=400, detail="Invalid filename")
    fpath = WORKBENCH_UPLOADS_DIR / safe_name
    if not fpath.exists() or not fpath.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(fpath)


@app.post("/api/workbench/preflight", response_model=StagePreflightResponse)
def api_workbench_preflight(req: StagePreflightRequest) -> StagePreflightResponse:
    return run_stage_preflight_audit(req.stage, runs=req.runs)


@app.post("/api/workbench/playtest", response_model=ScreenwriterChatResponse)
def api_workbench_playtest(req: StagePlaytestRequest) -> ScreenwriterChatResponse:
    models = load_models_config()
    val = validate_stage(req.stage, [a.id for a in models.agents])
    prompt_msg = (
        "请结合刚完成的沙盒试跑战报，深入总结这个剧本的优缺点、哪些陷阱或暗线没发挥出效果，"
        + (
            "并直接按你的改进意见输出一版升级后的完整剧本草案！"
            if req.auto_revise
            else "并按优先级给出具体的改进意见（精确到线索、陷阱和暗线怎么改）。"
        )
    )
    return chat_with_master_screenwriter(
        ScreenwriterChatRequest(
            message=prompt_msg,
            current_stage=req.stage,
            current_validation=val,
            force_draft=req.auto_revise,
            run_playtest=True,
            playtest_runs=req.runs,
            playtest_use_agy=req.use_agy_actors,
        ),
        _build_agy_bridge(),
    )


@app.post("/api/stages/generate")
def api_generate_stage(req: StageGenerateRequest) -> Dict[str, Any]:
    res: StageGenerateResponse = generate_stage_blueprint(req, _build_agy_bridge())
    stage = res.stage
    if req.save_immediately:
        stage = save_stage(stage)
        raw_yaml = load_stage_raw_yaml(stage.stage_id)
    else:
        raw_yaml = stage_to_clean_yaml(stage)

    return {
        "stage": stage.model_dump(mode="json"),
        "raw_yaml": raw_yaml,
        "validation": res.validation.model_dump(mode="json"),
        "source": res.source,
        "notice": res.notice,
    }


@app.post("/api/stages/{stage_id}/validate", response_model=StageValidationReport)
def api_validate_stage(stage_id: str) -> StageValidationReport:
    try:
        stage = load_stage(stage_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    models = load_models_config()
    return validate_stage(stage, [a.id for a in models.agents])


@app.get("/api/stages/{stage_id}/export")
def api_export_stage(
    stage_id: str,
    format: str = Query(default="json", pattern="^(json|yaml)$"),
) -> Response:
    try:
        stage = load_stage(stage_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    if format == "yaml":
        content = stage_to_clean_yaml(stage)
        filename = f"{stage.stage_id}.yaml"
        media_type = "text/yaml; charset=utf-8"
    else:
        content = stage.model_dump_json(indent=2)
        filename = f"{stage.stage_id}.json"
        media_type = "application/json; charset=utf-8"
    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}"
        },
    )


# ---------- Memory & Relationship Graph APIs ----------

@app.get("/api/memory")
def api_get_memory() -> Dict[str, Any]:
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    return {
        "season": memory_store.load_season_state(agent_ids).model_dump(mode="json"),
        "relationships": memory_store.load_relationships(agent_ids).model_dump(mode="json"),
        "character_growth": memory_store.load_character_growth(agent_ids).model_dump(mode="json"),
        "awareness_stages": AWARENESS_STAGE_SPECS,
        "journals": [j.model_dump(mode="json") for j in memory_store.load_journals()],
        "agents": [a.model_dump(mode="json") for a in models.agents],
    }


@app.put("/api/memory/growth/{agent_id}", response_model=CharacterGrowthState)
def api_update_character_growth(agent_id: str, req: GrowthProfilePatchRequest) -> CharacterGrowthState:
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    if agent_id not in agent_ids:
        raise HTTPException(status_code=404, detail=f"Unknown agent_id '{agent_id}'")

    state = memory_store.load_character_growth(agent_ids)
    prof = state.profiles[agent_id]
    if req.awareness_stage is not None:
        if req.reset_facts_to_stage_default:
            prof = apply_manual_awareness_stage(prof, req.awareness_stage)
        else:
            prof.awareness_stage = req.awareness_stage
            prof.awareness_label = get_awareness_spec(req.awareness_stage)["label"]
    if req.episodes_experienced is not None:
        prof.episodes_experienced = req.episodes_experienced
    if req.known_world_facts is not None:
        prof.known_world_facts = [x.strip() for x in req.known_world_facts if x.strip()]
    if req.evolved_traits is not None:
        prof.evolved_traits = [x.strip() for x in req.evolved_traits if x.strip()]
    if req.persona_evolution_summary is not None:
        prof.persona_evolution_summary = req.persona_evolution_summary.strip()
    if req.risk_tendency_delta is not None:
        prof.risk_tendency_delta = round(req.risk_tendency_delta, 3)
    if req.blunder_proneness_delta is not None:
        prof.blunder_proneness_delta = round(req.blunder_proneness_delta, 3)

    saved = memory_store.update_character_growth_profile(agent_ids, prof)
    for ctrl in active_sessions.values():
        ctrl.character_growth = saved
    return saved


@app.post("/api/memory/growth/stage-all", response_model=CharacterGrowthState)
def api_set_all_growth_stage(req: GrowthStageAllRequest) -> CharacterGrowthState:
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    state = memory_store.load_character_growth(agent_ids)
    for aid in agent_ids:
        state.profiles[aid] = apply_manual_awareness_stage(state.profiles[aid], req.awareness_stage)
    saved = memory_store.save_character_growth(state)
    for ctrl in active_sessions.values():
        ctrl.character_growth = saved
    return saved


@app.post("/api/memory/trust", response_model=RelationshipState)
def api_adjust_trust(req: TrustAdjustRequest) -> RelationshipState:
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    if req.source_id not in agent_ids or req.target_id not in agent_ids or req.source_id == req.target_id:
        raise HTTPException(status_code=400, detail="Invalid agent pair for trust adjustment.")
    return memory_store.update_trust_pair(agent_ids, req.source_id, req.target_id, req.new_score)


@app.post("/api/memory/reset")
def api_reset_memory() -> Dict[str, Any]:
    models = load_models_config()
    agent_ids = [a.id for a in models.agents]
    season, rel = memory_store.reset_memory(agent_ids)
    growth = memory_store.load_character_growth(agent_ids)
    for ctrl in active_sessions.values():
        ctrl.season_state = season
        ctrl.relationships = rel
        ctrl.character_growth = growth
    return {
        "season": season.model_dump(mode="json"),
        "relationships": rel.model_dump(mode="json"),
        "character_growth": growth.model_dump(mode="json"),
        "journals": [],
    }


# ---------- Economy & Calibration Lab APIs ----------

@app.get("/api/economy", response_model=EconomyConfig)
def api_get_economy() -> EconomyConfig:
    return load_economy_config()


@app.put("/api/economy", response_model=EconomyConfig)
def api_save_economy(cfg: EconomyConfig) -> EconomyConfig:
    return save_economy_config(cfg)


@app.post("/api/calibration/run", response_model=CalibrationResult)
def api_run_calibration(req: CalibrationRequest) -> CalibrationResult:
    try:
        return run_sandbox_calibration(req)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- Standardized Outputs Listing ----------

@app.get("/api/outputs")
def api_list_outputs() -> Dict[str, Any]:
    ensure_directories()
    episodes: List[Dict[str, Any]] = []
    for ep_dir in sorted(OUTPUTS_DIR.glob("ep*")):
        if not ep_dir.is_dir():
            continue
        episodes.append(
            {
                "episode_dir": ep_dir.name,
                "has_trace": (ep_dir / "episode_trace.json").exists(),
                "has_settlement": (ep_dir / "settlement_report.json").exists(),
                "path": str(ep_dir),
            }
        )
    return {"outputs": episodes}


# Optional static mount when frontend/dist exists
_dist_dir = PROJECT_ROOT / "frontend" / "dist"
if _dist_dir.exists():
    app.mount("/", StaticFiles(directory=str(_dist_dir), html=True), name="frontend")
