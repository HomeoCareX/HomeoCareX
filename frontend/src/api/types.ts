export interface User {
  id: string;
  clinic_id: string;
  name: string;
  phone: string;
  email?: string | null;
  role: string;
  role_level: number;
  is_active: boolean;
  /** Invited but has not set a PIN yet, so cannot log in. */
  invite_pending?: boolean;
}

export interface Me extends User {
  qualification?: string | null;
  council_reg_no?: string | null;
  specialization?: string | null;
  photo_url?: string | null;
  signature_url?: string | null;
  last_login_at?: string | null;
  clinic_name?: string | null;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

export interface Patient {
  id: string;
  clinic_id: string;
  patient_code: string;
  first_name: string;
  last_name?: string | null;
  gender?: string | null;
  dob?: string | null;
  age_years?: number | null;
  phone: string;
  alt_phone?: string | null;
  email?: string | null;
  address?: string | null;
  city?: string | null;
  pincode?: string | null;
  blood_group?: string | null;
  allergies?: string | null;
  chronic_conditions?: string | null;
  current_medications?: string | null;
  family_history?: string | null;
  referred_by?: string | null;
  abha_id?: string | null;
  assigned_doctor_id?: string | null;
  assigned_telecaller_id?: string | null;
  patient_type: string;
  patient_status: string;
  primary_disease_id?: string | null;
  lead_source?: string | null;
  lead_notes?: string | null;
  consent_recording: boolean;
  created_at: string;
}

export interface PatientStats {
  total: number;
  by_status: Record<string, number>;
  active: number;
  lead: number;
  onboarded: number;
  not_interested: number;
}

export interface Disease {
  id: string;
  name: string;
  name_gu?: string | null;
  category?: string | null;
}

export interface CaseSummary {
  id: string;
  patient_id: string;
  case_number?: string | null;
  status: string;
  taken_by: string;
  reviewed_by?: string | null;
  chief_complaint_summary?: string | null;
  assistant_comment?: string | null;
  doctor_feedback?: string | null;
  error_message?: string | null;
  submitted_at?: string | null;
  finalized_at?: string | null;
  created_at: string;
}

export interface PrescriptionItem {
  id?: string;
  remedy_name: string;
  potency?: string | null;
  dose_form?: string | null;
  quantity?: string | null;
  frequency?: string | null;
  duration?: string | null;
  instructions?: string | null;
}

export interface Prescription {
  id: string;
  status: string;
  written_by: string;
  approved_by?: string | null;
  general_advice?: string | null;
  items: PrescriptionItem[];
}

export interface PatientMini {
  id: string;
  first_name: string;
  last_name?: string | null;
  patient_code: string;
  age_years?: number | null;
  gender?: string | null;
}

export interface CaseMedia {
  id: string;
  media_type: string;
  mime_type?: string | null;
  duration_seconds?: number | null;
}

export interface Transcript {
  version: number;
  language: string;
  content: string;
  segments?: { start_s: number; end_s: number; speaker: string; text: string }[] | null;
  ai_model?: string | null;
}

export interface Analysis {
  version: number;
  clinical_analysis?: string | null;
  remedy_suggestions?: string | null;
  rubrics?: { rubric: string; meaning: string }[] | null;
  miasm?: string | null;
  ai_model?: string | null;
}

export interface CaseDetail extends CaseSummary {
  media: CaseMedia[];
  transcript?: Transcript | null;
  analysis?: Analysis | null;
  prescription?: Prescription | null;
  patient?: PatientMini | null;
  ai_mock_mode: boolean;
}

export const CASE_STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  processing: "Processing…",
  ai_ready: "AI analysis ready",
  in_assessment: "Assessment in progress",
  submitted: "Awaiting doctor review",
  returned: "Returned — needs changes",
  finalized: "Finalized",
  failed: "Failed",
};

export interface AppNotification {
  id: string;
  type: string;
  message: string;
  entity_type?: string | null;
  entity_id?: string | null;
  read_at?: string | null;
  created_at: string;
}

// ---------- Telecalling ----------
export interface CallAssignment {
  id: string;
  patient_id: string;
  telecaller_id: string;
  call_date: string;
  status: string;
  patient?: Patient | null;
}

export interface ScheduleDay {
  call_date: string;
  total: number;
  pending: number;
  done: number;
}

export interface CallSummary {
  id: string;
  assignment_id: string;
  patient_id: string;
  outcome: string;
  onboarding_decision?: string | null;
  decision_note?: string | null;
  processing_status: string;
  error_message?: string | null;
  created_at: string;
  called_at: string;
  has_recording: boolean;
  recording_duration_s?: number | null;
}

export interface CallAnalysisT {
  transcript: string;
  segments?: { start_s: number; end_s: number; speaker: string; text: string }[] | null;
  scores?: Record<string, number> | null;
  good_moments?: { quote: string; why: string }[] | null;
  game_changer_lines?: { quote: string; effect: string }[] | null;
  mistakes?: { quote: string; what_went_wrong: string; better_line: string }[] | null;
  missed_opportunities?: { quote: string; what_was_missed: string }[] | null;
  conversion_prediction?: string | null;
  conversion_reason?: string | null;
  ai_model?: string | null;
}

export interface CallDetail extends CallSummary {
  analysis?: CallAnalysisT | null;
  ai_mock_mode: boolean;
}

export const OUTCOME_LABELS: Record<string, string> = {
  connected: "Connected",
  no_answer: "No answer",
  busy: "Busy",
  wrong_number: "Wrong number",
  call_later: "Call later",
};

export const POTENCIES = ["6C", "30C", "200C", "1M", "10M", "LM1"];
export const DOSE_FORMS = ["pills", "drops", "liquid", "powder", "mother_tincture", "biochemic"];
export const FREQUENCIES = ["OD", "BD", "TDS", "QID", "SOS", "Weekly"];

export const ROLE_LABELS: Record<string, string> = {
  main_doctor: "Main Doctor",
  senior_doctor: "Senior Doctor",
  assistant_doctor: "Assistant Doctor",
  telecaller: "Telecaller",
  receptionist: "Receptionist",
};

// ---------- Telecaller reports, metrics & growth (§3.9.4, §3.9.5) ----------
export interface ConvertedPatient {
  patient_id: string;
  name: string;
  patient_code: string;
  phone: string;
  disease?: string | null;
  converted_on: string;
  call_id: string;
}

export interface ReportMetrics {
  calls_assigned: number;
  calls_completed: number;
  calls_logged: number;
  calls_connected: number;
  conversions: number;
  conversion_rate: number;
  avg_scores?: Record<string, number> | null;
  repeated_mistakes?: { label: string; count: number }[] | null;
  repeated_mistake_count: number;
  converted_patients?: ConvertedPatient[] | null;
  by_day?: { date: string; calls: number; connected: number; conversions: number }[] | null;
  mistake_themes?: { label: string; count: number }[] | null;
  best_call?: { call_id: string; lead: string; scores: Record<string, number> } | null;
  // digest only
  telecallers?: {
    telecaller_id: string;
    telecaller_name: string;
    calls_assigned: number;
    calls_logged: number;
    calls_connected: number;
    conversions: number;
    conversion_rate: number;
    avg_scores?: Record<string, number> | null;
    repeated_mistake_count: number;
  }[] | null;
}

export interface TelecallerReport {
  id: string;
  telecaller_id: string;
  report_type: "daily" | "weekly" | "digest";
  period_start: string;
  period_end: string;
  content: string;
  metrics?: ReportMetrics | null;
  call_references?: { call_id: string; label: string }[] | null;
  generated_at: string;
  read_at?: string | null;
}

export interface TelecallerMetrics {
  metric_date: string;
  calls_assigned: number;
  calls_completed: number;
  calls_connected: number;
  conversions: number;
  conversion_rate: number;
  avg_scores?: Record<string, number> | null;
  repeated_mistake_count: number;
}

export interface TelecallerOverviewItem {
  telecaller_id: string;
  name: string;
  total_calls: number;
  total_connected: number;
  total_conversions: number;
  conversion_rate: number;
  avg_scores?: Record<string, number> | null;
  trend: "improving" | "declining" | "stable";
}

export interface ConversionWeek {
  week_start: string;
  week_end: string;
  calls: number;
  connected: number;
  conversions: number;
  /** null when no calls connected that week — there is no rate to plot. */
  conversion_rate: number | null;
}

export const TREND_LABELS: Record<string, string> = {
  improving: "↑ improving",
  declining: "↓ declining",
  stable: "→ steady",
};

/** Minimal staff record for assignment drop-downs (no contact details). */
export interface StaffOption {
  id: string;
  name: string;
  role: string;
  is_active: boolean;
}

/** Dropdown label for a disease: English plus the Gujarati name when present. */
export function diseaseLabel(d: Disease): string {
  return d.name_gu ? d.name + " — " + d.name_gu : d.name;
}

// ---------- Settings ----------
export interface Clinic {
  id: string;
  name: string;
  phone: string;
  email?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  pincode?: string | null;
  registration_no?: string | null;
  case_prefix: string;
  subscription_plan: string;
}

export interface Remedy {
  id: string;
  name: string;
  abbreviation?: string | null;
  common_potencies?: string[] | null;
  keynotes?: string | null;
}

export interface AiPromptTemplate {
  id: string;
  name: string;
  prompt_type: string;
  content: string;
  is_default: boolean;
  is_active: boolean;
  version: number;
}

export interface AiSettings {
  output_language: string;
  max_regenerations: number;
  rag_enabled: boolean;
  rag_top_k: number;
  model_tier: string;
  monthly_token_budget?: number | null;
}
