# Implementation Plan: Automated Traffic Violation Detection System (ATVDS)

## Overview

Full-stack AI platform built with Python/FastAPI/Celery/Redis/PostgreSQL+TimescaleDB/MinIO on the backend, YOLOv9+EfficientNet-B2+EasyOCR+Grad-CAM++ in the ML pipeline, and Next.js 14/TypeScript/Tailwind CSS v4/shadcn/ui on the frontend, orchestrated via Docker Compose. Tasks are ordered from foundational infrastructure through ML pipeline, API layer, analytics engine, frontend, and finally integration and performance validation.

---

## Tasks

- [ ] 1. Project scaffolding, Docker Compose stack, and environment configuration
  - [x] 1.1 Create monorepo directory structure and root configuration files
    - Create `backend/`, `frontend/`, `models/`, `scripts/`, `tests/`, `.github/` root directories
    - Add root `.gitignore`, `.env.example`, `Makefile` with `make up / make test / make lint` targets
    - Add `pyproject.toml` (Poetry) with Python 3.11, pin all backend dependencies (FastAPI 0.111, Celery 5.4, ultralytics, torch, torchvision, easyocr, opencv-python-headless, pillow-heif, scikit-image, pytorch-grad-cam, prophet, psycopg2-binary, sqlalchemy, alembic, python-jose, passlib, prometheus-fastapi-instrumentator, structlog, hypothesis)
    - Add `frontend/package.json` pinning all frontend dependencies (Next.js 14, TypeScript 5, Tailwind CSS v4, shadcn/ui, next-themes, recharts, leaflet, react-leaflet, react-leaflet-draw, leaflet.heat, tanstack/react-query v5, react-hook-form, zod, react-dropzone, vitest, @testing-library/react, playwright)
    - _Requirements: 14.1, 14.3, 19.1, 24.1_

  - [x] 1.2 Write Docker Compose stack with all services
    - Define services: `nginx`, `frontend`, `api`, `worker`, `beat`, `redis`, `postgres`, `minio`, `prometheus`, `grafana`
    - Configure NVIDIA Container Toolkit runtime for `worker` service (`deploy.resources.reservations.devices`)
    - Add shared volume mounts: `./models:/app/models`, `postgres_data`, `minio_data`, `prometheus_data`, `grafana_data`
    - Write `nginx/nginx.conf` with reverse proxy rules, WebSocket upgrade headers, and static asset caching
    - Write `backend/Dockerfile` (multi-stage: builder + runtime, non-root user, CUDA base image)
    - Write `frontend/Dockerfile` (multi-stage: deps → build → runner with Next.js standalone output)
    - _Requirements: 14.1, 14.3, 24.1_

  - [x] 1.3 Configure Prometheus scrape config and Grafana provisioning
    - Write `prometheus/prometheus.yml` scraping `api:8000/metrics` at 15 s interval
    - Add Grafana datasource and dashboard provisioning files for GPU utilisation, inference latency, and violation throughput
    - _Requirements: 20.4_


- [x] 2. Database schema, migrations, and ORM layer
  - [x] 2.1 Write Alembic initial migration with full PostgreSQL schema
    - Create all tables from the design: `users`, `api_keys`, `cameras`, `violation_records`, `violation_groups`, `violation_forecasts`, `threshold_config`, `model_metrics`, `audit_log`
    - Add TimescaleDB `create_hypertable` calls for `violation_records` and `model_metrics` in the migration `upgrade()` function
    - Add all indexes: `idx_vr_camera`, `idx_vr_plate`, `idx_vr_type`, `idx_vr_severity`
    - Create `violation_hourly` continuous aggregate materialized view with TimescaleDB policy
    - _Requirements: 10.3, 13.1, 20.1, 21.3_

  - [x] 2.2 Implement SQLAlchemy ORM models and Pydantic schemas
    - Write SQLAlchemy mapped classes in `backend/app/models/` mirroring every table
    - Write Pydantic v2 request/response schemas in `backend/app/schemas/` including the full `ViolationRecord` JSON schema from the design
    - Implement `ViolationRecord.model_config = ConfigDict(json_encoders=...)` ensuring deterministic key-ordering for round-trip serialisation
    - _Requirements: 10.3, 23.3, 23.6_

  - [ ]* 2.3 Write property test for ViolationRecord JSON round-trip (Property 15)
    - **Property 15: API ViolationRecord JSON Round-Trip**
    - **Validates: Requirements 23.6**
    - Use `st.builds(ViolationRecordSchema, ...)` to generate arbitrary records; assert `json.loads(record.model_dump_json()) == json.loads(record.model_dump_json())` after double serialisation cycle
    - File: `tests/unit/test_api_models.py`

  - [x] 2.4 Implement database session factory and MinIO client utility
    - Write `backend/app/db/session.py` with async SQLAlchemy engine, session factory, and `get_db` FastAPI dependency
    - Write `backend/app/storage/minio_client.py` wrapping `boto3` / `minio` SDK: `upload_image`, `get_presigned_url`, `delete_object`
    - _Requirements: 10.1, 10.2, 22.2_


- [ ] 3. Preprocessor pipeline module
  - [ ] 3.1 Implement `Preprocessor` class with full enhancement pipeline
    - Write `backend/app/pipeline/preprocessor.py` executing steps in design order: format validation + HEIC decode, resolution normalisation with letterboxing (≥ 1280×720), Non-Local Means denoising, CLAHE contrast normalisation (LAB), adaptive gamma correction, Retinex MSRCR low-light enhancement (mean luminance < 50), Wiener/sharpening filter (PSF width > 1.5 px), frequency-domain rain-streak removal
    - Enforce 150 ms hard timeout using `asyncio.wait_for`; on timeout return `PipelineError(frame_id, "TIMEOUT", reason)`
    - On corrupt/unsupported input return `PipelineError(frame_id, "DECODE_FAILED", reason)` without forwarding frame
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_

  - [ ]* 3.2 Write property test for preprocessor resolution normalisation (Property 1)
    - **Property 1: Preprocessor Normalises Resolution**
    - **Validates: Requirements 1.5**
    - Use `st.integers(min_value=1, max_value=8192)` for input width and height; assert output width ≥ 1280, output height ≥ 720; assert aspect ratio preserved within ±0.01 tolerance (letterbox padding only)
    - File: `tests/unit/test_preprocessor.py`

  - [ ]* 3.3 Write unit tests for preprocessor boundary and error conditions
    - Test exactly-150 ms timeout boundary; corrupt byte input; unsupported format (BMP with wrong magic bytes); luminance=50 boundary (no LLE); PSF=1.5 boundary (no sharpening)
    - _Requirements: 1.2, 1.3, 1.6, 1.7_
    - File: `tests/unit/test_preprocessor.py`


- [ ] 4. Detector module with NMS and confidence gating
  - [ ] 4.1 Implement `Detector` class wrapping YOLOv9/YOLOv8n
    - Write `backend/app/pipeline/detector.py` loading `ultralytics` YOLOv9-c (default) or YOLOv8n (when `QUANTIZE_MODE=int8`)
    - Detect all 8 road-user classes; apply NMS at IoU 0.45; discard detections below confidence 0.50
    - Implement separate rider keypoint detection for triple-riding analysis
    - Implement homography-based multi-camera cross-FOV correlation via `cv2.findHomography`
    - Enforce 200 ms hard timeout per frame; on timeout skip frame and emit latency warning
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [ ]* 4.2 Write property test for NMS non-redundancy (Property 2)
    - **Property 2: NMS Produces Non-Redundant Detections**
    - **Validates: Requirements 2.3**
    - Use `st.lists(st.tuples(st.floats(0,1280), st.floats(0,720), st.floats(0,1280), st.floats(0,720)), min_size=0, max_size=50)` for bounding boxes; assert all surviving box pairs have IoU ≤ 0.45
    - File: `tests/unit/test_geometry.py`

  - [ ]* 4.3 Write property test for detection confidence gating (Property 3)
    - **Property 3: Detection Confidence Gating**
    - **Validates: Requirements 2.4**
    - Use `st.lists(st.floats(0.0, 1.0))` for raw scores; assert every detection in the returned set has confidence ≥ 0.50 and every score < 0.50 is absent
    - File: `tests/unit/test_detector.py`

  - [ ]* 4.4 Write unit tests for detector boundary conditions
    - Test confidence exactly 0.50 (included) vs 0.4999 (excluded); IoU exactly 0.45 (suppressed) vs 0.4499 (kept); empty frame (no detections); single detection frame
    - _Requirements: 2.3, 2.4_
    - File: `tests/unit/test_detector.py`


- [ ] 5. Classifier rule engine and all violation sub-classifiers
  - [ ] 5.1 Implement `Classifier` orchestrator with dynamic threshold loading
    - Write `backend/app/pipeline/classifier.py` as the rule-engine dispatcher reading per-violation thresholds from Redis cache (populated from `threshold_config` table); assign severity score 1–5 via weighted lookup table
    - _Requirements: 3.2, 4.2, 16.1, 21.2, 21.4_

  - [ ]* 5.2 Write property test for classifier threshold gating (Property 4)
    - **Property 4: Classifier Threshold Gating**
    - **Validates: Requirements 3.2, 4.2, 6.2**
    - Use `st.floats(0.5, 0.99)` for configured threshold; `st.floats(0.0, 1.0)` for raw score; assert ViolationRecord created iff score ≥ threshold; assert no record when score < threshold
    - File: `tests/unit/test_classifier.py`

  - [ ] 5.3 Implement helmet and seatbelt sub-classifiers (EfficientNet-B2)
    - Load fine-tuned EfficientNet-B2 weights for helmet and seatbelt; crop head/torso ROI from rider/car bounding box; classify; produce `HELMET_NON_COMPLIANCE` or `SEATBELT_NON_COMPLIANCE` record when confidence ≥ threshold
    - Mark as `INCONCLUSIVE` when head region occlusion > 60% or window tint prevents analysis; do not create violation record in that case
    - _Requirements: 3.1, 3.2, 3.3, 4.1, 4.2, 4.3_

  - [ ] 5.4 Implement triple-riding spatial IoU sub-classifier
    - Associate rider bounding boxes to motorcycle using IoU ≥ 0.30; count qualifying riders; create `TRIPLE_RIDING` record with `rider_count` in metadata when count ≥ 3
    - _Requirements: 5.1, 5.2, 5.3_

  - [ ]* 5.5 Write property test for triple-riding detection threshold (Property 5)
    - **Property 5: Triple-Riding Detection Threshold**
    - **Validates: Requirements 5.1, 5.2**
    - Use `st.integers(0, 10)` for rider count and `st.floats(0.0, 1.0)` for per-rider IoU; assert TRIPLE_RIDING record created iff count ≥ 3 qualifying riders (IoU ≥ 0.30); assert no record for 0–2 qualifying riders
    - File: `tests/unit/test_classifier.py`

  - [ ] 5.6 Implement stop-line and red-light sub-classifier
    - Compare vehicle front bounding-box edge against calibrated stop-line coordinates; infer signal color via MobileNetV3 when no external signal-phase data provided (≥ 0.90 accuracy target); create `RED_LIGHT_VIOLATION` (crossed + RED) or `STOP_LINE_VIOLATION` (crossed + unknown signal); no record if not crossed
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [ ]* 5.7 Write property test for stop-line classification correctness (Property 6)
    - **Property 6: Stop-Line Violation Classification Correctness**
    - **Validates: Requirements 6.2, 6.3**
    - Use `st.floats()` for vehicle front-edge position and stop-line position; `st.sampled_from(["RED","GREEN","UNKNOWN"])` for signal state; assert exactly the correct record type (RED_LIGHT_VIOLATION / STOP_LINE_VIOLATION / none) for every input combination
    - File: `tests/unit/test_classifier.py`

  - [ ] 5.8 Implement wrong-side driving sub-classifier using optical flow
    - Compute per-vehicle motion vectors from ≥ 2 consecutive frames via optical flow; compare direction against configured lane direction; require 3 consecutive confirming frames (> 120° deviation) before creating `WRONG_SIDE_DRIVING` record; infer dominant flow when lane config absent
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

  - [ ]* 5.9 Write property test for wrong-side driving frame confirmation requirement (Property 7)
    - **Property 7: Wrong-Side Driving Requires Three Confirming Frames**
    - **Validates: Requirements 7.2, 7.3**
    - Use `st.floats(-180.0, 180.0)` for deviation angle and `st.integers(0, 10)` for confirming frame count; assert record created iff deviation > 120° AND count ≥ 3; assert no record for any combination that fails either condition
    - File: `tests/unit/test_classifier.py`

  - [ ] 5.10 Implement illegal parking sub-classifier with zone polygon check
    - Track vehicle displacement across 30 consecutive frames; create `ILLEGAL_PARKING` record iff displacement < 5 px across all 30 frames AND vehicle centroid lies within a configured no-parking zone polygon; use `shapely` for point-in-polygon test
    - _Requirements: 8.1, 8.2, 8.3_

  - [ ]* 5.11 Write property test for illegal parking stationarity threshold (Property 8)
    - **Property 8: Illegal Parking Stationarity Threshold**
    - **Validates: Requirements 8.1, 8.2**
    - Use `st.floats(0.0, 20.0)` for displacement and `st.integers(1, 50)` for frame count; use `st.lists(st.tuples(st.floats(), st.floats()), min_size=3)` for polygon and centroid point; assert record created iff displacement < 5.0 AND count ≥ 30 AND centroid in polygon
    - File: `tests/unit/test_classifier.py`

  - [ ]* 5.12 Write property test for severity score range invariant (Property 13)
    - **Property 13: Severity Score Range Invariant**
    - **Validates: Requirements 16.1**
    - Use `st.sampled_from(ViolationType)` and `st.floats(0.0, 1.0)` for confidence; assert severity_score is always an integer in [1, 5] for any combination
    - File: `tests/unit/test_classifier.py`


- [ ] 6. LPR Engine — plate detection, OCR, and validation
  - [ ] 6.1 Implement `LPREngine` with YOLOv8n plate detector, EasyOCR, and regex validation
    - Write `backend/app/pipeline/lpr_engine.py`; detect plate region with YOLOv8n fine-tuned on CCPD/OpenALPR; apply ESRGAN super-resolution when plate area < 800 px²; run EasyOCR CRNN; validate against configurable per-region regex patterns (India, EU, UAE defaults); output `PlateResult(text, status, confidence, bbox)`
    - Attach `PLATE_UNREADABLE` status (never empty) when area < 400 px² or plate obstructed; attach `UNVERIFIED` when OCR text fails regex
    - Implement `normalise(parse(text))` idempotent round-trip function
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7_

  - [ ]* 6.2 Write property test for LPR area gating (Property 9)
    - **Property 9: LPR Area Gating**
    - **Validates: Requirements 9.2, 9.5**
    - Use `st.integers(0, 10000)` for plate area; assert OCR attempted and non-empty text returned iff area ≥ 400; assert PLATE_UNREADABLE status iff area < 400
    - File: `tests/unit/test_lpr.py`

  - [ ]* 6.3 Write property test for LPR normalisation round-trip (Property 10)
    - **Property 10: LPR Normalisation Round-Trip**
    - **Validates: Requirements 9.7**
    - Use `st.text(alphabet=st.characters(whitelist_categories=('Lu','Nd')), min_size=4, max_size=12)` for plate strings; assert `normalise(parse(normalise(text))) == normalise(text)` for all inputs
    - File: `tests/unit/test_lpr.py`

  - [ ]* 6.4 Write unit tests for LPR boundary and multi-region validation
    - Test area exactly 400 px² (OCR attempted), 399 px² (PLATE_UNREADABLE); test all three regex patterns (India, EU, UAE); test OCR producing no characters → PLATE_UNREADABLE; test tilt at 45° boundary
    - _Requirements: 9.3, 9.5, 9.6_
    - File: `tests/unit/test_lpr.py`


- [ ] 7. Evidence Generator — annotation, storage, and multi-violation grouping
  - [ ] 7.1 Implement `EvidenceGenerator` with bounding-box annotation and PNG persistence
    - Write `backend/app/pipeline/evidence_generator.py`; draw bounding boxes, labels, confidence scores, timestamp, camera ID, and highlighted plate region using Pillow + OpenCV
    - Save annotated PNG with naming `{camera_id}_{timestamp_iso8601}_{violation_type}.png`; compute SHA-256 hash; store PNG to MinIO; write `ViolationRecord` to PostgreSQL — all within 500 ms
    - Apply GDPR facial blur via MediaPipe Face Detection when `gdpr_mode=True`; set `is_gdpr_blurred=True` on record
    - _Requirements: 10.1, 10.2, 10.3, 10.5, 10.6, 22.4_

  - [ ] 7.2 Implement multi-violation frame grouping and shared `frame_id` linking
    - Create one `ViolationRecord` per violation per frame; link records sharing the same frame via `frame_id`; when N ≥ 2 violations share a `license_plate_text`, write one `violation_groups` summary record
    - Record `threshold_at_detection` from the current Redis threshold cache at the moment of record creation — never modify historical records when threshold changes later
    - _Requirements: 10.4, 12.1, 12.2, 21.4_

  - [ ]* 7.3 Write property test for evidence artefact conformance (Property 11)
    - **Property 11: Evidence Artefact Conformance**
    - **Validates: Requirements 10.2, 10.6**
    - Use `st.builds(ViolationRecord, ...)` to generate arbitrary finalized records; assert `annotated_image_path` matches regex `^[A-Za-z0-9_-]+_\d{4}-\d{2}-\d{2}T[\d:\.]+Z?_[A-Z_]+\.png$`; assert `annotated_image_hash` is a 64-character lowercase hex string
    - File: `tests/unit/test_evidence.py`

  - [ ]* 7.4 Write property test for multi-violation frame grouping completeness (Property 12)
    - **Property 12: Multi-Violation Frame Grouping Completeness**
    - **Validates: Requirements 10.4, 12.1, 12.2**
    - Use `st.integers(1, 20)` for violation count N; assert exactly N ViolationRecords all share `frame_id`; assert exactly one `violation_groups` summary record created when N ≥ 2 and records share `license_plate_text`; assert no summary record when N = 1
    - File: `tests/unit/test_evidence.py`

  - [ ]* 7.5 Write property test for threshold historical immutability (Property 14)
    - **Property 14: Threshold Historical Immutability**
    - **Validates: Requirements 21.4**
    - Use `st.datetimes()` for `captured_at` and `st.floats(0.5, 0.99)` for threshold values at different times; simulate threshold change after record creation; assert `threshold_at_detection` on pre-existing records remains equal to the threshold active at `captured_at` and is never mutated
    - File: `tests/unit/test_threshold.py`


- [ ] 8. XAI Module — Grad-CAM++, confidence intervals, and justification text
  - [ ] 8.1 Implement `XAIModule` with Grad-CAM++ saliency overlay generation
    - Write `backend/app/pipeline/xai_module.py` using `pytorch-grad-cam` targeting the last convolutional layer of EfficientNet-B2; generate saliency overlay PNG; upload to MinIO; attach `xai_overlay_url` to `ViolationRecord`
    - Build natural-language justification string from template + detected evidence (e.g., "Rider detected without helmet — head region shows no helmet structure with confidence 0.93"); attach as `xai_justification`
    - Compute bootstrap confidence intervals (90%) around raw confidence score; store as `confidence_lower` and `confidence_upper`
    - _Requirements: 11.1, 11.2, 11.3_

  - [ ]* 8.2 Write unit tests for XAI justification and saliency generation
    - Test justification template for each violation type; test confidence interval bounds satisfy `lower ≤ score ≤ upper`; test saliency overlay URL format
    - _Requirements: 11.1, 11.2, 11.3_
    - File: `tests/unit/test_xai.py`

- [ ] 9. Checkpoint — Core ML pipeline complete
  - Ensure all core pipeline unit tests and property tests pass; run `pytest tests/unit/ --hypothesis-seed=0 -q`; ask the user if questions arise before proceeding to the API layer.


- [ ] 10. Authentication, RBAC, and audit logging
  - [ ] 10.1 Implement JWT authentication and password hashing
    - Write `backend/app/auth/` with `python-jose` JWT issue/refresh, `passlib` bcrypt hashing, and FastAPI `Depends`-based auth guard
    - Implement session invalidation after 8 hours of inactivity; store last-activity timestamp in Redis
    - Write `GET /auth/login`, `POST /auth/refresh` endpoints
    - _Requirements: 19.1, 19.4_

  - [ ] 10.2 Implement RBAC middleware and role enforcement
    - Define `viewer`, `operator`, `administrator` role hierarchy; add `require_role(role)` FastAPI dependency decorator
    - Implement role-change propagation: when an Administrator PATCHes a user's role, invalidate their cached permissions in Redis within 60 s
    - Return HTTP 401 for unauthenticated requests; HTTP 403 for insufficient role; log both to `audit_log` with source IP
    - _Requirements: 19.2, 19.3, 19.5_

  - [ ] 10.3 Implement API key management endpoints
    - Write `POST /users`, `GET /users`, `PATCH /users/{id}` (admin only); `POST /users/{id}/api-keys`, `DELETE /users/{id}/api-keys/{key_id}`
    - Hash API keys with SHA-256 before storing; validate `X-API-Key` header on every protected endpoint
    - _Requirements: 19.2, 23.2_

  - [ ]* 10.4 Write property test for authentication gatekeeping (Property 16)
    - **Property 16: Authentication Gatekeeping**
    - **Validates: Requirements 19.3**
    - Use `st.text()` to generate arbitrary invalid tokens and `st.sampled_from(PROTECTED_ENDPOINTS)` for endpoints; assert every request with an invalid/missing token returns HTTP 401 and never 2xx/3xx; assert every attempt is logged in `audit_log`
    - File: `tests/unit/test_auth.py`

  - [ ]* 10.5 Write unit tests for RBAC role boundaries and session expiry
    - Test viewer cannot PATCH status; operator cannot access /admin; role change propagation within 60 s; session timeout after 8 h inactivity
    - _Requirements: 19.2, 19.4, 19.5_
    - File: `tests/unit/test_auth.py`


- [ ] 11. FastAPI REST endpoints, rate limiting, and OpenAPI schema
  - [ ] 11.1 Implement frame submission, violation retrieval, and status update endpoints
    - Write `POST /frames/submit` (single frame → Celery task → return task ID), `POST /frames/batch` (ZIP/TAR/video → batch Celery chain)
    - Write `GET /violations` with filter params (date range, type, camera_id, plate substring, min_confidence, severity), pagination, and default sort by descending severity; `GET /violations/{id}`; `PATCH /violations/{id}/status` (confirm/dismiss — writes `reviewed_by`, `reviewed_at`, logs to `audit_log`)
    - Return HTTP 401 for unauthenticated and HTTP 403 for insufficient role on every endpoint
    - _Requirements: 10.8, 15.4, 15.8, 19.2, 19.3, 23.1, 23.4_

  - [ ] 11.2 Implement configuration endpoints with Redis cache invalidation
    - Write `GET/PUT /config/thresholds`: read/write `threshold_config` table; publish cache-bust event to Redis; apply new thresholds within 5 s; log change with `previous_value`, `new_value`, `changed_by`, timestamp
    - Write `GET/PUT /config/zones` and `GET/PUT /config/cameras`
    - _Requirements: 21.1, 21.2, 21.3_

  - [ ] 11.3 Implement rate limiting middleware and analytics endpoints
    - Add Redis sliding-window rate limiter (100 req/min per API key); return HTTP 429 with `Retry-After` header when exceeded
    - Write `GET /analytics/aggregations`, `GET /analytics/report` (CSV/PDF generation ≤ 10 s for 100 k records), `GET /analytics/heatmap` (GeoJSON), `GET /analytics/forecast`
    - Write `GET /metrics` Prometheus endpoint via `prometheus-fastapi-instrumentator`
    - _Requirements: 13.1, 13.2, 13.5, 20.4, 23.5_

  - [ ]* 11.4 Write unit tests for API error codes and rate limiting
    - Test 401 on missing token; 403 on wrong role; 404 on unknown ID; 409 on duplicate; 429 on rate limit burst; 422 on schema error; `Retry-After` header present
    - _Requirements: 19.3, 23.3, 23.5_
    - File: `tests/unit/test_api_endpoints.py`


- [ ] 12. WebSocket endpoints and real-time event push
  - [ ] 12.1 Implement WebSocket violation event stream and live camera feed endpoints
    - Write `GET /ws/violations` WebSocket handler: on new `ViolationRecord` persisted, push JSON event to all connected subscribers within 2 s
    - Write `GET /ws/stream/{camera_id}` WebSocket handler: stream annotated JPEG frames from the live camera processing loop; push latency warning event when end-to-end latency > 3 s
    - Implement connection manager with subscribe/unsubscribe and graceful disconnect handling
    - _Requirements: 13.3, 14.2, 15.1_

  - [ ] 12.2 Implement Celery workers and beat scheduler tasks
    - Write `backend/app/workers/pipeline_worker.py`: `process_frame` Celery task (GPU pool, runs full ML pipeline); `process_batch` task chain; retry up to 3× with exponential backoff on DB/MinIO failures; dead-letter queue after 3 failures
    - Write `backend/app/workers/beat_tasks.py`: `spike_detection_task` (every 30 s), `forecast_retrain_task` (daily cron), `retention_cleanup_task` (daily cron), `model_metrics_task` (every 24 h rolling window)
    - Write RTSP ingest loop in `backend/app/ingest/rtsp_reader.py`: OpenCV background thread per camera, auto-reconnect within 5 s on disconnect, log disconnection with timestamp
    - _Requirements: 13.6, 14.1, 14.4, 17.3, 20.1, 22.2_

  - [ ]* 12.3 Write unit tests for WebSocket event delivery and RTSP reconnection
    - Test WS event delivered within simulated 2 s; latency warning fires when delay > 3 s; camera offline detection logs timestamp; reconnection attempted after 5 s
    - _Requirements: 13.3, 14.2, 14.4_
    - File: `tests/unit/test_websocket.py`


- [ ] 13. Analytics Engine — aggregations, spike detection, forecasting, and model metrics
  - [ ] 13.1 Implement aggregation queries and report generation
    - Write `backend/app/analytics/engine.py` querying TimescaleDB continuous aggregate `violation_hourly` for groupings by type, camera, hour, day-of-week; generate CSV via `csv.writer` and PDF via `reportlab` within 10 s for ≤ 100 k records
    - Implement GeoJSON heatmap data builder from camera GPS coordinates and violation counts
    - Implement multi-violation co-occurrence rate SQL using window functions grouped by `frame_id`
    - _Requirements: 13.1, 13.2, 13.5, 12.3_

  - [ ] 13.2 Implement spike detection with rolling 7-day hourly average
    - Write `spike_detection_task`: query last 7 days of `violation_hourly`; compute rolling mean ± 2 SD per camera per violation type; if current count > mean + 2 SD, write alert to DB; surface alert via WebSocket to Dashboard within 60 s
    - _Requirements: 13.6_

  - [ ] 13.3 Implement Prophet forecasting with daily retraining and MAPE tracking
    - Write `forecast_retrain_task`: load 30 days of `violation_hourly`; fit Prophet model per camera; write 24-hour hourly predictions to `violation_forecasts`; flag as `is_hotspot=True` when predicted_count > 1.5 × historical average; compute and store MAPE for the previous 7 days
    - _Requirements: 17.1, 17.2, 17.3, 17.4_

  - [ ] 13.4 Implement model performance metrics computation and degradation alerting
    - Write `model_metrics_task`: using Operator-confirmed and Operator-dismissed records as ground truth, compute precision, recall, F1, mAP per violation class over a rolling 24 h window; write to `model_metrics` hypertable; surface model degradation alert when F1 < 0.70 with ≥ 50 reviewed samples
    - _Requirements: 20.1, 20.2, 20.3_

  - [ ]* 13.5 Write unit tests for analytics engine boundaries
    - Test spike detection at exactly 2 SD (alert) vs 1.99 SD (no alert); forecast hotspot at 150% (flagged) vs 149% (not flagged); report generation timing with 100 k mock records; MAPE calculation correctness
    - _Requirements: 13.2, 13.6, 17.2, 20.2_
    - File: `tests/unit/test_analytics.py`


- [ ] 14. Data retention, privacy compliance, and severity webhook
  - [ ] 14.1 Implement automated data retention cleanup and GDPR compliance tasks
    - Write `retention_cleanup_task` Celery beat job: query objects older than their configured retention period (`raw_frames`: 7 days, `annotated_images`: 90 days, `violation_records`: 365 days by default); delete from MinIO/DB; log each deletion to `audit_log` with object ID, category, timestamp
    - Ensure no PII from violation-free frames is retained beyond the raw frame retention period
    - _Requirements: 22.1, 22.2, 22.3_

  - [ ] 14.2 Implement severity-5 push notification webhook
    - Write webhook dispatch in `EvidenceGenerator.persist()`: when `severity_score == 5`, POST the `ViolationRecord` JSON to all configured webhook endpoints; handle delivery failures with 3 retries
    - _Requirements: 16.3_

  - [ ]* 14.3 Write unit tests for retention policy and webhook delivery
    - Test deletion triggered at exactly retention-period boundary; GDPR blur applied to annotated images when mode active; webhook POST sent for severity-5; no webhook for severity-4; retry on HTTP 5xx response
    - _Requirements: 16.3, 22.1, 22.2, 22.4_
    - File: `tests/unit/test_retention_webhook.py`

- [ ] 15. Checkpoint — Backend and ML pipeline complete
  - Ensure all backend unit tests and property tests pass; validate OpenAPI schema at `/docs`; run `docker compose up --build` and confirm all services healthy; ask the user if questions arise before starting the frontend.


- [ ] 16. Frontend foundation — project setup, layout, auth, and shared types
  - [ ] 16.1 Initialise Next.js 14 App Router project with all dependencies and Tailwind CSS v4
    - Run `create-next-app` with TypeScript, App Router, Tailwind CSS v4; install and configure shadcn/ui, next-themes, TanStack Query v5, react-hook-form, zod, recharts, leaflet, react-leaflet, react-leaflet-draw, react-dropzone, Vitest, React Testing Library, Playwright
    - Configure `tailwind.config.ts` with dark mode via `next-themes`; add brand colour tokens; configure shadcn/ui component aliases
    - _Requirements: 15.5, 15.6, 15.7_

  - [ ] 16.2 Implement root layout, ThemeProvider, auth guard, and shared type definitions
    - Write `app/layout.tsx`: mount `ThemeProvider` (next-themes), `QueryClientProvider`, and an auth guard that redirects unauthenticated users to `/login`
    - Write `types/index.ts` mirroring all backend Pydantic models: `ViolationRecord`, `Camera`, `User`, `ThresholdConfig`, `ForecastPoint`, `AggregationResult`
    - Write `lib/api.ts`: typed fetch wrapper with JWT bearer injection, 401 refresh-and-retry, and Zod response validation
    - Write `lib/auth.ts`: `login()`, `logout()`, `getToken()`, token storage in httpOnly cookie
    - _Requirements: 15.7, 19.1_

  - [ ] 16.3 Implement sidebar navigation, top bar, and theme toggle components
    - Write `components/layout/Sidebar.tsx` with links to all routes; active-route highlighting; collapsible on narrow viewports
    - Write `components/layout/TopBar.tsx` with camera status indicators, alert badge, and user menu
    - Write `components/layout/ThemeToggle.tsx` persisting preference to `localStorage`
    - _Requirements: 15.6, 15.7_

  - [ ]* 16.4 Write component tests for layout, theme toggle, and auth guard
    - Test ThemeToggle persists dark/light to localStorage; auth guard redirects to /login when no token; sidebar active link highlights correct route
    - _Requirements: 15.7, 19.1_
    - File: `frontend/tests/components/layout.test.tsx`


- [ ] 17. Frontend — live monitoring view
  - [ ] 17.1 Implement `CameraGrid`, `CameraFeedCard`, and `LiveViolationTicker` components
    - Write `components/monitor/CameraGrid.tsx`: 2×2 responsive grid of camera feed cards; expand-to-full-screen on click
    - Write `components/monitor/CameraFeedCard.tsx`: HTML5 canvas overlay rendering bounding boxes and violation labels received over the `useCameraStream` WebSocket hook; show "OFFLINE" badge on disconnect
    - Write `components/monitor/LiveViolationTicker.tsx`: scrolling ticker of latest violation events from the `useViolationStream` hook
    - Write `hooks/useCameraStream.ts` and `hooks/useViolationStream.ts` WebSocket hooks with auto-reconnect
    - _Requirements: 14.2, 15.1_

  - [ ]* 17.2 Write component tests for CameraFeedCard and LiveViolationTicker
    - Test bounding box canvas rendering with mock WS frame data; OFFLINE badge when connection drops; ticker updates when new violation event received
    - _Requirements: 14.2, 15.1_
    - File: `frontend/tests/components/monitor.test.tsx`


- [ ] 18. Frontend — violation review queue and record detail
  - [ ] 18.1 Implement `ViolationQueue`, `ViolationCard`, and `SeverityBadge` components
    - Write `components/violations/ViolationQueue.tsx`: sortable, filterable table using TanStack Query; default sort by descending severity; columns: thumbnail, violation type badge, `SeverityBadge`, confidence score, license plate text, timestamp
    - Write `components/violations/ViolationCard.tsx`: compact card with all queue-visible fields
    - Write `components/violations/SeverityBadge.tsx`: color-coded badge (1–2 green, 3 amber, 4–5 red)
    - Implement filter bar: date range picker, violation type multi-select, camera ID dropdown, plate substring input, min confidence slider
    - _Requirements: 15.2, 15.4, 16.2_

  - [ ] 18.2 Implement `ViolationDetail` and `XAISaliencyViewer` components
    - Write `components/violations/ViolationDetail.tsx`: full record page — side-by-side original vs annotated image; all metadata fields; XAI section; confirm/dismiss buttons that PATCH `/violations/{id}/status` and optimistically update TanStack Query cache
    - Write `components/violations/XAISaliencyViewer.tsx`: saliency overlay rendered on top of annotated image with adjustable opacity slider; XAI justification text; confidence interval display
    - _Requirements: 11.4, 15.3, 15.8_

  - [ ]* 18.3 Write component tests for ViolationCard, SeverityBadge, and XAISaliencyViewer
    - Test SeverityBadge renders correct colour for each score; ViolationCard displays all required fields without opening the detail view; XAISaliencyViewer renders overlay and justification text; confirm/dismiss optimistic update
    - _Requirements: 15.2, 15.3, 15.8_
    - File: `frontend/tests/components/violations.test.tsx`


- [ ] 19. Frontend — analytics dashboard (heatmap, charts, forecast)
  - [ ] 19.1 Implement `ViolationHeatmap`, `ViolationTimeline`, and `CoOccurrenceMatrix` components
    - Write `components/analytics/ViolationHeatmap.tsx` using Leaflet.js + react-leaflet + leaflet.heat; update heatmap layer on each new WebSocket violation event (no page reload); highlight predicted hotspot locations when `is_hotspot=true`
    - Write `components/analytics/ViolationTimeline.tsx` using Recharts AreaChart; animate on data update
    - Write `components/analytics/CoOccurrenceMatrix.tsx`: grid showing co-occurrence rates from `/analytics/aggregations`
    - _Requirements: 13.3, 13.4, 17.2_

  - [ ] 19.2 Implement `ForecastChart` and `ModelMetricsPanel` components
    - Write `components/analytics/ForecastChart.tsx`: Recharts ComposedChart with historical bars and Prophet forecast line; display MAPE-7d badge
    - Write `components/analytics/ModelMetricsPanel.tsx`: per-class precision, recall, F1, mAP table with Recharts sparklines for past 7 days; model degradation alert banner when F1 < 0.70
    - _Requirements: 17.4, 20.3_

  - [ ]* 19.3 Write component tests for ViolationHeatmap and ModelMetricsPanel
    - Test heatmap layer updates when new violation event received; degradation alert banner renders when F1 < 0.70; MAPE badge displays correct value; forecast line renders with correct data shape
    - _Requirements: 13.4, 17.4, 20.3_
    - File: `frontend/tests/components/analytics.test.tsx`


- [ ] 20. Frontend — batch upload, configuration panel, and admin page
  - [ ] 20.1 Implement `BatchDropzone` and `BatchProgressBar` components
    - Write `components/batch/BatchDropzone.tsx` using react-dropzone; accept JPEG, PNG, TIFF, HEIC, ZIP, TAR; enforce 2 GB per-upload limit; submit to `POST /frames/batch`
    - Write `components/batch/BatchProgressBar.tsx`: poll batch task status via TanStack Query; display percentage processed; show completion summary (total images, violations by type, failure list, download link for batch report)
    - _Requirements: 18.1, 18.3, 18.4, 18.5_

  - [ ] 20.2 Implement `ThresholdSliders`, `ZoneDrawer`, and `CameraForm` configuration components
    - Write `components/config/ThresholdSliders.tsx`: per-violation-type sliders constrained to [0.50, 0.99]; save to `PUT /config/thresholds`; display last-changed timestamp and previous value
    - Write `components/config/ZoneDrawer.tsx` using react-leaflet-draw: allow Operator to draw no-parking zone polygons on reference camera frame; save to `PUT /config/zones`
    - Write `components/config/CameraForm.tsx`: add/edit camera with stream URL, GPS coordinates, calibration data; save to `PUT /config/cameras`
    - _Requirements: 6.5, 8.3, 21.1, 21.2_

  - [ ] 20.3 Implement admin page for user management, API keys, and retention policies
    - Write `app/admin/page.tsx`: user list with role badges; invite user form; role change dropdown (Administrator only); API key generation and revocation; configurable retention period inputs per data category; save to backend config endpoints
    - _Requirements: 19.2, 22.1, 23.2_

  - [ ]* 20.4 Write component tests for BatchDropzone, ThresholdSliders, and ZoneDrawer
    - Test BatchDropzone rejects files > 2 GB and unsupported formats; ThresholdSlider clamps at 0.50 and 0.99; ZoneDrawer renders polygon on map; progress bar increments correctly with mock poll responses
    - _Requirements: 18.1, 21.1_
    - File: `frontend/tests/components/config_batch.test.tsx`


- [ ] 21. Checkpoint — Frontend complete
  - Ensure all frontend component tests pass with `npx vitest --run`; verify dark mode toggle works correctly; check all pages render with TTI < 2 s in browser devtools; ask the user if questions arise before integration and E2E testing.

- [ ] 22. Integration tests — full pipeline and infrastructure
  - [ ] 22.1 Write full end-to-end pipeline integration tests on annotated test images
    - Run the complete Preprocessor → Detector → Classifier → LPR_Engine → Evidence_Generator → XAI_Module pipeline on 20 annotated ground-truth test images; assert mAP ≥ 0.80 for detection; assert LPR character accuracy ≥ 0.85; assert end-to-end latency < 3 s at p95 over all 50 GPU-enabled frames
    - _Requirements: 2.2, 9.3, 14.1_
    - File: `tests/integration/test_pipeline_e2e.py`

  - [ ] 22.2 Write integration tests for camera reconnect, batch upload, and TimescaleDB aggregates
    - Mock RTSP server: simulate feed disconnect and verify auto-reconnect within 5 s and `audit_log` entry
    - Submit mixed valid/invalid batch ZIP; assert invalid images skipped with failure records; assert batch completes with correct counts
    - Trigger `refresh_continuous_aggregate('violation_hourly')` and assert materialized view updates correctly
    - _Requirements: 14.4, 18.2, 18.5_
    - File: `tests/integration/test_infra.py`

  - [ ] 22.3 Write integration tests for Prometheus metrics and webhook delivery
    - `GET /metrics` and assert Prometheus text format (gauge, counter, histogram family names match design); assert `/metrics` responds in < 500 ms
    - Submit severity-5 violation; assert webhook endpoint receives POST within 5 s with correct `ViolationRecord` JSON
    - _Requirements: 20.4, 16.3_
    - File: `tests/integration/test_observability.py`

  - [ ]* 22.4 Write integration tests for edge offline buffering and sync on reconnect
    - Start stack in `EDGE_MODE=true`; cut external network; submit 10 frames; restore network; assert all 10 `ViolationRecord` objects synced to central DB in chronological order without duplicates
    - _Requirements: 24.1_
    - File: `tests/integration/test_edge_sync.py`


- [ ] 23. Playwright E2E tests and accessibility sweep
  - [ ] 23.1 Write Playwright E2E tests for all critical user flows
    - Login flow (valid credentials → dashboard redirect; invalid → error message)
    - Violation review: navigate to `/violations`, open a record, confirm it, assert status badge updates to "CONFIRMED"
    - Batch upload: drag-and-drop a ZIP archive, assert progress bar appears and completion summary shown
    - Dark mode toggle: assert `data-theme` attribute switches and persists across page reload
    - Report download: request CSV report from analytics page, assert file download initiates
    - _Requirements: 15.5, 15.7, 15.8, 18.3, 18.4_
    - File: `frontend/tests/e2e/`

  - [ ]* 23.2 Run axe-core accessibility sweep in Playwright tests
    - Integrate `axe-core` into Playwright E2E suite; run sweep on `/monitor`, `/violations`, `/violations/[id]`, `/analytics`, `/batch`, `/config`, `/admin`; assert zero WCAG 2.1 AA critical violations
    - _Requirements: 15.5_
    - File: `frontend/tests/e2e/accessibility.spec.ts`


- [ ] 24. Performance benchmarks and final polish
  - [ ] 24.1 Write performance benchmark tests for pipeline latency SLAs
    - Write pytest-benchmark tests asserting: Preprocessor p99 < 150 ms over 100 frames; full pipeline p95 < 3 s over 50 GPU frames; report generation < 10 s for 100 k records; `/analytics/aggregations` response < 2 s
    - _Requirements: 1.6, 2.5, 10.5, 13.2, 14.1_
    - File: `tests/benchmarks/test_latency_slas.py`

  - [ ] 24.2 Implement edge quantised model loading and edge deployment configuration
    - Add `QUANTIZE_MODE=int8` env var handling in `Detector` and `Classifier`: load ONNX/TorchScript INT8 variants; assert GPU VRAM < 6 GB when INT8 mode active
    - Write `docker-compose.edge.yml` override with reduced resource limits and local MinIO/SQLite fallback
    - Write `backend/app/sync/edge_sync.py`: on connectivity restore, POST violation records to central API in chronological order with deduplication via `id`
    - _Requirements: 24.1, 24.2, 24.3_

  - [ ]* 24.3 Write unit tests for edge sync deduplication and quantised model loading
    - Test sync agent skips already-synced records (same UUID); test ONNX INT8 model loads without error in `QUANTIZE_MODE=int8`; test chronological ordering of sync payload
    - _Requirements: 24.1, 24.3_
    - File: `tests/unit/test_edge_sync.py`

- [ ] 25. Final checkpoint — All tests pass, stack smoke-tested
  - Run full test suite: `pytest tests/ --hypothesis-seed=0 -q && npx vitest --run && npx playwright test`; run `docker compose up --build` and verify all 10 services healthy; run Prometheus scrape and confirm metrics appear in Grafana; ask the user if questions arise.

---

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP delivery
- All property tests use `@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])` and `--hypothesis-seed=0` in CI for reproducibility
- Each task references specific requirements for traceability; refer to `requirements.md` for the full acceptance criteria text
- Checkpoints (tasks 9, 15, 21, 25) are synchronisation points — do not proceed past a checkpoint with failing tests
- Docker Compose services should be started with `docker compose up --build -d` before running integration tests
- The ML models directory `./models/` must contain YOLOv9-c weights, YOLOv8n weights, EfficientNet-B2 checkpoints, and ONNX INT8 variants before running pipeline tasks — add a `scripts/download_models.sh` helper in task 1.1
- Frontend TTI < 2 s target applies on a 10 Mbps connection; test using Playwright with `networkConditions` set accordingly


## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3"] },
    { "id": 1, "tasks": ["2.1", "2.4"] },
    { "id": 2, "tasks": ["2.2"] },
    { "id": 3, "tasks": ["2.3", "3.1"] },
    { "id": 4, "tasks": ["3.2", "3.3", "4.1"] },
    { "id": 5, "tasks": ["4.2", "4.3", "4.4", "5.1"] },
    { "id": 6, "tasks": ["5.2", "5.3", "5.4"] },
    { "id": 7, "tasks": ["5.5", "5.6", "6.1"] },
    { "id": 8, "tasks": ["5.7", "5.8", "6.2", "6.3", "6.4"] },
    { "id": 9, "tasks": ["5.9", "5.10"] },
    { "id": 10, "tasks": ["5.11", "5.12", "7.1"] },
    { "id": 11, "tasks": ["7.2"] },
    { "id": 12, "tasks": ["7.3", "7.4", "7.5", "8.1"] },
    { "id": 13, "tasks": ["8.2", "10.1"] },
    { "id": 14, "tasks": ["10.2", "10.3"] },
    { "id": 15, "tasks": ["10.4", "10.5", "11.1"] },
    { "id": 16, "tasks": ["11.2"] },
    { "id": 17, "tasks": ["11.3", "11.4", "12.1"] },
    { "id": 18, "tasks": ["12.2"] },
    { "id": 19, "tasks": ["12.3", "13.1"] },
    { "id": 20, "tasks": ["13.2", "13.3"] },
    { "id": 21, "tasks": ["13.4", "13.5", "14.1"] },
    { "id": 22, "tasks": ["14.2", "14.3", "16.1"] },
    { "id": 23, "tasks": ["16.2"] },
    { "id": 24, "tasks": ["16.3", "16.4", "17.1"] },
    { "id": 25, "tasks": ["17.2", "18.1"] },
    { "id": 26, "tasks": ["18.2"] },
    { "id": 27, "tasks": ["18.3", "19.1"] },
    { "id": 28, "tasks": ["19.2"] },
    { "id": 29, "tasks": ["19.3", "20.1"] },
    { "id": 30, "tasks": ["20.2"] },
    { "id": 31, "tasks": ["20.3", "20.4"] },
    { "id": 32, "tasks": ["22.1", "22.2", "23.1"] },
    { "id": 33, "tasks": ["22.3", "22.4", "23.2"] },
    { "id": 34, "tasks": ["24.1", "24.2"] },
    { "id": 35, "tasks": ["24.3"] }
  ]
}
```
