import clsx from "clsx";
import { ExternalLink, Loader2 } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link, type LinkProps } from "react-router-dom";
import { safeUrl } from "../../lib/format";

export type Variant = "primary" | "secondary" | "tertiary" | "ghost" | "danger" | "success";
export type Size = "sm" | "md";

export const VARIANTS: Record<Variant, string> = {
  primary: "bg-primary text-primary-fg shadow-card hover:bg-primary-hover disabled:opacity-50",
  secondary:
    "border border-border bg-surface text-fg shadow-card hover:border-border-strong hover:bg-subtle disabled:text-fg-subtle",
  tertiary: "text-accent hover:bg-accent-soft disabled:opacity-50",
  ghost: "text-fg-muted hover:bg-subtle hover:text-fg disabled:opacity-50",
  danger: "border border-border bg-surface text-danger hover:border-danger/40 hover:bg-danger-soft disabled:opacity-50",
  success: "bg-emerald-700 text-white shadow-card hover:bg-emerald-800 disabled:opacity-50",
};

const SIZES: Record<Size, string> = {
  sm: "h-8 gap-1.5 px-2.5 text-[13px]",
  md: "h-9 gap-2 px-3.5 text-sm",
};

export const buttonClass = (variant: Variant = "secondary", size: Size = "md", className?: string) =>
  clsx(
    "focus-ring inline-flex shrink-0 select-none items-center justify-center whitespace-nowrap rounded-control font-medium",
    "transition-[background-color,border-color,color,box-shadow,transform,opacity] duration-150 active:scale-[0.98]",
    "disabled:cursor-not-allowed disabled:active:scale-100",
    SIZES[size],
    VARIANTS[variant],
    className,
  );

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: ReactNode;
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", loading = false, icon, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      {...rest}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={buttonClass(variant, size, className)}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

/** Square icon-only button. `label` is required: it becomes the accessible name. */
export const IconButton = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & {
  label: string;
  variant?: Variant;
  size?: Size;
}>(function IconButton({ label, variant = "ghost", size = "md", className, children, type = "button", ...rest }, ref) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      {...rest}
      className={clsx(buttonClass(variant, size, className), "px-0", size === "sm" ? "w-8" : "w-9")}
    >
      {children}
    </button>
  );
});

export function ButtonLink({ variant = "secondary", size = "md", className, icon, children, ...rest }: LinkProps & {
  variant?: Variant;
  size?: Size;
  icon?: ReactNode;
}) {
  return (
    <Link {...rest} className={buttonClass(variant, size, className as string)}>
      {icon}
      {children}
    </Link>
  );
}

/** An external link styled as a button. Only http(s) URLs render; opens with noopener/noreferrer. */
export function ExternalLinkButton({ href, children, variant = "secondary", size = "md", className }: {
  href: string | null | undefined;
  children: ReactNode;
  variant?: Variant;
  size?: Size;
  className?: string;
}) {
  const url = safeUrl(href);
  if (!url) return null;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(e) => e.stopPropagation()}
      className={buttonClass(variant, size, className)}
    >
      {children}
      <ExternalLink className="size-3.5 opacity-70" aria-hidden />
    </a>
  );
}
