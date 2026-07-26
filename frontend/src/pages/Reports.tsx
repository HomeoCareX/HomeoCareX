import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { Markdown } from "../components/Markdown";
import type { TelecallerReport } from "../api/types";
import { useAuth } from "../store/auth";

// Screen 27 (§4): the telecaller's daily & weekly coaching reports, and the
// main doctor's combined evening digest — same reader, different source list.

function fmt(d: string): string {
  return new Date(d + "T00:00:00").toLocaleDateString(undefined, {
    day: "numeric", month: "short", year: "numeric",
  });
}

export default function Reports() {
  const user = useAuth((s) => s.user);
  const isTelecaller = user?.role === "telecaller";
  const [tab, setTab] = useState<"daily" | "weekly">("daily");
  const [openId, setOpenId] = useState<string | null>(null);

  const endpoint = isTelecaller ? `/v1/my/reports?report_type=${tab}` : "/v1/reports/digests";
  const { data: reports = [], isLoading } = useQuery({
    queryKey: ["reports", isTelecaller ? tab : "digest"],
    queryFn: async () => (await api.get<TelecallerReport[]>(endpoint)).data,
  });

  const selected = reports.find((r) => r.id === openId) ?? reports[0];

  return (
    <>
      <div className="topbar">
        <h1 className="h1">{isTelecaller ? "My reports" : "Evening digest"}</h1>
        {isTelecaller && <Link to="/my-growth" className="btn secondary">📈 My growth</Link>}
      </div>

      {isTelecaller && (
        <div className="tabs">
          {(["daily", "weekly"] as const).map((t) => (
            <button key={t} className={`tab-btn ${tab === t ? "active" : ""}`}
                    onClick={() => { setTab(t); setOpenId(null); }}>
              {t === "daily" ? "Daily" : "Weekly"}
            </button>
          ))}
        </div>
      )}

      {isLoading ? (
        <div className="card"><BrandLoader compact message="Loading reports…" /></div>
      ) : reports.length === 0 ? (
        <div className="card">
          <div className="empty">
            {isTelecaller
              ? `No ${tab} reports yet. They arrive automatically — daily at 7 PM (Mon–Sat) and weekly on Saturday at 5 PM.`
              : "No digest yet. It is generated automatically each evening at 7 PM (Mon–Sat)."}
          </div>
        </div>
      ) : (
        <div className="report-layout">
          <div className="card report-list">
            <div className="card-title">
              {isTelecaller ? (tab === "daily" ? "Daily reports" : "Weekly reports") : "Digests"}
            </div>
            <div className="case-list">
              {reports.map((r) => (
                <button key={r.id} onClick={() => setOpenId(r.id)}
                        className={`report-item ${selected?.id === r.id ? "active" : ""}`}>
                  <div>
                    <div style={{ fontWeight: 700 }}>
                      {r.report_type === "weekly"
                        ? `${fmt(r.period_start)} – ${fmt(r.period_end)}`
                        : fmt(r.period_start)}
                    </div>
                    <div className="muted" style={{ fontSize: 12 }}>
                      {r.metrics?.conversions ?? 0} converted ·{" "}
                      {r.metrics?.conversion_rate ?? 0}% rate
                    </div>
                  </div>
                  {!r.read_at && <span className="dot-new" title="Unread" />}
                </button>
              ))}
            </div>
          </div>

          {selected && <ReportReader report={selected} />}
        </div>
      )}
    </>
  );
}

function ReportReader({ report }: { report: TelecallerReport }) {
  // Fetching by id is what marks a telecaller's report as read (§5.23).
  const { data } = useQuery({
    queryKey: ["report", report.id],
    queryFn: async () =>
      (await api.get<TelecallerReport>(`/v1/my/reports/${report.id}`)).data,
    initialData: report,
  });
  const converted = data.metrics?.converted_patients ?? [];

  return (
    <div className="card">
      <Markdown text={data.content} />

      {converted.length > 0 && (
        <>
          <div className="card-title" style={{ marginTop: 24 }}>
            Open a converted patient
          </div>
          <div className="chip-row">
            {converted.map((p) => (
              <Link key={p.patient_id} to={`/patients/${p.patient_id}`} className="chip onboarded">
                {p.name} · {p.patient_code}
              </Link>
            ))}
          </div>
        </>
      )}

      {(data.call_references?.length ?? 0) > 0 && (
        <>
          <div className="card-title" style={{ marginTop: 24 }}>Calls in this report</div>
          <div className="chip-row">
            {data.call_references!.map((c) => (
              <Link key={c.call_id} to={`/calls/${c.call_id}`} className="chip active">
                {c.label}
              </Link>
            ))}
          </div>
        </>
      )}

      <p className="muted" style={{ fontSize: 12, marginTop: 20 }}>
        Generated {new Date(data.generated_at).toLocaleString()}
      </p>
    </div>
  );
}
