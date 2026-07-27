import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, apiError } from "../api/client";
import type { TokenPair } from "../api/types";
import { useAuth } from "../store/auth";

type Step = "form" | "otp" | "pin";

export default function Register() {
  const [step, setStep] = useState<Step>("form");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [devCode, setDevCode] = useState<string | null>(null);
  const [otpToken, setOtpToken] = useState("");
  const [code, setCode] = useState("");
  const [pin, setPin] = useState("");
  const [pin2, setPin2] = useState("");
  const setSession = useAuth((s) => s.setSession);
  const nav = useNavigate();

  const [f, setF] = useState({
    name: "", phone: "", case_prefix: "", city: "",
    doctor_name: "", doctor_phone: "", qualification: "",
  });
  const upd = (k: string, v: string) => setF({ ...f, [k]: v });

  async function submitForm(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      await api.post("/v1/auth/register-clinic", f);
      const { data } = await api.post("/v1/auth/otp/send", { phone: f.doctor_phone, purpose: "register" });
      setDevCode(data.dev_code ?? null);
      setStep("otp");
    } catch (e) { setErr(apiError(e)); } finally { setBusy(false); }
  }

  async function verifyOtp(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const { data } = await api.post("/v1/auth/otp/verify", { phone: f.doctor_phone, code, purpose: "register" });
      setOtpToken(data.otp_token);
      setStep("pin");
    } catch (e) { setErr(apiError(e)); } finally { setBusy(false); }
  }

  async function setPinFinal(e: React.FormEvent) {
    e.preventDefault();
    if (pin !== pin2) { setErr("PINs do not match"); return; }
    setErr(""); setBusy(true);
    try {
      const { data } = await api.post<TokenPair>("/v1/auth/pin/set", {
        phone: f.doctor_phone, otp_token: otpToken, pin,
      });
      setSession(data);
      nav("/");
    } catch (e) { setErr(apiError(e)); } finally { setBusy(false); }
  }

  return (
    <div className="center-page">
      <div className="card auth-box">
        <div className="brand-title">Register your clinic</div>
        <p className="muted">Step {step === "form" ? 1 : step === "otp" ? 2 : 3} of 3</p>

        {step === "form" && (
          <form onSubmit={submitForm}>
            <label>Clinic name *</label>
            <input className="input" maxLength={255} value={f.name} onChange={(e) => upd("name", e.target.value)} required />
            <div className="row">
              <div>
                <label>Clinic phone *</label>
                <input className="input" maxLength={15} inputMode="numeric" pattern="[0-9]*"
                  value={f.phone} onChange={(e) => upd("phone", e.target.value.replace(/\D/g, ""))} required />
              </div>
              <div>
                <label>Case prefix *</label>
                <input className="input" value={f.case_prefix} onChange={(e) => upd("case_prefix", e.target.value.toUpperCase())} placeholder="SHC" maxLength={10} required />
              </div>
            </div>
            <label>City</label>
            <input className="input" maxLength={100} value={f.city} onChange={(e) => upd("city", e.target.value)} />
            <hr style={{ margin: "20px 0", border: 0, borderTop: "1px solid var(--line)" }} />
            <p className="muted" style={{ margin: 0, fontWeight: 700 }}>Main doctor (you)</p>
            <label>Full name *</label>
            <input className="input" maxLength={100} value={f.doctor_name} onChange={(e) => upd("doctor_name", e.target.value)} required />
            <div className="row">
              <div>
                <label>Mobile (login ID) *</label>
                <input className="input" maxLength={15} inputMode="numeric" pattern="[0-9]*"
                  value={f.doctor_phone} onChange={(e) => upd("doctor_phone", e.target.value.replace(/\D/g, ""))} required />
              </div>
              <div>
                <label>Qualification</label>
                <input className="input" maxLength={100} value={f.qualification} onChange={(e) => upd("qualification", e.target.value)} placeholder="BHMS" />
              </div>
            </div>
            {err && <div className="error">{err}</div>}
            <button className="btn block" style={{ marginTop: 18 }} disabled={busy}>
              {busy ? "Creating…" : "Continue"}
            </button>
          </form>
        )}

        {step === "otp" && (
          <form onSubmit={verifyOtp}>
            <p>We sent a 6-digit code to <b>{f.doctor_phone}</b>.</p>
            {devCode && <p className="muted">Dev code: <b>{devCode}</b></p>}
            <label>Enter code</label>
            <input className="input" value={code} onChange={(e) => setCode(e.target.value)} maxLength={6} autoFocus />
            {err && <div className="error">{err}</div>}
            <button className="btn block" style={{ marginTop: 18 }} disabled={busy || code.length < 6}>Verify</button>
          </form>
        )}

        {step === "pin" && (
          <form onSubmit={setPinFinal}>
            <p>Set a 4–6 digit login PIN.</p>
            <label>PIN</label>
            <input className="input" type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)} maxLength={6} autoFocus />
            <label>Confirm PIN</label>
            <input className="input" type="password" inputMode="numeric" value={pin2} onChange={(e) => setPin2(e.target.value)} maxLength={6} />
            {err && <div className="error">{err}</div>}
            <button className="btn block" style={{ marginTop: 18 }} disabled={busy || pin.length < 4}>Finish</button>
          </form>
        )}

        <p className="muted" style={{ textAlign: "center", marginTop: 16 }}>
          Already registered? <Link to="/login">Log in</Link>
        </p>
      </div>
    </div>
  );
}
