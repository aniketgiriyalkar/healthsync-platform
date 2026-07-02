#!/usr/bin/env bash
# ============================================================
# HealthSync — Phase 3a: Cloud Healthcare API FHIR store
#
# Creates a Healthcare dataset + FHIR R4 store, imports the
# Synthea bundles from GCS.
#
# Cost: free tier covers first 1 GB of FHIR storage; 50
# synthetic patients ≈ 60–80 MB. Delete the store after the
# BigQuery export is verified (command at bottom).
# ============================================================
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?export PROJECT_ID first}"
LOCATION="us-central1"
DATASET="ehr-dev"
FHIR_STORE="patient-records"
BUCKET="gs://healthsync-staging-${PROJECT_ID}"

# 0. The Cloud Healthcare *service agent* (Google-managed SA) does the
#    actual GCS reads and BigQuery writes for import/export operations.
#    Grant it access up front or both operations fail with PERMISSION_DENIED.
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")
HC_AGENT="service-${PROJECT_NUMBER}@gcp-sa-healthcare.iam.gserviceaccount.com"

gcloud storage buckets add-iam-policy-binding "$BUCKET" \
  --member="serviceAccount:${HC_AGENT}" \
  --role=roles/storage.objectViewer --quiet

for ROLE in roles/bigquery.dataEditor roles/bigquery.jobUser; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${HC_AGENT}" \
    --role="$ROLE" --condition=None --quiet >/dev/null
done

# 1. Healthcare dataset (idempotent)
gcloud healthcare datasets describe "$DATASET" --location="$LOCATION" >/dev/null 2>&1 || \
  gcloud healthcare datasets create "$DATASET" --location="$LOCATION"

# 2. FHIR R4 store
#    --disable-referential-integrity: Synthea bundles reference
#    resources (Practitioner/Organization) that may import out of
#    order; disabling lets the import succeed.
#    --enable-update-create: allows PUT-as-create semantics used
#    by transaction bundles.
gcloud healthcare fhir-stores describe "$FHIR_STORE" \
    --dataset="$DATASET" --location="$LOCATION" >/dev/null 2>&1 || \
  gcloud healthcare fhir-stores create "$FHIR_STORE" \
    --dataset="$DATASET" \
    --location="$LOCATION" \
    --version=R4 \
    --enable-update-create \
    --disable-referential-integrity

# 3. Import Synthea bundles (long-running operation; gcloud waits)
#    BUNDLE_PRETTY = each file is ONE pretty-printed (multi-line) bundle,
#    which is Synthea's output format. Plain BUNDLE expects newline-
#    delimited JSON (one bundle per line) and misreads every line as a
#    resource — a ~5.6M-failure mistake we made once so you don't have to.
gcloud healthcare fhir-stores import gcs "$FHIR_STORE" \
  --dataset="$DATASET" \
  --location="$LOCATION" \
  --gcs-uri="${BUCKET}/fhir-bundles/*.json" \
  --content-structure=BUNDLE_PRETTY

echo "✅ FHIR import complete"

# ── Cleanup (run ONLY after Phase 3b BQ export is verified) ──
# gcloud healthcare fhir-stores delete patient-records \
#   --dataset=ehr-dev --location=us-central1 --quiet
