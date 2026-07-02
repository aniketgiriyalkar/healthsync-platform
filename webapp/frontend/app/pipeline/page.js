"use client";
import { useApi } from "../../lib/api";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer,
} from "recharts";

const tooltipStyle = {
  backgroundColor: "#182339", border: "1px solid #23304a",
  borderRadius: 8, color: "#e6ecf7",
};

export default function Pipeline() {
  const dlq = useApi("/api/pipeline/dlq");
  const stats = useApi("/api/pipeline/ingestion-stats");
  const tables = useApi("/api/pipeline/tables");

  return (
    <>
      <h1>Pipeline Health</h1>
      <p className="sub">
        Streaming ingestion stats and the dead-letter queue — in healthcare,
        failed messages are preserved and inspectable, never dropped.
      </p>

      <div className="grid two" style={{ marginBottom: 16 }}>
        <div className="card">
          <h2>Events ingested per minute (Beam windows landing)</h2>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={stats.data || []}>
              <XAxis dataKey="minute" stroke="#8b98b3"
                     tickFormatter={(v) => v?.slice(11)} />
              <YAxis stroke="#8b98b3" allowDecimals={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "#182339" }} />
              <Bar dataKey="events" fill="#4f8ef7" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <h2>Raw layer inventory</h2>
          <div style={{ maxHeight: 240, overflowY: "auto" }}>
            <table>
              <thead>
                <tr><th>Table</th><th>Rows</th><th>KB</th></tr>
              </thead>
              <tbody>
                {(tables.data || []).map((t) => (
                  <tr key={t.table_id}>
                    <td>{t.table_id}</td><td>{t.row_count}</td><td>{t.size_kb}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="card">
        <h2>Dead-letter queue — failed HL7 messages with parse errors</h2>
        {dlq.error && <p className="err">API error: {dlq.error}</p>}
        <table>
          <thead>
            <tr><th style={{ width: "45%" }}>Raw message</th><th>Error</th><th>Failed at</th></tr>
          </thead>
          <tbody>
            {(dlq.data || []).map((m, i) => (
              <tr key={i}>
                <td className="mono">{m.raw_message?.slice(0, 140)}{m.raw_message?.length > 140 ? "…" : ""}</td>
                <td className="err">{m.error}</td>
                <td className="mono">{m.failed_at?.replace("T", " ").slice(0, 19)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
