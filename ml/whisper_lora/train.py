"""NOT RUN YET. Fine-tune whisper-small on Egyptian Arabic with LoRA, and compare it with
the base model.

Status (decided 2026-12-23, ADR-028 amended): to save time, M7 uses a ready-made
Egyptian Arabic model (see ../asr_eval). This script is kept for the first improvement
item in the backlog; it has not been run, and no results exist for it.

Runs as a Kaggle notebook script (free GPU, internet on); see README.md in this folder.
Nothing from the datasets is saved to the repository: the script downloads them on
Kaggle, and only the LoRA adapter and the scores are kept as notebook outputs.

Data (ADR-028, M7 data plan):
- Training: MightyStudent/Egyptian-ASR-MGB-3 (MGB-3 challenge data; academic training
  only, cite arXiv:1709.07276). 10% of it is held out with a fixed seed and never trained on.
- Evaluation only: UBC-NLP/Casablanca, Egypt test split (CC BY-NC-ND 4.0; cite the
  EMNLP 2024 paper).

Output (in /kaggle/working):
- adapter/            the LoRA adapter (a few MB) and the processor files
- results.json        WER and CER of base and fine-tuned on both test sets, plus settings
- samples.json        20 example transcripts per test set (reference, base, fine-tuned)
"""

import io
import json
import os
import random
import re
import subprocess
import sys
import time

subprocess.run(
    [sys.executable, "-m", "pip", "install", "-q", "peft>=0.13", "jiwer>=3.0"], check=True
)

import jiwer  # noqa: E402
import librosa  # noqa: E402
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
from datasets import Audio, load_dataset  # noqa: E402
from peft import LoraConfig, PeftModel, get_peft_model  # noqa: E402
from transformers import (  # noqa: E402
    Seq2SeqTrainer,
    Seq2SeqTrainingArguments,
    WhisperForConditionalGeneration,
    WhisperProcessor,
)

BASE = "openai/whisper-small"
SEED = 42
OUT = "/kaggle/working" if os.path.isdir("/kaggle/working") else "out"
SETTINGS = {
    "base_model": BASE,
    "language": "ar",
    "task": "transcribe",
    "lora_r": 32,
    "lora_alpha": 64,
    "lora_dropout": 0.05,
    "lora_target_modules": ["q_proj", "k_proj", "v_proj", "out_proj"],
    "learning_rate": 1e-3,
    "epochs": 5,
    "batch_size": 8,
    "grad_accum": 2,
    "warmup_steps": 30,
    "fp16": True,
    "held_out_fraction": 0.1,
    "seed": SEED,
    "max_label_tokens": 444,
}

random.seed(SEED)
np.random.seed(SEED)
torch.manual_seed(SEED)

# --- text normalisation (data plan): the same for references and hypotheses -------------
_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_PUNCT = re.compile(r"[^\w\s]|_")


def normalise(text: str) -> str:
    text = _DIACRITICS.sub("", text)
    text = re.sub("[أإآ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    text = _PUNCT.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


# --- audio: decoded here (not by datasets) so no extra audio backend is needed ----------
def load_audio(item: dict) -> np.ndarray:
    data, rate = sf.read(io.BytesIO(item["bytes"]), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    if rate != 16000:
        data = librosa.resample(data, orig_sr=rate, target_sr=16000)
    return data


def raw(ds):
    return ds.cast_column("audio", Audio(decode=False))


print("Loading data ...", flush=True)
mgb = raw(load_dataset("MightyStudent/Egyptian-ASR-MGB-3", split="train"))
mgb = mgb.rename_column("sentence", "text")
split = mgb.train_test_split(test_size=SETTINGS["held_out_fraction"], seed=SEED)
train_ds, mgb_test = split["train"], split["test"]
casa = raw(
    load_dataset("UBC-NLP/Casablanca", "Egypt", split="test").rename_column(
        "transcription", "text"
    )
)
print(f"train {len(train_ds)}  mgb held-out {len(mgb_test)}  casablanca-egypt {len(casa)}")

processor = WhisperProcessor.from_pretrained(BASE, language="ar", task="transcribe")


def prepare(batch):
    audio = [load_audio(a) for a in batch["audio"]]
    feats = processor.feature_extractor(audio, sampling_rate=16000).input_features
    labels = processor.tokenizer(batch["text"]).input_ids
    return {"input_features": feats, "labels": labels}


train_feats = train_ds.map(
    prepare, batched=True, batch_size=16, remove_columns=train_ds.column_names
)
train_feats = train_feats.filter(lambda x: len(x["labels"]) <= SETTINGS["max_label_tokens"])


class Collator:
    def __call__(self, features):
        inputs = processor.feature_extractor.pad(
            [{"input_features": f["input_features"]} for f in features], return_tensors="pt"
        )
        labels = processor.tokenizer.pad(
            [{"input_ids": f["labels"]} for f in features], return_tensors="pt"
        )
        ids = labels["input_ids"].masked_fill(labels.attention_mask.ne(1), -100)
        if (ids[:, 0] == processor.tokenizer.convert_tokens_to_ids("<|startoftranscript|>")).all():
            ids = ids[:, 1:]
        inputs["labels"] = ids
        return inputs


def transcribe(model, ds, batch_size=16) -> list[str]:
    model.eval()
    out = []
    for start in range(0, len(ds), batch_size):
        rows = ds[start : start + batch_size]
        audio = [load_audio(a) for a in rows["audio"]]
        feats = processor.feature_extractor(
            audio, sampling_rate=16000, return_tensors="pt"
        ).input_features.to(model.device, dtype=torch.float16)
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16):
            ids = model.generate(
                input_features=feats, language="ar", task="transcribe", max_new_tokens=225
            )
        out.extend(processor.batch_decode(ids, skip_special_tokens=True))
    return out


def score(refs: list[str], hyps: list[str]) -> dict:
    pairs = [(normalise(r), normalise(h)) for r, h in zip(refs, hyps, strict=True)]
    pairs = [(r, h) for r, h in pairs if r]  # an empty reference cannot be scored
    r, h = [p[0] for p in pairs], [p[1] for p in pairs]
    return {"wer": jiwer.wer(r, h), "cer": jiwer.cer(r, h), "n": len(pairs)}


def evaluate(model, label: str) -> dict:
    result = {}
    for name, ds in (("casablanca_egypt_test", casa), ("mgb3_held_out", mgb_test)):
        t0 = time.time()
        hyps = transcribe(model, ds)
        result[name] = score(ds["text"], hyps) | {"seconds": round(time.time() - t0)}
        result[name]["_hyps"] = hyps
        print(label, name, {k: v for k, v in result[name].items() if k != "_hyps"}, flush=True)
    return result


device = "cuda" if torch.cuda.is_available() else "cpu"
print("Device:", device, torch.cuda.get_device_name(0) if device == "cuda" else "")

# 1) Base model scores.
base = WhisperForConditionalGeneration.from_pretrained(BASE, torch_dtype=torch.float16).to(device)
base_scores = evaluate(base, "base")
del base
torch.cuda.empty_cache()

# 2) LoRA fine-tuning.
model = WhisperForConditionalGeneration.from_pretrained(BASE)
model.config.forced_decoder_ids = None
model.generation_config.language = "ar"
model.generation_config.task = "transcribe"
model = get_peft_model(
    model,
    LoraConfig(
        r=SETTINGS["lora_r"],
        lora_alpha=SETTINGS["lora_alpha"],
        lora_dropout=SETTINGS["lora_dropout"],
        target_modules=SETTINGS["lora_target_modules"],
        bias="none",
    ),
)
model.print_trainable_parameters()
args = Seq2SeqTrainingArguments(
    output_dir=f"{OUT}/checkpoints",
    per_device_train_batch_size=SETTINGS["batch_size"],
    gradient_accumulation_steps=SETTINGS["grad_accum"],
    learning_rate=SETTINGS["learning_rate"],
    warmup_steps=SETTINGS["warmup_steps"],
    num_train_epochs=SETTINGS["epochs"],
    fp16=SETTINGS["fp16"],
    logging_steps=10,
    save_strategy="no",
    report_to=[],
    remove_unused_columns=False,
    label_names=["labels"],
    seed=SEED,
)
trainer = Seq2SeqTrainer(
    model=model, args=args, train_dataset=train_feats, data_collator=Collator()
)
t0 = time.time()
train_result = trainer.train()
train_seconds = round(time.time() - t0)
model.save_pretrained(f"{OUT}/adapter")
processor.save_pretrained(f"{OUT}/adapter")

# 3) Fine-tuned scores (the adapter on a fresh fp16 base, as the backend will load it).
del model, trainer
torch.cuda.empty_cache()
tuned = WhisperForConditionalGeneration.from_pretrained(BASE, torch_dtype=torch.float16)
tuned = PeftModel.from_pretrained(tuned, f"{OUT}/adapter").to(device)
tuned_scores = evaluate(tuned, "fine-tuned")

samples = {}
for name, ds in (("casablanca_egypt_test", casa), ("mgb3_held_out", mgb_test)):
    picks = random.Random(SEED).sample(range(len(ds)), min(20, len(ds)))
    samples[name] = [
        {
            "reference": ds[i]["text"],
            "base": base_scores[name]["_hyps"][i],
            "fine_tuned": tuned_scores[name]["_hyps"][i],
        }
        for i in picks
    ]
for s in (base_scores, tuned_scores):
    for v in s.values():
        v.pop("_hyps")

results = {
    "settings": SETTINGS,
    "train_rows": len(train_feats),
    "train_seconds": train_seconds,
    "train_loss": train_result.training_loss,
    "gpu": torch.cuda.get_device_name(0) if device == "cuda" else "cpu",
    "base": base_scores,
    "fine_tuned": tuned_scores,
}
with open(f"{OUT}/results.json", "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
with open(f"{OUT}/samples.json", "w", encoding="utf-8") as f:
    json.dump(samples, f, ensure_ascii=False, indent=2)
print(json.dumps(results, ensure_ascii=False, indent=2))
