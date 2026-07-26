import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BarChart, LineChart, ScoreBars, type Point } from "../components/Charts";
import { BrandLoader } from "../components/BrandLoader";
import { Markdown } from "../components/Markdown";
import { TREND_LABELS } from "../api/types";
import type {
  ConversionWeek, TelecallerMetrics, TelecallerOverviewItem, TelecallerReport,
} from "../api/types";
import { useAuth } from "../store/auth";

// Screen 30 (§4): every telecaller side by side, plus the clinic's lead→patient
// conversion trend — the main doctor's answer to "is the telecalling working?".

interface RunResult {
  skipped?: string;
  daily_reports?: number;
  digests?: number;
  weekly_reports?: number;
  week?: string;
}

function describeRun(d: RunResult): string {
  if (d.skipped === "sunday") {
    return "Today is Sunday — the clinic is closed, so no reports were generated.";
  }
  if (d.weekly_reports !== undefined) {
    return d.weekly_reports === 0
      ? "No calls this week, so there was nothing to report on."
      : `Wrote ${d.weekly_reports} weekly report(s) for ${d.week}.`;
  }
  if (!d.daily_reports && !d.digests) {
    return "No calls were logged today, so there was nothing to report on.";
  }
  return `Wrote ${d.daily_reports} telecaller report(s) and ${d.digests} digest(s).`;
}

function shortWeek(iso: string): string {
  return new Date(iso + "T00:00:00").toLocaleDateString(undefined, {
    day: "numeric", month: "short",
  });
}

export default function TelecallerOverview() {
  const user = useAuth((s) => s.user);
  const qc = useQueryClient();
  const [openId, setOpenId] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const { data: team = [], isLoading } = useQuery({
    queryKey: ["telecallers-overview"],
    queryFn: async () =>
      (await api.get<TelecallerOverviewItem[]>("/v1/telecallers/overview")).data,
  });
  const { data: chart } = useQuery({
    queryKey: ["conversion-chart"],
    queryFn: async () =>
      (await api.get<{ weeks: ConversionWeek[] }>("/v1/clinic/conversion-chart?weeks=12")).data,
  });

  // Reports normally arrive on the 7 PM / Saturday 5 PM cron; this regenerates
  // today's on demand. Every job is idempotent, so it refreshes rather than
  // duplicates.
  const runJob = useMutation({
    mutationFn: async (job: "daily" | "weekly") =>
      (await api.post<RunResult>(`/v1/reports/run?job=${job}`)).data,
    onSuccess: (d) => {
      setErr(null);
      setMsg(describeRun(d));
      qc.invalidateQueries();
    },
    onError: (e) => { setMsg(null); setErr(apiError(e)); },
  });

  if (isLoading) return <BrandLoader message="Loading telecaller performance…" />;

  const weeks = chart?.weeks ?? [];
  const conversionPoints: Point[] = weeks.map((w) => ({
    label: shortWeek(w.week_start), value: w.conversions,
  }));
  // Weeks with no connected calls have no rate — drop them rather than drawing
  // them as 0%, which reads as "converted nobody" instead of "called nobody".
  const ratePoints: Point[] = weeks
    .filter((w) => w.conversion_rate != null)
    .map((w) => ({ label: shortWeek(w.week_start), value: w.conversion_rate as number }));
  const totalConverted = weeks.reduce((a, w) => a + w.conversions, 0);

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Telecaller performance</h1>
        {user?.role === "main_doctor" && (
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn secondary" disabled={runJob.isPending}
                    onClick={() => runJob.mutate("daily")}>
              Run today's reports
            </button>
            <button className="btn secondary" disabled={runJob.isPending}
                    onClick={() => runJob.mutate("weekly")}>
              Run weekly report
            </button>
          </div>
        )}
      </div>

      {msg && <div className="card banner-ok" style={{ marginBottom: 16 }}>{msg}</div>}
      {err && <div className="card banner-warn" style={{ marginBottom: 16 }}>{err}</div>}

      <div className="card">
        <div className="card-title">Patients converted to the clinic (last 12 weeks)</div>
        <p className="muted" style={{ fontSize: 13, marginTop: -8 }}>
          {totalConverted} lead{totalConverted === 1 ? "" : "s"} became clinic patients
          in this period.
        </p>
        <BarChart points={conversionPoints} color="var(--ok)" />
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-title">Clinic conversion rate per week</div>
        <LineChart points={ratePoints} suffix="%" maxOverride={100} />
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-title">Telecallers side by side</div>
        {team.length === 0 ? (
          <div className="empty">No telecallers in this clinic yet.</div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Telecaller</th><th>Calls</th><th>Connected</th><th>Converted</th>
                  <th title="Conversions as a share of connected calls">Rate</th>
                  <th>Trend</th><th>Skill scores</th><th></th>
                </tr>
              </thead>
              <tbody>
                {team.map((t) => (
                  <tr key={t.telecaller_id}>
                    <td><b>{t.name}</b></td>
                    <td>{t.total_calls}</td>
                    <td>{t.total_connected}</td>
                    <td>{t.total_conversions}</td>
                    <td>{t.conversion_rate}%</td>
                    <td><span className={`chip trend-${t.trend}`}>{TREND_LABELS[t.trend]}</span></td>
                    <td style={{ minWidth: 220 }}><ScoreBars scores={t.avg_scores} /></td>
                    <td>
                      <button className="btn secondary"
                              onClick={() => setOpenId(openId === t.telecaller_id ? null : t.telecaller_id)}>
                        {openId === t.telecaller_id ? "Hide" : "Reports"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {openId && <TelecallerDetail telecallerId={openId} />}
    </>
  );
}

function TelecallerDetail({ telecallerId }: { telecallerId: string }) {
  const [openReport, setOpenReport] = useState<string | null>(null);
  const { data: reports = [] } = useQuery({
    queryKey: ["tc-reports", telecallerId],
    queryFn: async () =>
      (await api.get<TelecallerReport[]>(`/v1/telecallers/${telecallerId}/reports`)).data,
  });
  const { data: metrics = [] } = useQuery({
    queryKey: ["tc-metrics", telecallerId],
    queryFn: async () =>
      (await api.get<TelecallerMetrics[]>(`/v1/telecallers/${telecallerId}/metrics`)).data,
  });

  const selected = reports.find((r) => r.id === openReport);

  return (
    <div className="card" style={{ marginTop: 20 }}>
      <div className="card-title">Conversion rate over time</div>
      <LineChart
        points={metrics.map((m) => ({
          label: shortWeek(m.metric_date), value: m.conversion_rate ?? 0,
        }))}
        suffix="%" maxOverride={100}
      />

      <div className="card-title" style={{ marginTop: 24 }}>Reports</div>
      {reports.length === 0 ? (
        <div className="empty">No reports generated for this telecaller yet.</div>
      ) : (
        <div className="chip-row">
          {reports.map((r) => (
            <button key={r.id} className={`chip ${openReport === r.id ? "onboarded" : "lead"}`}
                    onClick={() => setOpenReport(openReport === r.id ? null : r.id)}>
              {r.report_type} · {r.period_start}
            </button>
          ))}
        </div>
      )}
      {selected && (
        <div style={{ marginTop: 20, borderTop: "1px solid var(--line)", paddingTop: 20 }}>
          <Markdown text={selected.content} />
          {(selected.metrics?.converted_patients?.length ?? 0) > 0 && (
            <div className="chip-row" style={{ marginTop: 16 }}>
              {selected.metrics!.converted_patients!.map((p) => (
                <Link key={p.patient_id} to={`/patients/${p.patient_id}`} className="chip onboarded">
                  {p.name} · {p.patient_code}
                </Link>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
