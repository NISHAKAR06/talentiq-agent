import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";
import type { ConfidenceLevel, HiringOutlookLabel } from "@/types/api";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11.5px] font-medium whitespace-nowrap",
  {
    variants: {
      tone: {
        neutral: "border-line bg-subtle text-ink-secondary",
        indigo: "border-indigo-200 bg-accent-soft text-accent",
        emerald: "border-emerald-200 bg-emerald-50 text-emerald-700",
        amber: "border-amber-200 bg-amber-50 text-amber-800",
        rose: "border-rose-200 bg-rose-50 text-rose-700",
      },
    },
    defaultVariants: {
      tone: "neutral",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}

export function ConfidenceBadge({ level }: { level: ConfidenceLevel }) {
  const tone = level === "High" ? "emerald" : level === "Medium" ? "amber" : "rose";
  return <Badge tone={tone}>{level} confidence</Badge>;
}

export function OutlookBadge({ label }: { label: HiringOutlookLabel | string }) {
  const tone =
    label === "Favourable" ? "emerald" : label === "Competitive" ? "amber" : label === "Hard to fill" ? "rose" : "neutral";
  return <Badge tone={tone}>{label}</Badge>;
}

