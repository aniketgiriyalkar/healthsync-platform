-- Dimension: one row per patient with current demographics.

with patients as (
    select * from {{ ref('stg_fhir_patients') }}
),

encounter_stats as (
    select
        patient_id,
        count(*)                    as total_encounters,
        max(encounter_start)        as most_recent_encounter
    from {{ ref('stg_fhir_encounters') }}
    group by patient_id
)

select
    p.patient_id,
    p.full_name,
    p.first_name,
    p.last_name,
    p.birth_date,
    date_diff(current_date(), p.birth_date, year)   as age_years,
    p.gender,
    p.street_address,
    p.city,
    p.state,
    p.zip_code,
    coalesce(e.total_encounters, 0)                 as total_encounters,
    e.most_recent_encounter,
    current_timestamp()                             as dbt_loaded_at

from patients p
left join encounter_stats e
    on p.patient_id = e.patient_id
