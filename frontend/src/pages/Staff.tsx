import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import { ROLE_LABELS, type User } from "../api/types";

const ASSIGNABLE = ["senior_doctor", "assistant_doctor", "telecaller", "receptionist"];

export default function Staff() {
  const [showAdd, setShowAdd] = useState(false);
  const qc = useQueryClient();
  const { data: staff = [], isLoading } = useQuery({
    queryKey: ["staff"],
    queryFn: async () => (await api.get<User[]>("/v1/staff")).data,
  });

  const toggle = useMutation({
    mutationFn: async (u: User) => api.patch(`/v1/staff/${u.id}`, { is_active: !u.is_active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["staff"] }),
  });

  return (
    <>
      <div className="topbar">
        <h1 className="h1">Staff</h1>
        <button className="btn" onClick={() => setShowAdd(true)}>+ Add staff member</button>
      </div>

      <div className="card">
       {isLoading ? <BrandLoader compact message="Loading staff…" /> : (
        <div className="table-scroll">
        <table>
          <thead><tr><th>Name</th><th>Role</th><th>Phone</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {staff.map((u) => (
              <tr key={u.id}>
                <td><b>{u.name}</b></td>
                <td>{ROLE_LABELS[u.role] ?? u.role}</td>
                <td className="muted">{u.phone}</td>
                <td>
                  {u.invite_pending
                    ? <span className="chip lead">invited</span>
                    : u.is_active
                      ? <span className="chip active">active</span>
                      : <span className="chip not_interested">inactive</span>}
                </td>
                <td style={{ textAlign: "right" }}>
                  {/* A pending invite has no PIN yet — "Reactivate" would claim
                      to enable an account that still cannot log in. */}
                  {u.invite_pending ? (
                    <span className="muted" style={{ fontSize: 13 }}>waiting for them to accept</span>
                  ) : u.role !== "main_doctor" && (
                    <button className="btn secondary" onClick={() => toggle.mutate(u)}>
                      {u.is_active ? "Deactivate" : "Reactivate"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
       )}
      </div>

      {showAdd && <InviteModal onClose={() => setShowAdd(false)} onSaved={() => { setShowAdd(false); qc.invalidateQueries({ queryKey: ["staff"] }); }} />}
    </>
  );
}

function InviteModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ name: "", phone: "", role: "assistant_doctor", specialization: "" });
  const [err, setErr] = useState("");
  const [invite, setInvite] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: async () => (await api.post("/v1/staff/invite", f)).data,
    onSuccess: (d) => setInvite(d.dev_invite_code ?? "sent"),
    onError: (e) => setErr(apiError(e)),
  });

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2 style={{ marginTop: 0 }}>Add staff member</h2>
        {invite ? (
          <div>
            <p>Invite created for <b>{f.name}</b>. They open the app, enter their mobile and this code, verify OTP, and set a PIN.</p>
            <p>Invite code (dev): <b style={{ fontSize: 20 }}>{invite}</b></p>
            <button className="btn block" onClick={onSaved}>Done</button>
          </div>
        ) : (
          <>
            <label>Full name *</label>
            <input className="input" maxLength={100} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <label>Mobile * <span className="muted" style={{fontSize:11}}>(digits only)</span></label>
            <input className="input" maxLength={15} inputMode="numeric" pattern="[0-9]*"
              value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value.replace(/\D/g, "") })} />
            {f.phone && !/^\d{10,15}$/.test(f.phone) && <span style={{color:"var(--danger)",fontSize:12}}>10-15 digits required</span>}
            <label>Role *</label>
            <select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
              {ASSIGNABLE.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
            </select>
            <label>Specialization</label>
            <input className="input" maxLength={200} value={f.specialization} onChange={(e) => setF({ ...f, specialization: e.target.value })} />
            {err && <div className="error">{err}</div>}
            <div className="row" style={{ marginTop: 20 }}>
              <button className="btn secondary" onClick={onClose}>Cancel</button>
              <button className="btn" disabled={!f.name || !f.phone || !/^\d{10,15}$/.test(f.phone) || save.isPending} onClick={() => save.mutate()}>
                {save.isPending ? "Inviting…" : "Send invite"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
