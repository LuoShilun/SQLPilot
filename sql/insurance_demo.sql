DO $$
BEGIN
    IF current_database() <> 'insurance_demo' THEN
        RAISE EXCEPTION 'Run this script only in insurance_demo';
    END IF;
END
$$;

SET LOCAL search_path = public, pg_catalog;

CREATE TABLE customerinfo (
    customerid bigint PRIMARY KEY,
    name text NOT NULL,
    gender text NOT NULL,
    occupation text NOT NULL,
    customertype text NOT NULL,
    sourceofcustomer text NOT NULL,
    customerstatus text NOT NULL,
    registrationdate date NOT NULL
);

CREATE TABLE agentinfo (
    agentid bigint PRIMARY KEY,
    name text NOT NULL,
    licenseissuedate date NOT NULL,
    licenseexpirationdate date NOT NULL,
    commissionstructure text NOT NULL
);

CREATE TABLE beneficiaryinfo (
    beneficiaryid bigint PRIMARY KEY,
    name text NOT NULL,
    nationality text NOT NULL
);

CREATE TABLE productinfo (
    productid bigint PRIMARY KEY,
    productname text NOT NULL UNIQUE,
    producttype text NOT NULL,
    premium numeric(12,2) NOT NULL CHECK (premium > 0),
    paymentfrequency text NOT NULL,
    agelimit integer NOT NULL,
    salesregion text NOT NULL,
    productstatus text NOT NULL
);

CREATE TABLE employeeinfo (
    employeeid bigint PRIMARY KEY,
    name text NOT NULL,
    position text NOT NULL,
    department text NOT NULL,
    hiredate date NOT NULL,
    location text NOT NULL,
    employeetype text NOT NULL,
    employeestatus text NOT NULL,
    supervisorid bigint REFERENCES employeeinfo(employeeid),
    CHECK (supervisorid IS DISTINCT FROM employeeid)
);

CREATE TABLE policyinfo (
    policynumber text PRIMARY KEY,
    customerid bigint NOT NULL REFERENCES customerinfo(customerid),
    productid bigint NOT NULL REFERENCES productinfo(productid),
    agentid bigint NOT NULL REFERENCES agentinfo(agentid),
    beneficiaryid bigint NOT NULL REFERENCES beneficiaryinfo(beneficiaryid),
    relationship text NOT NULL,
    policystatus text NOT NULL,
    policystartdate date NOT NULL,
    policyenddate date NOT NULL CHECK (policyenddate > policystartdate),
    premium_due numeric(12,2) NOT NULL CHECK (premium_due > 0),
    premium_paid numeric(12,2) NOT NULL CHECK (premium_paid BETWEEN 0 AND premium_due),
    premiumpaymentstatus text NOT NULL,
    paymentdate date,
    paymentmethod text,
    UNIQUE (policynumber, beneficiaryid)
);

CREATE TABLE claiminfo (
    claimnumber text PRIMARY KEY,
    policynumber text NOT NULL REFERENCES policyinfo(policynumber),
    beneficiaryid bigint NOT NULL REFERENCES beneficiaryinfo(beneficiaryid),
    claimhandlerid bigint NOT NULL REFERENCES employeeinfo(employeeid),
    claimdate date NOT NULL,
    claimtype text NOT NULL,
    claimamount numeric(12,2) NOT NULL CHECK (claimamount > 0),
    claimstatus text NOT NULL,
    reviewdate date,
    paymentdate date,
    paymentmethod text,
    denialreason text,
    FOREIGN KEY (policynumber, beneficiaryid) REFERENCES policyinfo(policynumber, beneficiaryid)
);

INSERT INTO customerinfo
SELECT n, '演示客户' || n, (ARRAY['女', '男'])[1 + n % 2],
       (ARRAY['职员', '教师', '个体经营', '工程师', '退休'])[1 + n % 5],
       (ARRAY['个人', '家庭', '企业'])[1 + n % 3],
       (ARRAY['官网', '线下门店', '代理转介', '合作渠道'])[1 + n % 4],
       CASE WHEN n % 12 = 0 THEN '休眠' ELSE '正常' END,
       DATE '2023-01-01' + n % 240
FROM generate_series(1, 240) AS series(n);

INSERT INTO agentinfo
SELECT n, '演示代理人' || n, DATE '2022-01-01' + 7 * n,
       DATE '2028-01-01' + 7 * n, (ARRAY['固定费率', '阶梯费率'])[1 + n % 2]
FROM generate_series(1, 24) AS series(n);

INSERT INTO beneficiaryinfo
SELECT n, '演示受益人' || n, (ARRAY['中国', '新加坡', '马来西亚'])[1 + n % 3]
FROM generate_series(1, 180) AS series(n);

INSERT INTO productinfo
SELECT n, '演示保险产品' || n,
       (ARRAY['寿险', '健康险', '意外险', '财产险', '车险'])[1 + n % 5],
       480 + 137 * n, '年缴', 50 + n % 21,
       (ARRAY['华东', '华南', '华北'])[1 + n % 3], '在售'
FROM generate_series(1, 30) AS series(n);

INSERT INTO employeeinfo
SELECT n, '演示员工' || n, '部门主管',
       (ARRAY['理赔', '核保', '客户服务', '财务'])[n], DATE '2018-01-01' + n,
       '总部', '全职', '在职', NULL
FROM generate_series(1, 4) AS series(n);

INSERT INTO employeeinfo
SELECT n, '演示员工' || n, '业务专员',
       (ARRAY['理赔', '核保', '客户服务', '财务'])[1 + (n - 5) / 6],
       DATE '2021-01-01' + 15 * n, '总部', '全职', '在职', 1 + (n - 5) / 6
FROM generate_series(5, 28) AS series(n);

WITH assignments AS (
    SELECT n, 1 + (n * 37 + n / 7) % 224 AS customerid,
           1 + (n * 11 + n / 5) % 30 AS productid,
           1 + (n * 5 + n / 11) % 24 AS agentid,
           1 + (n * 41 + n / 23) % 180 AS beneficiaryid,
           DATE '2024-01-01' + (n * 11) % 700 AS starts_on
    FROM generate_series(1, 720) AS series(n)
), quoted AS (
    SELECT a.*, (a.starts_on + INTERVAL '1 year')::date AS ends_on,
           p.premium + n % 9 * 20 AS amount_due
    FROM assignments a JOIN productinfo p USING (productid)
)
INSERT INTO policyinfo
SELECT 'P' || lpad(n::text, 6, '0'), customerid, productid, agentid, beneficiaryid,
       (ARRAY['配偶', '子女', '父母'])[1 + n % 3],
       CASE WHEN ends_on < DATE '2026-11-23' THEN '到期' ELSE '有效' END,
       starts_on, ends_on, amount_due,
       CASE WHEN n % 9 = 0 THEN 0 WHEN n % 5 = 0 THEN round(amount_due * 0.5, 2) ELSE amount_due END,
       CASE WHEN n % 9 = 0 THEN '未缴' WHEN n % 5 = 0 THEN '部分缴费' ELSE '已缴' END,
       CASE WHEN n % 9 <> 0 THEN starts_on END,
       CASE WHEN n % 9 <> 0 THEN '转账' END
FROM quoted;

WITH events AS (
    SELECT n, p.policynumber, p.beneficiaryid, p.policystartdate + 5 + n % 120 AS occurred_on,
           (ARRAY['已赔付', '审核中', '拒赔'])[1 + n % 3] AS status
    FROM generate_series(1, 216) AS series(n)
    JOIN policyinfo p ON p.policynumber = 'P' || lpad((1 + (n * 37) % 720)::text, 6, '0')
)
INSERT INTO claiminfo
SELECT 'C' || lpad(n::text, 6, '0'), policynumber, beneficiaryid, 5 + (n / 5) % 6,
       occurred_on, (ARRAY['医疗', '意外', '财产', '其他'])[1 + n % 4], 800 + (n * 131) % 12000,
       status, CASE WHEN status <> '审核中' THEN occurred_on + 4 END,
       CASE WHEN status = '已赔付' THEN occurred_on + 9 END,
       CASE WHEN status = '已赔付' THEN '转账' END,
       CASE WHEN status = '拒赔' THEN '超出条款范围' END
FROM events;

CREATE INDEX policyinfo_customerid_idx ON policyinfo(customerid);
CREATE INDEX policyinfo_productid_idx ON policyinfo(productid);
CREATE INDEX policyinfo_agentid_idx ON policyinfo(agentid);
CREATE INDEX policyinfo_beneficiaryid_idx ON policyinfo(beneficiaryid);
CREATE INDEX claiminfo_policy_beneficiary_idx ON claiminfo(policynumber, beneficiaryid);
CREATE INDEX claiminfo_beneficiaryid_idx ON claiminfo(beneficiaryid);
CREATE INDEX claiminfo_claimhandlerid_idx ON claiminfo(claimhandlerid);
CREATE INDEX employeeinfo_supervisorid_idx ON employeeinfo(supervisorid);

COMMENT ON DATABASE insurance_demo IS 'SQLPilot 保险演示库，全部为合成数据。';
REVOKE CONNECT, TEMPORARY ON DATABASE insurance_demo FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE insurance_demo TO :"demo_reader";
GRANT USAGE ON SCHEMA public TO :"demo_reader";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"demo_reader";
