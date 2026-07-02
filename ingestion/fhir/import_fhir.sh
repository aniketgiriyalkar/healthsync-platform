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
gcloud healthcare fhir-stores import gcs "$FHIR_STORE" \
  --dataset="$DATASET" \
  --location="$LOCATION" \
  --gcs-uri="${BUCKET}/fhir-bundles/*.json" \
  --content-structure=BUNDLE

echo "✅ FHIR import complete"

# ── Cleanup (run ONLY after Phase 3b BQ export is verified) ──
# gcloud healthcare fhir-stores delete patient-records \
#   --dataset=ehr-dev --location=us-central1 --quiet
