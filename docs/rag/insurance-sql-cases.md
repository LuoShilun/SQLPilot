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

口径：以客户为粒度，从客户表左联接保单表，计数右表保单号。源库的客户关联按演示规则重建。若同时查询总保费，先按下方规则计算每份保单的合同期应缴保费，再按客户汇总。

```sql
SELECT c.customerid, COUNT(p.policynumber) AS policy_count
FROM public.customerinfo AS c
LEFT JOIN public.policyinfo AS p ON p.customerid = c.customerid
GROUP BY c.customerid
ORDER BY c.customerid;
```

---

## 合同期应缴保费口径

适用问题：每份保单实际保费、每个代理人的保单数和总保费、每个客户的保费金额和保单数。未明确要求实缴时，按合同期应缴计算，列名用 `total_contract_premium`。

`policyinfo.productid` 对应 `productinfo.productid`。`premium` 是每期金额，`paymentfrequency` 的每月、每季度、每年间隔 1、3、12 个日历月。首期从保单开始日计，结束日不计。尾期发生缴费时计整期。把起止时间文本转成 `date`，按每份保单的缴费期数乘每期金额，然后汇总。

用 `AGE(结束日, 开始日)` 求整月数，整月数整除周期月数得 `n`。若开始日顺延 `n × 周期月数` 后仍早于结束日，计 `n+1` 期，否则计 `n` 期。日期、金额或周期缺失时，保费返回 NULL。产品的 `coverageterm` 不是这份保单的期限。单个 `paymentdate` 和缴费状态无法确定累计实缴。

---

## 代理人业绩：保单数与总保费

查询每个代理人代理的保单数量和总保费金额，以评估代理人业绩。

```sql
WITH t AS (
 SELECT p.policynumber,p.agentid,p.policystartdate::date s,p.policyenddate::date e,r.premium,
 CASE r.paymentfrequency WHEN '每月' THEN 1 WHEN '每季度' THEN 3 WHEN '每年' THEN 12 END step
 FROM policyinfo p LEFT JOIN productinfo r ON p.productid=r.productid
), c AS (
 SELECT policynumber,agentid,CASE WHEN e>s THEN premium::numeric*
 (n+((s+n*step*INTERVAL '1 month')::date<e)::int) END AS due
 FROM (SELECT policynumber,agentid,premium,s,e,step,
 (12*EXTRACT(YEAR FROM AGE(e,s))+EXTRACT(MONTH FROM AGE(e,s)))::int/step AS n FROM t) x
)
SELECT a.agentid,COUNT(c.policynumber) AS policy_count,
 CASE WHEN COUNT(c.due)=COUNT(c.policynumber) THEN COALESCE(SUM(c.due),0) END AS total_contract_premium
FROM agentinfo a LEFT JOIN c ON a.agentid=c.agentid GROUP BY a.agentid;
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
