"""Merge LoRA adapter and prepare GGUF export."""
from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from ml.training.lora_config import load_training_config

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def merge_adapter(adapter_dir: Path, merged_dir: Path | None = None) -> Path:
    cfg = load_training_config()
    out = merged_dir or Path(cfg["training"]["merged_dir"])
    out.mkdir(parents=True, exist_ok=True)
    base_model = cfg["base_model"]

    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as e:
        raise RuntimeError("Install ml/requirements.txt for merge") from e

    logger.info("Merging %s + %s", base_model, adapter_dir)
    tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=True)
    base = AutoModelForCausalLM.from_pretrained(
        base_model,
        trust_remote_code=True,
        torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
        device_map="cpu",
    )
    model = PeftModel.from_pretrained(base, str(adapter_dir))
    model = model.merge_and_unload()
    model.save_pretrained(out)
    tokenizer.save_pretrained(out)
    logger.info("Merged model saved to %s", out)
    return out


def export_gguf(merged_dir: Path, gguf_dir: Path | None = None) -> Path | None:
    """Convert merged HF model to GGUF when llama.cpp convert script is available."""
    cfg = load_training_config()
    out_dir = gguf_dir or Path(cfg["training"]["gguf_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "aistudy-quiz-lora.gguf"

    convert_candidates = [
        ROOT / "third_party" / "llama.cpp" / "convert_hf_to_gguf.py",
        ROOT / "third_party" / "llama.cpp" / "gguf-py" / "gguf" / "scripts" / "convert_hf_to_gguf.py",
        Path("/usr/local/bin/convert_hf_to_gguf.py"),
    ]
    script = next((p for p in convert_candidates if p.exists()), None)
    if not script:
        logger.warning(
            "GGUF convert script not found. Install llama.cpp and run manually:\n"
            "  python convert_hf_to_gguf.py %s --outfile %s",
            merged_dir,
            out_file,
        )
        return None

    cmd = [sys.executable, str(script), str(merged_dir), "--outfile", str(out_file)]
    logger.info("Running: %s", " ".join(cmd))
    subprocess.run(cmd, check=True)
    return out_file
