-- Singular test: fails if any patient has a birth date in the future.
-- Returns rows = test failure.

select
    patient_id,
    birth_date
from {{ ref('stg_fhir_patients') }}
where birth_date > current_date()
