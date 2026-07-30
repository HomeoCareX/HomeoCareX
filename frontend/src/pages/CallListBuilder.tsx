import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { diseaseLabel, type Disease, type Patient, type StaffOption } from "../api/types";

function tomorrow(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}

export default function CallListBuilder() {
  const qc = useQueryClient();
  const [showAdd, setShowAdd] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [telecallerId, setTelecallerId] = useState("");
  const [callDate, setCallDate] = useState(tomorrow());
  const [assignMsg, setAssignMsg] = useState("");
  const [err, setErr] = useState("");

  const { data: leads = [], isLoading } = useQuery({
    queryKey: ["patients", "lead"],
    // Without an explicit limit the API returns only its 50-row default, so a
    // clinic with more open leads could never assign the rest.
    queryFn: async () => (await api.get<Patient[]>("/v1/patients", { params: { status: "lead", limit: 200 } })).data,
  });
  const { data: staff = [] } = useQuery({
    queryKey: ["staff-assignable"],
    queryFn: async () => (await api.get<StaffOption[]>("/v1/staff/assignable")).data,
  });
  const telecallers = staff.filter((u) => u.role === "telecaller" && u.is_active);

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  const assign = useMutation({
    mutationFn: async () => (await api.post("/v1/call-assignments", {
      patient_ids: Array.from(selected), telecaller_id: telecallerId, call_date: callDate,
    })).data,
    onSuccess: (d) => {
      setAssignMsg(`Assigned ${d.created} lead(s)${d.skipped_duplicates ? `, ${d.skipped_duplicates} already assigned` : ""}.`);
      setSelected(new Set());
      setErr("");
      setTimeout(() => setAssignMsg(""), 4000);
    },
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Call list builder</h1>
        <button className="btn" onClick={() => setShowAdd(true)}>+ Add lead</button>
      </div>

      <div className="card">
        <div className="card-title">Assign selected leads</div>
        <div className="row">
          <div>
            <label>Telecaller</label>
            <select className="input" value={telecallerId} onChange={(e) => setTelecallerId(e.target.value)}>
              <option value="">— select —</option>
              {telecallers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </div>
          <div>
            <label>Call date</label>
            <input className="input" type="date" value={callDate} onChange={(e) => setCallDate(e.target.value)} />
          </div>
        </div>
        {err && <div className="error">{err}</div>}
        {assignMsg && <div className="saved-toast">✓ {assignMsg}</div>}
        <button
          className="btn" style={{ marginTop: 12 }}
          disabled={selected.size === 0 || !telecallerId || assign.isPending}
          onClick={() => assign.mutate()}
        >
          {assign.isPending ? "Assigning…" : `Assign ${selected.size || ""} lead${selected.size === 1 ? "" : "s"}`}
        </button>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="card-title">Leads</div>
        {isLoading ? (
          <BrandLoader compact message="Loading leads…" />
        ) : leads.length === 0 ? (
          <div className="empty">No leads yet. Add one to get started.</div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead><tr><th></th><th>Name</th><th>Phone</th><th>Age</th><th>Source</th></tr></thead>
              <tbody>
                {leads.map((l) => (
                  <tr key={l.id}>
                    <td><input type="checkbox" checked={selected.has(l.id)} onChange={() => toggle(l.id)} /></td>
                    <td><b>{l.first_name} {l.last_name ?? ""}</b></td>
                    <td>{l.phone}</td>
                    <td>{l.age_years ?? "—"}</td>
                    <td className="muted">{l.lead_source ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showAdd && (
        <AddLeadModal onClose={() => setShowAdd(false)}
          onSaved={() => { setShowAdd(false); qc.invalidateQueries({ queryKey: ["patients", "lead"] }); }} />
      )}
    </>
  );
}

// Must stay in step with LeadSourceChoice in backend/app/schemas.py — a value
// missing there is rejected with a 422 the form cannot explain.
const SOURCES = [
  "walk_in", "phone_enquiry", "referral", "camp", "online_ad", "social_media",
  "google", "existing_patient", "other",
];

function AddLeadModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [err, setErr] = useState("");
  const [f, setF] = useState<any>({
    first_name: "", last_name: "", phone: "", age_years: "", address: "",
    primary_disease_id: "", lead_source: "phone_enquiry", lead_notes: "",
    patient_type: "online", assigned_telecaller_id: "",
  });

  const { data: diseases = [] } = useQuery({
    queryKey: ["diseases"],
    queryFn: async () => (await api.get<Disease[]>("/v1/diseases")).data,
  });

  const { data: staff = [] } = useQuery({
    queryKey: ["staff-assignable"],
    queryFn: async () => (await api.get<StaffOption[]>("/v1/staff/assignable")).data,
  });

  const telecallers = staff.filter((u) => u.role === "telecaller" && u.is_active);

  const save = useMutation({
    mutationFn: async () => (await api.post("/v1/patients", {
      ...f,
      age_years: f.age_years ? Number(f.age_years) : null,
      primary_disease_id: f.primary_disease_id || null,
      last_name: f.last_name || null,
      patient_status: f.patient_type === "online" ? "lead" : "active",
      gender: f.gender || undefined,
      assigned_telecaller_id: f.patient_type === "online" && f.assigned_telecaller_id ? f.assigned_telecaller_id : null,
    })).data,
    onSuccess: onSaved,
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2 style={{ marginTop: 0 }}>Add lead</h2>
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
            <label>Age</label>
            <input className="input" type="number" value={f.age_years} onChange={(e) => setF({ ...f, age_years: e.target.value })} />
          </div>
        </div>
        <label>Address</label>
        <input className="input" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} placeholder="Can be filled later" />
        <div className="row">
          <div>
            <label>Disease / complaint</label>
            <select className="input" value={f.primary_disease_id} onChange={(e) => setF({ ...f, primary_disease_id: e.target.value })}>
              <option value="">— select —</option>
              {diseases.map((d) => <option key={d.id} value={d.id}>{diseaseLabel(d)}</option>)}
            </select>
          </div>
          <div>
            <label>Source</label>
            <select className="input" value={f.lead_source} onChange={(e) => setF({ ...f, lead_source: e.target.value })}>
              {SOURCES.map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
            </select>
          </div>
        </div>
        <div className="row">
          <div>
            <label>Patient type</label>
            <select className="input" value={f.patient_type} onChange={(e) => setF({ ...f, patient_type: e.target.value })}>
              <option value="online">Online (Telecaller)</option>
              <option value="clinic">In-Clinic (Assistant Doctor)</option>
            </select>
          </div>
          {f.patient_type === "online" && (
            <div>
              <label>Assign Telecaller *</label>
              <select className="input" value={f.assigned_telecaller_id} onChange={(e) => setF({ ...f, assigned_telecaller_id: e.target.value })}>
                <option value="">— select telecaller —</option>
                {telecallers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </div>
          )}
        </div>
        <label>Notes</label>
        <textarea className="input" rows={2} value={f.lead_notes} onChange={(e) => setF({ ...f, lead_notes: e.target.value })} />
        {err && <div className="error">{err}</div>}
        <div className="row" style={{ marginTop: 20 }}>
          <button className="btn secondary" onClick={onClose}>Cancel</button>
          <button className="btn" disabled={!f.first_name || !f.phone || (f.patient_type === "online" && !f.assigned_telecaller_id) || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? "Saving…" : "Add lead"}
          </button>
        </div>
      </div>
    </div>
  );
}
