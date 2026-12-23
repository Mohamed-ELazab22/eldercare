# LoRA fine-tuning of whisper-small (not run yet)

**Status: not run yet.** On 2026-12-23 the team decided to use a ready-made Egyptian
Arabic model in M7 instead 
(`IbrahimAmin/code-switched-egyptian-arabic-whisper-small`, chosen by the evaluation in
`../asr_eval`).
Fine-tuning our own model is the first improvement item in the backlog. When it is done,
the adapter replaces the model in the backend by configuration only (`ASR_MODEL`,
`ASR_ADAPTER`).

`train.py` runs as a Kaggle notebook script (GPU, internet on). It trains LoRA adapters
(r 32, attention projections, fp16) on 90% of `MightyStudent/Egyptian-ASR-MGB-3`, keeps
10% out (seed 42), and scores base and fine-tuned models on that held-out part and on the
Casablanca-Egypt test split. No data or weights are committed to this repository.
