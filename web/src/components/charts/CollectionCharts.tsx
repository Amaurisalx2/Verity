import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, XAxis, YAxis } from "recharts";
import type { PaperRow } from "../../api/types";
import { BarList } from "./BarList";
import {
  RECOMMENDATION_COLOURS, VERDICT_COLOURS, VERDICT_ORDER, coverageByPaper, recommendationData, verdictsByPaper,
} from "./chartData";
import "./charts.css";

export function RecommendationChart({ counts }: { counts: Record<string, number> }) {
  const data = recommendationData(counts).map((d) => ({ ...d, total: d.value, label: String(d.value) }));
  return <BarList title="Distribution of recommendations" data={data} colours={RECOMMENDATION_COLOURS} headingLevel={3} />;
}

export function CoverageByPaperChart({ rows }: { rows: PaperRow[] }) {
  const data = coverageByPaper(rows).map((d) => ({ ...d, label: `${d.label} claims` }));
  return <BarList title="Claims independently verified, by paper" data={data} />;
}

/** Stacked verdict counts per paper; segments carry their number, the legend and table carry the names. */
export function VerdictsByPaperChart({ rows }: { rows: PaperRow[] }) {
  const data = verdictsByPaper(rows);
  const title = "Claim verdicts, by paper";
  return (
    <section className="chart-block" aria-label={title}>
      <h3>{title}</h3>
      <div className="chart-legend">
        {VERDICT_ORDER.map((v) => <span key={v}><span className="sw" style={{ background: VERDICT_COLOURS[v] }} />{v}</span>)}
      </div>
      <div style={{ width: "100%", height: 34 * data.length + 40 }} role="img"
        aria-label={`${title}: ${data.map((r) => `${r.paper_id} ${VERDICT_ORDER.map((v) => `${r[v]} ${v}`).join(", ")}`).join("; ")}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 20, bottom: 4, left: 8 }}>
            <CartesianGrid horizontal={false} />
            <XAxis type="number" allowDecimals={false} />
            <YAxis type="category" dataKey="paper_id" width={70} interval={0} />
            {VERDICT_ORDER.map((v) => (
              <Bar key={v} dataKey={v} stackId="v" fill={VERDICT_COLOURS[v]} isAnimationActive={false}>
                <LabelList dataKey={v} position="center" fill="#fff" fontSize={12}
                  formatter={(n: number) => (n > 0 ? n : "")} />
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <table className="chart-table">
        <caption className="sr-only">{title}</caption>
        <thead><tr><th scope="col">Paper</th>{VERDICT_ORDER.map((v) => <th scope="col" key={v}>{v}</th>)}</tr></thead>
        <tbody>
          {data.map((r) => (
            <tr key={r.paper_id}><th scope="row">{r.paper_id}</th>{VERDICT_ORDER.map((v) => <td key={v}>{r[v]}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
