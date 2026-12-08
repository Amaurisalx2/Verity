import { cn } from "@/lib/utils";

/** Bars of real microphone levels (live or the finished take). Decorative: the recording state is announced in text. */
export function Waveform({ levels, bars = 48, className }: { levels: number[]; bars?: number; className?: string }) {
  const padded = levels.length >= bars ? levels.slice(-bars) : [...new Array<number>(bars - levels.length).fill(0), ...levels];
  return (
    <svg aria-hidden="true" viewBox={`0 0 ${bars * 4} 32`} preserveAspectRatio="none" className={cn("h-8 w-full text-primary", className)}>
      {padded.map((v, i) => {
        const h = Math.max(1.5, Math.min(1, v) * 30);
        return <rect key={i} x={i * 4 + 0.5} y={16 - h / 2} width={2.5} height={h} rx={1.25} fill="currentColor" opacity={v > 0 ? 0.95 : 0.3} />;
      })}
    </svg>
  );
}
