import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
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

      {/* Always available: a call that already happened must be loggable even
          when the telecaller did not arrive here from a built call list. */}
      <LogCallCard assignmentId={assignmentId} patientId={patientId!}
        onLogged={() => {
          qc.invalidateQueries({ queryKey: ["lead-calls", patientId] });
          qc.invalidateQueries({ queryKey: ["my-schedule"] });
        }} />

      <div className="card" style={{ marginTop: 16 }}>
        <div className="card-title">Call history</div>
        {history.length === 0 ? (
          <div className="empty">No calls logged yet.</div>
        ) : (
          <div className="case-list">
            {history.map((c) => (
              <CallHistoryRow key={c.id} c={c}
                onUploaded={() => qc.invalidateQueries({ queryKey: ["lead-calls", patientId] })} />
            ))}
          </div>
        )}
      </div>
    </>
  );
}

const PROCESSING_LABEL: Record<string, string> = {
  done: "Coaching ready", failed: "Analysis failed", pending: "Queued",
  transcribing: "Transcribing…", analyzing: "Analysing…",
};

/** A logged call, with an inline upload when its recording is still missing. */
function CallHistoryRow({ c, onUploaded }: { c: CallSummary; onUploaded: () => void }) {
  const [err, setErr] = useState("");

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return (await api.post(`/v1/calls/${c.id}/recording`, form, {
        headers: { "Content-Type": "multipart/form-data" },
      })).data;
    },
    onSuccess: () => { setErr(""); onUploaded(); },
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <div className="case-row" style={{ display: "block" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
        <Link to={`/calls/${c.id}`} style={{ flex: 1 }}>
          <div style={{ fontWeight: 700 }}>{OUTCOME_LABELS[c.outcome] ?? c.outcome}</div>
          <div className="muted" style={{ fontSize: 12 }}>
            {new Date(c.called_at).toLocaleString()}
            {c.has_recording && " · 🎧 recording"}
          </div>
        </Link>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {c.has_recording ? (
            <span className={`chip ${c.processing_status === "failed" ? "not_interested" : c.onboarding_decision === "yes" ? "onboarded" : "lead"}`}>
              {PROCESSING_LABEL[c.processing_status] ?? c.processing_status}
            </span>
          ) : (
            <label className="btn secondary" style={{ cursor: "pointer", padding: "6px 12px", fontSize: 13 }}>
              {upload.isPending ? "Uploading…" : "⬆️ Add recording"}
              <input type="file" accept="audio/*" hidden disabled={upload.isPending}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); }} />
            </label>
          )}
        </div>
      </div>
      {err && <div className="error" style={{ marginTop: 8 }}>{err}</div>}
    </div>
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

/** `datetime-local` wants "YYYY-MM-DDTHH:mm" in local time, not an ISO UTC string. */
function localDateTimeValue(d = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function LogCallCard({
  assignmentId, patientId, onLogged,
}: { assignmentId: string | null; patientId: string; onLogged: () => void }) {
  const [outcome, setOutcome] = useState("connected");
  const [onboarding, setOnboarding] = useState("");
  const [note, setNote] = useState("");
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [calledAt, setCalledAt] = useState(localDateTimeValue());
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState("");
  const [loggedCallId, setLoggedCallId] = useState<string | null>(null);
  const [uploadMsg, setUploadMsg] = useState("");

  const uploadTo = async (callId: string, f: File) => {
    const form = new FormData();
    form.append("file", f);
    return (await api.post(`/v1/calls/${callId}/recording`, form, {
      headers: { "Content-Type": "multipart/form-data" },
    })).data;
  };

  const logCall = useMutation({
    mutationFn: async () => {
      const { data } = await api.post("/v1/calls", {
        // Falls back to the patient when there is no list entry — the API opens
        // an assignment for the call's own date.
        ...(assignmentId ? { assignment_id: assignmentId } : { patient_id: patientId }),
        outcome,
        onboarding_decision: outcome === "connected" ? onboarding : undefined,
        decision_note: note || undefined,
        reschedule_date: rescheduleDate || undefined,
        called_at: calledAt || undefined,
      });
      // Attach in the same action when a file was picked, so one click does both.
      if (file) await uploadTo(data.id, file);
      return data;
    },
    onSuccess: (data) => {
      setLoggedCallId(data.id);
      setErr("");
      setUploadMsg(file ? "Recording uploaded — AI coaching will be ready shortly." : "");
      onLogged();
    },
    onError: (e) => setErr(apiError(e)),
  });

  const uploadLater = useMutation({
    mutationFn: async (f: File) => uploadTo(loggedCallId!, f),
    onSuccess: () => { setUploadMsg("Recording uploaded — AI coaching will be ready shortly."); onLogged(); },
    onError: (e) => setErr(apiError(e)),
  });

  if (loggedCallId) {
    return (
      <div className="card" style={{ marginTop: 16 }}>
        <div className="card-title">Call logged ✓</div>
        {uploadMsg ? (
          <div className="saved-toast">{uploadMsg} <Link to={`/calls/${loggedCallId}`}>View coaching</Link></div>
        ) : (
          <>
            <p className="muted" style={{ marginTop: 0 }}>
              Upload the recording from your phone's call recorder to get AI coaching on this call.
            </p>
            <label className="btn secondary" style={{ cursor: "pointer", display: "inline-flex" }}>
              {uploadLater.isPending ? "Uploading…" : "⬆️ Upload recording"}
              <input type="file" accept="audio/*" hidden disabled={uploadLater.isPending}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadLater.mutate(f); }} />
            </label>
          </>
        )}
        {err && <div className="error">{err}</div>}
        <div style={{ marginTop: 12 }}>
          <button className="btn secondary" onClick={() => {
            setLoggedCallId(null); setFile(null); setUploadMsg(""); setNote("");
            setCalledAt(localDateTimeValue());
          }}>
            Log another call
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-title">Log a call</div>
      {!assignmentId && (
        <p className="muted" style={{ marginTop: 0, fontSize: 13 }}>
          Not from today's list — this will be filed against the date you set below.
        </p>
      )}

      <div className="row">
        <div>
          <label>When did the call happen?</label>
          <input
            className="input" type="datetime-local" value={calledAt}
            max={localDateTimeValue()}
            onChange={(e) => setCalledAt(e.target.value)}
          />
          <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
            Back-date a call you are logging late. A future time is not accepted.
          </div>
        </div>
        <div>
          <label>Outcome</label>
          <select className="input" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            {OUTCOMES.map((o) => <option key={o} value={o}>{OUTCOME_LABELS[o]}</option>)}
          </select>
        </div>
      </div>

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

      <label>Call recording (optional)</label>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <label className="btn secondary" style={{ cursor: "pointer", display: "inline-flex" }}>
          🎧 Choose audio file
          <input type="file" accept="audio/*" hidden
            onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        {file
          ? <span className="muted" style={{ fontSize: 13 }}>
              {file.name} ({(file.size / (1024 * 1024)).toFixed(1)} MB)
            </span>
          : <span className="muted" style={{ fontSize: 13 }}>m4a, mp3, wav… up to 50 MB</span>}
        {file && <button className="btn secondary" style={{ padding: "4px 10px" }} onClick={() => setFile(null)}>✕</button>}
      </div>

      {err && <div className="error">{err}</div>}
      <button
        className="btn" style={{ marginTop: 12 }}
        disabled={logCall.isPending || (outcome === "connected" && !onboarding)}
        onClick={() => logCall.mutate()}
      >
        {logCall.isPending
          ? (file ? "Saving & uploading…" : "Saving…")
          : (file ? "Save call + upload recording" : "Save call outcome")}
      </button>
    </div>
  );
}
