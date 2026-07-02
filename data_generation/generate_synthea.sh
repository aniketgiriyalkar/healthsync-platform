#!/usr/bin/env bash
# ============================================================
# HealthSync — Phase 2: Synthetic patient generation (Synthea)
#
# Generates exactly 50 synthetic patients as FHIR R4
# transaction bundles (1 file per patient + hospital/practitioner
# information bundles). Deterministic via --seed 42.
#
# Why Synthea: real patient data is PHI (HIPAA-protected).
# Synthea is the industry standard for realistic synthetic
# healthcare data.
#
# Requires: Java 11+
# Cost: $0 (runs locally)
# ============================================================
set -euo pipefail
cd "$(dirname "$0")"

JAR="synthea-with-dependencies.jar"
JAR_URL="https://github.com/synthetichealth/synthea/releases/download/master-branch-latest/synthea-with-dependencies.jar"
PATIENTS=50
SEED=42

# 1. Download Synthea if not present (~200 MB)
if [ ! -f "$JAR" ]; then
  echo "Downloading Synthea..."
  curl -fL -o "$JAR" "$JAR_URL"
fi

# 2. Generate: FHIR R4 only, no CSV/CCDA noise
rm -rf output/
java -jar "$JAR" \
  -p "$PATIENTS" \
  --seed "$SEED" \
  --exporter.fhir.export true \
  --exporter.hospital.fhir.export true \
  --exporter.practitioner.fhir.export true \
  --exporter.csv.export false \
  --exporter.ccda.export false \
  Massachusetts

# 3. Report
COUNT=$(ls output/fhir/*.json | wc -l | tr -d ' ')
echo "──────────────────────────────────────"
echo "Generated $COUNT FHIR bundle files in $(pwd)/output/fhir/"
echo ""
echo "Sample Patient resource (first 40 lines):"
FIRST_PATIENT=$(ls output/fhir/*.json | grep -v hospitalInformation | grep -v practitionerInformation | head -1)
python3 -c "
import json, sys
with open('$FIRST_PATIENT') as f:
    bundle = json.load(f)
patient = next(e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == 'Patient')
print('\n'.join(json.dumps(patient, indent=2).splitlines()[:40]))
"
echo "──────────────────────────────────────"
echo "Next: upload to GCS with:"
echo "  gsutil -m cp output/fhir/*.json gs://healthsync-staging-\$PROJECT_ID/fhir-bundles/"
