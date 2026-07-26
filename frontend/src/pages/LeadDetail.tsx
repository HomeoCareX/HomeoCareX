import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { diseaseLabel, type CallSummary, type Disease, type Patient, type StaffOption } from "../api/types";
import { OUTCOME_LABELS } from "../api/types";

const OUTCOMES = ["connected", "no_answer", "busy", "wrong_number", "call_later"];

export default function LeadDetail() {
  const { patientId } = useParams();
  const [params] = useSearchParams();
  const assignmentId = params.get("assignment");
  const qc = useQueryClient();

  const { data: patient, isLoading, error } = useQuery({
    queryKey: ["patient", patientId],
    queryFn: async () => (await api.get<Patient>(`/v1/patients/${patientId}`)).data,
  });
  const { data: history = [] } = useQuery({
    queryKey: ["lead-calls", patientId],
    queryFn: async () => (await api.get<CallSummary[]>(`/v1/patients/${patientId}/calls`)).data,
    enabled: !!patientId,
  });
  const { data: diseases = [] } = useQuery({
    queryKey: ["diseases"],
    queryFn: async () => (await api.get<Disease[]>("/v1/diseases")).data,
  });
  const { data: staff = [] } = useQuery({
    queryKey: ["staff-assignable"],
    queryFn: async () => (await api.get<StaffOption[]>("/v1/staff/assignable")).data,
  });

  if (isLoading) return <BrandLoader message="Loading lead…" />;
  // Without this the spinner never stops when the request fails.
  if (error || !patient)
    return (
      <div className="empty">
        {error ? apiError(error) : "Lead not found."}
        <br />
        <Link to="/my-calls">← Back to today's calls</Link>
      </div>
    );

  return (
    <>
      <div className="topbar">
        <div>
          <Link to="/my-calls" className="muted">← Today's calls</Link>
          <h1 className="h1" style={{ marginTop: 6 }}>{patient.first_name} {patient.last_name ?? ""}</h1>
          <div className="muted">
            {patient.phone} {patient.age_years && `· ${patient.age_years} yrs`} {patient.city && `· ${patient.city}`}
          </div>
        </div>
        <a href={`tel:${patient.phone}`} className="btn">📞 Call {patient.phone}</a>
      </div>

      <LeadFieldsCard patient={patient} diseases={diseases} staff={staff} onSaved={() => qc.invalidateQueries({ queryKey: ["patient", patientId] })} />

      {assignmentId && <LogCallCard assignmentId={assignmentId} patientId={patientId!}
        onLogged={() => qc.invalidateQueries({ queryKey: ["lead-calls", patientId] })} />}

      <div className="card" style={{ marginTop: 16 }}>
        <div className="card-title">Call history</div>
        {history.length === 0 ? (
          <div className="empty">No calls logged yet.</div>
        ) : (
          <div className="case-list">
            {history.map((c) => (
              <Link key={c.id} to={`/calls/${c.id}`} className="case-row">
                <div>
                  <div style={{ fontWeight: 700 }}>{OUTCOME_LABELS[c.outcome] ?? c.outcome}</div>
                  <div className="muted" style={{ fontSize: 12 }}>{new Date(c.created_at).toLocaleString()}</div>
                </div>
                <span className={`chip ${c.onboarding_decision === "yes" ? "onboarded" : "lead"}`}>
                  {c.processing_status === "done" ? "Coaching ready" : c.processing_status === "failed" ? "Analysis failed" : c.processing_status}
                </span>
              </Link>
            ))}
          </div>
        )}
      </div>
    </>
  );
}

function LeadFieldsCard({ patient, diseases, staff, onSaved }: { patient: Patient; diseases: Disease[]; staff: StaffOption[]; onSaved: () => void }) {
  const [address, setAddress] = useState(patient.address ?? "");
  const [diseaseId, setDiseaseId] = useState(patient.primary_disease_id ?? "");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);

  const save = useMutation({
    mutationFn: async () => (await api.patch(`/v1/leads/${patient.id}`, {
      address, primary_disease_id: diseaseId || null,
    })).data,
    onSuccess: () => { onSaved(); setOk(true); setErr(""); setTimeout(() => setOk(false), 2000); },
    onError: (e) => setErr(apiError(e)),
  });

  const assignedTelecaller = staff.find((u) => u.id === patient.assigned_telecaller_id);

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-title">Lead details</div>
      <div className="row">
        <div>
          <label>Address</label>
          <input className="input" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Fill in if missing" />
        </div>
        <div>
          <label>Complaint / disease</label>
          <select className="input" value={diseaseId} onChange={(e) => setDiseaseId(e.target.value)}>
            <option value="">— select —</option>
            {diseases.map((d) => <option key={d.id} value={d.id}>{diseaseLabel(d)}</option>)}
          </select>
        </div>
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <div>
          <label>Patient type</label>
          <div className="input" style={{ backgroundColor: "#f9f9f9", border: "1px solid #ddd", minHeight: "38px", display: "flex", alignItems: "center" }}>
            {patient.patient_type === "online" ? "Online (Telecaller)" : "In-Clinic (Assistant Doctor)"}
          </div>
        </div>
        {patient.patient_type === "online" && (
          <div>
            <label>Assigned telecaller</label>
            <div className="input" style={{ backgroundColor: "#f9f9f9", border: "1px solid #ddd", minHeight: "38px", display: "flex", alignItems: "center" }}>
              {assignedTelecaller ? assignedTelecaller.name : (patient.assigned_telecaller_id || "Unassigned")}
            </div>
          </div>
        )}
      </div>
      {err && <div className="error">{err}</div>}
      {ok && <div className="saved-toast">✓ Saved</div>}
      <button className="btn secondary" style={{ marginTop: 12 }} disabled={save.isPending} onClick={() => save.mutate()}>
        {save.isPending ? "Saving…" : "Save"}
      </button>
    </div>
  );
}

function LogCallCard({ assignmentId, onLogged }: { assignmentId: string; patientId: string; onLogged: () => void }) {
  const [outcome, setOutcome] = useState("connected");
  const [onboarding, setOnboarding] = useState("");
  const [note, setNote] = useState("");
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [err, setErr] = useState("");
  const [loggedCallId, setLoggedCallId] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploadMsg, setUploadMsg] = useState("");

  const logCall = useMutation({
    mutationFn: async () => (await api.post("/v1/calls", {
      assignment_id: assignmentId, outcome,
      onboarding_decision: outcome === "connected" ? onboarding : undefined,
      decision_note: note || undefined,
      reschedule_date: rescheduleDate || undefined,
    })).data,
    onSuccess: (data) => { setLoggedCallId(data.id); setErr(""); onLogged(); },
    onError: (e) => setErr(apiError(e)),
  });

  const uploadRecording = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return (await api.post(`/v1/calls/${loggedCallId}/recording`, form, {
        headers: { "Content-Type": "multipart/form-data" },
      })).data;
    },
    onSuccess: () => setUploadMsg("Uploaded — AI coaching will be ready shortly."),
    onError: (e) => setErr(apiError(e)),
  });

  function onFileChosen(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (f) uploadRecording.mutate(f);
  }

  if (loggedCallId) {
    return (
      <div className="card" style={{ marginTop: 16 }}>
        <div className="card-title">Call logged ✓</div>
        <p className="muted" style={{ marginTop: 0 }}>
          Upload the recording (from your phone's call recorder) to get AI coaching on this call.
        </p>
        <label className="btn secondary" style={{ cursor: "pointer", display: "inline-flex" }}>
          ⬆️ Upload recording
          <input ref={fileRef} type="file" accept="audio/*" hidden onChange={onFileChosen} />
        </label>
        {uploadRecording.isPending && <span className="muted" style={{ marginLeft: 10 }}>Uploading…</span>}
        {uploadMsg && <div className="saved-toast">{uploadMsg} <Link to={`/calls/${loggedCallId}`}>View</Link></div>}
        {err && <div className="error">{err}</div>}
      </div>
    );
  }

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-title">Log this call</div>
      <label>Outcome</label>
      <select className="input" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
        {OUTCOMES.map((o) => <option key={o} value={o}>{OUTCOME_LABELS[o]}</option>)}
      </select>

      {outcome === "connected" && (
        <>
          <label>Will they take consultation? (as per your experience)</label>
          <select className="input" value={onboarding} onChange={(e) => setOnboarding(e.target.value)}>
            <option value="">— select —</option>
            <option value="yes">Yes — onboarded</option>
            <option value="no">No</option>
            <option value="follow_up">Follow up later</option>
          </select>
        </>
      )}

      {(outcome === "call_later" || onboarding === "follow_up") && (
        <>
          <label>Reschedule date</label>
          <input className="input" type="date" value={rescheduleDate} onChange={(e) => setRescheduleDate(e.target.value)} />
        </>
      )}

      <label>Note</label>
      <textarea className="input" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Anything worth remembering for next call…" />

      {err && <div className="error">{err}</div>}
      <button
        className="btn" style={{ marginTop: 12 }}
        disabled={logCall.isPending || (outcome === "connected" && !onboarding)}
        onClick={() => logCall.mutate()}
      >
        {logCall.isPending ? "Saving…" : "Save call outcome"}
      </button>
    </div>
  );
}
