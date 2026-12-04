# 保险演示库 SQL 案例

## 按客户统计保单数、总应缴保费和总实缴保费

示例问题：每个客户有多少份保单，应缴和实缴保费分别是多少？

口径：以客户为粒度，包含零保单客户。应缴用 `premium_due`，实缴用 `premium_paid`。用户只要求其中一个指标时，保留相应列。

```sql
SELECT c.customerid, COUNT(p.policynumber) AS policy_count,
       COALESCE(SUM(p.premium_due), 0) AS total_premium_due,
       COALESCE(SUM(p.premium_paid), 0) AS total_premium_paid
FROM public.customerinfo AS c
LEFT JOIN public.policyinfo AS p ON p.customerid = c.customerid
GROUP BY c.customerid
ORDER BY c.customerid;
```

---

## 按险种统计保单与实缴保费

示例问题：按产品类型汇总保单数量和实缴保费。

口径：从保单表取每份保单的实缴金额，经产品主键取得险种。产品销售地区或状态仅在问题明确要求时筛选。产品标价不参与计算。

```sql
SELECT pr.producttype, COUNT(p.policynumber) AS policy_count,
       SUM(p.premium_paid) AS total_premium_paid
FROM public.policyinfo AS p
JOIN public.productinfo AS pr ON pr.productid = p.productid
GROUP BY pr.producttype
ORDER BY total_premium_paid DESC, pr.producttype;
```

---

## 同时统计每位客户的实缴保费与理赔次数

示例问题：每个客户的实缴保费和理赔次数分别是多少？

口径：一份保单可有多笔理赔，应先按保单预聚代理赔次数，再汇总实缴，避免重复计算同一笔保费。

```sql
WITH claims_per_policy AS (
    SELECT policynumber, COUNT(*) AS claim_count
    FROM public.claiminfo
    GROUP BY policynumber
)
SELECT c.customerid, COALESCE(SUM(p.premium_paid), 0) AS total_paid,
       COALESCE(SUM(cp.claim_count), 0) AS total_claims
FROM public.customerinfo AS c
LEFT JOIN public.policyinfo AS p ON p.customerid = c.customerid
LEFT JOIN claims_per_policy AS cp ON cp.policynumber = p.policynumber
GROUP BY c.customerid
ORDER BY c.customerid;
```
