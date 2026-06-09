"""Generate Ollama Modelfile for deployed quiz LoRA model."""
from __future__ import annotations

from pathlib import Path

from ml.training.lora_config import load_training_config

SYSTEM_PROMPT = """You are AI Study OS Quiz Generator.
Generate a complete quiz from course material as valid JSON only.

Output format:
{
  "questions": [
    {
      "question": "...",
      "question_type": "mcq",
      "options": {"A": "...", "B": "...", "C": "...", "D": "..."},
      "answer": "A",
      "difficulty": "easy|medium|hard",
      "coverage_topic": "...",
      "explanation": "..."
    },
    {
      "question": "... ___ ...",
      "question_type": "fill_blank",
      "answers": ["key phrase"],
      "difficulty": "medium",
      "coverage_topic": "...",
      "explanation": "..."
    }
  ]
}

Rules:
- Cover major document concepts; balance easy 30%, medium 50%, hard 20%
- MCQ distractors must be plausible misconceptions
- Fill-blank must use real sentences from material with meaningful terms blanked
- Return JSON only, no markdown."""


def write_modelfile(gguf_path: Path | None = None, output: Path | None = None) -> Path:
    cfg = load_training_config()
    out = output
    if gguf_path and gguf_path.exists():
        out = output or (gguf_path.parent / "Modelfile")
    else:
        out = output or Path("ml/artifacts/Modelfile")
    out.parent.mkdir(parents=True, exist_ok=True)

    if gguf_path and gguf_path.exists():
        from_line = f'FROM {gguf_path.resolve()}'
        content = f"""{from_line}

PARAMETER temperature 0.35
PARAMETER top_p 0.9
PARAMETER num_ctx 8192

SYSTEM \"\"\"{SYSTEM_PROMPT}\"\"\"
"""
    else:
        content = f"""FROM {cfg['base_model']}

PARAMETER temperature 0.35
PARAMETER top_p 0.9
PARAMETER num_ctx 8192

SYSTEM \"\"\"{SYSTEM_PROMPT}\"\"\"
"""
    out.write_text(content, encoding="utf-8")
    return out
