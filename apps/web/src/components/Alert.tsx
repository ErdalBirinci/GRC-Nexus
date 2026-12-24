import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "../lib/cn";

type AlertTone = "info" | "danger";

interface AlertProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  tone?: AlertTone;
  title?: ReactNode;
  children: ReactNode;
}

export function Alert({ tone = "info", title, children, className, ...props }: AlertProps) {
  return (
    <div
      className={cn("alert", `alert-${tone}`, className)}
      role={tone === "danger" ? "alert" : undefined}
      {...props}
    >
      {title ? <p className="alert-title">{title}</p> : null}
      <div className="alert-body">{children}</div>
    </div>
  );
}
