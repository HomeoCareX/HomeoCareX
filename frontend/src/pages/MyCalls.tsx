import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import type { CallAssignment } from "../api/types";

const STATUS_CHIP: Record<string, string> = {
  pending: "lead", done: "onboarded", rescheduled: "active", cancelled: "not_interested",
};

export default function MyCalls() {
  const { data: calls = [], isLoading } = useQuery({
    queryKey: ["my-calls"],
    queryFn: async () => (await api.get<CallAssignment[]>("/v1/my/calls")).data,
  });

  const pending = calls.filter((c) => c.status === "pending");
  const done = calls.filter((c) => c.status !== "pending");

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Today's calls</h1>
      </div>

      {isLoading ? (
        <div className="card"><BrandLoader compact message="Loading your list…" /></div>
      ) : calls.length === 0 ? (
        <div className="card"><div className="empty">No calls assigned to you today.</div></div>
      ) : (
        <>
          <div className="card">
            <div className="card-title">Pending ({pending.length})</div>
            {pending.length === 0 ? <p className="muted">All done for today 🎉</p> : (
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
