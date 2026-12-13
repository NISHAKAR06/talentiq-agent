export type ConfidenceLevel = "High" | "Medium" | "Low";
export type HiringOutlookLabel = "Favourable" | "Competitive" | "Hard to fill";
export type SampleSizeStatus = "none" | "insufficient" | "moderate" | "sufficient";
export type ExperienceLevel = "Entry / Junior" | "Mid-Level" | "Senior / Lead" | "Unspecified";
export type WorkMode = "remote" | "hybrid" | "onsite";

export interface JobPosting {
  id: string;
  title: string;
  company: string;
  location: string;
  location_area: string[];
  country_code: string;
  created_at: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_is_predicted: boolean;
  currency: string;
  contract_time: string | null;
  contract_type: string | null;
  category: string | null;
  redirect_url: string;
  description: string;
  experience_level?: ExperienceLevel;
  is_relevant?: boolean;
  relevance_reason?: string | null;
  skills?: string[];
  saved_at?: string;
}

export interface SearchPlan {
  title_variants: string[];
  location: string;
  country_code: string;
  currency?: string | null;
  max_days_old: number;
  target_postings: number;
  rationale: string;
}

export interface ExperienceSalarySegment {
  level: ExperienceLevel;
  disclosed_count: number;
  median_pay: number | null;
  p25_pay: number | null;
  p75_pay: number | null;
}

export interface SalarySummary {
  currency: string;
  period: "annual";
  disclosed_count: number;
  total_relevant_count: number;
  disclosure_rate_pct: number;
  sample_size_status: SampleSizeStatus;
  fx_rate_source: "static_reference" | "env_configured";
  min_pay: number | null;
  p25_pay: number | null;
  median_pay: number | null;
  p75_pay: number | null;
  max_pay: number | null;
  predicted_excluded_count: number;
  experience_segments: ExperienceSalarySegment[];
}

export interface EmployerCount {
  company: string;
  posting_count: number;
}

export interface SkillCount {
  skill: string;
  posting_count: number;
  share_pct: number;
}

export interface RecencyBreakdown {
  last_7_days: number;
  days_8_to_30: number;
  older_than_30_days: number;
  unknown_date: number;
}

export interface MarketMetrics {
  total_api_reported_openings: number | null;
  raw_postings_fetched: number;
  deduped_postings_count: number;
  relevant_postings_count: number;
  recency: RecencyBreakdown;
  top_employers: EmployerCount[];
  salary: SalarySummary;
  top_skills: SkillCount[];
}

export interface InsightItem {
  category: "demand" | "compensation" | "skills" | "competition";
  finding: string;
  confidence: ConfidenceLevel;
  supporting_postings: number;
  caveat: string | null;
}

export interface Recommendation {
  suggested_job_title: string;
  salary_band: string;
  top_skills_to_lead: string[];
  ad_positioning_note: string;
}

export interface HiringOutlook {
  label: HiringOutlookLabel;
  reason: string;
}

export interface RunNotes {
  questions_asked: string[];
  answers_given: Record<string, string>;
  postings_fetched_raw: number;
  postings_deduped: number;
  postings_analysed: number;
  search_retries: number;
  broadening_applied: string[];
  assumptions: string[];
  api_errors: string[];
}

export interface DataProvenance {
  retrieved_data: string[];
  calculated_statistics: string[];
  ai_interpretation: string[];
}

export interface MarketBrief {
  role: string;
  location: string;
  country_code: string;
  currency: string;
  generated_at: string;
  summary: string;
  metrics: MarketMetrics;
  insights: InsightItem[];
  recommendations: Recommendation;
  hiring_outlook: HiringOutlook;
  run_notes: RunNotes;
  provenance?: DataProvenance;
}

export type InterruptPayload =
  | {
      type: "clarification";
      role: string;
      location: string;
      questions: string[];
      message?: string;
    }
  | {
      type: "plan_approval";
      search_plan: SearchPlan;
      message?: string;
    };

export interface RunResponse {
  status: "interrupted" | "completed";
  thread_id: string;
  interrupt?: InterruptPayload;
  brief?: MarketBrief | null;
  markdown?: string;
  postings?: JobPosting[];
}

export interface RunHistoryItem {
  thread_id: string;
  user_id: string;
  raw_request: string;
  status: string;
  role: string;
  location: string;
  country_code: string;
  currency: string;
  relevant_postings_count: number;
  deduped_postings_count: number;
  median_pay: number | null;
  hiring_outlook: string | null;
  updated_at: string;
}

export interface UserPreferences {
  preferred_currency?: string;
  default_country_code?: string;
  default_work_mode?: WorkMode | null;
  default_require_plan_approval?: boolean;
  default_target_postings?: number;
}

export interface ApiCredentials {
  gemini_api_key: string;
  adzuna_app_id: string;
  adzuna_app_key: string;
}

export interface HealthResponse {
  status: string;
  database?: string;
  server_keys_configured?: boolean;
  supported_countries: string[];
  country_currency: Record<string, string>;
}

export interface StartRunPayload {
  request: string;
  user_id: string;
  seniority?: string | null;
  work_mode?: WorkMode | null;
  currency?: string;
  require_plan_approval: boolean;
}

export interface DirectJobSearchResponse {
  status: "ok" | "error";
  error: string | null;
  total_available: number;
  duplicates_removed: number;
  postings: JobPosting[];
}

