import clsx from "clsx";
import { ChevronDown, Search, X } from "lucide-react";
import { forwardRef, useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

export const inputClass = clsx(
  "block w-full rounded-control border border-border bg-surface px-3 py-2 text-sm text-fg shadow-card",
  "placeholder:text-fg-subtle transition-[border-color,box-shadow] duration-150",
  "hover:border-border-strong focus:border-ring focus:outline-none focus:ring-2 focus:ring-ring/30",
  "disabled:cursor-not-allowed disabled:bg-subtle disabled:text-fg-subtle read-only:bg-subtle",
  "aria-[invalid=true]:border-danger aria-[invalid=true]:focus:ring-danger/30",
);

/** Label + control + hint/error. The control gets the id, so the label is always associated. */
export function Field({ label, hint, error, children, htmlFor }: {
  label: string;
  hint?: ReactNode;
  error?: string;
  children: ReactNode;
  htmlFor?: string;
}) {
  return (
    <div>
      <label htmlFor={htmlFor} className="mb-1.5 block text-[13px] font-medium text-fg">
        {label}
      </label>
      {children}
      {error ? (
        <p role="alert" className="mt-1 text-xs text-danger">{error}</p>
      ) : hint ? (
        <p className="mt-1 text-xs text-fg-subtle">{hint}</p>
      ) : null}
    </div>
  );
}

/** Field + input in one, with ids wired up. */
export const TextField = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  hint?: ReactNode;
  error?: string;
}>(function TextField({ label, hint, error, className, id, ...rest }, ref) {
  const auto = useId();
  const fieldId = id ?? auto;
  return (
    <Field label={label} hint={hint} error={error} htmlFor={fieldId}>
      <input ref={ref} id={fieldId} aria-invalid={error ? true : undefined} className={clsx(inputClass, className)} {...rest} />
    </Field>
  );
});

/** Native select (best keyboard + mobile behaviour), styled to match. */
export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <div className={clsx("relative", className)}>
      <select {...rest} className={clsx(inputClass, "appearance-none pr-8")}>
        {children}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 text-fg-subtle" aria-hidden />
    </div>
  );
}

export function SearchField({ value, onChange, placeholder = "Search…", label, className, onSubmit }: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  label: string;
  className?: string;
  onSubmit?: () => void;
}) {
  return (
    <div className={clsx("relative", className)}>
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-subtle" aria-hidden />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && onSubmit) onSubmit();
          if (e.key === "Escape" && value) { e.stopPropagation(); onChange(""); }
        }}
        placeholder={placeholder}
        aria-label={label}
        className={clsx(inputClass, "pl-9 pr-8 [&::-webkit-search-cancel-button]:hidden")}
      />
      {value && (
        <button
          type="button"
          aria-label="Clear search"
          onClick={() => onChange("")}
          className="focus-ring absolute right-2 top-1/2 flex size-5 -translate-y-1/2 items-center justify-center rounded text-fg-subtle hover:text-fg"
        >
          <X className="size-3.5" />
        </button>
      )}
    </div>
  );
}

export function Checkbox({ label, checked, onChange, description }: {
  label: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  description?: ReactNode;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 text-sm text-fg">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="focus-ring mt-0.5 size-4 shrink-0 rounded border-border-strong accent-[var(--primary)]"
      />
      <span>
        {label}
        {description && <span className="mt-0.5 block text-xs text-fg-subtle">{description}</span>}
      </span>
    </label>
  );
}

export function Textarea({ className, ...rest }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...rest} className={clsx(inputClass, "leading-relaxed", className)} />;
}
