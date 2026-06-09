"""HuggingFace dataset loader for quiz LoRA training."""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

from datasets import Dataset

from ml.dataset.schema import sample_to_prompt_text


def load_jsonl_dataset(path: Path) -> Dataset:
    rows: List[dict] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            text = sample_to_prompt_text({
                "instruction": obj["instruction"],
                "input": obj["input"],
                "output": obj["output"],
            })
            rows.append({"text": text})
    if not rows:
        raise ValueError(f"No training rows in {path}")
    return Dataset.from_list(rows)
