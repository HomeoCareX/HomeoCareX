import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { UserAvatar } from "../components/UserAvatar";
import { ROLE_LABELS, type Me } from "../api/types";
import { useAuth } from "../store/auth";

const SHOWS_CLINICAL_FIELDS = new Set(["main_doctor", "senior_doctor", "assistant_doctor"]);
const TABS = [
  { key: "profile", label: "Profile" },
  { key: "security", label: "Security" },
] as const;

export default function Profile() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "security" ? "security" : "profile";

  const { data: me, isLoading, error } = useQuery({
    queryKey: ["me"],
    queryFn: async () => (await api.get<Me>("/v1/me")).data,
  });

  if (isLoading) return <BrandLoader message="Loading your profile…" />;
  // Without this the spinner never stops when the request fails.
  if (error || !me)
    return <div className="empty">{error ? apiError(error) : "Could not load your profile."}</div>;

  return (
    <>
      <div className="topbar">
        <div className="profile-header">
          <AvatarUploader me={me} />
          <div>
            <h1 className="h1">{me.name}</h1>
            <div className="muted">{ROLE_LABELS[me.role] ?? me.role} · {me.clinic_name}</div>
          </div>
        </div>
      </div>

      <div className="tabs">
        {TABS.map((t) => (
          <button
            key={t.key}
            className={`tab-btn ${tab === t.key ? "active" : ""}`}
            onClick={() => setParams(t.key === "profile" ? {} : { tab: t.key })}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "profile" ? <ProfileTab me={me} /> : <SecurityTab me={me} />}
    </>
  );
}

const MAX_PHOTO_BYTES = 5 * 1024 * 1024;
const ALLOWED_PHOTO_TYPES = new Set(["image/jpeg", "image/png", "image/webp", "image/gif"]);

function AvatarUploader({ me }: { me: Me }) {
  const qc = useQueryClient();
  const bumpAvatarVersion = useAuth((s) => s.bumpAvatarVersion);
  const avatarVersion = useAuth((s) => s.avatarVersion);
  const inputRef = useRef<HTMLInputElement>(null);
  const [err, setErr] = useState("");

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return (await api.post("/v1/me/photo", form, {
        headers: { "Content-Type": "multipart/form-data" },
      })).data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["me"] });
      bumpAvatarVersion();
      setErr("");
    },
    onError: (e) => setErr(apiError(e)),
  });

  const remove = useMutation({
    mutationFn: async () => (await api.delete("/v1/me/photo")).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["me"] });
      bumpAvatarVersion();
      setErr("");
    },
    onError: (e) => setErr(apiError(e)),
  });

  function onFileChosen(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (!ALLOWED_PHOTO_TYPES.has(file.type)) {
      setErr("Photo must be a JPEG, PNG, WEBP, or GIF image");
      return;
    }
    if (file.size > MAX_PHOTO_BYTES) {
      setErr("Photo must be under 5 MB");
      return;
    }
    upload.mutate(file);
  }

  const busy = upload.isPending || remove.isPending;

  return (
    <div>
      <div className="avatar-uploader">
        <UserAvatar userId={me.id} name={me.name} size={76} version={avatarVersion} className="avatar-xl" />
        <button
          type="button"
          className="avatar-uploader-badge"
          onClick={() => inputRef.current?.click()}
          disabled={busy}
          title="Change photo"
          aria-label="Change photo"
        >
          📷
        </button>
        <input ref={inputRef} type="file" accept="image/jpeg,image/png,image/webp,image/gif" hidden onChange={onFileChosen} />
      </div>
      {busy && <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>{upload.isPending ? "Uploading…" : "Removing…"}</div>}
      {me.photo_url && !busy && (
        <button type="button" className="avatar-remove-link" onClick={() => remove.mutate()}>
          Remove photo
        </button>
      )}
      {err && <div className="error" style={{ maxWidth: 200 }}>{err}</div>}
    </div>
  );
}

function ProfileTab({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [savedMsg, setSavedMsg] = useState(false);
  const [err, setErr] = useState("");
  const [f, setF] = useState({ name: "", email: "", qualification: "", specialization: "", council_reg_no: "" });

  useEffect(() => {
    setF({
      name: me.name, email: me.email ?? "", qualification: me.qualification ?? "",
      specialization: me.specialization ?? "", council_reg_no: me.council_reg_no ?? "",
    });
  }, [me]);

  const save = useMutation({
    mutationFn: async () => (await api.patch("/v1/me", f)).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["me"] });
      setSavedMsg(true);
      setErr("");
      setTimeout(() => setSavedMsg(false), 2500);
    },
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <div className="card" style={{ maxWidth: 560 }}>
      <div className="card-title">Your details</div>
      <label>Full name</label>
      <input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      <label>Email</label>
      <input className="input" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} placeholder="you@clinic.com" />
      <label>Mobile (login ID)</label>
      <input className="input" value={me.phone} disabled title="Contact the main doctor to change your mobile number" />

      {SHOWS_CLINICAL_FIELDS.has(me.role) && (
        <>
          <label>Qualification</label>
          <input className="input" value={f.qualification} onChange={(e) => setF({ ...f, qualification: e.target.value })} placeholder="BHMS" />
          <label>Specialization</label>
          <input className="input" value={f.specialization} onChange={(e) => setF({ ...f, specialization: e.target.value })} />
          <label>Council registration no.</label>
          <input className="input" value={f.council_reg_no} onChange={(e) => setF({ ...f, council_reg_no: e.target.value })} />
        </>
      )}

      {err && <div className="error">{err}</div>}
      {savedMsg && <div className="saved-toast">✓ Saved</div>}
      <button className="btn" style={{ marginTop: 16 }} disabled={save.isPending || !f.name} onClick={() => save.mutate()}>
        {save.isPending ? "Saving…" : "Save changes"}
      </button>
    </div>
  );
}

function SecurityTab({ me }: { me: Me }) {
  return (
    <div style={{ display: "grid", gap: 20, maxWidth: 560 }}>
      <ChangePinCard />
      <div className="card">
        <div className="card-title">Session</div>
        <p className="muted" style={{ marginTop: 0 }}>
          Signed in as <b>{me.phone}</b>
          {me.last_login_at && <> · last login {new Date(me.last_login_at).toLocaleString()}</>}
        </p>
        <LogoutButton />
      </div>
    </div>
  );
}

function LogoutButton() {
  const logout = useAuth((s) => s.logout);
  const nav = useNavigate();
  return (
    <button className="btn secondary" onClick={() => { logout(); nav("/login"); }}>
      Log out of this device
    </button>
  );
}

function ChangePinCard() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);

  const change = useMutation({
    mutationFn: async () => api.post("/v1/me/change-pin", { current_pin: current, new_pin: next }),
    onSuccess: () => {
      setOk(true); setErr("");
      setCurrent(""); setNext(""); setConfirm("");
      setTimeout(() => setOk(false), 2500);
    },
    onError: (e) => setErr(apiError(e)),
  });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (next !== confirm) { setErr("New PINs do not match"); return; }
    if (next.length < 4) { setErr("PIN must be at least 4 digits"); return; }
    setErr("");
    change.mutate();
  }

  return (
    <form className="card" onSubmit={submit}>
      <div className="card-title">Change PIN</div>
      <label>Current PIN</label>
      <input className="input" type="password" inputMode="numeric" maxLength={6} value={current} onChange={(e) => setCurrent(e.target.value)} />
      <label>New PIN</label>
      <input className="input" type="password" inputMode="numeric" maxLength={6} value={next} onChange={(e) => setNext(e.target.value)} />
      <label>Confirm new PIN</label>
      <input className="input" type="password" inputMode="numeric" maxLength={6} value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      {err && <div className="error">{err}</div>}
      {ok && <div className="saved-toast">✓ PIN updated</div>}
      <button className="btn" style={{ marginTop: 16 }} disabled={change.isPending || !current || next.length < 4}>
        {change.isPending ? "Updating…" : "Update PIN"}
      </button>
    </form>
  );
}
