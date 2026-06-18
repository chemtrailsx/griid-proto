# Model Weights

This directory holds all ML model weight files used by the ATVDS pipeline.

**Do not commit weight files to version control** — they are excluded via `.gitignore`.

## Downloading weights

```bash
make models
# or directly:
bash scripts/download_models.sh
```

## Expected files after download

| File | Size (approx.) | Purpose |
|---|---|---|
| `yolov9c.pt` | ~50 MB | Primary vehicle / road-user detector (YOLOv9-c) |
| `yolov8n.pt` | ~6 MB | Edge/quantised detector + LPR plate detector base |
| `efficientnet_b2_pretrained.pt` | ~29 MB | EfficientNet-B2 backbone for helmet/seatbelt classifiers |
| `helmet_efficientnet_b2.pt` | ~29 MB | Fine-tuned helmet classifier (produced by training pipeline) |
| `seatbelt_efficientnet_b2.pt` | ~29 MB | Fine-tuned seatbelt classifier (produced by training pipeline) |
| `lpr_yolov8n.pt` | ~6 MB | YOLOv8n fine-tuned for license plate detection |
