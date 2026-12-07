import clsx from "clsx";
import {
  Bookmark, Briefcase, Building2, ChevronRight, ClipboardCheck, Compass, Eye, FileBarChart, LayoutDashboard,
  Menu as MenuIcon, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Radar, Settings, Sparkles, Sun,
  type LucideIcon,
} from "lucide-react";
import { m as motion } from "motion/react";
import { Suspense, useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate, useOutlet } from "react-router-dom";
import { RefreshButton, RefreshProvider, RefreshStatusLine } from "../features/refresh/refresh";
import { useScrollRestoration } from "../hooks/useScrollRestoration";
import { PRELOAD_BY_PATH, preloadLikelyPages } from "../lib/pages";
import { RouteErrorBoundary } from "./RouteErrorBoundary";
import { useTheme, type ThemePref } from "../lib/theme";
import { Drawer, IconButton, Menu, PageSkeleton, SearchField, Tooltip, TooltipProvider } from "./ui";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Workspace",
    items: [
      { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
      { to: "/jobs", label: "Discover", icon: Compass },
      { to: "/saved", label: "Saved", icon: Bookmark },
      { to: "/visited", label: "Visited", icon: Eye },
    ],
  },
  {
    group: "Apply",
    items: [
      { to: "/matches", label: "AI Matches", icon: Sparkles },
      { to: "/applications", label: "Applications", icon: ClipboardCheck },
    ],
  },
  {
    group: "Research",
    items: [
      { to: "/companies", label: "Companies", icon: Building2 },
      { to: "/reports", label: "Reports", icon: FileBarChart },
    ],
  },
  {
    group: "System",
    items: [
      { to: "/sources", label: "Sources", icon: Radar },
      { to: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

const TITLES: [RegExp, string, string?][] = [
  [/^\/$/, "Overview"],
  [/^\/jobs\/[^/]+$/, "Job", "/jobs"],
  [/^\/jobs/, "Discover"],
  [/^\/saved/, "Saved"],
  [/^\/visited/, "Visited"],
  [/^\/(matches|scoring)/, "AI Matches"],
  [/^\/applications/, "Applications"],
  [/^\/companies/, "Companies"],
  [/^\/reports/, "Reports"],
  [/^\/sources/, "Sources"],
  [/^\/settings/, "Settings"],
];

function useCollapsed(): [boolean, (v: boolean) => void] {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem("jobsearch.sidebar") === "collapsed";
    } catch {
      return false;
    }
  });
  const set = (v: boolean) => {
    setCollapsed(v);
    try {
      localStorage.setItem("jobsearch.sidebar", v ? "collapsed" : "open");
    } catch {
      /* per-session only */
    }
  };
  return [collapsed, set];
}

function Brand({ collapsed }: { collapsed: boolean }) {
  return (
    <Link to="/" className="focus-ring flex items-center gap-2.5 rounded-md px-1.5" aria-label="Job Search — overview">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-fg shadow-card">
        <Briefcase className="size-4" aria-hidden />
      </span>
      {!collapsed && (
        <span className="min-w-0 leading-tight">
          <span className="block text-sm font-semibold text-fg">Job Search</span>
          <span className="block text-[11px] text-fg-subtle">Personal assistant</span>
        </span>
      )}
    </Link>
  );
}

function SidebarNav({ collapsed, onNavigate, indicatorId }: { collapsed: boolean; onNavigate?: () => void; indicatorId: string }) {
  const { pathname } = useLocation();
  return (
    <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-2.5 py-2">
      {NAV.map(({ group, items }) => (
        <div key={group}>
          {collapsed ? (
            <div className="mx-2 mb-2 border-t border-border" aria-hidden />
          ) : (
            <p className="mb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">{group}</p>
          )}
          <ul className="space-y-0.5">
            {items.map(({ to, label, icon: Icon, end }) => {
              const active = end ? pathname === to : pathname === to || pathname.startsWith(`${to}/`)
                || (to === "/matches" && pathname.startsWith("/scoring"));
              return (
                <li key={to}>
                  <Tooltip content={label} side="right" disabled={!collapsed}>
                    <NavLink
                      to={to}
                      end={end}
                      onClick={onNavigate}
                      onMouseEnter={() => void PRELOAD_BY_PATH[to]?.().catch(() => undefined)}
                      onFocus={() => void PRELOAD_BY_PATH[to]?.().catch(() => undefined)}
                      aria-current={active ? "page" : undefined}
                      className={clsx(
                        "focus-ring relative flex h-9 items-center gap-3 rounded-control text-sm font-medium transition-colors duration-150",
                        collapsed ? "justify-center px-0" : "px-2.5",
                        active ? "text-fg" : "text-fg-muted hover:bg-subtle hover:text-fg",
                      )}
                    >
                      {active && (
                        <motion.span
                          layoutId={indicatorId}
                          className="absolute inset-0 rounded-control border border-border bg-surface shadow-card"
                          transition={{ type: "spring", stiffness: 520, damping: 42 }}
                        />
                      )}
                      <Icon className={clsx("relative size-4 shrink-0", active && "text-accent")} aria-hidden />
                      {!collapsed && <span className="relative truncate">{label}</span>}
                      {collapsed && <span className="sr-only">{label}</span>}
                    </NavLink>
                  </Tooltip>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function SidebarFooter({ collapsed }: { collapsed: boolean }) {
  if (collapsed) return null;
  return (
    <p className="border-t border-border px-4 py-3 text-[11px] leading-snug text-fg-subtle">
      Runs only on this computer. Nothing is ever submitted or sent for you.
    </p>
  );
}

const THEME_ICON: Record<ThemePref, LucideIcon> = { system: Monitor, light: Sun, dark: Moon };

function ThemeMenu() {
  const [pref, setPref] = useTheme();
  const Icon = THEME_ICON[pref];
  return (
    <Menu
      trigger={
        <IconButton label={`Theme: ${pref}`} size="sm" variant="ghost">
          <Icon className="size-4" />
        </IconButton>
      }
      items={(["system", "light", "dark"] as ThemePref[]).map((p) => {
        const I = THEME_ICON[p];
        return { label: p === "system" ? "System" : p === "light" ? "Light" : "Dark", icon: <I />, checked: pref === p, onSelect: () => setPref(p) };
      })}
    />
  );
}

function HeaderSearch() {
  const navigate = useNavigate();
  const [value, setValue] = useState("");
  return (
    <SearchField
      className="hidden w-64 md:block lg:w-72"
      label="Search all jobs"
      placeholder="Search jobs or companies…"
      value={value}
      onChange={setValue}
      onSubmit={() => {
        const q = value.trim();
        navigate(q ? `/jobs?q=${encodeURIComponent(q)}&within=30` : "/jobs");
        setValue("");
      }}
    />
  );
}

function Header({ onMenu }: { onMenu: () => void }) {
  const { pathname } = useLocation();
  const match = TITLES.find(([re]) => re.test(pathname));
  const title = match?.[1] ?? "Not found";
  const parent = match?.[2];
  return (
    <header className="sticky top-0 z-30 border-b border-border bg-bg/95">
      <div className="mx-auto flex h-14 max-w-[1200px] items-center gap-3 px-4 sm:px-6 lg:px-8">
        <IconButton label="Open menu" size="sm" className="lg:hidden" onClick={onMenu}>
          <MenuIcon className="size-4" />
        </IconButton>
        <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
          <ol className="flex items-center gap-1.5 text-sm">
            {parent && (
              <>
                <li><Link to={parent} className="focus-ring rounded text-fg-subtle hover:text-fg">Discover</Link></li>
                <li aria-hidden><ChevronRight className="size-3.5 text-fg-subtle" /></li>
              </>
            )}
            <li className="truncate font-medium text-fg" aria-current="page">{title}</li>
          </ol>
        </nav>
        <HeaderSearch />
        <RefreshStatusLine className="hidden text-xs xl:inline-flex" />
        <div className="hidden sm:block"><RefreshButton /></div>
        <div className="sm:hidden"><RefreshButton compact /></div>
        <ThemeMenu />
      </div>
    </header>
  );
}

export function Layout() {
  const [collapsed, setCollapsed] = useCollapsed();
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const outlet = useOutlet();

  useEffect(() => setMobileOpen(false), [location.pathname]);
  useScrollRestoration();
  useEffect(() => preloadLikelyPages(), []);

  return (
    <TooltipProvider delayDuration={250}>
      <RefreshProvider>
        <a href="#main" className="focus-ring sr-only z-[80] rounded-md bg-surface px-3 py-2 text-sm focus:not-sr-only focus:fixed focus:left-3 focus:top-3">
          Skip to content
        </a>
        <div className="flex min-h-full">
          <aside
            className={clsx(
              "sticky top-0 hidden h-screen shrink-0 flex-col border-r border-border bg-bg transition-[width] duration-200 ease-out lg:flex",
              collapsed ? "w-16" : "w-60",
            )}
          >
            <div className={clsx("flex h-14 items-center", collapsed ? "justify-center px-2" : "justify-between px-3")}>
              <Brand collapsed={collapsed} />
              {!collapsed && (
                <IconButton label="Collapse sidebar" size="sm" onClick={() => setCollapsed(true)}>
                  <PanelLeftClose className="size-4" />
                </IconButton>
              )}
            </div>
            <SidebarNav collapsed={collapsed} indicatorId="nav-desktop" />
            {collapsed && (
              <div className="flex justify-center py-3">
                <Tooltip content="Expand sidebar" side="right">
                  <IconButton label="Expand sidebar" size="sm" onClick={() => setCollapsed(false)}>
                    <PanelLeftOpen className="size-4" />
                  </IconButton>
                </Tooltip>
              </div>
            )}
            <SidebarFooter collapsed={collapsed} />
          </aside>

          <Drawer open={mobileOpen} onClose={() => setMobileOpen(false)} title="Menu" side="left" width="w-72" hideTitle>
            <div className="flex h-full flex-col">
              <div className="flex h-14 items-center px-3"><Brand collapsed={false} /></div>
              <SidebarNav collapsed={false} onNavigate={() => setMobileOpen(false)} indicatorId="nav-mobile" />
              <div className="border-t border-border px-4 py-3 text-xs"><RefreshStatusLine /></div>
              <SidebarFooter collapsed={false} />
            </div>
          </Drawer>

          <div className="flex min-w-0 flex-1 flex-col">
            <Header onMenu={() => setMobileOpen(true)} />
            <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1200px] flex-1 px-4 pb-16 pt-6 outline-none sm:px-6 lg:px-8">
              <motion.div
                key={location.pathname}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
              >
                <RouteErrorBoundary resetKey={location.pathname}>
                  <Suspense fallback={<PageSkeleton />}>{outlet}</Suspense>
                </RouteErrorBoundary>
              </motion.div>
            </main>
          </div>
        </div>
      </RefreshProvider>
    </TooltipProvider>
  );
}
