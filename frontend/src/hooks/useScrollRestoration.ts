import { useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

const positions = new Map<string, number>();
const MAX_ENTRIES = 50;

/**
 * Back / Forward return to where you were on that page (e.g. back from a job to the same spot
 * in the Discover list); any other page change starts at the top. Filter changes on the same
 * page keep the current position.
 */
export function useScrollRestoration() {
  const location = useLocation();
  const navType = useNavigationType();
  const keyRef = useRef(location.key);
  const pathRef = useRef(location.pathname);

  // Remember the position for the current history entry while the user scrolls.
  useEffect(() => {
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        positions.set(keyRef.current, window.scrollY);
        if (positions.size > MAX_ENTRIES) positions.delete(positions.keys().next().value!);
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  useLayoutEffect(() => {
    const samePage = pathRef.current === location.pathname;
    keyRef.current = location.key;
    pathRef.current = location.pathname;
    if (navType !== "POP") {
      if (!samePage) window.scrollTo({ top: 0 });
      return;
    }
    const target = positions.get(location.key);
    if (target === undefined) {
      if (!samePage) window.scrollTo({ top: 0 });
      return;
    }
    // Content may still be arriving: retry until the page is tall enough (max ~1 s).
    let tries = 0;
    let frame = 0;
    const attempt = () => {
      const reachable = document.documentElement.scrollHeight - window.innerHeight >= target - 2;
      if (reachable || tries++ > 60) {
        window.scrollTo({ top: target });
        return;
      }
      frame = requestAnimationFrame(attempt);
    };
    attempt();
    return () => cancelAnimationFrame(frame);
  }, [location.key]);
}
