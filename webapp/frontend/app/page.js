"use client";
import { useApi } from "../lib/api";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer,
  PieChart, Pie, Cell, Legend,
} from "recharts";

const COLORS = ["#4f8ef7", "#34c98e", "#f2b94b", "#f26d6d", "#a78bfa"];
const tooltipStyle = {
  backgroundColor: "#182339", border: "1px solid #23304a",
  borderRadius: 8, color: "#e6ecf7",
};

function Kpi({ label, value, tone }) {
  return (
    <div className="card kpi">
      <div className="label">{label}</div>
      <div className={`value ${tone || ""}`}>{value ?? "—"}</div>
    </div>
  );
}

export default function Dashboard() {
  const kpis = useApi("/api/kpis");
  const byDiag = useApi("/api/admissions/by-diagnosis");
  const byWard = useApi("/api/admissions/by-ward");
  const demo = useApi("/api/demographics");
  const los = useApi("/api/encounters/los-by-age-band");

  // aggregate ward totals for the chart
  const wardTotals = (byWard.data || []).reduce((acc, r) => {
    acc[r.ward] = (acc[r.ward] || 0) + r.admits;
    return acc;
  }, {});
  const wardData = Object.entries(wardTotals).map(([ward, admits]) => ({ ward, admits }));

  const losBands = (los.data || []).reduce((acc, r) => {
    acc[r.age_band] = acc[r.age_band] || { age_band: r.age_band, hours: 0, n: 0 };
    acc[r.age_band].hours += (r.avg_los_hours || 0) * r.encounters;
    acc[r.age_band].n += r.encounters;
    return acc;
  }, {});
  const losData = ["under 40", "40-64", "65+"]
    .filter((b) => losBands[b])
    .map((b) => ({ age_band: b, avg_los_hours: +(losBands[b].hours / losBands[b].n).toFixed(1) }));

  if (kpis.error) return <p className="err">API error: {kpis.error} — is the FastAPI backend running on :8000?</p>;

  return (
    <>
      <h1>Hospital Operations Dashboard</h1>
      <p className="sub">
        Batch FHIR records + real-time HL7 v2 ADT stream, unified in BigQuery via dbt.
      </p>

      <div className="grid kpis" style={{ marginBottom: 16 }}>
        <Kpi label="Patients" value={kpis.data?.patients} />
        <Kpi label="FHIR Encounters" value={kpis.data?.encounters} />
        <Kpi label="HL7 Admits (streamed)" value={kpis.data?.hl7_admits} tone="green" />
        <Kpi label="Avg LOS (hours)" value={kpis.data?.avg_los_hours} />
        <Kpi label="Dead-lettered msgs" value={kpis.data?.dlq_messages} tone="red" />
      </div>

      <div className="grid two">
        <div className="card">
          <h2>Live admissions by ward (HL7 stream)</h2>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={wardData}>
              <XAxis dataKey="ward" stroke="#8b98b3" />
              <YAxis stroke="#8b98b3" allowDecimals={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "#182339" }} />
              <Bar dataKey="admits" fill="#4f8ef7" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <h2>Admissions by diagnosis (ICD-10)</h2>
          <ResponsiveContainer width="100%" height={260}>
            <PieChart>
              <Pie data={byDiag.data || []} dataKey="admits" nameKey="icd10_code"
                   outerRadius={90} label={({ icd10_code }) => icd10_code}>
                {(byDiag.data || []).map((_, i) => (
                  <Cell key={i} fill={COLORS[i % COLORS.length]} />
                ))}
              </Pie>
              <Tooltip contentStyle={tooltipStyle} />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <h2>Avg length of stay by age band (FHIR encounters)</h2>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={losData}>
              <XAxis dataKey="age_band" stroke="#8b98b3" />
              <YAxis stroke="#8b98b3" />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "#182339" }} />
              <Bar dataKey="avg_los_hours" fill="#34c98e" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <h2>Patient demographics</h2>
          <table>
            <thead>
              <tr><th>Gender</th><th>Patients</th><th>Avg age</th></tr>
            </thead>
            <tbody>
              {(demo.data || []).map((r) => (
                <tr key={r.gender}>
                  <td>{r.gender}</td><td>{r.patients}</td><td>{r.avg_age}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
