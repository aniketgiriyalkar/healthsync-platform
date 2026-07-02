#!/usr/bin/env bash
# HealthSync — Phase 4: Pub/Sub topics + subscription (free tier)
set -euo pipefail
PROJECT_ID="${PROJECT_ID:?export PROJECT_ID first}"

gcloud pubsub topics create hl7-adt-messages --project="$PROJECT_ID" || true
gcloud pubsub topics create hl7-adt-dlq --project="$PROJECT_ID" || true

# DLQ subscription so dead-lettered messages are retained/inspectable
gcloud pubsub subscriptions create hl7-adt-dlq-sub \
  --topic=hl7-adt-dlq --project="$PROJECT_ID" || true

gcloud pubsub subscriptions create hl7-adt-sub \
  --topic=hl7-adt-messages \
  --dead-letter-topic=hl7-adt-dlq \
  --max-delivery-attempts=5 \
  --ack-deadline=60 \
  --project="$PROJECT_ID" || true

# Pub/Sub service agent needs permission to forward to the DLQ
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")
PUBSUB_SA="service-${PROJECT_NUMBER}@gcp-sa-pubsub.iam.gserviceaccount.com"
gcloud pubsub topics add-iam-policy-binding hl7-adt-dlq \
  --member="serviceAccount:${PUBSUB_SA}" --role=roles/pubsub.publisher
gcloud pubsub subscriptions add-iam-policy-binding hl7-adt-sub \
  --member="serviceAccount:${PUBSUB_SA}" --role=roles/pubsub.subscriber

echo "✅ Pub/Sub setup complete"
gcloud pubsub topics list --format="value(name)"
gcloud pubsub subscriptions list --format="value(name)"
