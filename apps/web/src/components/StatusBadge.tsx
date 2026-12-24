import type { ReactNode } from "react";

import { cn } from "../lib/cn";

type StatusTone = "neutral" | "success" | "warning" | "info";

interface StatusBadgeProps {
  tone?: StatusTone;
  children: ReactNode;
  className?: string;
}

export function StatusBadge({ tone = "neutral", children, className }: StatusBadgeProps) {
  return (
    <span className={cn("status-badge", `status-${tone}`, className)}>
      <span className="status-dot" aria-hidden="true" />
      {children}
    </span>
  );
}
