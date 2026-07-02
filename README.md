# HealthSync — Real-Time Healthcare Data Platform on GCP

An end-to-end healthcare data engineering platform that ingests HL7 v2 ADT hospital events in real time, manages FHIR R4 patient records through the Cloud Healthcare API, and transforms both into analytics-ready BigQuery marts with dbt — orchestrated for pennies with Cloud Run instead of Cloud Composer.

## Architecture

```
                        ┌─────────────────────────────────────────────┐
                        │                GOOGLE CLOUD                  │
                        │                                              │
 Synthea (50 synthetic  │  ┌──────────────┐      ┌──────────────────┐ │
 FHIR R4 bundles)  ─────┼─▶│ GCS bucket   │─────▶│ Cloud Healthcare │ │
                        │  │ (staging)    │      │ API: FHIR store  │ │
                        │  └──────────────┘      └────────┬─────────┘ │
                        │                                 │ ANALYTICS │
                        │                                 │ export    │
 HL7 v2 ADT^A01         │  ┌──────────────┐      ┌────────▼─────────┐ │
 simulator (EPIC)  ─────┼─▶│ Pub/Sub      │─────▶│    BigQuery      │ │
 100 msgs + 5 bad       │  │ hl7-adt-*    │ Beam │  raw_healthcare  │ │
                        │  └──────────────┘ (1-min│  ├ Patient       │ │
                        │        │ DLQ     windows)│  ├ Encounter    │ │
                        │        ▼                │  ├ Observation   │ │
                        │  ┌──────────────┐      │  ├ hl7_adt_events│ │
                        │  │ Dataflow /   │──────▶  └ hl7_adt_dlq   │ │
                        │  │ DirectRunner │      └────────┬─────────┘ │
                        │  └──────────────┘               │ dbt       │
                        │                        ┌────────▼─────────┐ │
                        │  ┌──────────────┐      │    BigQuery      │ │
                        │  │ Cloud Sched. │      │    analytics     │ │
                        │  │ (daily 2 AM) │      │  ├ staging views │ │
                        │  └──────┬───────┘      │  ├ int_ timeline │ │
                        │         ▼              │  ├ fct_encounters│ │
                        │  ┌──────────────┐      │  └ dim_patients  │ │
                        │  │ Cloud Run Job│─────▶└──────────────────┘ │
                        │  │ orchestrator │                           │
                        │  └──────────────┘                           │
                        └─────────────────────────────────────────────┘
```

(PNG version: `docs/architecture.png`)

## Tech Stack

| Technology | Role in Project | AWS Equivalent |
|---|---|---|
| GCP Cloud Healthcare API | Managed FHIR R4 store | AWS HealthLake |
| Pub/Sub | HL7 v2 ADT message queue + DLQ | AWS SQS / Kinesis |
| Apache Beam / Dataflow | Stream processing pipeline | AWS Glue Streaming |
| BigQuery | Data warehouse (raw + analytics) | AWS Redshift |
| dbt | SQL transformation layer (3-layer) | — (no direct equivalent) |
| Cloud Run + Scheduler | Pipeline orchestration | AWS Fargate + EventBridge |
| Synthea | Synthetic FHIR data generation | — |
| Next.js + FastAPI | Web dashboard over the marts (`webapp/`) | — |

## Data Flow

Synthea generates 50 synthetic patients as FHIR R4 transaction bundles, which are staged in GCS and imported into a Cloud Healthcare API FHIR store; the store's native ANALYTICS export lands one BigQuery table per resource type in `raw_healthcare`. In parallel, a publisher simulates an Epic interface engine emitting HL7 v2.5 ADT^A01 admit messages onto Pub/Sub, where an Apache Beam pipeline parses each pipe-delimited segment inside 1-minute fixed windows and appends structured rows to `raw_healthcare.hl7_adt_events` — anything unparseable is preserved in a dead-letter table rather than dropped. dbt then builds three layers in the `analytics` dataset: staging views that flatten nested FHIR JSON and standardize the HL7 feed, an intermediate model that unions both sources into a per-patient clinical timeline, and marts (`fct_patient_encounters`, `dim_patients`) ready for BI. A Cloud Run Job triggered daily by Cloud Scheduler runs the whole sequence.

## Healthcare Data Standards

**FHIR R4** (Fast Healthcare Interoperability Resources) is the modern REST/JSON standard for exchanging healthcare data, modeling clinical concepts as typed resources (Patient, Encounter, Observation) with defined references between them. It powers patient-facing APIs, EHR integrations, and is mandated for US payer/provider interoperability under the CMS and ONC rules.

**HL7 v2 ADT** (Admit/Discharge/Transfer) is the decades-old pipe-delimited messaging standard hospitals still use for real-time event feeds — an ADT^A01 fires the moment a patient is admitted. Despite its age it remains the highest-volume interface in most hospitals.

**In practice:** HL7 v2 is the real-time nervous system inside hospital walls (interface engines like Mirth/Rhapsody route millions of ADT, ORM, ORU messages daily), while FHIR is the modern API layer used for cross-organization exchange, apps, and analytics. A realistic platform must speak both — which is exactly what HealthSync demonstrates.

## Setup

1. **Prereqs:** a GCP project linked to an active billing account, Google Cloud CLI authenticated, Python 3.10+, Java 11+ (for Synthea). On macOS, install the CLI with `brew install --cask google-cloud-sdk` or follow Google's installer, then run `gcloud init` and confirm `gcloud`, `gsutil`, and `bq` are on `PATH`. Before setup, confirm the right account and billing state with `gcloud config get-value account` and `gcloud billing projects describe $PROJECT_ID --format="value(billingEnabled)"`; the billing command should print `True`.
2. **GCP resources:** `export PROJECT_ID=<your-project> && ./setup/phase1_gcp_setup.sh`
3. **Python deps:** `pip install -r requirements.txt`
4. **Generate data:** `./data_generation/generate_synthea.sh`, then upload: `gsutil -m cp data_generation/output/fhir/*.json gs://healthsync-staging-$PROJECT_ID/fhir-bundles/`
5. **FHIR store + import:** `./ingestion/fhir/import_fhir.sh`
6. **FHIR → BigQuery:** `python ingestion/fhir/fhir_to_bq.py`
7. **Pub/Sub:** `./setup/phase4_pubsub_setup.sh`
8. **Start the Beam pipeline** (free local mode): `python pipeline/hl7_beam_pipeline.py --project=$PROJECT_ID --runner=DirectRunner --streaming` — then in a second terminal publish: `python ingestion/hl7/hl7_publisher.py`
9. **dbt:** `cd transform/healthsync_dbt && export DBT_PROFILES_DIR=$(pwd) && dbt run && dbt test`
10. **Orchestration (optional):** `./setup/phase8_deploy_orchestration.sh`
11. **Web app (optional):** see `webapp/README.md` — FastAPI on :8000 + Next.js on :3000 for an interactive dashboard, patient explorer, and pipeline-health/DLQ viewer over the marts.

## Sample Queries

```sql
-- Admissions by ward and diagnosis (streaming HL7 layer)
SELECT ward, icd10_code, COUNT(*) AS admits
FROM `analytics.stg_hl7_adt_events`
GROUP BY ward, icd10_code
ORDER BY admits DESC;

-- Average length of stay by encounter type and age band
SELECT
  encounter_type,
  CASE WHEN age_at_encounter < 40 THEN 'under 40'
       WHEN age_at_encounter < 65 THEN '40-64'
       ELSE '65+' END AS age_band,
  ROUND(AVG(length_of_stay_hours), 1) AS avg_los_hours,
  COUNT(*) AS encounters
FROM `analytics.fct_patient_encounters`
GROUP BY 1, 2
ORDER BY encounters DESC;

-- Unified patient timeline: batch FHIR + streaming HL7 in one view
SELECT patient_id, event_source, event_description, event_timestamp
FROM `analytics.int_patient_clinical_timeline`
WHERE patient_id = (SELECT patient_id FROM `analytics.dim_patients` LIMIT 1)
ORDER BY event_timestamp;
```

## Screenshots

| What | Where |
|---|---|
| Architecture diagram | `docs/architecture.png` |
| dbt lineage graph | `docs/dbt_lineage.png` |
| Dataflow job graph | `docs/dataflow_job.png` |
| BigQuery table preview | `docs/bq_preview.png` |

## Cost

Everything runs in the free tier: BigQuery (<10 GB storage, <1 TB queries), Pub/Sub (~105 messages), Healthcare API (<1 GB FHIR store, deleted after export), GCS (<1 GB), Cloud Run Jobs + Scheduler (free tier), Beam on DirectRunner ($0). The only optional paid item is a single short Dataflow demo run (2× n1-standard-1, ~15 min ≈ **$0.10–0.30**). Total: **≈ $0**.

## Repo Guide

```
data_generation/   Synthea → 50 synthetic FHIR R4 patient bundles
ingestion/fhir/    FHIR store creation, import, BigQuery export
ingestion/hl7/     HL7 v2 ADT^A01 simulator → Pub/Sub (+5 bad msgs for DLQ)
pipeline/          Apache Beam streaming pipeline + unit tests
bigquery/          Table schemas + raw-layer verification queries
transform/         dbt project: staging → intermediate → marts (+17 tests)
orchestration/     Cloud Run Job runner + Dockerfile
setup/             Phase-by-phase gcloud provisioning scripts
docs/              Architecture diagram + interview Q&A
```
