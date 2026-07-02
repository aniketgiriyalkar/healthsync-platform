import "./globals.css";
import Link from "next/link";

export const metadata = {
  title: "HealthSync",
  description: "Healthcare data platform on GCP — FHIR + HL7 v2 analytics",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <nav className="nav">
          <div className="brand">Health<span>Sync</span></div>
          <Link className="link" href="/">Dashboard</Link>
          <Link className="link" href="/patients">Patients</Link>
          <Link className="link" href="/pipeline">Pipeline Health</Link>
        </nav>
        <main className="shell">{children}</main>
      </body>
    </html>
  );
}
