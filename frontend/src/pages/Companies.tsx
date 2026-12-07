import { Building2, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api";
import { Modal } from "../components/Modal";
import { Button, Card, EmptyState, ErrorBox, Field, PageHeader, Spinner, inputClass } from "../components/ui";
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
    const q = filter.toLowerCase();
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
      reload();
    } catch (err) {
      setFormError(err instanceof ApiError ? err : new ApiError(errorMessage(err), 0));
    } finally {
      setSaving(false);
    }
  }

  const set = (key: keyof Company) => (e: { target: { value: string } }) =>
    editing && setEditing({ ...editing, [key]: e.target.value });

  return (
    <>
      <PageHeader
        title="Companies"
        subtitle="Your research notes on employers. They appear on each matching job and in application packs."
        actions={
          <Button variant="primary" onClick={() => { setFormError(null); setEditing({ ...EMPTY }); }} icon={<Plus className="size-4" />}>
            Add company
          </Button>
        }
      />

      <Card padded={false}>
        <div className="border-b border-slate-100 p-4">
          <div className="relative max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
            <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter companies…" aria-label="Filter companies" className={`${inputClass} pl-9`} />
          </div>
        </div>
        {error && <div className="p-4"><ErrorBox message={error} /></div>}
        {loading && !data ? (
          <Spinner />
        ) : items.length === 0 ? (
          <EmptyState icon={<Building2 className="size-10" />} title="No company research yet">
            Add notes from a job's page, or with “Add company”.
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs font-medium uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-2.5">Company</th>
                  <th className="px-5 py-2.5">Industry</th>
                  <th className="px-5 py-2.5">Location</th>
                  <th className="px-5 py-2.5">Links</th>
                  <th className="px-5 py-2.5">Notes</th>
                  <th className="px-5 py-2.5">Checked</th>
                  <th className="px-5 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((c) => (
                  <tr key={c.company} className="align-top hover:bg-slate-50">
                    <td className="px-5 py-3 font-medium text-slate-900">{c.company}</td>
                    <td className="px-5 py-3 text-slate-600">{c.product_industry || "—"}</td>
                    <td className="px-5 py-3 text-slate-600">{c.location || "—"}</td>
                    <td className="space-x-3 whitespace-nowrap px-5 py-3">
                      {safeUrl(c.website) && <a className="text-indigo-600 hover:underline" href={safeUrl(c.website)!} target="_blank" rel="noopener noreferrer">Website</a>}
                      {safeUrl(c.careers_url) && <a className="text-indigo-600 hover:underline" href={safeUrl(c.careers_url)!} target="_blank" rel="noopener noreferrer">Careers</a>}
                    </td>
                    <td className="max-w-xs px-5 py-3 text-slate-600"><p className="line-clamp-2">{c.research_notes || "—"}</p></td>
                    <td className="whitespace-nowrap px-5 py-3 text-slate-500">{formatDate(c.careers_checked_date)}</td>
                    <td className="px-5 py-3 text-right">
                      <Button size="sm" variant="ghost" onClick={() => { setFormError(null); setEditing({ ...c }); }}>Edit</Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={editing !== null}
        title={editing?.company && data?.items.some((c) => c.company === editing.company) ? `Edit ${editing.company}` : "Add company"}
        onClose={() => setEditing(null)}
        footer={
          <>
            <Button onClick={() => setEditing(null)}>Cancel</Button>
            <Button variant="primary" loading={saving} disabled={!editing?.company.trim()} onClick={() => void save()}>Save</Button>
          </>
        }
      >
        {editing && (
          <div className="space-y-3">
            {formError && <ErrorBox message={formError.message} />}
            <Field label="Company name">
              <input value={editing.company} onChange={set("company")} className={inputClass} />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Industry / product"><input value={editing.product_industry} onChange={set("product_industry")} className={inputClass} /></Field>
              <Field label="Location"><input value={editing.location} onChange={set("location")} className={inputClass} /></Field>
              <Field label="Website"><input value={editing.website} onChange={set("website")} placeholder="https://" className={inputClass} /></Field>
              <Field label="Careers page"><input value={editing.careers_url} onChange={set("careers_url")} placeholder="https://" className={inputClass} /></Field>
              <Field label="Public contact" hint="Only contacts the company publishes."><input value={editing.public_contact} onChange={set("public_contact")} className={inputClass} /></Field>
              <Field label="Contact source"><input value={editing.contact_source} onChange={set("contact_source")} placeholder="e.g. careers page" className={inputClass} /></Field>
            </div>
            <Field label="Research notes">
              <textarea rows={5} value={editing.research_notes} onChange={set("research_notes")} placeholder="Products, tech stack, team size, why you'd like to work there…" className={inputClass} />
            </Field>
          </div>
        )}
      </Modal>
    </>
  );
}
