import { Link } from "react-router-dom";
import { paperLocatorPath, splitLocators } from "./collectionLogic";

/** Plain text with every canonical locator turned into a link that opens the paper page on that source. */
export function LocatorText({ runId, text }: { runId: string; text: string }) {
  return (
    <>
      {splitLocators(text).map((p, i) =>
        "locator" in p ? (
          <Link key={i} to={paperLocatorPath(runId, p.locator)} title={`Open ${p.locator} in the Evidence Explorer`}><code>{p.locator}</code></Link>
        ) : (
          <span key={i}>{p.text}</span>
        ),
      )}
    </>
  );
}
