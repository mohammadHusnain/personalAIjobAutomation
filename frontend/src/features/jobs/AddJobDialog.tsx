import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorMessage } from "../../api";
import { Button, Dialog, ErrorState, Field, Select, TextField, Textarea } from "../../components/ui";
import { useApp } from "../../context";
import type { AddJobResponse } from "../../types";

const EMPTY_FORM = { url: "", title: "", company: "", location: "Lahore", work_mode: "onsite", experience: "", posted: "", description: "" };

/** Add a LinkedIn / Indeed / careers-page job by hand. The link is saved, never fetched. */
export function AddJobDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { notify, bumpData } = useApp();
  const navigate = useNavigate();
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (key: keyof typeof EMPTY_FORM) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const res = await api.post<AddJobResponse>("/jobs/manual", form);
      bumpData();
      if (!res.created) notify("Already tracked — opening it", "info");
      else if (res.decision === "eligible") notify("Job added");
      else notify(`Added as ${res.status}: ${res.reasons.join("; ")}`, "info");
      setForm(EMPTY_FORM);
      onClose();
      navigate(`/jobs/${res.job_id}`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      title="Add job from link"
      description="For LinkedIn, Indeed or any careers page. The link is saved, never opened by the app — copy the details from the posting. The same role, location, experience and date rules apply."
      onClose={onClose}
      size="lg"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} disabled={!form.url.trim() || !form.title.trim() || !form.company.trim()} onClick={() => void save()}>
            Add job
          </Button>
        </>
      }
    >
      {error && <div className="mb-4"><ErrorState message={error} compact /></div>}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <TextField label="Job link" type="url" value={form.url} onChange={set("url")} placeholder="https://www.linkedin.com/jobs/view/…" />
        </div>
        <TextField label="Job title" value={form.title} onChange={set("title")} />
        <TextField label="Company" value={form.company} onChange={set("company")} />
        <TextField label="Location" value={form.location} onChange={set("location")} />
        <Field label="Work mode" htmlFor="add-mode">
          <Select id="add-mode" value={form.work_mode} onChange={set("work_mode")}>
            <option value="onsite">Onsite</option>
            <option value="hybrid">Hybrid</option>
            <option value="remote">Remote</option>
          </Select>
        </Field>
        <TextField label="Experience required" hint="e.g. 0-1 years, Entry level" value={form.experience} onChange={set("experience")} />
        <TextField label="Posted on" hint="Without a date the job goes to “Needs check”" type="date" value={form.posted} onChange={set("posted")} />
        <div className="sm:col-span-2">
          <Field label="Description (optional)" htmlFor="add-desc">
            <Textarea id="add-desc" rows={4} value={form.description} onChange={set("description")} />
          </Field>
        </div>
      </div>
    </Dialog>
  );
}
