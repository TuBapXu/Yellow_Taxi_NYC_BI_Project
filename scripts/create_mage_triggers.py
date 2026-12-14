"""Sync only the monthly Master trigger with YAML, offline, in the Mage image.

Default: check the existing schedule. Use --test for a disposable SQLite copy
or --apply with the Mage scheduler stopped. Never replace fixed schedule IDs.
"""
import argparse
import sqlite3
import tempfile
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from mage_ai.orchestration.db.models.schedules import PipelineSchedule
from mage_ai.shared.croniter import croniter
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = "master_etl_pipeline"
NAME = "monthly_incremental_sync"


def read_schedule():
    path = ROOT / "lab_project" / "pipelines" / PIPELINE / "triggers.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    matches = [row for row in doc["triggers"] if row["name"] == NAME]
    if len(matches) != 1:
        raise ValueError("Expected exactly one monthly_incremental_sync in YAML")
    row = matches[0]
    if (row["pipeline_uuid"] != PIPELINE or row["schedule_type"] != "time"
            or row["schedule_interval"] != "0 0 5 * *" or row.get("variables")):
        raise ValueError("Unexpected Master schedule or file filter")
    return row


def sync(db, apply):
    cfg = read_schedule()
    # mode=rw also prevents accidentally creating an empty Mage database.
    engine = create_engine(f"sqlite:///file:{db}?mode={'rw' if apply else 'ro'}&uri=true")
    try:
        with Session(engine) as session, session.begin():
            if apply:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            master = session.query(PipelineSchedule).filter_by(pipeline_uuid=PIPELINE).all()
            matches = [s for s in master if s.name == NAME]
            if len(matches) != 1:
                raise RuntimeError("Expected one existing Master monthly trigger. Import YAML in Mage first.")
            row = matches[0]
            if any(s.name != NAME and s.schedule_interval in ("@monthly", cfg["schedule_interval"])
                   for s in master):
                raise RuntimeError("Duplicate Master monthly schedule, review in Mage")
            if (row.schedule_type.value != cfg["schedule_type"]
                    or row.status.value != cfg["status"] or row.variables):
                raise RuntimeError("Review schedule type, active state or file filter in Mage")
            if row.schedule_interval != cfg["schedule_interval"]:
                if not apply or row.schedule_interval != "@monthly":
                    raise RuntimeError(f"Unexpected current interval: {row.schedule_interval}")
                row.schedule_interval = cfg["schedule_interval"]
                session.flush()
            first = row.next_execution_date()
            second = croniter(row.schedule_interval, first).get_next(datetime)
            for due in (first, second):
                if (due.day, due.hour, due.minute, due.second) != (5, 0, 0, 0):
                    raise RuntimeError(f"Unexpected execution date {due}")
            print(f"Mage {version('mage-ai')} | {PIPELINE} | {row.name} | "
                  f"id={row.id} | {row.status.value} | {row.schedule_interval}")
            for due in (first, second):
                print(f"UTC {due.isoformat()} | VN {due.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat()}")
    finally:
        engine.dispose()


def snapshot(db):
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        schedules = [dict(r) for r in conn.execute("SELECT * FROM pipeline_schedule ORDER BY id")]
        runs = conn.execute("SELECT id, status FROM pipeline_run ORDER BY id").fetchall()
        return schedules, runs


def test_copy(db):
    with tempfile.TemporaryDirectory() as folder:
        trial = Path(folder) / "mage.db"
        with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as src, sqlite3.connect(trial) as dst:
            src.backup(dst)
        before, runs = snapshot(trial)
        sync(trial, True)
        once = snapshot(trial)
        sync(trial, True)
        if once != snapshot(trial) or runs != once[1]:
            raise RuntimeError("Rerun changed schedules or created a pipeline run")
        if [r for r in before if (r["name"], r["pipeline_uuid"]) != (NAME, PIPELINE)] != [
                r for r in once[0] if (r["name"], r["pipeline_uuid"]) != (NAME, PIPELINE)]:
            raise RuntimeError("An unrelated schedule changed")
        print("U7 PASS | unchanged other schedules and run history | idempotent")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "mage_data/lab_project/mage-ai.db")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Update existing @monthly while scheduler is offline")
    mode.add_argument("--test", action="store_true", help="Test twice against an isolated copy")
    args = parser.parse_args()
    db_path = args.database.resolve(strict=True)
    if args.test:
        test_copy(db_path)
    else:
        sync(db_path, args.apply)
