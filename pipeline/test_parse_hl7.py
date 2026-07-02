"""Unit tests for ParseHL7 — runs locally, no GCP needed.

    python -m pytest pipeline/test_parse_hl7.py -v
"""

import apache_beam as beam
from apache_beam.testing.test_pipeline import TestPipeline
from apache_beam.testing.util import assert_that, is_not_empty

from hl7_beam_pipeline import ParseHL7

VALID_MSG = (
    "MSH|^~\\&|EPIC|MAIN_HOSPITAL|HEALTHSYNC|GCP|20240115143022||"
    "ADT^A01|MSG00001|P|2.5\r"
    "EVN|A01|20240115143022\r"
    "PID|1||MRN00001^^^HOSP^MR||Smith^John^||19650315|M|||"
    "123 Main St^^Boston^MA^02101\r"
    "PV1|1|I|ICU^101^A^MAIN|U|||DR001^Johnson^Mary^^^MD|||MED|||ADM|A0||"
    "DR001|INS|INS001|||||||||||20240115143000\r"
    "DG1|1|ICD10|I21.0|Acute myocardial infarction, anterior wall|"
    "20240115143000|A"
)

MALFORMED = [
    b"GARBAGE NOT AN HL7 MESSAGE AT ALL",
    b"MSH|^~\\&|EPIC|MAIN_HOSPITAL",
    b"EVN|A01|20240101120000\rPID|1||X",
]


def _parse_one(raw: bytes):
    """Run ParseHL7 directly, splitting main vs error outputs."""
    ok, err = [], []
    for out in ParseHL7().process(raw):
        if isinstance(out, beam.pvalue.TaggedOutput):
            err.append(out.value)
        else:
            ok.append(out)
    return ok, err


def test_valid_message_fields():
    ok, err = _parse_one(VALID_MSG.encode())
    assert not err
    row = ok[0]
    assert row["message_id"] == "MSG00001"
    assert row["message_type"] == "ADT^A01"
    assert row["patient_mrn"] == "MRN00001"
    assert row["patient_name"] == "Smith^John"
    assert row["date_of_birth"] == "1965-03-15"
    assert row["gender"] == "M"
    assert row["admit_datetime"] == "2024-01-15T14:30:00+00:00"
    assert row["ward"] == "ICU"
    assert row["attending_dr"] == "DR001"
    assert row["diagnosis_code"] == "I21.0"
    assert row["source_system"] == "EPIC"
    assert row["ingested_at"]


def test_malformed_messages_go_to_dlq():
    for raw in MALFORMED:
        ok, err = _parse_one(raw)
        assert not ok, f"should have failed: {raw!r}"
        assert err[0]["raw_message"]
        assert err[0]["error"]
        assert err[0]["failed_at"]


def test_in_beam_pipeline():
    """End-to-end through a real (local, in-memory) Beam pipeline."""
    with TestPipeline() as p:
        results = (
            p
            | beam.Create([VALID_MSG.encode()] + MALFORMED)
            | beam.ParDo(ParseHL7()).with_outputs(
                ParseHL7.ERRORS, main="parsed"
            )
        )
        assert_that(results.parsed, is_not_empty(), label="parsed_not_empty")
        assert_that(results.errors, is_not_empty(), label="errors_not_empty")
