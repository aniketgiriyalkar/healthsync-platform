-- Standardize HL7 ADT admit events from the Beam pipeline.
-- patient_mrn → patient_id for join compatibility with FHIR models.

with source as (
    select * from {{ source('raw_healthcare', 'hl7_adt_events') }}
)

select
    message_id,
    message_type,
    patient_mrn                                 as patient_id,
    patient_name,
    date_of_birth                               as birth_date,
    case upper(gender)
        when 'M' then 'male'
        when 'F' then 'female'
        when 'O' then 'other'
        else 'unknown'
    end                                         as gender,
    admit_datetime,
    ward,
    attending_dr                                as attending_doctor_id,
    diagnosis_code                              as icd10_code,
    source_system,
    ingested_at,
    current_timestamp()                         as dbt_loaded_at

from source
