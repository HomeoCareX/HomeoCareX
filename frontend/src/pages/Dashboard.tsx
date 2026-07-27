import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import type { CaseSummary, Patient, PatientStats } from "../api/types";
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

  const isDoctor = ["main_doctor", "senior_doctor", "assistant_doctor"].includes(user?.role ?? "");
  const isReviewer = user?.role === "main_doctor" || user?.role === "senior_doctor";

  const { data: patients = [], isLoading } = useQuery({
    queryKey: ["patients", "recent"],
    queryFn: async () =>
      (await api.get<Patient[]>("/v1/patients", { params: { limit: 6 } })).data,
    enabled: !isTelecaller,
  });

  const { data: cases = [] } = useQuery({
    queryKey: ["dashboard-cases"],
    queryFn: async () => (await api.get<CaseSummary[]>("/v1/cases")).data,
    enabled: isDoctor,
  });

  const pendingReview = cases.filter((c) => c.status === "submitted");
  const returnedCases = cases.filter((c) => c.status === "returned");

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
        {isReviewer && <div className="stat"><div className="n" style={{ color: pendingReview.length ? "var(--warn)" : undefined }}>{pendingReview.length}</div><div className="l">Pending review</div></div>}
        {user?.role === "assistant_doctor" && <div className="stat"><div className="n" style={{ color: returnedCases.length ? "var(--danger)" : undefined }}>{returnedCases.length}</div><div className="l">Returned</div></div>}
      </div>

      {isReviewer && pendingReview.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="topbar" style={{ marginBottom: 8 }}>
            <b>Cases awaiting your review</b>
            <Link to="/case-queue">Review all &rarr;</Link>
          </div>
          <div className="table-scroll">
            <table>
              <tbody>
                {pendingReview.slice(0, 5).map((c) => (
                  <tr key={c.id}>
                    <td><Link to={`/cases/${c.id}`}><b>{c.case_number}</b></Link></td>
                    <td className="muted">{c.chief_complaint_summary ?? "—"}</td>
                    <td className="muted">{c.submitted_at ? new Date(c.submitted_at).toLocaleDateString() : "—"}</td>
                    <td><span className="chip submitted">Submitted</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {user?.role === "assistant_doctor" && returnedCases.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="topbar" style={{ marginBottom: 8 }}>
            <b>Returned cases &mdash; needs your attention</b>
          </div>
          <div className="table-scroll">
            <table>
              <tbody>
                {returnedCases.map((c) => (
                  <tr key={c.id}>
                    <td><Link to={`/cases/${c.id}`}><b>{c.case_number}</b></Link></td>
                    <td className="muted">{c.chief_complaint_summary ?? "—"}</td>
                    <td style={{ color: "var(--danger)" }}>{c.doctor_feedback ?? "See feedback"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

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
