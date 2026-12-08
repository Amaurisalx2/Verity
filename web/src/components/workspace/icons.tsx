import {
  AlertTriangle, ArrowDownCircle, Ban, Check, CircleDashed, Clock, Eye, Flag, Hourglass, Loader2, Minus, PencilLine, ShieldCheck, Sparkles, X,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { IconName, StatusView, Tone } from "./present";

const ICONS: Record<IconName, LucideIcon> = {
  dashed: CircleDashed, clock: Clock, spinner: Loader2, hourglass: Hourglass, check: Check, eye: Eye, x: X, ban: Ban, minus: Minus,
  "shield-check": ShieldCheck, pencil: PencilLine, "arrow-down": ArrowDownCircle, flag: Flag, sparkles: Sparkles, alert: AlertTriangle,
};

export const TONE_TEXT: Record<Tone, string> = {
  neutral: "text-muted-foreground", ok: "text-[#4ade80]", warn: "text-[#f5b84a]", bad: "text-[#ff7a85]", info: "text-[#6aa9ff]",
};
export const TONE_BORDER: Record<Tone, string> = {
  neutral: "border-border", ok: "border-[#4ade80]/50", warn: "border-[#f5b84a]/50", bad: "border-[#ff7a85]/50", info: "border-[#6aa9ff]/50",
};

export function StatusIcon({ icon, className }: { icon: IconName; className?: string }) {
  const Icon = ICONS[icon];
  return <Icon aria-hidden size={14} className={cn(icon === "spinner" && "motion-safe:animate-spin", className)} />;
}

/** A status is always an icon AND a text label, never colour alone. */
export function StatusPill({ view, label, className }: { view: StatusView; label?: string; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-semibold", TONE_BORDER[view.tone], TONE_TEXT[view.tone], className)}>
      <StatusIcon icon={view.icon} />
      {label ?? view.label}
    </span>
  );
}
