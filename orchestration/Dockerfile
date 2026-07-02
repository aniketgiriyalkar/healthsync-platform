# HealthSync orchestrator — Cloud Run Job image.
# Build from repo root:
#   gcloud builds submit --tag gcr.io/$PROJECT_ID/healthsync-orchestrator \
#     --file orchestration/Dockerfile .
FROM python:3.11-slim

# gcloud CLI needed by import_fhir.sh
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl gnupg ca-certificates \
    && curl -sSL https://packages.cloud.google.com/apt/doc/apt-key.gpg \
        | gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] \
        https://packages.cloud.google.com/apt cloud-sdk main" \
        > /etc/apt/sources.list.d/google-cloud-sdk.list \
    && apt-get update && apt-get install -y --no-install-recommends \
        google-cloud-cli \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

CMD ["python", "orchestration/run_pipeline.py"]
