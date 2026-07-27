import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, apiError } from "../api/client";
import type { TokenPair } from "../api/types";
import { useAuth } from "../store/auth";

const FEATURES = [
  { icon: "🎙️", text: "Record consultations, get Gujarati transcripts automatically" },
  { icon: "🧬", text: "AI-suggested remedies with rubrics, backed by your knowledge base" },
  { icon: "✅", text: "Every case reviewed and signed off before it's final" },
];

export default function Login() {
  const [phone, setPhone] = useState("");
  const [pin, setPin] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const setSession = useAuth((s) => s.setSession);
  const nav = useNavigate();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      const { data } = await api.post<TokenPair>("/v1/auth/login", { phone, pin });
      setSession(data);
      nav("/");
    } catch (e) {
      setErr(apiError(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-screen">
      <div className="auth-brand-panel">
        <div className="auth-brand-inner">
          <div className="brand-title" style={{ fontSize: 28 }}>
            Homeo<span>Clinic</span> AI
          </div>
          <p className="auth-tagline">
            Gujarati-first AI case-taking for homeopathy clinics — from first call to
            finished prescription.
          </p>
          <ul className="auth-feature-list">
            {FEATURES.map((f) => (
              <li key={f.text}>
                <span className="auth-feature-icon">{f.icon}</span>
                <span>{f.text}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="auth-form-panel">
        <form className="auth-box" onSubmit={submit}>
          <h1 className="auth-form-title">Welcome back</h1>
          <p className="muted" style={{ marginTop: 4 }}>Sign in to your clinic account.</p>

          <label>Mobile number</label>
          <input className="input" maxLength={15} value={phone}
            onChange={(e) => setPhone(e.target.value.replace(/\D/g, ""))}
            placeholder="9825011111" autoFocus inputMode="numeric" />
          <label>PIN</label>
          <input className="input" type="password" inputMode="numeric" value={pin}
            onChange={(e) => setPin(e.target.value)} placeholder="••••" maxLength={6} />
          {err && <div className="error">{err}</div>}
          <button className="btn block" style={{ marginTop: 18 }} disabled={busy || !phone || pin.length < 4}>
            {busy ? "Signing in…" : "Log in"}
          </button>

          <div className="auth-links">
            <span className="muted">New clinic? <Link to="/register">Register here</Link></span>
            <span className="muted">Staff member? <Link to="/accept-invite">Accept an invite</Link></span>
          </div>
        </form>
      </div>
    </div>
  );
}
