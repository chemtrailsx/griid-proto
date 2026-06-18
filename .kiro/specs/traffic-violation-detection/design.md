# Design Document — Automated Traffic Violation Detection System (ATVDS)

## Overview

The Automated Traffic Violation Detection System (ATVDS) is a full-stack AI platform that detects, classifies, and documents road traffic violations from live camera feeds and batch image/video uploads. It combines state-of-the-art computer vision (YOLOv8/v9), license plate OCR (EasyOCR), explainable AI (Grad-CAM), predictive analytics, and a polished React/Next.js dashboard into a single, containerised product that can run on a GPU workstation or be edge-deployed on a Jetson-class device.

### Design Goals

- **Accuracy first**: mAP ≥ 0.80 across all road-user classes; LPR character accuracy ≥ 0.85.
- **Real-time**: end-to-end latency from frame capture to violation record < 3 s at 10 FPS per camera.
- **Impressive UX**: dark-mode-first Next.js 14 dashboard with live WebSocket feeds, animated heatmaps, severity badges, and XAI saliency overlays.
- **Hackathon-ready beyond requirements**: XAI justification, predictive hotspot forecasting, multi-violation fusion, severity scoring, Prometheus metrics, and edge-quantised model variants all ship in the same Docker Compose stack.

### Key Research Findings

- YOLOv9 (Depthwise Convolutions + C3Ghost) outperforms YOLOv8 on COCO mAP while using less compute — chosen as the primary detector; YOLOv8n used as the quantised edge variant.
- EasyOCR with a fine-tuned CRNN backend achieves high character accuracy on diverse number-plate fonts and remains open-source/free.
- `pytorch-grad-cam` (jacobgil) supports Grad-CAM++ for both CNNs and Vision Transformers and integrates cleanly as a FastAPI post-processor.
- FastAPI + Celery + Redis is the standard Python architecture for GPU-backed async pipelines, enabling instant HTTP responses while heavy inference runs in dedicated worker processes.
- TimescaleDB (PostgreSQL extension) handles both relational violation records and high-throughput time-series metrics in one database — avoiding a separate TSDB sidecar.
- Next.js 14 App Router + Tailwind CSS v4 + `next-themes` + shadcn/ui delivers server-side rendering, zero-flicker dark mode, and a composable component library with minimal boilerplate.


---

## Architecture

### High-Level System Diagram

```mermaid
graph TD
    subgraph Sources
        CAM[RTSP/HTTP Camera Feeds]
        UPLOAD[Batch Image/Video Upload]
    end

    subgraph API Gateway
        GW[FastAPI Gateway<br/>auth · rate-limit · routing]
    end

    subgraph Task Queue
        REDIS[(Redis Broker<br/>+ Result Store)]
        CELERY[Celery Workers<br/>GPU Pool]
    end

    subgraph ML Pipeline
        PRE[Preprocessor<br/>denoise · contrast · gamma · LLE · blur · rain]
        DET[Detector<br/>YOLOv9 / YOLOv8n-edge]
        CLS[Classifier<br/>violation rules engine]
        LPR[LPR Engine<br/>YOLOv8 plate detector + EasyOCR]
        EVG[Evidence Generator<br/>annotator · PNG writer · hash]
        XAI[XAI Module<br/>Grad-CAM++ · confidence intervals]
    end

    subgraph Storage
        PG[(PostgreSQL + TimescaleDB<br/>violation records · metrics · users)]
        S3[MinIO / S3-compat<br/>raw frames · annotated PNGs]
    end

    subgraph Analytics
        ANA[Analytics Engine<br/>aggregations · Prophet forecast · spike detect]
        PROM[Prometheus Metrics<br/>/metrics endpoint]
    end

    subgraph Frontend
        DASH[Next.js 14 Dashboard<br/>dark mode · WebSocket · heatmap · XAI viewer]
    end

    CAM -->|RTSP ingest| GW
    UPLOAD -->|HTTP multipart| GW
    GW -->|enqueue task| REDIS
    REDIS -->|dispatch| CELERY
    CELERY --> PRE --> DET --> CLS --> LPR --> EVG --> XAI
    EVG -->|persist record| PG
    EVG -->|store images| S3
    XAI -->|attach overlay| PG
    ANA -->|read records| PG
    ANA -->|write forecasts| PG
    PROM -->|scrape| PG
    DASH <-->|REST + WebSocket| GW
    GW -->|push violation event| DASH
```

### Component Interaction and Data Flow

1. **Ingestion**: Frames arrive via RTSP pull (background OpenCV thread per camera) or HTTP POST (batch upload). The Gateway validates auth, rate-limits, and publishes a `process_frame` Celery task.
2. **Pipeline execution**: A GPU Celery worker picks up the task and runs the sequential pipeline: Preprocessor → Detector → Classifier → LPR_Engine → Evidence_Generator → XAI_Module.
3. **Persistence**: Completed `ViolationRecord` JSON is written to PostgreSQL; annotated PNG + saliency overlay are stored in MinIO; a WebSocket event is pushed to all subscribed Dashboard clients.
4. **Analytics**: TimescaleDB continuous aggregates materialise hourly rollups. The Analytics Engine runs a Prophet forecast job nightly and writes predictions back to a `forecasts` table.
5. **Dashboard**: Next.js SSR renders the initial page; TanStack Query handles subsequent polling; a dedicated WebSocket connection receives live violation events and updates the review queue and heatmap without full page reloads.


---

## Components and Interfaces

### 1. API Gateway (`backend/app/main.py`)

Built with FastAPI 0.111+. Provides:

| Endpoint | Method | Description |
|---|---|---|
| `/auth/login` | POST | JWT issue (username + password) |
| `/auth/refresh` | POST | Token refresh |
| `/frames/submit` | POST | Submit single frame for analysis |
| `/frames/batch` | POST | Submit ZIP/TAR/video for batch processing |
| `/violations` | GET | List/filter ViolationRecords |
| `/violations/{id}` | GET | Single record with XAI overlay URL |
| `/violations/{id}/status` | PATCH | Operator confirm/dismiss |
| `/analytics/aggregations` | GET | Aggregated stats (violation type, camera, time) |
| `/analytics/report` | GET | Generate CSV/PDF report |
| `/analytics/heatmap` | GET | GeoJSON heatmap data |
| `/analytics/forecast` | GET | 24-hour predictive hotspot data |
| `/config/thresholds` | GET/PUT | Per-violation confidence thresholds |
| `/config/zones` | GET/PUT | No-parking zone polygons |
| `/config/cameras` | GET/PUT | Camera registry + calibration |
| `/users` | GET/POST/PATCH | User management (admin only) |
| `/metrics` | GET | Prometheus-compatible scrape endpoint |
| `/ws/violations` | WS | Real-time violation event stream |
| `/ws/stream/{camera_id}` | WS | Live annotated camera feed |

All REST endpoints require `Authorization: Bearer <JWT>` or `X-API-Key: <key>`. Rate limiting: 100 req/min per key (Redis sliding window). OpenAPI 3.0 schema auto-generated at `/docs`.

### 2. Preprocessor (`backend/app/pipeline/preprocessor.py`)

Pure-Python + OpenCV + scikit-image module. Input: raw image bytes + metadata. Output: normalized NumPy array (1280×720 min) + preprocessing report.

Steps (in order):
1. Format validation and decode (supports JPEG, PNG, TIFF, HEIC via `pillow-heif`).
2. Resolution normalisation with letterboxing to ≥ 1280×720.
3. Denoising: Non-Local Means (fast path) or BM3D (high-quality mode).
4. Contrast normalisation: CLAHE on L channel (LAB space).
5. Gamma correction: adaptive gamma via luminance histogram.
6. Low-light enhancement: Retinex-based MSRCR when mean luminance < 50/255.
7. Motion blur detection: variance of Laplacian; if PSF width > 1.5 px, apply Wiener filter.
8. Rain streak removal: frequency-domain oriented filter (DerainNet-lite fallback).
9. 150 ms hard timeout enforced via `asyncio.wait_for`.

### 3. Detector (`backend/app/pipeline/detector.py`)

YOLOv9-c (default) or YOLOv8n (edge/quantised). Loaded via `ultralytics` SDK.

- Classes: car, motorcycle, truck, bus, auto-rickshaw, bicycle, pedestrian, rider.
- NMS IoU threshold: 0.45; confidence cutoff: 0.50.
- Separate rider detection: YOLOv9 keypoint model identifies individual riders on motorcycles.
- Multi-camera correlation: homography-based cross-FOV matching using `cv2.findHomography`.
- 200 ms hard timeout per frame.

### 4. Classifier (`backend/app/pipeline/classifier.py`)

Rule engine orchestrating specialised sub-classifiers:

| Sub-classifier | Model | Violation |
|---|---|---|
| Helmet | EfficientNet-B2 (fine-tuned) | HELMET_NON_COMPLIANCE |
| Seatbelt | EfficientNet-B2 (fine-tuned) | SEATBELT_NON_COMPLIANCE |
| Triple-riding | Spatial IoU rule (≥3 riders, IoU≥0.30) | TRIPLE_RIDING |
| Signal color | MobileNetV3 or HSV-range detector | RED_LIGHT_VIOLATION |
| Stop-line | Coordinate comparison vs calibration | STOP_LINE_VIOLATION / RED_LIGHT_VIOLATION |
| Wrong-side | Optical flow + direction vector | WRONG_SIDE_DRIVING |
| Illegal parking | Frame-diff stationarity + zone poly | ILLEGAL_PARKING |
| Severity scorer | Weighted lookup table | severity 1–5 |

The Classifier also reads the dynamic threshold store (Redis cache, updated from DB) to apply per-violation confidence thresholds.

### 5. LPR Engine (`backend/app/pipeline/lpr_engine.py`)

- Plate region detector: YOLOv8n fine-tuned on CCPD/OpenALPR datasets.
- OCR: EasyOCR (CRNN backbone, multi-language). Superresolution via ESRGAN applied when plate area < 800 px².
- Regex validation: configurable per-region patterns (India, EU, UAE defaults provided).
- Round-trip normalisation: `normalise(parse(text)) == normalise(text)` enforced in the engine.
- Outputs: `PlateResult(text, status, confidence, bbox)`.

### 6. Evidence Generator (`backend/app/pipeline/evidence_generator.py`)

- Draws bounding boxes, labels, confidence, timestamp, camera ID, and plate region using Pillow + OpenCV.
- Applies GDPR facial blur (MediaPipe Face Detection) when `gdpr_mode=True`.
- Saves annotated PNG with naming: `{camera_id}_{timestamp_iso8601}_{violation_type}.png`.
- Computes SHA-256 hash of the annotated PNG.
- Writes `ViolationRecord` to PostgreSQL and image to MinIO within 500 ms.
- Groups same-frame violations via shared `frame_id`; creates multi-violation summary record.

### 7. XAI Module (`backend/app/pipeline/xai_module.py`)

- Grad-CAM++: uses `pytorch-grad-cam` targeting the last convolutional layer of the classification model.
- Generates saliency overlay PNG stored in MinIO; URL attached to `ViolationRecord.xai_overlay_url`.
- Constructs natural-language justification string from a template + detected evidence.
- Computes bootstrap confidence intervals (90%) around the raw confidence score.

### 8. Analytics Engine (`backend/app/analytics/engine.py`)

- Continuous aggregations run as TimescaleDB scheduled policies (hourly rollups).
- Report generation: Pandas → reportlab (PDF) / csv.writer (CSV); 10 s SLA for ≤ 100 k records.
- Spike detection: rolling 7-day hourly average ± 2 SD threshold, checked every 30 s via Celery beat.
- Forecasting: Facebook Prophet retrained daily (Celery beat cron); predictions stored in `violation_forecasts` table.
- Multi-violation co-occurrence rates: SQL window functions over `violation_records` grouped by `frame_id`.

### 9. Frontend (`frontend/`)

Next.js 14 App Router, TypeScript, Tailwind CSS v4, shadcn/ui, `next-themes`, Recharts, Leaflet.js.

Key page routes:

| Route | Description |
|---|---|
| `/` | Live monitoring view (camera grid + WebSocket overlays) |
| `/violations` | Review queue (sortable, filterable, severity badges) |
| `/violations/[id]` | Record detail (annotated image, XAI overlay, metadata) |
| `/analytics` | Charts, heatmap, forecast, co-occurrence matrix |
| `/batch` | Drag-and-drop batch upload with progress |
| `/config` | Threshold management, zone drawing, camera setup |
| `/admin` | User management, retention policies, API keys |


---

## Data Models

### PostgreSQL Schema

```sql
-- Users and authentication
CREATE TABLE users (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username    TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role        TEXT NOT NULL CHECK (role IN ('viewer','operator','administrator')),
    created_at  TIMESTAMPTZ DEFAULT now(),
    updated_at  TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE api_keys (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID REFERENCES users(id) ON DELETE CASCADE,
    key_hash    TEXT UNIQUE NOT NULL,
    label       TEXT,
    created_at  TIMESTAMPTZ DEFAULT now(),
    expires_at  TIMESTAMPTZ
);

-- Camera registry
CREATE TABLE cameras (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL,
    stream_url      TEXT,
    latitude        DOUBLE PRECISION,
    longitude       DOUBLE PRECISION,
    calibration     JSONB,          -- stop-line coords, lane directions
    no_parking_zones JSONB,         -- array of polygon coordinates
    active          BOOLEAN DEFAULT TRUE
);

-- Core violation records
CREATE TABLE violation_records (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    frame_id            UUID NOT NULL,
    camera_id           UUID REFERENCES cameras(id),
    captured_at         TIMESTAMPTZ NOT NULL,
    violation_type      TEXT NOT NULL,
    confidence_score    FLOAT NOT NULL,
    severity_score      SMALLINT CHECK (severity_score BETWEEN 1 AND 5),
    license_plate_text  TEXT,
    plate_status        TEXT CHECK (plate_status IN ('VERIFIED','UNVERIFIED','PLATE_UNREADABLE')),
    annotated_image_path TEXT,
    annotated_image_hash TEXT,
    raw_metadata        JSONB,
    xai_justification   TEXT,
    xai_overlay_url     TEXT,
    confidence_lower    FLOAT,
    confidence_upper    FLOAT,
    threshold_at_detection FLOAT,
    operator_status     TEXT CHECK (operator_status IN ('PENDING','CONFIRMED','DISMISSED')),
    reviewed_by         UUID REFERENCES users(id),
    reviewed_at         TIMESTAMPTZ,
    is_gdpr_blurred     BOOLEAN DEFAULT FALSE,
    created_at          TIMESTAMPTZ DEFAULT now()
);

-- TimescaleDB hypertable for time-series queries
SELECT create_hypertable('violation_records', 'captured_at');

-- Indexes
CREATE INDEX idx_vr_camera ON violation_records(camera_id, captured_at DESC);
CREATE INDEX idx_vr_plate  ON violation_records(license_plate_text);
CREATE INDEX idx_vr_type   ON violation_records(violation_type, captured_at DESC);
CREATE INDEX idx_vr_severity ON violation_records(severity_score DESC, created_at DESC);

-- Multi-violation grouping
CREATE TABLE violation_groups (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    frame_id    UUID NOT NULL UNIQUE,
    camera_id   UUID REFERENCES cameras(id),
    captured_at TIMESTAMPTZ NOT NULL,
    violation_ids UUID[] NOT NULL,
    summary     JSONB
);

-- Analytics: hourly rollups (TimescaleDB continuous aggregate)
CREATE MATERIALIZED VIEW violation_hourly
WITH (timescaledb.continuous) AS
    SELECT
        time_bucket('1 hour', captured_at) AS bucket,
        camera_id,
        violation_type,
        COUNT(*) AS count,
        AVG(confidence_score) AS avg_confidence,
        AVG(severity_score) AS avg_severity
    FROM violation_records
    GROUP BY bucket, camera_id, violation_type;

-- Predictive forecasts
CREATE TABLE violation_forecasts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    camera_id       UUID REFERENCES cameras(id),
    forecast_hour   TIMESTAMPTZ NOT NULL,
    predicted_count FLOAT NOT NULL,
    is_hotspot      BOOLEAN DEFAULT FALSE,
    mape_7d         FLOAT,
    generated_at    TIMESTAMPTZ DEFAULT now()
);

-- Threshold configuration (per violation type, per camera optional)
CREATE TABLE threshold_config (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    violation_type  TEXT NOT NULL,
    camera_id       UUID REFERENCES cameras(id),  -- NULL = global
    threshold       FLOAT NOT NULL CHECK (threshold BETWEEN 0.5 AND 0.99),
    changed_by      UUID REFERENCES users(id),
    changed_at      TIMESTAMPTZ DEFAULT now(),
    previous_value  FLOAT
);

-- Model performance metrics
CREATE TABLE model_metrics (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    recorded_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    violation_type  TEXT NOT NULL,
    precision_score FLOAT,
    recall_score    FLOAT,
    f1_score        FLOAT,
    map_score       FLOAT,
    sample_count    INT
);
SELECT create_hypertable('model_metrics', 'recorded_at');

-- Audit log
CREATE TABLE audit_log (
    id          BIGSERIAL PRIMARY KEY,
    user_id     UUID,
    action      TEXT NOT NULL,
    target_type TEXT,
    target_id   UUID,
    detail      JSONB,
    source_ip   TEXT,
    occurred_at TIMESTAMPTZ DEFAULT now()
);
```

### ViolationRecord JSON Schema (API / Evidence)

```json
{
  "id": "uuid",
  "frame_id": "uuid",
  "camera_id": "uuid",
  "captured_at": "2024-07-15T14:23:01.123Z",
  "violation_type": "HELMET_NON_COMPLIANCE",
  "confidence_score": 0.93,
  "confidence_lower": 0.87,
  "confidence_upper": 0.97,
  "severity_score": 4,
  "license_plate_text": "MH12AB1234",
  "plate_status": "VERIFIED",
  "annotated_image_path": "cam01_2024-07-15T14:23:01_HELMET_NON_COMPLIANCE.png",
  "annotated_image_hash": "sha256:abc123...",
  "xai_justification": "Rider detected without helmet — head region shows no helmet structure with confidence 0.93",
  "xai_overlay_url": "/media/xai/uuid.png",
  "raw_metadata": {
    "bbox": [120, 45, 300, 220],
    "rider_count": 1,
    "frame_resolution": [1280, 720]
  },
  "operator_status": "PENDING",
  "threshold_at_detection": 0.70
}
```


---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

This system contains pure-function logic layers (preprocessor transforms, bounding-box geometry, threshold gating, serialisation, naming conventions) that are highly amenable to property-based testing. The properties below were derived by analysing each acceptance criterion and applying the classification framework. Integration-only criteria (model mAP, pipeline timing, AWS-style infrastructure) are excluded.

---

### Property 1: Preprocessor Normalises Resolution

*For any* input frame of arbitrary dimensions, the preprocessed output SHALL have pixel dimensions of at least 1280×720, and the aspect ratio of the original content SHALL be preserved within letterboxed padding — no stretching shall occur.

**Validates: Requirements 1.5**

---

### Property 2: NMS Produces Non-Redundant Detections

*For any* set of bounding boxes with associated confidence scores, applying Non-Maximum Suppression with IoU threshold 0.45 SHALL produce a subset where no two surviving boxes have an Intersection-over-Union greater than 0.45.

**Validates: Requirements 2.3**

---

### Property 3: Detection Confidence Gating

*For any* collection of raw detection results from the Detector, every bounding box included in the returned output SHALL have a confidence score ≥ 0.50; no detection below this threshold SHALL appear in the result set.

**Validates: Requirements 2.4**

---

### Property 4: Classifier Threshold Gating

*For any* classification result produced by any sub-classifier (helmet, seatbelt, signal, etc.) where the output confidence score meets or exceeds the currently configured threshold for that violation type, a ViolationRecord SHALL always be created with the correct violation type — and conversely, no ViolationRecord SHALL be created when confidence is below the threshold.

**Validates: Requirements 3.2, 4.2, 6.2**

---

### Property 5: Triple-Riding Detection Threshold

*For any* motorcycle detection with an associated set of rider bounding boxes, a TRIPLE_RIDING ViolationRecord SHALL be created if and only if three or more rider boxes have an IoU ≥ 0.30 with the motorcycle bounding box; with exactly 0–2 qualifying riders no TRIPLE_RIDING record SHALL be created.

**Validates: Requirements 5.1, 5.2**

---

### Property 6: Stop-Line Violation Classification Correctness

*For any* vehicle position relative to a calibrated stop line and any traffic signal state, the system SHALL produce a RED_LIGHT_VIOLATION record if and only if the vehicle's front edge has crossed the stop line and the signal state is RED; a STOP_LINE_VIOLATION record if and only if the front edge has crossed and signal state is unknown; and no record if the vehicle has not crossed the stop line regardless of signal state.

**Validates: Requirements 6.2, 6.3**

---

### Property 7: Wrong-Side Driving Requires Three Confirming Frames

*For any* vehicle trajectory, a WRONG_SIDE_DRIVING ViolationRecord SHALL be created if and only if the vehicle's motion vector deviates more than 120 degrees from the legal direction in at least 3 consecutive frames; a trajectory with fewer than 3 confirming frames SHALL never produce a WRONG_SIDE_DRIVING record.

**Validates: Requirements 7.2, 7.3**

---

### Property 8: Illegal Parking Stationarity Threshold

*For any* vehicle position sequence and configured no-parking zone polygon, an ILLEGAL_PARKING ViolationRecord SHALL be created if and only if the vehicle displacement is < 5 pixels across all 30 consecutive examined frames AND the vehicle centroid lies within the no-parking polygon; fewer than 30 frames or displacement ≥ 5 pixels SHALL never produce an ILLEGAL_PARKING record.

**Validates: Requirements 8.1, 8.2**

---

### Property 9: LPR Area Gating

*For any* detected plate region, OCR SHALL be attempted and a non-empty text result SHALL be attached to the ViolationRecord if and only if the plate region area is ≥ 400 square pixels; a plate region below 400 square pixels SHALL always result in a PLATE_UNREADABLE status.

**Validates: Requirements 9.2, 9.5**

---

### Property 10: LPR Normalisation Round-Trip

*For any* valid license plate string produced by the LPR Engine, applying parse → normalise → format → parse → normalise SHALL produce a string identical to normalise(original); the normalisation function SHALL be idempotent and the full pipeline SHALL be a round-trip.

**Validates: Requirements 9.7**

---

### Property 11: Evidence Artefact Conformance

*For any* finalised ViolationRecord, (a) the `annotated_image_path` field SHALL match the regex `^[A-Za-z0-9_-]+_\d{4}-\d{2}-\d{2}T[\d:\.]+Z?_[A-Z_]+\.png$`, and (b) the `annotated_image_hash` field SHALL be a valid 64-character lowercase hexadecimal string representing the SHA-256 hash of the stored annotated image.

**Validates: Requirements 10.2, 10.6**

---

### Property 12: Multi-Violation Frame Grouping Completeness

*For any* frame in which N ≥ 1 violations are detected, the system SHALL produce exactly N individual ViolationRecords all sharing the same `frame_id`, and when N ≥ 2 with the same license plate, exactly one multi-violation summary record grouping all N records SHALL also be created.

**Validates: Requirements 10.4, 12.1, 12.2**

---

### Property 13: Severity Score Range Invariant

*For any* ViolationRecord created by the system, the `severity_score` field SHALL always be an integer in the closed range [1, 5]; no ViolationRecord shall have a severity_score outside this range regardless of violation type or confidence score.

**Validates: Requirements 16.1**

---

### Property 14: Threshold Historical Immutability

*For any* ViolationRecord in the database, the value stored in `threshold_at_detection` SHALL equal the confidence threshold that was active for that violation type at the moment `captured_at` was recorded, as evidenced by the threshold change audit log; a subsequent threshold change SHALL never alter the `threshold_at_detection` of pre-existing records.

**Validates: Requirements 21.4**

---

### Property 15: API ViolationRecord JSON Round-Trip

*For any* ViolationRecord object returned by the REST API, serialising the object to JSON, deserialising that JSON back to an object, and re-serialising to JSON SHALL produce a byte-for-byte identical JSON document (modulo key ordering, which SHALL be consistent); no data loss or mutation SHALL occur through the serialisation cycle.

**Validates: Requirements 23.6**

---

### Property 16: Authentication Gatekeeping

*For any* HTTP request to any protected API endpoint submitted without a valid JWT or API key, the system SHALL always return an HTTP 401 response and SHALL never return a 2xx or 3xx response; the failed attempt SHALL always be recorded in the audit log.

**Validates: Requirements 19.3**


---

## Error Handling

### Pipeline Errors

| Error Condition | Handling Strategy |
|---|---|
| Frame corrupt / unsupported format | Preprocessor returns `PipelineError(frame_id, "DECODE_FAILED", reason)`; frame not forwarded; error stored in DB |
| Preprocessor timeout (>150 ms) | Celery task marked failed; `asyncio.CancelledError` caught; error event emitted to WS |
| Detector model load failure | Worker fails to start; health check endpoint returns 503; alert raised in Dashboard |
| Detector timeout (>200 ms) | Frame skipped; latency warning emitted |
| No detections returned | Not an error; Evidence Generator produces no records; frame counted as processed |
| LPR plate area < 400 px² | PLATE_UNREADABLE status attached; processing continues |
| OCR produces no text | PLATE_UNREADABLE status attached |
| Evidence write failure (DB/MinIO down) | Celery task retried up to 3× with exponential backoff; after 3 failures, dead-letter queue |
| Camera feed disconnected | Logged with timestamp; auto-reconnect attempted every 5 s; Dashboard shows camera offline badge |
| Batch image decode failure | Image skipped with failure record; batch continues; summary includes failure count |

### API Error Responses

All API errors return structured JSON:
```json
{
  "error": "VIOLATION_NOT_FOUND",
  "message": "No ViolationRecord with id abc123 was found",
  "request_id": "req_xyz"
}
```

Standard HTTP codes: 400 (validation), 401 (auth), 403 (forbidden), 404 (not found), 409 (conflict), 422 (schema), 429 (rate limit with `Retry-After`), 500 (unexpected server error with sanitised message).

### Data Retention and Deletion Errors

Automated retention deletion failures are logged to `audit_log` and retried. Hard deletion failures surface as Dashboard alerts.

---

## Testing Strategy

### Overview

A dual-layer testing approach is used: property-based tests validate universal behavioural invariants (Properties 1–16 above), while example-based unit tests and integration tests validate specific scenarios, infrastructure wiring, and end-to-end pipeline flows.

### Property-Based Testing

**Library**: `hypothesis` (Python) — industry standard PBT library with advanced generators, database for failure persistence, and `@settings(max_examples=200)` for thorough coverage.

Each property maps to a single `@given`-decorated test. Configuration:

```python
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(st....)
def test_property_N_name(input):
    # Feature: traffic-violation-detection, Property N: <property_text>
    ...
```

| Property | Test File | Strategy |
|---|---|---|
| P1: Preprocessor Resolution | `tests/unit/test_preprocessor.py` | `st.integers(1, 8192)` for W/H |
| P2: NMS Non-Redundant | `tests/unit/test_geometry.py` | `st.lists(st.tuples(...))` for boxes |
| P3: Detection Confidence Gating | `tests/unit/test_detector.py` | `st.floats(0, 1)` for scores |
| P4: Classifier Threshold Gating | `tests/unit/test_classifier.py` | `st.floats(0.5, 0.99)` thresholds |
| P5: Triple-Riding | `tests/unit/test_classifier.py` | `st.integers(0, 10)` rider count |
| P6: Stop-Line Classification | `tests/unit/test_classifier.py` | `st.floats`, signal state enum |
| P7: Wrong-Side Frames | `tests/unit/test_classifier.py` | `st.floats(-180, 180)`, frame count |
| P8: Illegal Parking | `tests/unit/test_classifier.py` | displacement, polygon, frame count |
| P9: LPR Area Gating | `tests/unit/test_lpr.py` | `st.integers(0, 10000)` area |
| P10: LPR Round-Trip | `tests/unit/test_lpr.py` | `st.text(alphabet=st.characters(...))` |
| P11: Evidence Artefacts | `tests/unit/test_evidence.py` | `st.builds(ViolationRecord, ...)` |
| P12: Multi-Violation Grouping | `tests/unit/test_evidence.py` | `st.integers(1, 20)` violation count |
| P13: Severity Range | `tests/unit/test_classifier.py` | `st.sampled_from(ViolationType)` |
| P14: Threshold Immutability | `tests/unit/test_threshold.py` | `st.datetimes()`, threshold changes |
| P15: API JSON Round-Trip | `tests/unit/test_api_models.py` | `st.builds(ViolationRecord, ...)` |
| P16: Auth Gatekeeping | `tests/unit/test_auth.py` | `st.text()` invalid tokens, endpoint list |

### Example-Based Unit Tests

Focus areas:
- Specific violation scenarios (known images with ground-truth labels).
- Boundary values: exactly 0.50 confidence, exactly 400 px² plate area, exactly 30 frames, exactly 120-degree deviation.
- Operator workflow: confirm/dismiss, role changes, audit log entries.
- Batch upload with mixed valid/invalid images.
- Dark mode preference persistence in localStorage (frontend).

### Integration Tests

- Full pipeline execution on 20 annotated test images (covers mAP, LPR accuracy, end-to-end latency).
- Camera reconnect behaviour (mock RTSP server, simulate drop).
- TimescaleDB continuous aggregate refresh.
- Prometheus `/metrics` endpoint format validation.
- Webhook delivery on severity-5 records.
- Edge mode offline buffering and sync on reconnect.

### Frontend Tests

- **Component tests**: Vitest + React Testing Library for ViolationCard, HeatmapView, XAISaliencyViewer, BatchUploader, ThresholdConfig.
- **E2E tests**: Playwright covering login flow, violation review, batch upload, dark mode toggle, report download.
- **Accessibility**: `axe-core` integrated into Playwright sweeps; WCAG 2.1 AA target.

### Performance Baseline

Each integration test suite includes a latency assertion:
- Preprocessor: < 150 ms per frame (p99 over 100 frames).
- End-to-end pipeline: < 3 s per frame (p95 over 50 frames on GPU test runner).
- Report generation: < 10 s for 100 k records.

### CI Pipeline

```
GitHub Actions:
  lint → type-check (mypy + tsc) → unit tests (hypothesis + pytest) → integration tests → E2E (Playwright) → docker build + smoke test
```

All property tests use `--hypothesis-seed=0` for reproducibility in CI while allowing random exploration in local runs.


---

## Technology Stack

### Backend

| Layer | Technology | Justification |
|---|---|---|
| API Framework | FastAPI 0.111 | Async-native, auto OpenAPI 3.0, excellent performance; standard choice for Python AI inference services |
| Task Queue | Celery 5.4 + Redis 7 | Proven FastAPI+Celery pattern for GPU-backed async pipelines; Redis doubles as cache for threshold store |
| Object Detection | YOLOv9-c (Ultralytics) | Outperforms YOLOv8 on COCO mAP using Depthwise Conv + C3Ghost; edge variant YOLOv8n for quantised mode |
| Classification | EfficientNet-B2 (torchvision) | Excellent accuracy/efficiency tradeoff for helmet and seatbelt fine-tuning |
| OCR | EasyOCR 1.7 (CRNN) | Open-source, multi-language, fine-tunable; top open-source performer per Roboflow benchmark |
| XAI | pytorch-grad-cam (Grad-CAM++) | Supports CNNs, Vision Transformers; clean integration; actively maintained |
| Image Processing | OpenCV 4.10 + Pillow 10 | Industry standard; covers all preprocessing, annotation, and format conversion needs |
| Forecasting | Prophet (Meta) | Production-proven time-series forecasting; minimal config for daily retraining |
| Database | PostgreSQL 16 + TimescaleDB 2.14 | TimescaleDB hypertables handle both relational records and high-throughput time-series analytics in one DB |
| Object Storage | MinIO (S3-compatible) | Self-hosted S3; edge-deployable; seamless cloud migration path |
| Auth | python-jose (JWT) + passlib (bcrypt) | Standard JWT auth for FastAPI; bcrypt for password hashing |
| Metrics | prometheus-fastapi-instrumentator | Auto-instruments FastAPI; emits Prometheus-compatible `/metrics` |
| Quantisation | ONNX Runtime / TorchScript INT8 | Required for edge hardware (8 GB GPU); reduces memory 2–4× |

### Frontend

| Layer | Technology | Justification |
|---|---|---|
| Framework | Next.js 14 (App Router) | SSR for fast TTI, React 18 server components, built-in API routes |
| Language | TypeScript 5 | Type safety across components and API contracts |
| Styling | Tailwind CSS v4 + shadcn/ui | Utility-first CSS; shadcn/ui provides accessible, unstyled components customised to brand |
| Dark Mode | next-themes | Zero-flicker dark mode with SSR support; persists to localStorage |
| Charts | Recharts 2 | Composable React charts; excellent TypeScript support |
| Maps / Heatmap | Leaflet.js + react-leaflet + Leaflet.heat | Open-source, lightweight; heatmap plugin renders violation density |
| State / Data Fetching | TanStack Query v5 | Cache-aware server state management; handles polling, optimistic updates |
| Real-time | native WebSocket API (useWebSocket hook) | Direct WS connection for violation feed and camera stream; no extra dependency |
| Forms | React Hook Form + Zod | Performant forms with Zod schema validation matching backend models |
| Drag-and-drop Upload | react-dropzone | Battle-tested; supports large file chunked upload |
| Zone Drawing | react-leaflet-draw | Polygon drawing on map canvas for no-parking zone configuration |
| Testing | Vitest + React Testing Library + Playwright | Vitest replaces Jest in Vite/Next.js ecosystem; Playwright for E2E |

### Infrastructure / Deployment

| Component | Technology | Justification |
|---|---|---|
| Containerisation | Docker + Docker Compose | Single `docker compose up` demo; edge-deployable |
| Reverse Proxy | Nginx (Alpine) | TLS termination, static asset serving, WebSocket upgrade |
| GPU Runtime | NVIDIA Container Toolkit | Exposes GPU to Docker containers with `--gpus all` |
| Monitoring | Prometheus + Grafana | Production-grade metrics; Grafana dashboards for model latency, GPU utilisation |
| Log Aggregation | structlog (Python) → stdout → Docker log driver | Structured JSON logs; easy to ship to Loki/ELK in production |
| CI/CD | GitHub Actions | Lint → test → build → smoke test pipeline |

---

## Deployment Architecture

### Docker Compose Stack

```yaml
services:
  nginx:          # Reverse proxy + TLS
  frontend:       # Next.js 14 (port 3000)
  api:            # FastAPI (port 8000) — multiple replicas possible
  worker:         # Celery GPU worker (1+ instances)
  beat:           # Celery beat scheduler (forecasting, spike detection)
  redis:          # Task broker + threshold cache
  postgres:       # PostgreSQL 16 + TimescaleDB extension
  minio:          # Object storage (ports 9000, 9001)
  prometheus:     # Metrics scraper
  grafana:        # Metrics visualisation
```

Shared volumes: `./models:/app/models` (YOLO weights, EfficientNet checkpoints), `postgres_data`, `minio_data`.

### Edge Deployment Mode

```
Edge Node (Jetson AGX Orin / NVIDIA Jetsons, 8–16 GB GPU)
├── api + worker (YOLOv8n INT8 + EfficientNet-B0 FP16)
├── redis
├── postgres (local SQLite fallback for minimal edge)
└── minio (or local disk buffer)

Sync Agent: on connectivity restore →
  POST /sync/violation_records  (chronological, deduplication via ID)
```

Edge containers use `QUANTIZE_MODE=int8` env var; the Detector and Classifier load ONNX/TorchScript INT8 variants. Memory footprint < 6 GB GPU VRAM.

### Scaling Path (Post-Hackathon)

```
Load Balancer (AWS ALB / Nginx)
  ├── API pods (stateless, horizontally scalable)
  ├── Celery worker pods (GPU nodes, auto-scaled by queue depth)
  └── Frontend (Vercel / CloudFront CDN)

Managed Services:
  ├── RDS (PostgreSQL + TimescaleDB extension)
  ├── ElastiCache (Redis)
  └── S3 (replacing MinIO)
```

### Frontend Component Structure

```
frontend/
├── app/
│   ├── layout.tsx              # Root layout, ThemeProvider, auth guard
│   ├── page.tsx                # Redirect to /monitor
│   ├── monitor/
│   │   └── page.tsx            # Live monitoring grid
│   ├── violations/
│   │   ├── page.tsx            # Review queue
│   │   └── [id]/page.tsx       # Record detail with XAI
│   ├── analytics/
│   │   └── page.tsx            # Charts, heatmap, forecast
│   ├── batch/
│   │   └── page.tsx            # Drag-and-drop batch upload
│   ├── config/
│   │   └── page.tsx            # Threshold + zone + camera config
│   └── admin/
│       └── page.tsx            # User management, retention, API keys
├── components/
│   ├── ui/                     # shadcn/ui base components
│   ├── layout/
│   │   ├── Sidebar.tsx
│   │   ├── TopBar.tsx
│   │   └── ThemeToggle.tsx
│   ├── monitor/
│   │   ├── CameraGrid.tsx      # 2×2 live feed grid with WS overlays
│   │   ├── CameraFeedCard.tsx  # Individual camera, bounding box canvas
│   │   └── LiveViolationTicker.tsx
│   ├── violations/
│   │   ├── ViolationQueue.tsx  # Filterable, sortable table
│   │   ├── ViolationCard.tsx   # Thumbnail + badge + plate + score
│   │   ├── ViolationDetail.tsx # Full record with side-by-side images
│   │   ├── XAISaliencyViewer.tsx # Saliency overlay + justification text
│   │   └── SeverityBadge.tsx   # Color-coded 1-5 badge
│   ├── analytics/
│   │   ├── ViolationHeatmap.tsx  # Leaflet + Leaflet.heat
│   │   ├── ViolationTimeline.tsx # Recharts area chart
│   │   ├── CoOccurrenceMatrix.tsx
│   │   ├── ForecastChart.tsx     # Prophet output + MAPE
│   │   └── ModelMetricsPanel.tsx # Per-class F1, mAP, sparklines
│   ├── batch/
│   │   ├── BatchDropzone.tsx
│   │   └── BatchProgressBar.tsx
│   └── config/
│       ├── ThresholdSliders.tsx
│       ├── ZoneDrawer.tsx       # react-leaflet-draw polygon tool
│       └── CameraForm.tsx
├── hooks/
│   ├── useViolationStream.ts   # WebSocket violation feed
│   ├── useCameraStream.ts      # WebSocket camera feed
│   └── useThresholds.ts        # TanStack Query threshold config
├── lib/
│   ├── api.ts                  # Typed API client (fetch wrapper)
│   ├── auth.ts                 # JWT handling
│   └── utils.ts
└── types/
    └── index.ts                # ViolationRecord, Camera, etc. (mirrors backend Pydantic models)
```

