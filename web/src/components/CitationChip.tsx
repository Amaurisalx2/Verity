import { useActiveLocator, type CitationRef } from "../state/ActiveLocator";

/** A citation as a button: a click sets the active locator and the Evidence Explorer shows the source. */
export function CitationChip({ citation, siblings, children }: { citation: CitationRef; siblings?: CitationRef[]; children?: React.ReactNode }) {
  const { active, setActive } = useActiveLocator();
  const isActive = active?.locator === citation.locator;
  const short = citation.locator.split("#")[1] ?? citation.locator;
  return (
    <button
      type="button"
      className={`chip cite${isActive ? " active" : ""}`}
      data-locator={citation.locator}
      aria-pressed={isActive}
      title={citation.locator}
      onClick={() => setActive(citation, siblings)}
    >
      {citation.role ? <span className="role">{citation.role}</span> : null}
      {children ?? short}
    </button>
  );
}
