"""Direct transformers + PEFT inference for fine-tuned quiz LoRA."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ml.dataset.schema import normalize_question
from ml.training.lora_config import load_training_config

logger = logging.getLogger(__name__)

_MODEL_CACHE: Dict[str, Any] = {}


def _artifact_paths() -> Tuple[Optional[Path], Optional[Path]]:
    cfg = load_training_config()
    merged = Path(cfg["training"]["merged_dir"])
    adapter = Path(cfg["training"]["output_dir"])
    merged_ok = merged.exists() and (merged / "config.json").exists()
    adapter_ok = adapter.exists() and (adapter / "adapter_config.json").exists()
    return (merged if merged_ok else None, adapter if adapter_ok else None)


def has_local_lora() -> bool:
    merged, adapter = _artifact_paths()
    return merged is not None or adapter is not None


def _load_model():
    if "model" in _MODEL_CACHE and "tokenizer" in _MODEL_CACHE:
        return _MODEL_CACHE["tokenizer"], _MODEL_CACHE["model"]

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    cfg = load_training_config()
    base_model = cfg["base_model"]
    merged, adapter = _artifact_paths()

    if merged:
        logger.info("Loading merged LoRA model from %s", merged)
        tokenizer = AutoTokenizer.from_pretrained(merged, trust_remote_code=True)
        model = AutoModelForCausalLM.from_pretrained(
            merged,
            trust_remote_code=True,
            torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
            device_map="auto" if torch.cuda.is_available() else None,
        )
    elif adapter:
        from peft import PeftModel

        logger.info("Loading base %s + adapter %s", base_model, adapter)
        tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=True)
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token
        base = AutoModelForCausalLM.from_pretrained(
            base_model,
            trust_remote_code=True,
            torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
            device_map="auto" if torch.cuda.is_available() else None,
        )
        model = PeftModel.from_pretrained(base, str(adapter))
    else:
        raise FileNotFoundError("No merged model or LoRA adapter found")

    model.eval()
    _MODEL_CACHE["tokenizer"] = tokenizer
    _MODEL_CACHE["model"] = model
    return tokenizer, model


def clear_model_cache() -> None:
    _MODEL_CACHE.clear()


def _extract_json(text: str) -> Any:
    text = (text or "").strip()
    if not text:
        return None
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _parse_questions(raw: Any) -> List[Dict[str, Any]]:
    import sys
    from pathlib import Path
    backend = Path(__file__).resolve().parents[2] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from services.quiz_service import QuizService

    if isinstance(raw, dict):
        items = raw.get("questions") or raw.get("items") or []
    elif isinstance(raw, list):
        items = raw
    else:
        items = []
    out = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        norm = normalize_question(item, i)
        if norm:
            row = dict(norm)
            if row.get("question_type") == "mcq":
                row["options"] = [
                    {"id": k, "text": v} for k, v in sorted((row.get("options") or {}).items())
                ]
                row["correct_answer"] = row.pop("answer", "A")
            out.append(row)
    return out


def generate_quiz_local(
    course_material: str,
    quiz_length: int = 10,
    question_types: Optional[List[str]] = None,
    temperature: float = 0.35,
) -> Dict[str, Any]:
    import torch

    cfg = load_training_config()
    types = question_types or cfg.get("question_types", ["mcq", "fill_blank"])
    input_obj = {
        "course_material": course_material[:50000],
        "quiz_length": quiz_length,
        "question_types": types,
    }
    user_msg = (
        "Generate a quiz from the provided course material.\n\n"
        f"Input:\n{json.dumps(input_obj, ensure_ascii=False, indent=2)}\n\n"
        f"Generate exactly {quiz_length} questions. Return ONLY valid JSON with a \"questions\" array."
    )
    tokenizer, model = _load_model()
    messages = [
        {"role": "system", "content": "You are AI Study OS Quiz Generator. Output valid JSON only."},
        {"role": "user", "content": user_msg},
    ]
    if hasattr(tokenizer, "apply_chat_template"):
        prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    else:
        prompt = user_msg

    inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=4096)
    if torch.cuda.is_available():
        inputs = {k: v.to(model.device) for k, v in inputs.items()}

    with torch.no_grad():
        out = model.generate(
            **inputs,
            max_new_tokens=2048,
            temperature=max(temperature, 0.01),
            do_sample=True,
            pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
        )

    decoded = tokenizer.decode(out[0][inputs["input_ids"].shape[1] :], skip_special_tokens=True)
    questions = _parse_questions(_extract_json(decoded))
    return {
        "questions": questions,
        "model": "local-lora",
        "source": "lora_local",
    }
