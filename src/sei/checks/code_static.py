"""S4c static review (plan 7.4): what the supplied code says about itself, found without running it.

Findings here are facts about the files (entry points, missing inputs, absolute paths, unseeded randomness,
unstated package versions) and constants that differ from a value the paper states. Nothing here executes
code. Python is parsed with `ast`; other languages are listed but not analysed.
"""

from __future__ import annotations

import ast
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from sei.checks.evidence import make_result, text_evidence
from sei.checks.view import PaperView
from sei.config import Config
from sei.models import CheckResult, PaperManifest, SourceIndex, SourceUnit

_READERS = {"read_csv", "read_table", "read_excel", "read_json", "read_parquet", "read_feather", "read_stata",
            "read_spss", "read_fwf", "loadtxt", "genfromtxt", "load", "open", "read_hdf", "read_pickle",
            "read_sas", "read_sql"}
_DATA_EXT = (".csv", ".tsv", ".xlsx", ".xls", ".json", ".txt", ".dat", ".parquet", ".feather", ".sav", ".dta",
             ".npy", ".npz", ".pkl", ".h5", ".rds", ".rdata")
_ABS = re.compile(r"^(?:/[^/\s]+/|[A-Za-z]:[\\/]|~[\\/])")
_GPU = {"torch", "tensorflow", "jax", "cupy", "pycuda", "numba.cuda", "mxnet", "theano"}
_PIN_FILES = ("requirements.txt", "environment.yml", "environment.yaml", "poetry.lock", "pipfile.lock",
              "renv.lock", "conda-lock.yml", "pyproject.toml")
_ALPHA_NAME = re.compile(r"alpha|signif", re.IGNORECASE)
_STDLIB = set(sys.stdlib_module_names)


@dataclass
class ScriptInfo:
    rel: str
    language: str
    text: str
    imports: set[str] = field(default_factory=set)  # top-level module names
    missing_inputs: list[tuple[int, str]] = field(default_factory=list)  # (line, path)
    abs_paths: list[tuple[int, str]] = field(default_factory=list)
    unseeded: list[int] = field(default_factory=list)  # lines using randomness
    seeded: bool = False
    constants: dict[str, tuple[float, int]] = field(default_factory=dict)  # name -> (value, line)
    gpu: bool = False
    parse_error: str | None = None
    first_import_line: int | None = None


def _dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _number(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _number(node.operand)
        return None if v is None else (-v if isinstance(node.op, ast.USub) else v)
    return None


def language_of(rel: str) -> str:
    ext = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
    return {"py": "python", "r": "r", "ipynb": "notebook", "jl": "julia", "m": "matlab", "do": "stata",
            "sas": "sas", "sh": "shell"}.get(ext, ext or "other")


def analyse_python(rel: str, text: str, known_paths: set[str]) -> ScriptInfo:
    info = ScriptInfo(rel=rel, language="python", text=text)
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        info.parse_error = f"syntax error at line {exc.lineno}"
        return info
    script_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
    str_vars: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                str_vars[node.targets[0].id] = node.value.value
            num = _number(node.value)
            if num is not None:
                info.constants.setdefault(node.targets[0].id, (num, node.lineno))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                info.imports.add(a.name.split(".")[0])
                info.first_import_line = min(info.first_import_line or node.lineno, node.lineno)
                if a.name in _GPU or a.name.split(".")[0] in _GPU:
                    info.gpu = True
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            info.imports.add(node.module.split(".")[0])
            info.first_import_line = min(info.first_import_line or node.lineno, node.lineno)
            if node.module in _GPU or node.module.split(".")[0] in _GPU:
                info.gpu = True
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            last = name.rsplit(".", 1)[-1]
            if name.endswith(".seed") or (last in ("default_rng", "RandomState", "Random") and node.args) or any(
                    k.arg in ("seed", "random_state") for k in node.keywords):
                info.seeded = True
            elif name.startswith(("random.", "np.random.", "numpy.random.")):
                info.unseeded.append(node.lineno)
            elif last in ("default_rng", "RandomState") and not node.args:
                info.unseeded.append(node.lineno)
            if last in _READERS and node.args:
                arg = node.args[0]
                ref = (arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                       else str_vars.get(arg.id) if isinstance(arg, ast.Name) else None)
                if last == "open" and any(isinstance(a, ast.Constant) and isinstance(a.value, str)
                                          and set(a.value) & set("wax+") for a in node.args[1:2]):
                    ref = None  # opened for writing: an output, not an input
                if ref and "://" not in ref:
                    if _ABS.match(ref):
                        info.abs_paths.append((node.lineno, ref))
                    elif ref.lower().endswith(_DATA_EXT):
                        norm = ref.replace("\\", "/").lstrip("./")
                        candidates = {norm, f"{script_dir}/{norm}".lstrip("/")}
                        if not (candidates & known_paths):
                            info.missing_inputs.append((node.lineno, ref))
    if info.seeded:
        info.unseeded = []  # a seed call anywhere is taken as seeding the run; static analysis cannot order them
    return info


# --- findings -----------------------------------------------------------------------------------------


def _code_ev(info: ScriptInfo, paper_id: str, line: int, values: dict[str, float] | None = None) -> dict:
    return {"locator": f"{paper_id}/{info.rel}#L{line}-{line}", "quote": None, "values": values,
            "role": "context"}


def static_results(infos: list[ScriptInfo], pm: PaperManifest, index: SourceIndex, cfg: Config) -> list[CheckResult]:
    view = PaperView(index, cfg)
    pid = index.paper_id
    out: list[CheckResult] = []
    for info in infos:
        if info.language != "python" or info.parse_error:
            continue
        for line, ref in info.missing_inputs:
            out.append(make_result(
                view, "K-C01", "code_missing_input", [_code_ev(info, pid, line)], "fail",
                f"{info.rel} reads the file {ref}, which is not among the supplied files.", {"file": ref}))
        for line, ref in info.abs_paths:
            out.append(make_result(
                view, "K-C02", "code_absolute_path", [_code_ev(info, pid, line)], "fail",
                f"{info.rel} reads from the absolute path {ref}, which will not exist on another machine.",
                {"path": ref}))
        if info.unseeded:
            line = info.unseeded[0]
            out.append(make_result(
                view, "K-C03", "code_unseeded", [_code_ev(info, pid, line)], "fail",
                f"{info.rel} uses random number generation (first at line {line}) without setting a seed, so "
                f"repeated runs can give different results.", {"lines": info.unseeded[:10]}))
    third_party = sorted({m for i in infos if i.language == "python" for m in i.imports
                          if m not in _STDLIB and not m.startswith("_")} - {
        Path(i.rel).stem for i in infos})
    has_pins = any(f.path.lower().rsplit("/", 1)[-1] in _PIN_FILES for f in pm.files)
    if third_party and not has_pins:
        first = next(i for i in infos if i.language == "python" and i.first_import_line)
        out.append(make_result(
            view, "K-C04", "code_versions_unstated", [_code_ev(first, pid, first.first_import_line or 1)], "fail",
            f"The supplied code imports {', '.join(third_party[:6])} but no file states package versions "
            f"(for example requirements.txt).", {"packages": third_party}))
    out += alpha_results(infos, view, pid)
    return out


def alpha_results(infos: list[ScriptInfo], view: PaperView, pid: str) -> list[CheckResult]:
    """The significance level in the code against the one the paper states."""
    out: list[CheckResult] = []
    if view.alpha_source is None:
        return out
    unit, num = view.alpha_source
    for info in infos:
        for name, (value, line) in info.constants.items():
            if _ALPHA_NAME.search(name) and 0 < value < 1 and abs(value - num.value) > 1e-9:
                out.append(constant_mismatch(view, pid, info, name, value, line, unit, num,
                                             f"the significance level (alpha) of {num.raw}"))
    return out


def constant_mismatch(view: PaperView, pid: str, info: ScriptInfo, name: str, value: float, line: int,
                      unit: SourceUnit, num, what: str) -> CheckResult:
    ev = [{"locator": f"{pid}/{info.rel}#L{line}-{line}", "quote": None, "values": {name: value},
           "role": "contradicts"},
          text_evidence(unit, {"paper_value": num})]
    return make_result(
        view, "K-C05", "code_constant_vs_paper", ev, "fail",
        f"The paper states {what}. The code sets {name} = {value:g} at line {line} of {info.rel}.",
        {"constant": name, "code_value": value, "paper_value": num.value, "file": info.rel, "line": line})
