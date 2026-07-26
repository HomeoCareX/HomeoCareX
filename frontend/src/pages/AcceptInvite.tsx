import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, apiError } from "../api/client";
import { useAuth } from "../store/auth";

type Step = "code" | "otp" | "pin";

export default function AcceptInvite() {
  const [step, setStep] = useState<Step>("code");
  const [phone, setPhone] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [code, setCode] = useState("");
  const [otpToken, setOtpToken] = useState("");
  const [pin, setPin] = useState("");
  const [pin2, setPin2] = useState("");
  const [devCode, setDevCode] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const setSession = useAuth((s) => s.setSession);
  const nav = useNavigate();

  async function sendOtp(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const { data } = await api.post("/v1/auth/otp/send", { phone, purpose: "invite" });
      setDevCode(data.dev_code ?? null);
      setStep("otp");
    } catch (e) { setErr(apiError(e)); } finally { setBusy(false); }
  }

  async function verifyOtp(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const { data } = await api.post("/v1/auth/otp/verify", { phone, code, purpose: "invite" });
      setOtpToken(data.otp_token);
      setStep("pin");
    } catch (e) { setErr(apiError(e)); } finally { setBusy(false); }
  }

  async function finish(e: React.FormEvent) {
    e.preventDefault();
    if (pin !== pin2) { setErr("PINs do not match"); return; }
    setErr(""); setBusy(true);
    try {
      await api.post("/v1/staff/accept-invite", {
        phone, invite_code: inviteCode, otp_token: otpToken, pin,
      });
      // Activated — now log in to get a session.
      const { data } = await api.post("/v1/auth/login", { phone, pin });
      setSession(data);
      nav("/");
    } catch (e) { setErr(apiError(e)); } finally { setBusy(false); }
  }

  return (
    <div className="center-page">
      <div className="card auth-box">
        <div className="brand-title">Accept your invite</div>
        <p className="muted">Step {step === "code" ? 1 : step === "otp" ? 2 : 3} of 3</p>

        {step === "code" && (
          <form onSubmit={sendOtp}>
            <label>Mobile number *</label>
            <input className="input" value={phone} onChange={(e) => setPhone(e.target.value)} autoFocus />
            <label>Invite code *</label>
            <input className="input" value={inviteCode} onChange={(e) => setInviteCode(e.target.value)} maxLength={6} />
            {err && <div className="error">{err}</div>}
            <button className="btn block" style={{ marginTop: 18 }} disabled={busy || !phone || !inviteCode}>
              {busy ? "Sending…" : "Send OTP"}
            </button>
          </form>
        )}

        {step === "otp" && (
          <form onSubmit={verifyOtp}>
            <p>We sent a 6-digit code to <b>{phone}</b>.</p>
            {devCode && <p className="muted">Dev code: <b>{devCode}</b></p>}
            <label>Enter code</label>
            <input className="input" value={code} onChange={(e) => setCode(e.target.value)} maxLength={6} autoFocus />
            {err && <div className="error">{err}</div>}
            <button className="btn block" style={{ marginTop: 18 }} disabled={busy || code.length < 6}>Verify</button>
          </form>
        )}

        {step === "pin" && (
          <form onSubmit={finish}>
            <p>Set a 4–6 digit login PIN.</p>
            <label>PIN</label>
            <input className="input" type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)} maxLength={6} autoFocus />
            <label>Confirm PIN</label>
            <input className="input" type="password" inputMode="numeric" value={pin2} onChange={(e) => setPin2(e.target.value)} maxLength={6} />
            {err && <div className="error">{err}</div>}
            <button className="btn block" style={{ marginTop: 18 }} disabled={busy || pin.length < 4}>Activate account</button>
          </form>
        )}

        <p className="muted" style={{ textAlign: "center", marginTop: 16 }}>
          <Link to="/login">Back to login</Link>
        </p>
      </div>
    </div>
  );
}
