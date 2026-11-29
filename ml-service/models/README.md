# Model files

This folder holds the export written by notebooks 01 and 03 (the files from the Colab run of 24 Nov 2026 are
committed) (`AML_Waste_Project/export/` on Google
Drive, or `waste_models_export.zip`). Copy these files here:

| File | Needed? | In git? |
|---|---|---|
| `meta.json` | yes | yes |
| `best_cnn.keras` | yes | yes |
| `best_cnn_robust.keras` | if you ran notebook 03 (the service then uses it by default) | yes |
| `best_cnn_robust_noown.keras`, `best_fcnn*.keras` | no, the service does not use them | FCNN files are git-ignored |

The service picks `cnn_robust` if its file is here, otherwise `cnn`. Set `MODEL_KEY=cnn` in `.env`
to force the plain CNN.

`meta.json` is the single source of truth for class names, image size, bins, "not sure" thresholds,
the Grad-CAM layer and test metrics. The service never hard-codes these.

## Retrained models (Phase 5b)

Notebook 04 (`ml/notebooks/04_retrain_from_reviews.ipynb`) continues training CNN-R on donated photos a reviewer
checked, and writes a `candidate/` folder in the same format: `meta.json` + `best_cnn_robust.keras`.

| Folder | What | In git? |
|---|---|---|
| `candidate/` | The retrained model waiting to be tested. The service never answers scans with it; the admin page *Retrain the model* tests it against the served model on reviewed photos neither has trained on | no |
| `previous/` | The model a swap replaced, to copy back if needed | no |

The admin page shows the commands for the swap once a test passes. The candidate's `meta.json` carries no `test_*`
scores (they belonged to the old model); it records what notebook 04 did under `retrained` instead.

