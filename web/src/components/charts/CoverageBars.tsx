import type { Coverage } from "../../api/types";
import { BarList } from "./BarList";
import { coverageData, coverageSentence } from "./chartData";

/** The coverage fields of plan 8.4 as labelled bars; every ratio is shown with its counts. */
export function CoverageBars({ coverage, title = "Verification coverage" }: { coverage: Coverage; title?: string }) {
  return (
    <div>
      <BarList title={title} data={coverageData(coverage)} />
      <p className="muted">{coverageSentence(coverage)}.</p>
    </div>
  );
}
