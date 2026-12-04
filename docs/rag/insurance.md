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

## 保险产品

productinfo 每行一款保险产品。producttype 是产品类型，premium 是产品标价。按险种计算平均保费和产品数时，以产品为统计单位。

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

## 保单统计

policyinfo 每行一份保单。有缴费状态、日期和方式。缺少每份保单的应缴和实缴金额，productinfo.premium 仅表示产品标价。

## 客户保单联查

演示重建的客户外键为 policyinfo.customerid → customerinfo.customerid。查询每个客户的保单数时从 customerinfo 左联接 policyinfo，并计数 policyinfo.policynumber。原始保单缺少应缴和实缴金额，产品标价不用于替代这两个指标。当前关联用于演示，数据中的姓名和其他业务字段来自原课件。

## 保单和理赔的重建关联

以 Schema 中已验证的外键为准。保单的客户、代理人和产品，以及理赔的保单和受益人，均使用演示重建的关联。按保单汇总前先控制理赔联接对保单粒度的影响。
