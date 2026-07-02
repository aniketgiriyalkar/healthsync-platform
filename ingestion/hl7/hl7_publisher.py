"""HealthSync — Phase 4: HL7 v2 ADT^A01 message simulator → Pub/Sub.

Generates 100 realistic HL7 v2.5 ADT^A01 (admit) messages with
MSH/EVN/PID/PV1/DG1 segments and real ICD-10 codes, plus 5
intentionally malformed messages to exercise the dead-letter path
in the Beam pipeline.

Deterministic: Faker + random seeded with 42.
Cost: ~105 messages ≈ a few KB — deep inside Pub/Sub's 10 GB free tier.

Usage:
    export PROJECT_ID=<project>
    export GOOGLE_APPLICATION_CREDENTIALS=~/.gcp/healthsync-sa.json
    python ingestion/hl7/hl7_publisher.py            # publish to Pub/Sub
    python ingestion/hl7/hl7_publisher.py --dry-run  # print, don't publish
"""

import argparse
import os
import random
import sys
from datetime import datetime, timedelta, timezone

from faker import Faker

SEED = 42
NUM_MESSAGES = 100
NUM_MALFORMED = 5
TOPIC = "hl7-adt-messages"

# Real ICD-10 codes for common inpatient admissions
DIAGNOSES = [
    ("I21.0", "Acute myocardial infarction, anterior wall"),
    ("J18.9", "Pneumonia, unspecified organism"),
    ("I50.9", "Heart failure, unspecified"),
    ("E11.9", "Type 2 diabetes mellitus without complications"),
    ("N18.3", "Chronic kidney disease, stage 3"),
]

WARDS = ["ICU", "MED", "SURG", "CARD", "TELE"]
SERVICES = {"ICU": "MED", "MED": "MED", "SURG": "SUR", "CARD": "CAR", "TELE": "MED"}

fake = Faker()
Faker.seed(SEED)
random.seed(SEED)


def hl7_ts(dt: datetime) -> str:
    """HL7 timestamp: YYYYMMDDHHMMSS."""
    return dt.strftime("%Y%m%d%H%M%S")


def build_adt_a01(seq: int) -> str:
    """One realistic ADT^A01 message. \r is the HL7 segment separator."""
    now = datetime.now(timezone.utc)
    admit_dt = now - timedelta(hours=random.randint(0, 72),
                               minutes=random.randint(0, 59))
    msg_dt = admit_dt + timedelta(seconds=random.randint(5, 120))

    mrn = f"MRN{seq:05d}"
    last, first = fake.last_name().upper().replace("'", ""), fake.first_name()
    dob = fake.date_of_birth(minimum_age=25, maximum_age=90).strftime("%Y%m%d")
    gender = random.choice(["M", "F"])
    street = fake.street_address().replace("\n", " ")
    city = fake.city()
    state = fake.state_abbr()
    zipc = fake.zipcode()

    ward = random.choice(WARDS)
    room = random.randint(100, 599)
    bed = random.choice("ABC")
    dr_id = f"DR{random.randint(1, 40):03d}"
    dr_last, dr_first = fake.last_name(), fake.first_name()

    icd, desc = random.choice(DIAGNOSES)

    segments = [
        f"MSH|^~\\&|EPIC|MAIN_HOSPITAL|HEALTHSYNC|GCP|{hl7_ts(msg_dt)}||"
        f"ADT^A01|MSG{seq:05d}|P|2.5",
        f"EVN|A01|{hl7_ts(msg_dt)}",
        f"PID|1||{mrn}^^^HOSP^MR||{last}^{first}^||{dob}|{gender}|||"
        f"{street}^^{city}^{state}^{zipc}",
        # PV1 padded so admit datetime lands at PV1.44 per the HL7 v2.5 spec
        f"PV1|1|I|{ward}^{room}^{bed}^MAIN|U|||{dr_id}^{dr_last}^{dr_first}^^^MD"
        f"|||{SERVICES[ward]}|||ADM|A0||{dr_id}|INS|INS{random.randint(1,999):03d}"
        + "|" * 26 + hl7_ts(admit_dt),
        f"DG1|1|ICD10|{icd}|{desc}|{hl7_ts(admit_dt)}|A",
    ]
    return "\r".join(segments)


def build_malformed(kind: int) -> str:
    """Broken messages to demonstrate the dead-letter queue."""
    variants = [
        "GARBAGE NOT AN HL7 MESSAGE AT ALL",                       # no segments
        "MSH|^~\\&|EPIC|MAIN_HOSPITAL",                             # truncated MSH, no PID
        "MSH|^~\\&|EPIC|H|HS|GCP|20240101||ADT^A01|BAD01|P|2.5\r"
        "PID|1||MRN99999^^^HOSP^MR||Doe^Jane^||NOT_A_DATE|F",      # invalid DOB
        "EVN|A01|20240101120000\rPID|1||X",                        # missing MSH
        "MSH|^~\\&|EPIC|H|HS|GCP|20240101||ADT^A01|BAD02|P|2.5\r"
        "PID|1",                                                    # PID too short
    ]
    return variants[kind % len(variants)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true",
                        help="Print messages instead of publishing")
    args = parser.parse_args()

    messages = [build_adt_a01(i + 1) for i in range(NUM_MESSAGES)]
    messages += [build_malformed(i) for i in range(NUM_MALFORMED)]
    random.shuffle(messages)  # interleave bad messages realistically

    if args.dry_run:
        for m in messages[:3]:
            print(m.replace("\r", "\n"), end="\n---\n")
        print(f"[dry-run] would publish {len(messages)} messages")
        return

    from google.cloud import pubsub_v1  # imported here so dry-run needs no creds

    project_id = os.environ["PROJECT_ID"]
    publisher = pubsub_v1.PublisherClient()
    topic_path = publisher.topic_path(project_id, TOPIC)

    published = 0
    for msg in messages:
        future = publisher.publish(
            topic_path,
            msg.encode("utf-8"),
            message_type="ADT_A01",
            source_system="EPIC",
        )
        msg_id = future.result(timeout=30)
        published += 1
        print(f"published {published}/{len(messages)} id={msg_id}")

    print(f"✅ Published {published} messages "
          f"({NUM_MESSAGES} valid + {NUM_MALFORMED} malformed) to {TOPIC}")


if __name__ == "__main__":
    sys.exit(main())
