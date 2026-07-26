import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BarChart, LineChart, ScoreBars, type Point } from "../components/Charts";
import { BrandLoader } from "../components/BrandLoader";
import type { TelecallerMetrics, TelecallerReport } from "../api/types";

// Screen 28 (§3.9.5): "after taking feedback, has my conversion ratio improved?"
// Report dates are drawn as markers on the conversion line so the answer is
// visible rather than inferred.

function shortDay(iso: string): string {
  return new Date(iso + "T00:00:00").toLocaleDateString(undefined, {
    day: "numeric", month: "short",
  });
}

export default function MyGrowth() {
  const { data: metrics = [], isLoading } = useQuery({
    queryKey: ["my-metrics"],
    queryFn: async () => (await api.get<TelecallerMetrics[]>("/v1/my/metrics")).data,
  });
  const { data: reports = [] } = useQuery({
    queryKey: ["my-reports-all"],
    queryFn: async () => (await api.get<TelecallerReport[]>("/v1/my/reports")).data,
  });

  if (isLoading) return <BrandLoader message="Loading your growth…" />;

  if (metrics.length === 0) {
    return (
      <>
        <div className="topbar"><h1 className="h1">My growth</h1></div>
        <div className="card">
          <div className="empty">
            Your graphs appear once your first daily report is generated (7 PM, Mon–Sat).
          </div>
        </div>
      </>
    );
  }

  // Only weekly reports are marked: a daily report lands every working day, so
  // marking those would draw a line under almost every point and say nothing.
  const reportDates = new Set(
    reports.filter((r) => r.report_type === "weekly").map((r) => r.period_end)
  );
  const conversion: Point[] = metrics.map((m) => ({
    label: shortDay(m.metric_date),
    value: m.conversion_rate ?? 0,
    marker: reportDates.has(m.metric_date),
  }));
  const adoption: Point[] = metrics.map((m) => ({
    label: shortDay(m.metric_date), value: m.repeated_mistake_count ?? 0,
  }));
  const callsPerDay: Point[] = metrics.map((m) => ({
    label: shortDay(m.metric_date), value: m.calls_completed ?? 0,
  }));

  const totals = metrics.reduce(
    (acc, m) => ({
      connected: acc.connected + (m.calls_connected ?? 0),
      conversions: acc.conversions + (m.conversions ?? 0),
      repeats: acc.repeats + (m.repeated_mistake_count ?? 0),
    }),
    { connected: 0, conversions: 0, repeats: 0 }
  );
  const overallRate = totals.connected
    ? Math.round((totals.conversions / totals.connected) * 1000) / 10
    : 0;
  const latestScores = [...metrics].reverse().find((m) => m.avg_scores)?.avg_scores;

  return (
    <>
      <div className="topbar">
        <h1 className="h1">My growth</h1>
        <Link to="/reports" className="btn secondary">📄 My reports</Link>
      </div>

      {/* Each tile names its own basis — "Repeated mistakes" beside "Connected
          calls" invited reading it as a per-call figure, but it is the running
          total of coaching flags, and one call can raise several. */}
      <div className="stat-grid">
        <div className="stat"><div className="n">{totals.conversions}</div><div className="l">Patients converted</div></div>
        <div className="stat" title="Conversions as a share of connected calls">
          <div className="n">{overallRate}%</div><div className="l">Of connected calls</div>
        </div>
        <div className="stat"><div className="n">{totals.connected}</div><div className="l">Connected calls</div></div>
        <div className="stat" title="Total coaching flags repeated from earlier feedback across this period. One call can raise more than one.">
          <div className="n">{totals.repeats}</div><div className="l">Repeat flags (period total)</div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-title">Conversion ratio over time</div>
        <p className="muted" style={{ fontSize: 13, marginTop: -8 }}>
          Percentage of connected calls that became clinic patients. Dashed lines mark
          each weekly report — look for the line rising after them.
        </p>
        <LineChart points={conversion} suffix="%" maxOverride={100} />
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-title">Are you acting on the feedback?</div>
        <p className="muted" style={{ fontSize: 13, marginTop: -8 }}>
          How many mistakes you repeated from earlier coaching. Trending down means
          the feedback is landing.
        </p>
        <LineChart points={adoption} color="var(--warn)" />
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-title">Calls completed per day</div>
        <BarChart points={callsPerDay} />
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-title">Latest skill scores</div>
        <ScoreBars scores={latestScores} />
      </div>
    </>
  );
}
