import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { CASE_STATUS_LABELS, diseaseLabel, type CaseSummary, type Disease, type Patient, type StaffOption } from "../api/types";


function initials(first: string, last?: string | null) {
  return `${first[0] ?? ""}${last?.[0] ?? ""}`.toUpperCase();
}

function ageLabel(p: Patient) {
  if (p.age_years != null) return `${p.age_years} yrs`;
  if (p.dob) {
    const age = Math.floor((Date.now() - new Date(p.dob).getTime()) / 3.15576e10);
    return `${age} yrs`;
  }
  return "—";
}

export default function PatientDetail() {
  const { id } = useParams();
  const { data: p, isLoading, isError } = useQuery({
    queryKey: ["patient", id],
    queryFn: async () => (await api.get<Patient>(`/v1/patients/${id}`)).data,
  });

  const { data: cases = [] } = useQuery({
    queryKey: ["cases", id],
    queryFn: async () => (await api.get<CaseSummary[]>(`/v1/patients/${id}/cases`)).data,
    enabled: !!id,
  });

  const { data: staff = [] } = useQuery({
    queryKey: ["staff-assignable"],
    queryFn: async () => (await api.get<StaffOption[]>("/v1/staff/assignable")).data,
  });

  const { data: diseases = [] } = useQuery({
    queryKey: ["diseases"],
    queryFn: async () => (await api.get<Disease[]>("/v1/diseases")).data,
  });

  if (isLoading) return <BrandLoader message="Loading patient…" />;
  if (isError || !p) return <div className="empty">Patient not found. <Link to="/patients">Back</Link></div>;

  const assignedTelecaller = staff.find((u) => u.id === p.assigned_telecaller_id);
  const assignedDoctor = staff.find((u) => u.id === p.assigned_doctor_id);
  const complaint = diseases.find((d) => d.id === p.primary_disease_id);
  const hasClinical = !!(p.blood_group || p.allergies || p.chronic_conditions
    || p.current_medications || p.family_history);

  const field = (label: string, value: React.ReactNode) => (
    <div className="detail-field">
      <div className="detail-label">{label}</div>
      <div className="detail-value">{value || "—"}</div>
    </div>
  );

  return (
    <>
      <div className="topbar">
        <div className="patient-heading">
          <div className="avatar-lg">{initials(p.first_name, p.last_name)}</div>
          <div>
            <Link to="/patients" className="muted" style={{ fontSize: 13 }}>← Patients</Link>
            <h1 className="h1" style={{ marginTop: 2 }}>{p.first_name} {p.last_name ?? ""}</h1>
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
              <span className={`chip ${p.patient_status}`}>{p.patient_status}</span>
              <span className="muted">{p.patient_code}</span>
              <span className="muted">· {ageLabel(p)}</span>
              {p.gender && <span className="muted">· {p.gender}</span>}
            </div>
          </div>
        </div>
        <Link to={`/patients/${id}/cases/new`} className="btn">🎙️ New case</Link>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 2fr", gap: 20 }}>
        <div>
          <div className="card">
            <div className="card-title">Contact</div>
            {field("Phone", p.phone)}
            {p.alt_phone && field("Alternate phone", p.alt_phone)}
            {p.email && field("Email", p.email)}
            {field("City", p.city)}
            {p.address && field("Address", p.address)}
            {p.pincode && field("Pincode", p.pincode)}
          </div>

          {hasClinical && (
            <div className="card" style={{ marginTop: 16 }}>
              <div className="card-title">Clinical background</div>
              {p.blood_group && field("Blood group", p.blood_group)}
              {p.allergies && field("Allergies", p.allergies)}
              {p.chronic_conditions && field("Chronic conditions", p.chronic_conditions)}
              {p.current_medications && field("Current medications", p.current_medications)}
              {p.family_history && field("Family history", p.family_history)}
            </div>
          )}
          <div className="card" style={{ marginTop: 16 }}>
            <div className="card-title">Consent & records</div>
            {field("Recording consent", p.consent_recording
              ? <span className="chip active">Yes</span>
              : <span className="chip not_interested">No</span>)}
            {field("Registered", new Date(p.created_at).toLocaleDateString())}
          </div>
          <div className="card" style={{ marginTop: 16 }}>
            <div className="card-title">Classification</div>
            {field("Primary complaint", complaint ? diseaseLabel(complaint) : null)}
            {field("Patient type", p.patient_type === "online" ? "Online (Telecaller)" : "In-Clinic (Assistant Doctor)")}
            {p.patient_type === "online"
              ? field("Assigned telecaller", assignedTelecaller?.name ?? (p.assigned_telecaller_id ? "Unknown" : "Unassigned"))
              : field("Assigned doctor", assignedDoctor?.name ?? (p.assigned_doctor_id ? "Unknown" : "Unassigned"))}
            {p.referred_by && field("Referred by", p.referred_by)}
            {p.abha_id && field("ABHA ID", p.abha_id)}
          </div>
        </div>

        <div className="card">
          <div className="card-title">Case timeline</div>
          {cases.length === 0 ? (
            <div className="empty">
              No cases yet.<br />
              <span className="muted">Start a consultation recording to create the first case.</span>
            </div>
          ) : (
            <div className="case-list">
              {cases.map((c) => (
                <Link key={c.id} to={`/cases/${c.id}`} className="case-row">
                  <div>
                    <div style={{ fontWeight: 700 }}>
                      {c.chief_complaint_summary ?? "New case"}
                    </div>
                    <div className="muted" style={{ fontSize: 12 }}>
                      {new Date(c.created_at).toLocaleString()}
                      {c.case_number && ` · ${c.case_number}`}
                    </div>
                  </div>
                  <StatusChip status={c.status} />
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}

function StatusChip({ status }: { status: string }) {
  const cls = status === "ai_ready" ? "onboarded" : status === "failed" ? "not_interested" : "lead";
  return <span className={`chip ${cls}`}>{CASE_STATUS_LABELS[status] ?? status}</span>;
}
