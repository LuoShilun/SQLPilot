# insurance_demo 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## agentinfo

字段：agentid (bigint), licenseissuedate (date), licenseexpirationdate (date), commissionstructure (text)。

主键：agentid。

## beneficiaryinfo

字段：beneficiaryid (bigint), nationality (text)。

主键：beneficiaryid。

## claiminfo

字段：claimnumber (text), policynumber (text), beneficiaryid (bigint), claimhandlerid (bigint), claimdate (date), claimtype (text), claimamount (numeric), claimstatus (text), reviewdate (date), paymentdate (date), paymentmethod (text), denialreason (text)。

主键：claimnumber。

claiminfo.beneficiaryid → beneficiaryinfo.beneficiaryid（已验证外键）。

claiminfo.claimhandlerid → employeeinfo.employeeid（已验证外键）。

claiminfo.policynumber → policyinfo.policynumber（已验证外键）。

## customerinfo

字段：customerid (bigint), gender (text), occupation (text), customertype (text), sourceofcustomer (text), customerstatus (text), registrationdate (date)。

主键：customerid。

## employeeinfo

字段：employeeid (bigint), position (text), department (text), hiredate (date), location (text), employeetype (text), employeestatus (text), supervisorid (bigint)。

主键：employeeid。

employeeinfo.supervisorid → employeeinfo.employeeid（已验证外键）。

## policyinfo

字段：policynumber (text), customerid (bigint), productid (bigint), agentid (bigint), beneficiaryid (bigint), relationship (text), policystatus (text), policystartdate (date), policyenddate (date), premium_due (numeric), premium_paid (numeric), premiumpaymentstatus (text), paymentdate (date), paymentmethod (text)。

主键：policynumber。

policyinfo.agentid → agentinfo.agentid（已验证外键）。

policyinfo.beneficiaryid → beneficiaryinfo.beneficiaryid（已验证外键）。

policyinfo.customerid → customerinfo.customerid（已验证外键）。

policyinfo.productid → productinfo.productid（已验证外键）。

## productinfo

字段：productid (bigint), productname (text), producttype (text), premium (numeric), paymentfrequency (text), agelimit (integer), salesregion (text), productstatus (text)。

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

## 演示保单字段

policyinfo 每行一份保单，可用保单号去重。

## 演示保单与保费

这是合成演示库。policyinfo 每行一份保单，customerid 对应客户主表。按每个客户统计时从 customerinfo 左联接 policyinfo，使用 COUNT(policyinfo.policynumber)。premium_due 为保单应缴金额，premium_paid 为保单实缴金额。未特别指定时，总保费按应缴金额汇总，输出列明确写为总应缴保费。无保单客户的保单数和保费均计为 0。产品标价用 productinfo.premium。

## 演示理赔与员工

claiminfo.policynumber 对应保单，beneficiaryid 对应受益人，claimhandlerid 对应 employeeinfo.employeeid。employeeinfo.supervisorid 对应主管的 employeeid。连接理赔与保单后，一份保单可能出现多行，统计保单数或保费时先确保以保单为粒度。
