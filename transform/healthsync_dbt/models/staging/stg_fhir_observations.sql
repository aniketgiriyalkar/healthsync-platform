-- Flatten FHIR R4 Observation (labs + vitals).
-- LOINC code lives in code.coding[0].code.

with source as (
    select * from {{ source('raw_healthcare', 'Observation') }}
)

select
    id                                          as observation_id,
    subject.patientId                           as patient_id,
    encounter.encounterId                       as encounter_id,
    status                                      as observation_status,
    code.text                                   as observation_name,
    code.coding[safe_offset(0)].code            as loinc_code,
    value.quantity.value                        as result_value,
    value.quantity.unit                         as result_unit,
    cast(effective.dateTime as timestamp)       as observation_datetime,
    current_timestamp()                         as dbt_loaded_at

from source
