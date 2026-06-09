#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "==> Building dataset from database..."
python - <<'PY'
import sys
sys.path.insert(0, "backend")
sys.path.insert(0, ".")
from database import init_db, SessionLocal
from ml.dataset.builder import build_and_export

init_db()
db = SessionLocal()
path = build_and_export(db)
print(path)
db.close()
PY

DATASET=$(ls -t ml/data/datasets/*.jsonl 2>/dev/null | head -1)
if [[ -z "${DATASET}" ]]; then
  echo "No dataset found"
  exit 1
fi

echo "==> Training LoRA on ${DATASET}"
TRAIN_USE_QLORA="${TRAIN_USE_QLORA:-false}" python ml/training/train.py --dataset "$DATASET"

echo "==> Merge + deploy (requires GPU + llama.cpp for GGUF)"
python - <<'PY'
import sys
sys.path.insert(0, ".")
from pathlib import Path
from ml.export.merge_and_gguf import merge_adapter, export_gguf
from ml.deployment.ollama_deploy import deploy_to_ollama
from ml.training.lora_config import load_training_config

cfg = load_training_config()
adapter = Path(cfg["training"]["output_dir"])
merged = merge_adapter(adapter)
gguf = export_gguf(merged)
deploy_to_ollama(gguf)
print("Deployed:", cfg["ollama_model_name"])
PY

echo "Done. Set OLLAMA_MODEL_QUIZ_LORA=aistudy-quiz-lora"
