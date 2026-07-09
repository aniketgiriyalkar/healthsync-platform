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

Show the Mermaid architecture diagram in `README.md` (renders on GitHub).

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

### Act 4.5 — The web app (2 min, optional but high-impact)

Start both servers before the demo (see `webapp/README.md`), then walk the three pages at localhost:3000: the ops dashboard (point at the KPI cards — "these are live BigQuery queries against the dbt marts"), a patient's clinical timeline (blue FHIR events vs green HL7 events — the batch/stream unification made visual), and the pipeline-health page showing the 5 dead-lettered messages with their raw payloads and parse errors. If you ran the live streaming in Act 2, reload the dashboard: the HL7 admit count grew. Mention: FastAPI with parameterized queries and a TTL cache, Next.js proxying `/api/*` — the warehouse stays the single source of truth.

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

---

## 6. Web App — Next.js Dashboard + FastAPI (`webapp/`)

An interactive layer over the BigQuery marts: the browser talks to Next.js (:3000), which proxies `/api/*` to FastAPI (:8000), which runs parameterized, cached queries against `analytics` and `raw_healthcare`.

```
Browser → Next.js :3000 → /api/* rewrite → FastAPI :8000 → BigQuery
```

### Start it (before the demo, two terminals)

```bash
# Terminal A — backend
cd webapp/backend
source ../../.venv/bin/activate
pip install -r requirements.txt
export PROJECT_ID=healthcare-501215
export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
python -m uvicorn app.main:app --reload --port 8000   # python -m avoids pyenv shim issues

# Terminal B — frontend
cd webapp/frontend
npm install        # first time only
npm run dev        # → http://localhost:3000

# Smoke test
curl http://localhost:8000/api/kpis   # expect patients=57, hl7_admits=100, dlq_messages=5
```

### Pages and what to say about each

| Route | What it shows | Talking point |
|---|---|---|
| `/` Dashboard | KPI cards (patients, encounters, HL7 admits, avg LOS, DLQ count), admissions-by-ward bar chart, ICD-10 pie, LOS-by-age-band, demographics | "Every number is a live BigQuery query against the dbt marts — the same tables a BI tool would use." |
| `/patients` | Searchable patient list from `dim_patients`, click-through rows | "Search hits a parameterized query — no SQL injection possible." |
| `/patients/[id]` | Unified clinical timeline — blue FHIR badges (batch) interleaved with green HL7 badges (stream) | "This is the batch/stream unification made visual — one patient, two source systems, one ordered timeline from `int_patient_clinical_timeline`." |
| `/pipeline` | Ingestion rate per minute, raw table inventory, DLQ viewer with raw HL7 payloads + parse errors | "In healthcare you never drop a message — here are the 5 malformed ones, preserved with the exact error." |

### API reference (FastAPI auto-docs at http://localhost:8000/docs)

| Endpoint | Backing table |
|---|---|
| `GET /api/kpis` | dim_patients, fct_patient_encounters, stg_hl7_adt_events, hl7_adt_dlq |
| `GET /api/admissions/by-ward`, `/by-diagnosis` | stg_hl7_adt_events |
| `GET /api/encounters/los-by-age-band` | fct_patient_encounters |
| `GET /api/demographics` | dim_patients |
| `GET /api/patients?search=`, `/api/patients/{id}` | dim_patients |
| `GET /api/patients/{id}/timeline` | int_patient_clinical_timeline |
| `GET /api/pipeline/dlq`, `/ingestion-stats`, `/tables` | hl7_adt_dlq, hl7_adt_events, `__TABLES__` |

### Design decisions worth mentioning

Read-only GET API — the warehouse stays the single source of truth; all user input goes through BigQuery query parameters; a 120s in-process TTL cache keeps repeated page loads off BigQuery (free-tier hygiene); Next.js rewrites mean the browser never talks cross-origin. **Cost: $0** — runs locally, queries scan KBs against a 1 TB/month free tier, and nothing runs when the app is closed.

### Live demo combo move

Run the Act 2 streaming demo (Beam + publisher) with the dashboard open, then reload `/` — the "HL7 Admits" KPI and ward chart grow before the audience's eyes, and `/pipeline` shows the fresh ingestion spike.

---

## 7. Phase-by-Phase Build Log — Every Command We Actually Ran

The complete build sequence, with what each phase did, the exact commands, and the verified outcome. Assume this environment in every phase:

```bash
cd ~/Desktop/HealthCare\ App/healthsync-platform
source .venv/bin/activate          # from Phase 3 onward
export PROJECT_ID=healthcare-501215
export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
```

### Phase 0 — Prerequisite: link billing (this blocked everything)

Nothing meterable can be created on a project without a billing account. We hit `403: billing account ... is disabled in state absent` before fixing this.

```bash
gcloud billing accounts list
gcloud billing projects link healthcare-501215 --billing-account=<ACCOUNT_ID>
gcloud billing projects describe healthcare-501215 --format="value(billingEnabled)"  # → True
```

### Phase 1 — GCP project provisioning

One idempotent script enables 8 APIs, creates the `healthsync-pipeline` service account with least-privilege roles, downloads its key to `~/.gcp/` (outside the repo, gitignored), creates the staging bucket, and creates both BigQuery datasets. The billing check at the top fails fast — added after we learned that lesson.

```bash
export PROJECT_ID=healthcare-501215
./setup/phase1_gcp_setup.sh
```

**Verified:** project ACTIVE; bucket `gs://healthsync-staging-healthcare-501215`; datasets `raw_healthcare` + `analytics`; SA `healthsync-pipeline@...` with key at `~/.gcp/healthsync-sa.json`.

Roles granted: `dataflow.worker`, `bigquery.dataEditor`, `bigquery.jobUser`, `pubsub.subscriber`, `pubsub.publisher`, `storage.objectAdmin`, `healthcare.fhirResourceReader`, plus setup-only `healthcare.fhirStoreAdmin` and `healthcare.datasetAdmin` (removed after Phase 3).

### Phase 2 — Synthetic data generation (Synthea)

Synthea generates 50 deterministic (seed 42) synthetic Massachusetts patients as FHIR R4 transaction bundles — one file per patient plus hospital/practitioner information bundles. Synthetic because real patient data is PHI. Requires Java 17+ (we installed Temurin after the Java 11 class-version error).

```bash
brew install --cask temurin            # Java 17+ for the Synthea jar
./data_generation/generate_synthea.sh  # downloads ~190MB jar, generates to output/fhir/

gcloud storage cp data_generation/output/fhir/*.json \
  gs://healthsync-staging-$PROJECT_ID/fhir-bundles/
gcloud storage ls gs://healthsync-staging-$PROJECT_ID/fhir-bundles/ | wc -l
```

**Verified:** 59 bundle files in GCS (50 patients + extras + hospital/practitioner bundles).

### Phase 3 — Cloud Healthcare API: FHIR store, import, export to BigQuery

Two steps. First, `import_fhir.sh` grants the Healthcare **service agent** its required access (bug 4.3), creates the `ehr-dev` dataset and `patient-records` FHIR R4 store (`--enable-update-create`, `--disable-referential-integrity` for synthetic data), and imports the bundles with `--content-structure=BUNDLE_PRETTY` (bug 4.2). Second, `fhir_to_bq.py` counts resources via FHIR search, triggers the native ANALYTICS-schema export to BigQuery, and polls the long-running operation.

```bash
./ingestion/fhir/import_fhir.sh

python -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt        # ranged pins after the beam 2.57 build failure (bug 4.6)

python ingestion/fhir/fhir_to_bq.py
```

**Verified:** 57 Patients and 23,000 Observations in the store; export created **24 tables** in `raw_healthcare` (Patient, Encounter, Observation, Condition, Claim, ExplanationOfBenefit, MedicationRequest, ...), nested/repeated fields preserved.

**Post-verification cleanup** (free-tier hygiene — data lives in BigQuery now):

```bash
gcloud healthcare fhir-stores delete patient-records --dataset=ehr-dev --location=us-central1 --quiet
gcloud projects remove-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:healthsync-pipeline@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/healthcare.datasetAdmin --condition=None --quiet
gcloud projects remove-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:healthsync-pipeline@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/healthcare.fhirStoreAdmin --condition=None --quiet
```

### Phase 4 — Pub/Sub infrastructure for the HL7 stream

Creates the main topic, a DLQ topic with its own subscription (so dead-lettered messages are retained and inspectable), the main subscription with `max-delivery-attempts=5`, and grants the **Pub/Sub service agent** permission to forward to the DLQ — without that binding, dead-lettering silently doesn't work.

```bash
./setup/phase4_pubsub_setup.sh
```

**Verified:** topics `hl7-adt-messages` + `hl7-adt-dlq`; subscriptions `hl7-adt-sub` + `hl7-adt-dlq-sub`.

### Phase 5 — Apache Beam streaming pipeline + HL7 publisher

The core engineering. `ParseHL7` (a Beam `DoFn`) splits `\r`-separated segments, handles the MSH off-by-one (MSH.1 is the field separator itself), extracts 12 fields including admit datetime from PV1.44 with a fallback scan for abbreviated segments (bug 4.8), converts HL7 timestamps to ISO 8601, and routes any parse failure to a tagged `errors` output → DLQ table. Windowing: 1-minute `FixedWindows`, `AfterWatermark` trigger, 300s allowed lateness. Unit-tested locally before any cloud run (`pipeline/test_parse_hl7.py`, 3 tests).

```bash
# Terminal 1 — streaming pipeline (DirectRunner = local, free)
python pipeline/hl7_beam_pipeline.py --project=$PROJECT_ID \
  --runner=DirectRunner --streaming

# Terminal 2 — publish 100 valid ADT^A01 + 5 malformed messages
python ingestion/hl7/hl7_publisher.py

# ~2-3 min after publisher finishes (windows must close), Ctrl-C terminal 1, then:
bq query --use_legacy_sql=false 'SELECT COUNT(*) AS events FROM `raw_healthcare.hl7_adt_events`'
bq query --use_legacy_sql=false 'SELECT COUNT(*) AS dlq FROM `raw_healthcare.hl7_adt_dlq`'
```

**Verified:** events = **100**, dlq = **5** — exactly the designed split. Table schemas from `bigquery/schemas/*.json`, created automatically by `WriteToBigQuery` with `CREATE_IF_NEEDED` / `WRITE_APPEND`.

### Phase 6 — Raw layer verification

Sanity queries across both feeds — table inventory, ADT summary, nested-FHIR preview, an HL7↔FHIR join (sparse by design: simulator MRNs vs Synthea UUIDs; real systems use an MPI), and DLQ review. Full set in `bigquery/verify_raw_layer.sql`.

```bash
bq query --use_legacy_sql=false < bigquery/verify_raw_layer.sql   # or run per-query in console
```

### Phase 7 — dbt 3-layer transformation

Staging views (flatten FHIR arrays with `SAFE_OFFSET`, cast types, rename `patient_mrn`→`patient_id`, standardize gender), one intermediate view (`int_patient_clinical_timeline` — UNION of FHIR encounters and HL7 admits with an `event_source` column), and two mart tables (`fct_patient_encounters` with `age_at_encounter` and length-of-stay; `dim_patients` with `age_years` and encounter stats). Credentials come from env vars, so `profiles.yml` is safely committed.

```bash
cd transform/healthsync_dbt
export DBT_PROFILES_DIR=$(pwd)
dbt debug        # connection check
dbt run          # 7 models
dbt test         # 17 tests
dbt docs generate && dbt docs serve   # lineage graph at localhost:8080
```

**Verified:** 7/7 models built (`fct_patient_encounters` = 3,000 rows, `dim_patients` = 57 rows); **17/17 tests PASS** (unique, not_null, accepted_values, custom `assert_no_future_birth_dates`); total runtime ~16s.

### Phase 8 — Orchestration (Cloud Run Job + Cloud Scheduler)

Replaces Cloud Composer (~$300+/month) with a sequential Python runner in a container, executed daily at 2 AM by Cloud Scheduler → Cloud Run Job (free tier). The streaming Beam step is bounded with `timeout 300` and exit code 124 treated as success, since `ReadFromPubSub` never terminates on its own. *Built and committed; deployment optional — not needed for the demo.*

```bash
./setup/phase8_deploy_orchestration.sh                        # build image, create job + schedule
gcloud run jobs execute healthsync-pipeline --region=us-central1   # manual smoke test
```

### Phase 9–10 — Documentation, git, GitHub

README (architecture, tech stack with AWS equivalents, data standards, setup, sample queries, cost), `docs/interview_qa.md` (12 first-person answers), this runbook, and a clean git history — one commit per phase, `.gitignore` blocking every key-file pattern, zero credentials ever tracked.

```bash
git log --oneline        # 13 commits, phase by phase
gh repo create healthsync-platform --public --source=. --push
```

### Final state

| Check | Result |
|---|---|
| `raw_healthcare` tables | 24 FHIR tables + `hl7_adt_events` (100) + `hl7_adt_dlq` (5) |
| `analytics` marts | `fct_patient_encounters` (3.0k rows), `dim_patients` (57 rows) |
| dbt tests | 17/17 PASS |
| Local unit tests | 3/3 PASS (`pipeline/test_parse_hl7.py`) |
| Credentials in git | none (verified via `git ls-files`) |
| Total GCP spend | ≈ $0 (free tier; optional Dataflow demo ~$0.10–0.30 not run) |
