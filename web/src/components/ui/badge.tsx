import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-semibold", {
  variants: {
    tone: {
      neutral: "border-border text-muted-foreground",
      ok: "border-[#4ade80]/50 text-[#4ade80]",
      warn: "border-[#f5b84a]/50 text-[#f5b84a]",
      bad: "border-[#ff7a85]/50 text-[#ff7a85]",
      info: "border-[#6aa9ff]/50 text-[#6aa9ff]",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
