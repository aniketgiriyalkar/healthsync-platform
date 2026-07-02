"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApi } from "../../lib/api";

export default function Patients() {
  const [search, setSearch] = useState("");
  const router = useRouter();
  const { data, error, loading } = useApi(
    `/api/patients${search ? `?search=${encodeURIComponent(search)}` : ""}`
  );

  return (
    <>
      <h1>Patient Explorer</h1>
      <p className="sub">One row per patient from <code>analytics.dim_patients</code> — click through for the unified clinical timeline.</p>

      <input
        className="search"
        placeholder="Search by name…"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />

      {error && <p className="err">API error: {error}</p>}
      {loading && <p className="loading">Loading patients…</p>}

      {data && (
        <div className="card">
          <table>
            <thead>
              <tr>
                <th>Name</th><th>Gender</th><th>Age</th>
                <th>City</th><th>State</th><th>Encounters</th>
              </tr>
            </thead>
            <tbody>
              {data.map((p) => (
                <tr key={p.patient_id} className="click"
                    onClick={() => router.push(`/patients/${p.patient_id}`)}>
                  <td>{p.full_name}</td>
                  <td>{p.gender}</td>
                  <td>{p.age_years}</td>
                  <td>{p.city}</td>
                  <td>{p.state}</td>
                  <td>{p.total_encounters}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
