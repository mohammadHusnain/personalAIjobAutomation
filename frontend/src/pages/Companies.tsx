import { Building2, ExternalLink, Pencil, Plus } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api";
import {
  Button, CompanyMark, DetailList, Dialog, Drawer, EmptyState, ErrorState, Field, JobRowSkeleton, PageHeader,
  SearchField, TextField, Textarea, buttonClass,
} from "../components/ui";
import { useApi, useApp } from "../context";
import { formatDate, safeUrl } from "../lib/format";
import type { Company } from "../types";

const EMPTY: Company = {
  company: "", website: "", careers_url: "", ats_type: "", location: "", product_industry: "",
  careers_checked_date: "", public_contact: "", contact_source: "", research_notes: "",
};

export default function Companies() {
  const { notify } = useApp();
  const [params, setParams] = useSearchParams();
  const { data, error, loading, reload } = useApi<{ items: Company[] }>("/companies");
  const [filter, setFilter] = useState("");
  const [viewing, setViewing] = useState<Company | null>(null);
  const [editing, setEditing] = useState<Company | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<ApiError | null>(null);

  useEffect(() => {
    const name = params.get("edit");
    if (!name || !data) return;
    setEditing(data.items.find((c) => c.company === name) ?? { ...EMPTY, company: name });
    setParams({}, { replace: true });
  }, [params, data, setParams]);

  const items = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return (data?.items ?? []).filter((c) =>
      [c.company, c.product_industry, c.location, c.research_notes].some((v) => v.toLowerCase().includes(q)));
  }, [data, filter]);

  async function save() {
    if (!editing) return;
    setSaving(true);
    setFormError(null);
    try {
      await api.post<Company>("/companies", editing);
      notify(`Saved ${editing.company}`);
      setEditing(null);
      setViewing(null);
      reload();
    } catch (err) {
      setFormError(err instanceof ApiError ? err : new ApiError(errorMessage(err), 0));
    } finally {
      setSaving(false);
    }
  }

  const set = (key: keyof Company) => (e: { target: { value: string } }) =>
    editing && setEditing({ ...editing, [key]: e.target.value });
  const startEdit = (c: Company) => { setFormError(null); setEditing({ ...c }); };
  const isExisting = Boolean(editing?.company && data?.items.some((c) => c.company === editing.company));

  return (
    <>
      <PageHeader
        title="Companies"
        subtitle="Your research notes on employers. They appear on each matching job and in application packs. Nothing here is fetched or guessed."
        actions={
          <Button variant="primary" onClick={() => startEdit({ ...EMPTY })} icon={<Plus className="size-4" aria-hidden />}>
            Add company
          </Button>
        }
      />

      <SearchField className="mb-4 max-w-sm" label="Filter companies" placeholder="Filter by name, industry, notes…" value={filter} onChange={setFilter} />

      {error && !data && <ErrorState message={error} onRetry={reload} />}
      {loading && !data ? (
        <div className="rounded-card border border-border bg-surface"><JobRowSkeleton rows={4} /></div>
      ) : items.length === 0 ? (
        <div className="rounded-card border border-dashed border-border-strong bg-surface">
          <EmptyState icon={<Building2 />} title={filter ? "No companies match" : "No company research yet"}
            action={!filter ? <Button onClick={() => startEdit({ ...EMPTY })}>Add company</Button> : undefined}>
            {filter ? "Try another word." : "Add notes from a job's page, or with “Add company”."}
          </EmptyState>
        </div>
      ) : (
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {items.map((c) => (
            <li key={c.company}>
              <button
                type="button"
                onClick={() => setViewing(c)}
                className="focus-ring group flex h-full w-full flex-col rounded-card border border-border bg-surface p-4 text-left shadow-card transition-[border-color,box-shadow,transform] duration-150 hover:-translate-y-px hover:border-border-strong hover:shadow-raised"
              >
                <span className="flex items-center gap-3">
                  <CompanyMark name={c.company} size="sm" />
                  <span className="min-w-0">
                    <span className="block truncate font-medium text-fg">{c.company}</span>
                    <span className="block truncate text-xs text-fg-muted">{[c.product_industry, c.location].filter(Boolean).join(" · ") || "No details yet"}</span>
                  </span>
                </span>
                <span className="mt-3 line-clamp-3 text-[13px] text-fg-muted">{c.research_notes || "No notes yet."}</span>
                <span className="mt-auto pt-3 text-[11px] text-fg-subtle">
                  {c.careers_checked_date ? `Updated ${formatDate(c.careers_checked_date)}` : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <Drawer
        open={viewing !== null}
        onClose={() => setViewing(null)}
        title={viewing?.company ?? "Company"}
        width="w-[28rem]"
        footer={viewing && (
          <Button className="flex-1" onClick={() => startEdit(viewing)} icon={<Pencil className="size-4" aria-hidden />}>Edit research</Button>
        )}
      >
        {viewing && (
          <div className="space-y-5 px-5 py-5">
            <div className="flex items-center gap-3">
              <CompanyMark name={viewing.company} size="lg" />
              <div>
                <p className="font-semibold text-fg">{viewing.company}</p>
                <p className="text-sm text-fg-muted">{viewing.product_industry || "Industry not noted"}</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {safeUrl(viewing.website) && (
                <a href={safeUrl(viewing.website)!} target="_blank" rel="noopener noreferrer" className={buttonClass("secondary", "sm")}>
                  Website <ExternalLink className="size-3.5 opacity-70" aria-hidden />
                </a>
              )}
              {safeUrl(viewing.careers_url) && (
                <a href={safeUrl(viewing.careers_url)!} target="_blank" rel="noopener noreferrer" className={buttonClass("secondary", "sm")}>
                  Careers page <ExternalLink className="size-3.5 opacity-70" aria-hidden />
                </a>
              )}
            </div>
            <DetailList
              columns={1}
              items={[
                ["Location", viewing.location],
                ["Applicant tracking system", viewing.ats_type],
                ["Public contact", viewing.public_contact],
                ["Contact source", viewing.contact_source],
                ["Last updated", viewing.careers_checked_date ? formatDate(viewing.careers_checked_date) : ""],
              ]}
            />
            <div>
              <p className="mb-1 text-xs text-fg-subtle">Research notes</p>
              <p className="whitespace-pre-line text-sm text-fg">{viewing.research_notes || "No notes yet."}</p>
            </div>
          </div>
        )}
      </Drawer>

      <Dialog
        open={editing !== null}
        title={isExisting ? `Edit ${editing!.company}` : "Add company"}
        onClose={() => setEditing(null)}
        size="lg"
        footer={
          <>
            <Button onClick={() => setEditing(null)}>Cancel</Button>
            <Button variant="primary" loading={saving} disabled={!editing?.company.trim()} onClick={() => void save()}>Save</Button>
          </>
        }
      >
        {editing && (
          <div className="space-y-4">
            {formError && <ErrorState message={formError.message} compact />}
            <TextField label="Company name" value={editing.company} onChange={set("company")} readOnly={isExisting} />
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <TextField label="Industry / product" value={editing.product_industry} onChange={set("product_industry")} />
              <TextField label="Location" value={editing.location} onChange={set("location")} />
              <TextField label="Website" type="url" value={editing.website} onChange={set("website")} placeholder="https://" />
              <TextField label="Careers page" type="url" value={editing.careers_url} onChange={set("careers_url")} placeholder="https://" />
              <TextField label="Public contact" hint="Only contacts the company publishes." value={editing.public_contact} onChange={set("public_contact")} />
              <TextField label="Contact source" value={editing.contact_source} onChange={set("contact_source")} placeholder="e.g. careers page" />
            </div>
            <Field label="Research notes" htmlFor="company-notes">
              <Textarea id="company-notes" rows={5} value={editing.research_notes} onChange={set("research_notes")}
                placeholder="Products, tech stack, team size, why you'd like to work there…" />
            </Field>
          </div>
        )}
      </Dialog>
    </>
  );
}
