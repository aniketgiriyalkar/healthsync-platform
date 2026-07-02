# HealthSync — Interview Q&A

First-person answers, 3–5 sentences each. Practice these out loud.

## 1. Walk me through the overall architecture of this project.

HealthSync ingests two kinds of healthcare data that real hospitals produce. On the batch side, FHIR R4 patient bundles are imported into GCP's Cloud Healthcare API and exported natively to BigQuery, one table per resource type. On the streaming side, HL7 v2 ADT admit messages flow through Pub/Sub into an Apache Beam pipeline that parses each segment inside 1-minute windows and writes structured rows to BigQuery, with unparseable messages preserved in a dead-letter table. dbt then transforms both feeds through a staging–intermediate–marts architecture into analytics-ready fact and dimension tables. The whole thing is orchestrated daily by a Cloud Run Job triggered by Cloud Scheduler — a deliberate cost decision over Cloud Composer.

## 2. What is FHIR R4 and why is it important in healthcare data engineering?

FHIR — Fast Healthcare Interoperability Resources, release 4 — is the modern standard for representing and exchanging healthcare data as JSON resources over REST APIs. It models the clinical world as typed, referenced resources: Patient, Encounter, Observation, MedicationRequest, and so on. It matters because US regulation (the CMS Interoperability rules and ONC certification) effectively mandates FHIR APIs for payers and EHR vendors, so any modern healthcare data platform has to consume it. For a data engineer specifically, FHIR's deeply nested, repeated structures are a real modeling challenge — flattening them into analytical tables is exactly what my dbt staging layer does.

## 3. What is an HL7 v2 ADT message? What does each segment mean?

ADT stands for Admit/Discharge/Transfer — the real-time event feed hospitals emit whenever a patient's status changes, and an ADT^A01 specifically means a patient was admitted. It's a pipe-delimited format where each line is a segment: MSH is the message header identifying sender, receiver, timestamp, and message type; EVN describes the trigger event; PID carries patient identity — MRN, name, birth date, sex, address; PV1 describes the visit — patient class, assigned ward and bed, attending physician, and admit datetime at PV1.44; and DG1 carries the diagnosis with its ICD-10 code. It's a 1980s-era format, but it still carries the highest message volume in most hospitals, which is why I built the streaming half of the platform around it.

## 4. Why did you choose Pub/Sub over Kafka for this project?

Pub/Sub is serverless — no brokers, partitions, or cluster capacity to manage — so I could focus engineering effort on the pipeline logic rather than infrastructure. It integrates natively with Dataflow and has built-in dead-letter topic support, which I used to demonstrate poison-message handling. Cost was also decisive: my volume fits entirely in the free tier, while a Kafka cluster (even managed) has a fixed baseline cost. That said, I'd reach for Kafka when I need strict per-key ordering, message replay with long retention, or an existing on-prem ecosystem — the concepts transfer directly.

## 5. Explain the Apache Beam programming model. What is a PCollection?

Beam separates what you compute from where it runs: you build a pipeline as a graph of transforms, then execute it on a runner — DirectRunner locally or Dataflow in production, with zero code change, which is exactly how I developed for free and deployed once. A PCollection is Beam's core abstraction: an immutable, potentially unbounded, distributed collection of elements flowing through the pipeline. Transforms like ParDo consume PCollections and produce new ones — my ParseHL7 DoFn takes a PCollection of raw bytes and emits a parsed PCollection plus a tagged error output. The same model handles batch and streaming, which is Beam's key differentiator.

## 6. Why did you use windowing in your Dataflow pipeline?

Pub/Sub is an unbounded source — the pipeline never "finishes" — so I need windows to give aggregations and writes a boundary to complete against. I used 1-minute fixed windows with an AfterWatermark trigger, which fires when Beam believes all data for that minute has arrived. I also set 300 seconds of allowed lateness because hospital interface engines batch and retry — a message can legitimately arrive minutes after its event time, and I'd rather include it late than lose it. Windowing is also what makes the pipeline's behavior explainable and testable: each window is a self-contained unit of work.

## 7. How does your dead-letter queue work and why is it critical in healthcare?

There are two layers. At the Pub/Sub level, a subscription with max-delivery-attempts=5 forwards repeatedly-nacked messages to a DLQ topic. At the pipeline level, my ParseHL7 DoFn wraps parsing in a try/except and routes failures to a tagged side output that lands in a `hl7_adt_dlq` BigQuery table with the raw message, the error, and a timestamp. In healthcare, silently dropping a message could mean an admission that never appears downstream — clinical and billing decisions get made on this data, so every failure must be preserved, inspectable, and replayable. I even publish five intentionally malformed messages to prove the path works.

## 8. Walk me through your dbt 3-layer architecture.

Staging models are 1:1 with raw sources and do cleanup only: they flatten FHIR's nested arrays with SAFE_OFFSET, cast types, rename `patient_mrn` to `patient_id` for join compatibility, and standardize gender codes — no business logic. The intermediate layer holds reusable business logic: `int_patient_clinical_timeline` unions batch FHIR encounters and streaming HL7 admits into one ordered event stream per patient with an `event_source` column. Marts are the consumption layer: `fct_patient_encounters` joins encounters to demographics and diagnoses with derived fields like age-at-encounter, and `dim_patients` is one row per patient. Staging and intermediate are views (free, always fresh); marts are tables (fast for BI). Seventeen schema tests plus a custom no-future-birth-dates test guard the contracts between layers.

## 9. What does the `ref()` function do in dbt?

`ref()` resolves a model name to its fully-qualified warehouse table at compile time, so I never hardcode `project.dataset.table`. More importantly, it declares the dependency edge: dbt builds a DAG from all `ref()` calls and runs models in topological order — my mart can't build before its staging inputs. It's also what powers the lineage graph in dbt docs and environment portability, since the same `ref()` compiles to dev or prod targets. Sources work the same way via `source()`, which is how my staging models point at the raw BigQuery tables.

## 10. How does this project demonstrate your ability to work independently on GCP?

I took it from an empty GCP project to a working platform end to end: IAM design with a least-privilege service account, API enablement, and every resource provisioned by scripts I wrote — no console clicking that can't be reproduced. I made and defended real architecture decisions, the clearest being replacing Cloud Composer with Cloud Scheduler plus a Cloud Run Job, cutting orchestration cost from $300+/month to zero for a linear daily DAG. I debugged real integration issues — FHIR export schemas, HL7 field indexing quirks like MSH's off-by-one, Pub/Sub DLQ service-agent permissions. And I kept the entire build inside the free tier, which required actually understanding each service's pricing model.

## 11. How does your AWS experience translate to this GCP stack?

The architecture patterns are identical; only the service names change. Pub/Sub is SQS/Kinesis, BigQuery plays Redshift's role (though it's serverless with on-demand pricing, closer to Athena's model), Cloud Run Jobs plus Scheduler is Fargate plus EventBridge, GCS is S3, and the Healthcare API maps to AWS HealthLake. IAM concepts — service accounts, least-privilege roles — transfer directly. Because I learned the pattern (streaming ingestion → warehouse → SQL transformation → orchestration) rather than just one vendor's buttons, picking up the GCP implementations was mostly learning CLI syntax and pricing models, which this project forced me to do hands-on.

## 12. How would you productionize this for a real healthcare client?

First, compliance: sign a BAA with Google, put all PHI services behind VPC Service Controls, enable CMEK encryption, audit logging, and DLP scanning — and eliminate service account key files in favor of workload identity. Second, reliability: move the Beam job to Dataflow with autoscaling and monitoring/alerting on watermark lag and DLQ depth, add exactly-once BigQuery writes via Storage Write API, and CI/CD with automated dbt tests gating deployment. Third, data quality: a real master patient index for identity resolution instead of joining on MRN, plus contract tests on inbound HL7 feeds. Finally, I'd introduce environments (dev/stage/prod) with Terraform managing all infrastructure instead of shell scripts.
