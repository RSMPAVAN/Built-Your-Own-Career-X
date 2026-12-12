// Relative + absolute IST timestamps (§20.1). Re-renders every 30 s so "2m ago" stays true.
import { useEffect, useState } from "react";
import { formatIst, formatIstTime, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

export function Time({ iso, mode = "both", className }: { iso: string; mode?: "both" | "relative" | "absolute" | "clock"; className?: string }) {
  const now = useNow();
  const abs = formatIst(iso);
  const rel = formatRelative(iso, now);
  return (
    <time dateTime={iso} title={abs} className={cn("tnum whitespace-nowrap", className)}>
      {mode === "relative" && rel}
      {mode === "absolute" && abs}
      {mode === "clock" && formatIstTime(iso)}
      {mode === "both" && (
        <>
          {rel} <span className="text-muted-foreground">· {abs}</span>
        </>
      )}
    </time>
  );
}
