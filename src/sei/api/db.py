"""SQLite mirror of the run files (plan 11.3): runs, papers, stage runs, findings and relations, so the API can
filter and sort quickly. The files under `runs/<id>/` remain the source of truth; `rebuild_db` recreates every
row from them (`sei rebuild-db`)."""

from __future__ import annotations

import json
from pathlib import Path

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import Float, Integer, String, Text, create_engine, delete, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from sei.models import Dossier, Finding, Relation


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "runs"
    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(String, default="done")
    papers: Mapped[int] = mapped_column(Integer, default=0)
    options: Mapped[str] = mapped_column(Text, default="{}")


class PaperRow(Base):
    __tablename__ = "papers"
    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(String, primary_key=True)
    recommendation: Mapped[str] = mapped_column(String)
    confidence: Mapped[str] = mapped_column(String)
    coverage_ratio: Mapped[float] = mapped_column(Float)
    claims: Mapped[int] = mapped_column(Integer)
    supported: Mapped[int] = mapped_column(Integer)
    partial: Mapped[int] = mapped_column(Integer)
    not_supported: Mapped[int] = mapped_column(Integer)
    not_assessed: Mapped[int] = mapped_column(Integer)
    discrepancies: Mapped[int] = mapped_column(Integer)
    coverage: Mapped[str] = mapped_column(Text)


class StageRunRow(Base):
    __tablename__ = "stage_runs"
    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(String, primary_key=True)
    stage: Mapped[str] = mapped_column(String, primary_key=True)
    state: Mapped[str] = mapped_column(String)  # pending | running | done | failed | skipped
    seconds: Mapped[float] = mapped_column(Float, default=0.0)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    error: Mapped[str] = mapped_column(Text, default="")


class FindingRow(Base):
    __tablename__ = "findings"
    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(String, primary_key=True)
    finding_id: Mapped[str] = mapped_column(String, primary_key=True)
    cls: Mapped[str] = mapped_column(String)
    severity: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    section: Mapped[str] = mapped_column(String)
    claim_ids: Mapped[str] = mapped_column(Text)  # JSON list
    title: Mapped[str] = mapped_column(Text)


class RelationRow(Base):
    __tablename__ = "relations"
    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    relation_id: Mapped[str] = mapped_column(String, primary_key=True)
    type: Mapped[str] = mapped_column(String)
    paper_ids: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String)


STAGE_ORDER = ["S1", "S4a", "S4b", "S4c", "S2", "S4d", "S3", "S5", "S6"]


MIGRATIONS = Path(__file__).parent / "migrations"


def alembic_config(connection) -> AlembicConfig:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.attributes["connection"] = connection
    return cfg


def migrate(engine: Engine) -> None:
    """Bring the schema to the newest revision. A database created before migrations existed (tables, no revision
    record) is stamped as the first revision instead of being created again."""
    with engine.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        cfg = alembic_config(conn)
        if "runs" in tables and "alembic_version" not in tables:
            alembic_command.stamp(cfg, "0001")
        alembic_command.upgrade(cfg, "head")


def make_engine(target: Path | str) -> Engine:
    """A SQLite file (a path) or any SQLAlchemy URL such as postgresql+psycopg://..., migrated to the newest schema."""
    if isinstance(target, str) and "://" in target:
        engine = create_engine(target, pool_pre_ping=True)
    else:
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    migrate(engine)
    return engine


def _stage_states(paper_dir: Path) -> list[tuple[str, str, float, str]]:
    """(stage, state, seconds, error) from logs/stages.json for a finished paper."""
    try:
        log = json.loads((paper_dir / "logs" / "stages.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    seen: dict[str, dict] = {e["stage"]: e for e in log if "seconds" in e}
    out = []
    for st in STAGE_ORDER:
        e = seen.get(st)
        if e is None:
            out.append((st, "skipped", 0.0, ""))
        else:
            failed = e.get("status") in ("error", "budget_exceeded", "planner_error") or "error" in e
            out.append((st, "failed" if failed else "done", float(e.get("seconds", 0.0)), str(e.get("error", ""))[:300]))
    return out


def index_run(engine: Engine, run_dir: Path, status: str = "done") -> None:
    """(Re)write every row of one run from its files. Papers that cannot be read are skipped."""
    run_id = run_dir.name
    try:
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {"created_at": "", "options": {}, "papers": []}
    with Session(engine) as s:
        for table in (RunRow, PaperRow, StageRunRow, FindingRow, RelationRow):
            s.execute(delete(table).where(table.run_id == run_id))
        s.add(RunRow(run_id=run_id, created_at=manifest.get("created_at", ""), status=status,
                     papers=len(manifest.get("papers", [])), options=json.dumps(manifest.get("options", {}))))
        for p in manifest.get("papers", []):
            pid, d = p["paper_id"], run_dir / "papers" / p["paper_id"]
            try:
                dossier = Dossier.model_validate_json((d / "dossier.json").read_text(encoding="utf-8"))
                findings = [Finding.model_validate(f) for f in json.loads((d / "findings.json").read_text(encoding="utf-8"))]
            except (OSError, ValueError):
                continue
            v = [x.verdict for x in dossier.claim_verdicts]
            s.add(PaperRow(
                run_id=run_id, paper_id=pid, recommendation=dossier.recommendation.label,
                confidence=dossier.recommendation.confidence, coverage_ratio=dossier.coverage.ratio,
                claims=len(dossier.claims), supported=v.count("Supported"), partial=v.count("Partially supported"),
                not_supported=v.count("Not supported"), not_assessed=v.count("Cannot be assessed"),
                discrepancies=sum(f.status == "verified" and f.class_ == "verified_discrepancy" for f in findings),
                coverage=dossier.coverage.model_dump_json()))
            for stage, state, seconds, error in _stage_states(d):
                s.add(StageRunRow(run_id=run_id, paper_id=pid, stage=stage, state=state, seconds=seconds, error=error))
            for f in findings:
                s.add(FindingRow(run_id=run_id, paper_id=pid, finding_id=f.finding_id, cls=f.class_,
                                 severity=f.severity, status=f.status, section=f.section,
                                 claim_ids=json.dumps(f.claim_ids), title=f.title))
        try:
            rels = [Relation.model_validate(r) for r in json.loads(
                (run_dir / "collection" / "relations.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            rels = []
        for r in rels:
            s.add(RelationRow(run_id=run_id, relation_id=r.relation_id, type=r.type,
                              paper_ids=json.dumps(r.paper_ids), confidence=r.confidence))
        s.commit()


def rebuild_db(engine: Engine, runs_dir: Path) -> int:
    """Drop and recreate every row from the run files; returns the number of runs indexed."""
    with engine.begin() as conn:  # keep the schema (and its revision), empty the rows
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(delete(table))
    n = 0
    for d in sorted(runs_dir.iterdir()) if runs_dir.is_dir() else []:
        if (d / "manifest.json").is_file():
            try:
                status = json.loads((d / "status.json").read_text(encoding="utf-8")).get("status", "done")
            except (OSError, ValueError):
                status = "done"
            index_run(engine, d, status)
            n += 1
    return n


def query_findings(engine: Engine, run_id: str, paper_id: str, *, cls: str | None, severity: str | None,
                   status: str | None, claim_id: str | None) -> list[str]:
    with Session(engine) as s:
        q = select(FindingRow).where(FindingRow.run_id == run_id, FindingRow.paper_id == paper_id)
        if cls:
            q = q.where(FindingRow.cls == cls)
        if severity:
            q = q.where(FindingRow.severity == severity)
        if status:
            q = q.where(FindingRow.status == status)
        rows = s.scalars(q.order_by(FindingRow.finding_id)).all()
        return [r.finding_id for r in rows if not claim_id or claim_id in json.loads(r.claim_ids)]
