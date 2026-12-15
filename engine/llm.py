"""Local Ollama LLM client optimized for 8 GB RAM systems."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from typing import Any

import requests

import config

logger = logging.getLogger("moneystories.llm")


class OllamaUnavailableError(RuntimeError):
    """Raised when the local Ollama runtime or configured model is unavailable."""


class OllamaClient:
    """Thin, memory-safe wrapper around Ollama's local REST API."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_sec: int | None = None,
    ) -> None:
        self.base_url = (base_url or config.DEFAULT_SETTINGS["ollama_base_url"]).rstrip("/")
        self.model = model or config.DEFAULT_SETTINGS["ollama_model"]
        self.last_used_model = self.model
        self.timeout_sec = timeout_sec or config.OLLAMA_TIMEOUT_SEC
        self._force_cpu = False
        self._active_model: str | None = None
        self._session = requests.Session()
        if any(host in self.base_url for host in ("127.0.0.1", "localhost", "::1")):
            # Never route local Ollama requests through an HTTP_PROXY env var
            self._session.trust_env = False

    def check_health(self, auto_start: bool = False) -> dict[str, Any]:
        """Inspect Ollama binary, service connectivity, and model readiness."""
        ollama_bin = config.find_ollama()
        result: dict[str, Any] = {
            "installed": bool(ollama_bin),
            "binary_path": ollama_bin or "",
            "running": False,
            "models": [],
            "configured_model": self.model,
            "model_ready": False,
            "error": "",
            "fix_hint": "",
        }

        if not ollama_bin:
            result["error"] = "Ollama is not installed or not found on this PC."
            result["fix_hint"] = (
                "Install Ollama from https://ollama.com/download/windows or run: "
                "winget install Ollama.Ollama"
            )
            return result

        try:
            resp = self._session.get(f"{self.base_url}/api/tags", timeout=4)
            resp.raise_for_status()
            result["running"] = True
            data = resp.json()
            models = [str(m.get("name", "")) for m in data.get("models", []) if m.get("name")]
            result["models"] = models
            base_target = self.model.split(":")[0]
            result["model_ready"] = any(
                m == self.model or m.startswith(f"{self.model}-") or m.split(":")[0] == base_target
                for m in models
            )
            if not result["model_ready"]:
                result["error"] = f"Ollama is running, but model '{self.model}' is not downloaded."
                result["fix_hint"] = f"Run: ollama pull {self.model}"
            return result
        except requests.RequestException as exc:
            if auto_start:
                if self.start_server():
                    return self.check_health(auto_start=False)
            result["error"] = f"Cannot connect to Ollama at {self.base_url}: {exc}"
            result["fix_hint"] = "Start Ollama app or run 'ollama serve' in a terminal."
            return result

    def start_server(self) -> bool:
        """Attempt to launch 'ollama serve' in the background if installed."""
        ollama_bin = config.find_ollama()
        if not ollama_bin:
            return False
        try:
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            env = os.environ.copy()
            env.setdefault("OLLAMA_MAX_LOADED_MODELS", "1")
            env.setdefault("OLLAMA_FLASH_ATTENTION", "1")
            subprocess.Popen(
                [ollama_bin, "serve"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                creationflags=creation_flags,
            )
            for _ in range(10):
                time.sleep(0.7)
                try:
                    r = self._session.get(f"{self.base_url}/api/tags", timeout=2)
                    if r.status_code == 200:
                        return True
                except requests.RequestException:
                    continue
        except Exception as exc:
            logger.warning("Failed to auto-start Ollama server: %s", exc)
        return False

    def unload_model(self, model_name: str | None = None) -> None:
        """Unload model from RAM/VRAM immediately after AI generation completes."""
        target = model_name or self.last_used_model or self.model
        try:
            self._session.post(
                f"{self.base_url}/api/generate",
                json={"model": target, "prompt": "", "keep_alive": 0},
                timeout=5,
            )
        except requests.RequestException:
            pass

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.35,
        num_ctx: int = 3072,
        unload_after: bool = False,
        max_retries: int = 3,
    ) -> dict[str, Any]:
        """Call Ollama /api/chat expecting valid JSON output with automatic CPU fallback."""
        health = self.check_health(auto_start=True)
        if not health["running"]:
            raise OllamaUnavailableError(f"{health['error']} Fix: {health['fix_hint']}")
        if not health["model_ready"]:
            raise OllamaUnavailableError(f"{health['error']} Fix: {health['fix_hint']}")

        effective_model = self._active_model or self.model
        options: dict[str, Any] = {
            "temperature": temperature,
            "num_ctx": num_ctx if not self._force_cpu else min(num_ctx, 2048),
            "num_predict": 1100,
            "repeat_penalty": 1.05,
        }
        if self._force_cpu:
            options["num_gpu"] = 0

        payload: dict[str, Any] = {
            "model": effective_model,
            "stream": False,
            "format": "json",
            "keep_alive": "0" if unload_after else "90s",
            "options": options,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        last_error: Exception | None = None
        installed_models: list[str] = list(health.get("models") or [])
        oom_fallbacks = [m for m in ("qwen2.5:3b", "qwen2.5:1.5b", "gemma3:1b") if m in installed_models and m != effective_model]
        switched_to_cpu = self._force_cpu

        for attempt in range(1, max_retries + 2):
            try:
                resp = self._session.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                    timeout=self.timeout_sec,
                )
                if resp.status_code >= 400:
                    err_body = resp.text
                    lower_err = err_body.lower()
                    is_oom = any(
                        k in lower_err
                        for k in (
                            "cudamalloc",
                            "cuda",
                            "vulkan",
                            "out of memory",
                            "failed to allocate",
                            "unable to allocate",
                            "bad_alloc",
                        )
                    )
                    if is_oom:
                        last_error = RuntimeError(f"HTTP {resp.status_code}: {err_body[:300]}")
                        if not switched_to_cpu:
                            logger.warning(
                                "Ollama GPU allocation failed; falling back to CPU mode (num_gpu=0): %s",
                                err_body[:180],
                            )
                            self._force_cpu = True
                            switched_to_cpu = True
                            payload["options"]["num_gpu"] = 0
                            payload["options"]["num_ctx"] = min(num_ctx, 2048)
                            time.sleep(0.4)
                            continue
                        if oom_fallbacks:
                            next_model = oom_fallbacks.pop(0)
                            logger.warning(
                                "Model '%s' exceeded available free RAM; falling back to '%s'.",
                                payload["model"],
                                next_model,
                            )
                            payload["model"] = next_model
                            self._active_model = next_model
                            payload["options"]["num_gpu"] = 0
                            payload["options"]["num_ctx"] = min(num_ctx, 2048)
                            time.sleep(0.4)
                            continue
                        raise OllamaUnavailableError(
                            f"Not enough free RAM/VRAM to run '{payload['model']}' ({err_body[:180]}). "
                            "Close memory-heavy apps or select a smaller model (e.g. qwen2.5:0.5b) in Settings."
                        )
                    raise RuntimeError(f"HTTP {resp.status_code}: {err_body[:300]}")
                raw_content = str(resp.json().get("message", {}).get("content", "")).strip()
                parsed = self._extract_json(raw_content)
                self.last_used_model = str(payload["model"])
                if unload_after:
                    self.unload_model(self.last_used_model)
                return parsed
            except OllamaUnavailableError:
                raise
            except Exception as exc:
                last_error = exc
                logger.warning("Ollama JSON attempt %d failed: %s", attempt, exc)
                payload["options"]["temperature"] = max(0.1, temperature - 0.15)
                time.sleep(1.0)

        if unload_after:
            self.unload_model()
        raise OllamaUnavailableError(
            f"Ollama failed to return valid JSON using '{self.model}': {last_error}"
        )

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        """Parse JSON object from model output, handling markdown fences safely."""
        if not text:
            raise ValueError("Empty response from Ollama")

        cleaned = text.strip()
        fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
        if fence_match:
            cleaned = fence_match.group(1)

        try:
            obj = json.loads(cleaned)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            obj = json.loads(cleaned[start : end + 1])
            if isinstance(obj, dict):
                return obj

        raise ValueError(f"Could not extract JSON object from Ollama output: {text[:240]}")
