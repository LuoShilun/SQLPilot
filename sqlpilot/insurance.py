from .catalog import Knowledge, Relationship

TABLES = (
    "agentinfo", "beneficiaryinfo", "claiminfo", "customerinfo",
    "employeeinfo", "policyinfo", "productinfo",
)

RELINKED_CUSTOMER_CONSTRAINT = "relink_policy_customer_fk"
RELINKED_DATA_NOTE = "原始记录 · ID 关联为演示重建"

HIDDEN_COLUMNS = frozenset({
    "name", "idnumber", "address", "phonenumber", "emailaddress", "dateofbirth",
    "healthstatus", "medicalrecords", "accidentreport", "claimdescription",
    "claimhandler", "beneficiary", "certificatenumber", "salary", "supervisor",
})

RELATIONSHIPS = (
    Relationship("policyinfo", "customerid", "customerinfo", "customerid", False),
    Relationship("policyinfo", "productid", "productinfo", "productid", False),
    Relationship("policyinfo", "agentid", "agentinfo", "agentid", False),
    Relationship("claiminfo", "policynumber", "policyinfo", "policynumber", False),
    Relationship("claiminfo", "beneficiaryid", "beneficiaryinfo", "beneficiaryid", False),
)

KNOWLEDGE = (
    Knowledge("保险产品", "productinfo 每行一款保险产品。producttype 是产品类型，premium 是产品标价。"
              "按险种计算平均保费和产品数时，以产品为统计单位。", "保费 险种 产品 保险 报价 平均 标价 premium rate price product category", ("productinfo",)),
    Knowledge("理赔统计", "claiminfo 每行一笔理赔记录。claimamount 是理赔金额，claimtype 是理赔类型，"
              "claimstatus 是理赔状态。claimdate 为日期文本。", "赔付 理赔 索赔 审核 金额 claim payment payout amount", ("claiminfo",)),
    Knowledge("保单统计", "policyinfo 每行一份保单。可以按 policyinfo.customerid 汇总保险数据中的原始客户编号，"
              "并把列标为保单侧客户编号。该字段与 customerinfo.customerid 没有匹配。"
              "保单表有缴费状态、日期和方式，缺少保单应缴、实缴金额和缴费明细。"
              "productinfo.premium 是产品标价。policy start/end dates are text。",
              "保单 保单数 数量 购买 每个客户 总保费 保费金额 缴费 应缴 实缴 policy count per customer total premium",
              ("policyinfo",)),
    Knowledge("客户统计", "customerinfo 含客户类型、来源、状态、性别、婚姻状况与注册日期。"
              "可按这些维度进行汇总。", "客户 注册 渠道 来源 婚姻 性别 customer source gender registration", ("customerinfo",)),
    Knowledge("代理人", "agentinfo 含代理人执照签发与到期日期及佣金结构。", "代理人 执照 佣金 agent license commission", ("agentinfo",)),
    Knowledge("受益人", "beneficiaryinfo 可按国籍等维度汇总受益人数。", "受益人 国籍 beneficiary nationality", ("beneficiaryinfo",)),
    Knowledge("内部员工", "employeeinfo 含部门、职位、工作地点和员工状态。", "员工 部门 职位 地区 地点 employee department position", ("employeeinfo",)),
    Knowledge("联接口径", "当前保险样本核对中，保单→客户、产品、代理人，理赔→保单、受益人的编号均无匹配。"
              "去掉前缀后仍无匹配。需要真实映射才能统计有主表属性的跨表指标。",
              "联表 跨表 关联 联接 匹配 join linked per policy product claim", ("productinfo", "claiminfo", "policyinfo")),
)

DEMO_KNOWLEDGE = tuple(note for note in KNOWLEDGE if note.key not in {"保单统计", "联接口径"}) + (
    Knowledge("演示保单字段", "policyinfo 每行一份保单，可用保单号去重。",
              "保单 保单数 投保 保险费 保费 policy premium", ("policyinfo",)),
    Knowledge("演示保单与保费", "这是合成演示库。policyinfo 每行一份保单，customerid 对应客户主表。"
              "按每个客户统计时从 customerinfo 左联接 policyinfo，使用 COUNT(policyinfo.policynumber)。"
              "premium_due 为保单应缴金额，premium_paid 为保单实缴金额。未特别指定时，总保费按应缴金额汇总，"
              "输出列明确写为总应缴保费。无保单客户的保单数和保费均计为 0。产品标价用 productinfo.premium。",
              "每个客户购买的保单数 总保费 保费金额 应缴 实缴 policy premium per customer",
              ("policyinfo", "customerinfo")),
    Knowledge("演示理赔与员工", "claiminfo.policynumber 对应保单，beneficiaryid 对应受益人，"
              "claimhandlerid 对应 employeeinfo.employeeid。employeeinfo.supervisorid 对应主管的 employeeid。"
              "连接理赔与保单后，一份保单可能出现多行，统计保单数或保费时先确保以保单为粒度。",
              "理赔 审核人 受益人 主管 员工 理赔保单 claim employee supervisor", ("claiminfo", "employeeinfo")),
)

RELINKED_KNOWLEDGE = tuple(note for note in KNOWLEDGE if note.key not in {"保险产品", "保单统计", "联接口径"}) + (
    Knowledge("保险产品", "productinfo 每行一款保险产品。producttype 是产品类型，premium 是 paymentfrequency 指定的每期保费。"
              "按险种计算平均每期保费和产品数时，以产品为统计单位。",
              "保费 险种 产品 保险 报价 平均 premium payment frequency product category", ("productinfo",)),
    Knowledge("保单统计", "policyinfo 每行一份保单。用 policynumber 计数，按用户指定的客户、代理人或产品汇总。"
              "起止日文本含时间，计算缴费期时转换为 date。paymentdate 和 premiumpaymentstatus 可描述记录的缴费日期和状态。",
              "保单 保单数 缴费日期 缴费状态 policy count payment date status", ("policyinfo",)),
    Knowledge("保单保费计算口径", "保险源库中，productinfo.premium 是 paymentfrequency 指定周期的每期保费。"
              "有已验证的产品外键时按 policyinfo.productid = productinfo.productid 联接保单产品。"
              "问每份保单保费、代理人业绩总保费或客户总保费时，未指定实缴就按合同期应缴保费计算，输出列 total_contract_premium。"
              "每月、每季度、每年分别间隔 1、3、12 个日历月。首期在 policystartdate::date，"
              "从起日按期顺延，统计早于 policyenddate::date 的缴费日。结束日不另计一期，尾期不按天折算。"
              "先按每份保单用每期保费乘期数，再按 agentid、customerid 等汇总，不直接 SUM(premium)。"
              "查询每个代理人的保单数和总保费时，直接复用已检索到的「代理人业绩」SQL 案例，保留其分层 CTE。"
              "按客户统计时改用 customerid 与 customerinfo。未指定状态时纳入所有保单。"
              "无保单的代理人或客户的保单数和总保费均为 0。"
              "日期、金额或频率缺失时保留 NULL，可另报无法估算的保单数。"
              "单个 paymentdate 或已支付状态不代表每期均已到账。累计实缴需缴费明细，不能用合同期应缴代替。",
              "每份保单 总保费金额 保单数量 代理业绩 代理人 客户 应缴 实际保费 缴费周期 月 季 年 "
              "policy count total premium contract installments payment frequency by agent customer",
              ("policyinfo", "productinfo", "agentinfo", "customerinfo")),
    Knowledge("客户保单联查", "演示重建的客户外键为 policyinfo.customerid → customerinfo.customerid。"
              "查询每个客户的保单数时从 customerinfo 左联接 policyinfo，并计数 policyinfo.policynumber。"
              "当前关联用于演示，数据中的姓名和其他业务字段来自原课件。",
              "每个客户 客户保单 查询客户购买的保单数 customer policy count",
              ("customerinfo", "policyinfo")),
    Knowledge("保单和理赔的重建关联", "以 Schema 中已验证的外键为准。保单的客户、代理人和产品，以及理赔的保单和受益人，"
              "均使用演示重建的关联。按保单汇总前先控制理赔联接对保单粒度的影响。",
              "理赔 保单 受益人 代理人 产品 关联 claim policy beneficiary agent product",
              ("policyinfo", "claiminfo", "beneficiaryinfo", "agentinfo", "productinfo")),
)
