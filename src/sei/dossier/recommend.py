"""Recommendation logic (plan 8.5). Pure function; thresholds come from config."""

from __future__ import annotations

from sei.config import Config
from sei.models import Claim, ClaimVerdict, Coverage, Finding, Recommendation
from sei.models.finding import Level

_SEV = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


def _documented_gap(f: Finding) -> bool:
    """A problem the paper's own material shows (plan S6 section 5), including failed data recomputation."""
    return f.section == "reporting_gap_documented" or (f.section == "data_code" and f.class_ == "verified_discrepancy")


def recommend(claims: list[Claim], verdicts: list[ClaimVerdict], findings: list[Finding], coverage: Coverage,
              cfg: Config, *, has_data: bool, has_code: bool, ingest_severe: bool) -> Recommendation:
    live = [f for f in findings if f.status == "verified"]
    by_claim = {v.claim_id: v for v in verdicts}
    primary = [c.claim_id for c in claims if c.kind == "primary"]
    verdict_of = lambda cid: by_claim[cid].detail if cid in by_claim else "Cannot be assessed"  # noqa: E731
    n_primary = len(primary)
    count = lambda v: sum(1 for c in primary if verdict_of(c) == v)  # noqa: E731
    discrepancies = [f for f in live if f.class_ == "verified_discrepancy"]
    primary_ids = set(primary)

    def ids(fs: list[Finding]) -> list[str]:
        return sorted({f.finding_id for f in fs})

    def verdict_drivers(cids: list[str]) -> list[str]:
        return sorted({fid for c in cids if c in by_claim for fid in by_claim[c].finding_ids})

    assessed = [v for v in verdicts if v.detail != "Cannot be assessed"]
    reason: str | None = None
    is_assessed = True
    drivers: list[str] = []

    if not claims or not assessed:
        label, is_assessed = "Major revision", False
        reason = ("No claim could be assessed, so Verity could not judge this paper. Major revision is a placeholder with low "
                  "confidence, not a finding about the paper: the missing material or the limits listed under the notes prevented a review.")
    else:
        critical = [f for f in discrepancies if f.severity == "critical" and f.confidence == "high"
                    and primary_ids & set(f.claim_ids)]
        not_supported = [c for c in primary if verdict_of(c) == "Not supported"]
        high = [f for f in discrepancies if f.severity in ("high", "critical")]
        concerns = [f for f in live if f.class_ == "methodological_concern" and f.severity == "medium"
                    and primary_ids & set(f.claim_ids)]
        partial = [c for c in primary if verdict_of(c) == "Partially supported"]
        if critical or (n_primary and 2 * count("Not supported") >= n_primary):
            label, drivers = "Reject", ids(critical) + verdict_drivers(not_supported)
        elif (count("Not supported") or high or (n_primary and 2 * count("Partially supported") >= n_primary)
              or len(concerns) >= cfg.confidence.min_concerns_for_major_revision):
            label = "Major revision"
            drivers = verdict_drivers(not_supported) + ids(high) + (
                verdict_drivers(partial) if n_primary and 2 * len(partial) >= n_primary else []) + (
                ids(concerns) if len(concerns) >= cfg.confidence.min_concerns_for_major_revision else [])
        elif (any(v.detail == "Partially supported" for v in verdicts)
              or any(f.severity == "medium" for f in discrepancies)
              or any(_documented_gap(f) for f in live)):
            label = "Minor revision"
            drivers = verdict_drivers([v.claim_id for v in verdicts if v.detail == "Partially supported"]) + ids(
                [f for f in discrepancies if f.severity == "medium"]) + ids(
                [f for f in live if _documented_gap(f)])
        elif n_primary and count("Supported") == n_primary:
            if coverage.ratio > 0:
                label, drivers = "Accept", verdict_drivers(primary)
            else:  # deliberate deviation from plan 8.5: never endorse on model agreement alone
                label, drivers = "Minor revision", verdict_drivers(primary)
                reason = ("Every primary claim is supported by the paper's own text, but nothing was "
                          "independently verified by code, so no endorsement is given.")
        else:
            label = "Minor revision"  # some primary claims could not be assessed; the rest raise no concern
            reason = "Some primary claims could not be assessed; they are listed as questions for the authors."
            drivers = verdict_drivers([c for c in primary if verdict_of(c) == "Supported"])
        drivers = sorted(set(drivers))

    # Confidence (8.5): low, high or medium, then caps.
    n_cba = sum(1 for c in claims if verdict_of(c.claim_id) == "Cannot be assessed")
    driver_conf = [f.confidence for f in live if f.finding_id in drivers]
    ratio = coverage.ratio
    if (ratio < cfg.confidence.coverage_low or ingest_severe or not claims or 2 * n_cba >= len(claims)):
        conf: Level = "low"
    elif ratio >= cfg.confidence.coverage_high and driver_conf and all(c == "high" for c in driver_conf):
        conf = "high"
    else:
        conf = "medium"
    if not has_data and not has_code and conf == "high":
        conf = "medium"
    if label == "Accept" and ratio < cfg.confidence.coverage_high and conf == "high":
        conf = "medium"
    return Recommendation(label=label, confidence=conf, drivers=drivers, reason=reason, assessed=is_assessed)  # type: ignore[arg-type]
