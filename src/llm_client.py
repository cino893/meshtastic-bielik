"""Klient llama-server (OpenAI-compatible) z auto-retry po crashu."""
from __future__ import annotations
import logging
import time
import requests
from . import config

log = logging.getLogger("llm")

LLM_RETRY_ATTEMPTS = 2
LLM_HEALTH_WAIT_S = 30
LLM_HEALTH_POLL_S = 1.0


class LLMClient:
    def __init__(self, base_url: str = config.LLAMA_SERVER_URL):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def health(self) -> bool:
        try:
            r = self.session.get(f"{self.base_url}/health", timeout=5)
            return r.status_code == 200
        except Exception as e:
            log.warning("llama-server health failed: %s", e)
            return False

    def _wait_for_healthy(self, timeout: float = LLM_HEALTH_WAIT_S) -> bool:
        """Poll /health aż serwer odpowie 200 lub minie timeout."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.health():
                return True
            time.sleep(LLM_HEALTH_POLL_S)
        return False

    def _reset_session(self):
        """Zamknij starą sesję HTTP i stwórz nową (wyczyść zepsute sockety)."""
        try:
            self.session.close()
        except Exception:
            pass
        self.session = requests.Session()

    def chat(self, user_text: str) -> tuple[str, dict]:
        payload = {
            "messages": [
                {"role": "system", "content": config.SYSTEM_PROMPT},
                {"role": "user", "content": user_text},
            ],
            "max_tokens": config.LLM_MAX_TOKENS,
            "temperature": config.LLM_TEMPERATURE,
            "stop": ["\n\n", "<|im_end|>"],
            "cache_prompt": True,
        }

        last_err: Exception | None = None
        for attempt in range(1, LLM_RETRY_ATTEMPTS + 1):
            log.debug("LLM request (attempt %d/%d): %r",
                      attempt, LLM_RETRY_ATTEMPTS, user_text)
            t0 = time.time()
            try:
                r = self.session.post(
                    f"{self.base_url}/v1/chat/completions",
                    json=payload,
                    timeout=config.LLM_TIMEOUT_S,
                )
                r.raise_for_status()
                data = r.json()
                dt = time.time() - t0

                content = data["choices"][0]["message"]["content"].strip()
                usage = data.get("usage", {})
                tokens = usage.get("completion_tokens", 0)
                tps = tokens / dt if dt > 0 else 0.0

                stats = {
                    "latency_s": round(dt, 2),
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": tokens,
                    "tokens_per_sec": round(tps, 2),
                }
                log.info("LLM %s | %s", stats, content[:120])
                return content, stats

            except (requests.ConnectionError, ConnectionResetError) as e:
                last_err = e
                log.warning("LLM connection lost (attempt %d/%d): %s",
                            attempt, LLM_RETRY_ATTEMPTS, e)
                self._reset_session()
                if attempt < LLM_RETRY_ATTEMPTS:
                    log.info("Czekam na restart llama-server (max %ds)…",
                             LLM_HEALTH_WAIT_S)
                    if self._wait_for_healthy():
                        log.info("llama-server wrócił, ponawiam request")
                        continue
                    else:
                        log.error("llama-server nie wrócił po %ds", LLM_HEALTH_WAIT_S)

        raise last_err  # type: ignore[misc]
