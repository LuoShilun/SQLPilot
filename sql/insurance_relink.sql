\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '45s';
SET LOCAL search_path = pg_catalog, public;

DO $$
BEGIN
    IF current_database() <> 'insurance' THEN
        RAISE EXCEPTION 'Run this migration only in insurance';
    END IF;
END
$$;

LOCK TABLE public.agentinfo, public.beneficiaryinfo, public.claiminfo, public.customerinfo,
           public.employeeinfo, public.policyinfo, public.productinfo IN ACCESS EXCLUSIVE MODE;

CREATE SCHEMA insurance_relink;
REVOKE ALL ON SCHEMA insurance_relink FROM PUBLIC;

CREATE TABLE insurance_relink.migration (
    completed_at timestamptz NOT NULL DEFAULT now(),
    backup_file text NOT NULL,
    method text NOT NULL
);
INSERT INTO insurance_relink.migration (backup_file, method)
VALUES (:'backup_file', 'Synthetic one-to-one code mappings for demonstration');

CREATE TABLE insurance_relink.foreign_key_map (
    relation text NOT NULL,
    original_code text NOT NULL,
    assigned_id text NOT NULL,
    PRIMARY KEY (relation, original_code),
    UNIQUE (relation, assigned_id)
);

CREATE TABLE insurance_relink.duplicate_key_map (
    table_name text NOT NULL,
    original_id text NOT NULL,
    assigned_id text NOT NULL,
    PRIMARY KEY (table_name, assigned_id)
);

CREATE TEMP VIEW kept_payloads AS
SELECT 'agentinfo' AS table_name, to_jsonb(t) AS payload FROM public.agentinfo t
UNION ALL SELECT 'customerinfo', to_jsonb(t) FROM public.customerinfo t
UNION ALL SELECT 'employeeinfo', to_jsonb(t) FROM public.employeeinfo t
UNION ALL SELECT 'beneficiaryinfo', to_jsonb(t) - 'beneficiaryid' FROM public.beneficiaryinfo t
UNION ALL SELECT 'productinfo', to_jsonb(t) - 'productid' FROM public.productinfo t
UNION ALL SELECT 'policyinfo', to_jsonb(t) - ARRAY['customerid','agentid','productid'] FROM public.policyinfo t
UNION ALL SELECT 'claiminfo', to_jsonb(t) - ARRAY['claimnumber','policynumber','beneficiaryid'] FROM public.claiminfo t;

CREATE TEMP TABLE original_payloads ON COMMIT DROP AS SELECT * FROM kept_payloads;
DROP VIEW pg_temp.kept_payloads;

CREATE TEMP TABLE link_spec (
    constraint_name text PRIMARY KEY,
    child_table text NOT NULL,
    child_key text NOT NULL,
    parent_table text NOT NULL,
    parent_key text NOT NULL,
    numeric_key boolean NOT NULL
) ON COMMIT DROP;

INSERT INTO link_spec VALUES
    ('relink_policy_customer_fk', 'policyinfo', 'customerid', 'customerinfo', 'customerid', true),
    ('relink_policy_agent_fk', 'policyinfo', 'agentid', 'agentinfo', 'agentid', true),
    ('relink_policy_product_fk', 'policyinfo', 'productid', 'productinfo', 'productid', true),
    ('relink_claim_policy_fk', 'claiminfo', 'policynumber', 'policyinfo', 'policynumber', false),
    ('relink_claim_beneficiary_fk', 'claiminfo', 'beneficiaryid', 'beneficiaryinfo', 'beneficiaryid', true);

DO $$
DECLARE
    link record;
    invalid_count bigint;
BEGIN
    FOR link IN SELECT * FROM pg_temp.link_spec LOOP
        EXECUTE format('SELECT count(*) FROM public.%I AS child
                        WHERE child.%I IS NULL OR btrim(child.%I::text) = ''''
                           OR EXISTS (SELECT 1 FROM public.%I AS parent WHERE parent.%I::text = child.%I::text)',
                       link.child_table, link.child_key, link.child_key, link.parent_table, link.parent_key, link.child_key)
        INTO invalid_count;
        IF invalid_count <> 0 THEN
            RAISE EXCEPTION 'Unexpected missing or already matched values for %.%', link.child_table, link.child_key;
        END IF;
    END LOOP;
END
$$;

DO $$
DECLARE
    field record;
BEGIN
    FOR field IN SELECT * FROM (VALUES ('beneficiaryinfo', 'beneficiaryid'), ('productinfo', 'productid'))
                                  AS spec(table_name, key_name)
    LOOP
        EXECUTE format($dedup$
            WITH ranked AS (
                SELECT t.ctid AS row_id, t.%1$I AS old_id,
                       row_number() OVER (PARTITION BY t.%1$I ORDER BY to_jsonb(t)::text COLLATE "C", t.ctid) AS visit
                FROM public.%2$I AS t
            ), replacement AS (
                SELECT row_id, old_id, (SELECT max(%1$I) FROM public.%2$I)
                                       + row_number() OVER (ORDER BY old_id, visit) AS new_id
                FROM ranked WHERE visit > 1
            ), changed AS (
                UPDATE public.%2$I AS target SET %1$I = replacement.new_id
                FROM replacement WHERE target.ctid = replacement.row_id
                RETURNING replacement.old_id, target.%1$I AS new_id
            )
            INSERT INTO insurance_relink.duplicate_key_map
            SELECT %3$L, old_id::text, new_id::text FROM changed
        $dedup$, field.key_name, field.table_name, field.table_name);
    END LOOP;
END
$$;

WITH ranked AS (
    SELECT c.ctid AS row_id, c.claimnumber,
           row_number() OVER (PARTITION BY c.claimnumber ORDER BY to_jsonb(c)::text COLLATE "C", c.ctid) AS visit
    FROM public.claiminfo AS c
), changed AS (
    UPDATE public.claiminfo AS target
    SET claimnumber = ranked.claimnumber || '-D' || ranked.visit::text
    FROM ranked WHERE target.ctid = ranked.row_id AND ranked.visit > 1
    RETURNING ranked.claimnumber AS old_id, target.claimnumber AS new_id
)
INSERT INTO insurance_relink.duplicate_key_map
SELECT 'claiminfo', old_id, new_id FROM changed;

ALTER TABLE public.agentinfo ADD PRIMARY KEY (agentid);
ALTER TABLE public.beneficiaryinfo ADD PRIMARY KEY (beneficiaryid);
ALTER TABLE public.claiminfo ADD PRIMARY KEY (claimnumber);
ALTER TABLE public.customerinfo ADD PRIMARY KEY (customerid);
ALTER TABLE public.employeeinfo ADD PRIMARY KEY (employeeid);
ALTER TABLE public.policyinfo ADD PRIMARY KEY (policynumber);
ALTER TABLE public.productinfo ADD PRIMARY KEY (productid);

DO $$
DECLARE
    link record;
    source_rows bigint;
    updated_rows bigint;
BEGIN
    FOR link IN SELECT * FROM pg_temp.link_spec ORDER BY constraint_name LOOP
        EXECUTE format($map$
            WITH source_codes AS (
                SELECT id, row_number() OVER (ORDER BY md5(%1$L || '/source/' || id), id COLLATE "C") AS position
                FROM (SELECT DISTINCT %2$I::text AS id FROM public.%3$I) AS codes
            ), parent_keys AS (
                SELECT id, row_number() OVER (ORDER BY md5(%1$L || '/parent/' || id), id COLLATE "C") AS position
                FROM (SELECT %4$I::text AS id FROM public.%5$I) AS ids
            )
            INSERT INTO insurance_relink.foreign_key_map
            SELECT %1$L, source_codes.id, parent_keys.id FROM source_codes JOIN parent_keys USING (position)
        $map$, link.constraint_name, link.child_key, link.child_table, link.parent_key, link.parent_table);

        EXECUTE format('SELECT count(*) FROM public.%I', link.child_table) INTO source_rows;
        EXECUTE format('UPDATE public.%I AS child SET %I = mapping.assigned_id
                        FROM insurance_relink.foreign_key_map AS mapping
                        WHERE mapping.relation = %L AND mapping.original_code = child.%I::text',
                       link.child_table, link.child_key, link.constraint_name, link.child_key);
        GET DIAGNOSTICS updated_rows = ROW_COUNT;
        IF updated_rows <> source_rows OR source_rows = 0 THEN
            RAISE EXCEPTION 'Mapped % of % rows for %.%', updated_rows, source_rows, link.child_table, link.child_key;
        END IF;

        IF link.numeric_key THEN
            EXECUTE format('ALTER TABLE public.%I ALTER COLUMN %I TYPE bigint USING %I::bigint',
                           link.child_table, link.child_key, link.child_key);
        END IF;
        EXECUTE format('ALTER TABLE public.%I ALTER COLUMN %I SET NOT NULL,
                        ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES public.%I (%I)',
                       link.child_table, link.child_key, link.constraint_name, link.child_key,
                       link.parent_table, link.parent_key);
        EXECUTE format('CREATE INDEX %I ON public.%I (%I)',
                       link.child_table || '_' || link.child_key || '_relink_idx', link.child_table, link.child_key);
    END LOOP;
END
$$;

CREATE TEMP VIEW kept_payloads AS
SELECT 'agentinfo' AS table_name, to_jsonb(t) AS payload FROM public.agentinfo t
UNION ALL SELECT 'customerinfo', to_jsonb(t) FROM public.customerinfo t
UNION ALL SELECT 'employeeinfo', to_jsonb(t) FROM public.employeeinfo t
UNION ALL SELECT 'beneficiaryinfo', to_jsonb(t) - 'beneficiaryid' FROM public.beneficiaryinfo t
UNION ALL SELECT 'productinfo', to_jsonb(t) - 'productid' FROM public.productinfo t
UNION ALL SELECT 'policyinfo', to_jsonb(t) - ARRAY['customerid','agentid','productid'] FROM public.policyinfo t
UNION ALL SELECT 'claiminfo', to_jsonb(t) - ARRAY['claimnumber','policynumber','beneficiaryid'] FROM public.claiminfo t;

DO $$
BEGIN
    IF EXISTS (SELECT * FROM pg_temp.kept_payloads EXCEPT ALL SELECT * FROM pg_temp.original_payloads)
       OR EXISTS (SELECT * FROM pg_temp.original_payloads EXCEPT ALL SELECT * FROM pg_temp.kept_payloads) THEN
        RAISE EXCEPTION 'Rows or non-ID fields changed';
    END IF;
END
$$;

SELECT table_name, count(*) AS preserved_rows FROM pg_temp.kept_payloads GROUP BY table_name ORDER BY table_name;
SELECT relation, count(*) AS remapped_codes FROM insurance_relink.foreign_key_map GROUP BY relation ORDER BY relation;
SELECT table_name, count(*) AS reassigned_duplicate_ids FROM insurance_relink.duplicate_key_map GROUP BY table_name ORDER BY table_name;

\if :dry_run
ROLLBACK;
\else
COMMIT;
\endif
