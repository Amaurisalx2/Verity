import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, XAxis, YAxis } from "recharts";
import type { CSSProperties } from "react";
import type { RatioDatum } from "./chartData";
import "./charts.css";

interface BarLabelProps { x?: number | string; y?: number | string; width?: number | string; height?: number | string; value?: unknown }

/** Horizontal bars, each labelled with its name (axis) and number (end of bar), plus a table with the same numbers. */
export function BarList({ title, data, colours, headingLevel = 3, max }: {
  title: string;
  data: RatioDatum[];
  colours?: Record<string, string>;
  headingLevel?: 2 | 3 | 4;
  max?: number;
}) {
  const H = `h${headingLevel}` as "h3";
  const domainMax = max ?? Math.max(1, ...data.map((d) => d.total));
  const style: CSSProperties = { width: "100%", height: 34 * data.length + 30 };
  return (
    <section className="chart-block" aria-label={title}>
      <H>{title}</H>
      <div style={style} role="img" aria-label={`${title}: ${data.map((d) => `${d.name} ${d.label}`).join("; ")}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 70, bottom: 4, left: 8 }}>
            <XAxis type="number" domain={[0, domainMax]} allowDecimals={false} hide />
            <YAxis type="category" dataKey="name" width={210} tick={{ fontSize: 12 }} interval={0} />
            <Bar dataKey="value" isAnimationActive={false} minPointSize={2}>
              {data.map((d) => <Cell key={d.name} fill={colours?.[d.name] ?? "#1f5fbf"} />)}
              <LabelList dataKey="label" content={(p: BarLabelProps) => (
                <text x={Number(p.x) + Number(p.width) + 6} y={Number(p.y) + Number(p.height) / 2} dominantBaseline="middle" fontSize={12} fill="currentColor">{String(p.value)}</text>
              )} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <table className="sr-only">
        <caption>{title}</caption>
        <thead><tr><th scope="col">Item</th><th scope="col">Count</th></tr></thead>
        <tbody>{data.map((d) => <tr key={d.name}><th scope="row">{d.name}</th><td>{d.label}</td></tr>)}</tbody>
      </table>
    </section>
  );
}
