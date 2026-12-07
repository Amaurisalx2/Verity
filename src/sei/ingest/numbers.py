"""Number parsing for every unit of text (plan S1 step 5).

`parse_numbers` returns every numeric token with its value, raw string, unit and character span, and
labels the ones that belong to a recognised statistical report (p, t, F, chi2, n, CI bounds, mean/SD ...).
Text offsets are never changed: normalisation of Unicode minus signs is one character for one character.
Thousands separators and decimal commas are interpreted per token, not by rewriting the text.

Ambiguity rule (documented, English-language papers): "1,234" is a thousands group (1234); a comma
followed by one, two or four or more digits, or following a leading zero ("0,234"), is a decimal comma.
"""

from __future__ import annotations

import re

from sei.models.source import ParsedNumber

_NUM = r"[-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?|[.,]\d+)"
_START = r"(?<![\w.])"  # a number never starts inside a word or another number
_THOUSANDS = re.compile(r"^[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")

_FLAGS = re.IGNORECASE


def normalize_minus(text: str) -> str:
    """Replace Unicode minus signs by '-', one character for one character (offsets preserved)."""
    text = text.replace("\u2212", "-")
    # An en dash glued to a number and preceded by a delimiter is a minus sign ("(–3.2)", "= –.5").
    return re.sub(r"(?<=[\s(\[=,;:])\u2013(?=\.?\d)", "-", text)


def _to_float(token: str) -> float:
    t = token.strip()
    if "," in t:
        if _THOUSANDS.match(t) and not t.lstrip("+-").startswith("0"):
            t = t.replace(",", "")
        else:
            t = t.replace(",", ".")
    return float(t)


def _decimals(token: str) -> int:
    t = token.lstrip("+-")
    if _THOUSANDS.match(t) and not t.startswith("0"):
        return len(t.split(".")[1]) if "." in t else 0
    m = re.search(r"[.,](\d+)$", t)
    return len(m.group(1)) if m else 0


def _raw_span(m: re.Match, group: str) -> tuple[str, tuple[int, int]]:
    raw = m.group(group)
    return raw, (m.start(group), m.end(group))


_STAT = re.compile(
    rf"{_START}(?P<name>t|F|z|r|χ\s*[²2]|chi-?(?:square|squared)?|X\s*[²2])"
    rf"\s*(?:\(\s*(?P<df>\d+(?:\.\d+)?(?:\s*,\s*\d+(?:\.\d+)?)?)\s*\))?\s*=\s*(?P<val>{_NUM})"
)
_P = re.compile(rf"{_START}p(?:\s*-?\s*value)?\s*(?P<cmp><=|>=|≤|≥|<|>|=)\s*(?P<val>{_NUM})", _FLAGS)
_N = re.compile(rf"{_START}n\d?\s*=\s*(?P<val>{_NUM})", _FLAGS)
_CI = re.compile(
    rf"(?:(?P<level>\d{{1,2}}(?:\.\d+)?)\s*%\s*)?{_START.replace('(?<!', '(?<!')}(?:CI|confidence interval)"
    rf"\s*(?:[:=]\s*)?[\[(]\s*(?P<lo>{_NUM})\s*(?:,|;|to|–|—|-)\s*(?P<hi>{_NUM})\s*[\])]", _FLAGS
)
_PM = re.compile(rf"(?P<a>{_NUM})\s*(?:±|\+/-|\+-)\s*(?P<b>{_NUM})")
_MEAN_SD = re.compile(
    rf"{_START}(?:M|mean)\s*(?:=|:)?\s*(?P<m>{_NUM})\s*[,(]\s*(?:SD|s\.d\.)\s*(?:=|:)?\s*(?P<s>{_NUM})", _FLAGS
)
_NAMED = re.compile(
    rf"{_START}(?P<name>SD|SEM|SE|OR|HR|RR|d|g|β|beta|df|IQR|AUC)\s*=\s*(?P<val>{_NUM})", re.IGNORECASE
)
_PCT = re.compile(rf"(?P<val>{_NUM})\s*%")
_GENERIC = re.compile(rf"{_START}{_NUM}")
_REF_BEFORE = re.compile(
    r"(?:Tables?|Figures?|Figs?\.?|Sections?|Sec\.?|Appendix|Eq\.?|Equations?)\s*(?:S|s)?\s*$", re.IGNORECASE
)

_STAT_LABELS = {"t": "t", "F": "F", "z": "z", "r": "r"}


def _stat_label(name: str) -> str:
    n = re.sub(r"\s", "", name)
    if n in _STAT_LABELS:
        return _STAT_LABELS[n]
    return "chi2"  # χ², χ2, chi, chi-square, X²


def parse_numbers(text: str) -> list[ParsedNumber]:
    """Every number in `text`, ordered by position. Labelled statistics take precedence over the
    generic pass; a token is never reported twice."""
    s = normalize_minus(text)
    out: dict[tuple[int, int], ParsedNumber] = {}

    def add(raw: str, span: tuple[int, int], **kw) -> None:
        if span in out:
            if kw.get("label") and out[span].label is None:
                out[span] = out[span].model_copy(update=kw)
            return
        out[span] = ParsedNumber(value=_to_float(raw), raw=text[span[0]:span[1]], span=span,
                                 decimals=_decimals(raw), **kw)

    for m in _STAT.finditer(s):
        raw, span = _raw_span(m, "val")
        dfs: list[float] = []
        if m.group("df"):
            dfs = [float(x) for x in re.split(r"\s*,\s*", m.group("df").strip())]
            for part in re.finditer(r"\d+(?:\.\d+)?", m.group("df")):
                d_span = (m.start("df") + part.start(), m.start("df") + part.end())
                add(part.group(0), d_span, label="df")
        add(raw, span, label=_stat_label(m.group("name")), df=dfs)

    for m in _P.finditer(s):
        raw, span = _raw_span(m, "val")
        cmp_ = {"≤": "<=", "≥": ">="}.get(m.group("cmp"), m.group("cmp"))
        add(raw, span, label="p", comparator=cmp_)

    for m in _N.finditer(s):
        raw, span = _raw_span(m, "val")
        add(raw, span, label="n")

    for m in _CI.finditer(s):
        if m.group("level"):
            raw, span = _raw_span(m, "level")
            add(raw, span, label="ci_level", unit="%")
        for g, label in (("lo", "ci_low"), ("hi", "ci_high")):
            raw, span = _raw_span(m, g)
            add(raw, span, label=label)

    for m in _MEAN_SD.finditer(s):
        for g, label in (("m", "mean"), ("s", "sd")):
            raw, span = _raw_span(m, g)
            add(raw, span, label=label)

    for m in _PM.finditer(s):
        for g, label in (("a", "pm_value"), ("b", "pm_spread")):
            raw, span = _raw_span(m, g)
            add(raw, span, label=label)

    for m in _NAMED.finditer(s):
        raw, span = _raw_span(m, "val")
        add(raw, span, label=m.group("name").lower().replace("β", "beta"))

    for m in _PCT.finditer(s):
        raw, span = _raw_span(m, "val")
        if span in out and out[span].unit is None:
            out[span] = out[span].model_copy(update={"unit": "%"})
        elif span not in out and not any(o[0] <= span[0] < o[1] for o in out):
            out[span] = ParsedNumber(value=_to_float(raw), raw=text[span[0]:span[1]], span=span, unit="%",
                                     decimals=_decimals(raw))

    for m in _GENERIC.finditer(s):
        span = (m.start(), m.end())
        if any(o[0] < span[1] and span[0] < o[1] for o in out):
            continue  # overlaps a labelled token
        if _REF_BEFORE.search(s[: m.start()]):
            continue  # "Table 2", "Section 4.1": a reference, not data
        add(m.group(0), span)

    return sorted(out.values(), key=lambda n: n.span)
