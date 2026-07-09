# HealthSync dbt Project

Three-layer transformation over the `raw_healthcare` BigQuery dataset: staging cleans, intermediate applies business logic, marts serve analytics. 7 models, 17 data tests, all outputs land in the `analytics` dataset.

## Model DAG

```mermaid
flowchart LR
    subgraph SRC["sources · raw_healthcare"]
        P[("Patient")]
        E[("Encounter")]
        O[("Observation")]
        H[("hl7_adt_events")]
    end

    subgraph STG["staging · views"]
        SP["stg_fhir_patients"]
        SE["stg_fhir_encounters"]
        SO["stg_fhir_observations"]
        SH["stg_hl7_adt_events"]
    end

    subgraph INT["intermediate · views"]
        TL["int_patient_clinical_timeline"]
    end

    subgraph MRT["marts · tables"]
        FCT["fct_patient_encounters"]
        DIM["dim_patients"]
    end

    P --> SP
    E --> SE
    O --> SO
    H --> SH
    SE --> TL
    SH --> TL
    SE --> FCT
    SP --> FCT
    SH --> FCT
    SP --> DIM
    SE --> DIM
```

(Interactive version: `dbt docs generate && dbt docs serve` → localhost:8080. Screenshot: [`../../docs/dbt_lineage.png`](../../docs/dbt_lineage.png))

## Layer responsibilities

| Layer | Materialization | Rules |
|---|---|---|
| **staging** | view | 1:1 with sources. Flatten FHIR arrays (`SAFE_OFFSET`), cast types, rename `patient_mrn` → `patient_id`, standardize gender codes. **No business logic.** |
| **intermediate** | view | Reusable business logic. `int_patient_clinical_timeline` UNIONs FHIR encounters (batch) and HL7 admits (stream) into one ordered event stream per patient with an `event_source` column. |
| **marts** | table | Consumption grain. `fct_patient_encounters` = one row per encounter, enriched with demographics + HL7 diagnosis context, with derived `age_at_encounter` and length-of-stay. `dim_patients` = one row per patient. |

## Tests (17)

Declared in `models/*/schema.yml`: `unique` + `not_null` on every primary key, `not_null` on foreign keys, `accepted_values` on gender, plus one singular test — `tests/assert_no_future_birth_dates.sql` (returns rows = failure).

## Running

```bash
cd transform/healthsync_dbt
export PROJECT_ID=<your-project>
export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
export DBT_PROFILES_DIR=$(pwd)

dbt debug     # verify connection
dbt run       # build all 7 models (~10s at demo volume)
dbt test      # run all 17 tests
dbt docs generate && dbt docs serve   # lineage at localhost:8080
```

## Design notes

- `profiles.yml` is safe to commit: project and keyfile come from env vars, never hardcoded.
- No `+schema` overrides — dbt-bigquery appends custom schemas as a dataset *suffix* (`analytics_staging`), so everything targets the profile's `analytics` dataset directly.
- Views for staging/intermediate (free, always fresh at this volume); tables for marts (fast reads for the API/BI). At production volume, `stg_hl7_adt_events` becomes the first incremental-model candidate, keyed on `message_id`.
- The HL7↔FHIR join in the fact table is intentionally sparse: simulator MRNs vs Synthea UUIDs. Real systems resolve identity with an MPI — documented as a known limitation, not an oversight.
