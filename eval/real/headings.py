import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from sei.config import load_config
from sei.ingest.pdf import parse_pdf

MANIFEST = Path(__file__).with_name("manifest.json")
REPORT = Path(__file__).with_name("report_ingest.json")


def score_counts(detected: int, expected: int | None) -> float | None:
    """Recall for a count label; None when the label is still pending."""
    if expected is None:
        return None
    return detected / expected if expected else 0.0


def measure_paper(entry: dict, directory: Path) -> dict:
    path = directory / f"{entry['paper_id']}.pdf"
    cfg = load_config()
    result = parse_pdf(path, entry["paper_id"], "paper.pdf", cfg, is_main=True)
    headings = [u.text for u in result.units if u.kind == "heading"]
    return {"headings": len(headings), "references": len(result.references), "pages": result.page_count,
            "units": len(result.units), "warnings": len(result.warnings), "heading_texts": headings}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure headings and references on the real corpus")
    parser.add_argument("--dir", type=Path, default=Path("runs/real_pdfs"))
    parser.add_argument("--report", type=Path, default=REPORT)
    args = parser.parse_args(argv)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    papers = []
    for entry in manifest["papers"]:
        measured = measure_paper(entry, args.dir)
        measured["paper_id"] = entry["paper_id"]
        measured["expected_headings"] = entry.get("expected_headings")
        measured["expected_references"] = entry.get("expected_references")
        measured["heading_recall"] = score_counts(measured["headings"], entry.get("expected_headings"))
        measured["reference_recall"] = score_counts(measured["references"], entry.get("expected_references"))
        papers.append(measured)
        recall_h = "pending" if measured["heading_recall"] is None else f"{measured['heading_recall']:.2f}"
        recall_r = "pending" if measured["reference_recall"] is None else f"{measured['reference_recall']:.2f}"
        print(f"{entry['paper_id']:16} headings={measured['headings']:3} (recall {recall_h})"
              f" refs={measured['references']:3} (recall {recall_r}) pages={measured['pages']:3}")
    report = {"mode": "ingest", "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "labels": "pending human confirmation (the manifest expected_* fields are null in this revision)",
              "papers": papers}
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"report: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
