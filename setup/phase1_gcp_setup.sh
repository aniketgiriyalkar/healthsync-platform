#!/usr/bin/env bash
# ============================================================
# HealthSync — Phase 1: GCP project setup
# Cost: $0 — this script only enables APIs and creates
# free-tier resources (SA, bucket, BQ datasets).
# ============================================================
set -euo pipefail

# ── EDIT THIS ────────────────────────────────────────────────
export PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID, e.g. export PROJECT_ID=healthsync-platform-123}"
export REGION="us-central1"
export SA_NAME="healthsync-pipeline"
export SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
export BUCKET="gs://healthsync-staging-${PROJECT_ID}"

for CMD in gcloud gsutil bq; do
  if ! command -v "$CMD" >/dev/null 2>&1; then
    echo "ERROR: '$CMD' is not installed or is not on PATH." >&2
    echo "Install and initialize the Google Cloud CLI, then rerun this script:" >&2
    echo "  https://docs.cloud.google.com/sdk/docs/install-sdk" >&2
    echo "  gcloud init" >&2
    exit 127
  fi
done

ACTIVE_ACCOUNT="$(gcloud config get-value account 2>/dev/null || true)"
BILLING_ENABLED="$(gcloud billing projects describe "$PROJECT_ID" --format="value(billingEnabled)" 2>/dev/null || true)"
if [[ "$BILLING_ENABLED" != "True" ]]; then
  echo "ERROR: Billing is not enabled for project '$PROJECT_ID', or this account cannot verify it." >&2
  echo "Active gcloud account: ${ACTIVE_ACCOUNT:-unknown}" >&2
  echo "Link the project to an active Cloud Billing account, then rerun this script." >&2
  echo "Check status with:" >&2
  echo "  gcloud billing projects describe $PROJECT_ID" >&2
  echo "Google Cloud Console:" >&2
  echo "  https://console.cloud.google.com/billing/linkedaccount?project=$PROJECT_ID" >&2
  exit 1
fi

# 1. Enable APIs (free — you pay only for usage)
gcloud services enable \
  healthcare.googleapis.com \
  bigquery.googleapis.com \
  dataflow.googleapis.com \
  pubsub.googleapis.com \
  storage.googleapis.com \
  run.googleapis.com \
  cloudscheduler.googleapis.com \
  cloudbuild.googleapis.com \
  --project="$PROJECT_ID"

# 2. Service account
gcloud iam service-accounts create "$SA_NAME" \
  --project="$PROJECT_ID" \
  --display-name="HealthSync pipeline service account" || true

# 3. Roles (least privilege)
for ROLE in \
  roles/dataflow.worker \
  roles/bigquery.dataEditor \
  roles/bigquery.jobUser \
  roles/pubsub.subscriber \
  roles/pubsub.publisher \
  roles/storage.objectAdmin \
  roles/healthcare.fhirResourceReader \
  roles/healthcare.fhirStoreAdmin \
  roles/healthcare.datasetAdmin
do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${SA_EMAIL}" \
    --role="$ROLE" --condition=None --quiet
done
# NOTE: roles/healthcare.datasetAdmin is for setup only.
# Remove after Phase 3:
#   gcloud projects remove-iam-policy-binding $PROJECT_ID \
#     --member="serviceAccount:$SA_EMAIL" --role=roles/healthcare.datasetAdmin

# 4. Key (stays OUTSIDE the repo — see .gitignore)
mkdir -p ~/.gcp
[ -f ~/.gcp/healthsync-sa.json ] || \
  gcloud iam service-accounts keys create ~/.gcp/healthsync-sa.json \
    --project="$PROJECT_ID" \
    --iam-account="$SA_EMAIL"
echo "export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json"

# 5. Staging bucket (free tier: 5 GB)
gsutil ls "$BUCKET" 2>/dev/null || gsutil mb -l "$REGION" "$BUCKET"

# 6. BigQuery datasets (free tier: 10 GB storage)
bq --location="$REGION" mk --dataset "${PROJECT_ID}:raw_healthcare" || true
bq --location="$REGION" mk --dataset "${PROJECT_ID}:analytics" || true

# ── Verification ─────────────────────────────────────────────
echo "──────── VERIFICATION ────────"
gcloud projects describe "$PROJECT_ID" --format="value(projectId,lifecycleState)"
gsutil ls "$BUCKET"
bq ls "${PROJECT_ID}:"
gcloud iam service-accounts describe "$SA_EMAIL" --format="value(email)"
echo "✅ Phase 1 complete"
