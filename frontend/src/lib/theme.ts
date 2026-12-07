import { useSyncExternalStore } from "react";

export type ThemePref = "system" | "light" | "dark";
const KEY = "jobsearch.theme";
const listeners = new Set<() => void>();

function read(): ThemePref {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

const media = typeof window !== "undefined" ? window.matchMedia("(prefers-color-scheme: dark)") : null;

function apply(pref: ThemePref) {
  const dark = pref === "dark" || (pref === "system" && Boolean(media?.matches));
  document.documentElement.classList.toggle("dark", dark);
}

let current: ThemePref = typeof window !== "undefined" ? read() : "system";
media?.addEventListener("change", () => {
  if (current === "system") apply("system");
});

export function setTheme(pref: ThemePref) {
  current = pref;
  try {
    if (pref === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, pref);
  } catch {
    /* not remembered; still applied for this session */
  }
  apply(pref);
  listeners.forEach((l) => l());
}

export function useTheme(): [ThemePref, (pref: ThemePref) => void] {
  const pref = useSyncExternalStore(
    (cb) => { listeners.add(cb); return () => listeners.delete(cb); },
    () => current,
    () => "system" as ThemePref,
  );
  return [pref, setTheme];
}
