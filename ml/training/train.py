#!/usr/bin/env python3
"""LoRA / QLoRA training entrypoint for quiz generation."""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.training.lora_config import load_lora_config, load_training_config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ml.train")


def train(dataset_path: Path, output_dir: Path | None = None) -> Path:
    cfg = load_training_config()
    lora_cfg = load_lora_config()
    out = output_dir or Path(cfg["training"]["output_dir"])
    out.mkdir(parents=True, exist_ok=True)

    try:
        import torch
        from datasets import Dataset
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
            BitsAndBytesConfig,
            TrainingArguments,
            Trainer,
            DataCollatorForLanguageModeling,
        )
    except ImportError as e:
        raise RuntimeError(
            "Install ML dependencies: pip install -r ml/requirements.txt"
        ) from e

    from ml.training.dataset_loader import load_jsonl_dataset

    import os

    base_model = cfg["base_model"]
    use_qlora = bool(cfg["training"].get("use_qlora", True))
    if os.getenv("TRAIN_USE_QLORA", "").lower() in ("0", "false", "no"):
        use_qlora = False
    logger.info("Loading base model %s (qlora=%s)", base_model, use_qlora)

    tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    quant_config = None
    if use_qlora and torch.cuda.is_available():
        try:
            quant_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
            )
        except Exception as exc:
            logger.warning("QLoRA unavailable (%s); falling back to fp16 LoRA", exc)
            use_qlora = False
            quant_config = None

    load_kwargs = {
        "trust_remote_code": True,
        "torch_dtype": torch.float16 if torch.cuda.is_available() else torch.float32,
    }
    if quant_config:
        load_kwargs["quantization_config"] = quant_config
        load_kwargs["device_map"] = "auto"
    elif torch.cuda.is_available():
        load_kwargs["device_map"] = "auto"

    try:
        model = AutoModelForCausalLM.from_pretrained(base_model, **load_kwargs)
    except RuntimeError as exc:
        if quant_config:
            logger.warning("4-bit load failed (%s); retrying fp16 LoRA", exc)
            use_qlora = False
            quant_config = None
            model = AutoModelForCausalLM.from_pretrained(
                base_model,
                trust_remote_code=True,
                torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                device_map="auto" if torch.cuda.is_available() else None,
            )
        else:
            raise

    if use_qlora and quant_config:
        model = prepare_model_for_kbit_training(model)

    peft_config = LoraConfig(
        r=int(lora_cfg["r"]),
        lora_alpha=int(lora_cfg["lora_alpha"]),
        lora_dropout=float(lora_cfg["lora_dropout"]),
        target_modules=list(lora_cfg["target_modules"]),
        bias=lora_cfg.get("bias", "none"),
        task_type=lora_cfg.get("task_type", "CAUSAL_LM"),
    )
    model = get_peft_model(model, peft_config)
    if hasattr(model, "gradient_checkpointing_enable"):
        model.gradient_checkpointing_enable()
    model.print_trainable_parameters()

    ds = load_jsonl_dataset(dataset_path)
    max_len = int(cfg["training"]["max_seq_length"])
    if len(ds) < 20:
        max_len = min(max_len, 2048)

    def tokenize(batch):
        return tokenizer(
            batch["text"],
            truncation=True,
            max_length=max_len,
        )

    tokenized = ds.map(tokenize, batched=True, remove_columns=ds.column_names)

    epochs = float(cfg["training"]["num_epochs"])
    if len(ds) < 20:
        epochs = min(epochs, 1.0)

    args = TrainingArguments(
        output_dir=str(out),
        num_train_epochs=epochs,
        per_device_train_batch_size=int(cfg["training"]["per_device_train_batch_size"]),
        gradient_accumulation_steps=int(cfg["training"]["gradient_accumulation_steps"]),
        learning_rate=float(cfg["training"]["learning_rate"]),
        logging_steps=10,
        save_strategy="epoch",
        fp16=torch.cuda.is_available(),
        gradient_checkpointing=True,
        optim="adamw_torch",
        report_to=[],
    )

    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=tokenized,
        data_collator=DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False),
    )
    trainer.train()
    model.save_pretrained(out)
    tokenizer.save_pretrained(out)
    logger.info("Adapter saved to %s", out)
    return out


def main():
    parser = argparse.ArgumentParser(description="Train quiz LoRA adapter")
    parser.add_argument("--dataset", type=Path, required=True, help="Path to JSONL dataset")
    parser.add_argument("--output", type=Path, default=None, help="Adapter output directory")
    args = parser.parse_args()
    train(args.dataset, args.output)


if __name__ == "__main__":
    main()
