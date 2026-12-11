from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field


class AntigravityModelOption(BaseModel):
    id: str
    label: str


class AntigravityStatus(BaseModel):
    available: bool
    binary_path: Optional[str] = None
    model: str = ""
    effort: str = "low"
    install_command_windows: str = "irm https://antigravity.google/cli/install.ps1 | iex"
    login_hint: str = "安装后在终端执行 `agy` 完成 Google 订阅账号登录，即可直接消耗 Antigravity 订阅额度"
    enabled_modules: Dict[str, bool] = Field(
        default_factory=lambda: {
            "akasha": True,
            "sandbox_agents": True,
            "sandbox_pacts": True,
            "journals": True,
            "stage_workbench": True,
            "co_director": True,
        }
    )
    module_models: Dict[str, str] = Field(default_factory=dict)


# Module-level cache for `agy models` so repeated UI loads stay instant
_CACHED_AGY_MODELS: Optional[List[AntigravityModelOption]] = None

_EFFORT_SUFFIXES = ("-low", "-medium", "-high", "-xhigh", "-max")


def _get_isolated_agy_cwd() -> str:
    """
    Returns a dedicated empty directory for invoking `agy` CLI so it skips scanning
    the full project repository on every turn (saves ~5-8 seconds per invocation!).
    Reference images are still explicitly mounted via `--add-dir` when provided.
    """
    empty_dir = Path(tempfile.gettempdir()) / "void_corridor_agy_empty_cwd"
    empty_dir.mkdir(parents=True, exist_ok=True)
    return str(empty_dir)


class AntigravityBridge:
    """
    官方 Antigravity CLI (`agy`) 本地订阅额度桥接器。
    支持全局默认模型、按环节独立指定模型（module_models）以及单角色覆盖模型（override_model），
    并通过 `agy models` 动态拉取订阅账号下全部可用模型清单。
    """

    def __init__(
        self,
        cli_binary: str = "agy",
        model: str = "",
        effort: str = "low",
        timeout_seconds: int = 75,
        enabled_modules: Optional[Dict[str, bool]] = None,
        module_models: Optional[Dict[str, str]] = None,
    ):
        self.cli_binary = os.environ.get("AGY_CLI_PATH", "").strip() or cli_binary
        self.model = os.environ.get("AGY_MODEL", "").strip() or model
        self.effort = os.environ.get("AGY_EFFORT", "").strip() or effort
        self.timeout_seconds = timeout_seconds
        self.enabled_modules = enabled_modules or {
            "akasha": True,
            "sandbox_agents": True,
            "sandbox_pacts": True,
            "journals": True,
            "stage_workbench": True,
            "co_director": True,
        }
        self.module_models = module_models or {}

    def resolve_binary(self) -> Optional[str]:
        if os.path.isabs(self.cli_binary) and Path(self.cli_binary).exists():
            return self.cli_binary

        for cand in (self.cli_binary, "agy.exe", "agy.cmd", "agy"):
            found = shutil.which(cand)
            if found:
                return found

        home = Path.home()
        local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
        extra_candidates = [
            local_app / "agy" / "bin" / "agy.exe",
            local_app / "antigravity" / "bin" / "agy.exe",
            local_app / "Programs" / "Antigravity" / "bin" / "agy.exe",
            local_app / "Programs" / "Antigravity" / "agy.exe",
            home / ".antigravity" / "bin" / "agy.exe",
            home / ".local" / "bin" / "agy.exe",
            home / ".gemini" / "antigravity-cli" / "bin" / "agy.exe",
        ]
        for path in extra_candidates:
            if path.exists():
                return str(path)
        return None

    def resolve_model(self, module_name: str = "", model_override: str = "") -> str:
        """
        Model precedence:
        1. Explicit per-agent / call-site override (`model_override`)
        2. Per-module route (`module_models[module_name]`)
        3. Global default Antigravity model (`self.model`)
        4. Empty string (delegates to `agy` CLI default)
        """
        if model_override and model_override.strip():
            return model_override.strip()
        if module_name:
            mod_m = (self.module_models.get(module_name) or "").strip()
            if mod_m:
                return mod_m
        return self.model.strip()

    def get_status(self) -> AntigravityStatus:
        resolved = self.resolve_binary()
        return AntigravityStatus(
            available=resolved is not None,
            binary_path=resolved,
            model=self.model,
            effort=self.effort,
            enabled_modules=dict(self.enabled_modules),
            module_models=dict(self.module_models),
        )

    def is_available(self) -> bool:
        return self.resolve_binary() is not None

    def is_module_ready(self, module_name: str) -> bool:
        return bool(self.enabled_modules.get(module_name, False)) and self.resolve_binary() is not None

    def list_available_models(self, force_refresh: bool = False) -> List[AntigravityModelOption]:
        """Queries `agy models` to discover all models available under the user's subscription."""
        global _CACHED_AGY_MODELS
        if _CACHED_AGY_MODELS is not None and not force_refresh:
            return _CACHED_AGY_MODELS

        binary = self.resolve_binary()
        if not binary:
            return []

        try:
            proc = subprocess.run(
                [binary, "models"],
                cwd=_get_isolated_agy_cwd(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                check=False,
            )
            if proc.returncode != 0:
                return _CACHED_AGY_MODELS or []

            options: List[AntigravityModelOption] = []
            for raw_line in (proc.stdout or "").splitlines():
                line = raw_line.strip()
                if not line or line.lower().startswith("fetching"):
                    continue
                if "\t" in line:
                    mid, label = line.split("\t", 1)
                    options.append(AntigravityModelOption(id=mid.strip(), label=label.strip()))
                elif " " in line:
                    parts = line.split(None, 1)
                    options.append(AntigravityModelOption(id=parts[0].strip(), label=parts[1].strip()))
            if options:
                _CACHED_AGY_MODELS = options
            return options
        except Exception:
            return _CACHED_AGY_MODELS or []

    def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        timeout: Optional[int] = None,
        module_name: str = "",
        model_override: str = "",
        extra_dirs: Optional[List[str]] = None,
        allow_tool_read: bool = False,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Invokes `agy -p <combined_prompt> --output-format text --disable-slash-commands`.
        When `extra_dirs` / `allow_tool_read` are passed (e.g., pasted reference images),
        grants `--add-dir` + `--dangerously-skip-permissions` so `agy` can visually inspect them via `read_file`.
        Returns (response_text, error_message).
        """
        binary = self.resolve_binary()
        if not binary:
            return None, "未检测到本地 agy CLI（请先安装并登录 Antigravity CLI）"

        combined = (
            f"{system_instruction.strip()}\n\n---\n\n{prompt.strip()}"
            if system_instruction.strip()
            else prompt.strip()
        )

        chosen_model = self.resolve_model(module_name=module_name, model_override=model_override)
        cmd: List[str] = [
            binary,
            "-p",
            combined,
            "--output-format",
            "text",
            "--disable-slash-commands",
        ]
        if chosen_model:
            cmd.extend(["--model", chosen_model])
        # Avoid redundant --effort flag if the chosen model ID already encodes an effort suffix
        if self.effort and not any(chosen_model.lower().endswith(sfx) for sfx in _EFFORT_SUFFIXES):
            cmd.extend(["--effort", self.effort])
        if allow_tool_read or extra_dirs:
            cmd.append("--dangerously-skip-permissions")
        for d in (extra_dirs or []):
            if d and str(d).strip():
                cmd.extend(["--add-dir", str(d).strip()])

        try:
            proc = subprocess.run(
                cmd,
                cwd=_get_isolated_agy_cwd(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.timeout_seconds,
                check=False,
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
                return None, f"agy CLI 返回异常：{err[:240]}"
            out = (proc.stdout or "").strip()
            if not out:
                return None, "agy CLI 返回内容为空"
            return out, None
        except subprocess.TimeoutExpired:
            return None, f"agy CLI 调用超时（>{timeout or self.timeout_seconds}s）"
        except Exception as exc:
            return None, f"agy CLI 调用失败：{exc}"

    def generate_json_with_raw(
        self,
        prompt: str,
        system_instruction: str = "",
        timeout: Optional[int] = None,
        module_name: str = "",
        model_override: str = "",
        extra_dirs: Optional[List[str]] = None,
        allow_tool_read: bool = False,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[str]]:
        strict_sys = (
            (system_instruction.strip() + "\n" if system_instruction.strip() else "")
            + "【输出格式强约束】你必须只输出一个合法的 JSON 对象（UTF-8，勿输出多余解释文字）。"
        )
        raw, err = self.generate_text(
            prompt=prompt,
            system_instruction=strict_sys,
            timeout=timeout,
            module_name=module_name,
            model_override=model_override,
            extra_dirs=extra_dirs,
            allow_tool_read=allow_tool_read,
        )
        if err or not raw:
            return None, raw, err or "empty output"

        try:
            parsed = extract_json_object(raw)
            return parsed, raw, None
        except Exception as exc:
            return None, raw, f"agy JSON 解析失败：{exc}"

    def generate_json(
        self,
        prompt: str,
        system_instruction: str = "",
        timeout: Optional[int] = None,
        module_name: str = "",
        model_override: str = "",
        extra_dirs: Optional[List[str]] = None,
        allow_tool_read: bool = False,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        parsed, _raw, err = self.generate_json_with_raw(
            prompt=prompt,
            system_instruction=system_instruction,
            timeout=timeout,
            module_name=module_name,
            model_override=model_override,
            extra_dirs=extra_dirs,
            allow_tool_read=allow_tool_read,
        )
        return parsed, err


def extract_json_object(raw: str) -> Dict[str, Any]:
    """Robustly extracts the first JSON object from plain text or fenced markdown."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        return json.loads(fence.group(1))

    if text.startswith("{") and text.endswith("}"):
        return json.loads(text)

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start : end + 1])

    raise ValueError("未找到合法的 JSON 对象边界")
