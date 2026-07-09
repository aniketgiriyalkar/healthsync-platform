# HealthSync Web App

Next.js dashboard + FastAPI API over the BigQuery analytics layer.

## Architecture

```mermaid
flowchart LR
    B["Browser"] -->|":3000"| UI["Next.js<br/>dashboard · patients · pipeline"]
    UI -->|"/api/* rewrite proxy"| API["FastAPI :8000<br/>12 read-only endpoints<br/>parameterized SQL · 120s TTL cache"]
    API -->|"marts + staging"| ANA[("BigQuery<br/>analytics")]
    API -->|"DLQ · ingestion stats"| RAW[("BigQuery<br/>raw_healthcare")]
```

The browser only ever talks to Next.js; the rewrite proxy forwards `/api/*` to FastAPI, so there's no cross-origin traffic in normal use. The API is read-only by design — the warehouse remains the single source of truth.

## Pages

| Route | What it shows | Data source |
|---|---|---|
| `/` | Ops dashboard: KPI cards, admissions by ward + ICD-10, LOS by age band, demographics | `fct_patient_encounters`, `dim_patients`, `stg_hl7_adt_events` |
| `/patients` | Searchable patient list, click-through | `dim_patients` |
| `/patients/[id]` | Unified clinical timeline — FHIR (blue) + HL7 (green) events | `int_patient_clinical_timeline` |
| `/pipeline` | Ingestion rate per minute, raw table inventory, DLQ viewer with raw HL7 + parse errors | `hl7_adt_events`, `hl7_adt_dlq`, `__TABLES__` |

## Run locally (two terminals)

**Backend:**

```bash
cd webapp/backend
source ../../.venv/bin/activate          # or any venv
pip install -r requirements.txt
export PROJECT_ID=healthcare-501215
export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
uvicorn app.main:app --reload --port 8000
# OpenAPI docs: http://localhost:8000/docs
```

Or copy `webapp/backend/.env.example` to `webapp/backend/.env`, fill in your
project and credential path, then start Uvicorn from `webapp/backend`.

**Frontend:**

```bash
cd webapp/frontend
npm install
npm run dev
# http://localhost:3000
```

## Design notes

- **Read-only API** — GET endpoints only; the warehouse is the source of truth.
- **Parameterized queries** — all user input goes through BigQuery query parameters (no SQL injection).
- **120s TTL cache** in the backend keeps repeated dashboard loads off BigQuery (free-tier hygiene + snappy UI).
- **Next.js rewrites** proxy `/api/*` to FastAPI, so the browser only ever talks to :3000 (no CORS complexity in prod; CORS is still enabled for direct :8000 access in dev).
- **Cost:** BigQuery reads are KB-scale per page load — effectively $0 within the 1 TB/month free tier.
