import clsx from "clsx";
import { Check, ChevronDown, X } from "lucide-react";
import { AnimatePresence, m as motion } from "motion/react";
import { Dialog as RDialog, DropdownMenu as RMenu, Tooltip as RTooltip } from "radix-ui";
import type { ReactNode } from "react";

const EASE = [0.22, 1, 0.36, 1] as const;

/**
 * Modal dialog: focus is trapped, Escape and the backdrop close it, focus returns to the
 * trigger afterwards (Radix), with a short fade/scale (Motion, off for reduced motion).
 */
export function Dialog({ open, title, description, onClose, children, footer, size = "md" }: {
  open: boolean;
  title: string;
  description?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg";
}) {
  return (
    <RDialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <AnimatePresence>
        {open && (
          <RDialog.Portal forceMount>
            <RDialog.Overlay asChild forceMount>
              <motion.div
                className="fixed inset-0 z-50 bg-overlay"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.18 }}
              />
            </RDialog.Overlay>
            <div className="pointer-events-none fixed inset-0 z-50 flex items-end justify-center p-0 sm:items-center sm:p-4">
              <RDialog.Content asChild forceMount>
                <motion.div
                  className={clsx(
                    "pointer-events-auto flex max-h-[92vh] w-full flex-col rounded-t-dialog border border-border bg-elevated shadow-overlay sm:rounded-dialog",
                    size === "sm" ? "sm:max-w-md" : size === "lg" ? "sm:max-w-2xl" : "sm:max-w-lg",
                  )}
                  initial={{ opacity: 0, y: 12, scale: 0.98 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 8, scale: 0.98 }}
                  transition={{ duration: 0.22, ease: EASE }}
                >
                  <header className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
                    <div className="min-w-0">
                      <RDialog.Title className="font-semibold text-fg">{title}</RDialog.Title>
                      {description ? (
                        <RDialog.Description className="mt-0.5 text-sm text-fg-muted">{description}</RDialog.Description>
                      ) : (
                        <RDialog.Description className="sr-only">{title}</RDialog.Description>
                      )}
                    </div>
                    <RDialog.Close className="focus-ring -mr-1 rounded-control p-1 text-fg-subtle transition-colors hover:bg-subtle hover:text-fg" aria-label="Close">
                      <X className="size-4" />
                    </RDialog.Close>
                  </header>
                  <div className="overflow-y-auto px-5 py-4">{children}</div>
                  {footer && (
                    <footer className="flex flex-col-reverse gap-2 border-t border-border px-5 py-3 sm:flex-row sm:justify-end">
                      {footer}
                    </footer>
                  )}
                </motion.div>
              </RDialog.Content>
            </div>
          </RDialog.Portal>
        )}
      </AnimatePresence>
    </RDialog.Root>
  );
}

/** Side or bottom sheet (mobile navigation, filters, company details). Same a11y as Dialog. */
export function Drawer({ open, onClose, title, side = "right", children, footer, hideTitle = false, width = "w-[22rem]" }: {
  open: boolean;
  onClose: () => void;
  title: string;
  side?: "left" | "right" | "bottom";
  children: ReactNode;
  footer?: ReactNode;
  hideTitle?: boolean;
  width?: string;
}) {
  const from = side === "left" ? { x: "-100%" } : side === "right" ? { x: "100%" } : { y: "100%" };
  const to = side === "bottom" ? { y: 0 } : { x: 0 };
  return (
    <RDialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <AnimatePresence>
        {open && (
          <RDialog.Portal forceMount>
            <RDialog.Overlay asChild forceMount>
              <motion.div
                className="fixed inset-0 z-50 bg-overlay"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.2 }}
              />
            </RDialog.Overlay>
            <RDialog.Content asChild forceMount>
              <motion.div
                className={clsx(
                  "fixed z-50 flex flex-col border-border bg-elevated shadow-overlay",
                  side === "left" && `inset-y-0 left-0 max-w-[88vw] border-r ${width}`,
                  side === "right" && `inset-y-0 right-0 max-w-[92vw] border-l ${width}`,
                  side === "bottom" && "inset-x-0 bottom-0 max-h-[88vh] rounded-t-dialog border-t",
                )}
                initial={from}
                animate={to}
                exit={from}
                transition={{ duration: 0.24, ease: EASE }}
              >
                <header className={clsx("flex items-center justify-between gap-3 px-5 py-4", hideTitle ? "absolute right-0 top-0 z-10" : "border-b border-border")}>
                  <RDialog.Title className={clsx("font-semibold text-fg", hideTitle && "sr-only")}>{title}</RDialog.Title>
                  <RDialog.Description className="sr-only">{title}</RDialog.Description>
                  <RDialog.Close className="focus-ring rounded-control p-1 text-fg-subtle transition-colors hover:bg-subtle hover:text-fg" aria-label="Close">
                    <X className="size-4" />
                  </RDialog.Close>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
                {footer && <footer className="flex gap-2 border-t border-border px-5 py-3">{footer}</footer>}
              </motion.div>
            </RDialog.Content>
          </RDialog.Portal>
        )}
      </AnimatePresence>
    </RDialog.Root>
  );
}

export const TooltipProvider = RTooltip.Provider;

export function Tooltip({ content, children, side = "top", disabled = false }: {
  content: ReactNode;
  children: ReactNode;
  side?: "top" | "right" | "bottom" | "left";
  disabled?: boolean;
}) {
  if (disabled || !content) return <>{children}</>;
  return (
    <RTooltip.Root>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content
          side={side}
          sideOffset={6}
          className="z-[60] max-w-xs rounded-md bg-fg px-2.5 py-1.5 text-xs text-bg shadow-raised data-[state=delayed-open]:animate-[fade-in_120ms_ease-out]"
        >
          {content}
        </RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

export interface MenuOption {
  value: string;
  label: string;
  hint?: string;
}

/**
 * Compact single-choice filter: a pill button that opens a keyboard-navigable radio menu.
 * Active filters show their value in the pill so the current selection is always visible.
 */
export function FilterMenu({ label, value, options, onChange, icon }: {
  label: string;
  value: string;
  options: MenuOption[];
  onChange: (value: string) => void;
  icon?: ReactNode;
}) {
  const current = options.find((o) => o.value === value);
  const active = value !== "" && value !== options[0]?.value;
  return (
    <RMenu.Root modal={false}>
      <RMenu.Trigger
        className={clsx(
          "focus-ring inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[13px] font-medium transition-colors duration-150",
          active
            ? "border-accent/30 bg-accent-soft text-accent"
            : "border-border bg-surface text-fg-muted hover:border-border-strong hover:text-fg",
        )}
      >
        {icon}
        <span>{label}{active && current ? ":" : ""}</span>
        {active && current && <span className="max-w-[10rem] truncate font-semibold">{current.label}</span>}
        <ChevronDown className="size-3.5 opacity-60" aria-hidden />
      </RMenu.Trigger>
      <RMenu.Portal>
        <RMenu.Content
          align="start"
          sideOffset={6}
          className="z-50 min-w-[12rem] origin-[var(--radix-dropdown-menu-content-transform-origin)] rounded-card border border-border bg-elevated p-1 shadow-raised data-[state=open]:animate-[menu-in_160ms_var(--ease-out-soft)]"
        >
          <RMenu.Label className="px-2.5 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">{label}</RMenu.Label>
          <RMenu.RadioGroup value={value} onValueChange={onChange}>
            {options.map((o) => (
              <RMenu.RadioItem
                key={o.value}
                value={o.value}
                className="relative flex cursor-pointer select-none items-center gap-2 rounded-md py-1.5 pl-8 pr-3 text-sm text-fg outline-none data-[highlighted]:bg-subtle"
              >
                <RMenu.ItemIndicator className="absolute left-2.5">
                  <Check className="size-3.5 text-accent" />
                </RMenu.ItemIndicator>
                <span className="flex-1">{o.label}</span>
                {o.hint && <span className="text-xs tabular-nums text-fg-subtle">{o.hint}</span>}
              </RMenu.RadioItem>
            ))}
          </RMenu.RadioGroup>
        </RMenu.Content>
      </RMenu.Portal>
    </RMenu.Root>
  );
}

/** Generic action menu (e.g. theme picker). */
export function Menu({ trigger, items, align = "end" }: {
  trigger: ReactNode;
  items: { label: string; icon?: ReactNode; onSelect: () => void; checked?: boolean }[];
  align?: "start" | "end";
}) {
  return (
    <RMenu.Root modal={false}>
      <RMenu.Trigger asChild>{trigger}</RMenu.Trigger>
      <RMenu.Portal>
        <RMenu.Content
          align={align}
          sideOffset={6}
          className="z-50 min-w-[10rem] rounded-card border border-border bg-elevated p-1 shadow-raised data-[state=open]:animate-[menu-in_160ms_var(--ease-out-soft)]"
        >
          {items.map((i) => (
            <RMenu.Item
              key={i.label}
              onSelect={i.onSelect}
              className="flex cursor-pointer select-none items-center gap-2 rounded-md px-2.5 py-1.5 text-sm text-fg outline-none data-[highlighted]:bg-subtle"
            >
              <span className="text-fg-subtle [&>svg]:size-4">{i.icon}</span>
              <span className="flex-1">{i.label}</span>
              {i.checked && <Check className="size-3.5 text-accent" aria-label="selected" />}
            </RMenu.Item>
          ))}
        </RMenu.Content>
      </RMenu.Portal>
    </RMenu.Root>
  );
}
