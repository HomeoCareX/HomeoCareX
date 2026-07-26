import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import type { Patient } from "../api/types";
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
  const { data: patients = [], isLoading } = useQuery({
    queryKey: ["patients"],
    queryFn: async () => (await api.get<Patient[]>("/v1/patients")).data,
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

  if (isLoading) return <BrandLoader message="Loading your dashboard…" />;

  const leads = patients.filter((p) => p.patient_status === "lead").length;
  const active = patients.filter((p) => p.patient_status === "active").length;
  const onboarded = patients.filter((p) => p.patient_status === "onboarded").length;

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Good day, {greetingName(user?.name)} 👋</h1>
        <Link to="/patients" className="btn">+ New patient</Link>
      </div>

      <div className="stat-grid">
        <div className="stat"><div className="n">{patients.length}</div><div className="l">Total patients</div></div>
        <div className="stat"><div className="n">{active}</div><div className="l">Active</div></div>
        <div className="stat"><div className="n">{leads}</div><div className="l">Leads</div></div>
        <div className="stat"><div className="n">{onboarded}</div><div className="l">Onboarded</div></div>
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
