"use client";
import { useApi } from "../../../lib/api";

export default function PatientDetail({ params }) {
  const { id } = params; // Next 14: params is a plain object in client pages
  const patient = useApi(`/api/patients/${id}`);
  const timeline = useApi(`/api/patients/${id}/timeline`);

  if (patient.error) return <p className="err">API error: {patient.error}</p>;
  if (patient.loading) return <p className="loading">Loading patient…</p>;

  const p = patient.data;

  return (
    <>
      <h1>{p.full_name}</h1>
      <p className="sub">
        {p.gender} · {p.age_years} yrs · {p.city}, {p.state} {p.zip_code} ·{" "}
        {p.total_encounters} encounters
      </p>

      <div className="card">
        <h2>
          Clinical timeline — FHIR encounters (batch) + HL7 ADT admits (stream),
          unified by dbt
        </h2>

        {timeline.loading && <p className="loading">Loading timeline…</p>}
        {timeline.data && timeline.data.length === 0 && (
          <p className="sub" style={{ marginBottom: 0 }}>
            No events for this patient. (HL7 MRNs are simulator-generated, so
            most timelines show FHIR events only — real systems solve identity
            with an MPI.)
          </p>
        )}

        <ul className="timeline">
          {(timeline.data || []).map((e) => (
            <li key={e.event_id} className={e.event_source === "HL7_ADT" ? "hl7" : ""}>
              <div className="when">
                {e.event_timestamp?.replace("T", " ").slice(0, 16)}{" "}
                <span className={`badge ${e.event_source === "HL7_ADT" ? "hl7" : "fhir"}`}>
                  {e.event_source}
                </span>
              </div>
              <div className="what">
                {e.event_description || "Encounter"}
                {e.icd10_code ? ` · ICD-10 ${e.icd10_code}` : ""}
                {e.length_of_stay_hours != null ? ` · LOS ${e.length_of_stay_hours}h` : ""}
                {e.ward ? ` · ward ${e.ward}` : ""}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
