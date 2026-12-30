# ml

Machine-learning work. Nothing here runs in the backend. The backend loads its speech model by name
(`ASR_MODEL`, optional `ASR_ADAPTER`) and the adherence model from the `model.json` that
`adherence_risk/train.py` writes. CI runs only the checks in `adherence_risk/`.

| Folder | What it holds | Status |
|---|---|---|
| `asr_eval/` | `evaluate.py` compares `openai/whisper-small` with ready-made Egyptian Arabic models (WER and CER on the Casablanca-Egypt test split and a held-out part of MGB-3); `results.json` holds the scores | Run on 2026-12-23; chose the model the backend uses |
| `adherence_risk/` | Synthetic dose histories, the doctor's adherence follow-up model (logistic regression), its evaluation against the baseline (ADR-040) | See `adherence_risk/README.md` |
| `whisper_lora/` | `train.py` fine-tunes `whisper-small` with LoRA on MGB-3 and scores it on the same test sets | **Not run yet** (first backlog item) |

## How to run

The two Whisper scripts run as Kaggle notebook scripts with a GPU and internet access. The datasets are
downloaded there and are never committed; only small result files come back. See the README in
each folder.

Results of the evaluation (lower is better):

| Model | Casablanca-Egypt WER / CER | MGB-3 held out WER / CER |
|---|---|---|
| `openai/whisper-small` (base) | 87.2 % / 53.4 % | 65.6 % / 35.3 % |
| `IbrahimAmin/code-switched-egyptian-arabic-whisper-small` (used) | 61.0 % / 28.3 % | 55.7 % / 26.6 % |

The test sets are spontaneous TV and online speech, harder than slow dictation; they compare models
rather than predict accuracy on a doctor's dictation. Licences are in `../THIRD_PARTY_NOTICES.md`.
