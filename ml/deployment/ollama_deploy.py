"""Deploy merged / GGUF model to Ollama."""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Optional

from ml.export.modelfile import write_modelfile
from ml.training.lora_config import load_training_config

logger = logging.getLogger(__name__)


def deploy_to_ollama(gguf_path: Optional[Path] = None, modelfile: Optional[Path] = None) -> str:
    import shutil

    cfg = load_training_config()
    model_name = cfg["ollama_model_name"]
    gguf_dir = Path(cfg["training"]["gguf_dir"])
    if gguf_path and gguf_path.exists():
        gguf_dir.mkdir(parents=True, exist_ok=True)
        dest = gguf_dir / gguf_path.name
        if gguf_path.resolve() != dest.resolve():
            shutil.copy2(gguf_path, dest)
        gguf_path = dest
    mf = modelfile or write_modelfile(gguf_path, output=(gguf_path.parent / "Modelfile") if gguf_path else None)
    cmd = ["ollama", "create", model_name, "-f", str(mf.resolve())]
    logger.info("Deploying Ollama model: %s", " ".join(cmd))
    subprocess.run(cmd, check=True)
    logger.info("Ollama model '%s' ready", model_name)
    return model_name
