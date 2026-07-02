"""HealthSync — Phase 8: lightweight orchestrator.

Replaces an Airflow DAG with a plain sequential runner, deployed as a
Cloud Run Job and triggered daily by Cloud Scheduler. Each step is a
subprocess; first failure aborts the run with a non-zero exit so
Cloud Run marks the execution failed (visible in Logs Explorer).

Why not Cloud Composer: ~$300+/month for a managed Airflow that
would run one linear DAG a day. Cloud Run Jobs free tier covers
this entirely.

Env required: PROJECT_ID, GOOGLE_APPLICATION_CREDENTIALS
(inside Cloud Run, the job's service account is used automatically).
"""

import logging
import subprocess
import sys
from datetime import datetime, timezone

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("healthsync-orchestrator")

# NOTE: the Beam step uses DirectRunner inside the container —
# free, and fine at this data volume. It's a *streaming* pipeline
# (ReadFromPubSub never terminates), so we bound it with `timeout`:
# 5 minutes is ample to drain ~105 messages, then exit code 124
# (timeout fired) is treated as success. Swap to DataflowRunner
# args for the one-time paid demo run.
BEAM_DRAIN_SECS = 300

STEPS = [
    ("Import FHIR bundles", ["bash", "ingestion/fhir/import_fhir.sh"], (0,)),
    ("Export FHIR to BQ", ["python", "ingestion/fhir/fhir_to_bq.py"], (0,)),
    ("Publish HL7 messages", ["python", "ingestion/hl7/hl7_publisher.py"], (0,)),
    ("Run Beam pipeline (drain)", [
        "timeout", str(BEAM_DRAIN_SECS),
        "python", "pipeline/hl7_beam_pipeline.py",
        "--project", "${PROJECT_ID}",
        "--runner=DirectRunner", "--streaming",
    ], (0, 124)),
    ("Run dbt transforms", ["bash", "-c",
                            "cd transform/healthsync_dbt && "
                            "DBT_PROFILES_DIR=$(pwd) dbt run && "
                            "DBT_PROFILES_DIR=$(pwd) dbt test"], (0,)),
]


def main() -> None:
    import os
    started = datetime.now(timezone.utc)
    for name, cmd, ok_codes in STEPS:
        cmd = [os.path.expandvars(c) for c in cmd]
        log.info("▶ Starting: %s", name)
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode not in ok_codes:
            log.error("✗ Failed: %s (exit %d)\nstdout:\n%s\nstderr:\n%s",
                      name, result.returncode,
                      result.stdout[-2000:], result.stderr[-2000:])
            sys.exit(1)
        log.info("✓ Done: %s", name)

    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    log.info("✅ HealthSync pipeline completed in %.0fs", elapsed)


if __name__ == "__main__":
    main()
