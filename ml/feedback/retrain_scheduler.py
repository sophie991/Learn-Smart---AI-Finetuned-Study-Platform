"""Auto-retrain when enough feedback samples are collected."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from ml.training.lora_config import load_training_config

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_running = False


def count_pending_samples(db_session) -> int:
    from models.db_models import LoRATrainingSample
    return db_session.query(LoRATrainingSample).filter(
        LoRATrainingSample.used_in_training.is_(False),
        LoRATrainingSample.quality_score >= 3.5,
    ).count()


def should_retrain(db_session) -> bool:
    cfg = load_training_config()
    threshold = int(cfg.get("min_samples_for_retrain", 200))
    return count_pending_samples(db_session) >= threshold


def run_training_pipeline(db_session, *, force: bool = False, min_samples: int | None = None) -> Dict[str, Any]:
    """Full train → merge → optional GGUF/Ollama deploy pipeline."""
    from models.db_models import LoRATrainingSample, ModelTrainingRun
    from ml.dataset.builder import build_and_export
    from ml.export.merge_and_gguf import export_gguf, merge_adapter
    from ml.deployment.ollama_deploy import deploy_to_ollama
    from ml.inference.local_lora import clear_model_cache

    cfg = load_training_config()
    threshold = min_samples if min_samples is not None else int(cfg.get("min_samples_for_retrain", 200))
    pending = count_pending_samples(db_session)
    if not force and pending < threshold:
        return {
            "ok": False,
            "error": f"Need {threshold - pending} more samples (have {pending})",
            "pending_samples": pending,
            "retrain_threshold": threshold,
        }

    run = ModelTrainingRun(
        status="running",
        sample_count=pending,
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)

    try:
        dataset_path = build_and_export(db_session)
        adapter_dir = Path(cfg["training"]["output_dir"])
        from ml.training.train import train
        train(dataset_path, adapter_dir)
        merged = merge_adapter(adapter_dir)
        clear_model_cache()

        deploy_model = None
        deploy_note = ""
        gguf = export_gguf(merged)
        if gguf:
            try:
                deploy_model = deploy_to_ollama(gguf)
            except Exception as deploy_err:
                deploy_note = f"Ollama deploy skipped: {deploy_err}"
                logger.warning(deploy_note)
        else:
            deploy_note = "GGUF export skipped; using local merged model for inference"
            logger.warning(deploy_note)

        db_session.query(LoRATrainingSample).filter(
            LoRATrainingSample.used_in_training.is_(False),
            LoRATrainingSample.quality_score >= 3.5,
        ).update({"used_in_training": True})
        run.status = "completed"
        run.model_version = deploy_model or "local-lora"
        run.metrics_json = {
            "dataset": str(dataset_path),
            "merged": str(merged),
            "gguf": str(gguf) if gguf else None,
            "deploy_note": deploy_note,
        }
        run.finished_at = datetime.now(timezone.utc)
        db_session.commit()
        return {
            "ok": True,
            "run_id": run.id,
            "model": deploy_model or "local-lora",
            "merged_dir": str(merged),
            "deploy_note": deploy_note,
        }
    except Exception as e:
        logger.exception("Training pipeline failed")
        run.status = "failed"
        run.error = str(e)[:2000]
        run.finished_at = datetime.now(timezone.utc)
        db_session.commit()
        return {"ok": False, "error": str(e), "run_id": run.id}


def trigger_retrain_async(db_factory) -> bool:
    """Start retrain in background thread if threshold met."""
    global _running
    with _lock:
        if _running:
            return False
        _running = True

    def _job():
        global _running
        try:
            db = db_factory()
            try:
                if should_retrain(db):
                    logger.info("Auto-retrain threshold reached, starting pipeline")
                    run_training_pipeline(db)
            finally:
                db.close()
        finally:
            with _lock:
                _running = False

    threading.Thread(target=_job, daemon=True).start()
    return True


def maybe_schedule_retrain(db_session, db_factory) -> Optional[Dict[str, Any]]:
    if should_retrain(db_session):
        trigger_retrain_async(db_factory)
        return {"scheduled": True, "pending_samples": count_pending_samples(db_session)}
    return None
