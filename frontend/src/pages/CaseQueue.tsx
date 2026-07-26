import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { CASE_STATUS_LABELS, type CaseSummary, type Patient } from "../api/types";

const FILTERS = [
  { key: "submitted", label: "Awaiting review" },
  { key: "returned", label: "Returned" },
  { key: "finalized", label: "Finalized" },
  { key: "all", label: "All" },
];

export default function CaseQueue() {
  const [filter, setFilter] = useState("submitted");
  const { data: cases = [], isLoading } = useQuery({
    queryKey: ["case-queue", filter],
    queryFn: async () => (await api.get<CaseSummary[]>("/v1/cases/queue", { params: { status_filter: filter } })).data,
  });

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Case review queue</h1>
      </div>

      <div className="tabs">
        {FILTERS.map((f) => (
          <button key={f.key} className={`tab-btn ${filter === f.key ? "active" : ""}`} onClick={() => setFilter(f.key)}>
            {f.label}
          </button>
        ))}
      </div>

      <div className="card">
        {isLoading ? (
          <BrandLoader compact message="Loading queue…" />
        ) : cases.length === 0 ? (
          <div className="empty">Nothing here right now.</div>
        ) : (
          <div className="case-list">
            {cases.map((c) => <QueueRow key={c.id} c={c} />)}
          </div>
        )}
      </div>
    </>
  );
}

function QueueRow({ c }: { c: CaseSummary }) {
  const { data: patient } = useQuery({
    queryKey: ["patient", c.patient_id],
    queryFn: async () => (await api.get<Patient>(`/v1/patients/${c.patient_id}`)).data,
  });
  const cls = c.status === "finalized" ? "onboarded" : c.status === "returned" ? "not_interested" : "active";
  return (
    <Link to={`/cases/${c.id}`} className="case-row">
      <div>
        <div style={{ fontWeight: 700 }}>
          {patient ? `${patient.first_name} ${patient.last_name ?? ""}` : "…"} — {c.chief_complaint_summary ?? "Case"}
        </div>
        <div className="muted" style={{ fontSize: 12 }}>
          {c.submitted_at ? new Date(c.submitted_at).toLocaleString() : new Date(c.created_at).toLocaleString()}
          {c.case_number && ` · ${c.case_number}`}
        </div>
      </div>
      <span className={`chip ${cls}`}>{CASE_STATUS_LABELS[c.status] ?? c.status}</span>
    </Link>
  );
}
