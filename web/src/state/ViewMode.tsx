import { createContext, useContext, useState, type ReactNode } from "react";

/** Reviewer view (clean) or Auditor view (everything, with validator and rule details); plan 12.5. */
export type ViewMode = "reviewer" | "auditor";

const Ctx = createContext<{ mode: ViewMode; setMode: (m: ViewMode) => void } | null>(null);

export function ViewModeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<ViewMode>("reviewer");
  return <Ctx.Provider value={{ mode, setMode }}>{children}</Ctx.Provider>;
}

export function useViewMode() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useViewMode needs a ViewModeProvider");
  return v;
}
