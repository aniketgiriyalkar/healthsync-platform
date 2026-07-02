#!/usr/bin/env bash
# ============================================================
# HealthSync — Phase 8: deploy Cloud Run Job + Cloud Scheduler
# Cost: Cloud Run Jobs free tier (180k vCPU-sec/mo) covers a
# daily run; Cloud Scheduler first 3 jobs free. Cloud Build
# free tier: 120 build-min/day.
# ============================================================
set -euo pipefail
PROJECT_ID="${PROJECT_ID:?export PROJECT_ID first}"
REGION="us-central1"
SA_EMAIL="healthsync-pipeline@${PROJECT_ID}.iam.gserviceaccount.com"
IMAGE="gcr.io/${PROJECT_ID}/healthsync-orchestrator"

# 1. Build + push image (run from repo root)
gcloud builds submit --tag "$IMAGE" .

# 2. Cloud Run Job
gcloud run jobs describe healthsync-pipeline --region="$REGION" >/dev/null 2>&1 && \
  gcloud run jobs update healthsync-pipeline --image="$IMAGE" --region="$REGION" || \
  gcloud run jobs create healthsync-pipeline \
    --image="$IMAGE" \
    --region="$REGION" \
    --memory=2Gi \
    --task-timeout=3600 \
    --service-account="$SA_EMAIL" \
    --set-env-vars="PROJECT_ID=${PROJECT_ID}"

# Scheduler's SA needs permission to invoke the job
gcloud run jobs add-iam-policy-binding healthsync-pipeline \
  --region="$REGION" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role=roles/run.invoker

# 3. Daily trigger at 2 AM
gcloud scheduler jobs describe healthsync-daily --location="$REGION" >/dev/null 2>&1 || \
  gcloud scheduler jobs create http healthsync-daily \
    --location="$REGION" \
    --schedule="0 2 * * *" \
    --uri="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT_ID}/jobs/healthsync-pipeline:run" \
    --http-method=POST \
    --oauth-service-account-email="$SA_EMAIL"

# 4. Manual smoke-test run
echo "Trigger a run now with:"
echo "  gcloud run jobs execute healthsync-pipeline --region=$REGION"
echo "✅ Phase 8 deployed"
