import { BarList } from "./BarList";
import { VERDICT_COLOURS, verdictData } from "./chartData";

/** Claim verdict counts as labelled bars (with a text-table equivalent). */
export function VerdictBars({ verdicts, title = "Claim verdicts" }: { verdicts: Record<string, number>; title?: string }) {
  const data = verdictData(verdicts).map((d) => ({ ...d, total: d.value, label: String(d.value) }));
  const max = Math.max(1, ...data.map((d) => d.value));
  return <BarList title={title} data={data} colours={VERDICT_COLOURS} max={max} />;
}
