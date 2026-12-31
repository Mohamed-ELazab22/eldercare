# Third-party notices

ElderCare uses the data sources, models and assets below. This file lists each one, how it is used,
whether it is in this repository, and its licence and attribution. Software libraries are declared
in `backend/pyproject.toml` and `mobile/pubspec.yaml` and are covered by their own licences; the app's
licences page (Profile → About ElderCare → licences) lists the Flutter packages.

No licence is granted here for the project's own code.

## Data

### DDInter — drug interaction data

- **Used for:** interaction findings in the Medication Safety Check (pair and severity level only).
- **What is used:** (1) the downloadable dataset, eight ATC-group files
  (`ddinter_downloads_code_{A,B,D,H,L,P,R,V}.csv`) from <https://ddinter.scbdd.com/download/>;
  DDInter 2.0 (<https://ddinter2.scbdd.com>) links the same eight files. (2) Since M10
  (ADR-035): DDInter 2.0's drug pages for the catalog's ingredients (drug–drug, drug–food,
  drug–disease and therapeutic-duplication tables), fetched politely (one request at a time, at
  least 10 seconds apart, cached) because no bulk file exists for this data.
- **Licence:** Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
  (CC BY-NC-SA 4.0), per the DDInter terms pages (<https://ddinter.scbdd.com/terms/>,
  <https://ddinter2.scbdd.com/terms/>). Content may be used for personal, non-commercial,
  informational or scholarly purposes.
- **Attribution:** DDInter, Computational Biology & Drug Design Group. Xiong et al., *Nucleic Acids
  Research*, 2024.
- **In this repository:** **no.** Each developer downloads the files and fetches the pages to a
  local folder outside the repository and imports them (`python -m app.import_ddinter`,
  `python -m app.fetch_ddinter_pages`, `python -m app.import_ddinter_pages`). Nothing derived from them that holds
  DDInter levels is committed. CI uses invented drug names (`backend/tests/fixtures/ddinter_synthetic/`).
- **Use here:** non-commercial education and demonstration. Anything derived from the data carries
  the same licence (ShareAlike).
- **Disclaimer (from DDInter's terms):** DDInter does not guarantee accuracy or completeness, and
  "the absence of an interaction does not necessarily mean no interactions exist". ElderCare therefore
  never reports a combination as safe.

### ElderCare demonstration brand list

- **File:** `backend/data/egypt_brands.csv` (45 products: English and Arabic brand name, strength,
  dosage form, DDInter ingredient names, WHO ATC code per ingredient).
- **Source:** compiled and verified by the project team (`source_reference = team-verified`);
  ATC codes from the WHO ATC index. A demonstration list, not a complete or official registry.
- **In this repository:** yes.

### Egyptian drug dataset (development aid only)

- `karem505/egyptian-drug-database` (GitHub, `data/egyptian-drugs.csv`). Its README states CC0;
  the repository has no LICENSE file, and the data was built from the Drug Eye registry.
- **Used only** during development to help map Egyptian products to DDInter ingredients.
  **Not shipped and not in this repository.**

## Speech models

| Model | Use | Licence | In this repository |
|---|---|---|---|
| `IbrahimAmin/code-switched-egyptian-arabic-whisper-small` (Hugging Face) | Speech-to-text for voice instructions (`ASR_MODEL` default); fine-tuned from `openai/whisper-small` on FLEURS and `MohamedRashad/arabic-english-code-switching` according to its model card | Apache-2.0 | No; downloaded from Hugging Face on first use |
| `openai/whisper-small` (Hugging Face) | Base model for the evaluation and for the not-yet-run LoRA script | Apache-2.0 | No |
| `NasserHossam/whisper-small-arabic-egyptian` (Hugging Face) | Evaluated as a candidate; not used by the app | Apache-2.0 | No |

## Speech datasets (evaluation only)

| Dataset | Use | Licence / terms | In this repository |
|---|---|---|---|
| `UBC-NLP/Casablanca`, Egyptian subset (test split) | WER/CER evaluation in `ml/asr_eval/` | CC BY-NC-ND 4.0 (non-commercial, no redistribution). Cite the Casablanca paper, EMNLP 2024 | No; only aggregate scores in `ml/asr_eval/results.json` |
| `MightyStudent/Egyptian-ASR-MGB-3` (MGB-3 Egyptian Arabic) | Held-out evaluation; training data for the not-yet-run LoRA script | No licence on the dataset card; MGB-3 challenge data for academic research use, no redistribution. Cite arXiv:1709.07276 | No |

## External service

- **Google Gemini API** (optional, `LLM_PROVIDER=gemini`): catalog name suggestions, the "AI warning,
  unverified" and voice-instruction drafts. Only medicine names, or a transcript with the patient's
  name replaced by `[PATIENT]`, are sent. Use is subject to the provider's terms; no model or data
  from it is included in this repository.

## Bundled assets

### Cairo font

- **Files:** `mobile/assets/fonts/cairo/Cairo-Regular.ttf`, `Cairo-SemiBold.ttf`, `Cairo-Bold.ttf`
  (static files from upstream release v3.116).
- **Licence:** SIL Open Font License, Version 1.1. The full licence text, with the copyright notice,
  is in `mobile/assets/fonts/cairo/OFL.txt`.
- **In this repository:** yes, redistributed under the OFL with its licence file.

### Inter font

- **Files:** `mobile/assets/fonts/inter/Inter-Regular.ttf`, `Inter-SemiBold.ttf`, `Inter-Bold.ttf`
  (static files from the official release v4.1, `github.com/rsms/inter`, file `extras/ttf/` in
  `Inter-4.1.zip`). Used for English text (M16).
- **Licence:** SIL Open Font License, Version 1.1. The full licence text, with the copyright notice,
  is in `mobile/assets/fonts/inter/OFL.txt` (the release's `LICENSE.txt`).
- **In this repository:** yes, redistributed under the OFL with its licence file.

### Brand images

- **Files:** `mobile/assets/brand/logo.png`, `logo.svg` (the ElderCare mark) and `noor.png`
  (the assistant, Noor), from the project's own design file (M16).
- **Source:** provided by the project team; not third-party material.
- **Derived files:** `icon.png`, `icon_foreground.png` and `splash_android12.png` (the logo padded
  to a square by `mobile/tool/make_brand_images.py`), and the Android launcher icons and splash
  images under `mobile/android/app/src/main/res/` made from them by the two tools below.

### Developer tools for the icon and splash (not shipped in the app)

- **`flutter_launcher_icons`** and **`flutter_native_splash`** (pub.dev, MIT licence): dev
  dependencies that write the Android icon and splash resources once; they are not part of the
  built app.

## Test data

All test data in `backend/tests/data/` and `backend/tests/fixtures/` is synthetic and written by the
project team (invented drug names, invented transcripts). No real patient data or recordings are
included anywhere in this repository.
