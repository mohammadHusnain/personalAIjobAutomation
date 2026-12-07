import clsx from "clsx";
import { SlidersHorizontal, X } from "lucide-react";
import { AnimatePresence, m as motion } from "motion/react";
import { useEffect, useState } from "react";
import { Button, Drawer, FilterMenu, SearchField, type MenuOption } from "../../components/ui";
import {
  DATE_WINDOWS, EXPERIENCE_OPTIONS, SAVED_OPTIONS, SORT_OPTIONS, VISITED_OPTIONS, activeChips,
  type JobFilterControls, type JobFilters,
} from "../../hooks/useJobFilters";
import { LOCATION_CLASS_LABELS, ROLE_FAMILY_LABELS } from "../../lib/format";


const ROLE_OPTIONS: MenuOption[] = [{ value: "", label: "All roles" },
  ...Object.entries(ROLE_FAMILY_LABELS).map(([value, label]) => ({ value, label }))];
const LOCATION_OPTIONS: MenuOption[] = [{ value: "", label: "All eligible locations" },
  ...Object.entries(LOCATION_CLASS_LABELS).map(([value, label]) => ({ value, label }))];

interface Props {
  controls: JobFilterControls;
  defaults: JobFilters;
  locked?: Partial<JobFilters>;
  sources: string[];
  sourceLabels: Record<string, string>;
  statuses: string[];
  bands: string[];
}

function optionSets({ sources, sourceLabels, statuses, bands }: Pick<Props, "sources" | "sourceLabels" | "statuses" | "bands">) {
  return {
    within: DATE_WINDOWS.map((w) => ({ value: String(w.value), label: w.label })),
    source: [{ value: "", label: "All sources" }, ...sources.map((s) => ({ value: s, label: sourceLabels[s] ?? s }))],
    status: [{ value: "", label: "Active statuses" }, ...statuses.map((s) => ({ value: s, label: s === "Unverified" ? "Needs check" : s }))],
    band: [{ value: "", label: "Any fit" }, { value: "scored", label: "Scored by Claude" },
      { value: "unscored", label: "Not scored yet" }, ...bands.map((b) => ({ value: b, label: b }))],
  };
}

/**
 * Desktop: search + compact filter pills + active-filter chips. Phone: search + a "Filters"
 * button that opens a bottom sheet with Apply / Reset. Both drive the same filter state.
 */
export function FilterBar(props: Props) {
  const { controls, defaults, locked = {}, sourceLabels } = props;
  const { filters, set, remove, reset, search, setSearch } = controls;
  const opts = optionSets(props);
  const chips = activeChips(filters, defaults, sourceLabels, locked);
  const [sheet, setSheet] = useState(false);
  const show = (k: keyof JobFilters) => !(k in locked);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <SearchField
          className="min-w-0 flex-1 sm:max-w-sm"
          label="Search title, company, location or skills"
          placeholder="Search title, company…"
          value={search}
          onChange={setSearch}
        />
        <div className="ml-auto flex items-center gap-2">
          <div className="hidden md:block">
            <FilterMenu label="Sort" value={filters.sort === defaults.sort ? "" : filters.sort}
              options={[{ value: "", label: SORT_OPTIONS.find((s) => s.value === defaults.sort)!.label },
                ...SORT_OPTIONS.filter((s) => s.value !== defaults.sort)]}
              onChange={(v) => set("sort", v || defaults.sort)} />
          </div>
          <Button className="md:hidden" size="md" onClick={() => setSheet(true)}
            icon={<SlidersHorizontal className="size-4" aria-hidden />}>
            Filters{chips.length ? ` (${chips.length})` : ""}
          </Button>
        </div>
      </div>

      <div className="hidden flex-wrap items-center gap-2 md:flex" role="group" aria-label="Filters">
        {show("within") && (
          <FilterMenu label="Posted" value={String(filters.within)} options={opts.within}
            onChange={(v) => set("within", Number(v))} />
        )}
        {show("role") && <FilterMenu label="Role" value={filters.role} options={ROLE_OPTIONS} onChange={(v) => set("role", v)} />}
        {show("location") && <FilterMenu label="Location" value={filters.location} options={LOCATION_OPTIONS} onChange={(v) => set("location", v)} />}
        {show("experience") && <FilterMenu label="Experience" value={filters.experience} options={EXPERIENCE_OPTIONS} onChange={(v) => set("experience", v)} />}
        {show("source") && <FilterMenu label="Source" value={filters.source} options={opts.source} onChange={(v) => set("source", v)} />}
        {show("visited") && <FilterMenu label="Visited" value={filters.visited} options={VISITED_OPTIONS} onChange={(v) => set("visited", v)} />}
        {show("saved") && <FilterMenu label="Saved" value={filters.saved} options={SAVED_OPTIONS} onChange={(v) => set("saved", v)} />}
        {show("status") && <FilterMenu label="Status" value={filters.status} options={opts.status} onChange={(v) => set("status", v)} />}
        {show("band") && <FilterMenu label="Fit" value={filters.band} options={opts.band} onChange={(v) => set("band", v)} />}
      </div>

      <AnimatePresence initial={false}>
        {chips.length > 0 && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.16 }}
            className="overflow-hidden"
          >
            <ul aria-label="Active filters" className="flex flex-wrap items-center gap-1.5">
              <AnimatePresence initial={false}>
                {chips.map((c) => (
                  <motion.li
                    key={c.key}
                    layout
                    initial={{ opacity: 0, scale: 0.92 }}
                    animate={{ opacity: 1, scale: 1 }}
                    exit={{ opacity: 0, scale: 0.92 }}
                    transition={{ duration: 0.14 }}
                  >
                    <button
                      type="button"
                      onClick={() => remove(c.key)}
                      aria-label={`Remove filter ${c.label}`}
                      className="focus-ring inline-flex h-7 items-center gap-1 rounded-full border border-border bg-subtle pl-2.5 pr-1.5 text-xs font-medium text-fg-muted transition-colors hover:border-border-strong hover:text-fg"
                    >
                      {c.label}
                      <X className="size-3" aria-hidden />
                    </button>
                  </motion.li>
                ))}
              </AnimatePresence>
              <li>
                <button type="button" onClick={reset} className="focus-ring ml-1 rounded px-1 text-xs font-medium text-accent hover:underline">
                  Clear all
                </button>
              </li>
            </ul>
          </motion.div>
        )}
      </AnimatePresence>

      <FilterSheet open={sheet} onClose={() => setSheet(false)} {...props} />
    </div>
  );
}

function OptionGroup({ label, value, options, onChange }: {
  label: string;
  value: string;
  options: MenuOption[];
  onChange: (v: string) => void;
}) {
  return (
    <fieldset>
      <legend className="mb-2 text-[13px] font-semibold text-fg">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((o) => {
          const active = o.value === value;
          return (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onChange(o.value)}
              className={clsx(
                "focus-ring min-h-10 rounded-full border px-3.5 text-sm transition-colors",
                active ? "border-accent/40 bg-accent-soft font-medium text-accent" : "border-border bg-surface text-fg-muted",
              )}
            >
              {o.label}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

/** Phone filter sheet: edits a draft, applied in one go (one request, one history entry). */
function FilterSheet({ open, onClose, controls, defaults, locked = {}, ...rest }: Props & { open: boolean; onClose: () => void }) {
  const [draft, setDraft] = useState(controls.filters);
  useEffect(() => {
    if (open) setDraft(controls.filters);
  }, [open]);
  const opts = optionSets(rest);
  const show = (k: keyof JobFilters) => !(k in locked);
  const upd = (k: keyof JobFilters) => (v: string) =>
    setDraft((d) => ({ ...d, [k]: k === "within" ? Number(v) : v }));
  return (
    <Drawer
      open={open}
      onClose={onClose}
      title="Filters"
      side="bottom"
      footer={
        <>
          <Button className="flex-1" onClick={() => { controls.reset(); onClose(); }}>Reset</Button>
          <Button className="flex-1" variant="primary" onClick={() => { controls.setMany({ ...draft, q: controls.filters.q }); onClose(); }}>
            Apply
          </Button>
        </>
      }
    >
      <div className="space-y-6 px-5 py-5">
        <OptionGroup label="Sort by" value={draft.sort} options={SORT_OPTIONS} onChange={upd("sort")} />
        {show("within") && <OptionGroup label="Posted" value={String(draft.within)} options={opts.within} onChange={upd("within")} />}
        {show("role") && <OptionGroup label="Role" value={draft.role} options={ROLE_OPTIONS} onChange={upd("role")} />}
        {show("location") && <OptionGroup label="Location" value={draft.location} options={LOCATION_OPTIONS} onChange={upd("location")} />}
        {show("experience") && <OptionGroup label="Experience" value={draft.experience} options={EXPERIENCE_OPTIONS} onChange={upd("experience")} />}
        {show("source") && <OptionGroup label="Source" value={draft.source} options={opts.source} onChange={upd("source")} />}
        {show("visited") && <OptionGroup label="Visited" value={draft.visited} options={VISITED_OPTIONS} onChange={upd("visited")} />}
        {show("saved") && <OptionGroup label="Saved" value={draft.saved} options={SAVED_OPTIONS} onChange={upd("saved")} />}
        {show("status") && <OptionGroup label="Status" value={draft.status} options={opts.status} onChange={upd("status")} />}
        {show("band") && <OptionGroup label="Fit" value={draft.band} options={opts.band} onChange={upd("band")} />}
        <p className="text-xs text-fg-subtle">
          Only frontend, backend, full-stack and product roles asking for at most 2 years, in Lahore or
          remote-from-Pakistan, posted within 30 days, are ever listed.
        </p>
      </div>
    </Drawer>
  );
}
