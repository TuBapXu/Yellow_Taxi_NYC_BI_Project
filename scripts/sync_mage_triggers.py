#!/usr/bin/env python3
"""Ensure Mage SQLite (mage-ai.db) contains the 2 standard triggers from triggers.yaml.

Works across all Mage versions without depending on Mage's async background YAML sync:
  - Default mode: idempotently inserts any missing trigger from triggers.yaml (never overwrites
    triggers the user already edited or is currently running).
  - --wait: waits for Mage startup + Alembic schema migrations before syncing (used in compose.yaml).
  - --clean: removes stale/unused triggers (except any with RUNNING runs) and resets the 2 standard
    triggers to the exact defaults in triggers.yaml, then clears stale Mage UI cache.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path('/home/src') if Path('/home/src/lab_project').exists() else Path(__file__).resolve().parents[1]
REPO_PATH = '/home/src/lab_project'
PIPELINES = ('initial_backfill_pipeline', 'master_etl_pipeline')
DEFAULT_DB = ROOT / 'mage_data' / 'lab_project' / 'mage-ai.db'
CACHE_DIR = ROOT / 'mage_data' / 'lab_project' / '.cache'


def _format_dt(val) -> str:
    if isinstance(val, datetime):
        if val.tzinfo is not None:
            val = val.astimezone(timezone.utc).replace(tzinfo=None)
        return val.strftime('%Y-%m-%d %H:%M:%S.%f')
    if isinstance(val, str) and val.strip():
        s = val.strip().replace('T', ' ').split('+')[0].rstrip('Z')
        return s if '.' in s else f'{s}.000000'
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S.%f')


def load_yaml_triggers() -> list[dict]:
    items: list[dict] = []
    for pipeline_uuid in PIPELINES:
        path = ROOT / 'lab_project' / 'pipelines' / pipeline_uuid / 'triggers.yaml'
        if not path.exists():
            continue
        doc = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
        for t in doc.get('triggers') or []:
            items.append({
                'name': str(t['name']),
                'pipeline_uuid': str(t.get('pipeline_uuid') or pipeline_uuid),
                'schedule_type': str(t.get('schedule_type') or 'time').upper(),
                'schedule_interval': str(t.get('schedule_interval') or '@once'),
                'start_time': _format_dt(t.get('start_time')),
                'status': str(t.get('status') or 'inactive').upper(),
                'variables': json.dumps(t.get('variables') or {}, ensure_ascii=False),
                'settings': json.dumps(t.get('settings') or {}, ensure_ascii=False),
                'sla': t.get('sla'),
                'description': t.get('description'),
                'repo_path': REPO_PATH,
            })
    return items


def wait_for_mage_ready(db_path: Path, timeout_sec: int = 90) -> bool:
    deadline = time.time() + timeout_sec
    http_ok = False
    while time.time() < deadline:
        if not http_ok:
            try:
                with urllib.request.urlopen('http://localhost:6789/api/status', timeout=2) as r:
                    if r.status == 200:
                        http_ok = True
            except Exception:
                pass
        if db_path.exists():
            try:
                conn = sqlite3.connect(str(db_path), timeout=5)
                cols = {r[1] for r in conn.execute('PRAGMA table_info(pipeline_schedule);').fetchall()}
                conn.close()
                if {'name', 'pipeline_uuid', 'repo_path', 'description', 'last_enabled_at', 'settings'}.issubset(cols):
                    if http_ok:
                        # Give Mage's own scheduler loop a few seconds to complete initial boot
                        time.sleep(5)
                        return True
            except Exception:
                pass
        time.sleep(1.5)
    return db_path.exists()


def sync_triggers(db_path: Path, clean: bool = False) -> list[tuple]:
    triggers = load_yaml_triggers()
    if not triggers:
        raise RuntimeError('Không tìm thấy cấu hình trigger trong lab_project/pipelines/*/triggers.yaml')

    if not db_path.exists():
        raise FileNotFoundError(f'Chưa tìm thấy {db_path}. Hãy đợi container lab-mage khởi động xong rồi chạy lại.')

    expected_keys = {(t['pipeline_uuid'], t['name']) for t in triggers}
    now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    changed = False

    conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        cur = conn.cursor()
        cols = {r[1] for r in cur.execute('PRAGMA table_info(pipeline_schedule);').fetchall()}
        if 'name' not in cols:
            raise RuntimeError('Bảng pipeline_schedule chưa được Alembic khởi tạo xong; đợi 15 giây rồi chạy lại.')

        running_sched_ids = {
            r[0]
            for r in cur.execute(
                "SELECT DISTINCT pipeline_schedule_id FROM pipeline_run WHERE status IN ('INITIAL', 'RUNNING');"
            ).fetchall()
        }

        if clean:
            rows = cur.execute('SELECT id, pipeline_uuid, name FROM pipeline_schedule;').fetchall()
            for sid, puuid, name in rows:
                if (puuid, name) not in expected_keys and sid not in running_sched_ids:
                    cur.execute('DELETE FROM pipeline_schedule WHERE id = ?;', (sid,))
                    changed = True

        for t in triggers:
            existing = cur.execute(
                'SELECT id, status, repo_path, settings FROM pipeline_schedule WHERE pipeline_uuid = ? AND name = ?;',
                (t['pipeline_uuid'], t['name']),
            ).fetchone()

            if existing is None:
                insert_cols = [
                    'created_at', 'updated_at', 'name', 'pipeline_uuid',
                    'schedule_type', 'start_time', 'schedule_interval',
                    'status', 'variables', 'token',
                ]
                insert_vals = [
                    now_str, now_str, t['name'], t['pipeline_uuid'],
                    t['schedule_type'], t['start_time'], t['schedule_interval'],
                    t['status'], t['variables'], uuid.uuid4().hex,
                ]
                for opt_col, opt_val in (
                    ('sla', t['sla']),
                    ('settings', t['settings']),
                    ('repo_path', t['repo_path']),
                    ('description', t['description']),
                    ('last_enabled_at', None),
                ):
                    if opt_col in cols:
                        insert_cols.append(opt_col)
                        insert_vals.append(opt_val)

                placeholders = ', '.join('?' for _ in insert_cols)
                cur.execute(
                    f"INSERT INTO pipeline_schedule ({', '.join(insert_cols)}) VALUES ({placeholders});",
                    insert_vals,
                )
                changed = True
                print(f"[SYNC +] Đã tạo trigger: {t['pipeline_uuid']} / {t['name']} ({t['status']})", flush=True)
            elif clean and existing[0] not in running_sched_ids:
                update_pairs = [
                    ('updated_at', now_str),
                    ('schedule_type', t['schedule_type']),
                    ('start_time', t['start_time']),
                    ('schedule_interval', t['schedule_interval']),
                    ('status', t['status']),
                    ('variables', t['variables']),
                ]
                for opt_col, opt_val in (
                    ('settings', t['settings']),
                    ('repo_path', t['repo_path']),
                    ('description', t['description']),
                ):
                    if opt_col in cols:
                        update_pairs.append((opt_col, opt_val))
                set_sql = ', '.join(f'{k} = ?' for k, _ in update_pairs)
                cur.execute(
                    f'UPDATE pipeline_schedule SET {set_sql} WHERE id = ?;',
                    [v for _, v in update_pairs] + [existing[0]],
                )
                changed = True
                print(f"[SYNC ~] Đã chuẩn hóa trigger: {t['pipeline_uuid']} / {t['name']} ({t['status']})", flush=True)
            else:
                # Fix NULL repo_path or broken 'null' settings string without touching user variables/status
                fixes = []
                if 'repo_path' in cols and not existing[2]:
                    fixes.append(('repo_path', t['repo_path']))
                if 'settings' in cols and existing[3] in (None, 'null'):
                    fixes.append(('settings', '{}'))
                if fixes:
                    set_sql = ', '.join(f'{k} = ?' for k, _ in fixes)
                    cur.execute(
                        f'UPDATE pipeline_schedule SET {set_sql} WHERE id = ?;',
                        [v for _, v in fixes] + [existing[0]],
                    )
                    changed = True

        conn.commit()
        final_rows = cur.execute(
            'SELECT id, pipeline_uuid, name, status, schedule_interval, variables '
            'FROM pipeline_schedule ORDER BY pipeline_uuid, id;'
        ).fetchall()
    finally:
        conn.close()

    if changed and CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR, ignore_errors=True)

    return final_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=DEFAULT_DB, help='Path to mage-ai.db')
    parser.add_argument('--wait', action='store_true', help='Wait for Mage startup and DB migrations first')
    parser.add_argument('--clean', action='store_true', help='Remove unused triggers and reset standard triggers to YAML defaults')
    args = parser.parse_args()

    if args.wait:
        wait_for_mage_ready(args.db, timeout_sec=90)

    rows = sync_triggers(args.db, clean=args.clean)
    print(f'[TRIGGER SYNC OK] Hiện có {len(rows)} trigger trong Mage:', flush=True)
    for r in rows:
        print(f'  id={r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
