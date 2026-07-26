import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import type { Patient, PatientStats } from "../api/types";
import { useAuth } from "../store/auth";

function greetingName(name?: string | null): string {
  if (!name) return "Doctor";
  const parts = name.trim().split(/\s+/);
  // Keep the title if present (e.g. "Dr Anjali" -> "Dr Anjali"), else first name.
  if (/^dr\.?$/i.test(parts[0]) && parts.length > 1) return `${parts[0]} ${parts[1]}`;
  return parts[0];
}

export default function Dashboard() {
  const user = useAuth((s) => s.user);
  const isTelecaller = user?.role === "telecaller";
  // Counts come from /patients/stats (a server-side COUNT). Deriving them from
  // /patients would cap every card at the endpoint's 50-row default.
  const { data: stats, isLoading: statsLoading } = useQuery({
    queryKey: ["patient-stats"],
    queryFn: async () => (await api.get<PatientStats>("/v1/patients/stats")).data,
    enabled: !isTelecaller,
  });

  const { data: patients = [], isLoading } = useQuery({
    queryKey: ["patients", "recent"],
    queryFn: async () =>
      (await api.get<Patient[]>("/v1/patients", { params: { limit: 6 } })).data,
    enabled: !isTelecaller,
  });

  if (isTelecaller) {
    return (
      <>
        <div className="topbar">
          <h1 className="h1">Good day, {greetingName(user?.name)} 👋</h1>
          <Link to="/my-calls" className="btn">📞 Today's calls</Link>
        </div>
        <div className="card">
          <p className="muted" style={{ margin: 0 }}>
            Head to <Link to="/my-calls">My Calls</Link> to see today's assigned leads, log outcomes, and get AI coaching on your calls.
          </p>
        </div>
      </>
    );
  }

  if (isLoading || statsLoading) return <BrandLoader message="Loading your dashboard…" />;

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Good day, {greetingName(user?.name)} 👋</h1>
        <Link to="/patients" className="btn">+ New patient</Link>
      </div>

      <div className="stat-grid">
        <div className="stat"><div className="n">{stats?.total ?? 0}</div><div className="l">Total patients</div></div>
        <div className="stat"><div className="n">{stats?.active ?? 0}</div><div className="l">Active</div></div>
        <div className="stat"><div className="n">{stats?.lead ?? 0}</div><div className="l">Leads</div></div>
        <div className="stat"><div className="n">{stats?.onboarded ?? 0}</div><div className="l">Onboarded</div></div>
      </div>

      <div className="card" style={{ marginTop: 24 }}>
        <div className="topbar" style={{ marginBottom: 8 }}>
          <b>Recent patients</b>
          <Link to="/patients">View all →</Link>
        </div>
        {patients.length === 0 ? (
          <div className="empty">No patients yet. Add your first one from the Patients tab.</div>
        ) : (
          <div className="table-scroll">
            <table>
              <tbody>
                {patients.slice(0, 6).map((p) => (
                  <tr key={p.id}>
                    <td><Link to={`/patients/${p.id}`}><b>{p.first_name} {p.last_name ?? ""}</b></Link></td>
                    <td className="muted">{p.patient_code}</td>
                    <td className="muted">{p.phone}</td>
                    <td><span className={`chip ${p.patient_status}`}>{p.patient_status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
