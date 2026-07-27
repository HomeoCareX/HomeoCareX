import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { diseaseLabel, type Disease, type Patient, type PatientStats, type StaffOption } from "../api/types";

const PAGE_SIZE = 50;
// The API caps `limit` at 200, so a full export walks the list a page at a time.
const EXPORT_CHUNK = 200;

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
  const [page, setPage] = useState(0);
  const [showAdd, setShowAdd] = useState(false);
  const [exporting, setExporting] = useState(false);
  const qc = useQueryClient();

  // Reset to the first page whenever the filters change, or the offset could
  // point past the end of a smaller result set.
  const changeFilter = (fn: () => void) => { fn(); setPage(0); };

  const { data: patients = [], isLoading } = useQuery({
    queryKey: ["patients", q, statusTab, page],
    queryFn: async () =>
      (await api.get<Patient[]>("/v1/patients", {
        params: {
          q: q || undefined, status: statusTab || undefined,
          limit: PAGE_SIZE, offset: page * PAGE_SIZE,
        },
      })).data,
  });

  // Server-side count for the same filters, so the pager knows the real total.
  const { data: stats } = useQuery({
    queryKey: ["patient-stats", q],
    queryFn: async () =>
      (await api.get<PatientStats>("/v1/patients/stats", { params: { q: q || undefined } })).data,
  });

  const total = statusTab ? stats?.by_status?.[statusTab] ?? 0 : stats?.total ?? 0;
  const lastPage = Math.max(0, Math.ceil(total / PAGE_SIZE) - 1);
  const from = total === 0 ? 0 : page * PAGE_SIZE + 1;
  const to = Math.min(total, page * PAGE_SIZE + patients.length);

  const exportAll = async () => {
    setExporting(true);
    try {
      const rows: Patient[] = [];
      for (let offset = 0; ; offset += EXPORT_CHUNK) {
        const chunk = (await api.get<Patient[]>("/v1/patients", {
          params: {
            q: q || undefined, status: statusTab || undefined,
            limit: EXPORT_CHUNK, offset,
          },
        })).data;
        rows.push(...chunk);
        if (chunk.length < EXPORT_CHUNK) break;
      }
      downloadCsv(rows, csvFilename(statusTab));
    } finally {
      setExporting(false);
    }
  };

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Patients</h1>
        <div style={{ display: "flex", gap: 10 }}>
          <button className="btn secondary" disabled={total === 0 || exporting} onClick={exportAll}>
            {exporting ? "Exporting…" : `⬇ Export CSV${total ? ` (${total})` : ""}`}
          </button>
          <button className="btn" onClick={() => setShowAdd(true)}>+ Add patient</button>
        </div>
      </div>

      <div className="tabs">
        {STATUS_TABS.map((t) => (
          <button key={t.key} className={`tab-btn ${statusTab === t.key ? "active" : ""}`}
            onClick={() => changeFilter(() => setStatusTab(t.key))}>
            {t.label}
          </button>
        ))}
      </div>

      <div className="toolbar">
        <input className="input" placeholder="Search name, phone or code…" value={q}
          onChange={(e) => changeFilter(() => setQ(e.target.value))} />
        <span className="spacer" />
        {!isLoading && (
          <span className="muted">
            {total === 0
              ? "No matches"
              : `${from}–${to} of ${total} ${total === 1 ? "patient" : "patients"}`}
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

      {total > PAGE_SIZE && (
        <div className="toolbar" style={{ marginTop: 12 }}>
          <button className="btn secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>
            ← Previous
          </button>
          <span className="spacer" />
          <span className="muted">Page {page + 1} of {lastPage + 1}</span>
          <span className="spacer" />
          <button className="btn secondary" disabled={page >= lastPage} onClick={() => setPage(page + 1)}>
            Next →
          </button>
        </div>
      )}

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
  const [showClinical, setShowClinical] = useState(false);
  const [f, setF] = useState<any>({
    first_name: "", last_name: "", phone: "", age_years: "", gender: "male",
    city: "", primary_disease_id: "", patient_status: "active", consent_recording: false,
    patient_type: "clinic", assigned_telecaller_id: "", assigned_doctor_id: "",
    // Optional intake detail — stored and shown on the patient record.
    alt_phone: "", email: "", address: "", pincode: "", blood_group: "",
    allergies: "", chronic_conditions: "", current_medications: "",
    family_history: "", referred_by: "",
  });
  const upd = (k: string, v: any) => setF({ ...f, [k]: v });

  const { data: diseases = [] } = useQuery({
    queryKey: ["diseases"],
    queryFn: async () => (await api.get<Disease[]>("/v1/diseases")).data,
  });

  const { data: staff = [] } = useQuery({
    queryKey: ["staff-assignable"],
    queryFn: async () => (await api.get<StaffOption[]>("/v1/staff/assignable")).data,
  });

  const telecallers = staff.filter((u) => u.role === "telecaller" && u.is_active);
  const doctors = staff.filter((u) => ["assistant_doctor", "senior_doctor", "main_doctor"].includes(u.role) && u.is_active);

  const phoneValid = /^\d{10,15}$/.test(f.phone);

  const save = useMutation({
    mutationFn: async () => {
      // The API rejects "" for optional fields it validates (phone, email), so
      // send null for anything the user left blank.
      const blanksToNull = Object.fromEntries(
        Object.entries(f).map(([k, v]) => [k, v === "" ? null : v])
      );
      const payload = {
        ...blanksToNull,
        first_name: f.first_name,
        phone: f.phone,
        gender: f.gender,
        consent_recording: f.consent_recording,
        patient_type: f.patient_type,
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
            <input className="input" maxLength={100} value={f.first_name} onChange={(e) => upd("first_name", e.target.value)} />
          </div>
          <div>
            <label>Last name</label>
            <input className="input" maxLength={100} value={f.last_name} onChange={(e) => upd("last_name", e.target.value)} />
          </div>
        </div>
        <div className="row">
          <div>
            <label>Mobile * <span className="muted" style={{fontSize:11}}>(digits only)</span></label>
            <input className="input" maxLength={15} inputMode="numeric" pattern="[0-9]*"
              value={f.phone} onChange={(e) => upd("phone", e.target.value.replace(/\D/g, ""))} />
            {f.phone && !phoneValid && <span style={{color:"var(--danger)",fontSize:12}}>10-15 digits required</span>}
          </div>
          <div>
            <label>Age *</label>
            <input className="input" type="number" min={0} max={150} value={f.age_years} onChange={(e) => upd("age_years", e.target.value)} />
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
            <input className="input" maxLength={100} value={f.city} onChange={(e) => upd("city", e.target.value)} />
          </div>
          <div>
            <label>Primary complaint</label>
            <select className="input" value={f.primary_disease_id} onChange={(e) => upd("primary_disease_id", e.target.value)}>
              <option value="">— select —</option>
              {diseases.map((d) => <option key={d.id} value={d.id}>{diseaseLabel(d)}</option>)}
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
        <button className="btn secondary" style={{ marginTop: 16 }}
          onClick={() => setShowClinical(!showClinical)}>
          {showClinical ? "− Hide" : "+ Add"} contact & clinical details
        </button>

        {showClinical && (
          <>
            <div className="row" style={{ marginTop: 12 }}>
              <div>
                <label>Alternate mobile</label>
                <input className="input" maxLength={15} inputMode="numeric" pattern="[0-9]*"
                  value={f.alt_phone} onChange={(e) => upd("alt_phone", e.target.value.replace(/\D/g, ""))} />
              </div>
              <div>
                <label>Email</label>
                <input className="input" type="email" maxLength={255} value={f.email} onChange={(e) => upd("email", e.target.value)} />
              </div>
              <div>
                <label>Pincode</label>
                <input className="input" maxLength={10} inputMode="numeric" pattern="[0-9]*"
                  value={f.pincode} onChange={(e) => upd("pincode", e.target.value.replace(/\D/g, ""))} />
              </div>
            </div>
            <div className="row">
              <div style={{ flex: 2 }}>
                <label>Address</label>
                <input className="input" maxLength={500} value={f.address} onChange={(e) => upd("address", e.target.value)} />
              </div>
              <div>
                <label>Blood group</label>
                <select className="input" value={f.blood_group} onChange={(e) => upd("blood_group", e.target.value)}>
                  <option value="">— select —</option>
                  {["A+", "A−", "B+", "B−", "AB+", "AB−", "O+", "O−"].map((b) => (
                    <option key={b} value={b}>{b}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="row">
              <div>
                <label>Allergies</label>
                <input className="input" maxLength={500} value={f.allergies} onChange={(e) => upd("allergies", e.target.value)} />
              </div>
              <div>
                <label>Chronic conditions</label>
                <input className="input" maxLength={500} value={f.chronic_conditions} onChange={(e) => upd("chronic_conditions", e.target.value)} />
              </div>
            </div>
            <div className="row">
              <div>
                <label>Current medications</label>
                <input className="input" maxLength={500} value={f.current_medications} onChange={(e) => upd("current_medications", e.target.value)} />
              </div>
              <div>
                <label>Family history</label>
                <input className="input" maxLength={500} value={f.family_history} onChange={(e) => upd("family_history", e.target.value)} />
              </div>
            </div>
            <div className="row">
              <div>
                <label>Referred by</label>
                <input className="input" maxLength={200} value={f.referred_by} onChange={(e) => upd("referred_by", e.target.value)} />
              </div>
            </div>
          </>
        )}

        <label style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 16 }}>
          <input type="checkbox" checked={f.consent_recording} onChange={(e) => upd("consent_recording", e.target.checked)} />
          Patient consents to recording & data storage
        </label>
        {err && <div className="error">{err}</div>}
        <div className="row" style={{ marginTop: 20 }}>
          <button className="btn secondary" onClick={onClose}>Cancel</button>
          {/* Age or DOB is required server-side, so gate the button on it too. */}
          <button className="btn" disabled={!f.first_name || !f.phone || !phoneValid || !f.age_years || (f.patient_type === "online" && !f.assigned_telecaller_id) || (f.patient_type === "clinic" && !f.assigned_doctor_id) || save.isPending}
            onClick={() => save.mutate()}>
            {save.isPending ? "Saving…" : "Save patient"}
          </button>
        </div>
      </div>
    </div>
  );
}
