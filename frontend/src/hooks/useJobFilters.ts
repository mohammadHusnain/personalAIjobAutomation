import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { LOCATION_CLASS_LABELS, ROLE_FAMILY_LABELS } from "../lib/format";

/**
 * One typed filter model, kept in the URL (shareable, back/forward work, survives reloads).
 * The backend still enforces every hard rule (role, 0-2 years, location, <= 30 days, ineligible
 * never listed); these filters only narrow what it returns.
 */
export interface JobFilters {
  q: string;
  role: string;
  location: string;
  experience: string;
  within: number;
  source: string;
  visited: string;
  saved: string;
  status: string;
  band: string;
  sort: string;
  page: number;
  all: boolean;
}

export type FilterKey = keyof JobFilters;

/** URL parameter for each filter (kept compatible with links used before the redesign). */
const PARAM: Record<FilterKey, string> = {
  q: "q", role: "role_family", location: "location_class", experience: "experience", within: "within",
  source: "source", visited: "visited", saved: "saved", status: "status", band: "band", sort: "sort",
  page: "page", all: "all",
};

export const BASE_DEFAULTS: JobFilters = {
  q: "", role: "", location: "", experience: "", within: 1, source: "", visited: "", saved: "",
  status: "", band: "", sort: "score", page: 1, all: false,
};

export const DATE_WINDOWS = [
  { value: 1, label: "Last 24 hours", short: "24h" },
  { value: 7, label: "Last 7 days", short: "7d" },
  { value: 14, label: "Last 14 days", short: "14d" },
  { value: 21, label: "Last 21 days", short: "21d" },
  { value: 30, label: "Last 30 days", short: "30d" },
];

export const EXPERIENCE_OPTIONS = [
  { value: "", label: "0–2 years (all)" },
  { value: "0-1", label: "0–1 years" },
  { value: "1-2", label: "1–2 years" },
];

export const VISITED_OPTIONS = [
  { value: "", label: "Visited or not" },
  { value: "no", label: "Not visited" },
  { value: "yes", label: "Visited" },
];

export const SAVED_OPTIONS = [
  { value: "", label: "Saved or not" },
  { value: "yes", label: "Saved" },
  { value: "no", label: "Not saved" },
];

export const SORT_OPTIONS = [
  { value: "score", label: "Best match" },
  { value: "posted", label: "Newest posted" },
  { value: "discovered", label: "Recently found" },
  { value: "visited", label: "Recently visited" },
  { value: "saved", label: "Recently saved" },
  { value: "company", label: "Company A–Z" },
];

export function parseFilters(params: URLSearchParams, defaults: JobFilters): JobFilters {
  const get = (k: FilterKey) => params.get(PARAM[k]);
  const within = Number(get("within"));
  const page = Number(get("page"));
  return {
    q: get("q") ?? defaults.q,
    role: get("role") ?? defaults.role,
    location: get("location") ?? defaults.location,
    experience: get("experience") ?? defaults.experience,
    within: DATE_WINDOWS.some((w) => w.value === within) ? within : defaults.within,
    source: get("source") ?? defaults.source,
    visited: get("visited") ?? defaults.visited,
    saved: get("saved") ?? defaults.saved,
    status: get("status") ?? defaults.status,
    band: get("band") ?? defaults.band,
    sort: SORT_OPTIONS.some((s) => s.value === get("sort")) ? get("sort")! : defaults.sort,
    page: Number.isInteger(page) && page > 1 ? page : 1,
    all: get("all") === "1" || defaults.all,
  };
}

/** Only values that differ from the defaults go into the URL, so default views keep clean links. */
export function filtersToParams(f: JobFilters, defaults: JobFilters): URLSearchParams {
  const out = new URLSearchParams();
  (Object.keys(PARAM) as FilterKey[]).forEach((k) => {
    const v = f[k];
    if (v === defaults[k]) return;
    if (k === "all") { if (v) out.set(PARAM.all, "1"); return; }
    if (v === "" || v === false) return;
    out.set(PARAM[k], String(v));
  });
  return out;
}

/** Query string for GET /api/jobs. Locked values (e.g. saved=yes on the Saved page) always apply. */
export function apiQuery(f: JobFilters, pageSize: number, locked: Partial<JobFilters> = {}): string {
  const v = { ...f, ...locked };
  const q = new URLSearchParams({
    sort: v.sort, posted_within: String(v.within), page: String(v.page), page_size: String(pageSize),
  });
  if (v.q.trim()) q.set("q", v.q.trim());
  if (v.role) q.set("role_family", v.role);
  if (v.location) q.set("location_class", v.location);
  if (v.experience) q.set("experience", v.experience);
  if (v.source) q.set("source", v.source);
  if (v.visited) q.set("visited", v.visited);
  if (v.saved) q.set("saved", v.saved);
  if (v.status) q.set("status", v.status);
  if (v.band) q.set("band", v.band);
  if (!v.all && !v.status) q.set("hide_inactive", "1");
  return `/jobs?${q}`;
}

export interface ActiveChip {
  key: FilterKey;
  label: string;
}

export function activeChips(f: JobFilters, defaults: JobFilters, sourceLabels: Record<string, string> = {},
  locked: Partial<JobFilters> = {}): ActiveChip[] {
  const chips: ActiveChip[] = [];
  const add = (key: FilterKey, label: string) => {
    if (key in locked) return;
    if (f[key] !== defaults[key] && f[key] !== "" && f[key] !== false) chips.push({ key, label });
  };
  add("q", `“${f.q}”`);
  add("role", ROLE_FAMILY_LABELS[f.role] ?? f.role);
  add("location", LOCATION_CLASS_LABELS[f.location] ?? f.location);
  add("experience", EXPERIENCE_OPTIONS.find((o) => o.value === f.experience)?.label ?? f.experience);
  add("within", DATE_WINDOWS.find((w) => w.value === f.within)?.label ?? `${f.within} days`);
  add("source", sourceLabels[f.source] ?? f.source);
  add("visited", VISITED_OPTIONS.find((o) => o.value === f.visited)?.label ?? f.visited);
  add("saved", SAVED_OPTIONS.find((o) => o.value === f.saved)?.label ?? f.saved);
  add("status", f.status === "Unverified" ? "Needs check" : f.status);
  add("band", f.band === "unscored" ? "Not scored yet" : f.band === "scored" ? "Scored" : f.band);
  add("all", "Including inactive");
  return chips;
}

function readStored(key: string): string | null {
  try {
    return sessionStorage.getItem(key) || null;
  } catch {
    return null;
  }
}

/**
 * Filter state for a job list page. `defaults` differ per page (Discover: last 24 h, best match;
 * Saved / Visited: 30 days, recent first). Changing any filter returns to page 1. Search text is
 * debounced (250 ms) before it reaches the URL and the API.
 */
export function useJobFilters({ defaults, storageKey }: { defaults: JobFilters; storageKey: string }) {
  const [params, setParams] = useSearchParams();
  // Restore this tab's last filters when the page is opened without any (e.g. from the sidebar).
  const [restore] = useState(() => (params.toString() ? null : readStored(storageKey)));
  const restoring = Boolean(restore) && !params.toString();
  const effective = restoring ? new URLSearchParams(restore!) : params;
  const filters = useMemo(() => parseFilters(effective, defaults), [effective.toString(), defaults]);
  const [search, setSearch] = useState(filters.q);

  useEffect(() => {
    if (restore) setParams(new URLSearchParams(restore), { replace: true });
  }, []);

  useEffect(() => {
    if (restoring) return;
    try {
      sessionStorage.setItem(storageKey, params.toString());
    } catch {
      /* not remembered; filters still work */
    }
  }, [params, restoring, storageKey]);

  const write = useCallback((next: JobFilters) => {
    setParams(filtersToParams(next, defaults), { replace: true });
  }, [defaults, setParams]);

  const set = useCallback(<K extends FilterKey>(key: K, value: JobFilters[K]) => {
    write({ ...filters, [key]: value, page: key === "page" ? (value as number) : 1 });
  }, [filters, write]);

  const setMany = useCallback((patch: Partial<JobFilters>) => {
    write({ ...filters, ...patch, page: patch.page ?? 1 });
  }, [filters, write]);

  const remove = useCallback((key: FilterKey) => {
    if (key === "q") setSearch("");
    write({ ...filters, [key]: defaults[key], page: 1 });
  }, [defaults, filters, write]);

  const reset = useCallback(() => {
    setSearch("");
    write({ ...defaults });
  }, [defaults, write]);

  // Debounce typing into the URL.
  useEffect(() => {
    if (search === filters.q) return;
    const t = setTimeout(() => set("q", search), 250);
    return () => clearTimeout(t);
  }, [search]);

  // Keep the box in step when q changes elsewhere (chip removed, back button, header search).
  useEffect(() => {
    setSearch((s) => (s.trim() === filters.q.trim() ? s : filters.q));
  }, [filters.q]);

  return { filters, set, setMany, remove, reset, search, setSearch, restoring };
}

export type JobFilterControls = ReturnType<typeof useJobFilters>;
