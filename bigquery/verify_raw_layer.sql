-- ============================================================
-- HealthSync — Phase 6: Raw layer verification
-- Run each query in the BigQuery console (or `bq query`) after
-- Phases 3–5 complete. Paste actual results into the comments
-- below each query.
-- Cost: trivial — well within the 1 TB/month free query tier.
-- ============================================================

-- 1. Confirm all tables exist
SELECT table_id, row_count, size_bytes
FROM `raw_healthcare.__TABLES__`
ORDER BY table_id;
-- RESULTS:
-- (paste here)

-- 2. HL7 ADT events summary
SELECT
  message_type,
  COUNT(*) AS event_count,
  COUNT(DISTINCT patient_mrn) AS unique_patients,
  MIN(admit_datetime) AS earliest_admit,
  MAX(admit_datetime) AS latest_admit
FROM `raw_healthcare.hl7_adt_events`
GROUP BY message_type;
-- RESULTS:
-- (paste here)

-- 3. FHIR Patient preview (nested field access on ANALYTICS schema)
SELECT
  id AS patient_id,
  name[SAFE_OFFSET(0)].family AS last_name,
  name[SAFE_OFFSET(0)].given[SAFE_OFFSET(0)] AS first_name,
  birthDate,
  gender
FROM `raw_healthcare.Patient`
LIMIT 10;
-- RESULTS:
-- (paste here)

-- 4. Cross-reference: join HL7 ADT with FHIR Patient
-- NOTE: HL7 MRNs are simulator-generated and FHIR ids are Synthea
-- UUIDs, so this join is expected to be sparse — it demonstrates
-- the join pattern, not real linkage. (Real systems solve this
-- with an MPI / patient-matching layer.)
SELECT
  a.patient_mrn,
  a.patient_name,
  p.birthDate,
  COUNT(a.message_id) AS adt_event_count
FROM `raw_healthcare.hl7_adt_events` a
LEFT JOIN `raw_healthcare.Patient` p ON a.patient_mrn = p.id
GROUP BY 1, 2, 3
ORDER BY adt_event_count DESC
LIMIT 20;
-- RESULTS:
-- (paste here)

-- 5. Dead-letter review (expect ~5 rows — the intentionally
--    malformed messages from hl7_publisher.py)
SELECT raw_message, error, failed_at
FROM `raw_healthcare.hl7_adt_dlq`
ORDER BY failed_at;
-- RESULTS:
-- (paste here)
