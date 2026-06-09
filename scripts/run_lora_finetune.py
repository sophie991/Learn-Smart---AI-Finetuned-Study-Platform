#!/usr/bin/env python3
"""End-to-end LoRA finetune: dataset → train → merge → optional Ollama deploy."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from database import init_db, SessionLocal
from ml.feedback.retrain_scheduler import run_training_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Run quiz LoRA finetune pipeline")
    parser.add_argument("--force", action="store_true", help="Run even below sample threshold")
    parser.add_argument("--min-samples", type=int, default=3, help="Minimum pending samples")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    try:
        result = run_training_pipeline(
            db,
            force=args.force,
            min_samples=args.min_samples,
        )
        print(result)
        return 0 if result.get("ok") else 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
