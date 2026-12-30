# adherence_risk

The model behind the doctor's "May need a follow-up this week" section (ADR-040). It is an
**early-warning aid trained on synthetic data, not a validated clinical score.**

| File | What it does |
|---|---|
| `generator_config.json` | The generator's parameters: patient types, hidden events, noise. The model never sees these |
| `generate.py` | Builds synthetic dose histories and computes features and labels with the backend's own code (`backend/app/modules/adherence_risk/features.py`) |
| `train.py` | Patient-level split, baseline, logistic regression (shipped) and small tree model (comparison only), the pass rule, `results.json`, and the backend's `model.json` |
| `test_pipeline.py` | Checks on the generator and the evaluation code (CI runs them) |
| `requirements.txt` | Pinned versions. Used here only, never by the backend |

## Why synthetic data

We searched for a public dataset with dose-by-dose Taken/Skipped records and an open licence
and found none. The open datasets have questionnaire answers only. The search and each
dataset's licence are listed in the M14 plan.

The generator follows published patterns:
- about half of patients stop a once-daily blood-pressure drug within a year
  (Vrijens et al., BMJ 2008);
- missed doses are more likely at weekends (odds ratio 1.25, MEMRI study);
- poor adherence affects 20–30% of patients when it is measured electronically;
- more daily doses go with lower adherence.

## Hidden factors and noise

To keep the model from just reading back the generator's rules, each patient also has
things the model never sees:
- a hidden type;
- a personal adherence level and answering habit;
- bad weeks, illness (1–3 weeks, fewer answers), family events (weekend-heavy);
- a hidden decision to stop: half of those who stop keep answering, half go quiet;
- random noise per week, per day and per dose.

## Run

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Linux/macOS: .venv/bin/python
.venv/Scripts/python generate.py --check                    # share of labelled weeks with label 1
.venv/Scripts/python train.py                               # once: writes results.json and model.json
.venv/Scripts/python -m pytest -q
```

The pass rule and all definitions were written before training, in the M14 milestone record.
