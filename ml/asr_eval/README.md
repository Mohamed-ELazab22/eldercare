# Speech model evaluation (M7)

`evaluate.py` compares `openai/whisper-small` with ready-made Egyptian Arabic
whisper-small models on two Egyptian Arabic test sets: the Casablanca-Egypt test split
and the MGB-3 part held out with seed 42. It reports WER and CER after the
normalisation in the M7 data plan (أ/إ/آ→ا, ى→ي, ة→ه, no diacritics or punctuation).
The best candidate is the model the backend uses (`ASR_MODEL`).

Results of the run on 2026-12-23 (Kaggle, Tesla T4; `results.json`; lower is better):

| Model | Casablanca-Egypt test (846) WER / CER | MGB-3 held out (116) WER / CER |
|---|---|---|
| `openai/whisper-small` (base) | 87.2 % / 53.4 % | 65.6 % / 35.3 % |
| `NasserHossam/whisper-small-arabic-egyptian` | 87.0 % / 51.3 % | 69.5 % / 37.5 % |
| `IbrahimAmin/code-switched-egyptian-arabic-whisper-small` | **61.0 % / 28.3 %** | **55.7 % / 26.6 %** |

The backend uses the IbrahimAmin model (Apache-2.0; fine-tuned on FLEURS and Arabic-English
code-switching speech, which suits doctors who say medicine names in English).

A candidate whose weight file is identical to the base model's is skipped: the first
choice (`MAdel121/whisper-small-egyptian-arabic`) publishes the unchanged base weights,
which the first run showed as exactly the base scores.

Run it as a Kaggle notebook script with a GPU and internet on. The datasets are
downloaded there and never committed; only `results.json` and `samples.json` come back.
The results are written up in the project's evaluation report.

Licences: base model and both candidates Apache-2.0; Casablanca CC BY-NC-ND 4.0
(evaluation only, cite the EMNLP 2024 paper); MGB-3 academic research use (cite
arXiv:1709.07276).
