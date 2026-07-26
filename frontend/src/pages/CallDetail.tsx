import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { OUTCOME_LABELS, type CallDetail as CallDetailT, type Patient } from "../api/types";

const ACTIVE = new Set(["none", "pending", "transcribing", "analyzing"]);
const SCORE_LABELS: Record<string, string> = {
  opening: "Opening", listening: "Listening", empathy: "Empathy",
  objection_handling: "Objection handling", closing: "Closing",
};

export default function CallDetail() {
  const { id } = useParams();
  const [audioUrl, setAudioUrl] = useState<string | null>(null);

  const { data: call, isLoading } = useQuery({
    queryKey: ["call", id],
    queryFn: async () => (await api.get<CallDetailT>(`/v1/calls/${id}`)).data,
    refetchInterval: (q) => (q.state.data && ACTIVE.has(q.state.data.processing_status) ? 2000 : false),
  });

  const { data: patient } = useQuery({
    queryKey: ["patient", call?.patient_id],
    queryFn: async () => (await api.get<Patient>(`/v1/patients/${call!.patient_id}`)).data,
    enabled: !!call?.patient_id,
  });

  useEffect(() => {
    let revoke: string | null = null;
    if (call && call.processing_status !== "none") {
      api.get(`/v1/calls/${id}/recording/file`, { responseType: "blob" }).then((r) => {
        const url = URL.createObjectURL(r.data);
        revoke = url;
        setAudioUrl(url);
      }).catch(() => {});
    }
    return () => { if (revoke) URL.revokeObjectURL(revoke); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [call?.id]);

  if (isLoading) return <BrandLoader message="Loading call…" />;
  if (!call) return <div className="empty">Call not found.</div>;

  const a = call.analysis;

  return (
    <>
      <div className="topbar">
        <div>
          <Link to={`/leads/${call.patient_id}`} className="muted">
            ← {patient ? `${patient.first_name} ${patient.last_name ?? ""}` : "Lead"}
          </Link>
          <h1 className="h1" style={{ marginTop: 6 }}>Call coaching</h1>
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
            <span className="chip lead">{OUTCOME_LABELS[call.outcome] ?? call.outcome}</span>
            {call.onboarding_decision && (
              <span className={`chip ${call.onboarding_decision === "yes" ? "onboarded" : "not_interested"}`}>
                {call.onboarding_decision === "yes" ? "Converted ✓" : call.onboarding_decision}
              </span>
            )}
            {call.ai_mock_mode && <span className="chip mock">mock AI</span>}
          </div>
        </div>
      </div>

      {call.decision_note && (
        <div className="card"><b>Telecaller's note:</b> {call.decision_note}</div>
      )}

      {ACTIVE.has(call.processing_status) && call.processing_status !== "none" && (
        <div className="card" style={{ marginTop: 16 }}>
          <BrandLoader compact message="Coaching your call…" sub="Scoring communication, spotting what worked and what didn't." />
        </div>
      )}

      {call.processing_status === "failed" && (
        <div className="card" style={{ marginTop: 16, borderColor: "var(--danger)" }}>
          <b style={{ color: "var(--danger)" }}>Analysis failed</b>
          <p className="muted">{call.error_message}</p>
        </div>
      )}

      {audioUrl && (
        <div className="card" style={{ marginTop: 16 }}>
          <b>Recording</b>
          <audio controls src={audioUrl} style={{ width: "100%", marginTop: 10 }} />
        </div>
      )}

      {a && (
        <>
          <div className="card" style={{ marginTop: 16 }}>
            <div className="card-title">Communication scores</div>
            <div className="score-grid">
              {Object.entries(a.scores ?? {}).map(([k, v]) => (
                <div key={k} className="score-tile">
                  <div className="score-num">{v}</div>
                  <div className="score-label">{SCORE_LABELS[k] ?? k}</div>
                </div>
              ))}
            </div>
            {a.conversion_prediction && (
              <div style={{ marginTop: 16 }}>
                <b>Conversion likelihood:</b>{" "}
                <span className={`chip ${a.conversion_prediction === "high" ? "onboarded" : a.conversion_prediction === "low" ? "not_interested" : "lead"}`}>
                  {a.conversion_prediction}
                </span>
                {a.conversion_reason && <div className="muted" style={{ marginTop: 4 }}>{a.conversion_reason}</div>}
              </div>
            )}
          </div>

          {a.good_moments && a.good_moments.length > 0 && (
            <CoachCard title="👍 What worked" items={a.good_moments} cls="coach-good"
              render={(m: any) => <>“{m.quote}” — <span className="muted">{m.why}</span></>} />
          )}
          {a.game_changer_lines && a.game_changer_lines.length > 0 && (
            <CoachCard title="⭐ Game-changer lines" items={a.game_changer_lines} cls="coach-star"
              render={(m: any) => <>“{m.quote}” — <span className="muted">{m.effect}</span></>} />
          )}
          {a.mistakes && a.mistakes.length > 0 && (
            <CoachCard title="⚠️ Mistakes to fix" items={a.mistakes} cls="coach-bad"
              render={(m: any) => (
                <>“{m.quote}” — <span className="muted">{m.what_went_wrong}</span>
                  {m.better_line && <div className="coach-better">Try instead: “{m.better_line}”</div>}
                </>
              )} />
          )}
          {a.missed_opportunities && a.missed_opportunities.length > 0 && (
            <CoachCard title="💡 Missed opportunities" items={a.missed_opportunities} cls="coach-miss"
              render={(m: any) => <>“{m.quote}” — <span className="muted">{m.what_was_missed}</span></>} />
          )}

          {a.segments && a.segments.length > 0 && (
            <div className="card" style={{ marginTop: 16 }}>
              <div className="card-title">Transcript</div>
              <div className="transcript-segments">
                {a.segments.map((s, i) => (
                  <div key={i} className="segment">
                    <span className="speaker">{s.speaker || "—"}</span>
                    <span className="text">{s.text}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}

function CoachCard({ title, items, cls, render }: { title: string; items: any[]; cls: string; render: (item: any) => React.ReactNode }) {
  return (
    <div className={`card coach-card ${cls}`} style={{ marginTop: 16 }}>
      <div className="card-title">{title}</div>
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {items.map((item, i) => <div key={i} className="coach-item">{render(item)}</div>)}
      </div>
    </div>
  );
}
