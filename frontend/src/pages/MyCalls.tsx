import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import {
  diseaseLabel, type CallAssignment, type Disease, type Patient, type ScheduleDay,
} from "../api/types";

const STATUS_CHIP: Record<string, string> = {
  pending: "lead", done: "onboarded", rescheduled: "active", cancelled: "not_interested",
};

function isoDay(offset = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toISOString().slice(0, 10);
}

/** "Today" / "Tomorrow" / "Mon 4 Aug" — a bare ISO date reads as noise in a list. */
function dayLabel(iso: string): string {
  if (iso === isoDay(0)) return "Today";
  if (iso === isoDay(1)) return "Tomorrow";
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, {
    weekday: "short", day: "numeric", month: "short",
  });
}

export default function MyCalls() {
  const qc = useQueryClient();
  const [day, setDay] = useState(isoDay(0));
  const [showAdd, setShowAdd] = useState(false);

  const { data: calls = [], isLoading } = useQuery({
    queryKey: ["my-calls", day],
    queryFn: async () =>
      (await api.get<CallAssignment[]>("/v1/my/calls", { params: { call_date: day } })).data,
  });

  // The forward view: without it a list built for tomorrow is invisible today.
  const { data: schedule = [] } = useQuery({
    queryKey: ["my-schedule"],
    queryFn: async () => (await api.get<ScheduleDay[]>("/v1/my/schedule")).data,
  });

  const pending = calls.filter((c) => c.status === "pending");
  const done = calls.filter((c) => c.status !== "pending");
  const upcoming = schedule.filter((s) => s.call_date > isoDay(0));

  function refresh() {
    qc.invalidateQueries({ queryKey: ["my-calls"] });
    qc.invalidateQueries({ queryKey: ["my-schedule"] });
  }

  return (
    <>
      <div className="topbar">
        <h1 className="h1">My calls</h1>
        <button className="btn" onClick={() => setShowAdd(true)}>+ Add to my queue</button>
      </div>

      <div className="card">
        <div className="row" style={{ alignItems: "flex-end" }}>
          <div>
            <label>Showing</label>
            <input className="input" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
          </div>
          <div style={{ display: "flex", gap: 8, flex: "0 0 auto" }}>
            <button className={`btn ${day === isoDay(0) ? "" : "secondary"}`} onClick={() => setDay(isoDay(0))}>
              Today
            </button>
            <button className={`btn ${day === isoDay(1) ? "" : "secondary"}`} onClick={() => setDay(isoDay(1))}>
              Tomorrow
            </button>
          </div>
        </div>
      </div>

      {upcoming.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="card-title">Upcoming schedule</div>
          <div className="case-list">
            {upcoming.map((s) => (
              <button
                key={s.call_date}
                className="case-row"
                style={{ width: "100%", textAlign: "left", cursor: "pointer" }}
                onClick={() => setDay(s.call_date)}
              >
                <div>
                  <div style={{ fontWeight: 700 }}>{dayLabel(s.call_date)}</div>
                  <div className="muted" style={{ fontSize: 12 }}>
                    {s.total} call{s.total === 1 ? "" : "s"} assigned
                  </div>
                </div>
                <span className={`chip ${s.pending ? "lead" : "onboarded"}`}>
                  {s.pending ? `${s.pending} pending` : "all logged"}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      <div style={{ marginTop: 16 }}>
        {isLoading ? (
          <div className="card"><BrandLoader compact message="Loading your list…" /></div>
        ) : calls.length === 0 ? (
          <div className="card">
            <div className="empty">No calls assigned to you on {dayLabel(day)}.</div>
          </div>
        ) : (
          <>
            <div className="card">
              <div className="card-title">{dayLabel(day)} — pending ({pending.length})</div>
              {pending.length === 0 ? <p className="muted">All logged 🎉</p> : (
                <div className="case-list">{pending.map((c) => <CallRow key={c.id} c={c} />)}</div>
              )}
            </div>
            {done.length > 0 && (
              <div className="card" style={{ marginTop: 16 }}>
                <div className="card-title">Completed ({done.length})</div>
                <div className="case-list">{done.map((c) => <CallRow key={c.id} c={c} />)}</div>
              </div>
            )}
          </>
        )}
      </div>

      {showAdd && (
        <AddToQueueModal
          defaultDate={day}
          onClose={() => setShowAdd(false)}
          onSaved={() => { setShowAdd(false); refresh(); }}
        />
      )}
    </>
  );
}

function CallRow({ c }: { c: CallAssignment }) {
  const p = c.patient;
  return (
    <Link to={`/leads/${c.patient_id}?assignment=${c.id}`} className="case-row">
      <div>
        <div style={{ fontWeight: 700 }}>{p?.first_name} {p?.last_name ?? ""}</div>
        <div className="muted" style={{ fontSize: 12 }}>{p?.phone}{p?.city && ` · ${p.city}`}</div>
      </div>
      <span className={`chip ${STATUS_CHIP[c.status] ?? "lead"}`}>{c.status}</span>
    </Link>
  );
}

// Must stay in step with LeadSourceChoice in backend/app/schemas.py.
const SOURCES = [
  "phone_enquiry", "walk_in", "referral", "camp", "online_ad", "social_media",
  "google", "existing_patient", "other",
];

/** Create a new lead, or pick an existing one, and queue it for myself. */
function AddToQueueModal({
  defaultDate, onClose, onSaved,
}: { defaultDate: string; onClose: () => void; onSaved: () => void }) {
  const [mode, setMode] = useState<"new" | "existing">("new");
  const [callDate, setCallDate] = useState(defaultDate);
  const [existingId, setExistingId] = useState("");
  const [search, setSearch] = useState("");
  const [err, setErr] = useState("");
  const [f, setF] = useState<any>({
    first_name: "", last_name: "", phone: "", age_years: "", city: "",
    primary_disease_id: "", lead_source: "phone_enquiry", lead_notes: "",
  });

  const { data: diseases = [] } = useQuery({
    queryKey: ["diseases"],
    queryFn: async () => (await api.get<Disease[]>("/v1/diseases")).data,
  });

  const { data: myLeads = [] } = useQuery({
    queryKey: ["my-leads", search],
    enabled: mode === "existing",
    queryFn: async () =>
      (await api.get<Patient[]>("/v1/patients", {
        params: { status: "lead", limit: 50, ...(search ? { q: search } : {}) },
      })).data,
  });

  const save = useMutation({
    mutationFn: async () => {
      let patientId = existingId;
      if (mode === "new") {
        const created = await api.post<Patient>("/v1/patients", {
          ...f,
          age_years: f.age_years ? Number(f.age_years) : null,
          last_name: f.last_name || null,
          primary_disease_id: f.primary_disease_id || null,
          patient_type: "online",
          patient_status: "lead",
        });
        patientId = created.data.id;
      }
      return (await api.post("/v1/my/call-queue", {
        patient_id: patientId, call_date: callDate,
      })).data;
    },
    onSuccess: onSaved,
    onError: (e) => setErr(apiError(e)),
  });

  const canSave = mode === "new" ? f.first_name && f.phone && f.age_years : !!existingId;

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2 style={{ marginTop: 0 }}>Add to my call queue</h2>

        <div className="row" style={{ marginBottom: 4 }}>
          <button className={`btn ${mode === "new" ? "" : "secondary"}`} onClick={() => setMode("new")}>
            New enquiry
          </button>
          <button className={`btn ${mode === "existing" ? "" : "secondary"}`} onClick={() => setMode("existing")}>
            Existing lead
          </button>
        </div>

        <label>Call date *</label>
        <input className="input" type="date" value={callDate} onChange={(e) => setCallDate(e.target.value)} />

        {mode === "new" ? (
          <>
            <div className="row">
              <div>
                <label>First name *</label>
                <input className="input" value={f.first_name} onChange={(e) => setF({ ...f, first_name: e.target.value })} />
              </div>
              <div>
                <label>Last name</label>
                <input className="input" value={f.last_name} onChange={(e) => setF({ ...f, last_name: e.target.value })} />
              </div>
            </div>
            <div className="row">
              <div>
                <label>Mobile *</label>
                <input className="input" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
              </div>
              <div>
                {/* Required: the create-patient API rejects a lead with neither age nor DOB. */}
                <label>Age *</label>
                <input className="input" type="number" value={f.age_years} onChange={(e) => setF({ ...f, age_years: e.target.value })} />
              </div>
            </div>
            <div className="row">
              <div>
                <label>City</label>
                <input className="input" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} />
              </div>
              <div>
                <label>Source</label>
                <select className="input" value={f.lead_source} onChange={(e) => setF({ ...f, lead_source: e.target.value })}>
                  {SOURCES.map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}
                </select>
              </div>
            </div>
            <label>Disease / complaint</label>
            <select className="input" value={f.primary_disease_id} onChange={(e) => setF({ ...f, primary_disease_id: e.target.value })}>
              <option value="">— select —</option>
              {diseases.map((d) => <option key={d.id} value={d.id}>{diseaseLabel(d)}</option>)}
            </select>
            <label>Notes</label>
            <textarea className="input" rows={2} value={f.lead_notes} onChange={(e) => setF({ ...f, lead_notes: e.target.value })} />
          </>
        ) : (
          <>
            <label>Find a lead</label>
            <input
              className="input" value={search} placeholder="Name or phone…"
              onChange={(e) => setSearch(e.target.value)}
            />
            <div className="case-list" style={{ maxHeight: 240, overflowY: "auto", marginTop: 8 }}>
              {myLeads.length === 0 ? (
                <div className="empty">No open leads match.</div>
              ) : myLeads.map((l) => (
                <button
                  key={l.id}
                  className="case-row"
                  style={{
                    width: "100%", textAlign: "left", cursor: "pointer",
                    outline: existingId === l.id ? "2px solid var(--brand)" : "none",
                  }}
                  onClick={() => setExistingId(l.id)}
                >
                  <div>
                    <div style={{ fontWeight: 700 }}>{l.first_name} {l.last_name ?? ""}</div>
                    <div className="muted" style={{ fontSize: 12 }}>{l.phone}{l.city && ` · ${l.city}`}</div>
                  </div>
                  {existingId === l.id && <span className="chip onboarded">selected</span>}
                </button>
              ))}
            </div>
          </>
        )}

        {err && <div className="error">{err}</div>}
        <div className="row" style={{ marginTop: 20 }}>
          <button className="btn secondary" onClick={onClose}>Cancel</button>
          <button className="btn" disabled={!canSave || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? "Adding…" : "Add to queue"}
          </button>
        </div>
      </div>
    </div>
  );
}
