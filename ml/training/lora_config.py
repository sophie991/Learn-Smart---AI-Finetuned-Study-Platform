"""LoRA configuration loader."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

import yaml

ROOT = Path(__file__).resolve().parents[2]
LORA_CONFIG = ROOT / "ml" / "config" / "lora_config.yaml"
TRAINING_CONFIG = ROOT / "ml" / "config" / "training.yaml"


def load_lora_config() -> Dict[str, Any]:
    with LORA_CONFIG.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_training_config() -> Dict[str, Any]:
    with TRAINING_CONFIG.open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if os.getenv("LORA_MIN_SAMPLES"):
        cfg["min_samples_for_retrain"] = int(os.environ["LORA_MIN_SAMPLES"])
    return cfg
