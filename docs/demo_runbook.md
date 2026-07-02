# HealthSync — Live Demo Runbook

Everything needed to run a live demo, what to show, how to talk about the integration, the bugs we actually hit (and fixed), and how to tear it all down afterward.

Project: `healthcare-501215` · Region: `us-central1` · Repo: `healthsync-platform`

---

## 1. Pre-Demo Setup (do this 30–60 min before)

The FHIR store was deleted after export (cost hygiene), and the demo's "wow moment" is live streaming — so you need a small amount of state rebuilt.

```bash
cd ~/Desktop/HealthCare\ App/healthsync-platform
source .venv/bin/activate
export PROJECT_ID=healthcare-501215
export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
```

**Checklist:**

```bash
# 1. Billing still linked?
gcloud billing projects describe $PROJECT_ID --format="value(billingEnabled)"   # → True

# 2. BigQuery data still there? (raw + marts survive FHIR store deletion)
bq query --use_legacy_sql=false 'SELECT COUNT(*) FROM `raw_healthcare.Patient`'
bq query --use_legacy_sql=false 'SELECT COUNT(*) FROM `analytics.fct_patient_encounters`'

# 3. Pub/Sub still there?
gcloud pubsub subscriptions describe hl7-adt-sub --format="value(name)"

# 4. Temporarily re-grant setup roles (removed post-build; needed only if
#    re-importing FHIR — skip if you're not demoing the FHIR import itself)
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:healthsync-pipeline@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/healthcare.fhirStoreAdmin --condition=None --quiet

# 5. Open these browser tabs in advance:
#    - BigQuery console (project pinned, raw_healthcare + analytics expanded)
#    - Pub/Sub topics page
#    - dbt docs: run `cd transform/healthsync_dbt && dbt docs serve` → localhost:8080
```

Keep two terminals ready, both with the venv activated and env vars exported.

---

## 2. The Demo Script (~10 minutes)

### Act 1 — The premise (1 min, no typing)

> "Hospitals produce two kinds of data: a real-time HL7 v2 event stream — every admission fires an ADT message — and FHIR R4 clinical records. HealthSync ingests both on GCP and lands them in one analytics layer. Let me show it live."

Show `README.md` architecture diagram or `docs/architecture.png`.

### Act 2 — Live streaming ingest (4 min, the centerpiece)

**Terminal 1** — start the Beam pipeline:

```bash
python pipeline/hl7_beam_pipeline.py --project=$PROJECT_ID \
  --runner=DirectRunner --streaming
```

Talk while it warms up: *"Apache Beam — same code runs locally on DirectRunner or on Dataflow, that's the portability pitch. It reads from a Pub/Sub subscription, parses each HL7 segment in 1-minute windows, and writes to BigQuery."*

**Terminal 2** — publish messages:

```bash
python ingestion/hl7/hl7_publisher.py
```

Point out the scrolling message IDs: *"105 messages — 100 valid ADT^A01 admits with real ICD-10 codes, and 5 deliberately malformed ones. Watch where those go."*

Show one raw message first (before or during): `cat ingestion/hl7/sample_adt_a01.hl7` — walk MSH → PID → PV1 → DG1 in 30 seconds.

**~90 seconds later**, in BigQuery console (or terminal):

```sql
SELECT COUNT(*) FROM `raw_healthcare.hl7_adt_events`;   -- grew by 100
SELECT raw_message, error FROM `raw_healthcare.hl7_adt_dlq`
ORDER BY failed_at DESC LIMIT 5;                        -- the 5 bad ones, preserved
```

Key line: *"In healthcare you never drop a message — a lost admit means a patient invisible to billing and care teams. Failures land in a dead-letter table with the raw payload and the exact parse error, so they're inspectable and replayable."*

Ctrl-C the pipeline when done.

### Act 3 — The FHIR/batch side (2 min, mostly show-and-tell)

Don't re-run the import live (slow); show the results:

```sql
-- Nested FHIR structure straight from the Healthcare API export
SELECT id, name[SAFE_OFFSET(0)].family AS last_name, birthDate, gender
FROM `raw_healthcare.Patient` LIMIT 5;
```

Talk track: *"50 synthetic Synthea patients — real patient data is PHI, Synthea is the industry standard stand-in. They go through GCP's managed Cloud Healthcare API FHIR store, and its native ANALYTICS export produced 24 BigQuery tables, one per resource type, preserving the nested JSON."*

### Act 4 — dbt transformation layer (2 min)

Show the lineage graph at localhost:8080 (`dbt docs serve`). Then optionally run live — it's fast and satisfying:

```bash
cd transform/healthsync_dbt && export DBT_PROFILES_DIR=$(pwd)
dbt run && dbt test     # 7 models in ~7s, 17/17 tests pass
```

Then the payoff query — both worlds in one result:

```sql
SELECT patient_id, event_source, event_description, event_timestamp
FROM `analytics.int_patient_clinical_timeline`
ORDER BY patient_id, event_timestamp LIMIT 20;
```

*"Staging flattens the nested FHIR and standardizes the HL7 feed, the intermediate model unions batch and streaming into one clinical timeline per patient, and marts serve BI. Every layer is tested — uniqueness, nulls, accepted values, plus a custom no-future-birth-dates test."*

### Act 5 — Orchestration + cost (1 min, talking only)

*"Daily runs are a Cloud Run Job triggered by Cloud Scheduler. I deliberately did not use Cloud Composer — $300+/month of managed Airflow for one linear daily DAG is the wrong tool. This entire platform runs at effectively $0 on free tier."*

---

## 3. Features You Can Demo & Integration Talking Points

| Feature | Where to show it | Integration point to mention |
|---|---|---|
| Live streaming ingest | Terminal 1 + 2, Act 2 | Pub/Sub subscription → Beam `ReadFromPubSub` → BQ Storage writes |
| Dead-letter queue (2 layers) | `hl7_adt_dlq` query | Beam tagged side-output + Pub/Sub `max-delivery-attempts=5` DLQ topic |
| HL7 v2 parsing | `sample_adt_a01.hl7` | MSH off-by-one indexing, PV1.44 admit datetime, ICD-10 in DG1.3 |
| Managed FHIR store | BQ `raw_healthcare` tables | Healthcare API ANALYTICS export = zero-ETL path to BigQuery |
| Nested FHIR handling | Patient preview query | `SAFE_OFFSET` array access; staging models flatten it |
| Batch + stream unification | timeline query | `int_patient_clinical_timeline` UNION with `event_source` column |
| Data quality gates | `dbt test` | 17 schema tests + custom singular test, run in CI order via `ref()` DAG |
| Lineage / docs | localhost:8080 | dbt builds the DAG from `ref()`/`source()` — auto-documented |
| Least-privilege IAM | `setup/phase1_gcp_setup.sh` | Dedicated SA, setup-only roles removed after provisioning |
| Cost engineering | README cost section | Composer→Cloud Run swap, DirectRunner dev loop, free-tier math |
| Reproducibility | `--seed 42` everywhere | Synthea and the HL7 simulator are fully deterministic |

**One-sentence integration narrative:** two protocols in (HL7 v2 stream via Pub/Sub+Beam, FHIR batch via Healthcare API export), one warehouse (BigQuery raw layer), one transformation framework (dbt 3-layer), one scheduler (Cloud Run + Scheduler) — every hop is a managed service, and the only custom code is the parsing, the SQL, and the glue.

---

## 4. Bugs We Hit & How We Fixed Them

Real debugging stories — these are interview gold. All fixes are in the commit history.

### 4.1 Synthea jar wouldn't run — `UnsupportedClassVersionError`
**Symptom:** `class file version 61.0, this version only recognizes up to 55.0`.
**Cause:** latest Synthea is compiled for Java 17; machine had Java 11 (or none).
**Fix:** installed Temurin JDK 17+ (`brew install --cask temurin`).
**Lesson:** class-file version 61 = Java 17, 55 = Java 11 — read the number, it tells you exactly what to install.

### 4.2 FHIR import "failed" 5.6 million times
**Symptom:** import operation failed with `counter: failure: 5600361` — millions of failures from 59 files.
**Cause:** `--content-structure=BUNDLE` expects newline-delimited JSON (one bundle per line). Synthea exports pretty-printed multi-line bundles, so the API misread **every line** as a resource. 5.6M failures ≈ total line count.
**Fix:** `--content-structure=BUNDLE_PRETTY` (one pretty-printed bundle per file). Import succeeded: 57 patients, 23k observations.
**Lesson:** when a failure count is wildly bigger than your record count, the parser is misreading your framing, not your data.

### 4.3 Import PERMISSION_DENIED despite our SA having storage access
**Symptom:** `Cloud Healthcare Service Agent doesn't have permission storage.objects.list`.
**Cause:** Healthcare API import/export runs as **Google's service agent** (`service-<PROJECT_NUMBER>@gcp-sa-healthcare.iam.gserviceaccount.com`), not as the caller. Our pipeline SA's permissions were irrelevant to it.
**Fix:** granted the service agent `roles/storage.objectViewer` on the bucket and `bigquery.dataEditor` + `bigquery.jobUser` on the project (baked into `import_fhir.sh`).
**Lesson:** managed GCP services often act via their own service agents — check *whose* identity actually performs the operation.

### 4.4 IAM role that doesn't exist
**Symptom:** `Role roles/healthcare.fhirResourceViewer is not supported for this resource`.
**Cause:** that role name doesn't exist; the read role is `roles/healthcare.fhirResourceReader`. The `set -e` script died mid-loop, silently leaving later steps (key, datasets) unprovisioned.
**Fix:** corrected the role name; re-ran the idempotent setup script.
**Lesson:** in a `set -e` provisioning script, one bad line means everything after it never ran — verify end state, not just "the script ran".

### 4.5 Export 403 — `healthcare.fhirStores.export denied`
**Symptom:** FHIR→BQ export failed even with `fhirResourceReader` + `datasetAdmin`.
**Cause:** the `fhirStores.export` permission lives in `roles/healthcare.fhirStoreAdmin` — neither of the roles we had includes it.
**Fix:** granted `fhirStoreAdmin` for the export, removed it (and `datasetAdmin`) after — setup-only roles.
**Lesson:** GCP predefined roles are granular; verify the *specific permission* is inside the role you granted (`gcloud iam roles describe`).

### 4.6 `pip install apache-beam==2.57.0` build explosion
**Symptom:** `ModuleNotFoundError: No module named 'pkg_resources'` during wheel build.
**Cause:** pinned old Beam had no wheel for the platform → pip built from source → Beam 2.57's `setup.py` imports `pkg_resources`, which modern setuptools removed.
**Fix:** ranged pins (`apache-beam[gcp]>=2.60,<3`) + a clean venv.
**Lesson:** exact-pinning old versions of heavy packages is brittle; ranged pins with an upper bound age better.

### 4.7 Missing billing link masquerading as a storage error
**Symptom:** `BucketNotFoundException: 404` on upload; creation gave `403: billing account ... is disabled in state absent`.
**Cause:** project had no billing account linked; nothing meterable could be provisioned.
**Fix:** `gcloud billing projects link` + a fail-fast billing check at the top of the setup script.
**Lesson:** the first error you see (404 bucket) is often downstream of the real one (no billing) — find the earliest failure in the chain.

### 4.8 Spec bug: admit timestamp at the wrong HL7 field
**Symptom:** parser unit test failed — `admit_datetime` came back `None`.
**Cause:** the sample message put the admit timestamp at PV1 field 29; the HL7 v2.5 spec defines admit datetime at **PV1.44**.
**Fix:** generator now pads PV1 to be spec-conformant; parser reads PV1.44 with a fallback scan for abbreviated segments (real interface engines emit those too).
**Lesson:** caught by a unit test before any cloud deployment — test the parse logic locally first.

---

## 5. Decommission — Full Teardown After the Demo

Run top to bottom. Order matters (scheduler before job, contents before bucket). Everything is deletable except the BigQuery datasets if you want to keep query access for later demos — those are flagged.

```bash
export PROJECT_ID=healthcare-501215
export SA_EMAIL="healthsync-pipeline@${PROJECT_ID}.iam.gserviceaccount.com"

# ── 1. Scheduler + Cloud Run (only exist if Phase 8 was deployed) ──
gcloud scheduler jobs delete healthsync-daily --location=us-central1 --quiet || true
gcloud run jobs delete healthsync-pipeline --region=us-central1 --quiet || true
gcloud container images delete gcr.io/$PROJECT_ID/healthsync-orchestrator --quiet || true

# ── 2. Healthcare API (biggest cost risk if forgotten) ──
gcloud healthcare fhir-stores delete patient-records \
  --dataset=ehr-dev --location=us-central1 --quiet || true
gcloud healthcare datasets delete ehr-dev --location=us-central1 --quiet || true

# ── 3. Pub/Sub ──
gcloud pubsub subscriptions delete hl7-adt-sub --quiet || true
gcloud pubsub subscriptions delete hl7-adt-dlq-sub --quiet || true
gcloud pubsub topics delete hl7-adt-messages --quiet || true
gcloud pubsub topics delete hl7-adt-dlq --quiet || true

# ── 4. GCS bucket (contents + bucket) ──
gcloud storage rm -r gs://healthsync-staging-$PROJECT_ID || true

# ── 5. BigQuery — KEEP THESE if you want to demo queries later.
#      Storage is ~tens of MB, i.e. $0 within the 10 GB free tier.
#      To delete anyway:
# bq rm -r -f -d ${PROJECT_ID}:raw_healthcare
# bq rm -r -f -d ${PROJECT_ID}:analytics

# ── 6. Service account: key first, then IAM, then the SA ──
gcloud iam service-accounts keys list --iam-account=$SA_EMAIL   # note USER_MANAGED key id
gcloud iam service-accounts keys delete <KEY_ID> --iam-account=$SA_EMAIL --quiet || true
rm -f ~/.gcp/healthsync-sa.json

for ROLE in roles/dataflow.worker roles/bigquery.dataEditor roles/bigquery.jobUser \
  roles/pubsub.subscriber roles/pubsub.publisher roles/storage.objectAdmin \
  roles/healthcare.fhirResourceReader roles/healthcare.fhirStoreAdmin \
  roles/healthcare.datasetAdmin; do
  gcloud projects remove-iam-policy-binding $PROJECT_ID \
    --member="serviceAccount:$SA_EMAIL" --role=$ROLE --condition=None --quiet || true
done
gcloud iam service-accounts delete $SA_EMAIL --quiet || true

# ── 7. If a Dataflow demo job is running, kill it (real money) ──
gcloud dataflow jobs list --region=us-central1 --status=active
# gcloud dataflow jobs cancel <JOB_ID> --region=us-central1

# ── 8. Verify $0 state ──
gcloud storage ls --project=$PROJECT_ID || echo "no buckets"
gcloud pubsub topics list --format="value(name)" || echo "no topics"
gcloud healthcare datasets list --location=us-central1 || echo "no healthcare datasets"
```

**Nuclear option** (kills everything including BigQuery, IAM, history — 30-day recovery window):

```bash
gcloud projects delete $PROJECT_ID
```

**Cost after teardown:** $0. If you keep the BigQuery datasets: still $0 (well inside the 10 GB storage free tier), and you retain instant query demos without any rebuild.
