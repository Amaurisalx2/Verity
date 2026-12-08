import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

/** One citation the explorer can show: a canonical locator string plus how it is used. */
export interface CitationRef {
  locator: string;
  role?: "supports" | "contradicts" | "context" | "computation";
  quote?: string | null;
  label?: string;
}

interface ActiveLocatorState {
  /** The citation shown in the Evidence Explorer (plan 12.4: `activeLocator`). */
  active: CitationRef | null;
  /** Other citations of the same finding, listed in the explorer header; one click makes one of them active. */
  siblings: CitationRef[];
  /** Make a locator active. `siblings` replaces the list when given (a finding's citations). */
  setActive: (c: CitationRef | null, siblings?: CitationRef[]) => void;
}

const Ctx = createContext<ActiveLocatorState | null>(null);

export function ActiveLocatorProvider({ children, initial }: { children: ReactNode; initial?: CitationRef | null }) {
  const [active, setActiveState] = useState<CitationRef | null>(initial ?? null);
  const [siblings, setSiblings] = useState<CitationRef[]>([]);
  const setActive = useCallback((c: CitationRef | null, s?: CitationRef[]) => {
    setActiveState(c);
    if (s) setSiblings(s);
    else if (c === null) setSiblings([]);
  }, []);
  const value = useMemo(() => ({ active, siblings, setActive }), [active, siblings, setActive]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useActiveLocator(): ActiveLocatorState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useActiveLocator needs an ActiveLocatorProvider");
  return v;
}

/** The paper id at the start of a canonical locator (`P01/paper.pdf#p1/...`). */
export function locatorPaperId(locator: string): string {
  return locator.split("/")[0];
}
