# insurance 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

原始记录 · ID 关联为演示重建

## agentinfo

字段：agentid (bigint), gender (text), licenseissuedate (text), licenseexpirationdate (text), commissionstructure (text)。

主键：agentid。

## beneficiaryinfo

字段：beneficiaryid (bigint), gender (text), nationality (text)。

主键：beneficiaryid。

## claiminfo

字段：claimnumber (text), policynumber (text), claimdate (text), claimtype (text), claimamount (bigint), claimstatus (text), beneficiaryid (bigint), reviewdate (text), paymentmethod (text), paymentdate (text), denialreason (text)。

主键：claimnumber。

claiminfo.beneficiaryid → beneficiaryinfo.beneficiaryid（已验证外键）。

claiminfo.policynumber → policyinfo.policynumber（已验证外键）。

## customerinfo

字段：customerid (bigint), gender (text), maritalstatus (text), occupation (text), registrationdate (text), customertype (text), sourceofcustomer (text), customerstatus (text)。

主键：customerid。

## employeeinfo

字段：employeeid (bigint), gender (text), hiredate (text), position (text), department (text), location (text), employeetype (text), employeestatus (text)。

主键：employeeid。

## policyinfo

字段：policynumber (text), customerid (bigint), productid (bigint), policystatus (text), relationship (text), policystartdate (text), policyenddate (text), premiumpaymentstatus (text), paymentdate (text), paymentmethod (text), agentid (bigint)。

主键：policynumber。

policyinfo.agentid → agentinfo.agentid（已验证外键）。

policyinfo.customerid → customerinfo.customerid（已验证外键）。

policyinfo.productid → productinfo.productid（已验证外键）。

## productinfo

字段：productid (bigint), productname (text), producttype (text), coveragerange (text), coverageterm (text), premium (bigint), paymentfrequency (text), productfeatures (text), agelimit (bigint), premiumcalculation (text), claimsprocess (text), underwritingrequirements (text), salesregion (text), productstatus (text)。

主键：productid。

## 理赔统计

claiminfo 每行一笔理赔记录。claimamount 是理赔金额，claimtype 是理赔类型，claimstatus 是理赔状态。claimdate 为日期文本。

## 客户统计

customerinfo 含客户类型、来源、状态、性别、婚姻状况与注册日期。可按这些维度进行汇总。

## 代理人

agentinfo 含代理人执照签发与到期日期及佣金结构。

## 受益人

beneficiaryinfo 可按国籍等维度汇总受益人数。

## 内部员工

employeeinfo 含部门、职位、工作地点和员工状态。

## 保险产品

productinfo 每行一款保险产品。producttype 是产品类型，premium 是 paymentfrequency 指定的每期保费。按险种计算平均每期保费和产品数时，以产品为统计单位。

## 保单统计

policyinfo 每行一份保单。用 policynumber 计数，按用户指定的客户、代理人或产品汇总。起止日文本含时间，计算缴费期时转换为 date。paymentdate 和 premiumpaymentstatus 可描述记录的缴费日期和状态。

## 保单保费计算口径

保险源库中，productinfo.premium 是 paymentfrequency 指定周期的每期保费。有已验证的产品外键时按 policyinfo.productid = productinfo.productid 联接保单产品。问每份保单保费、代理人业绩总保费或客户总保费时，未指定实缴就按合同期应缴保费计算，输出列 total_contract_premium。每月、每季度、每年分别间隔 1、3、12 个日历月。首期在 policystartdate::date，从起日按期顺延，统计早于 policyenddate::date 的缴费日。结束日不另计一期，尾期不按天折算。先按每份保单用每期保费乘期数，再按 agentid、customerid 等汇总，不直接 SUM(premium)。查询每个代理人的保单数和总保费时，直接复用已检索到的「代理人业绩」SQL 案例，保留其分层 CTE。按客户统计时改用 customerid 与 customerinfo。未指定状态时纳入所有保单。无保单的代理人或客户的保单数和总保费均为 0。日期、金额或频率缺失时保留 NULL，可另报无法估算的保单数。单个 paymentdate 或已支付状态不代表每期均已到账。累计实缴需缴费明细，不能用合同期应缴代替。

## 客户保单联查

演示重建的客户外键为 policyinfo.customerid → customerinfo.customerid。查询每个客户的保单数时从 customerinfo 左联接 policyinfo，并计数 policyinfo.policynumber。当前关联用于演示，数据中的姓名和其他业务字段来自原课件。

## 保单和理赔的重建关联

以 Schema 中已验证的外键为准。保单的客户、代理人和产品，以及理赔的保单和受益人，均使用演示重建的关联。按保单汇总前先控制理赔联接对保单粒度的影响。
