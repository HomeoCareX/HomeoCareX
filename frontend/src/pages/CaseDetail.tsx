import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import {
  CASE_STATUS_LABELS, DOSE_FORMS, FREQUENCIES, POTENCIES,
  type CaseDetail as CaseDetailT, type Patient, type PrescriptionItem, type Remedy,
} from "../api/types";
import { useAuth } from "../store/auth";

const ACTIVE_STATUSES = new Set(["draft", "processing"]);
const ASSESSABLE_STATUSES = new Set(["ai_ready", "in_assessment", "returned"]);
const ASSESSOR_ROLES = new Set(["main_doctor", "senior_doctor", "assistant_doctor"]);
const REVIEWER_ROLES = new Set(["main_doctor", "senior_doctor"]);

export default function CaseDetail() {
  const { id } = useParams();
  const qc = useQueryClient();
  const nav = useNavigate();
  const user = useAuth((s) => s.user);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);

  const { data: kase, isLoading } = useQuery({
    queryKey: ["case", id],
    queryFn: async () => (await api.get<CaseDetailT>(`/v1/cases/${id}`)).data,
    refetchInterval: (q) => (q.state.data && ACTIVE_STATUSES.has(q.state.data.status) ? 2000 : false),
  });

  const { data: patient } = useQuery({
    queryKey: ["patient", kase?.patient_id],
    queryFn: async () => (await api.get<Patient>(`/v1/patients/${kase!.patient_id}`)).data,
    enabled: !!kase?.patient_id,
  });

  const retry = useMutation({
    mutationFn: async () => api.post(`/v1/cases/${id}/reprocess`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["case", id] }),
  });

  useEffect(() => {
    let revoke: string | null = null;
    const media = kase?.media?.[kase.media.length - 1];
    if (media) {
      api.get(`/v1/cases/${id}/media/${media.id}/file`, { responseType: "blob" }).then((r) => {
        const url = URL.createObjectURL(r.data);
        revoke = url;
        setAudioUrl(url);
      }).catch(() => {});
    }
    return () => { if (revoke) URL.revokeObjectURL(revoke); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kase?.media?.[0]?.id]);

  if (isLoading) return <BrandLoader message="Loading case…" />;
  if (!kase) return <div className="empty">Case not found.</div>;

  const canAssess = !!user && ASSESSOR_ROLES.has(user.role);
  const canReview = !!user && REVIEWER_ROLES.has(user.role);
  const isEditable = canAssess && ASSESSABLE_STATUSES.has(kase.status);

  return (
    <>
      <div className="topbar">
        <div>
          <Link to={`/patients/${kase.patient_id}`} className="muted">
            ← {patient ? `${patient.first_name} ${patient.last_name ?? ""}` : "Patient"}
          </Link>
          <h1 className="h1" style={{ marginTop: 6 }}>
            Case {kase.case_number ?? "(draft)"}
          </h1>
          <StatusChip status={kase.status} />
          {kase.ai_mock_mode && (
            <span className="chip mock" title="Set GROQ_API_KEY in backend/.env to use real AI">
              mock AI
            </span>
          )}
        </div>
      </div>

      {kase.status === "finalized" && (
        <div className="card banner-ok">
          <b>✓ Case finalized</b>
          <div className="muted">Case number {kase.case_number}. This record is now read-only.</div>
        </div>
      )}

      {kase.doctor_feedback && kase.status !== "finalized" && (
        <div className="card banner-warn">
          <b>Feedback from reviewer</b>
          <p style={{ margin: "6px 0 0" }}>{kase.doctor_feedback}</p>
        </div>
      )}

      {kase.status === "processing" && (
        <div className="card">
          <BrandLoader compact message="Transcribing & analyzing with AI…"
            sub="This usually takes under a minute. This page updates automatically." />
        </div>
      )}

      {kase.status === "failed" && (
        <div className="card" style={{ borderColor: "var(--danger)" }}>
          <b style={{ color: "var(--danger)" }}>Processing failed</b>
          <p className="muted">{kase.error_message ?? "Unknown error."}</p>
          <button className="btn" onClick={() => retry.mutate()} disabled={retry.isPending}>
            {retry.isPending ? "Retrying…" : "Retry analysis"}
          </button>
        </div>
      )}

      {audioUrl && (
        <div className="card" style={{ marginTop: 16 }}>
          <b>Recording</b>
          <audio controls src={audioUrl} style={{ width: "100%", marginTop: 10 }} />
        </div>
      )}

      {kase.transcript && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="topbar" style={{ marginBottom: 8 }}>
            <b>Transcript</b>
            <span className="muted" style={{ fontSize: 12 }}>{kase.transcript.ai_model}</span>
          </div>
          {kase.transcript.segments && kase.transcript.segments.length > 0 ? (
            <div className="transcript-segments">
              {kase.transcript.segments.map((s, i) => (
                <div key={i} className="segment">
                  <span className="speaker">{s.speaker || "—"}</span>
                  <span className="text">{s.text}</span>
                </div>
              ))}
            </div>
          ) : (
            <pre className="transcript-raw">{kase.transcript.content}</pre>
          )}
        </div>
      )}

      {kase.analysis && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="topbar" style={{ marginBottom: 8 }}>
            <b>Clinical analysis</b>
            <span className="muted" style={{ fontSize: 12 }}>{kase.analysis.ai_model}</span>
          </div>
          <MarkdownBlock text={kase.analysis.clinical_analysis} />

          <h4>Remedy suggestions</h4>
          <MarkdownBlock text={kase.analysis.remedy_suggestions} />

          {kase.analysis.rubrics && kase.analysis.rubrics.length > 0 && (
            <>
              <h4>Rubrics</h4>
              <table>
                <tbody>
                  {kase.analysis.rubrics.map((r, i) => (
                    <tr key={i}><td><b>{r.rubric}</b></td><td className="muted">{r.meaning}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
          {kase.analysis.miasm && (
            <p><b>Miasm:</b> <span className="chip active">{kase.analysis.miasm}</span></p>
          )}
        </div>
      )}

      {(kase.analysis || kase.prescription) && (isEditable ? (
        <AssessmentEditor caseId={id!} kase={kase} />
      ) : kase.prescription ? (
        <PrescriptionView kase={kase} />
      ) : null)}

      {canReview && kase.status === "submitted" && (
        <ReviewActions caseId={id!} onDone={() => nav(`/cases/${id}`)} />
      )}
    </>
  );
}

function StatusChip({ status }: { status: string }) {
  const cls = status === "finalized" ? "onboarded"
    : status === "failed" || status === "returned" ? "not_interested"
    : status === "submitted" ? "active" : "lead";
  return <span className={`chip ${cls}`}>{CASE_STATUS_LABELS[status] ?? status}</span>;
}

function emptyItem(): PrescriptionItem {
  return { remedy_name: "", potency: "30C", dose_form: "pills", quantity: "", frequency: "BD", duration: "", instructions: "" };
}

function AssessmentEditor({ caseId, kase }: { caseId: string; kase: CaseDetailT }) {
  const qc = useQueryClient();
  const [comment, setComment] = useState(kase.assistant_comment ?? "");
  const [advice, setAdvice] = useState(kase.prescription?.general_advice ?? "");
  const [items, setItems] = useState<PrescriptionItem[]>(
    kase.prescription?.items?.length ? kase.prescription.items : [emptyItem()]
  );
  const [savedMsg, setSavedMsg] = useState(false);
  const [err, setErr] = useState("");

  function updateItem(i: number, patch: Partial<PrescriptionItem>) {
    setItems((prev) => prev.map((it, idx) => (idx === i ? { ...it, ...patch } : it)));
  }
  function addItem() { setItems((prev) => [...prev, emptyItem()]); }
  function removeItem(i: number) { setItems((prev) => prev.filter((_, idx) => idx !== i)); }

  const save = useMutation({
    mutationFn: async () => (await api.put(`/v1/cases/${caseId}/assessment`, {
      assistant_comment: comment,
      general_advice: advice,
      items: items.filter((it) => it.remedy_name.trim()),
    })).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["case", caseId] });
      setSavedMsg(true); setErr("");
      setTimeout(() => setSavedMsg(false), 2000);
    },
    onError: (e) => setErr(apiError(e)),
  });

  const submit = useMutation({
    mutationFn: async () => (await api.post(`/v1/cases/${caseId}/submit`)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["case", caseId] }),
    onError: (e) => setErr(apiError(e)),
  });

  const canSubmit = kase.status === "in_assessment" || kase.status === "returned";

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-title">Assessment & prescription</div>
      <label>Assessment comment</label>
      <textarea className="input" rows={3} value={comment} onChange={(e) => setComment(e.target.value)}
        placeholder="Your clinical impression and reasoning…" />

      <label>Prescription</label>
      <div className="rx-table">
        <div className="rx-row rx-head">
          <span>Remedy</span><span>Potency</span><span>Form</span><span>Qty</span><span>Freq.</span><span>Duration</span><span></span>
        </div>
        {items.map((it, i) => (
          <div className="rx-row" key={i}>
            <RemedyAutocomplete value={it.remedy_name} onChange={(name) => updateItem(i, { remedy_name: name })} />
            <select className="input" value={it.potency ?? ""} onChange={(e) => updateItem(i, { potency: e.target.value })}>
              {POTENCIES.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
            <select className="input" value={it.dose_form ?? ""} onChange={(e) => updateItem(i, { dose_form: e.target.value })}>
              {DOSE_FORMS.map((d) => <option key={d} value={d}>{d.replace("_", " ")}</option>)}
            </select>
            <input className="input" value={it.quantity ?? ""} onChange={(e) => updateItem(i, { quantity: e.target.value })} placeholder="4 pills" />
            <select className="input" value={it.frequency ?? ""} onChange={(e) => updateItem(i, { frequency: e.target.value })}>
              {FREQUENCIES.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
            <input className="input" value={it.duration ?? ""} onChange={(e) => updateItem(i, { duration: e.target.value })} placeholder="7 days" />
            <button type="button" className="rx-remove" onClick={() => removeItem(i)} title="Remove">✕</button>
          </div>
        ))}
      </div>
      <button type="button" className="btn secondary" style={{ marginTop: 10 }} onClick={addItem}>+ Add remedy</button>

      <label>General advice</label>
      <textarea className="input" rows={2} value={advice} onChange={(e) => setAdvice(e.target.value)}
        placeholder="Diet, lifestyle notes…" />

      {err && <div className="error">{err}</div>}
      {savedMsg && <div className="saved-toast">✓ Saved</div>}
      <div className="row" style={{ marginTop: 16 }}>
        <button className="btn secondary" disabled={save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? "Saving…" : "Save draft"}
        </button>
        <button
          className="btn"
          disabled={!canSubmit || submit.isPending}
          title={!canSubmit ? "Save the assessment first" : undefined}
          onClick={() => submit.mutate()}
        >
          {submit.isPending ? "Submitting…" : "Submit for review"}
        </button>
      </div>
    </div>
  );
}

function PrescriptionView({ kase }: { kase: CaseDetailT }) {
  const p = kase.prescription!;
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="topbar" style={{ marginBottom: 8 }}>
        <b>Assessment & prescription</b>
        <span className={`chip ${p.status === "approved" ? "onboarded" : "lead"}`}>{p.status}</span>
      </div>
      {kase.assistant_comment && <p>{kase.assistant_comment}</p>}
      <table>
        <thead><tr><th>Remedy</th><th>Potency</th><th>Form</th><th>Qty</th><th>Freq.</th><th>Duration</th></tr></thead>
        <tbody>
          {p.items.map((it, i) => (
            <tr key={i}>
              <td><b>{it.remedy_name}</b></td><td>{it.potency}</td><td>{it.dose_form}</td>
              <td>{it.quantity}</td><td>{it.frequency}</td><td>{it.duration}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {p.general_advice && <p className="muted" style={{ marginTop: 12 }}>{p.general_advice}</p>}
    </div>
  );
}

function ReviewActions({ caseId, onDone }: { caseId: string; onDone: () => void }) {
  const qc = useQueryClient();
  const [showReturn, setShowReturn] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [err, setErr] = useState("");

  const approve = useMutation({
    mutationFn: async () => (await api.post(`/v1/cases/${caseId}/approve`)).data,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["case", caseId] }); onDone(); },
    onError: (e) => setErr(apiError(e)),
  });
  const doReturn = useMutation({
    mutationFn: async () => (await api.post(`/v1/cases/${caseId}/return`, { feedback })).data,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["case", caseId] }); onDone(); },
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-title">Review this case</div>
      {err && <div className="error">{err}</div>}
      {!showReturn ? (
        <div className="row">
          <button className="btn secondary" onClick={() => setShowReturn(true)}>Return with feedback</button>
          <button className="btn" disabled={approve.isPending} onClick={() => approve.mutate()}>
            {approve.isPending ? "Approving…" : "✓ Approve & finalize"}
          </button>
        </div>
      ) : (
        <>
          <label>What needs to change?</label>
          <textarea className="input" rows={3} value={feedback} onChange={(e) => setFeedback(e.target.value)} autoFocus />
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn secondary" onClick={() => setShowReturn(false)}>Cancel</button>
            <button className="btn danger" disabled={!feedback.trim() || doReturn.isPending} onClick={() => doReturn.mutate()}>
              {doReturn.isPending ? "Returning…" : "Return to assistant"}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function RemedyAutocomplete({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [q, setQ] = useState(value);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { data: suggestions = [] } = useQuery({
    queryKey: ["remedies", q],
    queryFn: async () => (await api.get<Remedy[]>(`/v1/remedies?q=${encodeURIComponent(q)}`)).data,
    enabled: q.length >= 2 && open,
    staleTime: 30_000,
  });

  useEffect(() => { setQ(value); }, [value]);
  useEffect(() => {
    const handler = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <input className="input" value={q} placeholder="e.g. Gelsemium"
        onChange={(e) => { setQ(e.target.value); onChange(e.target.value); setOpen(true); }}
        onFocus={() => q.length >= 2 && setOpen(true)} />
      {open && suggestions.length > 0 && (
        <div style={{
          position: "absolute", top: "100%", left: 0, right: 0, zIndex: 10,
          background: "var(--card-bg, #fff)", border: "1px solid var(--line)", borderRadius: 6,
          maxHeight: 180, overflowY: "auto", boxShadow: "0 4px 12px rgba(0,0,0,.12)",
        }}>
          {suggestions.map((r) => (
            <div key={r.id} style={{ padding: "6px 10px", cursor: "pointer" }}
              onMouseDown={() => { onChange(r.name); setQ(r.name); setOpen(false); }}>
              <b>{r.name}</b> {r.abbreviation && <span className="muted">({r.abbreviation})</span>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function MarkdownBlock({ text }: { text?: string | null }) {
  if (!text) return <p className="muted">—</p>;
  const lines = text.split("\n");
  return (
    <div>
      {lines.map((line, i) => {
        const trimmed = line.trim();
        if (!trimmed) return null;
        const heading = trimmed.match(/^(#{1,4})\s+(.*)/);
        if (heading) {
          const level = heading[1].length;
          return <div key={i} className={`md-heading md-h${level}`}>{inlineBold(heading[2])}</div>;
        }
        if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
          return <div key={i} className="md-bullet">• {inlineBold(trimmed.slice(2))}</div>;
        }
        return <p key={i} style={{ margin: "6px 0" }}>{inlineBold(trimmed)}</p>;
      })}
    </div>
  );
}

function inlineBold(s: string) {
  const parts = s.split(/\*\*(.+?)\*\*/g);
  return parts.map((p, i) => (i % 2 === 1 ? <b key={i}>{p}</b> : <span key={i}>{p}</span>));
}
