"""HealthSync — Phase 3b: FHIR store → BigQuery export.

1. Counts Patient and Observation resources via FHIR search.
2. Triggers the native Healthcare API → BigQuery export using the
   ANALYTICS schema (one BQ table per FHIR resource type, nested/
   repeated fields preserved).
3. Polls the long-running operation until done.
4. Lists the tables created in raw_healthcare.

Auth: uses GOOGLE_APPLICATION_CREDENTIALS (service account JSON).
Cost: export itself is free; BQ storage well within 10 GB free tier.

Usage:
    export PROJECT_ID=<project>
    export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
    python ingestion/fhir/fhir_to_bq.py
"""

import os
import sys
import time

from google.cloud import bigquery
from googleapiclient import discovery

PROJECT_ID = os.environ["PROJECT_ID"]
LOCATION = "us-central1"
DATASET = "ehr-dev"
FHIR_STORE = "patient-records"
BQ_DATASET = "raw_healthcare"

FHIR_STORE_PATH = (
    f"projects/{PROJECT_ID}/locations/{LOCATION}"
    f"/datasets/{DATASET}/fhirStores/{FHIR_STORE}"
)


def get_client():
    """Healthcare API client via discovery (no dedicated PyPI lib)."""
    return discovery.build("healthcare", "v1")


def count_resources(client, resource_type: str) -> int:
    """Count resources using _summary=count FHIR search."""
    result = (
        client.projects()
        .locations()
        .datasets()
        .fhirStores()
        .fhir()
        .search(
            parent=FHIR_STORE_PATH,
            body={"resourceType": resource_type},
        )
        .execute()
    )
    # search returns a FHIR Bundle; 'total' present for small result sets
    return result.get("total", len(result.get("entry", [])))


def export_to_bigquery(client) -> str:
    """Kick off FHIR → BQ export with ANALYTICS schema."""
    export_body = {
        "bigqueryDestination": {
            "datasetUri": f"bq://{PROJECT_ID}.{BQ_DATASET}",
            "schemaConfig": {
                "schemaType": "ANALYTICS",
                "recursiveStructureDepth": 3,
            },
            "writeDisposition": "WRITE_TRUNCATE",
        }
    }
    op = (
        client.projects()
        .locations()
        .datasets()
        .fhirStores()
        .export(name=FHIR_STORE_PATH, body=export_body)
        .execute()
    )
    return op["name"]


def wait_for_operation(client, op_name: str, poll_secs: int = 10) -> None:
    """Poll the long-running operation until it completes."""
    ops = client.projects().locations().datasets().operations()
    while True:
        op = ops.get(name=op_name).execute()
        if op.get("done"):
            if "error" in op:
                print(f"❌ Export failed: {op['error']}", file=sys.stderr)
                sys.exit(1)
            print("✅ Export operation complete")
            return
        print("  ...export running, polling again in "
              f"{poll_secs}s ({op_name.split('/')[-1]})")
        time.sleep(poll_secs)


def list_bq_tables() -> None:
    bq = bigquery.Client(project=PROJECT_ID)
    tables = sorted(t.table_id for t in bq.list_tables(BQ_DATASET))
    print(f"\nTables in {BQ_DATASET} ({len(tables)}):")
    for t in tables:
        print(f"  - {t}")


def main() -> None:
    client = get_client()

    for rt in ("Patient", "Observation"):
        print(f"{rt} count: {count_resources(client, rt)}")

    print("\nStarting FHIR → BigQuery export (ANALYTICS schema)...")
    op_name = export_to_bigquery(client)
    wait_for_operation(client, op_name)
    list_bq_tables()


if __name__ == "__main__":
    main()
