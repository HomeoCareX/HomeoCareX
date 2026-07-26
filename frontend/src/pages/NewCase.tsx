import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiError } from "../api/client";
import type { Patient } from "../api/types";
import { useQuery } from "@tanstack/react-query";

type Mode = "idle" | "recording" | "recorded" | "uploading";

function formatTime(s: number) {
  const m = Math.floor(s / 60).toString().padStart(2, "0");
  const sec = Math.floor(s % 60).toString().padStart(2, "0");
  return `${m}:${sec}`;
}

export default function NewCase() {
  const { id: patientId } = useParams();
  const nav = useNavigate();
  const [mode, setMode] = useState<Mode>("idle");
  const [seconds, setSeconds] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const [micError, setMicError] = useState("");

  const mediaRecorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);

  const { data: patient } = useQuery({
    queryKey: ["patient", patientId],
    queryFn: async () => (await api.get<Patient>(`/v1/patients/${patientId}`)).data,
  });

  useEffect(() => () => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  async function startRecording() {
    setErr(""); setMicError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
      const mr = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      chunks.current = [];
      mr.ondataavailable = (e) => { if (e.data.size > 0) chunks.current.push(e.data); };
      mr.onstop = () => {
        const b = new Blob(chunks.current, { type: mr.mimeType || "audio/webm" });
        setBlob(b);
        setPreviewUrl(URL.createObjectURL(b));
        setMode("recorded");
        stream.getTracks().forEach((t) => t.stop());
      };
      mediaRecorder.current = mr;
      mr.start();
      setMode("recording");
      setSeconds(0);
      timerRef.current = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    } catch (e) {
      setMicError("Couldn't access the microphone. Check browser permissions, or upload a recording file instead.");
    }
  }

  function stopRecording() {
    mediaRecorder.current?.stop();
    if (timerRef.current) { window.clearInterval(timerRef.current); timerRef.current = null; }
  }

  function onFileChosen(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    setBlob(f);
    setPreviewUrl(URL.createObjectURL(f));
    setMode("recorded");
  }

  function reset() {
    setBlob(null);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setMode("idle");
    setSeconds(0);
  }

  async function submit() {
    if (!blob || !patientId) return;
    setMode("uploading");
    setErr("");
    try {
      const { data: caseRow } = await api.post(`/v1/patients/${patientId}/cases`, {});
      const form = new FormData();
      const ext = blob instanceof File ? blob.name : "recording.webm";
      form.append("file", blob, ext);
      await api.post(`/v1/cases/${caseRow.id}/media`, form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      nav(`/cases/${caseRow.id}`);
    } catch (e) {
      setErr(apiError(e));
      setMode("recorded");
    }
  }

  return (
    <>
      <div className="topbar">
        <div>
          <Link to={`/patients/${patientId}`} className="muted">← {patient ? `${patient.first_name} ${patient.last_name ?? ""}` : "Patient"}</Link>
          <h1 className="h1" style={{ marginTop: 6 }}>New case</h1>
        </div>
      </div>

      <div className="card" style={{ maxWidth: 560 }}>
        <p className="muted" style={{ marginTop: 0 }}>
          Record the consultation, or upload an existing recording. It will be transcribed
          (Gujarati) and analyzed for homeopathic remedy suggestions automatically.
        </p>

        <div className="recorder">
          {mode === "idle" && (
            <>
              <button className="btn record-btn" onClick={startRecording}>🎙️ Start recording</button>
              {micError && <div className="error">{micError}</div>}
              <div className="or-divider">or</div>
              <label className="btn secondary block" style={{ cursor: "pointer" }}>
                ⬆️ Upload a recording file
                <input type="file" accept="audio/*,video/*" hidden onChange={onFileChosen} />
              </label>
            </>
          )}

          {mode === "recording" && (
            <div className="recording-live">
              <div className="pulse-dot" />
              <div className="timer">{formatTime(seconds)}</div>
              <button className="btn danger" onClick={stopRecording}>⏹ Stop recording</button>
            </div>
          )}

          {(mode === "recorded" || mode === "uploading") && previewUrl && (
            <div>
              <audio controls src={previewUrl} style={{ width: "100%" }} />
              {err && <div className="error">{err}</div>}
              <div className="row" style={{ marginTop: 16 }}>
                <button className="btn secondary" onClick={reset} disabled={mode === "uploading"}>Discard & retry</button>
                <button className="btn" onClick={submit} disabled={mode === "uploading"}>
                  {mode === "uploading" ? "Uploading…" : "Analyze recording"}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
