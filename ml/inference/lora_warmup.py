"""Keep LoRA models hot (Ollama preload + optional local GPU cache)."""
from __future__ import annotations

import logging
import os
import threading

logger = logging.getLogger(__name__)

_warmup_started = False
_warmup_lock = threading.Lock()


def _prefer_local_lora() -> bool:
    explicit = os.getenv("QUIZ_LORA_PREFER_LOCAL", "").lower()
    if explicit in ("0", "false", "no"):
        return False
    if explicit in ("1", "true", "yes"):
        return True
    try:
        import torch
        from ml.inference.local_lora import has_local_lora
        return torch.cuda.is_available() and has_local_lora()
    except Exception:
        return False


def warmup_ollama_lora(*, block: bool = False) -> None:
    """Preload the Ollama LoRA model into VRAM with keep_alive."""
    if os.getenv("QUIZ_LORA_WARMUP", "true").lower() in ("0", "false", "no"):
        return

    def _job():
        try:
            import sys
            from pathlib import Path
            backend = Path(__file__).resolve().parents[2] / "backend"
            if str(backend) not in sys.path:
                sys.path.insert(0, str(backend))
            from services.ollama_service import ollama_service
            from ml.training.lora_config import load_training_config

            cfg = load_training_config()
            model = os.getenv("OLLAMA_MODEL_QUIZ_LORA", cfg["ollama_model_name"])
            resolved = ollama_service.resolve_model(model)
            if not resolved:
                logger.info("LoRA warmup skipped: model %s not installed in Ollama", model)
                return
            keep_alive = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
            timeout = int(os.getenv("OLLAMA_LORA_WARMUP_TIMEOUT", "300"))
            logger.info("Warming up Ollama model %s (keep_alive=%s)", resolved, keep_alive)
            ollama_service.generate(
                "Reply with OK only.",
                temperature=0.0,
                model=resolved,
                timeout=timeout,
                keep_alive=keep_alive,
                num_predict=8,
            )
            logger.info("Ollama LoRA warmup complete: %s", resolved)
        except Exception as exc:
            logger.warning("Ollama LoRA warmup failed: %s", exc)

    if block:
        _job()
    else:
        threading.Thread(target=_job, daemon=True, name="lora-ollama-warmup").start()


def warmup_local_lora(*, block: bool = False) -> None:
    """Load merged LoRA weights into GPU memory."""
    if not _prefer_local_lora():
        return

    def _job():
        try:
            from ml.inference.local_lora import _load_model
            logger.info("Preloading local merged LoRA into GPU")
            _load_model()
            logger.info("Local LoRA preload complete")
        except Exception as exc:
            logger.warning("Local LoRA preload failed: %s", exc)

    if block:
        _job()
    else:
        threading.Thread(target=_job, daemon=True, name="lora-local-warmup").start()


def schedule_lora_warmup() -> None:
    """Run once per process: preload Ollama + local LoRA in background."""
    global _warmup_started
    with _warmup_lock:
        if _warmup_started:
            return
        _warmup_started = True
    warmup_ollama_lora(block=False)
    warmup_local_lora(block=False)
