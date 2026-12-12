// Global keyboard shortcuts (§20.1): `g e` episodes, `g t` timeline, `g i` gate inbox, `g s` system,
// `/` focus search, `?` shortcut help. `j`/`k` are handled by lists that register for them.
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";

export const SHORTCUTS: [string, string][] = [
  ["g e", "Episodes"],
  ["g t", "Timeline"],
  ["g i", "Gate inbox"],
  ["g n", "New episode"],
  ["g s", "System"],
  ["/", "Search or filter"],
  ["j / k", "Next / previous event"],
  ["?", "Show shortcuts"],
];

export function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

export function useGlobalShortcuts(onHelp: () => void) {
  const navigate = useNavigate();
  const pendingG = useRef<number | null>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return;
      if (pendingG.current) {
        const to = ({ e: "/", t: "/timeline", i: "/inbox", n: "/new", s: "/system" } as Record<string, string>)[e.key];
        window.clearTimeout(pendingG.current);
        pendingG.current = null;
        if (to) {
          e.preventDefault();
          navigate(to);
        }
        return;
      }
      if (e.key === "g") {
        pendingG.current = window.setTimeout(() => (pendingG.current = null), 1200);
      } else if (e.key === "/") {
        const search = document.querySelector<HTMLElement>("[data-search]");
        if (search) {
          e.preventDefault();
          search.focus();
        }
      } else if (e.key === "?") {
        onHelp();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate, onHelp]);
}

/** j/k list navigation for the current page. */
export function useJK(onMove: (delta: 1 | -1) => void, enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return;
      if (e.key === "j") onMove(1);
      else if (e.key === "k") onMove(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onMove, enabled]);
}
