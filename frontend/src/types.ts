export interface JobListItem {
  job_id: string;
  title: string;
  company: string;
  location: string;
  work_mode: string;
  experience_range: string;
  salary: string;
  posted_date: string;
  discovered_at: string;
  source: string;
  status: string;
  role_family: string;
  location_class: string;
  official_job_url: string;
  application_url: string;
  score: number | null;
  band: string | null;
  pre_score: number;
  blockers: string[];
  posted_at: string;
  posted_precision: "datetime" | "date" | "unknown" | "";
  last_verified_at: string;
  source_job_id: string;
  is_new: boolean;
  visited: boolean;
  visit_count: number;
  first_visited_at: string;
  last_visited_at: string;
  saved: boolean;
  saved_at: string;
}

/** Whether the user opened the job's posting. Separate from the application status. */
export interface VisitInfo {
  visited: boolean;
  visit_count: number;
  first_visited_at: string;
  last_visited_at: string;
}

export interface JobsResponse {
  items: JobListItem[];
  total: number;
  new_count: number;
  visited_count: number;
  saved_count: number;
  source_labels: Record<string, string>;
  page: number;
  page_size: number;
  posted_within: number | null;
  date_windows: number[];
  sources: string[];
  statuses: string[];
  bands: string[];
}

export interface Job {
  job_id: string;
  dedup_key: string;
  company: string;
  title: string;
  role_family: string;
  location: string;
  work_mode: string;
  country_eligibility: string;
  experience_range: string;
  key_skills: string;
  salary: string;
  posted_date: string;
  discovered_at: string;
  source: string;
  source_url: string;
  official_job_url: string;
  application_url: string;
  description_summary: string;
  status: string;
  posted_at: string;
  posted_precision: string;
  last_verified_at: string;
  eligibility_reason: string;
  experience_months: number | null;
  source_job_id: string;
}

export interface Dimension {
  key: string;
  label: string;
  score: number;
}

export interface Evaluation {
  total_score: number;
  pre_score: number;
  fit_band: string;
  hard_blockers: string[];
  missing_requirements: string;
  rationale: string;
  next_action: string;
  evaluated_at: string;
  dimensions: Dimension[];
}

export interface Application {
  job_id: string;
  applied_date: string;
  channel: string;
  cv_version: string;
  cover_note_path: string;
  recipient: string;
  approval_note: string;
  approval_at: string;
  submission_confirmation: string;
  status: string;
  follow_up_date: string;
  response: string;
  outcome: string;
  notes: string;
}

export interface StatusEntry {
  job_id: string;
  from_status: string;
  to_status: string;
  at: string;
  note: string;
}

export interface SourceRef {
  source: string;
  source_url: string;
  discovered_at: string;
}

export interface Company {
  company: string;
  website: string;
  careers_url: string;
  ats_type: string;
  location: string;
  product_industry: string;
  careers_checked_date: string;
  public_contact: string;
  contact_source: string;
  research_notes: string;
}

export interface JobDetail {
  job: Job;
  pre_score: number;
  blockers: string[];
  evaluation: Evaluation | null;
  application: Application | null;
  history: StatusEntry[];
  sources: SourceRef[];
  company: Company | null;
  allowed_transitions: string[];
  visit: VisitInfo;
  saved_at: string;
  changes: { field: string; old_value: string; new_value: string; changed_at: string }[];
  pack: { exists: boolean; cover_note: string; cover_note_ready: boolean };
  recorded_status?: string;
}

export interface RecentChange {
  job_id: string;
  from_status: string;
  to_status: string;
  at: string;
  note: string;
  company: string;
  title: string;
}

export interface Summary {
  total: number;
  counts: Record<string, number>;
  unscored: number;
  high_priority: number;
  awaiting_approval: number;
  ready_to_apply: number;
  applied: number;
  follow_ups_due: number;
  last_discovered_at: string;
  top: { job_id: string; title: string; company: string; location: string; score: number; band: string; status: string; location_class: string; visited: boolean }[];
  unverified: number;
  recent: RecentChange[];
  statuses: string[];
  eligible: number;
  new_24h: number;
  visited: number;
  unvisited: number;
  saved: number;
  distribution: Record<"role" | "source" | "location" | "experience", Record<string, number>>;
  source_labels: Record<string, string>;
  recent_jobs: JobListItem[];
  activity: ActivityItem[];
}

export interface ActivityItem {
  kind: "visit" | "save" | "status" | "refresh";
  at: string;
  job_id: string;
  title: string;
  company: string;
  detail: string;
}

export interface RefreshRunItem {
  id: number;
  trigger: string;
  status: "running" | "success" | "partial" | "failed" | "interrupted" | string;
  started_at: string;
  finished_at: string;
  duration_seconds: number | null;
  summary: {
    fetched?: number; new?: number; new_unverified?: number; updated?: number; unchanged?: number;
    filtered?: number; filtered_by_rule?: Record<string, number>; source_counts?: Record<string, number>;
    failed_sources?: string[]; errors?: string[]; warnings?: string[];
  };
  error: string;
}

export interface SettingsResponse {
  rules: {
    roles: string[]; locations: string[]; onsite_city: string; allow_lahore_hybrid: boolean;
    experience_months_max: number; strict_eligibility: boolean; search_roles: string[];
    max_age_days: number; date_windows: number[];
  };
  refresh: { interval_hours: number | null; timezone: string | null; max_age_days: number | null; default_window_days: number | null; lease_minutes: number | null };
  schedule: { installed: boolean; status: string; next_run: string; last_run: string; last_result: string };
  sources: { name: string; display_name: string; enabled: boolean; access_method: string }[];
}

export interface SourceItem {
  name: string;
  display_name: string;
  enabled: boolean;
  access_method: string;
  source_type: string;
  docs_url: string;
  health: string;
  last_tested: string;
  last_attempt_at: string;
  last_success_at: string;
  last_error: string;
}

export interface SourcesResponse {
  items: SourceItem[];
  manual_links: Record<string, string[]>;
  company_boards: { name: string; careers_url: string; ats_type: string }[];
}

export interface TaskState {
  name: string;
  status: "idle" | "running" | "done" | "failed";
  started_at: string;
  finished_at: string;
  result: Record<string, unknown> | null;
  error: string;
}

export type TaskMap = Record<string, TaskState>;

export interface ApplicationItem extends JobListItem {
  application: Application | null;
  cover_note_ready: boolean;
}

export interface RefreshRun {
  id: number;
  trigger: "scheduled" | "manual" | "cli";
  started_at: string;
  finished_at: string;
  status: "running" | "success" | "partial" | "failed" | "interrupted";
  summary: {
    new?: number; updated?: number; unchanged?: number; filtered?: number; fetched?: number;
    failed_sources?: string[]; filtered_by_rule?: Record<string, number>;
  };
  error: string;
}

export interface RefreshStatus {
  running: RefreshRun | null;
  last_run: RefreshRun | null;
  last_success_at: string;
  stale: boolean;
  next_run_at: string;
  interval_hours: number;
  timezone: string;
}

export interface AddJobResponse {
  job_id: string;
  created: boolean;
  status: string;
  decision: string;
  reasons: string[];
}
