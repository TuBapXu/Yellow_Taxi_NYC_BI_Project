-- UP01 | PostgreSQL 16. Run after 01_init.sql with psql -v ON_ERROR_STOP=1.
-- Safe on an existing warehouse. No data changes to file_manifest, batch_log, staging or dds.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL TIME ZONE 'UTC';

DO $check$
DECLARE
    unknown_status text;
BEGIN
    IF NOT pg_try_advisory_xact_lock(hashtextextended('meta.up01', 0)) THEN
        RAISE EXCEPTION 'UP01 is already running';
    END IF;
    IF to_regclass('meta.file_manifest') IS NULL OR to_regclass('meta.batch_log') IS NULL THEN
        RAISE EXCEPTION 'Run 01_init.sql before UP01';
    END IF;
    SELECT string_agg(DISTINCT load_status, ', ') INTO unknown_status
    FROM meta.file_manifest
    WHERE load_status NOT IN ('PENDING','PROCESSING','STAGED','FACT_LOADED','AUDITED',
                              'PUBLISHED','FAILED','SUCCESS','COMPLETED_WITH_QUARANTINE','MISMATCH');
    IF unknown_status IS NOT NULL THEN
        RAISE EXCEPTION 'Review unknown manifest statuses first: %', unknown_status;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid = 'meta.file_manifest'::regclass
                   AND conname = 'ck_manifest_status_up01') THEN
        -- The older loader, S03 and run_bulk_pipeline still use the last three states.
        ALTER TABLE meta.file_manifest ADD CONSTRAINT ck_manifest_status_up01
            CHECK (load_status IN ('PENDING','PROCESSING','STAGED','FACT_LOADED','AUDITED',
                                  'PUBLISHED','FAILED','SUCCESS','COMPLETED_WITH_QUARANTINE','MISMATCH'));
    END IF;
END
$check$;

CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE IF NOT EXISTS meta.etl_watermark (
    pipeline_name varchar(100) PRIMARY KEY CHECK (btrim(pipeline_name) <> ''),
    lset timestamptz,
    cet timestamptz,
    active_run_id text,
    last_success_run_id text,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_watermark_order CHECK (lset IS NULL OR cet IS NULL OR cet >= lset),
    CONSTRAINT ck_watermark_owner CHECK ((cet IS NULL) = (active_run_id IS NULL))
);
COMMENT ON COLUMN meta.etl_watermark.lset IS
    'UTC cutoff of last published run. Only advance after the final gate. NULL = no verified run.';
COMMENT ON COLUMN meta.etl_watermark.cet IS
    'Scan cutoff owned by active_run_id. Clear both at run end. File month is independent.';

-- Validate ISO dates by casting and reject incomplete or incorrectly typed JSON.
CREATE OR REPLACE FUNCTION meta.up01_valid_params(code text, p jsonb)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE STRICT AS $fn$
DECLARE
    k text;
    v text;
    threshold_key text;
BEGIN
    IF jsonb_typeof(p) <> 'object' THEN RETURN false; END IF;
    threshold_key := CASE code
        WHEN 'DURATION_OVER_24H' THEN 'max_seconds'
        WHEN 'DISTANCE_OUTLIER' THEN 'max_miles'
        WHEN 'AMOUNT_OVER_5000' THEN 'max_usd'
        WHEN 'INCONSISTENT_TOTAL' THEN 'tolerance_usd'
    END;
    IF threshold_key IS NOT NULL THEN
        RETURN coalesce(jsonb_typeof(p->threshold_key) = 'number'
          AND ((p->>threshold_key)::numeric > 0
            OR (code = 'INCONSISTENT_TOTAL' AND (p->>threshold_key)::numeric = 0)), false);
    ELSIF code = 'INVALID_PASSENGER_COUNT' THEN
        RETURN coalesce(jsonb_typeof(p->'min_count') = 'number'
            AND jsonb_typeof(p->'max_count') = 'number'
            AND (p->>'min_count')::integer > 0
            AND (p->>'min_count')::integer <= (p->>'max_count')::integer, false);
    ELSIF code = 'DATE_OUT_OF_DOMAIN' THEN
        FOREACH k IN ARRAY ARRAY['switch_month','historical_start','historical_end'] LOOP
            v := p->>k;
            IF v IS NULL OR v !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RETURN false; END IF;
            PERFORM v::date;
        END LOOP;
        FOREACH k IN ARRAY ARRAY['days_before','days_after'] LOOP
            IF jsonb_typeof(p->k) IS DISTINCT FROM 'number'
               OR (p->>k)::integer < 0 THEN RETURN false; END IF;
        END LOOP;
        RETURN right(p->>'switch_month', 2) = '01'
            AND (p->>'historical_start')::date <= (p->>'historical_end')::date;
    END IF;
    RETURN true;
EXCEPTION WHEN data_exception THEN RETURN false;
END
$fn$;

CREATE TABLE IF NOT EXISTS meta.dq_rule_config (
    rule_code varchar(64) NOT NULL CHECK (btrim(rule_code) <> ''),
    rule_group varchar(16) NOT NULL CHECK (rule_group IN ('time','distance','amount','attribute')),
    rule_version varchar(32) NOT NULL CHECK (btrim(rule_version) <> ''),
    effective_from date NOT NULL CHECK (extract(day FROM effective_from) = 1),
    effective_to date CHECK (extract(day FROM effective_to) = 1 AND effective_to > effective_from),
    is_active boolean NOT NULL DEFAULT true,
    params jsonb NOT NULL DEFAULT '{}',
    description text NOT NULL,
    PRIMARY KEY (rule_code, rule_version, effective_from),
    CONSTRAINT ck_dq_params CHECK (meta.up01_valid_params(rule_code, params)),
    CONSTRAINT ex_dq_active_period EXCLUDE USING gist (
        rule_code WITH =, daterange(effective_from, effective_to, '[)') WITH &&
    ) WHERE (is_active)
);
COMMENT ON TABLE meta.dq_rule_config IS
    'Effective period [from, to) applies to source file month. Pickup and dropoff date bounds are inclusive.';

-- One shared implementation of the date window for UP02. No dependency on DimDate.
CREATE OR REPLACE FUNCTION meta.dq_date_window(file_month date)
RETURNS TABLE (rule_version varchar(32), domain_start date, domain_end date)
LANGUAGE plpgsql STABLE AS $fn$
DECLARE
    cfg meta.dq_rule_config%ROWTYPE;
BEGIN
    IF file_month IS NULL OR extract(day FROM file_month) <> 1 THEN
        RAISE EXCEPTION 'Expected first day of file month, got %', file_month;
    END IF;
    SELECT * INTO STRICT cfg FROM meta.dq_rule_config d
    WHERE d.rule_code = 'DATE_OUT_OF_DOMAIN' AND d.is_active
      AND daterange(d.effective_from, d.effective_to, '[)') @> file_month;
    rule_version := cfg.rule_version;
    IF file_month < (cfg.params->>'switch_month')::date THEN
        domain_start := (cfg.params->>'historical_start')::date;
        domain_end := (cfg.params->>'historical_end')::date;
    ELSE
        domain_start := file_month - (cfg.params->>'days_before')::integer;
        domain_end := (file_month + interval '1 month')::date - 1 + (cfg.params->>'days_after')::integer;
    END IF;
    RETURN NEXT;
EXCEPTION WHEN no_data_found THEN
    RAISE EXCEPTION 'No active DATE_OUT_OF_DOMAIN configuration for %', file_month;
END
$fn$;

CREATE TABLE IF NOT EXISTS meta.kpi_definition (
    kpi_code varchar(64) NOT NULL CHECK (btrim(kpi_code) <> ''),
    kpi_version varchar(32) NOT NULL,
    kpi_name text NOT NULL,
    formula text NOT NULL CHECK (btrim(formula) <> ''),
    filter_spec jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(filter_spec) = 'object'),
    unit text NOT NULL,
    warning_operator varchar(2) CHECK (warning_operator IN ('>','>=','<','<=','=','<>')),
    warning_value numeric,
    is_active boolean NOT NULL DEFAULT true,
    PRIMARY KEY (kpi_code, kpi_version),
    CONSTRAINT ck_kpi_warning_pair CHECK ((warning_operator IS NULL) = (warning_value IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_kpi_active ON meta.kpi_definition(kpi_code) WHERE is_active;
COMMENT ON COLUMN meta.kpi_definition.formula IS
    'Aggregate expression over filtered trips. Rates use 0..1. Do not execute arbitrary metadata as SQL.';
COMMENT ON COLUMN meta.kpi_definition.filter_spec IS
    'AND of equality filters, except ne (not equal). IsElectronicTipObservable joins DimPaymentType on PaymentTypeKey.';

CREATE TABLE IF NOT EXISTS meta.pipeline_step_run (
    step_run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pipeline_name varchar(100) NOT NULL,
    run_id text NOT NULL,
    block_uuid text NOT NULL,
    batch_id varchar(64) REFERENCES meta.batch_log(batch_id),
    file_id integer REFERENCES meta.file_manifest(file_id),
    attempt_no integer NOT NULL DEFAULT 1 CHECK (attempt_no > 0),
    status varchar(16) NOT NULL CHECK (status IN ('RUNNING','SUCCESS','FAILED','SKIPPED')),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    rows_in bigint CHECK (rows_in >= 0),
    rows_out bigint CHECK (rows_out >= 0),
    quarantine_rows bigint CHECK (quarantine_rows >= 0),
    error_message text,
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details) = 'object'),
    CONSTRAINT uq_step_attempt UNIQUE NULLS NOT DISTINCT
        (pipeline_name, run_id, block_uuid, file_id, attempt_no),
    CONSTRAINT ck_step_clock CHECK (finished_at >= started_at),
    CONSTRAINT ck_step_end CHECK ((status = 'RUNNING') = (finished_at IS NULL)),
    CONSTRAINT ck_step_failure CHECK (status <> 'FAILED' OR nullif(btrim(error_message), '') IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ix_step_run_time ON meta.pipeline_step_run(pipeline_name, run_id, started_at);
CREATE INDEX IF NOT EXISTS ix_step_batch ON meta.pipeline_step_run(batch_id) WHERE batch_id IS NOT NULL;
COMMENT ON TABLE meta.pipeline_step_run IS
    'One attempt per run, block and optional file. Store file SHA256 and rule version in details.';

-- A partially applied, incompatible schema must fail before inserting any seeds.
DO $shape$
DECLARE
    col record;
BEGIN
    FOR col IN SELECT * FROM (VALUES
        ('file_manifest','file_id','integer'), ('file_manifest','load_status','character varying(32)'),
        ('batch_log','batch_id','character varying(64)'),
        ('etl_watermark','pipeline_name','character varying(100)'),
        ('etl_watermark','lset','timestamp with time zone'),
        ('etl_watermark','cet','timestamp with time zone'),
        ('etl_watermark','active_run_id','text'), ('etl_watermark','last_success_run_id','text'),
        ('etl_watermark','updated_at','timestamp with time zone'),
        ('dq_rule_config','rule_code','character varying(64)'),
        ('dq_rule_config','rule_group','character varying(16)'),
        ('dq_rule_config','rule_version','character varying(32)'),
        ('dq_rule_config','effective_from','date'), ('dq_rule_config','effective_to','date'),
        ('dq_rule_config','params','jsonb'), ('dq_rule_config','is_active','boolean'),
        ('kpi_definition','kpi_code','character varying(64)'),
        ('kpi_definition','kpi_version','character varying(32)'),
        ('kpi_definition','formula','text'), ('kpi_definition','filter_spec','jsonb'),
        ('kpi_definition','warning_value','numeric'), ('kpi_definition','is_active','boolean'),
        ('pipeline_step_run','step_run_id','bigint'),
        ('pipeline_step_run','pipeline_name','character varying(100)'),
        ('pipeline_step_run','batch_id','character varying(64)'),
        ('pipeline_step_run','file_id','integer'), ('pipeline_step_run','attempt_no','integer'),
        ('pipeline_step_run','started_at','timestamp with time zone'),
        ('pipeline_step_run','finished_at','timestamp with time zone'),
        ('pipeline_step_run','rows_in','bigint'), ('pipeline_step_run','rows_out','bigint'),
        ('pipeline_step_run','quarantine_rows','bigint'), ('pipeline_step_run','details','jsonb')
    ) AS expected(tbl, field, kind) LOOP
        IF NOT EXISTS (
            SELECT FROM pg_attribute a WHERE a.attrelid = ('meta.' || col.tbl)::regclass
              AND a.attname = col.field AND NOT a.attisdropped
              AND format_type(a.atttypid, a.atttypmod) = col.kind
        ) THEN
            RAISE EXCEPTION 'UP01 expected meta.%.% to have type %', col.tbl, col.field, col.kind;
        END IF;
    END LOOP;
END
$shape$;

INSERT INTO meta.etl_watermark (pipeline_name)
VALUES ('initial_backfill_pipeline'), ('master_etl_pipeline')
ON CONFLICT (pipeline_name) DO NOTHING;

-- Stable contract codes, including legacy names that contain the original threshold.
INSERT INTO meta.dq_rule_config
    (rule_group, rule_code, params, description, rule_version, effective_from)
SELECT grp, code, config::jsonb, label, 'v1.2', DATE '2021-01-01'
FROM (VALUES
    ('time','MISSING_TIME','{}','Thiếu thời gian đón hoặc trả'),
    ('time','DATE_OUT_OF_DOMAIN','{"switch_month":"2024-01-01","historical_start":"2020-12-31","historical_end":"2024-01-01","days_before":1,"days_after":1}','Ngày đón hoặc trả ngoài miền của file'),
    ('time','TIME_REVERSED','{}','Thời điểm trả không sau thời điểm đón'),
    ('time','DURATION_OVER_24H','{"max_seconds":86400}','Thời lượng vượt ngưỡng giây'),
    ('distance','MISSING_DISTANCE','{}','Thiếu quãng đường'),
    ('distance','NEGATIVE_DISTANCE','{}','Quãng đường âm'),
    ('distance','ZERO_DISTANCE','{}','Quãng đường bằng 0'),
    ('distance','DISTANCE_OUTLIER','{"max_miles":100}','Quãng đường vượt ngưỡng dặm'),
    ('amount','MISSING_TOTAL_AMOUNT','{}','Thiếu tổng tiền'),
    ('amount','MISSING_FARE_AMOUNT','{}','Thiếu cước'),
    ('amount','MISSING_TIP_AMOUNT','{}','Thiếu tiền tip'),
    ('amount','NEGATIVE_TOTAL_AMOUNT','{}','Tổng tiền âm'),
    ('amount','ZERO_TOTAL_AMOUNT','{}','Tổng tiền bằng 0'),
    ('amount','NEGATIVE_FARE','{}','Cước âm'),
    ('amount','NEGATIVE_TIP','{}','Tiền tip âm'),
    ('amount','AMOUNT_OVER_5000','{"max_usd":5000}','Tổng tiền vượt ngưỡng USD'),
    ('amount','INCONSISTENT_TOTAL','{"tolerance_usd":0.01}','Tổng cộng dung sai nhỏ hơn cước + tip + phí cầu đường (thiếu phí tính 0)'),
    ('attribute','MISSING_PASSENGER_COUNT','{}','Thiếu số hành khách'),
    ('attribute','INVALID_PASSENGER_COUNT','{"min_count":1,"max_count":9}','Số hành khách ngoài khoảng cho phép'),
    ('attribute','MISSING_VENDOR','{}','Thiếu mã nhà cung cấp'),
    ('attribute','UNMAPPED_VENDOR','{}','Mã nhà cung cấp chưa được ánh xạ'),
    ('attribute','MISSING_RATE_CODE','{}','Thiếu mã biểu phí'),
    ('attribute','UNMAPPED_RATE_CODE','{}','Mã biểu phí chưa được ánh xạ'),
    ('attribute','MISSING_STORE_AND_FWD_FLAG','{}','Thiếu cờ lưu và chuyển tiếp'),
    ('attribute','INVALID_STORE_AND_FWD_FLAG','{"allowed":["Y","N"]}','Cờ lưu và chuyển tiếp không hợp lệ'),
    ('attribute','MONEY_ROUNDED','{"decimal_places":2}','Tiền đã làm tròn đến cent')
) AS v(grp, code, config, label)
ON CONFLICT (rule_code, rule_version, effective_from) DO NOTHING;

-- Business warning levels remain NULL until agreed. Numerators and denominators
-- share the same filtered population except for the explicit DQ numerator.
INSERT INTO meta.kpi_definition (kpi_code, kpi_name, formula, filter_spec, unit, kpi_version)
SELECT code, label, expr, filters::jsonb, unit_name, 'v1.0'
FROM (VALUES
    ('TRIPS_GROSS','Tổng chuyến','COUNT(*)','{}','chuyến'),
    ('REVENUE_GROSS','Doanh thu gộp','SUM("TotalAmount")','{}','USD'),
    ('REVENUE_USABLE','Doanh thu đủ điều kiện','SUM("TotalAmount")','{"IsAmountUsable":true}','USD'),
    ('AVG_FARE','Cước trung bình mỗi chuyến','SUM("FareAmount") / NULLIF(COUNT(*),0)','{"IsAmountUsable":true}','USD/chuyến'),
    ('TIP_RATE','Tỷ lệ tip','SUM("TipAmount") / NULLIF(SUM("FareAmount"),0)','{"IsAmountUsable":true,"IsElectronicTipObservable":true,"FareAmount":{"gt":0}}','%'),
    ('AVG_DISTANCE','Quãng đường trung bình','SUM("TripDistanceMiles") / NULLIF(COUNT(*),0)','{"IsDistanceUsable":true}','dặm/chuyến'),
    ('AVG_DURATION','Thời gian trung bình','SUM("TripDurationSeconds") / 60 / NULLIF(COUNT(*),0)','{"IsTimeUsable":true}','phút/chuyến'),
    ('AVG_SPEED','Tốc độ trung bình','SUM("TripDistanceMiles") * 3600 / NULLIF(SUM("TripDurationSeconds"),0)','{"IsTimeUsable":true,"IsDistanceUsable":true}','mph'),
    ('AVG_PASSENGERS','Số khách trung bình mỗi chuyến','SUM("PassengerCount")::numeric / NULLIF(COUNT(*),0)','{"PassengerGroupKey":{"ne":0}}','khách/chuyến'),
    ('DQ_ISSUE_RATE','Tỷ lệ dòng có lỗi DQ','(COUNT(*) FILTER (WHERE NOT ("IsTimeUsable" AND "IsDistanceUsable" AND "IsAmountUsable")))::numeric / NULLIF(COUNT(*),0)','{}','%')
) AS v(code,label,expr,filters,unit_name)
ON CONFLICT (kpi_code, kpi_version) DO NOTHING;

-- Validate on every execution. Record the first successful check exactly once.
DO $validate$
DECLARE
    started timestamptz := clock_timestamp();
    n_watermarks int;
    n_rules int;
    n_kpis int;
BEGIN
    SELECT count(*) INTO n_watermarks FROM meta.etl_watermark
    WHERE pipeline_name IN ('initial_backfill_pipeline','master_etl_pipeline');
    SELECT count(DISTINCT rule_code) INTO n_rules FROM meta.dq_rule_config
    WHERE rule_version = 'v1.2' AND effective_from = DATE '2021-01-01'
        AND meta.up01_valid_params(rule_code, params);
    SELECT count(*) INTO n_kpis FROM meta.kpi_definition WHERE kpi_version = 'v1.0'
        AND kpi_code IN ('TRIPS_GROSS','REVENUE_GROSS','REVENUE_USABLE','AVG_FARE','TIP_RATE',
                         'AVG_DISTANCE','AVG_DURATION','AVG_SPEED','AVG_PASSENGERS','DQ_ISSUE_RATE');
    IF n_watermarks <> 2 OR n_rules < 26 OR n_kpis <> 10 THEN
        RAISE EXCEPTION 'UP01 incomplete seeds: watermarks %, rules %, KPIs %', n_watermarks, n_rules, n_kpis;
    END IF;
    IF (SELECT count(*) FROM pg_constraint WHERE connamespace='meta'::regnamespace
        AND convalidated AND (conrelid, conname) IN (
            ('meta.file_manifest'::regclass,'ck_manifest_status_up01'),
            ('meta.etl_watermark'::regclass,'ck_watermark_order'),
            ('meta.etl_watermark'::regclass,'ck_watermark_owner'),
            ('meta.dq_rule_config'::regclass,'ck_dq_params'),
            ('meta.dq_rule_config'::regclass,'ex_dq_active_period'),
            ('meta.kpi_definition'::regclass,'ck_kpi_warning_pair'),
            ('meta.pipeline_step_run'::regclass,'uq_step_attempt'),
            ('meta.pipeline_step_run'::regclass,'ck_step_clock'),
            ('meta.pipeline_step_run'::regclass,'ck_step_end'),
            ('meta.pipeline_step_run'::regclass,'ck_step_failure')
        )) <> 10 THEN
        RAISE EXCEPTION 'UP01 constraint mismatch, review existing schema';
    END IF;
    INSERT INTO meta.pipeline_step_run
        (pipeline_name,run_id,block_uuid,status,started_at,finished_at,details)
    SELECT 'metadata_upgrade','UP01-v1','validate_seed','SUCCESS',started,clock_timestamp(),
           jsonb_build_object('watermarks',n_watermarks,'rules',n_rules,'kpis',n_kpis)
    WHERE NOT EXISTS (
        SELECT FROM meta.pipeline_step_run
        WHERE pipeline_name='metadata_upgrade' AND run_id='UP01-v1'
          AND block_uuid='validate_seed' AND file_id IS NULL AND attempt_no=1 AND status='SUCCESS'
    );
    RAISE NOTICE 'UP01 verified: % watermarks, % DQ rules, % KPIs', n_watermarks, n_rules, n_kpis;
END
$validate$;
COMMIT;
