#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# scripts/download_models.sh
#
# Downloads all model weights required by the ATVDS pipeline into ./models/
#
# Usage:
#   bash scripts/download_models.sh
#
# Dependencies:
#   - wget  (or curl as fallback)
#   - Python 3.11 with 'ultralytics' package installed (for YOLO downloads)
#
# Models downloaded:
#   1. YOLOv9-c          — primary vehicle / road-user detector
#   2. YOLOv8n           — quantised edge detector + LPR plate detector base
#   3. EfficientNet-B2   — backbone for helmet / seatbelt classifiers
#
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

MODELS_DIR="${MODELS_DIR:-$(dirname "$0")/../models}"
mkdir -p "$MODELS_DIR"

# ── Colour helpers ────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
info()    { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*" >&2; exit 1; }

# ── Download helper ───────────────────────────────────────────────────────────
download() {
    local url="$1"
    local dest="$2"
    local name
    name=$(basename "$dest")

    if [[ -f "$dest" ]]; then
        info "$name already exists — skipping download."
        return 0
    fi

    info "Downloading $name …"
    if command -v wget &>/dev/null; then
        wget -q --show-progress -O "$dest" "$url"
    elif command -v curl &>/dev/null; then
        curl -fsSL --progress-bar -o "$dest" "$url"
    else
        error "Neither wget nor curl found. Please install one and retry."
    fi
    info "$name downloaded successfully."
}

# ── Verify checksum (optional, skip if sha256sum not available) ───────────────
verify_sha256() {
    local file="$1"
    local expected="$2"
    if ! command -v sha256sum &>/dev/null; then
        warn "sha256sum not found — skipping integrity check for $(basename "$file")."
        return 0
    fi
    local actual
    actual=$(sha256sum "$file" | awk '{ print $1 }')
    if [[ "$actual" == "$expected" ]]; then
        info "Checksum OK: $(basename "$file")"
    else
        error "Checksum MISMATCH for $(basename "$file")!\n  Expected: $expected\n  Got:      $actual"
    fi
}

# ─────────────────────────────────────────────────────────────────────────────
# 1. YOLOv9-c  (primary detector)
#    Official release from WongKinYiu/yolov9
# ─────────────────────────────────────────────────────────────────────────────
YOLOV9C_URL="https://github.com/WongKinYiu/yolov9/releases/download/v0.1/yolov9-c.pt"
YOLOV9C_DEST="$MODELS_DIR/yolov9c.pt"
download "$YOLOV9C_URL" "$YOLOV9C_DEST"

# ─────────────────────────────────────────────────────────────────────────────
# 2. YOLOv8n  (edge / quantised detector + LPR plate detector base)
#    Official Ultralytics release
# ─────────────────────────────────────────────────────────────────────────────
YOLOV8N_DEST="$MODELS_DIR/yolov8n.pt"
if [[ -f "$YOLOV8N_DEST" ]]; then
    info "yolov8n.pt already exists — skipping download."
else
    info "Downloading yolov8n.pt via Ultralytics Python SDK …"
    python3 - <<'PYEOF'
from ultralytics import YOLO
import shutil, os
m = YOLO("yolov8n.pt")          # downloads to ~/.ultralytics/assets/ on first run
src = m.ckpt_path
dest = os.path.join(os.environ.get("MODELS_DIR", "models"), "yolov8n.pt")
os.makedirs(os.path.dirname(dest), exist_ok=True)
shutil.copy(src, dest)
print(f"Copied {src} → {dest}")
PYEOF
fi

# ─────────────────────────────────────────────────────────────────────────────
# 3. EfficientNet-B2  (helmet / seatbelt classifier backbone)
#    torchvision pretrained weights — downloads to torch hub cache.
#    We export a state-dict copy into models/ for reproducibility.
# ─────────────────────────────────────────────────────────────────────────────
EFFICIENTNET_DEST="$MODELS_DIR/efficientnet_b2_pretrained.pt"
if [[ -f "$EFFICIENTNET_DEST" ]]; then
    info "efficientnet_b2_pretrained.pt already exists — skipping download."
else
    info "Downloading EfficientNet-B2 pretrained weights via torchvision …"
    python3 - <<'PYEOF'
import torch, os
from torchvision.models import efficientnet_b2, EfficientNet_B2_Weights
weights = EfficientNet_B2_Weights.IMAGENET1K_V1
model = efficientnet_b2(weights=weights)
dest = os.path.join(os.environ.get("MODELS_DIR", "models"), "efficientnet_b2_pretrained.pt")
os.makedirs(os.path.dirname(dest), exist_ok=True)
torch.save(model.state_dict(), dest)
print(f"Saved EfficientNet-B2 state dict → {dest}")
PYEOF
fi

# ─────────────────────────────────────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────────────────────────────────────
echo ""
info "All model weights are ready in: $MODELS_DIR"
echo ""
ls -lh "$MODELS_DIR"
echo ""
info "Next step: run 'make up' to start the full ATVDS stack."
