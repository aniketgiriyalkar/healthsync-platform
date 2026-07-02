-- Fact table: one row per FHIR encounter, enriched with patient
-- demographics and any HL7 ADT admit that matches the patient.
-- Note: HL7 MRNs come from a simulator, so the HL7 join is sparse
-- by design — real systems use an MPI for patient matching.

with encounters as (
    select * from {{ ref('stg_fhir_encounters') }}
),

patients as (
    select * from {{ ref('stg_fhir_patients') }}
),

adt as (
    select * from {{ ref('stg_hl7_adt_events') }}
)

select
    e.encounter_id,
    e.patient_id,

    -- demographics
    p.full_name,
    p.gender,
    p.birth_date,
    date_diff(cast(e.encounter_start as date), p.birth_date, year)
                                            as age_at_encounter,
    p.city,
    p.state,

    -- encounter detail
    e.encounter_class,
    e.encounter_type,
    e.encounter_status,
    e.encounter_start,
    e.encounter_end,
    e.length_of_stay_hours,

    -- HL7 enrichment (nullable — see note above)
    a.icd10_code,
    a.ward,
    a.attending_doctor_id,

    current_timestamp()                     as dbt_loaded_at

from encounters e
left join patients p
    on e.patient_id = p.patient_id
left join adt a
    on e.patient_id = a.patient_id
