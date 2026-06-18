# ATVDS — Automated Traffic Violation Detection System

> AI-powered computer vision platform that automatically detects, classifies, and documents traffic violations from surveillance camera feeds in real time.

---

## What it does

| Capability | Detail |
|---|---|
| **Image preprocessing** | Denoising, CLAHE, gamma correction, MSRCR low-light, rain removal — all within 150ms |
| **Vehicle detection** | YOLOv9 detects 8 road-user classes (car, motorcycle, truck, bus, rickshaw, bicycle, pedestrian, rider) |
| **Violation detection** | Helmet, seatbelt, triple riding, red-light, stop-line, wrong-side driving, illegal parking |
| **License plate recognition** | YOLOv8n plate detector + EasyOCR + India/EU/UAE regex validation |
| **Explainable AI** | Grad-CAM++ saliency overlays + natural-language justification + 90% confidence intervals |
| **Evidence generation** | Annotated PNG, SHA-256 tamper hash, GDPR facial blur, MinIO storage |
| **Real-time dashboard** | Next.js 14 with live WebSocket violation feed, severity-color-coded queue, detail view |
| **Analytics** | Recharts, heatmap, Prophet 24h forecasting, spike detection, CSV/PDF export |
| **Authentication** | JWT + API keys + RBAC (viewer / operator / administrator) |
| **Scalability** | Docker Compose with TimescaleDB hypertables, Celery GPU workers, Redis, Prometheus, Grafana |

---

## Quick start

### Prerequisites
- Docker Desktop with NVIDIA Container Toolkit (for GPU inference)
- Docker Compose v2.x

### 1. Clone and configure

```bash
git clone https://github.com/chemtrailsx/griid-proto.git
cd griid-proto
cp .env.example .env
# Edit .env — change SECRET_KEY, POSTGRES_PASSWORD, MINIO_SECRET_KEY
```

### 2. Download ML models

```bash
chmod +x scripts/download_models.sh
./scripts/download_models.sh
```

This downloads:
- `yolov9c.pt` — primary vehicle detector
- `yolov8n.pt` — edge/LPR model
- `helmet_efficientnet_b2.pt` — helmet classifier
- `seatbelt_efficientnet_b2.pt` — seatbelt classifier

### 3. Start all services

```bash
make up
# or: docker compose up --build -d
```

Services started:
| Service | URL |
|---|---|
| **Dashboard** | http://localhost:3000 |
| **API docs** | http://localhost:8000/docs |
| **Grafana** | http://localhost:3001 (admin / see .env) |
| **Prometheus** | http://localhost:9090 |
| **MinIO console** | http://localhost:9001 |

### 4. Run database migrations

```bash
make migrate
# or: docker compose exec api alembic upgrade head
```

### 5. Create an admin user

```bash
docker compose exec api python -c "
import asyncio
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.auth.security import hash_password

async def create():
    async with AsyncSessionLocal() as db:
        user = User(username='admin', password_hash=hash_password('admin123'), role='administrator')
        db.add(user)
        await db.commit()
        print('Admin created: admin / admin123')

asyncio.run(create())
"
```

### 6. Upload a test image

```bash
# Get a token
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"admin123"}' | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# Submit a frame
curl -X POST http://localhost:8000/api/v1/frames/submit \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@/path/to/traffic_image.jpg"
```

---

## Architecture

```
                     ┌─────────────┐
    Browser ──────►  │  nginx :80  │
                     └──────┬──────┘
                            │
              ┌─────────────┼──────────────┐
              ▼             ▼              ▼
        frontend:3000  api:8000     ws://api:8000/ws
        (Next.js 14)  (FastAPI)
                            │
                    ┌───────┼──────────┐
                    ▼       ▼          ▼
                 redis   postgres   minio
                            │
                    Celery GPU worker
                            │
              ┌─────────────┼──────────────┐
              ▼             ▼              ▼
        Preprocessor   Detector      Classifier
        (OpenCV)       (YOLOv9)      (rule engine)
              │             │              │
              └─────────────┼──────────────┘
                            ▼
                    LPR Engine (EasyOCR)
                            │
                    Evidence Generator
                    (annotate + hash + store)
                            │
                    XAI Module (Grad-CAM++)
```

---

## API reference

Full OpenAPI 3.0 schema at **http://localhost:8000/docs**

Key endpoints:

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/auth/login` | Get JWT token |
| `POST` | `/api/v1/frames/submit` | Submit single image |
| `POST` | `/api/v1/frames/batch` | Submit ZIP/TAR archive |
| `GET` | `/api/v1/violations` | List violations (filterable) |
| `GET` | `/api/v1/violations/{id}` | Violation detail + XAI |
| `PATCH` | `/api/v1/violations/{id}/status` | Confirm or dismiss |
| `GET` | `/api/v1/analytics/aggregations` | Violation stats |
| `GET` | `/api/v1/analytics/heatmap` | GeoJSON heatmap |
| `GET` | `/api/v1/analytics/forecast` | 24h Prophet forecast |
| `GET` | `/api/v1/analytics/report?format=csv` | Download CSV |
| `GET` | `/api/v1/metrics` | Prometheus metrics |
| `WS` | `/ws/violations` | Real-time violation stream |

---

## Running tests

```bash
# Schema / API model tests (no Docker needed)
python -m pytest tests/unit/test_api_models.py -v

# Full test suite (inside Docker — includes cv2/ML tests)
docker compose exec api pytest tests/unit/ --hypothesis-seed=0 -q
```

---

## Project structure

```
grid-proto/
├── backend/
│   ├── app/
│   │   ├── pipeline/       # preprocessor, detector, classifier, lpr, evidence, xai
│   │   ├── api/            # FastAPI routers + deps + WebSocket manager
│   │   ├── auth/           # JWT, bcrypt, API key security
│   │   ├── analytics/      # spike detection, forecasting, retention, metrics
│   │   ├── ingest/         # RTSP reader with auto-reconnect
│   │   ├── workers/        # Celery app + tasks
│   │   ├── models/         # SQLAlchemy ORM models (9 tables)
│   │   ├── schemas/        # Pydantic v2 schemas
│   │   └── main.py         # FastAPI app entrypoint
│   └── alembic/            # DB migrations (TimescaleDB)
├── frontend/
│   └── src/
│       ├── app/            # Next.js 14 App Router pages
│       ├── components/     # Shared UI components
│       ├── lib/            # API client, auth helpers, utils
│       └── types/          # TypeScript types mirroring backend schemas
├── grafana/                # Provisioned dashboards
├── prometheus/             # Scrape config
├── nginx/                  # Reverse proxy config
├── docker-compose.yml
└── Makefile
```

---

## License

MIT
