-- Flatten FHIR R4 Patient (ANALYTICS export schema).
-- name/address/telecom are REPEATED records; we take the first entry.

with source as (
    select * from {{ source('raw_healthcare', 'Patient') }}
)

select
    id                                                as patient_id,
    name[safe_offset(0)].family                       as last_name,
    name[safe_offset(0)].given[safe_offset(0)]        as first_name,
    concat(
        coalesce(name[safe_offset(0)].given[safe_offset(0)], ''),
        ' ',
        coalesce(name[safe_offset(0)].family, '')
    )                                                 as full_name,
    cast(birthDate as date)                           as birth_date,
    gender,
    address[safe_offset(0)].line[safe_offset(0)]      as street_address,
    address[safe_offset(0)].city                      as city,
    address[safe_offset(0)].state                     as state,
    address[safe_offset(0)].postalCode                as zip_code,
    telecom[safe_offset(0)].value                     as phone_number,
    current_timestamp()                               as dbt_loaded_at

from source
