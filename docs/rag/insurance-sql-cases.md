# 保险源库 SQL 案例

## 按状态统计保单数

示例问题：按保单状态统计保单数量，并按数量从高到低排列。

口径：每行代表一份保单。按 `policystatus` 分组即可，无需联接客户表。若用户明确限定时间或状态，应应用其筛选条件。

```sql
SELECT policystatus, COUNT(*) AS policy_count
FROM public.policyinfo
GROUP BY policystatus
ORDER BY policy_count DESC, policystatus;
```

---

## 查询每个客户的保单数，包含零保单客户

示例问题：每个客户购买了多少份保单？没有保单的客户也列出来。

口径：以客户为粒度，从客户表左联接保单表，计数右表保单号。源库的客户关联按演示规则重建。保单表缺少应缴与实缴金额，`productinfo.premium` 是产品标价，不能作为源库客户总保费。

```sql
SELECT c.customerid, COUNT(p.policynumber) AS policy_count
FROM public.customerinfo AS c
LEFT JOIN public.policyinfo AS p ON p.customerid = c.customerid
GROUP BY c.customerid
ORDER BY c.customerid;
```

---

## 按险种统计理赔次数和理赔金额

示例问题：每种保险产品类型有多少次理赔，记录的理赔金额合计是多少？

口径：从理赔出发，经保单号找到保单，再用产品 ID 关联产品。`claimamount` 是记录的理赔金额。只有明确提供已赔付状态及其口径时，才按该状态限制结果。

```sql
SELECT pr.producttype, COUNT(c.claimnumber) AS claim_count,
       SUM(c.claimamount) AS total_claim_amount
FROM public.claiminfo AS c
JOIN public.policyinfo AS p ON p.policynumber = c.policynumber
JOIN public.productinfo AS pr ON pr.productid = p.productid
GROUP BY pr.producttype
ORDER BY total_claim_amount DESC, pr.producttype;
```
