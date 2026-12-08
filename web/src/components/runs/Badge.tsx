import type { BadgeSpec } from "./labels";

export function Badge({ spec, children }: { spec: BadgeSpec; children: React.ReactNode }) {
  return (
    <span className={`badge ${spec.tone}`}>
      <span aria-hidden="true">{spec.icon} </span>
      {children}
    </span>
  );
}
