# Speech model evaluation (M7)

`evaluate.py` compares `openai/whisper-small` with ready-made Egyptian Arabic
whisper-small models on two Egyptian Arabic test sets: the Casablanca-Egypt test split
and the MGB-3 part held out with seed 42. It reports WER and CER after the
normalisation in the M7 data plan (أ/إ/آ→ا, ى→ي, ة→ه, no diacritics or punctuation).
The best candidate is the model the backend uses (`ASR_MODEL`).

A candidate whose weight file is identical to the base model's is skipped: the first
choice (`MAdel121/whisper-small-egyptian-arabic`) publishes the unchanged base weights,
which the first run showed as exactly the base scores.

Run it as a Kaggle notebook script with a GPU and internet on. The datasets are
downloaded there and never committed; only `results.json` and `samples.json` come back.
The results are written up in the project's evaluation report.

Licences: base model and both candidates Apache-2.0; Casablanca CC BY-NC-ND 4.0
(evaluation only, cite the EMNLP 2024 paper); MGB-3 academic research use (cite
arXiv:1709.07276).
