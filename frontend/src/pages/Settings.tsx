import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiError } from "../api/client";
import { BrandLoader } from "../components/BrandLoader";
import type { AiPromptTemplate, AiSettings, Clinic } from "../api/types";

type Tab = "clinic" | "ai" | "templates";

export default function Settings() {
  const [tab, setTab] = useState<Tab>("clinic");
  return (
    <>
      <div className="topbar"><h1 className="h1">Settings</h1></div>
      <div className="chip-row" style={{ marginBottom: 16 }}>
        {(["clinic", "ai", "templates"] as Tab[]).map((t) => (
          <button key={t} className={`chip ${tab === t ? "onboarded" : "lead"}`}
                  onClick={() => setTab(t)}>
            {t === "clinic" ? "Clinic profile" : t === "ai" ? "AI settings" : "Prompt templates"}
          </button>
        ))}
      </div>
      {tab === "clinic" && <ClinicTab />}
      {tab === "ai" && <AiTab />}
      {tab === "templates" && <TemplatesTab />}
    </>
  );
}

function ClinicTab() {
  const qc = useQueryClient();
  const { data: clinic, isLoading } = useQuery({
    queryKey: ["clinic"],
    queryFn: async () => (await api.get<Clinic>("/v1/clinic")).data,
  });
  const [form, setForm] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");

  const save = useMutation({
    mutationFn: async () => {
      const payload: Record<string, string> = {};
      for (const [k, v] of Object.entries(form)) {
        if (v !== ((clinic as any)?.[k] ?? "")) payload[k] = v;
      }
      return (await api.put<Clinic>("/v1/clinic", payload)).data;
    },
    onSuccess: () => { setMsg("Saved"); qc.invalidateQueries({ queryKey: ["clinic"] }); },
    onError: (e) => setMsg(apiError(e)),
  });

  if (isLoading || !clinic) return <BrandLoader message="Loading clinic..." />;

  const limits: Record<string, number> = { name: 255, phone: 15, email: 255, address: 500, city: 100, state: 100, pincode: 10, registration_no: 100 };

  const field = (label: string, key: keyof Clinic) => (
    <label className="field" key={key}>
      <span className="field-label">{label}</span>
      <input className="input" maxLength={limits[key] ?? 255}
             value={form[key] ?? (clinic[key] as string ?? "")}
             onChange={(e) => {
               const v = key === "phone" ? e.target.value.replace(/\D/g, "") : e.target.value;
               setForm({ ...form, [key]: v });
             }} />
    </label>
  );

  return (
    <div className="card">
      <div className="card-title">Clinic profile</div>
      <div className="form-grid">
        {field("Clinic name", "name")}
        {field("Phone", "phone")}
        {field("Email", "email")}
        {field("Address", "address")}
        {field("City", "city")}
        {field("State", "state")}
        {field("Pincode", "pincode")}
        {field("Registration No.", "registration_no")}
      </div>
      <div style={{ marginTop: 16, display: "flex", gap: 12, alignItems: "center" }}>
        <button className="btn primary" disabled={save.isPending} onClick={() => save.mutate()}>
          Save changes
        </button>
        {msg && <span className="muted">{msg}</span>}
      </div>
      <div className="muted" style={{ marginTop: 12 }}>
        Case prefix: <b>{clinic.case_prefix}</b> &middot; Plan: <b>{clinic.subscription_plan}</b>
      </div>
    </div>
  );
}

function AiTab() {
  const qc = useQueryClient();
  const { data: settings, isLoading } = useQuery({
    queryKey: ["ai-settings"],
    queryFn: async () => (await api.get<AiSettings>("/v1/ai/settings")).data,
  });
  const [form, setForm] = useState<Partial<AiSettings>>({});
  const [msg, setMsg] = useState("");

  const save = useMutation({
    mutationFn: async () => (await api.put<AiSettings>("/v1/ai/settings", form)).data,
    onSuccess: () => { setMsg("Saved"); setForm({}); qc.invalidateQueries({ queryKey: ["ai-settings"] }); },
    onError: (e) => setMsg(apiError(e)),
  });

  if (isLoading || !settings) return <BrandLoader message="Loading AI settings..." />;

  const val = <K extends keyof AiSettings>(key: K) => (form[key] ?? settings[key]) as AiSettings[K];

  return (
    <div className="card">
      <div className="card-title">AI configuration</div>
      <div className="form-grid">
        <label className="field">
          <span className="field-label">Output language</span>
          <select className="input" value={val("output_language")}
                  onChange={(e) => setForm({ ...form, output_language: e.target.value })}>
            <option value="en">English</option>
            <option value="gu">Gujarati</option>
            <option value="hi">Hindi</option>
          </select>
        </label>
        <label className="field">
          <span className="field-label">Max regenerations per case</span>
          <input className="input" type="number" min={1} max={10}
                 value={val("max_regenerations")}
                 onChange={(e) => setForm({ ...form, max_regenerations: +e.target.value })} />
        </label>
        <label className="field">
          <span className="field-label">Model tier</span>
          <select className="input" value={val("model_tier")}
                  onChange={(e) => setForm({ ...form, model_tier: e.target.value })}>
            <option value="free">Free (Groq Llama)</option>
            <option value="pro">Pro</option>
          </select>
        </label>
        <label className="field">
          <span className="field-label">Monthly token budget</span>
          <input className="input" type="number" min={0}
                 value={val("monthly_token_budget") ?? ""}
                 onChange={(e) => setForm({ ...form, monthly_token_budget: e.target.value ? +e.target.value : undefined })} />
        </label>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <input type="checkbox" checked={val("rag_enabled") as boolean}
                 onChange={(e) => setForm({ ...form, rag_enabled: e.target.checked })} />
          <span className="field-label" style={{ marginBottom: 0 }}>Enable knowledge-base (RAG)</span>
        </label>
        {val("rag_enabled") && (
          <label className="field">
            <span className="field-label">RAG top-K results</span>
            <input className="input" type="number" min={1} max={50}
                   value={val("rag_top_k")}
                   onChange={(e) => setForm({ ...form, rag_top_k: +e.target.value })} />
          </label>
        )}
      </div>
      <div style={{ marginTop: 16, display: "flex", gap: 12, alignItems: "center" }}>
        <button className="btn primary" disabled={save.isPending} onClick={() => save.mutate()}>
          Save AI settings
        </button>
        {msg && <span className="muted">{msg}</span>}
      </div>
    </div>
  );
}

function TemplatesTab() {
  const qc = useQueryClient();
  const { data: templates = [], isLoading } = useQuery({
    queryKey: ["ai-templates"],
    queryFn: async () => (await api.get<AiPromptTemplate[]>("/v1/ai/prompt-templates")).data,
  });
  const [editing, setEditing] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", prompt_type: "analysis", content: "", is_default: false });
  const [msg, setMsg] = useState("");

  const create = useMutation({
    mutationFn: async () => (await api.post<AiPromptTemplate>("/v1/ai/prompt-templates", form)).data,
    onSuccess: () => { setCreating(false); setMsg("Created"); qc.invalidateQueries({ queryKey: ["ai-templates"] }); },
    onError: (e) => setMsg(apiError(e)),
  });

  const update = useMutation({
    mutationFn: async ({ id, patch }: { id: string; patch: Record<string, unknown> }) =>
      (await api.patch<AiPromptTemplate>(`/v1/ai/prompt-templates/${id}`, patch)).data,
    onSuccess: () => { setEditing(null); setMsg("Updated"); qc.invalidateQueries({ queryKey: ["ai-templates"] }); },
    onError: (e) => setMsg(apiError(e)),
  });

  if (isLoading) return <BrandLoader message="Loading templates..." />;

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div className="card-title">Prompt templates</div>
        <button className="btn secondary" onClick={() => { setCreating(true); setEditing(null); }}>
          + New template
        </button>
      </div>
      {msg && <div className="muted" style={{ marginBottom: 8 }}>{msg}</div>}

      {creating && (
        <div style={{ border: "1px solid var(--line)", borderRadius: 8, padding: 16, marginBottom: 16 }}>
          <div className="form-grid">
            <label className="field">
              <span className="field-label">Name</span>
              <input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </label>
            <label className="field">
              <span className="field-label">Type</span>
              <select className="input" value={form.prompt_type}
                      onChange={(e) => setForm({ ...form, prompt_type: e.target.value })}>
                <option value="analysis">Analysis</option>
                <option value="coaching">Coaching</option>
              </select>
            </label>
          </div>
          <label className="field" style={{ marginTop: 8 }}>
            <span className="field-label">Prompt content</span>
            <textarea className="input" rows={6} value={form.content}
                      onChange={(e) => setForm({ ...form, content: e.target.value })} />
          </label>
          <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <input type="checkbox" checked={form.is_default}
                   onChange={(e) => setForm({ ...form, is_default: e.target.checked })} />
            <span className="field-label" style={{ marginBottom: 0 }}>Set as default</span>
          </label>
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button className="btn primary" disabled={create.isPending} onClick={() => create.mutate()}>Create</button>
            <button className="btn secondary" onClick={() => setCreating(false)}>Cancel</button>
          </div>
        </div>
      )}

      {templates.length === 0 && !creating && (
        <div className="empty">No prompt templates yet. Create one above.</div>
      )}

      {templates.map((t) => (
        <TemplateCard key={t.id} template={t} isEditing={editing === t.id}
                      onEdit={() => { setEditing(t.id); setCreating(false); }}
                      onSave={(patch) => update.mutate({ id: t.id, patch })}
                      onCancel={() => setEditing(null)} />
      ))}
    </div>
  );
}

function TemplateCard({ template: t, isEditing, onEdit, onSave, onCancel }: {
  template: AiPromptTemplate;
  isEditing: boolean;
  onEdit: () => void;
  onSave: (patch: Record<string, unknown>) => void;
  onCancel: () => void;
}) {
  const [content, setContent] = useState(t.content);
  const [name, setName] = useState(t.name);

  if (!isEditing) {
    return (
      <div style={{ borderBottom: "1px solid var(--line)", padding: "12px 0" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <b>{t.name}</b>
            <span className="muted" style={{ marginLeft: 8 }}>v{t.version} &middot; {t.prompt_type}</span>
            {t.is_default && <span className="chip onboarded" style={{ marginLeft: 8 }}>default</span>}
          </div>
          <button className="btn secondary" onClick={onEdit}>Edit</button>
        </div>
        <pre style={{ whiteSpace: "pre-wrap", fontSize: 13, marginTop: 8, color: "var(--text-secondary)", maxHeight: 120, overflow: "auto" }}>
          {t.content.slice(0, 400)}{t.content.length > 400 ? "..." : ""}
        </pre>
      </div>
    );
  }

  return (
    <div style={{ border: "1px solid var(--primary)", borderRadius: 8, padding: 16, marginBottom: 12 }}>
      <label className="field">
        <span className="field-label">Name</span>
        <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="field" style={{ marginTop: 8 }}>
        <span className="field-label">Content</span>
        <textarea className="input" rows={8} value={content} onChange={(e) => setContent(e.target.value)} />
      </label>
      <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
        <button className="btn primary" onClick={() => onSave({ name, content })}>Save</button>
        <button className="btn secondary" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}
