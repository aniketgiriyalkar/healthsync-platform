-- Unified clinical event timeline: FHIR encounters (batch) and
-- HL7 ADT admits (streaming) stacked into one event stream per
-- patient. event_source distinguishes provenance.

with fhir_events as (

    select
        patient_id,
        encounter_id                as event_id,
        'FHIR'                      as event_source,
        encounter_type              as event_description,
        encounter_start             as event_timestamp,
        encounter_end,
        length_of_stay_hours,
        cast(null as string)        as ward,
        cast(null as string)        as icd10_code
    from {{ ref('stg_fhir_encounters') }}

),

hl7_events as (

    select
        patient_id,
        message_id                  as event_id,
        'HL7_ADT'                   as event_source,
        concat('ADT admit — ward ', coalesce(ward, 'UNKNOWN'))
                                    as event_description,
        admit_datetime              as event_timestamp,
        cast(null as timestamp)     as encounter_end,
        cast(null as int64)         as length_of_stay_hours,
        ward,
        icd10_code
    from {{ ref('stg_hl7_adt_events') }}

),

unioned as (

    select * from fhir_events
    union all
    select * from hl7_events

)

select *
from unioned
order by patient_id, event_timestamp
