import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { OUTCOME_LABELS, type CallAnalysisT, type CallDetail as CallDetailT, type Patient } from "../api/types";

const ACTIVE = new Set(["none", "pending", "transcribing", "analyzing"]);
const SCORE_LABELS: Record<string, string> = {
  opening: "Opening", listening: "Listening", empathy: "Empathy",
  objection_handling: "Objection handling", closing: "Closing",
};

export default function CallDetail() {
  const { id } = useParams();
  const [audioUrl, setAudioUrl] = useState<string | null>(null);

  const { data: call, isLoading, refetch } = useQuery({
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
    // Keyed off has_recording rather than processing_status: a freshly uploaded
    // file is playable while it is still queued for analysis.
    if (call?.has_recording) {
      api.get(`/v1/calls/${id}/recording/file`, { responseType: "blob" }).then((r) => {
        const url = URL.createObjectURL(r.data);
        revoke = url;
        setAudioUrl(url);
      }).catch(() => {});
    } else {
      setAudioUrl(null);
    }
    return () => { if (revoke) URL.revokeObjectURL(revoke); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [call?.id, call?.has_recording]);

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

      {/* The mock transcript is realistic Gujarati dialogue, so a small chip is
          not enough — without this the placeholder reads as the real call. */}
      {call.ai_mock_mode && call.has_recording && (
        <div className="card" style={{ marginTop: 16, borderLeft: "4px solid var(--warn)" }}>
          <b>⚠️ This is sample text, not your recording</b>
          <p className="muted" style={{ marginBottom: 0 }}>
            No AI key is configured, so the transcript and coaching below are a fixed
            placeholder — identical for every call, whatever the audio says. Your
            uploaded audio is stored safely and still playable above. Set
            <code> GROQ_API_KEY</code> in <code>docker-compose.yml</code>, restart the
            backend, then press <b>Re-run analysis</b> to transcribe the real call.
          </p>
        </div>
      )}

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

      <RecordingCard call={call} audioUrl={audioUrl} onChanged={() => refetch()} />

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

          <TranscriptCard analysis={a} />
        </>
      )}
    </>
  );
}

/** Segment list when the transcriber returned timings, plain text otherwise.
 *
 * Whisper does not diarise, so a real transcript arrives with empty speaker
 * fields and sometimes with no segments at all — keying the card off `segments`
 * alone hid the full transcript that was sitting in `transcript` all along.
 */
function TranscriptCard({ analysis }: { analysis: CallAnalysisT }) {
  const segments = analysis.segments ?? [];
  const hasSpeakers = segments.some((s) => s.speaker?.trim());
  const text = analysis.transcript?.trim();
  if (!segments.length && !text) return null;

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-title">Transcript</div>
      {segments.length > 0 ? (
        <div className="transcript-segments">
          {segments.map((s, i) => (
            <div key={i} className="segment">
              {hasSpeakers && <span className="speaker">{s.speaker || "—"}</span>}
              <span className="text">{s.text}</span>
            </div>
          ))}
        </div>
      ) : (
        <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.7 }}>{text}</div>
      )}
      <div className="muted" style={{ fontSize: 12, marginTop: 12 }}>
        {segments.length > 0 && `${segments.length} segments · `}
        {(text ?? "").length.toLocaleString()} characters
      </div>
    </div>
  );
}

/** Player when a recording exists, uploader when it doesn't, plus a re-run. */
function RecordingCard({
  call, audioUrl, onChanged,
}: { call: CallDetailT; audioUrl: string | null; onChanged: () => void }) {
  const [err, setErr] = useState("");
  const busy = ACTIVE.has(call.processing_status) && call.processing_status !== "none";

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return (await api.post(`/v1/calls/${call.id}/recording`, form, {
        headers: { "Content-Type": "multipart/form-data" },
      })).data;
    },
    onSuccess: () => { setErr(""); onChanged(); },
    onError: (e) => setErr(apiError(e)),
  });

  const reanalyse = useMutation({
    mutationFn: async () => (await api.post(`/v1/calls/${call.id}/reanalyse`)).data,
    onSuccess: () => { setErr(""); onChanged(); },
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-title">Recording</div>

      {audioUrl ? (
        <audio controls src={audioUrl} style={{ width: "100%" }} />
      ) : call.has_recording ? (
        <p className="muted" style={{ marginTop: 0 }}>Loading audio…</p>
      ) : (
        <p className="muted" style={{ marginTop: 0 }}>
          No recording on this call yet. Upload one to get AI coaching.
        </p>
      )}

      <div style={{ display: "flex", alignItems: "center", gap: 10, marginTop: 12, flexWrap: "wrap" }}>
        <label className="btn secondary" style={{ cursor: busy ? "not-allowed" : "pointer", display: "inline-flex" }}>
          {upload.isPending
            ? "Uploading…"
            : call.has_recording ? "⬆️ Replace recording" : "⬆️ Upload recording"}
          <input type="file" accept="audio/*" hidden disabled={upload.isPending || busy}
            onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); }} />
        </label>

        {call.has_recording && (
          <button className="btn secondary" disabled={reanalyse.isPending || busy}
            onClick={() => reanalyse.mutate()}>
            {reanalyse.isPending ? "Queuing…" : "🔄 Re-run analysis"}
          </button>
        )}
        {busy && <span className="muted" style={{ fontSize: 13 }}>Analysis in progress…</span>}
      </div>

      {call.ai_mock_mode && call.has_recording && (
        <p className="muted" style={{ fontSize: 12, marginTop: 10, marginBottom: 0 }}>
          Running in mock mode — set GROQ_API_KEY, then re-run to transcribe the real audio.
        </p>
      )}
      {err && <div className="error" style={{ marginTop: 8 }}>{err}</div>}
    </div>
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
