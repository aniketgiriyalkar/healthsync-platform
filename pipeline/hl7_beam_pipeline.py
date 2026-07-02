"""HealthSync — Phase 5: Apache Beam pipeline for HL7 v2 ADT streaming.

Reads raw HL7 v2.5 messages from Pub/Sub, parses MSH/PID/PV1/DG1
segments into structured rows, and writes to BigQuery. Parse
failures go to a dead-letter table via a tagged side output —
in healthcare you never silently drop a message.

Windowing: 1-minute fixed windows, AfterWatermark trigger,
300s allowed lateness (hospital interface engines can deliver late).

Run modes
---------
# Development — DirectRunner, local, FREE:
python pipeline/hl7_beam_pipeline.py \
    --project=$PROJECT_ID --runner=DirectRunner --streaming

# Production demo — DataflowRunner (COSTS ~$0.10-0.30 for a short run;
# confirm first, terminate immediately after):
python pipeline/hl7_beam_pipeline.py \
    --project=$PROJECT_ID --runner=DataflowRunner --streaming \
    --region=us-central1 --max_num_workers=2 \
    --machine_type=n1-standard-1 \
    --temp_location=gs://healthsync-staging-$PROJECT_ID/dataflow-temp \
    --staging_location=gs://healthsync-staging-$PROJECT_ID/dataflow-staging
"""

import argparse
import json
import logging
import os
from datetime import datetime, timezone

import apache_beam as beam
from apache_beam.options.pipeline_options import (
    PipelineOptions,
    StandardOptions,
)
from apache_beam.transforms.trigger import (
    AccumulationMode,
    AfterWatermark,
)
from apache_beam.transforms.window import FixedWindows

SUBSCRIPTION_TMPL = "projects/{project}/subscriptions/hl7-adt-sub"
EVENTS_TABLE_TMPL = "{project}:raw_healthcare.hl7_adt_events"
DLQ_TABLE_TMPL = "{project}:raw_healthcare.hl7_adt_dlq"


def _load_schema(filename: str) -> dict:
    """Load a BQ schema JSON from bigquery/schemas/ into Beam format."""
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "bigquery", "schemas", filename,
    )
    with open(path) as f:
        return {"fields": json.load(f)}


def hl7_date_to_iso(value: str) -> str:
    """YYYYMMDD → YYYY-MM-DD (BQ DATE). Raises on bad input."""
    return datetime.strptime(value[:8], "%Y%m%d").strftime("%Y-%m-%d")


def hl7_ts_to_iso(value: str) -> str:
    """HL7 timestamp YYYYMMDDHHMMSS → ISO 8601 UTC."""
    return (
        datetime.strptime(value[:14], "%Y%m%d%H%M%S")
        .replace(tzinfo=timezone.utc)
        .isoformat()
    )


class ParseHL7(beam.DoFn):
    """Parse a raw HL7 v2 message into a BigQuery-ready dict.

    Emits to the main output on success; tagged output 'errors'
    receives {raw_message, error, failed_at} on any failure.
    """

    ERRORS = "errors"

    def process(self, element: bytes):
        raw = element.decode("utf-8", errors="replace")
        try:
            # HL7 segments are \r-separated (tolerate \n from test tools)
            segments = {}
            for seg in raw.replace("\n", "\r").split("\r"):
                if seg.strip():
                    segments.setdefault(seg.split("|", 1)[0], seg.split("|"))

            if "MSH" not in segments:
                raise ValueError("Missing MSH segment")
            if "PID" not in segments:
                raise ValueError("Missing PID segment")

            msh, pid = segments["MSH"], segments["PID"]
            pv1 = segments.get("PV1", [])
            dg1 = segments.get("DG1", [])

            def field(seg_fields, idx, seg_name):
                if len(seg_fields) <= idx or not seg_fields[idx]:
                    raise ValueError(f"Missing {seg_name}.{idx}")
                return seg_fields[idx]

            def opt(seg_fields, idx):
                return seg_fields[idx] if len(seg_fields) > idx and seg_fields[idx] else None

            # MSH indexing quirk: MSH.1 is the field separator itself,
            # so MSH.9 (message type) is list index 8, MSH.10 index 9.
            message_type = field(msh, 8, "MSH")
            message_id = field(msh, 9, "MSH")

            patient_mrn = field(pid, 3, "PID").split("^")[0]
            name_raw = opt(pid, 5)
            patient_name = None
            if name_raw:
                parts = name_raw.split("^")
                patient_name = f"{parts[0]}^{parts[1] if len(parts) > 1 else ''}"

            dob_raw = opt(pid, 7)
            date_of_birth = hl7_date_to_iso(dob_raw) if dob_raw else None
            gender = opt(pid, 8)

            # PV1.44 = admit date/time. Some interface engines emit
            # abbreviated PV1 segments, so fall back to the last field
            # that looks like an HL7 timestamp.
            admit_raw = opt(pv1, 44)
            if admit_raw is None:
                admit_raw = next(
                    (f for f in reversed(pv1)
                     if f and f.isdigit() and len(f) >= 12),
                    None,
                )
            admit_datetime = hl7_ts_to_iso(admit_raw) if admit_raw else None
            ward_raw = opt(pv1, 3)
            ward = ward_raw.split("^")[0] if ward_raw else None
            dr_raw = opt(pv1, 7)
            attending_dr = dr_raw.split("^")[0] if dr_raw else None

            diagnosis_code = opt(dg1, 3)

            yield {
                "message_id": message_id,
                "message_type": message_type,
                "patient_mrn": patient_mrn,
                "patient_name": patient_name,
                "date_of_birth": date_of_birth,
                "gender": gender,
                "admit_datetime": admit_datetime,
                "ward": ward,
                "attending_dr": attending_dr,
                "diagnosis_code": diagnosis_code,
                "source_system": "EPIC",
                "ingested_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:  # noqa: BLE001 — DLQ must catch everything
            yield beam.pvalue.TaggedOutput(
                self.ERRORS,
                {
                    "raw_message": raw,
                    "error": f"{type(exc).__name__}: {exc}",
                    "failed_at": datetime.now(timezone.utc).isoformat(),
                },
            )


def build_pipeline(p: beam.Pipeline, project: str) -> None:
    results = (
        p
        | "ReadFromPubSub" >> beam.io.ReadFromPubSub(
            subscription=SUBSCRIPTION_TMPL.format(project=project)
        )
        | "Window1Min" >> beam.WindowInto(
            FixedWindows(60),
            trigger=AfterWatermark(),
            accumulation_mode=AccumulationMode.DISCARDING,
            allowed_lateness=300,
        )
        | "ParseHL7" >> beam.ParDo(ParseHL7()).with_outputs(
            ParseHL7.ERRORS, main="parsed"
        )
    )

    _ = results.parsed | "WriteEvents" >> beam.io.WriteToBigQuery(
        EVENTS_TABLE_TMPL.format(project=project),
        schema=_load_schema("hl7_adt_events.json"),
        write_disposition=beam.io.BigQueryDisposition.WRITE_APPEND,
        create_disposition=beam.io.BigQueryDisposition.CREATE_IF_NEEDED,
    )

    _ = results.errors | "WriteDLQ" >> beam.io.WriteToBigQuery(
        DLQ_TABLE_TMPL.format(project=project),
        schema=_load_schema("hl7_adt_dlq.json"),
        write_disposition=beam.io.BigQueryDisposition.WRITE_APPEND,
        create_disposition=beam.io.BigQueryDisposition.CREATE_IF_NEEDED,
    )


def main() -> None:
    logging.getLogger().setLevel(logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args, beam_args = parser.parse_known_args()

    options = PipelineOptions(beam_args, project=args.project)
    options.view_as(StandardOptions).streaming = True

    with beam.Pipeline(options=options) as p:
        build_pipeline(p, args.project)


if __name__ == "__main__":
    main()
