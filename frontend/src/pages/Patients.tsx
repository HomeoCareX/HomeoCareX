import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import type { Disease, Patient, User } from "../api/types";

// The API caps `limit` at 200; ask for the max so the list and its CSV export
// aren't silently trimmed to the 50-row default.
const PAGE_LIMIT = 200;

const STATUS_TABS = [
  { key: "", label: "All" },
  { key: "active", label: "Active" },
  { key: "lead", label: "Leads" },
  { key: "onboarded", label: "Onboarded" },
  { key: "not_interested", label: "Not interested" },
];

export default function Patients() {
  const [q, setQ] = useState("");
  const [statusTab, setStatusTab] = useState("");
  const [showAdd, setShowAdd] = useState(false);
  const qc = useQueryClient();

  const { data: patients = [], isLoading } = useQuery({
    queryKey: ["patients", q, statusTab],
    queryFn: async () =>
      (await api.get<Patient[]>("/v1/patients", {
        params: { q: q || undefined, status: statusTab || undefined, limit: PAGE_LIMIT },
      })).data,
  });

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Patients</h1>
        <div style={{ display: "flex", gap: 10 }}>
          <button className="btn secondary" disabled={patients.length === 0}
            onClick={() => downloadCsv(patients, csvFilename(statusTab))}>
            ⬇ Export CSV
          </button>
          <button className="btn" onClick={() => setShowAdd(true)}>+ Add patient</button>
        </div>
      </div>

      <div className="tabs">
        {STATUS_TABS.map((t) => (
          <button key={t.key} className={`tab-btn ${statusTab === t.key ? "active" : ""}`}
            onClick={() => setStatusTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      <div className="toolbar">
        <input className="input" placeholder="Search name, phone or code…" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="spacer" />
        {!isLoading && (
          <span className="muted">
            {patients.length === PAGE_LIMIT
              ? `First ${PAGE_LIMIT} — narrow the search to see the rest`
              : `${patients.length} ${patients.length === 1 ? "patient" : "patients"}`}
          </span>
        )}
      </div>

      <div className="card">
        {isLoading ? (
          <BrandLoader compact message="Loading patients…" />
        ) : patients.length === 0 ? (
          <div className="empty">No patients found.</div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr><th>Name</th><th>Code</th><th>Phone</th><th>Age</th><th>Status</th></tr>
              </thead>
              <tbody>
                {patients.map((p) => (
                  <tr key={p.id}>
                    <td><Link to={`/patients/${p.id}`}><b>{p.first_name} {p.last_name ?? ""}</b></Link></td>
                    <td className="muted">{p.patient_code}</td>
                    <td>{p.phone}</td>
                    <td>{p.age_years ?? "—"}</td>
                    <td><span className={`chip ${p.patient_status}`}>{p.patient_status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showAdd && (
        <AddPatientModal
          onClose={() => setShowAdd(false)}
          onSaved={() => { setShowAdd(false); qc.invalidateQueries({ queryKey: ["patients"] }); }}
        />
      )}
    </>
  );
}

const CSV_COLUMNS: { header: string; value: (p: Patient) => unknown }[] = [
  { header: "Patient code", value: (p) => p.patient_code },
  { header: "First name", value: (p) => p.first_name },
  { header: "Last name", value: (p) => p.last_name },
  { header: "Phone", value: (p) => p.phone },
  { header: "Age", value: (p) => p.age_years },
  { header: "Gender", value: (p) => p.gender },
  { header: "City", value: (p) => p.city },
  { header: "Type", value: (p) => p.patient_type },
  { header: "Status", value: (p) => p.patient_status },
  { header: "Registered", value: (p) => p.created_at?.slice(0, 10) },
];

function csvCell(v: unknown): string {
  const s = v === null || v === undefined ? "" : String(v);
  // Leading =/+/-/@ would be read as a formula by Excel — prefix with a quote.
  const safe = /^[=+\-@]/.test(s) ? `'${s}` : s;
  return /["\n,]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

function csvFilename(statusTab: string): string {
  const today = new Date().toISOString().slice(0, 10);
  return `patients-${statusTab || "all"}-${today}.csv`;
}

function downloadCsv(rows: Patient[], filename: string) {
  const lines = [
    CSV_COLUMNS.map((c) => csvCell(c.header)).join(","),
    ...rows.map((p) => CSV_COLUMNS.map((c) => csvCell(c.value(p))).join(",")),
  ];
  // BOM so Excel opens Gujarati names in UTF-8.
  const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function AddPatientModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [err, setErr] = useState("");
  const [f, setF] = useState<any>({
    first_name: "", last_name: "", phone: "", age_years: "", gender: "male",
    city: "", primary_disease_id: "", patient_status: "active", consent_recording: false,
    patient_type: "clinic", assigned_telecaller_id: "", assigned_doctor_id: "",
  });
  const upd = (k: string, v: any) => setF({ ...f, [k]: v });

  const { data: diseases = [] } = useQuery({
    queryKey: ["diseases"],
    queryFn: async () => (await api.get<Disease[]>("/v1/diseases")).data,
  });

  const { data: staff = [] } = useQuery({
    queryKey: ["staff"],
    queryFn: async () => (await api.get<User[]>("/v1/staff")).data,
  });

  const telecallers = staff.filter((u) => u.role === "telecaller" && u.is_active);
  const doctors = staff.filter((u) => ["assistant_doctor", "senior_doctor", "main_doctor"].includes(u.role) && u.is_active);

  const save = useMutation({
    mutationFn: async () => {
      const payload = {
        ...f,
        age_years: f.age_years ? Number(f.age_years) : null,
        primary_disease_id: f.primary_disease_id || null,
        last_name: f.last_name || null,
        patient_status: f.patient_type === "online" ? "lead" : "active",
        assigned_telecaller_id: f.patient_type === "online" && f.assigned_telecaller_id ? f.assigned_telecaller_id : null,
        assigned_doctor_id: f.patient_type === "clinic" && f.assigned_doctor_id ? f.assigned_doctor_id : null,
      };
      return (await api.post("/v1/patients", payload)).data;
    },
    onSuccess: onSaved,
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2 style={{ marginTop: 0 }}>Add patient</h2>
        <div className="row">
          <div>
            <label>First name *</label>
            <input className="input" value={f.first_name} onChange={(e) => upd("first_name", e.target.value)} />
          </div>
          <div>
            <label>Last name</label>
            <input className="input" value={f.last_name} onChange={(e) => upd("last_name", e.target.value)} />
          </div>
        </div>
        <div className="row">
          <div>
            <label>Mobile *</label>
            <input className="input" value={f.phone} onChange={(e) => upd("phone", e.target.value)} />
          </div>
          <div>
            <label>Age</label>
            <input className="input" type="number" value={f.age_years} onChange={(e) => upd("age_years", e.target.value)} />
          </div>
          <div>
            <label>Gender</label>
            <select className="input" value={f.gender} onChange={(e) => upd("gender", e.target.value)}>
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </select>
          </div>
        </div>
        <div className="row">
          <div>
            <label>City</label>
            <input className="input" value={f.city} onChange={(e) => upd("city", e.target.value)} />
          </div>
          <div>
            <label>Primary complaint</label>
            <select className="input" value={f.primary_disease_id} onChange={(e) => upd("primary_disease_id", e.target.value)}>
              <option value="">— select —</option>
              {diseases.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select>
          </div>
        </div>
        <div className="row">
          <div>
            <label>Patient type</label>
            <select className="input" value={f.patient_type} onChange={(e) => upd("patient_type", e.target.value)}>
              <option value="clinic">In-Clinic (Assistant Doctor)</option>
              <option value="online">Online (Telecaller)</option>
            </select>
          </div>
          {f.patient_type === "online" && (
            <div>
              <label>Assign Telecaller *</label>
              <select className="input" value={f.assigned_telecaller_id} onChange={(e) => upd("assigned_telecaller_id", e.target.value)}>
                <option value="">— select telecaller —</option>
                {telecallers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </div>
          )}
          {f.patient_type === "clinic" && (
            <div>
              <label>Assign Doctor *</label>
              <select className="input" value={f.assigned_doctor_id} onChange={(e) => upd("assigned_doctor_id", e.target.value)}>
                <option value="">— select doctor —</option>
                {doctors.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </div>
          )}
        </div>
        <label style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 16 }}>
          <input type="checkbox" checked={f.consent_recording} onChange={(e) => upd("consent_recording", e.target.checked)} />
          Patient consents to recording & data storage
        </label>
        {err && <div className="error">{err}</div>}
        <div className="row" style={{ marginTop: 20 }}>
          <button className="btn secondary" onClick={onClose}>Cancel</button>
          <button className="btn" disabled={!f.first_name || !f.phone || (f.patient_type === "online" && !f.assigned_telecaller_id) || (f.patient_type === "clinic" && !f.assigned_doctor_id) || save.isPending}
            onClick={() => save.mutate()}>
            {save.isPending ? "Saving…" : "Save patient"}
          </button>
        </div>
      </div>
    </div>
  );
}
