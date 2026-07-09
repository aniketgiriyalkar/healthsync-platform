"""HealthSync API — FastAPI backend over the BigQuery analytics marts.

Run locally:
    cd webapp/backend
    export PROJECT_ID=healthcare-501215
    export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
    pip install -r requirements.txt
    uvicorn app.main:app --reload --port 8000

    Or create webapp/backend/.env from .env.example before starting Uvicorn.

Docs: http://localhost:8000/docs (auto-generated OpenAPI)
All queries are parameterized (no SQL injection) and cached 120s.
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .bq import PROJECT_ID, query

app = FastAPI(
    title="HealthSync API",
    description="Read API over the HealthSync BigQuery analytics layer "
                "(FHIR batch + HL7 v2 streaming, transformed by dbt).",
    version="1.0.0",
)

# Next.js dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

DS = f"`{PROJECT_ID}.analytics`"
RAW = f"`{PROJECT_ID}.raw_healthcare`"


@app.get("/api/health")
def health():
    return {"status": "ok", "project": PROJECT_ID}


# ── Ops dashboard ────────────────────────────────────────────

@app.get("/api/kpis")
def kpis():
    """Headline numbers for the dashboard cards."""
    row = query(f"""
        SELECT
          (SELECT COUNT(*) FROM {DS}.dim_patients)                 AS patients,
          (SELECT COUNT(*) FROM {DS}.fct_patient_encounters)       AS encounters,
          (SELECT COUNT(*) FROM {DS}.stg_hl7_adt_events)           AS hl7_admits,
          (SELECT COUNT(*) FROM {RAW}.hl7_adt_dlq)                 AS dlq_messages,
          (SELECT ROUND(AVG(length_of_stay_hours), 1)
             FROM {DS}.fct_patient_encounters
            WHERE length_of_stay_hours IS NOT NULL)                AS avg_los_hours
    """)[0]
    return row


@app.get("/api/admissions/by-ward")
def admissions_by_ward():
    return query(f"""
        SELECT ward, icd10_code, COUNT(*) AS admits
        FROM {DS}.stg_hl7_adt_events
        GROUP BY ward, icd10_code
        ORDER BY ward, admits DESC
    """)


@app.get("/api/admissions/by-diagnosis")
def admissions_by_diagnosis():
    return query(f"""
        SELECT icd10_code, COUNT(*) AS admits,
               COUNT(DISTINCT patient_id) AS unique_patients
        FROM {DS}.stg_hl7_adt_events
        GROUP BY icd10_code
        ORDER BY admits DESC
    """)


@app.get("/api/encounters/los-by-age-band")
def los_by_age_band():
    return query(f"""
        SELECT
          CASE WHEN age_at_encounter < 40 THEN 'under 40'
               WHEN age_at_encounter < 65 THEN '40-64'
               ELSE '65+' END AS age_band,
          encounter_type,
          ROUND(AVG(length_of_stay_hours), 1) AS avg_los_hours,
          COUNT(*) AS encounters
        FROM {DS}.fct_patient_encounters
        WHERE age_at_encounter IS NOT NULL
        GROUP BY 1, 2
        HAVING encounters >= 5
        ORDER BY encounters DESC
        LIMIT 25
    """)


@app.get("/api/demographics")
def demographics():
    return query(f"""
        SELECT gender, COUNT(*) AS patients, ROUND(AVG(age_years), 1) AS avg_age
        FROM {DS}.dim_patients
        GROUP BY gender
        ORDER BY patients DESC
    """)


# ── Patient explorer ─────────────────────────────────────────

@app.get("/api/patients")
def patients(search: str = ""):
    """List/search patients from dim_patients."""
    if search:
        return query(f"""
            SELECT patient_id, full_name, gender, age_years, city, state,
                   total_encounters
            FROM {DS}.dim_patients
            WHERE LOWER(full_name) LIKE CONCAT('%', LOWER(@search), '%')
            ORDER BY full_name
            LIMIT 100
        """, {"search": search})
    return query(f"""
        SELECT patient_id, full_name, gender, age_years, city, state,
               total_encounters
        FROM {DS}.dim_patients
        ORDER BY full_name
        LIMIT 100
    """)


@app.get("/api/patients/{patient_id}")
def patient_detail(patient_id: str):
    rows = query(f"""
        SELECT * FROM {DS}.dim_patients WHERE patient_id = @pid
    """, {"pid": patient_id})
    if not rows:
        raise HTTPException(404, "patient not found")
    return rows[0]


@app.get("/api/patients/{patient_id}/timeline")
def patient_timeline(patient_id: str):
    """Unified FHIR + HL7 clinical timeline — the marquee query."""
    return query(f"""
        SELECT event_id, event_source, event_description,
               CAST(event_timestamp AS STRING) AS event_timestamp,
               length_of_stay_hours, ward, icd10_code
        FROM {DS}.int_patient_clinical_timeline
        WHERE patient_id = @pid
        ORDER BY event_timestamp
        LIMIT 500
    """, {"pid": patient_id})


# ── Pipeline health ──────────────────────────────────────────

@app.get("/api/pipeline/dlq")
def dlq():
    """Dead-lettered HL7 messages with raw payload + parse error."""
    return query(f"""
        SELECT raw_message, error, CAST(failed_at AS STRING) AS failed_at
        FROM {RAW}.hl7_adt_dlq
        ORDER BY failed_at DESC
        LIMIT 50
    """)


@app.get("/api/pipeline/ingestion-stats")
def ingestion_stats():
    """Events by ingestion minute — shows the streaming windows landing."""
    return query(f"""
        SELECT
          FORMAT_TIMESTAMP('%Y-%m-%d %H:%M', ingested_at) AS minute,
          COUNT(*) AS events
        FROM {RAW}.hl7_adt_events
        GROUP BY minute
        ORDER BY minute
    """)


@app.get("/api/pipeline/tables")
def table_inventory():
    """Raw layer inventory — proves both feeds landed."""
    return query(f"""
        SELECT table_id, row_count,
               ROUND(size_bytes / 1024, 1) AS size_kb
        FROM {RAW}.__TABLES__
        ORDER BY row_count DESC
    """)
