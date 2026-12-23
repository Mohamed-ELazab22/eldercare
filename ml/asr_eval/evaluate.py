"""Compare base whisper-small with ready-made Egyptian Arabic whisper-small models (M7,
ADR-028 as amended), to choose the one the app uses.

Runs as a Kaggle notebook script (free GPU, internet on); see README.md in this folder.
The datasets are downloaded on Kaggle and never saved to the repository; only the scores
and a few example transcripts are kept as notebook outputs.

Models:
- openai/whisper-small (base; Apache-2.0)
- NasserHossam/whisper-small-arabic-egyptian (Apache-2.0; fine-tuned on FLEURS ar_eg;
  reported FLEURS ar_eg test WER 24.63)
- IbrahimAmin/code-switched-egyptian-arabic-whisper-small (Apache-2.0; fine-tuned on
  FLEURS and MohamedRashad/arabic-english-code-switching; no reported results)
Both were trained on data that does not include the two test sets.

A candidate whose weight file is identical to the base model's (same SHA-256 on the
Hub) is skipped and reported as such: the first choice, MAdel121/whisper-small-egyptian-
arabic, turned out to publish the unchanged base weights (its first run gave exactly
the base scores).

Test sets (evaluation only):
- UBC-NLP/Casablanca, Egypt test split (CC BY-NC-ND 4.0; cite the EMNLP 2024 paper)
- MightyStudent/Egyptian-ASR-MGB-3, the 10% held out with seed 42 (the same split the
  LoRA training script in ../whisper_lora keeps out, so later results stay comparable;
  MGB-3 challenge data, academic use, cite arXiv:1709.07276)

Output (in /kaggle/working): results.json (WER, CER, seconds per set and model) and
samples.json (20 example transcripts per set).
"""

import io
import json
import os
import random
import re
import subprocess
import sys
import time

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "jiwer>=3.0"], check=True)

import jiwer  # noqa: E402
import librosa  # noqa: E402
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
from datasets import Audio, load_dataset  # noqa: E402
from transformers import WhisperForConditionalGeneration, WhisperProcessor  # noqa: E402

MODELS = {
    "base": "openai/whisper-small",
    "nasserhossam": "NasserHossam/whisper-small-arabic-egyptian",
    "ibrahimamin": "IbrahimAmin/code-switched-egyptian-arabic-whisper-small",
    "madel121": "MAdel121/whisper-small-egyptian-arabic",
}
SEED = 42
OUT = "/kaggle/working" if os.path.isdir("/kaggle/working") else "out"
os.makedirs(OUT, exist_ok=True)

# --- text normalisation (M7 data plan): the same for references and hypotheses ----------
_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_PUNCT = re.compile(r"[^\w\s]|_")


def normalise(text: str) -> str:
    text = _DIACRITICS.sub("", text)
    text = re.sub("[أإآ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    text = _PUNCT.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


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
mgb_test = mgb.train_test_split(test_size=0.1, seed=SEED)["test"].rename_column("sentence", "text")
casa = raw(load_dataset("UBC-NLP/Casablanca", "Egypt", split="test")).rename_column(
    "transcription", "text"
)
SETS = {"casablanca_egypt_test": casa, "mgb3_held_out": mgb_test}
print({name: len(ds) for name, ds in SETS.items()}, flush=True)

device = "cuda" if torch.cuda.is_available() else "cpu"
dtype = torch.float16 if device == "cuda" else torch.float32


def transcribe(model, processor, ds, batch_size=16) -> list[str]:
    out = []
    for start in range(0, len(ds), batch_size):
        rows = ds[start : start + batch_size]
        audio = [load_audio(a) for a in rows["audio"]]
        feats = processor.feature_extractor(
            audio, sampling_rate=16000, return_tensors="pt"
        ).input_features.to(device, dtype=dtype)
        with torch.no_grad():
            ids = model.generate(
                input_features=feats, language="ar", task="transcribe", max_new_tokens=225
            )
        out.extend(processor.batch_decode(ids, skip_special_tokens=True))
    return out


def score(refs: list[str], hyps: list[str]) -> dict:
    pairs = [(normalise(r), normalise(h)) for r, h in zip(refs, hyps, strict=True)]
    pairs = [(r, h) for r, h in pairs if r]  # an empty reference cannot be scored
    r, h = [p[0] for p in pairs], [p[1] for p in pairs]
    return {"wer": round(jiwer.wer(r, h), 4), "cer": round(jiwer.cer(r, h), 4), "n": len(pairs)}


def weights_sha(name: str) -> str | None:
    from huggingface_hub import HfApi

    info = HfApi().model_info(name, files_metadata=True)
    for f in info.siblings:
        if f.rfilename == "model.safetensors" and f.lfs is not None:
            return f.lfs.sha256
    return None


gpu = torch.cuda.get_device_name(0) if device == "cuda" else "cpu"
results: dict = {"models": MODELS, "gpu": gpu}
base_sha = weights_sha(MODELS["base"])
hyps: dict = {}
for label, name in MODELS.items():
    sha = weights_sha(name)
    if label != "base" and sha is not None and sha == base_sha:
        results[label] = {"skipped": "weights identical to the base model", "sha256": sha}
        print(label, results[label], flush=True)
        continue
    processor = WhisperProcessor.from_pretrained(name)
    model = WhisperForConditionalGeneration.from_pretrained(name, torch_dtype=dtype).to(device)
    model.eval()
    results[label] = {}
    for set_name, ds in SETS.items():
        t0 = time.time()
        hyps[(label, set_name)] = transcribe(model, processor, ds)
        results[label][set_name] = score(ds["text"], hyps[(label, set_name)]) | {
            "seconds": round(time.time() - t0)
        }
        print(label, set_name, results[label][set_name], flush=True)
    del model
    if device == "cuda":
        torch.cuda.empty_cache()

samples = {}
for set_name, ds in SETS.items():
    picks = random.Random(SEED).sample(range(len(ds)), min(20, len(ds)))
    samples[set_name] = [
        {"reference": ds[i]["text"]}
        | {label: hyps[(label, set_name)][i] for label in MODELS if (label, set_name) in hyps}
        for i in picks
    ]

with open(f"{OUT}/results.json", "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
with open(f"{OUT}/samples.json", "w", encoding="utf-8") as f:
    json.dump(samples, f, ensure_ascii=False, indent=2)
print(json.dumps(results, ensure_ascii=False, indent=2))
