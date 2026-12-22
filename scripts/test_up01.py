"""U1..U6 on an isolated, disposable PostgreSQL 16 cluster. Requires Docker only."""
import json
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DB = 'DW_DB_TEST'
NAME = 'up01-test-' + uuid4().hex[:10]
DDL = (ROOT / 'postgres/init/02_metadata_upgrade.sql').read_text(encoding='utf-8-sig')
INIT = (ROOT / 'postgres/init/01_init.sql').read_text(encoding='utf-8-sig')


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def sql(statement, fail=None):
    args = ['docker', 'exec', '-i', NAME, 'psql', '-XAtq', '-v', 'ON_ERROR_STOP=1',
            '-U', 'postgres', '-d', DB]
    result = subprocess.run(args, input=statement, capture_output=True, encoding='utf-8')
    if fail is not None:
        check(result.returncode != 0 and fail in result.stderr, result.stderr or statement[:140])
    else:
        check(result.returncode == 0, result.stderr)
    return result.stdout.strip()


def rows(table):
    return json.loads(sql(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)), '[]') FROM meta.{table} t"))


def metadata():
    return {t: rows(t) for t in ['etl_watermark', 'dq_rule_config', 'kpi_definition', 'pipeline_step_run']}


def verify_seeds():
    state = metadata()
    check([len(items) for items in state.values()] == [2, 26, 10, 1], 'Unexpected seed sizes')
    check(all(w['lset'] is None and w['cet'] is None for w in state['etl_watermark']), 'Synthetic cutoff')
    log = state['pipeline_step_run'][0]
    check(log['block_uuid'] == 'validate_seed' and log['status'] == 'SUCCESS', 'Bad bootstrap log')
    check(log['file_id'] is None and log['batch_id'] is None, 'Synthetic file or batch')
    rules = {row['rule_code']: row['params'] for row in state['dq_rule_config']}
    macro = (ROOT / 'dbt_project/macros/dq_rules.sql').read_text(encoding='utf-8')
    test = (ROOT / 'dbt_project/tests/staging/assert_flag_codes_known.sql').read_text(encoding='utf-8')
    actual = set(re.findall(r"then\s+'([A-Z0-9_]+)'", macro))
    known = set(re.findall(r"'([A-Z0-9_]+)'", test.partition("union all\nselect trip_id")[0]))
    check(set(rules) == actual == known, 'DQ codes differ from dbt v1.2')
    for code, key, val in [('DISTANCE_OUTLIER','max_miles',100), ('DURATION_OVER_24H','max_seconds',86400),
                           ('AMOUNT_OVER_5000','max_usd',5000), ('INCONSISTENT_TOTAL','tolerance_usd',0.01)]:
        check(rules[code][key] == val, code)
    for month, start, end in [('2023-12-01','2020-12-31','2024-01-01'),
                              ('2024-01-01','2023-12-31','2024-02-01'),
                              ('2024-02-01','2024-01-31','2024-03-01')]:
        actual = sql(f"SELECT * FROM meta.dq_date_window('{month}')")
        check(actual == f'v1.2|{start}|{end}', actual)
    # Evaluate all ten initial formulas on a two-trip fixture.
    # This test runs solely inside the disposable database with the reviewed initial seed.
    expected = {'TRIPS_GROSS': 2, 'REVENUE_GROSS': 23, 'REVENUE_USABLE': 25, 'AVG_FARE': 20,
                'TIP_RATE': 0.25, 'AVG_DISTANCE': 4, 'AVG_DURATION': 15, 'AVG_SPEED': 16,
                'AVG_PASSENGERS': 3, 'DQ_ISSUE_RATE': 0.5}
    queries = []
    for k in sorted(state['kpi_definition'], key=lambda k: k['kpi_code']):
        check(k['warning_value'] is None and k['warning_operator'] is None, k['kpi_code'])
        filters = []
        for field, val in k['filter_spec'].items():
            if val is True:
                filters.append(f'"{field}" IS TRUE')
            elif val == {'ne': 0}:
                filters.append(f'"{field}" <> 0')
            elif isinstance(val, dict) and list(val.keys()) == ['gt']:
                filters.append(f'"{field}" > {val["gt"]}')
            else:
                raise AssertionError(f"Unsupported filter_spec for {k['kpi_code']}: {field}={val}")
        condition = ' AND '.join(filters) or 'true'
        queries.append(f"""SELECT {k['formula']} FROM (VALUES
            (25.00,20.00,5.00,4.0,900.0,3,1,true,true,true,true),
            (-2.00,-2.00,0.00,0.0,0.0,0,0,false,false,false,false)
            ) AS trips("TotalAmount","FareAmount","TipAmount","TripDistanceMiles",
                       "TripDurationSeconds","PassengerCount","PassengerGroupKey","IsAmountUsable",
                       "IsTimeUsable","IsDistanceUsable","IsElectronicTipObservable")
            WHERE {condition};""")
    values = [float(v) for v in sql('\n'.join(queries)).splitlines()]
    check(values == [expected[code] for code in sorted(expected)], values)


def test_handoff():
    # Run the same read-only checks as on the live warehouse. Each fault is
    # injected in a fresh connection in this disposable cluster only.
    verify = (ROOT / 'postgres/verify_up01.sql').read_text(encoding='utf-8-sig')
    sql(verify)
    faults = [
        ("is_active=false", "MISSING_VENDOR", "missing or misclassified rules"),
        ("effective_to='2022-08-01'", "TIME_REVERSED", "missing or misclassified rules"),
        ("rule_group='amount'", "ZERO_DISTANCE", "missing or misclassified rules"),
        ("rule_version='v9'", "MISSING_TIME", "mixed rule versions"),
        ("params='{}'", "MONEY_ROUNDED", "invalid parameters"),
        ("""params='{"allowed":[]}'""", "INVALID_STORE_AND_FWD_FLAG", "invalid parameters"),
        ("""params='{"allowed":[null]}'""", "INVALID_STORE_AND_FWD_FLAG", "invalid parameters"),
    ]
    # Keep the UPDATE and the negative probe in a single rollback-only transaction.
    probe = verify.partition("BEGIN READ ONLY;")[2].rpartition("COMMIT;")[0]
    check(bool(probe), 'Missing read-only verification body')
    for change, code, expected in faults:
        sql(f"BEGIN; UPDATE meta.dq_rule_config SET {change} WHERE rule_code='{code}';"
            f"\n{probe}\nROLLBACK;", expected)
    sql(verify)
    print(f'Handoff PASS | 37 months, 26 required codes per month, {len(faults)} bad configurations detected')


def test_constraints():
    for command, error in [
        ("UPDATE meta.file_manifest SET load_status='UNKNOWN'", "ck_manifest_status_up01"),
        ("UPDATE meta.etl_watermark SET lset=now(),cet=now()-interval '1 day',active_run_id='test'", "ck_watermark_order"),
        ("UPDATE meta.etl_watermark SET cet=now()", "ck_watermark_owner"),
        ("UPDATE meta.pipeline_step_run SET rows_out=-1", "check constraint"),
        ("UPDATE meta.pipeline_step_run SET finished_at=started_at-interval '1 hour'", "ck_step_clock"),
        ("UPDATE meta.pipeline_step_run SET status='FAILED'", "ck_step_failure"),
        ("UPDATE meta.dq_rule_config SET params='{}' WHERE rule_code='DATE_OUT_OF_DOMAIN'", "ck_dq_params"),
        ("UPDATE meta.dq_rule_config SET params='{\"max_miles\":-1}' WHERE rule_code='DISTANCE_OUTLIER'", "ck_dq_params"),
        ("UPDATE meta.kpi_definition SET warning_value=2", "ck_kpi_warning_pair"),
        ("INSERT INTO meta.dq_rule_config SELECT rule_code,rule_group,'v2',DATE '2024-01-01',NULL,true,params,description FROM meta.dq_rule_config LIMIT 1", "ex_dq_active_period"),
        ("INSERT INTO meta.pipeline_step_run(pipeline_name,run_id,block_uuid,status) VALUES ('metadata_upgrade','UP01-v1','validate_seed','RUNNING')", "uq_step_attempt"),
        ("SELECT * FROM meta.dq_date_window('2024-01-15')", "Expected first day"),
        ("SELECT * FROM meta.dq_date_window('2020-01-01')", "No active DATE_OUT_OF_DOMAIN"),
    ]:
        sql(command, error)
    sql("""BEGIN;
        INSERT INTO meta.pipeline_step_run(pipeline_name,run_id,block_uuid,status,attempt_no,file_id)
        VALUES ('master_etl_pipeline','run1','load','RUNNING',1,1),
               ('master_etl_pipeline','run1','load','RUNNING',2,1),
               ('master_etl_pipeline','run1','load','RUNNING',1,2),
               ('master_etl_pipeline','run1','scan','RUNNING',1,NULL);
        UPDATE meta.file_manifest SET load_status='PROCESSING';
        UPDATE meta.file_manifest SET load_status='SUCCESS';
        UPDATE meta.file_manifest SET load_status='PUBLISHED';
        ROLLBACK;""")


def run():
    sql(INIT)
    sql(DDL)
    verify_seeds()
    snapshot = metadata()
    sql(DDL)
    check(snapshot == metadata(), 'Clean database changed on re-run')
    print('U1 PASS | fresh 01 + 02 + 02 | seeds 2/26/10/1')
    sql('CREATE DATABASE up01_upgrade_test')
    # Reconnect inside this private container only.
    global DB
    DB = 'up01_upgrade_test'
    sql(INIT)
    sql("""INSERT INTO meta.batch_log(batch_id,pipeline_name,batch_status)
        VALUES ('test-batch','ingest_raw_trips','COMPLETED');
        INSERT INTO meta.file_manifest(file_name,file_path,file_sha256,source_schema_version,
              load_status,total_rows,staged_rows,fact_rows,current_batch_id)
        SELECT 'file-' || n, '/tmp/test', lpad(n::text,64,'0'), 'v2_2023', state,
          10,10,0,'test-batch'
        FROM unnest(ARRAY['SUCCESS','PROCESSING','FAILED','MISMATCH','COMPLETED_WITH_QUARANTINE',
                          'PENDING','STAGED','FACT_LOADED','AUDITED','PUBLISHED'])
             WITH ORDINALITY AS states(state,n);""")
    old = rows('file_manifest'), rows('batch_log')
    check(DDL.rstrip().endswith("COMMIT;"), "Expected a transactional migration")
    sql(DDL.rstrip()[:-7] + "SELECT 1/0; COMMIT;", 'division by zero')
    check(sql("SELECT count(*) FROM information_schema.tables WHERE table_schema='meta'") == '2',
          'DDL leak after rollback')
    check(sql("SELECT count(*) FROM pg_constraint WHERE conname='ck_manifest_status_up01'") == '0',
          'Constraint leak after rollback')
    check(old == (rows('file_manifest'), rows('batch_log')), 'Changed old rows after rollback')
    print('U6 PASS | failure before commit rolled back tables, constraints and preserved old rows')
    sql(DDL)
    check(old == (rows('file_manifest'), rows('batch_log')), 'Changed old rows during upgrade')
    print('U2 PASS | 10 legacy/target states, batch and SUCCESS with fact_rows=0 retained')
    verify_seeds()
    print('U4 PASS | 26 codes vs both dbt sources, 4 thresholds, 3 date windows, 10 KPI calculations')
    test_handoff()
    test_constraints()
    print('U5 PASS | 13 invalid cases rejected, retries and two files in one run accepted')
    sql("""UPDATE meta.etl_watermark SET lset='2024-02-01 00:00:00+00' WHERE pipeline_name='master_etl_pipeline';
        UPDATE meta.dq_rule_config SET params='{"max_miles":90}' WHERE rule_code='DISTANCE_OUTLIER';
        UPDATE meta.kpi_definition SET warning_operator='>', warning_value=0.03 WHERE kpi_code='DQ_ISSUE_RATE';""")
    changed = metadata()
    check(sql("SELECT lset = '2024-02-01 00:00:00+00' FROM meta.etl_watermark "
              "WHERE pipeline_name='master_etl_pipeline'") == 't', 'LSET update failed')
    check(sql("SELECT params->>'max_miles' FROM meta.dq_rule_config WHERE rule_code='DISTANCE_OUTLIER'") == '90',
          'DQ threshold update failed')
    check(sql("SELECT warning_operator='>' AND warning_value=0.03 FROM meta.kpi_definition "
              "WHERE kpi_code='DQ_ISSUE_RATE'") == 't', 'KPI threshold update failed')
    sql(DDL)
    check(changed == metadata(), 'LSET, DQ, KPI or step log changed on re-run')
    check(old == (rows('file_manifest'), rows('batch_log')), 'Changed old rows on re-run')
    sql('ALTER TABLE meta.pipeline_step_run ALTER COLUMN rows_out TYPE integer')
    sql(DDL, 'UP01 expected meta.pipeline_step_run.rows_out to have type bigint')
    print('U3 PASS | edited LSET, 90-mile threshold and test KPI threshold 0.03 preserved | schema drift rejected')


if __name__ == '__main__':
    container_id = subprocess.check_output([
        'docker', 'run', '-d', '--rm', '--name', NAME, '--network', 'none',
        '--tmpfs', '/var/lib/postgresql/data:rw,size=384m',
        '-e', 'POSTGRES_DB=' + DB, '-e', 'POSTGRES_HOST_AUTH_METHOD=trust',
        'postgis/postgis:16-3.4'
    ], text=True).strip()
    try:
        for _ in range(40):
            if subprocess.call(['docker','exec',NAME,'pg_isready','-q','-h','127.0.0.1',
                                '-U','postgres','-d', DB]) == 0:
                break
            time.sleep(1)
        else:
            raise TimeoutError('Postgres test container is not ready')
        run()
    finally:
        subprocess.run(['docker', 'stop', container_id], check=True, stdout=subprocess.DEVNULL)
