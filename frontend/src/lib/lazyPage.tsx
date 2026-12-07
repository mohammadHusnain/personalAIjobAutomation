import { lazy, useState, type ComponentType, type ReactElement } from "react";

export type LazyPage = (() => ReactElement) & {
  /** Start downloading the page's code (safe to call any number of times). */
  preload: () => Promise<unknown>;
};

/**
 * A route page that is its own chunk but can be preloaded. Once its code has loaded, it renders
 * directly instead of through React.lazy, so navigating to it never shows a loading placeholder
 * (React keeps a placeholder up for ~300 ms once it has shown one).
 *
 * Which component to use is decided once per mount: switching from the lazy wrapper to the
 * loaded component mid-life would remount the page and lose its state.
 */
export function lazyPage(factory: () => Promise<{ default: ComponentType }>): LazyPage {
  let Loaded: ComponentType | null = null;
  let promise: Promise<{ default: ComponentType }> | null = null;
  const load = () => {
    if (!promise) {
      promise = factory().then((mod) => {
        Loaded = mod.default;
        return mod;
      });
      // A failed download may be retried later (e.g. the server was restarting).
      promise.catch(() => { promise = null; });
    }
    return promise;
  };
  const Lazy = lazy(load);
  function Page() {
    const [Component] = useState<ComponentType>(() => Loaded ?? Lazy);
    return <Component />;
  }
  return Object.assign(Page, { preload: load });
}
