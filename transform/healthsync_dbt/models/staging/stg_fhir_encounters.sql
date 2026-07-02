-- Flatten FHIR R4 Encounter. subject.patientId is populated by the
-- ANALYTICS export when the reference targets a Patient.

with source as (
    select * from {{ source('raw_healthcare', 'Encounter') }}
)

select
    id                                          as encounter_id,
    subject.patientId                           as patient_id,
    status                                      as encounter_status,
    class.code                                  as encounter_class,
    type[safe_offset(0)].text                   as encounter_type,
    cast(period.start as timestamp)             as encounter_start,
    cast(period.`end` as timestamp)             as encounter_end,
    timestamp_diff(
        cast(period.`end` as timestamp),
        cast(period.start as timestamp),
        hour
    )                                           as length_of_stay_hours,
    serviceProvider.organizationId              as organization_id,
    current_timestamp()                         as dbt_loaded_at

from source
where status != 'entered-in-error'
