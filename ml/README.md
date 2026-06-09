# AI Study OS — LoRA Quiz Pipeline

Closed-loop: **Course Material → Dataset → LoRA Train → Evaluate → Ollama Deploy → Feedback → Retrain**

## Layout

```
ml/
  config/           # training.yaml, lora_config.yaml
  dataset/          # schema + builder
  training/         # train.py, dataset_loader, lora_config
  evaluation/       # automatic metrics + LLM judge
  export/           # merge adapter, GGUF, Modelfile
  deployment/       # ollama create
  inference/        # quiz generation via Ollama
  feedback/         # collector + auto-retrain scheduler
  artifacts/        # adapters, merged models, reports (gitignored)
  data/             # datasets, reports
```

## Quick start

```bash
pip install -r ml/requirements.txt

# Full pipeline (dataset → train → merge → local inference)
TRAIN_USE_QLORA=false python3 scripts/run_lora_finetune.py --force --min-samples 3

# Or via API (logged-in user)
curl -X POST http://localhost:8000/api/quiz-lora/run-pipeline \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"force": true, "min_samples": 3}'
```

When GGUF export is unavailable, inference uses the merged model at `ml/artifacts/merged` via `ml/inference/local_lora.py` (no Ollama deploy required).

## Config

- Base model: `Qwen/Qwen2.5-7B-Instruct`
- Ollama name: `aistudy-quiz-lora`
- Auto-retrain threshold: **200** samples (`min_samples_for_retrain`)

## Environment

```env
OLLAMA_MODEL_QUIZ_LORA=aistudy-quiz-lora
QUIZ_LORA_ENABLED=true
TRAIN_USE_QLORA=false          # use fp16 LoRA when bitsandbytes/CUDA libs are missing
LORA_MIN_SAMPLES=3             # lower auto-retrain threshold for dev
OLLAMA_LORA_TIMEOUT=180        # 7B cold start can exceed 45s; default was too low
OLLAMA_KEEP_ALIVE=30m          # keep LoRA loaded in Ollama VRAM between requests
QUIZ_LORA_WARMUP=true          # preload on backend startup
QUIZ_LORA_PREFER_LOCAL=true    # use merged model on GPU directly (recommended with CUDA)
```

If LoRA still times out in Ollama, set `QUIZ_LORA_PREFER_LOCAL=true` (default when CUDA + merged model exist) so quiz generation uses `ml/inference/local_lora.py` instead of the 15GB Ollama GGUF.
