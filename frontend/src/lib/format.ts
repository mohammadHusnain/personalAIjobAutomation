export function safeUrl(url: string | null | undefined): string | null {
  return url && /^https?:\/\//i.test(url) ? url : null;
}

function parseDate(value: string): Date | null {
  if (!value) return null;
  const d = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function relativeDate(value: string): string {
  const d = parseDate(value);
  if (!d) return "—";
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days} days ago`;
  const months = Math.floor(days / 30);
  return months === 1 ? "1 month ago" : `${months} months ago`;
}

export function formatDate(value: string): string {
  const d = parseDate(value);
  return d ? d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";
}

export function formatDateTime(value: string): string {
  const d = parseDate(value);
  return d
    ? d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
    : "—";
}

export function scoreTone(score: number): string {
  if (score >= 80) return "emerald";
  if (score >= 65) return "amber";
  if (score >= 50) return "slate";
  return "rose";
}

export function workModeLabel(mode: string): string {
  if (!mode) return "";
  return mode.charAt(0).toUpperCase() + mode.slice(1);
}

export function downloadText(filename: string, text: string, type = "application/json"): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const LOCATION_CLASS_LABELS: Record<string, string> = {
  lahore_onsite: "Lahore onsite",
  lahore_hybrid: "Lahore hybrid",
  remote_pk: "Remote (Pakistan OK)",
};

export const ROLE_FAMILY_LABELS: Record<string, string> = {
  frontend: "Frontend",
  backend: "Backend",
  fullstack: "Full-stack",
  product: "Product eng.",
};
