/* 机构档案 · 前端模块（M2.P1 列表 + M2.P2 子表详情）
 * 纯静态、无外部依赖；路由入口：window.ZGCLAB_ADMIN(route, params)
 * route = "list" → 机构列表；route = "<kt_id>" → 机构详情；route = "rsi" → 探索进度
 * 演示数据存于 localStorage，已核验表的本次草稿仅存于内存。
 */
(function () {
  "use strict";
  if (window.ZGCLAB_ADMIN) return;

  var STORAGE_KEY = "zgclab.admin.v1";
  var PAGE_SIZE = 20;
  var HISTORICAL_RSI_TAB_COUNT = 15;
  var WATERMARK_USER = "admin";
  var WATERMARK_IP = "127.0.0.1";

  // Verified standalone specialist deliveries: pilot, then A1/A2/B1/B2/DHS.
  var SPECIALIST_PILOT_IDS = new Set([1001210, 1001290, 1056630]);
  var SPECIALIST_FOLLOWUP_IDS = new Set([
    1000480, 1000490, 1000580, 1000760, 1001140, 1001150, 1001190,
    1001270, 1001350, 1055920, 1056514, 1056587, 2575920, 5775050
  ]);

  function f(key, label, type, opts) {
    var field = { key: key, label: label, type: type || "text" };
    if (opts) {
      for (var k in opts) {
        if (Object.prototype.hasOwnProperty.call(opts, k)) field[k] = opts[k];
      }
    }
    return field;
  }

  /* 每张表底部公共字段：来源链接 + 置信度 */
  var COMMON_FIELDS = {
    confidence: { key: "confidence", label: "置信度", type: "select", options: ["高", "中", "低"], width: 90, common: true },
    source_url: { key: "source_url", label: "来源链接", type: "url", width: 220, common: true },
    registry_source_urls: { key: "registry_source_urls", label: "登记与章程原件", type: "url", width: 205, common: true }
  };

  /* 子表按档案代码排序；columns 决定可见列与显示顺序。 */
  var TABS = [
    {
      code: "T01", label: "基本信息", globalName: "ZGCLAB_INST_T01", file: "T01_basic.js",
      fields: [
        f("kt_org_name", "机构中文名", "text", { required: true, width: 180 }),
        f("kt_org_name_en", "英文名", "text", { width: 220 }),
        f("kt_org_short_name", "简称", "text", { width: 120 }),
        f("kt_type", "类型", "text", { width: 100 }),
        f("kt_country", "国家", "text", { width: 90 }),
        f("kt_station", "驻地", "text", { width: 110 }),
        f("kt_establish_time", "成立时间", "text", { width: 120 }),
        f("registration_number", "法人登记编号", "text", { width: 120 }),
        f("registry_first_filing_day", "首次登记日", "date", { width: 120 }),
        f("charter_effective_day", "章程版本生效日", "date", { width: 132 }),
        f("kt_superior_dept", "上级机构", "text", { width: 180 }),
        f("kt_website", "官网", "url", { width: 200 }),
        f("kt_profile", "简介", "textarea", { width: 300, rows: 3 }),
        f("details_tags", "标签", "tags", { width: 180 })
      ],
      columns: ["kt_org_name", "kt_org_name_en", "kt_org_short_name", "kt_type", "kt_country", "kt_station",
        "kt_establish_time", "registration_number", "registry_first_filing_day", "charter_effective_day",
        "registry_source_urls", "kt_superior_dept", "kt_website", "kt_profile", "details_tags"]
    },
    {
      code: "T02", label: "职能风险", globalName: "ZGCLAB_INST_T02", file: "T02_function_risk.js",
      fields: [
        f("risk_point", "风险点", "text", { required: true, width: 180 }),
        f("risk_desc", "风险描述", "textarea", { width: 320, rows: 3 }),
        f("risk_level", "风险等级", "select", { required: true, options: ["未识别到风险", "低", "中", "高", "证据不足"], width: 124 }),
        f("discover_time", "发现时间", "date", { width: 120 })
      ],
      columns: ["risk_point", "risk_desc", "risk_level", "discover_time", "confidence"]
    },
    {
      code: "T03", label: "关联风险", globalName: "ZGCLAB_INST_T03", file: "T03_relation_risk.js",
      fields: [
        f("risk_point", "风险点", "text", { required: true, width: 180 }),
        f("org_name", "关联机构", "text", { width: 180 }),
        f("relationship", "关联关系", "text", { width: 160 }),
        f("risk_desc", "风险描述", "textarea", { width: 320, rows: 3 }),
        f("risk_level", "风险等级", "select", { required: true, options: ["未识别到风险", "低", "中", "高", "证据不足"], width: 124 }),
        f("discover_time", "发现时间", "date", { width: 120 })
      ],
      columns: ["risk_point", "org_name", "relationship", "risk_desc", "risk_level", "discover_time", "confidence"]
    },
    {
      code: "T04", label: "持有数据风险", globalName: "ZGCLAB_INST_T04", file: "T04_held_data_risk.js",
      fields: [
        f("risk_point", "风险点", "text", { required: true, width: 180 }),
        f("risk_desc", "风险描述", "textarea", { width: 320, rows: 3 }),
        f("risk_level", "风险等级", "select", { required: true, options: ["未识别到风险", "低", "中", "高", "证据不足"], width: 124 }),
        f("discover_time", "发现时间", "date", { width: 120 })
      ],
      columns: ["risk_point", "risk_desc", "risk_level", "discover_time", "confidence"]
    },
    {
      code: "T05", label: "涉华活动风险", globalName: "ZGCLAB_INST_T05", file: "T05_china_activity_risk.js",
      fields: [
        f("risk_point", "风险点", "text", { required: true, width: 180 }),
        f("risk_desc", "风险描述", "textarea", { width: 320, rows: 3 }),
        f("risk_level", "风险等级", "select", { required: true, options: ["未识别到风险", "低", "中", "高", "证据不足"], width: 124 }),
        f("discover_time", "发现时间", "date", { width: 120 })
      ],
      columns: ["risk_point", "risk_desc", "risk_level", "discover_time", "confidence"]
    },
    {
      code: "T06", label: "组织机构", globalName: "ZGCLAB_INST_T06", file: "T06_dept.js",
      fields: [
        f("dept_name", "部门名称", "text", { required: true, width: 180 }),
        f("dept_name_en", "部门英文名", "text", { width: 180 }),
        f("dept_manager", "部门负责人", "text", { width: 140 }),
        f("dept_function_zh", "部门职能（中文）", "textarea", { width: 300, rows: 3 }),
        f("dept_function", "部门职能（来源内容）", "textarea", { width: 300, rows: 3 }),
        f("tag", "标签", "tags", { width: 200 }),
        f("parent_unit_name", "上级单位", "text", { width: 190 }),
        f("dept_programs", "官网列示专业", "textarea", { width: 290, rows: 3 }),
        f("chart_as_of", "图载时点", "date", { width: 116 }),
        f("chart_period_label", "图载期间", "text", { width: 116 })
      ],
      columns: ["dept_name", "dept_name_en", "parent_unit_name", "dept_manager", "dept_function_zh", "dept_function", "dept_programs", "chart_as_of",
        "chart_period_label", "tag", "source_url"]
    },
    {
      code: "T07", label: "人员情况", globalName: "ZGCLAB_INST_T07", file: "T07_staff.js",
      fields: [
        f("person_name", "人员名称", "text", { required: true, width: 140 }),
        f("person_name_en", "英文姓名", "text", { width: 150 }),
        f("position", "职位", "text", { required: true, width: 160 }),
        f("current_org", "该职务所属机构", "text", { width: 176 }),
        f("staff_status", "任职时点与状态", "text", { width: 220, valueLabels: {current: "官网列为现任"} }),
        f("appointment_announced_day", "任命公告日", "date", { width: 120 }),
        f("appointment_effective_day", "任命生效日", "date", { width: 120 }),
        f("career_exp", "从业经历", "textarea", { width: 320, rows: 3 })
      ],
      columns: ["person_name", "person_name_en", "position", "current_org", "staff_status", "appointment_announced_day",
        "appointment_effective_day", "career_exp", "source_url"]
    },
    {
      code: "T08", label: "招聘情况", globalName: "ZGCLAB_INST_T08", file: "T08_recruit.js",
      fields: [
        f("job_position", "招聘岗位", "text", { required: true, width: 180 }),
        f("org_name", "招聘单位", "text", { width: 180 }),
        f("job_content", "工作内容", "textarea", { width: 280, rows: 3 }),
        f("job_requirement", "任职要求", "textarea", { width: 280, rows: 3 }),
        f("location", "地点", "text", { width: 120 }),
        f("publish_date", "发布时间", "date", { width: 120 }),
        f("application_deadline", "申请截止日", "date", { width: 120 }),
        f("accessed_date", "来源观察日", "date", { width: 120 })
      ],
      columns: ["job_position", "org_name", "job_content", "job_requirement", "location", "publish_date",
        "application_deadline", "accessed_date", "source_url"]
    },
    {
      code: "T09", label: "网络资产", globalName: "ZGCLAB_INST_T09", file: "T09_network_asset.js",
      fields: [
        f("asset_type", "资产类型", "text", { width: 120 }),
        f("asset_desc", "资产说明", "textarea", { width: 240, rows: 3 }),
        f("network_assets", "网络资产内容", "text", { width: 220 }),
        f("observed_date", "监测时间", "datetime", { width: 150 })
      ],
      columns: ["asset_type", "asset_desc", "network_assets", "source_url", "observed_date"]
    },
    {
      code: "T10", label: "股东情况", globalName: "ZGCLAB_INST_T10", file: "T10_shareholder.js", sourceLabel: "信息来源",
      fields: [
        f("shareholder_name", "股东名称", "text", { width: 180 }),
        f("institution_nature", "性质", "text", { width: 100 }),
        f("business_description", "业务描述", "textarea", { width: 260, rows: 3 }),
        f("investment_preference", "投资偏好", "textarea", { width: 220, rows: 3 }),
        f("other_summary", "其他摘要", "textarea", { width: 220, rows: 3 }),
        f("shareholding", "持股情况", "text", { width: 140 }),
        f("ownership_structure_as_of", "持股基准日", "date", { width: 130 }),
        f("investment_time", "投资时间", "text", { width: 120 }),
        f("tags", "标签", "tags", { width: 180 })
      ],
      columns: ["shareholder_name", "institution_nature", "business_description", "investment_preference", "other_summary", "shareholding", "ownership_structure_as_of", "investment_time", "tags", "source_url"]
    },
    {
      code: "T11", label: "资助来源", globalName: "ZGCLAB_INST_T11", file: "T11_funder.js", sourceLabel: "信息来源",
      fields: [
        f("funder_name", "资助名称", "text", { width: 180 }),
        f("institution_nature", "性质", "text", { width: 100 }),
        f("business_description", "业务描述", "textarea", { width: 260, rows: 3 }),
        f("activity_preference", "活动偏好领域", "text", { width: 200 }),
        f("other_summary", "其他摘要", "textarea", { width: 220, rows: 3 }),
        f("award_program", "资助项目", "text", { width: 210 }),
        f("award_year", "授予年份", "text", { width: 96 }),
        f("statement_fiscal_period_end", "申报期末", "date", { width: 120 }),
        f("assistance_purpose", "援助用途", "text", { width: 220 }),
        f("funding_time", "资助时间", "text", { width: 120 }),
        f("funder_amount", "资助金额", "text", { width: 120 }),
        f("tags", "标签", "tags", { width: 180 })
      ],
      columns: ["funder_name", "award_program", "award_year", "statement_fiscal_period_end", "assistance_purpose", "institution_nature", "business_description", "activity_preference", "other_summary", "funding_time", "funder_amount", "tags", "source_url"]
    },
    {
      code: "T12", label: "下属机构与控制关系", globalName: "ZGCLAB_INST_T12", file: "T12_controlled_entity.js",
      fields: [
        f("entity_name", "机构名称", "text", { width: 180 }),
        f("control_basis", "关系依据", "select", {
          width: 130,
          options: ["explicit_control", "direct_control", "indirect_control", "subsidiary", "ultimate_parent_undertaking", "direct_consolidation", "ultimate_consolidation", "historical_accounting_consolidation", "historical_direct_control_disclosure", "contractual_academic_campus", "partner_teaching_site"],
          valueLabels: {
            explicit_control: "明示控制",
            direct_control: "申报直接控制",
            indirect_control: "间接控制",
            subsidiary: "申报列明下属",
            ultimate_parent_undertaking: "财报披露最终母公司关系",
            direct_consolidation: "直接会计并表",
            ultimate_consolidation: "最终会计并表",
            historical_accounting_consolidation: "历史会计并表",
            historical_direct_control_disclosure: "历史直接控制（申报期）",
            contractual_academic_campus: "教学分校（合同安排）",
            partner_teaching_site: "校外教学点（合作办学）"
          }
        }),
        f("intermediate_controller", "中间控制者", "text", { width: 160 }),
        f("country", "所在国家或地区", "text", { width: 130 }),
        f("shareholding_ratio", "持股比例", "text", { width: 100 }),
        f("ownership_structure_as_of", "持股结构时点", "date", { width: 130 }),
        f("statement_fiscal_period_end", "申报期末", "date", { width: 120 }),
        f("financial_separation_day", "财务分离生效日", "date", { width: 140 }),
        f("consolidation_report_date", "并表快照日", "date", { width: 120 }),
        f("consolidation_source_url", "并表原件", "url", { width: 140 }),
        f("business_description", "业务描述", "textarea", { width: 260, rows: 3 }),
        f("investment_time", "投资时间", "text", { width: 120 })
      ],
      columns: ["entity_name", "control_basis", "intermediate_controller", "country", "shareholding_ratio", "ownership_structure_as_of",
        "statement_fiscal_period_end", "financial_separation_day", "consolidation_report_date", "consolidation_source_url", "business_description", "investment_time", "confidence", "source_url"]
    },
    {
      code: "T13", label: "客体管理基金", globalName: "ZGCLAB_INST_T13", file: "T13_fund.js", sourceLabel: "信息来源",
      fields: [
        f("fund_name", "基金名称", "text", { width: 180 }),
        f("funding_source", "资金来源", "text", { width: 160 }),
        f("fund_management_body", "基金管理机构", "text", { width: 205 }),
        f("investment_approver", "投资审批方", "text", { width: 160 }),
        f("investment_preference", "投资倾向", "textarea", { width: 220, rows: 3 }),
        f("portfolio_organizations", "投资过的机构", "textarea", { width: 220, rows: 3 }),
        f("fund_announced_date", "基金公告日", "date", { width: 120 }),
        f("endowment_reporting_period_end", "捐赠基金报告期末", "date", { width: 155 })
      ],
      columns: ["fund_name", "funding_source", "fund_management_body", "investment_approver", "investment_preference", "portfolio_organizations",
        "fund_announced_date", "endowment_reporting_period_end", "source_url", "confidence"]
    },
    {
      code: "T14", label: "项目合作", globalName: "ZGCLAB_INST_T14", file: "T14_cooperation.js",
      fields: [
        f("party_a", "甲方", "text", { width: 160 }),
        f("party_b", "乙方", "text", { width: 160 }),
        f("cooperation_status", "合作情况", "textarea", { width: 240, rows: 3 }),
        f("tags", "标签", "tags", { width: 160 }),
        f("time_period", "合作周期", "text", { width: 140 })
      ],
      columns: ["party_a", "party_b", "cooperation_status", "tags", "time_period", "confidence", "source_url"]
    },
    {
      code: "T15", label: "会议活动", globalName: "ZGCLAB_INST_T15", file: "T15_conference.js",
      fields: [
        f("conference_name", "会议名称", "text", { required: true, width: 200 }),
        f("conference_type", "会议类型", "text", { width: 120 }),
        f("organization_roles", "机构角色", "text", { width: 120 }),
        f("topic", "会议主题", "textarea", { width: 220, rows: 3 }),
        f("start_date", "开始日期", "date", { width: 120 }),
        f("end_date", "结束日期", "date", { width: 120 }),
        f("location", "举办地点", "text", { width: 140 }),
        f("organizers", "主办方", "text", { width: 180 }),
        f("participant_organizations", "参会机构", "text", { width: 180 }),
        f("participants", "参会人员", "text", { width: 180 })
      ],
      columns: ["conference_name", "conference_type", "organization_roles", "topic", "start_date", "end_date", "location", "organizers", "participant_organizations", "participants", "source_url"]
    },
    {
      code: "T16", label: "机构动态与沿革", globalName: "ZGCLAB_INST_T16", file: "T16_registration_event.js",
      fields: [
        f("entity", "机构主体", "text", { required: true, width: 200 }),
        f("event_type", "事项类型", "text", { width: 145 }),
        f("event_title", "动态标题", "textarea", { width: 340, rows: 3 }),
        f("jurisdiction", "登记辖区", "text", { width: 130 }),
        f("event_date", "事项日期", "date", { width: 120 }),
        f("announcement_date", "公告或报道日期", "date", { width: 145 }),
        f("effective_date", "生效日", "date", { width: 120 }),
        f("registration_number", "登记编号", "text", { width: 155 }),
        f("source_channel", "原始资料类型", "text", { width: 135 })
      ],
      columns: ["entity", "event_type", "event_title", "event_date", "announcement_date", "effective_date",
        "jurisdiction", "registration_number", "source_channel", "source_url"]
    },
    {
      code: "T17", label: "财务与机构规模", globalName: "ZGCLAB_INST_T17", file: "T17_financial_metric.js",
      fields: [
        f("metric", "指标", "text", { required: true, width: 180 }),
        f("value", "指标值", "text", { width: 135 }),
        f("unit", "单位", "text", { width: 100 }),
        f("period_end", "报告期末", "date", { width: 120 }),
        f("period_kind", "报告期间口径", "text", { width: 145, valueLabels: {instant: "期末余额", duration: "期间累计"} }),
        f("announcement_date", "披露日期", "date", { width: 145 }),
        f("filing_type", "申报类型", "text", { width: 150 }),
        f("source_channel", "原始资料类型", "text", { width: 135 }),
        f("notice_day", "公告日", "date", { width: 120 }),
        f("reported_effective_day", "公告所列生效日", "date", { width: 150 }),
        f("notice_area", "公告地区", "text", { width: 145 }),
        f("notice_type", "公告所列变动类型", "text", { width: 175 })
      ],
      columns: ["metric", "value", "unit", "period_end", "period_kind", "filing_type", "announcement_date", "notice_day", "reported_effective_day", "notice_area", "notice_type", "source_channel", "source_url"]
    },
    {
      code: "T18", label: "资助与合同明细", globalName: "ZGCLAB_INST_T18", file: "T18_funding_transaction.js",
      fields: [
        f("transaction_kind", "明细类型", "text", { required: true, width: 125 }),
        f("program", "资助或合同项目", "text", { width: 205 }),
        f("counterparty", "往来方", "text", { width: 170 }),
        f("amount", "金额", "text", { width: 130 }),
        f("currency", "币种", "text", { width: 85 }),
        f("source_channel", "原始资料类型", "text", { width: 135 }),
        f("period", "期间", "text", { width: 130 }),
        f("announcement_date", "披露日期", "date", { width: 120 })
      ],
      columns: ["transaction_kind", "program", "counterparty", "amount", "currency", "period", "announcement_date", "source_channel", "source_url"]
    },
    {
      code: "T19", label: "研究成果", globalName: "ZGCLAB_INST_T19", file: "T19_research_output.js",
      fields: [
        f("title", "成果名称", "text", { required: true, width: 240 }),
        f("output_type", "成果类型", "text", { width: 130 }),
        f("published_date", "发布日期", "date", { width: 120 }),
        f("publication_period", "发表期间（原件）", "text", { width: 156 }),
        f("authors", "作者", "text", { width: 185 }),
        f("source_channel", "原始资料类型", "text", { width: 135 }),
        f("summary", "摘要", "textarea", { width: 275, rows: 3 })
      ],
      columns: ["title", "output_type", "published_date", "publication_period", "authors", "summary", "source_channel", "source_url"]
    },
    {
      code: "T20", label: "会议议程", globalName: "ZGCLAB_INST_T20", file: "T20_event_session.js",
      fields: [
        f("event_name", "会议名称", "text", { required: true, width: 175 }),
        f("session_name", "议程名称", "text", { required: true, width: 205 }),
        f("session_date", "议程日期", "date", { width: 120 }),
        f("start_time", "开始时间", "text", { width: 115 }),
        f("end_time", "结束时间", "text", { width: 115 }),
        f("time_basis", "时间口径", "text", { width: 150 }),
        f("source_channel", "原始资料类型", "text", { width: 145 })
      ],
      columns: ["event_name", "session_name", "session_date", "start_time", "end_time", "time_basis", "source_channel", "source_url"]
    }
  ];

  var TAB_BY_CODE = {};
  TABS.forEach(function (def) { TAB_BY_CODE[def.code] = def; });

  /* ---------- 模块状态 ---------- */
  var store = { version: 1, tables: {}, tasks: [] };
  var memoryStore = null;
  var verifiedDrafts = Object.create(null);
  var storageAvailable = true;
  var indexPromise = null;
  var tabPromises = Object.create(null);
  var currentSignal = null;
  var renderToken = 0;
  var currentView = "list";
  var currentKtId = null;
  var activeTab = "T01";
  var tabPages = {};
  var listQuery = "";
  var listPage = 1;
  var activeModalClose = null;
  var activeArchiveHelp = null;
  var wmTimer = null;
  var toastTimer = null;
  var idCounter = 0;

  store = loadStore();

  /* ---------- 基础工具 ---------- */
  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function pad2(n) { return n < 10 ? "0" + n : String(n); }

  function formatNow() {
    var d = new Date();
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()) + " " +
      pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds());
  }

  function newId() {
    idCounter += 1;
    return "L" + Date.now().toString(36) + idCounter.toString(36) + Math.random().toString(36).slice(2, 5);
  }

  function ktIdValue() {
    var n = Number(currentKtId);
    return isNaN(n) ? currentKtId : n;
  }

  function displayValue(value) {
    if (value == null) return "";
    if (Array.isArray(value)) value = value.join("；");
    var text = String(value);
    if (!text.trim()) return "";
    return text.replace(/T(?=\d{2}:\d{2})/, " ");
  }

  /* 时间戳统一格式：列表显示到分钟，详情显示到秒 */
  function formatStamp(value, withSeconds) {
    if (value == null) return "";
    var text = String(value).trim();
    if (!text) return "";
    var m = text.match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?/);
    if (!m) return text;
    return m[1] + "-" + m[2] + "-" + m[3] + " " + m[4] + ":" + m[5] +
      (withSeconds && m[6] ? ":" + m[6] : "");
  }

  function joinArray(value) {
    if (Array.isArray(value)) return value.join("；");
    return value == null ? "" : String(value);
  }

  function fieldValueLabel(value, field) {
    var labels = field && field.valueLabels;
    return labels && Object.prototype.hasOwnProperty.call(labels, value) ? labels[value] : value;
  }

  function cellHtml(value, field) {
    var text = displayValue(fieldValueLabel(value, field));
    if (!text) return '<span class="zga-cell zga-muted" title="—">—</span>';
    if (field && field.type === "url") {
      var links = (Array.isArray(value) ? value : [value]).map(function (item) {
        var raw = String(item || "").trim();
        var href = validLink(raw);
        return href ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + esc(raw) + '</a>' : esc(raw);
      });
      return '<span class="zga-cell" title="' + esc(text) + '">' + links.join("；") + '</span>';
    }
    return '<span class="zga-cell" title="' + esc(text) + '">' + esc(text) + '</span>';
  }

  function archiveImage(image, name, kind) {
    var initials = String(name || "").trim();
    initials = /[\u3400-\u9fff]/.test(initials) ? initials.slice(0, 2) :
      initials.split(/\s+/).slice(0, 2).map(function (word) { return word[0] || ""; }).join("").toUpperCase();
    var content = '<span aria-hidden="true">' + esc(initials || (kind === "person" ? "人" : "机构")) + '</span>';
    var embedded = typeof image === "string" && /^data:image\/webp;base64,[A-Za-z0-9+/]+=*$/.test(image);
    if (embedded) {
      content += '<img src="' + esc(image) + '" width="48" height="48" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">';
    }
    var description = kind === "person" ? "人员照片" : "机构图片";
    return '<span class="zga-archive-avatar zga-archive-avatar-' + kind + '" role="img" aria-label="' +
      esc(description + (embedded ? "" : "占位")) + '">' + content + '</span>';
  }

  function institutionImage(id, name) {
    return archiveImage((window.ZGCLAB_ARCHIVE_LOGOS || {})[String(id)], name, "institution");
  }

  function specialistNameHtml(ktId, name) {
    var id = Number(ktId);
    var isPilot = SPECIALIST_PILOT_IDS.has(id);
    if (!name || (!isPilot && !SPECIALIST_FOLLOWUP_IDS.has(id))) return "";
    return '<span class="zga-specialist-identity">' +
      '<strong class="zga-specialist-name">' + esc(name) + '</strong>' +
      '<span class="zga-specialist-badge' + (isPilot ? " is-pilot" : "") + '">' +
      (isPilot ? "首批专项" : "专项复核") + '</span></span>';
  }

  function coverageText(inst, snapshot, tabs) {
    var institution = (snapshot.institutions || {})[String(inst.kt_id)];
    var count = inst.coverage;
    if (institution) {
      count = tabs.filter(function (tab) {
        var cell = institution[tab.code];
        return cell && cell.shown > 0;
      }).length;
    } else if (Array.isArray(count)) {
      count = count.length;
    } else if (count && typeof count === "object") {
      count = tabs.filter(function (tab) { return count[tab.code]; }).length;
    }
    return Number.isSafeInteger(count) ? count + "/" + tabs.length : "—";
  }

  function paginate(items, page) {
    var total = items.length;
    var pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    var p = parseInt(page, 10);
    if (isNaN(p) || p < 1) p = 1;
    if (p > pages) p = pages;
    return {
      items: items.slice((p - 1) * PAGE_SIZE, p * PAGE_SIZE),
      page: p,
      pages: pages,
      total: total
    };
  }

  function pageItems(page, pages) {
    if (pages <= 7) {
      var all = [];
      for (var i = 1; i <= pages; i++) all.push(i);
      return all;
    }
    var nums = [1, pages];
    for (var p = Math.max(2, page - 1); p <= Math.min(pages - 1, page + 1); p++) nums.push(p);
    nums = nums.filter(function (n, i) { return nums.indexOf(n) === i; }).sort(function (a, b) { return a - b; });
    var out = [];
    nums.forEach(function (n, i) {
      if (i > 0 && n - nums[i - 1] > 1) out.push("...");
      out.push(n);
    });
    return out;
  }

  function pagerButtons(page, pages, target) {
    var out = [];
    out.push('<button type="button" class="zga-page-btn" data-act="page" data-target="' + target + '" data-page="' + (page - 1) + '"' + (page <= 1 ? " disabled" : "") + '>上一页</button>');
    pageItems(page, pages).forEach(function (p) {
      if (p === "...") {
        out.push('<span class="zga-page-ellipsis">…</span>');
      } else {
        out.push('<button type="button" class="zga-page-btn' + (p === page ? " is-active" : "") + '" data-act="page" data-target="' + target + '" data-page="' + p + '">' + p + '</button>');
      }
    });
    out.push('<button type="button" class="zga-page-btn" data-act="page" data-target="' + target + '" data-page="' + (page + 1) + '"' + (page >= pages ? " disabled" : "") + '>下一页</button>');
    return out.join("");
  }

  function buildPager(pageData, target) {
    return '<div class="zga-pager">' +
      '<span class="zga-pager-total">共 ' + pageData.total + ' 条</span>' +
      '<div class="zga-pager-controls">' + pagerButtons(pageData.page, pageData.pages, target) + '</div>' +
      '<span class="zga-page-size">' + PAGE_SIZE + ' 条/页</span>' +
      '</div>';
  }

  /* ---------- localStorage ---------- */
  function loadStore() {
    var fallback = { version: 1, tables: {}, tasks: [] };
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return fallback;
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || parsed.version !== 1) return fallback;
      return {
        version: 1,
        tables: parsed.tables && typeof parsed.tables === "object" ? parsed.tables : {},
        tasks: Array.isArray(parsed.tasks) ? parsed.tasks : []
      };
    } catch (e) {
      storageAvailable = false;
      if (!memoryStore) memoryStore = fallback;
      return memoryStore;
    }
  }

  function saveStore() {
    var payload;
    try {
      payload = JSON.stringify(store);
    } catch (e) {
      return false;
    }
    try {
      window.localStorage.setItem(STORAGE_KEY, payload);
      storageAvailable = true;
      return true;
    } catch (e) {
      try { memoryStore = JSON.parse(payload); } catch (ignore) { memoryStore = store; }
      storageAvailable = false;
      return false;
    }
  }

  function storageToast(message) {
    if (!storageAvailable) return message + "（本地存储不可用，仅本次会话有效）";
    return message + "（演示数据，已写入本地）";
  }

  /* ---------- 数据读取 ---------- */
  function allInstitutions() {
    return Array.isArray(window.ZGCLAB_INSTITUTIONS) ? window.ZGCLAB_INSTITUTIONS.slice() : [];
  }

  function getInstitution(ktId) {
    var key = String(ktId);
    var list = allInstitutions();
    for (var i = 0; i < list.length; i++) {
      if (list[i] && String(list[i].kt_id) === key) return list[i];
    }
    return null;
  }

  function archiveVerification() {
    return window.ZGCLAB_ARCHIVE_VERIFIED || {};
  }

  function snapshotTabs(snapshot) {
    var index = snapshot.institutions || {};
    var declared = Array.isArray(snapshot.table_codes) ? snapshot.table_codes : [];
    var discovered = new Set(declared);
    Object.keys(index).forEach(function (id) {
      Object.keys(index[id] || {}).forEach(function (code) { discovered.add(code); });
    });
    return TABS.filter(function (def, i) { return i < HISTORICAL_RSI_TAB_COUNT || discovered.has(def.code); });
  }

  function tabAvailable(def) {
    return Array.isArray(window[def.globalName]) || snapshotTabs(archiveVerification()).includes(def);
  }

  function verifiedCell(ktId, code) {
    var institution = (archiveVerification().institutions || {})[String(ktId)];
    return institution && institution[code];
  }

  function getRows(ktId, code) {
    var def = TAB_BY_CODE[code];
    if (!def) return [];
    var key = String(ktId);
    var tables = verifiedCell(ktId, code) ? verifiedDrafts : store.tables;
    if (tables[key] && Array.isArray(tables[key][code])) {
      return tables[key][code];
    }
    var source = window[def.globalName];
    if (!Array.isArray(source)) return [];
    return source.filter(function (row) {
      return row && String(row.kt_id) === key;
    }).map(function (row) {
      return Object.assign({}, row);
    });
  }

  function rowsWithKeys(rows) {
    return rows.map(function (row, i) {
      var key = row && row.id != null ? String(row.id) : "i" + i;
      return { row: row || {}, key: key };
    });
  }

  function findRowIndex(code, key) {
    var rows = getRows(currentKtId, code);
    var entries = rowsWithKeys(rows);
    for (var i = 0; i < entries.length; i++) {
      if (entries[i].key === String(key)) return i;
    }
    return -1;
  }

  function findEntry(code, key) {
    var rows = getRows(currentKtId, code);
    var entries = rowsWithKeys(rows);
    for (var i = 0; i < entries.length; i++) {
      if (entries[i].key === String(key)) return entries[i];
    }
    return null;
  }

  function persistRows(ktId, code, rows) {
    rows.forEach(function (row) {
      if (!row || typeof row !== "object") return;
      if (row.id == null || row.id === "") row.id = newId();
      if (row.__rid) delete row.__rid;
    });
    var key = String(ktId);
    var verified = verifiedCell(ktId, code);
    var tables = verified ? verifiedDrafts : store.tables;
    if (!tables[key]) tables[key] = {};
    tables[key][code] = rows;
    if (!verified) saveStore();
  }

  function filteredInstitutions() {
    var q = listQuery.trim().toLowerCase();
    var list = allInstitutions();
    if (!q) return list;
    return list.filter(function (inst) {
      return String(inst.name || "").toLowerCase().indexOf(q) !== -1 ||
        String(inst.name_en || "").toLowerCase().indexOf(q) !== -1 ||
        String(inst.kt_id || "").indexOf(q) !== -1;
    });
  }

  /* ---------- 按需加载 data/institutions/*.js ---------- */
  function loadScript(src) {
    if (window.ZGCLAB_LOADER) return window.ZGCLAB_LOADER(src);
    return new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.src = src;
      s.async = false;
      s.onload = function () { resolve(); };
      s.onerror = function () { reject(new Error("资源加载失败：" + src)); };
      document.head.appendChild(s);
    });
  }

  function ensureIndex() {
    if (Array.isArray(window.ZGCLAB_INSTITUTIONS)) return Promise.resolve();
    if (!indexPromise) {
      indexPromise = loadScript("data/institutions/index.js").then(function () {
        if (!Array.isArray(window.ZGCLAB_INSTITUTIONS)) {
          throw new Error("机构列表数据加载失败：data/institutions/index.js");
        }
      }).catch(function (error) {
        indexPromise = null;
        throw error;
      });
    }
    return indexPromise;
  }

  function ensureTab(def) {
    if (Array.isArray(window[def.globalName])) return Promise.resolve();
    if (!tabPromises[def.code]) {
      tabPromises[def.code] = loadScript("data/institutions/" + def.file).then(function () {
        if (!Array.isArray(window[def.globalName])) throw new Error("子表数据无效");
      }).finally(function () { delete tabPromises[def.code]; });
    }
    return tabPromises[def.code];
  }

  function currentRender(token, signal) {
    return token === renderToken && !(signal && signal.aborted) && document.body.dataset.route === "admin";
  }

  function renderDetailTab(opts) {
    var token = ++renderToken;
    var def = TAB_BY_CODE[activeTab];
    if (!getInstitution(currentKtId) || !tabAvailable(def) || Array.isArray(window[def.globalName])) {
      renderCurrent(opts);
      return;
    }
    var signal = currentSignal;
    renderCurrent(Object.assign({}, opts, { tabStatus: "loading" }));
    ensureTab(def).then(function () {
      if (currentRender(token, signal)) renderCurrent(opts);
    }).catch(function () {
      if (currentRender(token, signal)) {
        renderCurrent(Object.assign({}, opts, { tabStatus: "failed" }));
      }
    });
  }

  /* ---------- 水印 ---------- */
  function watermarkText() {
    return "演示水印 · 账号名称: " + WATERMARK_USER + "  当前IP地址: " + WATERMARK_IP + "  当前时间: " + formatNow();
  }

  function watermarkHtml() {
    var text = watermarkText();
    var spans = [];
    for (var i = 0; i < 60; i++) {
      spans.push('<span class="zga-wm-text">' + esc(text) + '</span>');
    }
    return '<div class="zga-watermark" aria-hidden="true"><div class="zga-wm-inner">' + spans.join("") + '</div></div>';
  }

  function startWatermark(root) {
    if (wmTimer) {
      clearInterval(wmTimer);
      wmTimer = null;
    }
    wmTimer = setInterval(function () {
      if (!root || !root.isConnected) {
        clearInterval(wmTimer);
        wmTimer = null;
        return;
      }
      var text = watermarkText();
      var nodes = root.querySelectorAll(".zga-wm-text");
      for (var i = 0; i < nodes.length; i++) nodes[i].textContent = text;
    }, 30000);
  }

  /* ---------- 视图容器 ---------- */
  function mount(inner) {
    closeArchiveFieldHelp();
    var view = document.getElementById("view");
    if (!view) return null;
    var app = document.createElement("div");
    app.className = "admin-app";
    app.innerHTML = inner + watermarkHtml() +
      '<div id="zga-modal-host" class="zga-modal-host" hidden></div>' +
      '<div class="zga-toast-host"></div>';
    view.innerHTML = "";
    view.appendChild(app);
    bindApp(app);
    updateCellPreviews(app);
    startWatermark(app);
    return app;
  }

  function showToast(message) {
    var host = document.querySelector(".admin-app .zga-toast-host");
    if (!host) return;
    host.innerHTML = '<div class="zga-toast">' + esc(message) + '</div>';
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      if (host && host.isConnected) host.innerHTML = "";
    }, 2800);
  }

  /* ---------- 列表页 ---------- */
  function buildListResults() {
    var all = filteredInstitutions();
    var pageData = paginate(all, listPage);
    listPage = pageData.page;
    var widths = [56, 110, 280, 110, 90, 110, 100];
    var heads = ["序号", "机构编号", "机构名称", "类型", "国家", "子表覆盖", "操作"];
    var snapshot = archiveVerification();
    var tabs = snapshotTabs(snapshot);
    var minWidth = widths.reduce(function (a, b) { return a + b; }, 0);
    var cols = widths.map(function (w) { return '<col style="width:' + w + 'px">'; }).join("");
    var body = "";
    if (!all.length) {
      body = '<tr><td colspan="' + heads.length + '" class="zga-empty">' + (listQuery.trim() ? "未找到匹配的机构" : "暂无机构数据") + '</td></tr>';
    } else {
      pageData.items.forEach(function (inst, idx) {
        var seq = (pageData.page - 1) * PAGE_SIZE + idx + 1;
        var kt = inst.kt_id != null ? inst.kt_id : "";
        var name = inst.name != null ? inst.name : "";
        var link = "#/admin/" + encodeURIComponent(String(kt));
        body += '<tr>' +
          '<td class="zga-seq">' + seq + '</td>' +
          '<td>' + cellHtml(kt) + '</td>' +
          '<td><div class="zga-archive-identity">' + institutionImage(kt, name) +
          '<span>' + (specialistNameHtml(kt, name) || cellHtml(name)) + '</span></div></td>' +
          '<td>' + cellHtml(inst.type) + '</td>' +
          '<td>' + cellHtml(inst.country) + '</td>' +
          '<td>' + cellHtml(coverageText(inst, snapshot, tabs)) + '</td>' +
          '<td class="zga-ops"><a class="zga-link-btn" href="' + esc(link) + '">查看</a></td>' +
          '</tr>';
      });
    }
    return '<div class="zga-table-wrap"><table class="zga-table zga-table-list" style="min-width:' + minWidth + 'px">' +
      '<colgroup>' + cols + '</colgroup>' +
      '<thead><tr>' + heads.map(function (h) { return '<th>' + h + '</th>'; }).join("") + '</tr></thead>' +
      '<tbody>' + body + '</tbody></table></div>' + buildPager(pageData, "list");
  }

  function buildListHtml() {
    var total = allInstitutions().length;
    return '<div class="zga-page">' +
      '<div class="zga-page-head"><div><h1>机构档案</h1><p>' + total + ' 家重点机构 · ' + snapshotTabs(archiveVerification()).length + ' 类子表 · 静态演示数据</p></div>' +
      '<a class="zga-btn zga-btn-sm" href="#/admin/rsi">探索进度</a></div>' +
      '<section class="zga-card">' +
        '<div class="zga-list-toolbar">' +
          '<form class="zga-search" data-form="search" role="search">' +
            '<input id="zga-search-input" name="q" type="search" autocomplete="off" placeholder="按机构名称或机构编号筛选" value="' + esc(listQuery) + '">' +
            '<button type="submit" class="zga-btn zga-btn-primary zga-btn-sm">查询</button>' +
            '<button type="button" class="zga-btn zga-btn-sm" data-act="reset-search">重置</button>' +
          '</form>' +
          '<div class="zga-list-meta">共 <b>' + total + '</b> 家机构 · 子表覆盖按已有记录的栏目计</div>' +
        '</div>' +
        '<div id="zga-list-results">' + buildListResults() + '</div>' +
      '</section>' +
      '</div>';
  }

  function renderListView() {
    updateShellCrumb();
    mount(buildListHtml());
  }

  function refreshListResults(root) {
    var box = root.querySelector("#zga-list-results");
    if (box) box.innerHTML = buildListResults();
  }

  /* ---------- 详情页 ---------- */
  var ARCHIVE_ZH_PREFIX = "archive_zh:";
  var ARCHIVE_NAME_PAIRS = {
    T01: ["kt_org_name", "kt_org_name_en", "中文机构名称"],
    T06: ["dept_name", "dept_name_en", "中文部门名称"],
    T07: ["person_name", "person_name_en", "中文姓名"]
  };
  var ARCHIVE_EXISTING_ZH = {dept_function: "dept_function_zh", summary: "summary_zh"};
  var ARCHIVE_HAN = /[\u3400-\u9fff]/;

  function archiveTranslation(row, field) {
    var translated = row[ARCHIVE_EXISTING_ZH[field]] || (row.archive_zh || {})[field];
    return typeof translated === "string" && translated !== row[field] && ARCHIVE_HAN.test(translated) ? translated : "";
  }

  function archiveNeedsChinese(value) {
    var text = displayValue(value);
    return /[A-Za-z]{2,}/.test(text) &&
      (!ARCHIVE_HAN.test(text) || /(?:[A-Za-z]{2,}[ -]+){3}[A-Za-z]{2,}/.test(text));
  }

  function archiveChineseValue(def, row, key) {
    var original = fieldValueLabel(row[key], resolveField(def, key));
    if (archiveNeedsChinese(original)) {
      var translation = archiveTranslation(row, key);
      if (translation) return translation;
    }
    return ARCHIVE_HAN.test(displayValue(original)) ? original : "";
  }

  function nameVariants(def, row, key) {
    var pair = ARCHIVE_NAME_PAIRS[def.code];
    if (!pair || (key !== pair[0] && key !== pair[1])) return null;
    var original = String(row[pair[0]] || "");
    var english = String(row[pair[1]] || "");
    var chinese = "";
    var split = original.match(/^(.+?)\s*[（(]([^()（）]+)[）)]$/);
    if (split && ARCHIVE_HAN.test(split[1]) !== ARCHIVE_HAN.test(split[2])) {
      chinese = ARCHIVE_HAN.test(split[1]) ? split[1] : split[2];
      if (!english || ARCHIVE_HAN.test(english)) english = ARCHIVE_HAN.test(split[1]) ? split[2] : split[1];
    } else if (ARCHIVE_HAN.test(original)) {
      chinese = original;
    }
    if (!english || ARCHIVE_HAN.test(english)) english = /[A-Za-z]/.test(original) && !ARCHIVE_HAN.test(original) ? original : "";
    return key === pair[1] ? english : chinese || archiveTranslation(row, pair[0]);
  }

  function archiveBilingualColumns(def, rows, columns) {
    var pair = ARCHIVE_NAME_PAIRS[def.code];
    if (pair && columns.indexOf(pair[0]) >= 0 && columns.indexOf(pair[1]) < 0) {
      columns = columns.flatMap(function (field) { return field === pair[0] ? [field, pair[1]] : [field]; });
    }
    var existing = new Set(columns.map(function (field) { return ARCHIVE_EXISTING_ZH[field]; }).filter(Boolean));
    return columns.filter(function (field) { return !existing.has(field); }).flatMap(function (field) {
      if (pair && pair.includes(field)) return [field];
      var source = resolveField(def, field);
      var hasTranslation = rows.some(function (row) {
        return archiveNeedsChinese(fieldValueLabel(row[field], source)) && archiveTranslation(row, field);
      });
      if (!hasTranslation) return [field];
      return [field, ARCHIVE_EXISTING_ZH[field] || ARCHIVE_ZH_PREFIX + field];
    });
  }

  function fieldHelp(def, key) {
    var field = resolveField(def, key);
    if (key === "risk_point" && /^T0[2-5]$/.test(def.code)) return {
      summary: "依据公开材料整理事项。标注 LLM 的内容为模型辅助归纳。"
    };
    if (key === "risk_level") return {summary: "有明确涉华联系和影响依据时评估对华风险。标注 LLM 的等级由模型辅助判断。",
      options: ["未识别到风险 · 材料能够说明事项，且所述范围未见具体风险",
        "低 · 有具体但较有限的影响", "中 · 有实质影响，范围有限", "高 · 有明确重大不利后果或重大法律约束",
        "证据不足 · 材料尚不足以作出判断", "尚未评估 · 还没有生成判断"]};
    if (key === "confidence") return {summary: "衡量公开材料对对华风险判断的支持程度。标注 LLM 的置信度由模型辅助判断。",
      options: ["高 · 有范围和结论明确的官方文件或正式披露", "中 · 来源可追溯，范围或状态还有不确定处",
        "低 · 材料支持有限", "证据不足 · 无法可靠判断", "尚未评估 · 还没有生成判断"]};
    if (field.type === "tags") {
      var tagRules = ((window.ZGCLAB_ARCHIVE_TAG_RULES || {})[def.code] || {})[key];
      if (tagRules) return {
        summary: "系统根据这条档案的类型、名称或公开描述归类。标签按表中规则顺序选择，每条最多三项，机构类型只选一项。原有标签继续显示。",
        options: tagRules.map(function (option) { return option.label + " · " + option.rule; })
      };
      return {summary: "可填多个标签，用分号或顿号分隔。下面列出该栏目已录入的全部标签。", tags: true};
    }
    if (key.startsWith(ARCHIVE_ZH_PREFIX) || Object.values(ARCHIVE_EXISTING_ZH).includes(key) ||
        (ARCHIVE_NAME_PAIRS[def.code] || [])[0] === key) {
      return {summary: key === "person_name" ? "已有中文姓名沿用来源写法。根据英文原名生成的近似译名标为音译。" :
        "中文列来自同一条记录。已有中文沿用原文，英文内容显示译文，来源链接在原字段或记录中。"};
    }
    if (field.type === "select" && field.options && field.options.length) {
      return {summary: "该字段可选的值。", options: field.options.map(function (value) { return fieldValueLabel(value, field); })};
    }
    return null;
  }

  function archiveFieldTitle(def, key) {
    var field = resolveField(def, key);
    var label = '<span>' + esc(field.label) + '</span>';
    if (!fieldHelp(def, key)) return label;
    return '<span class="zga-field-title">' + label +
      '<button type="button" class="zga-field-help" data-act="field-help" data-code="' + esc(def.code) +
      '" data-help-key="' + esc(key) + '" aria-expanded="false" aria-label="' + esc(field.label + " · 字段说明") +
      '">?</button></span>';
  }

  function closeArchiveFieldHelp() {
    if (!activeArchiveHelp) return;
    activeArchiveHelp.events.abort();
    activeArchiveHelp.trigger.setAttribute("aria-expanded", "false");
    activeArchiveHelp.trigger.removeAttribute("aria-controls");
    activeArchiveHelp.box.remove();
    activeArchiveHelp = null;
  }

  function openArchiveFieldHelp(def, key, trigger) {
    var sameTrigger = activeArchiveHelp && activeArchiveHelp.trigger === trigger;
    closeArchiveFieldHelp();
    if (sameTrigger) return;
    var help = def && fieldHelp(def, key);
    if (!help) return;
    var options = help.options || [];
    if (help.tags) {
      var values = new Set();
      var published = window[def.globalName] || [];
      published.concat(getRows(currentKtId, def.code)).forEach(function (row) {
        var raw = row[key];
        if (Array.isArray(raw)) raw.forEach(function (value) { if (String(value).trim()) values.add(String(value).trim()); });
        else if (typeof raw === "string") normalizeFieldValue({type: "tags"}, raw).forEach(function (value) { values.add(value); });
      });
      options = Array.from(values).sort(function (a, b) { return a.localeCompare(b, "zh-CN"); });
    }
    var title = resolveField(def, key).label + " · 说明";
    var box = document.createElement("div");
    box.id = "zga-field-help-popover";
    box.className = "zga-field-help-popover";
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", title);
    box.setAttribute("popover", "manual");
    box.tabIndex = 0;
    box.innerHTML = '<strong>' + esc(title) + '</strong><p>' + esc(help.summary) + '</p>' +
      (trigger.dataset.helpNote ? '<p>' + esc(trigger.dataset.helpNote) + '</p>' : '') +
      (options.length ? '<ul>' + options.map(function (value) { return '<li>' + esc(value) + '</li>'; }).join("") + '</ul>' :
        help.tags ? '<p>暂无已录入标签。</p>' : '');
    (trigger.closest("dialog") || trigger.closest(".admin-app")).appendChild(box);
    var events = new AbortController();
    activeArchiveHelp = {box: box, trigger: trigger, events: events};
    trigger.setAttribute("aria-expanded", "true");
    trigger.setAttribute("aria-controls", box.id);
    if (typeof box.showPopover === "function") box.showPopover();

    function position() {
      var anchor = trigger.getBoundingClientRect();
      if (!trigger.isConnected || anchor.bottom <= 0 || anchor.top >= window.innerHeight ||
          anchor.right <= 0 || anchor.left >= window.innerWidth) {
        closeArchiveFieldHelp();
        return;
      }
      var above = anchor.top - 12;
      var below = window.innerHeight - anchor.bottom - 12;
      var openAbove = below < 160 && above > below;
      box.style.maxHeight = Math.max(40, Math.min(228, openAbove ? above : below)) + "px";
      box.style.left = Math.max(8, Math.min(anchor.left, window.innerWidth - box.offsetWidth - 8)) + "px";
      box.style.top = (openAbove ? anchor.top - box.offsetHeight - 6 : anchor.bottom + 6) + "px";
    }

    position();
    window.addEventListener("resize", position, {signal: events.signal});
    document.addEventListener("scroll", function (event) {
      if (!box.contains(event.target)) position();
    }, {capture: true, passive: true, signal: events.signal});
    document.addEventListener("pointerdown", function (event) {
      if (!box.contains(event.target) && !trigger.contains(event.target)) closeArchiveFieldHelp();
    }, {signal: events.signal});
  }

  function resolveField(def, key) {
    if (key === "archive_institution_image") return f(key, "机构图片", "text", {width: 110});
    if (key === "archive_person_image") return f(key, "人员照片", "text", {width: 105});
    if (key === "archive_image_source") return f(key, "图片来源", "url", {width: 138});
    if (key === "archive_record_image") return f(key, ({
      T06: "组织架构图", T08: "招聘配图", T14: "合作配图", T15: "活动配图",
      T16: "公告配图", T19: "成果配图", T20: "议程配图"
    })[def.code] || "配图", "text", {width: 154});
    if (key === "risk_scope") return f(key, "涉华依据", "text", {width: 145});
    if (key === "china_impact") return f(key, "对华影响", "text", {width: 260});

    if (key.startsWith(ARCHIVE_ZH_PREFIX)) {
      var source = resolveField(def, key.slice(ARCHIVE_ZH_PREFIX.length));
      return Object.assign({}, source, {key: key, label: source.label + "（中文）", type: "text", valueLabels: null});
    }
    for (var i = 0; i < def.fields.length; i++) {
      if (def.fields[i].key === key) {
        var pair = ARCHIVE_NAME_PAIRS[def.code];
        return pair && key === pair[0] ? Object.assign({}, def.fields[i], {label: pair[2]}) : def.fields[i];
      }
    }
    if (def.code === "T14" && T14_ANNOUNCEMENT_FIELDS[key]) return T14_ANNOUNCEMENT_FIELDS[key];
    if (def.code === "T15" && T15_HOST_FIELDS[key]) return T15_HOST_FIELDS[key];
    if (def.code === "T13" && T13_DISCLOSURE_FIELDS[key]) return T13_DISCLOSURE_FIELDS[key];
    if (def.code === "T12" && T12_EXHIBIT_FIELDS[key]) return T12_EXHIBIT_FIELDS[key];
    if (def.code === "T08" && T08_PROGRAM_FIELDS[key]) return T08_PROGRAM_FIELDS[key];
    if (def.code === "T01" && T01_PROFILE_FIELDS[key]) return T01_PROFILE_FIELDS[key];
    if (def.code === "T16" && T16_GOVERNANCE_FIELDS[key]) return T16_GOVERNANCE_FIELDS[key];
    if (def.code === "T17" && T17_AUDIT_FIELDS[key]) return T17_AUDIT_FIELDS[key];
    if (def.code === "T18" && T18_DISCLOSURE_FIELDS[key]) return T18_DISCLOSURE_FIELDS[key];
    if (def.code === "T19" && T19_REPOSITORY_FIELDS[key]) return T19_REPOSITORY_FIELDS[key];
    if (def.code === "T20" && T20_SESSION_FIELDS[key]) return T20_SESSION_FIELDS[key];
    if (def.code === "T10" && T10_PROXY_FIELDS[key]) return T10_PROXY_FIELDS[key];
    if (def.code === "T11" && T11_SUBGRANT_FIELDS[key]) return T11_SUBGRANT_FIELDS[key];
    if (key === "source_document_dates") return RISK_DATE_FIELDS[key];
    if (COMMON_FIELDS[key]) {
      if (key === "source_url" && def.sourceLabel) {
        return Object.assign({}, COMMON_FIELDS[key], { label: def.sourceLabel });
      }
      return COMMON_FIELDS[key];
    }
    return { key: key, label: key, type: "text", width: 160 };
  }

  function rowOps(code, key) {
    return '<button type="button" class="zga-link-btn" data-act="edit-row" data-code="' + code + '" data-key="' + esc(key) + '">编辑</button>' +
      '<button type="button" class="zga-link-btn zga-danger" data-act="delete-row" data-code="' + code + '" data-key="' + esc(key) + '">删除</button>';
  }

  var T14_ANNOUNCEMENT_FIELDS = {
    project_name: f("project_name", "项目名称", "text", { width: 200 }),
    transfer_entry_degree: f("transfer_entry_degree", "转出院校学位", "text", { width: 190 }),
    transfer_target_degree: f("transfer_target_degree", "接收院校学位", "text", { width: 190 }),
    partner_role: f("partner_role", "合作方角色", "textarea", { width: 235, rows: 4 }),
    project_status_asof_day: f("project_status_asof_day", "官方确认日期", "date", {width: 140}),
    project_award_period: f("project_award_period", "项目资助期", "text", { width: 212 }),
    cordis_project_period: f("cordis_project_period", "CORDIS 项目周期", "text", { width: 205 }),
    cordis_participation: f("cordis_participation", "报告记载的参与时点", "text", { width: 230 }),
    project_announced_day: f("project_announced_day", "公告日期", "date", { width: 112 })
  };

  var T16_GOVERNANCE_FIELDS = {
    csrc_approval_number: f("csrc_approval_number", "证监会批复文号", "text", {width: 165}),
    registry_document_number: f("registry_document_number", "登记文件编号", "text", {width: 165}),
    governance_filed_day: f("governance_filed_day", "申报日期", "date", {width: 115}),
    governance_report_day: f("governance_report_day", "申报文件报告日期", "date", {width: 155}),
    governance_form: f("governance_form", "申报表单", "text", {width: 110}),
    governance_changes: f("governance_changes", "章程变更内容", "text", {width: 270})
  };

  var T17_AUDIT_FIELDS = {
    financial_currency_basis: f("financial_currency_basis", "币种来源", "text", {width: 190}),
    fiscal_currency_basis: f("fiscal_currency_basis", "币种对账依据", "text", {width: 240}),
    financing_measure_basis: f("financing_measure_basis", "融资指标口径", "text", {width: 220}),
    budget_entity_scope: f("budget_entity_scope", "机构范围", "text", {width: 240}),
    budget_printed_amount: f("budget_printed_amount", "预算原表金额与单位", "text", {width: 180}),
    budget_reconciliation: f("budget_reconciliation", "年度总额对照", "text", {width: 210}),
    irs_period_start: f("irs_period_start", "IRS 申报期起日", "date", {width: 150}),
    irs_return_member: f("irs_return_member", "IRS 压缩包内原件", "text", {width: 215}),
    audited_printed_amount: f("audited_printed_amount", "财报原列金额与单位", "text", { width: 185 }),
    period_start: f("period_start", "财报期起日", "date", {width: 130}),
    financial_statement_scope: f("financial_statement_scope", "财报科目适用范围", "text",
      {width: 235, valueLabels: {consolidated: "合并报表"}}),
    sec_filed_date: f("sec_filed_date", "SEC 申报日", "date", {width: 130}),
    sec_financial_year: f("sec_financial_year", "财年", "text", {width: 100}),
    sec_period_start: f("sec_period_start", "报告期起日", "date", {width: 130}),
    sec_accession: f("sec_accession", "SEC 申报编号", "text", {width: 175}),
    sec_report: f("sec_report", "SEC 申报原件", "url", {width: 200})
  };

  var T18_DISCLOSURE_FIELDS = {
    funding_recipient_capacity: f("funding_recipient_capacity", "接收方身份", "text", {width: 190}),
    funding_closing_available_usd: f("funding_closing_available_usd", "交割时可用额（USD）", "text", {width: 180}),
    funding_milestone_conditional_usd: f("funding_milestone_conditional_usd", "按里程碑可获金额（USD）", "text", {width: 205}),
    sec_filing_accession: f("sec_filing_accession", "SEC 申报编号", "text", {width: 175}),
    recipient: f("recipient", "资金接收方", "text", {width: 185}),
    funding_amount_basis: f("funding_amount_basis", "金额口径", "text", {width: 180}),
    funding_purpose: f("funding_purpose", "拨款用途", "textarea", {width: 230, rows: 3}),
    funding_transaction_id: f("funding_transaction_id", "公开明细编号", "text", {width: 165}),
    funding_prime_id: f("funding_prime_id", "联邦主奖编号", "text", {width: 165}),
    funding_agency: f("funding_agency", "联邦授予机构", "text", {width: 190}),
    funding_report_action_date: f("funding_report_action_date", "转拨申报所列日期", "date", {width: 170}),
    funding_subaward_description: f("funding_subaward_description", "转拨项目说明（原始申报）", "textarea", {width: 330, rows: 4}),
    funding_award_year: f("funding_award_year", "授予年份", "text", {width: 130}),
    funding_signed_date: f("funding_signed_date", "主授予签署日", "date", {width: 135}),
    funding_total_outlay: f("funding_total_outlay", "累计支出（USD）", "text", {width: 155}),
    funding_assistance_listing: f("funding_assistance_listing", "联邦资助目录名称", "text", {width: 210}),
    funding_assistance_code: f("funding_assistance_code", "联邦资助目录编号", "text", {width: 150}),
    funding_reports_for_same_award: f("funding_reports_for_same_award", "同一转拨申报数", "text", {width: 160}),
    uk_supplier: f("uk_supplier", "签约供应商", "text", {width: 190}),
    uk_contract_signed_date: f("uk_contract_signed_date", "合同签署日", "date", {width: 135}),
    uk_signed_amount_gross: f("uk_signed_amount_gross", "签约金额（GBP，含 VAT）", "text", {width: 185}),
    uk_award_amount: f("uk_award_amount", "授予公告金额（GBP，不含 VAT）", "text", {width: 205}),
    uk_award_amount_gross: f("uk_award_amount_gross", "授予公告金额（GBP，含 VAT）", "text", {width: 205}),
    uk_award_date: f("uk_award_date", "授予日", "date", {width: 120}),
    uk_award_published_date: f("uk_award_published_date", "授予公告发布日", "date", {width: 145}),
    uk_award_source_url: f("uk_award_source_url", "授予公告原件", "url", {width: 175}),
    uk_payment_amount: f("uk_payment_amount", "单笔实付金额（GBP，不含 VAT）", "text", {width: 205}),
    uk_payment_date: f("uk_payment_date", "实际付款日", "date", {width: 135}),
    uk_payment_published_date: f("uk_payment_published_date", "付款登记披露日", "date", {width: 145}),
    uk_payment_source_url: f("uk_payment_source_url", "付款登记原件", "url", {width: 175}),
    uk_buyer_reference: f("uk_buyer_reference", "采购方项目编号", "text", {width: 145}),
    uk_contract_notice_id: f("uk_contract_notice_id", "签约公告编号", "text", {width: 145})
  };

  var T19_REPOSITORY_FIELDS = {
    summary_basis: f("summary_basis", "摘要来源口径", "text", {width: 175}),
    publisher_date: f("publisher_date", "原件页首日期", "date", {width: 140}),
    summary_zh: f("summary_zh", "原摘要中文译文", "textarea", {width: 275, rows: 3}),
    updated_date: f("updated_date", "原件更新日期", "date", {width: 140}),
    doi: f("doi", "DOI", "text", { width: 185 }),
    publication_venue: f("publication_venue", "发表载体", "text", { width: 225 })
  };

  var T20_SESSION_FIELDS = {
    session_timezone: f("session_timezone", "原件时区", "text", {width: 175})
  };

  var T01_PROFILE_FIELDS = {
    irs_reported_formation_year: f("irs_reported_formation_year", "IRS 申报的法律设立年份", "text", {width: 190}),
    irs_organization_purpose: f("irs_organization_purpose", "机构申报的宗旨（原文）", "textarea", {width: 345, rows: 4}),
    irs_purpose_reporting_period_end: f("irs_purpose_reporting_period_end", "宗旨申报期末", "date", {width: 150}),
    registered_legal_name: f("registered_legal_name","登记或备案主体名称","text",{width:230}),
    legal_formation_jurisdiction: f("legal_formation_jurisdiction","法定设立辖区","text",{width:145}),
    legal_entity_type: f("legal_entity_type","登记机关列示的类型","text",{width:190}),
    registry_entity_status: f("registry_entity_status","归档时登记状态","text",{width:195}),
    sec_cik: f("sec_cik","SEC 备案主体编号","text",{width:160}),
    sec_business_city: f("sec_business_city","SEC 申报营业城市","text",{width:175}),
    sec_business_region: f("sec_business_region","SEC 申报营业州","text",{width:160}),
    sec_business_postal_code: f("sec_business_postal_code","SEC 申报营业地邮编","text",{width:175}),
    gleif_lei: f("gleif_lei","GLEIF 法人识别码","text",{width:190}),
    gleif_headquarters_city: f("gleif_headquarters_city","GLEIF 总部城市","text",{width:160}),
    gleif_headquarters_region: f("gleif_headquarters_region","GLEIF 总部地区","text",{width:155}),
    gleif_headquarters_country: f("gleif_headquarters_country","GLEIF 总部国家","text",{width:155}),
    trademark_legal_entity: f("trademark_legal_entity","历史文件所列法人","text",{width:225}),
    trademark_legal_form: f("trademark_legal_form","历史文件所列法律形式","text",{width:185}),
    trademark_organization_jurisdiction: f("trademark_organization_jurisdiction","历史文件所列组织辖区","text",{width:185}),
    trademark_record_context: f("trademark_record_context","商标记录日期与依据","text",{width:245})
  };

  var T08_PROGRAM_FIELDS = {
    requisition_reference: f("requisition_reference", "招聘编号", "text", {width: 130}),
    employment_status: f("employment_status", "用工及工时", "text", {width: 165}),
    employment_category: f("employment_category", "聘用类别", "text", {width: 120}),
    posted_pay: f("posted_pay", "公告所列薪酬", "text", {width: 145}),
    recruitment_program_type: f("recruitment_program_type", "招募资料类型", "text", { width: 190 }),
    recruitment_unit: f("recruitment_unit", "招募部门或项目", "text", { width: 190 }),
    recruitment_function: f("recruitment_function", "岗位职能类别", "text", { width: 140 })
  };

  var T12_EXHIBIT_FIELDS = {
    csrc_approval_number: f("csrc_approval_number", "证监会批复文号", "text", {width: 165}),
    csrc_approval_date: f("csrc_approval_date", "历史批复日期", "date", {width: 145}),
    csrc_preapproval_direct_ratio: f("csrc_preapproval_direct_ratio", "核准前直接持股比例", "text", {width: 170}),
    incorporation_jurisdiction: f("incorporation_jurisdiction", "法定注册辖区", "text", { width: 180 }),
    subsidiary_disclosure_as_of: f("subsidiary_disclosure_as_of", "子公司附表基准日", "date", { width: 140 }),
    filing_relationship_coverage: f("filing_relationship_coverage", "档案收录情况", "text", {width: 170}),
    filing_period_end: f("filing_period_end", "财报期末", "date", {width: 130}),
    filing_ultimate_parent: f("filing_ultimate_parent", "最终母公司", "text", {width: 200}),
    filing_holder: f("filing_holder", "持股申报方", "text", {width: 210}),
    filing_stake_percent: f("filing_stake_percent", "申报方所列持股比例", "text", {width: 145}),
    filing_stake_basis: f("filing_stake_basis", "持股比例口径", "text", {width: 205}),
    scope_in_filing: f("scope_in_filing", "持有方式", "text", {width: 150}),
    filing_holding_route: f("filing_holding_route", "披露的持股路径", "text", {width: 210}),
    filing_operating_status: f("filing_operating_status", "财报所列经营状态", "text", {width: 160}),
    filing_registered_office_country: f("filing_registered_office_country", "财报所列注册办事处国家", "text", {width: 160})
  };

  var T13_DISCLOSURE_FIELDS = {
    endowment_accounting_scope: f("endowment_accounting_scope", "余额统计口径", "text", {width: 200}),
    endowment_balance_history: f("endowment_balance_history", "捐赠基金历年余额", "textarea", {width: 255, rows: 5}),
    endowment_restriction_breakdown: f("endowment_restriction_breakdown", "资金限制分类", "textarea", { width: 270, rows: 4 }),
    endowment_spending_appropriation: f("endowment_spending_appropriation", "审计披露的支出拨付", "textarea", { width: 230, rows: 4 }),
    endowment_spending_policy: f("endowment_spending_policy", "支出拨付政策", "textarea", { width: 250, rows: 4 }),
    fund_specific_decision: f("fund_specific_decision", "已披露的具体审批", "text", { width: 245 }),
    fund_inception_date: f("fund_inception_date", "基金成立日", "date", {width: 140}),
    fund_ticker: f("fund_ticker", "基金代码", "text", {width: 110}),
    fund_metrics_as_of: f("fund_metrics_as_of", "事实表统计日", "date", {width: 140}),
    fund_assets_usd: f("fund_assets_usd", "事实表所列基金资产（USD）", "text", {width: 210}),
    fund_expense_gross_pct: f("fund_expense_gross_pct", "总费用率", "text", {width: 115}),
    fund_expense_net_pct: f("fund_expense_net_pct", "净费用率", "text", {width: 115}),
    endowment_year_end_balance_usd: f("endowment_year_end_balance_usd", "基金期末余额（USD）", "text", {width: 175}),
    fund_oversight_body: f("fund_oversight_body", "监督和管理人遴选", "text", {width: 225})
  };

  var T15_HOST_FIELDS = {
    schedule_basis: f("schedule_basis", "活动日期口径", "text", {width: 180}),
    host_event_period: f("host_event_period", "主办方公布的完整会期", "text", { width: 220 }),
    participant_appearance_date: f("participant_appearance_date", "参会方公布的活动日期", "date", { width: 164 })
  };

  var T10_PROXY_FIELDS = {
    investment_disclosure_basis: f("investment_disclosure_basis", "投资披露口径", "text", {width: 178}),
    reported_share_count: f("reported_share_count", "披露股数", "text", {width: 145}),
    reported_share_class: f("reported_share_class", "股份类别", "text", {width: 160}),
    proxy_ownership_table_day: f("proxy_ownership_table_day", "代理声明表格基准日", "date", {width: 175}),
    proxy_referenced_holding_day: f("proxy_referenced_holding_day", "脚注引用的持股日期", "date", {width: 175})
  };

  var T11_SUBGRANT_FIELDS = {
    grant_duration_months: f("grant_duration_months", "资助期限（月）", "text", {width: 140}),
    grant_funder_category: f("grant_funder_category", "基金会列示类别", "text", {width: 190}),
    funding_subaward_description: f("funding_subaward_description", "转拨项目说明（原始申报）", "textarea", {width: 330, rows: 4}),
    funding_amount_basis: f("funding_amount_basis", "金额口径", "text", {width: 180}),
    funding_signed_date: f("funding_signed_date", "协议签署日", "date", {width: 130}),
    ies_award_id: f("ies_award_id", "IES 项目编号", "text", { width: 145 }),
    ies_project_title: f("ies_project_title", "IES 资助项目名称", "text", { width: 240 }),
    ies_project_period: f("ies_project_period", "IES 项目资助期", "text", { width: 215 }),
    subaward_public_id: f("subaward_public_id", "转拨资助编号", "text", { width: 145 }),
    prime_award_id: f("prime_award_id", "联邦主资助编号", "text", { width: 145 }),
    prime_awarding_agency: f("prime_awarding_agency", "联邦授予机构", "text", { width: 195 })
  };

  var RISK_DATE_FIELDS = {
    source_document_dates: f("source_document_dates", "原件日期与口径", "text", {width: 240})
  };

  var RISK_DATE_LABELS = {
    article_publication_date: "原文发布日期",
    report_document_date: "报告所载日期",
    source_document_date: "文档所载日期",
    court_filing_date: "法院材料收件日",
    records_schedule_case_closure_date: "档案处置案件结案日",
    report_publication_date: "报告发布日期",
    announced_public_briefing_date: "发布会日期",
    regulatory_document_date: "监管文书日期",
    decision_document_date: "决定文书日期",
    historical_audit_as_of_date: "历史审计基准日",
    regulatory_order_effective_date: "监管命令生效日",
    regulatory_order_public_notice_date: "命令公告日",
    regulatory_order_termination_date: "监管命令终止日",
    regulatory_order_termination_notice_date: "终止公告日",
    regulatory_decision_issue_date: "监管决定签发日"
  };

  function supplementalFieldDefinitions(def) {
    if (["T02", "T03", "T04", "T05"].indexOf(def.code) >= 0) return RISK_DATE_FIELDS;
    return {T14: T14_ANNOUNCEMENT_FIELDS, T11: T11_SUBGRANT_FIELDS, T15: T15_HOST_FIELDS,
      T13: T13_DISCLOSURE_FIELDS, T12: T12_EXHIBIT_FIELDS, T10: T10_PROXY_FIELDS, T08: T08_PROGRAM_FIELDS, T01: T01_PROFILE_FIELDS,
      T16: T16_GOVERNANCE_FIELDS, T17: T17_AUDIT_FIELDS, T18: T18_DISCLOSURE_FIELDS, T19: T19_REPOSITORY_FIELDS, T20: T20_SESSION_FIELDS}[def.code];
  }

  function detailColumns(def, verified, rows) {
    var columns = verified && def.columns.indexOf("source_url") < 0
      ? def.columns.concat(["source_url"]) : def.columns;
    if (def.code === "T01") columns = ["archive_institution_image"].concat(columns);
    if (def.code === "T07") columns = ["archive_person_image", "archive_image_source"].concat(columns);
    if (rows && rows.some(function (row) { return row.archive_record_image; })) {
      columns = ["archive_record_image", "archive_image_source"].concat(columns);
    }
    if (/^T0[2-5]$/.test(def.code)) {
      columns = columns.flatMap(function (key) {
        if (key !== "risk_level") return [key];
        return rows && rows.some(function (row) { return row.china_impact; }) ?
          ["risk_scope", "china_impact", key] : ["risk_scope", key];
      });
    }
    if (!rows || !rows.length) return columns;
    if (!verified) return archiveBilingualColumns(def, rows, columns);
    var extra = supplementalFieldDefinitions(def);
    if (!extra) return archiveBilingualColumns(def, rows, columns);
    var labels = Object.keys(extra).filter(function (key) {
      return rows.some(function (row) {
        return row[key] && (def.code === "T18" || key === "summary_zh" ||
          (row.field_source_urls && validLink(row.field_source_urls[key])));
      });
    });
    if (labels.length) columns = columns.slice(0, 2).concat(labels, columns.slice(2));
    return archiveBilingualColumns(def, rows, columns);
  }

  function renderField(def, row, key, verified) {
    if (key === "archive_institution_image") return institutionImage(row.kt_id, row.kt_org_name);
    if (key === "archive_person_image") return archiveImage(row.archive_portrait,
      nameVariants(def, row, "person_name") || nameVariants(def, row, "person_name_en") ||
      row.person_name, "person");
    if (key === "archive_record_image") {
      var image = row.archive_record_image;
      return typeof image === "string" && /^data:image\/webp;base64,[A-Za-z0-9+/]+=*$/.test(image) ?
        '<img class="zga-record-thumbnail" src="' + esc(image) + '" width="126" height="80" alt="' +
          esc(resolveField(def, key).label) + '" loading="lazy" decoding="async">' : cellHtml(null);
    }
    if (key === "archive_image_source") {
      var profile = validLink(row.archive_record_image_source || row.archive_portrait_profile);
      var credit = row.archive_record_image_credit || row.archive_portrait_credit;
      var label = row.archive_record_image || row.archive_portrait ? "查看来源" : "官网资料";
      return profile ? '<a class="zga-photo-source" href="' + esc(profile) +
        '" target="_blank" rel="noopener noreferrer" title="' + esc(credit || label) + '">' + label + '</a>' +
        (credit ? '<small class="zga-photo-credit">' + esc(credit) + '</small>' : '') : cellHtml(null);
    }
    if (key === "china_impact" && row.china_impact && validLink(row.china_evidence_url)) {
      return '<a href="' + esc(row.china_evidence_url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(row.china_impact) + '</a>';
    }
    var sourceField = key.startsWith(ARCHIVE_ZH_PREFIX) ? key.slice(ARCHIVE_ZH_PREFIX.length) :
      Object.keys(ARCHIVE_EXISTING_ZH).find(function (field) { return ARCHIVE_EXISTING_ZH[field] === key; });
    if (sourceField) {
      return '<span lang="zh-CN">' + cellHtml(archiveChineseValue(def, row, sourceField), resolveField(def, key)) + '</span>';
    }
    var name = nameVariants(def, row, key);
    var value = name === null ? row[key] : name;
    if (key === "source_url" && (verified || value == null) && row.source_urls) value = row.source_urls;
    if (key === "source_document_dates" && Array.isArray(value)) {
      return value.filter(function (entry) {
        return RISK_DATE_LABELS[entry.kind] && validLink(entry.url);
      }).map(function (entry) {
        return '<div>' + esc(RISK_DATE_LABELS[entry.kind]) + ' <a href="' + esc(entry.url) +
          '" target="_blank" rel="noopener noreferrer">' + esc(entry.day) + '</a></div>';
      }).join("");
    }
    var field = resolveField(def, key);
    var content = cellHtml(value, field);
    if (verified && def.code === "T01" && Array.isArray(row.roster_classification_fields) &&
        row.roster_classification_fields.indexOf(key) >= 0) {
      content += '<br><small class="zga-muted">交付名单</small>';
    }
    if (verified && key === "kt_establish_time" && value && validLink(row.founding_source_url)) {
      content = '<a href="' + esc(row.founding_source_url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(value) + '</a>';
    }
    var headEvidence = verified && key === "dept_manager" && row.dept_manager_evidence;
    if (headEvidence && value && validLink(headEvidence.url)) {
      var dateLabel = headEvidence.meaning === "issuer_explicit_as_of" ? "年报名录时点" : "官方目录观察日";
      content = '<a href="' + esc(headEvidence.url) + '" target="_blank" rel="noopener noreferrer" title="' +
        esc(headEvidence.role) + '">' + esc(value) + '</a><br><small class="zga-muted">' +
        esc(dateLabel + " " + headEvidence.day) + '</small>';
    }
    if (verified && def.code === "T09" && key === "network_assets" && validLink(value) &&
        String(row.asset_type).startsWith("机构官方账号（")) {
      return '<a href="' + esc(value) + '" target="_blank" rel="noopener noreferrer">' + esc(value) + '</a>';
    }
    var sourceKey = key;
    var pair = ARCHIVE_NAME_PAIRS[def.code];
    if (pair && key === pair[1] && name === row[pair[0]] &&
        !(row.field_source_urls || {})[key]) sourceKey = pair[0];
    var fieldSource = verified && row.field_source_urls && validLink(row.field_source_urls[sourceKey]);
    var linkedText = fieldSource && displayValue(fieldValueLabel(value, field));
    if (linkedText && (key === "reported_share_count" || key === "endowment_year_end_balance_usd" || key === "fund_assets_usd") && typeof value === "number") {
      linkedText = value.toLocaleString("en-US");
    }
    if (linkedText) {
      var statutory = key === "control_basis" && value === "explicit_control" && row.statutory_control_evidence;
      if (statutory && statutory.kind === "administrative_subordination" && statutory.url === fieldSource) {
        linkedText += "（法定行政隶属）";
      }
      content = '<span class="zga-cell" title="' + esc(linkedText) + '"><a href="' +
        esc(fieldSource) + '" target="_blank" rel="noopener noreferrer">' + esc(linkedText) + '</a></span>';
    }
    var statusEvidence = verified && key === "staff_status" && row.staff_status_evidence;
    if (statusEvidence && validLink(statusEvidence.url)) {
      var former = statusEvidence.status === "former";
      var statusLabel = former ? "离任" : "官网列为现职";
      var dayLabel = former ? "生效日" : "观察日";
      content = '<a href="' + esc(statusEvidence.url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(statusLabel) + '</a><br><small class="zga-muted">' +
        esc(dayLabel + " " + statusEvidence.day) + '</small>';
    }
    var eventEvidence = verified && row.event_field_evidence && row.event_field_evidence[key];
    if (eventEvidence && value && validLink(eventEvidence.url)) {
      var eventLabel = {
        genre_explicit_in_exact_official_event_title: "官方原件列示的会议类型",
        actual_proceeding_close_day: "正式纪要",
        official_published_agenda_listed: "官网议程列名",
        explicit_public_organizer_clause: "官网明确列示主办方",
        official_calendar_scheduled_local_start_day: "日程排期",
        official_calendar_scheduled_local_end_day: "日程排期",
        official_event_page_venue_or_online_format: "官方排期地点／形式",
        published_own_event_schedule_day: "发行人官网排期",
        published_own_event_schedule_venue: "发行人官网地点",
        approved_participant_calendar_location: "机构活动页地点",
        issuer_announced_virtual_webcast_for_exact_held_meeting: "股东大会公告明示网络直播",
        retrospective_university_location: "校方会后回顾地点",
        scheduled_dated_workshop_venue: "当日工作坊排期地点",
        issuer_program_explicit_presenter: "正式日程列示呈办方",
        named_sponsor_in_prospective_conference_announcement: "会前公告列示赞助方",
        actual_virtual_audience_from_organizer_recap: "会后记录",
        confirmed_issuer_speaker: "会议发言纪要",
        past_tense_institutional_cohost: "会后记录",
        organizer_identified_by_scheduled_calendar: "官方排期",
        actual_opening_day: "开会记录",
        held_previous_local_day_relative_to_publisher_dateline: "活动回顾",
        retrospectively_reported_first_conference_day: "会后记录",
        retrospectively_reported_last_conference_day: "会后记录",
        both_institutions_explicitly_cohosted: "会后记录",
        past_tense_institutional_host: "会后记录",
        explicit_institutional_host: "会后记录",
        hearing_subcommittee_of_the_house: "听证主办方",
        past_tense_speaking_attested_by_speaker_org: "机构会后报道",
        witness_speaking_in_proceedings: "正式听证记录",
        meeting_held_day_from_filed_item_5_07: "股东会实际召开日",
        corporate_issuer_named_in_its_held_stockholders_meeting: "正式会后披露",
        convener_of_its_own_annual_stockholders_meeting: "正式会后披露"
      }[eventEvidence.kind];
      content = '<a href="' + esc(eventEvidence.url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(displayValue(value)) + '</a><br><small class="zga-muted">' + esc(eventLabel) + '</small>';
    }
    var transactionEvidence = verified && key === "investment_time" && row.investment_time_evidence;
    if (transactionEvidence && value && validLink(transactionEvidence.url)) {
      var transactionLabel = transactionEvidence.kind === "completed share issuance and sale" ? "购股完成日" : "收购完成日";
      content = '<a href="' + esc(transactionEvidence.url) + '" target="_blank" rel="noopener noreferrer">' +
        esc(value) + '</a><br><small class="zga-muted">' + esc(transactionLabel) + '</small>';
    }
    var dateSourceField = {
      statement_fiscal_period_end: "reporting_period_source_url",
      financial_separation_day: "financial_separation_source_url"
    }[key];
    var dateSource = verified && dateSourceField && row[dateSourceField];
    if (value && validLink(dateSource)) {
      content = '<a href="' + esc(dateSource) + '" target="_blank" rel="noopener noreferrer">' +
        esc(value) + '</a>';
    }
    if (verified && key === "kt_establish_time" && row.founding_date_basis) {
      var foundingLabel = {
        issuer_declared_legal_formation: "申报所载法律设立日",
        issuer_declared_legal_incorporation: "申报所载法人设立日",
        issuer_declared_organization_founding: "机构沿革所载创立年份",
        issuer_declared_institution_formation_by_merger: "合并成立年份",
        irs_public_return_declared_formation_year: "税表所载成立年份",
        issuer_declared_corporate_founding: "官方沿革所载创立日",
        charter_declared_legal_incorporation: "章程所载法人设立日",
        issuer_declared_nonprofit_organization_founding: "非营利机构成立年份"
      }[row.founding_date_basis];
      if (foundingLabel) content += '<br><small class="zga-muted">' + esc(foundingLabel) + '</small>';
    }
    var derivedTags = row.archive_rule_tags && row.archive_rule_tags[key];
    if (Array.isArray(derivedTags)) {
      var recordedTags = normalizeFieldValue({type: "tags"}, value);
      content = '<div class="zga-tag-list">' + Array.from(new Set(recordedTags.concat(derivedTags))).map(function (tag) {
        return '<span class="zga-record-tag">' + esc(tag) + '</span>';
      }).join("") + '</div>';
    }
    if (/^T0[2-5]$/.test(def.code)) {
      var assessment = row.model_risk_assessment;
      var scored = key === "risk_level" || key === "confidence";
      if (scored && row.risk_scope !== "涉华") return cellHtml(row.risk_scope === "未见涉华依据" ? "—" : "待评估", field);
      var insufficient = assessment && (assessment.insufficient || []).includes(key);
      if (scored && !value) content = cellHtml(insufficient ? "证据不足" : "尚未评估", field);
      if (assessment && (key === "risk_point" && assessment.generated_entry ||
          scored && ((assessment.fields || []).includes(key) || insufficient))) {
        content += ' <button type="button" class="zga-llm-mark" data-act="field-help" data-code="' +
          esc(def.code) + '" data-help-key="' + esc(key) + '" data-help-note="' + esc(assessment.reason || "") +
          '" aria-expanded="false" aria-label="' + esc(field.label + " · LLM 说明") + '">LLM<span aria-hidden="true">?</span></button>';
      }
    }
    if (def.code === "T07" && key === "person_name" && value &&
        row.archive_name_zh_basis === "phonetic_transliteration") {
      content += '<br><small class="zga-muted">音译</small>';
    }
    return content;
  }

  function cellPreview(content, label) {
    return '<div class="zga-cell-preview">' + content +
      '</div><button type="button" class="zga-cell-toggle" data-act="toggle-cell" aria-expanded="false" aria-label="' +
      esc("展开" + label) + '" hidden>展开</button>';
  }

  function recordFields(def, row, verified, preview) {
    var columns = detailColumns(def, verified, [row]).slice();
    def.fields.forEach(function (field) {
      if (columns.indexOf(field.key) < 0 && !Object.values(ARCHIVE_EXISTING_ZH).includes(field.key)) {
        columns.push(field.key);
      }
    });
    ["confidence", "source_url", "registry_source_urls"].forEach(function (key) {
      if (columns.indexOf(key) < 0 && (row[key] != null || key === "source_url" && row.source_urls)) {
        columns.push(key);
      }
    });
    return '<dl class="zga-record-fields">' + columns.map(function (key) {
      var content = renderField(def, row, key, verified);
      if (preview) content = cellPreview(content, resolveField(def, key).label);
      return '<div class="zga-record-field" data-field="' + esc(key) + '"><dt>' +
        archiveFieldTitle(def, key) + '</dt><dd>' + content + '</dd></div>';
    }).join("") + '</dl>';
  }

  function buildDetailTable(def, pageData) {
    var verified = verifiedCell(currentKtId, def.code);
    if (pageData.total === 1 && pageData.items.length === 1) {
      var entry = pageData.items[0];
      return '<article class="zga-record-card" aria-label="' + esc(def.label + "记录详情") + '">' +
        recordFields(def, entry.row, verified, true) +
        '<div class="zga-record-actions">' + rowOps(def.code, entry.key) + '</div></article>';
    }
    var columns = detailColumns(def, verified, getRows(currentKtId, def.code));
    var widths = [106];
    var heads = ['<th scope="col" role="columnheader" class="zga-record-action">记录</th>'];
    columns.forEach(function (key) {
      var field = resolveField(def, key);
      widths.push(field.width || 160);
      heads.push('<th scope="col" role="columnheader" aria-label="' + esc(field.label) + '">' +
        archiveFieldTitle(def, key) + '</th>');
    });
    widths.push(112);
    heads.push('<th scope="col" role="columnheader" class="zga-ops-head">操作</th>');
    var minWidth = widths.reduce(function (a, b) { return a + b; }, 0);
    var cols = widths.map(function (w) { return '<col style="width:' + w + 'px">'; }).join("");
    var body = "";
    if (!pageData.items.length) {
      body = '<tr role="row"><td role="cell" colspan="' + (columns.length + 2) + '" class="zga-empty">暂无数据</td></tr>';
    } else {
      pageData.items.forEach(function (entry, idx) {
        var seq = (pageData.page - 1) * PAGE_SIZE + idx + 1;
        var cells = ['<td role="cell" class="zga-record-action"><div class="zga-record-action-inner">' +
          '<span class="zga-seq">' + seq + '</span><button type="button" class="zga-btn zga-btn-sm zga-record-expand" ' +
          'data-act="expand-row" data-code="' + def.code + '" data-key="' + esc(entry.key) +
          '" aria-haspopup="dialog" aria-label="展开第 ' + seq + ' 条记录">展开</button></div></td>'];
        columns.forEach(function (key) {
          cells.push('<td role="cell" data-field="' + esc(key) + '">' +
            '<span class="zga-field-caption">' + archiveFieldTitle(def, key) + '</span>' +
            cellPreview(renderField(def, entry.row, key, verified), resolveField(def, key).label + " · 第 " + seq + " 条") +
            '</td>');
        });
        cells.push('<td role="cell" class="zga-ops">' + rowOps(def.code, entry.key) + '</td>');
        body += '<tr role="row">' + cells.join("") + '</tr>';
      });
    }
    return '<div class="zga-table-wrap"><table class="zga-table zga-detail-table" role="table" aria-label="' +
      esc(def.label) + '" style="--zga-table-min-width:' + minWidth + 'px">' +
      '<colgroup>' + cols + '</colgroup>' +
      '<thead role="rowgroup"><tr role="row">' + heads.join("") + '</tr></thead>' +
      '<tbody role="rowgroup">' + body + '</tbody></table></div>';
  }

  function regulatorySources(def, ktId, raw) {
    var dataset = raw.regulatory_dispositions;
    var facts = dataset && dataset.facts && dataset.facts[String(ktId)];
    if (!facts || dataset.tabs.indexOf(def.code) < 0) return "";
    var kinds = {
      adjudicated_merits: "已确认事实", court_judgment_on_penalty: "罚款金额裁判",
      cease_and_desist_order: "停止令", civil_money_penalty_order: "民事罚款令",
      cease_and_desist_termination: "停止令终止", records_disposition_case: "档案处置案件",
      appellate_judgment_reversal_remand: "程序裁决，撤销并发回",
      court_entered_consent_decree: "法院签发同意令", consent_order_amendment: "同意令修订"
    };
    var statuses = {
      final_for_this_provision: "该条款的认定已终局",
      issued_before_adjudication: "文件载明未经裁判认定",
      fine_reduced_in_judgment: "该判决所列调减金额",
      ordered_by_consent: "经同意发布", penalty_assessed_by_consent: "经同意作出罚款决定",
      order_terminated: "对应停止令已终止", founded_records_case: "档案管理机关认定有依据", records_case_closed: "已结案",
      reversed_and_remanded: "撤销并发回",
      consent_decree_ordered_by_court: "法院签发同意令", no_admission_of_liability: "未承认责任"
    };
    var labels = {
      issuer: "签发机关", subject_legal_name: "法律主体", merits_status: "事实认定状态",
      disposition_status_at_event: "文件载明的处分状态", conduct_from: "行为起始月",
      conduct_through: "行为结束月", context_period_literal: "文件记载的背景期间",
      decision_issued_on: "决定日期", judgment_docket_issue_day: "法院案卷签发日",
      finality_reported_on: "终局确认公开日",
      regulatory_effective_on: "生效日", termination_on: "终止日", published_notice_on: "公告日",
      conduct_summary: "原件记载事项", case_closed_on: "结案日", historical_incident_on: "事件日期",
      records_affected: "涉及记录数", record_digitization_year: "数字化年份"
    };
    function refs(urls) {
      return (urls || []).filter(validLink).map(function (url, index) {
        return ' <a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">原件' +
          (urls.length > 1 ? ' ' + esc(index + 1) : '') + '</a>';
      }).join("");
    }
    return '<details class="zga-regulatory-sources"><summary>已核对的监管原件（' + esc(facts.length) +
      ' 条）</summary><ol>' + facts.map(function (fact) {
        var sources = fact.sources || {};
        var title = kinds[fact.event_kind] + " · " + fact.case_id;
        if (fact.operative_section) title += " · " + fact.operative_section;
        var items = Object.keys(labels).filter(function (key) {
          return fact[key] != null;
        }).map(function (key) {
          var label = key === "decision_issued_on" && fact.event_kind === "appellate_judgment_reversal_remand" ?
            "裁判文书日期" : labels[key];
          return '<li>' + esc(label) + ' ' + esc(statuses[fact[key]] || fact[key]) +
            refs(sources[key]) + '</li>';
        });
        if (fact.penalty_amount != null && fact.penalty_currency) {
          items.push('<li>文件列明罚款 ' + esc(Number(fact.penalty_amount).toLocaleString("en-US")) +
            ' ' + esc(fact.penalty_currency) + refs(sources.penalty_amount) + '</li>');
        }
        return '<li><strong>' + esc(title) + '</strong>' + refs(sources.operative_section || sources.case_id) +
          '<ul>' + items.join("") + '</ul></li>';
      }).join("") + '</ol></details>';
  }

  function legalEntitySources(def, ktId, raw) {
    var profiles = raw.organization_profiles;
    var entry = profiles && profiles.legal_entity_observations && profiles.legal_entity_observations[String(ktId)];
    if (def.code !== "T01" || !entry || !validLink(entry.url)) return "";
    var labels = {
      legal_entity_name: "法律主体",
      trading_or_operating_name: "对外使用名称",
      legal_entity_creation_day: "法人创建日期（GLEIF）",
      registry_number: "州登记编号",
      lei: "LEI"
    };
    var items = Object.keys(labels).map(function (key) {
      return '<li data-field="' + esc(key) + '">' + esc(labels[key]) + ' ' + esc(entry[key]) + '</li>';
    }).join("");
    return '<details class="zga-regulatory-sources zga-legal-entity-sources"><summary>法人身份与创建记录</summary><ul>' +
      items + '</ul><p><a href="' + esc(entry.url) +
      '" target="_blank" rel="noopener noreferrer">GLEIF 原件</a></p></details>';
  }

  function historicalOwnershipSources(def, ktId, raw) {
    var dataset = raw.ownership_disclosures;
    var history = dataset && dataset.historical_affiliations && dataset.historical_affiliations[String(ktId)];
    if (def.code !== "T12" || !history) return "";
    var filing = history.filing;
    var registry = history.registry;
    if (!filing || !registry || filing.relation !== "direct_control" || registry.status !== "deregistered" ||
        !validLink(filing.url) || !validLink(registry.search_url)) return "";
    function datum(key, label, value) {
      return '<li data-field="' + esc(key) + '">' + esc(label) + ' ' + esc(value) + '</li>';
    }
    function source(url, label) {
      return '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(label) + '</a>';
    }
    return '<details class="zga-historical-ownership"><summary>历史产权与登记原始证据</summary>' +
      '<p>财年申报记载历史控制关系，法人登记另载清算和注销日期。</p>' +
      '<ol><li><strong>IRS FY2025 申报</strong> ' + source(filing.url, "IRS 申报原件") + '<ul>' +
      datum("issuer", "申报主体", filing.issuer) +
      datum("reported_entity", "申报所列机构", filing.entity) +
      datum("historical_relation", "申报所列关系", "直接控制") +
      datum("period_end", "申报期末", filing.period_end) +
      '</ul></li><li><strong>波兰 KRS 法人登记</strong> ' + source(registry.search_url, "官方 KRS 查询") + '<ul>' +
      datum("registry_entity", "登记名称", registry.entity) +
      datum("registry_number", "KRS 编号", registry.number) +
      datum("registry_status", "登记状态", "已注销") +
      datum("liquidation_registered", "清算登记日", registry.liquidation_registered) +
      datum("removal_recorded", "注销登记日", registry.removal_recorded) +
      datum("removal_effective", "注销生效日", registry.removal_effective) +
      '</ul></li></ol></details>';
  }



  function governancePolicySources(def, ktId, raw) {
    var policy = raw.policy_findings;
    var filings = policy && policy.governance_filings && policy.governance_filings[String(ktId)];
    if (def.code !== "T02" || !filings || !filings.length) return "";
    var labels = {
      return_review: "税表报送前审核",
      conflict_governance: "书面利益冲突政策、年度申报与监督执行",
      written_whistleblower_policy: "书面举报人政策",
      written_document_retention_policy: "书面记录保留政策",
      public_disclosure: "应请求公开查阅治理文件"
    };
    return '<details class="zga-governance-filings"><summary>治理制度申报原件</summary>' +
      filings.filter(function (filing) { return validLink(filing.url); }).map(function (filing) {
        var items = filing.categories.map(function (key) {
          return '<li>' + esc(labels[key]) + '</li>';
        }).join("");
        return '<p>Form 990 Part VI · 机构自报 · 申报期间 ' + esc(filing.period_start) + ' 至 ' +
          esc(filing.period_end) + ' <a href="' + esc(filing.url) +
          '" target="_blank" rel="noopener noreferrer">IRS 原件</a></p><ul>' + items + '</ul>';
      }).join("") + '</details>';
  }

  function verificationPanel(def, ktId) {
    var review = verifiedCell(ktId, def.code);
    if (!review) return "";
    var status = {
      has_supported_rows: "已核验",
      filled: "已有来源记录",
      filled_with_open_fields: "已核验，仍有字段待补",
      evidence_without_confirmed_row: "已检查材料，尚无可入表记录",
      awaiting_applicability: "适用性待确认",
      not_applicable: "已核实不适用"
    }[review.status] || "待补充来源材料";
    if (review.verified && !review.shown) status = "已核验，当前无批准展示的记录";
    var open = (review.missing || []).map(function (name) { return resolveField(def, name).label; });
    var partial = (review.partial || []).map(function (name) { return resolveField(def, name).label; });
    var gaps = (open.length ? '<p>待补字段 ' + esc(open.join("、")) + '</p>' : '') +
      (partial.length ? '<p>部分记录待补 ' + esc(partial.join("、")) + '</p>' : '');
    var raw = archiveVerification().source_tables || {};
    var names = Object.keys(raw);
    var intakeTables = names.filter(function (name) { return !raw[name].by_ktid; });
    var typedTables = names.filter(function (name) { return raw[name].by_ktid; });
    function tableRows(tableNames) {
      return tableNames.map(function (name) {
        var table = raw[name];
        var count = table.by_ktid ? String(table.by_ktid[String(ktId)] || 0) + " 条（本机构）"
          : String(table.rows) + " 条（名单合计）";
        return '<li><code>' + esc(name) + '</code> · ' + esc(count) +
          (table.admitted == null ? '' : ' · ' + esc(table.admitted) + ' 条材料进入证据核查') +
          (table.columns ? '<br>字段 ' + esc(table.columns.join("、")) : '') + '</li>';
      }).join("");
    }
    var relevantTyped = typedTables.filter(function (name) {
      return raw[name].tabs.indexOf(def.code) >= 0;
    });
    var tables = names.length ? '<details><summary>查看采集源表</summary>' +
      (intakeTables.length ? '<p>原件采集归档 ' + esc(intakeTables.length) + ' 类</p><ul>' +
        tableRows(intakeTables) + '</ul>' : '') +
      (typedTables.length ? '<p>结构化原始观测 ' + esc(typedTables.length) + ' 类，本栏关联 ' +
        esc(relevantTyped.length) + ' 类</p>' : '') +
      (relevantTyped.length ? '<ul>' + tableRows(relevantTyped) + '</ul>' : '') + '</details>' : '';
    var sourceChecklist = (archiveVerification().collection_checklist || {})[String(ktId)] || [];
    var sourceStatus = {
      admitted_source_present: "有已归档原件",
      verified_visual_source_present: "图版已核验",
      awaiting_capture: "有入口，待采集",
      awaiting_alternative_source: "原入口访问受限，待补替代原件",
      awaiting_source_discovery: "待发现来源",
      awaiting_visual_review: "已归档，待读图",
      capture_unusable: "抓取结果不可用",
      discovery_context_only: "已有线索材料",
      not_applicable: "已核实不适用"
    };
    var intake = sourceChecklist.length ? '<details><summary>本机构采集清单（' + esc(sourceChecklist.length) +
      ' 类）</summary><ul>' + sourceChecklist.map(function (family) {
        var links = (family.sources || []).filter(validLink).map(function (url, i) {
          return '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">原件 ' + esc(i + 1) + '</a>';
        });
        var visibleLinks = links.slice(0, 3).join(" · ");
        var extraLinks = links.length > 3 ? '<details><summary>其余 ' + esc(links.length - 3) +
          ' 份原件</summary><div>' + links.slice(3).join(" · ") + '</div></details>' : '';
        return '<li><strong>' + esc(family.name) + '</strong> · ' + esc(sourceStatus[family.status] || "待核验") +
          ' · ' + esc(family.count) + ' 份可用原件' +
          (family.rendered ? ' · ' + esc(family.rendered) + ' 份浏览器快照' : '') +
          '<br>采集字段 ' + esc((family.fields || []).join("、")) +
          '<br>获取方式 ' + esc((family.methods || []).join("、")) +
          (visibleLinks ? '<br>' + visibleLinks : '') + extraLinks + '</li>';
      }).join("") + '</ul></details>' : '';
    var applicability = review.applicability || {};
    var authority = validLink(applicability.source)
      ? ' <a href="' + esc(applicability.source) + '" target="_blank" rel="noopener noreferrer">' +
        esc(applicability.authority || "法定依据") + '</a>' : '';
    var entitySource = validLink(applicability.entity_source)
      ? ' <a href="' + esc(applicability.entity_source) + '" target="_blank" rel="noopener noreferrer">主体身份原件</a>' : '';
    var systemSource = validLink(applicability.system_source)
      ? ' <a href="' + esc(applicability.system_source) + '" target="_blank" rel="noopener noreferrer">大学体系章程</a>' : '';
    var guidanceSource = validLink(applicability.guidance_source)
      ? ' <a href="' + esc(applicability.guidance_source) + '" target="_blank" rel="noopener noreferrer">登记机关说明</a>' : '';
    var legal = applicability.reason
      ? '<p>' + esc(applicability.reason) + authority + entitySource + systemSource + guidanceSource + '</p>' : '';
    var filingContext = review.filing_context || {};
    var filing = filingContext.reason && validLink(filingContext.source) ?
      '<p>' + esc(filingContext.reason) + ' <a href="' + esc(filingContext.source) +
      '" target="_blank" rel="noopener noreferrer">Form 990 申报原件</a></p>' : '';
    return '<aside class="zga-verification" aria-label="来源与核验">' +
      '<p><strong>' + esc(status) + '</strong> · 核验 ' + esc(review.verified) +
      ' 条 · 展示 ' + esc(review.shown) + ' 条 · 证据片段 ' + esc(review.passages) +
      ' 个 · 复核 ' + esc(review.reviewed) + ' 个</p>' + legal + filing + gaps + intake + tables +
      governancePolicySources(def, ktId, raw) + regulatorySources(def, ktId, raw) +
      historicalOwnershipSources(def, ktId, raw) + legalEntitySources(def, ktId, raw) + '</aside>';
  }

  function metaItem(label, value) {
    return '<div class="zga-meta-item"><dt>' + esc(label) + '</dt><dd>' + esc(value == null || value === "" ? "—" : value) + '</dd></div>';
  }

  function tabCount(ktId, def) {
    var cell = verifiedCell(ktId, def.code);
    var tables = cell ? verifiedDrafts : store.tables;
    var bucket = tables[String(ktId)];
    if (bucket && Array.isArray(bucket[def.code])) return bucket[def.code].length;
    if (Array.isArray(window[def.globalName])) return getRows(ktId, def.code).length;
    return cell && Number.isSafeInteger(cell.shown) ? cell.shown : "—";
  }

  function buildDetailHtml(inst, opts) {
    var name = inst && inst.name != null ? String(inst.name) : "未命名机构";
    var hardKt = inst && inst.kt_id != null ? inst.kt_id : currentKtId;
    var dataId = inst && inst.data_id != null ? inst.data_id : (inst && inst.archive_id != null ? inst.archive_id : "—");
    var created = inst && (inst.created_at || inst.createdAt) ? (inst.created_at || inst.createdAt) : "—";
    var nameTitle = inst && inst.name_en ? ' title="' + esc(inst.name_en) + '"' : "";

    var tabButtons = TABS.map(function (def) {
      var count = tabCount(currentKtId, def);
      var active = def.code === activeTab;
      return '<button type="button" role="tab" aria-selected="' + (active ? "true" : "false") + '" class="zga-tab' + (active ? " is-active" : "") + '" data-act="tab" data-tab="' + def.code + '">' +
        esc(def.label) + '<span class="zga-tab-count">' + count + '</span></button>';
    }).join("");

    var def = TAB_BY_CODE[activeTab] || TABS[0];
    var tabBody;
    if (opts.tabStatus === "loading") {
      tabBody = '<div class="zga-card zga-loading" role="status">正在加载所选子表…</div>';
    } else if (opts.tabStatus === "failed") {
      tabBody = '<div class="zga-card zga-error" role="alert"><p>所选子表加载失败。</p>' +
        '<button type="button" class="zga-btn zga-btn-primary" data-act="retry-tab">重新加载</button></div>';
    } else if (!tabAvailable(def)) {
      tabBody = '<div class="zga-card zga-loading" role="status">此快照尚未包含该栏目。</div>';
    } else {
      var rows = getRows(currentKtId, def.code);
      var entries = rowsWithKeys(rows);
      var pageData = paginate(entries, tabPages[def.code] || 1);
      tabPages[def.code] = pageData.page;
      tabBody =
          '<div class="zga-tab-toolbar">' +
            '<div class="zga-tab-title"><h2>' + esc(def.label) + '数据维护</h2><p>共 ' + pageData.total +
            (/^T0[2-5]$/.test(def.code) ? ' 条事项记录 · ' + rows.filter(function (row) { return row.risk_scope === "涉华"; }).length +
              ' 条有涉华依据</p></div>' : ' 条记录</p></div>') +
            '<div class="zga-toolbar-actions">' +
              '<button type="button" class="zga-btn" data-act="task-open" data-tab="' + def.code + '">下发数据更新任务</button>' +
              '<button type="button" class="zga-btn zga-btn-primary" data-act="add-row" data-code="' + def.code + '">+ 新增</button>' +
            '</div>' +
          '</div>' +
          verificationPanel(def, currentKtId) +
          buildDetailTable(def, pageData) +
          (pageData.total === 1 ? "" : buildPager(pageData, "detail"));
    }

    return '<div class="zga-page">' +
      '<div class="zga-breadcrumb">' +
        '<nav class="zga-crumbs" aria-label="面包屑"><a href="#/admin">机构档案</a><span class="zga-sep">/</span><a href="#/admin">机构列表</a><span class="zga-sep">/</span><span class="zga-current">' + esc(name) + '</span></nav>' +
        '<a class="zga-btn" href="#/admin">← 返回机构列表</a>' +
      '</div>' +
      '<section class="zga-card zga-detail-head">' +
        '<div class="zga-detail-title">' +
          '<div class="zga-archive-identity zga-cover-identity">' + institutionImage(hardKt, name) +
          '<h1' + nameTitle + '>' + (specialistNameHtml(hardKt, name) || esc(name)) + '</h1></div>' +
          '<button type="button" class="zga-btn" data-act="refresh-all">全部更新</button>' +
        '</div>' +
        '<dl class="zga-meta">' +
          metaItem("机构编号", hardKt) +
          metaItem("数据主键", dataId) +
          metaItem("创建时间", formatStamp(created, true)) +
        '</dl>' +
      '</section>' +
      '<section class="zga-card zga-tabs-card">' +
        '<div class="zga-tabs" role="tablist" aria-label="机构子表">' + tabButtons + '</div>' +
        '<div class="zga-tab-panel" role="tabpanel" aria-label="' + esc(def.label) + '">' +
          tabBody +
        '</div>' +
      '</section>' +
      '</div>';
  }

  function renderDetailView(opts) {
    var inst = getInstitution(currentKtId);
    updateShellCrumb();
    if (!inst) {
      mount('<div class="zga-page"><div class="zga-card zga-notfound"><h1>未找到机构</h1><p>机构编号 ' + esc(currentKtId) + ' 不在当前机构列表中。</p><a class="zga-btn zga-btn-primary" href="#/admin">返回机构列表</a></div></div>');
      return;
    }
    mount(buildDetailHtml(inst, opts));
  }

  /* ---------- 探索进度 ---------- */
  var RSI_SOURCE_LABELS = {
    event: "会议活动", funding_and_funds: "资助与基金", institution: "机构与官方账号",
    ownership_disclosure: "股权披露", policy_and_risk: "政策与风险",
    project_and_publication: "项目与出版", recruitment: "招聘",
    reviewed_clue: "历史线索", reviewed_news: "新闻舆情", reviewed_social: "社交媒体"
  };
  var RSI_ACTION_LABELS = {
    discover_primary_source: "查找一手来源", capture_registered_source: "采集已登记来源",
    find_alternative_source: "寻找替代原件", review_visual_source: "核验图版",
    find_primary_evidence_for_context: "沿线索核对一手原件",
    revisit_observed_fields: "从原件补提字段", extract_from_existing_source: "从原件补提字段",
    validate_applicability: "复核适用性", resolve_capture_failure: "检查采集失败"
  };

  function rsiNumber(value) {
    return Number.isSafeInteger(value) && value >= 0 ? value.toLocaleString("zh-CN") : "—";
  }

  function rsiSummarize(index, ids, auditedTabs) {
    auditedTabs = auditedTabs || snapshotTabs({ institutions: index });
    var total = { rows: 0, covered: 0, na: 0, missing: 0, complete: 0, gaps: 0 };
    var tabs = auditedTabs.map(function (tab) {
      var result = { tab: tab, rows: 0, covered: 0, na: 0, missing: 0, complete: 0, gaps: 0 };
      ids.forEach(function (id) {
        var cell = (index[id] || {})[tab.code] || {};
        if (cell.status === "not_applicable") {
          result.na++;
          return;
        }
        var missing = Array.isArray(cell.missing) ? cell.missing : [];
        var partial = Array.isArray(cell.partial) ? cell.partial : [];
        result.gaps += new Set(missing.concat(partial)).size;
        if (cell.verified > 0) {
          result.covered++;
          result.rows += cell.verified;
          if (Array.isArray(cell.missing) && Array.isArray(cell.partial) &&
              cell.missing.length === 0 && cell.partial.length === 0) result.complete++;
        } else {
          result.missing++;
        }
      });
      Object.keys(total).forEach(function (key) { total[key] += result[key]; });
      return result;
    });
    return { total: total, tabs: tabs };
  }

  function rsiTable(label, headings, rows) {
    var head = headings.map(function (name) { return '<th scope="col">' + esc(name) + '</th>'; }).join("");
    return '<div class="zga-table-wrap" tabindex="0" role="region" aria-label="' + esc(label) +
      '"><table class="zga-table zga-rsi-table"><thead><tr>' + head + '</tr></thead><tbody>' +
      rows.join("") + '</tbody></table></div>';
  }

  function rsiRow(name, cells) {
    return '<tr><th scope="row">' + name + '</th>' + cells.map(function (cell) {
      return '<td>' + cell + '</td>';
    }).join("") + '</tr>';
  }

  function rsiSection(id, label, body, description) {
    return '<section class="zga-card zga-rsi-section" aria-labelledby="' + id + '"><header><h2 id="' + id + '">' +
      esc(label) + '</h2>' + (description ? '<p>' + esc(description) + '</p>' : '') + '</header>' + body + '</section>';
  }

  function rsiInstitution(id, tab) {
    var roster = window.ZGCLAB_RSI_INSTITUTIONS;
    var institution = Array.isArray(roster) ? roster.find(function (item) {
      return String(item.kt_id) === String(id);
    }) : getInstitution(id);
    if (!institution) return esc(id);
    var tabQuery = tab ? "?tab=" + encodeURIComponent(tab) : "";
    return '<a href="#/admin/institutions/' + encodeURIComponent(String(id)) + tabQuery + '">' +
      esc(institution.name || id) + '</a>';
  }

  function rsiRoundHistory(rounds, institutionCount) {
    if (!rounds.length) {
      return rsiSection("rsi-rounds", "迭代记录", '<p class="zga-rsi-empty">此快照暂无轮次记录。</p>');
    }
    function change(current, previous) {
      if (!Number.isSafeInteger(current) || !Number.isSafeInteger(previous) || current === previous) return "";
      var delta = current - previous;
      return '<span class="zga-rsi-delta" aria-label="较上一轮 ' + delta + '">' +
        (delta > 0 ? "+" : "−") + rsiNumber(Math.abs(delta)) + '</span>';
    }
    var rows = rounds.map(function (round, i) {
      var prev = rounds[i - 1] || {};
      var tableCount = Number.isSafeInteger(round.table_count) && round.table_count > 0
        ? round.table_count : HISTORICAL_RSI_TAB_COUNT;
      var cells = institutionCount * tableCount;
      var missing = Number.isSafeInteger(round.covered_cells) && Number.isSafeInteger(round.not_applicable_cells)
        ? cells - round.covered_cells - round.not_applicable_cells : null;
      var numbers = [rsiNumber(round.rows) + change(round.rows, prev.rows),
        rsiNumber(round.source_documents) + change(round.source_documents, prev.source_documents), rsiNumber(round.new_source_count),
        rsiNumber(round.covered_cells) + change(round.covered_cells, prev.covered_cells),
        rsiNumber(round.not_applicable_cells), rsiNumber(missing),
        rsiNumber(round.priority_complete_cells) + change(round.priority_complete_cells, prev.priority_complete_cells),
        rsiNumber(round.field_receipts) + change(round.field_receipts, prev.field_receipts),
        rsiNumber(round.source_types) + " / " + rsiNumber(round.observation_types)];
      return rsiRow(esc(round.label || ("第 " + rsiNumber(round.round) + " 轮")), numbers);
    }).reverse();
    return rsiSection("rsi-rounds", "迭代记录", rsiTable("各轮覆盖与来源",
      ["轮次", "已核验记录", "归档材料", "本轮新材料", "有记录", "不适用", "空栏", "重点字段齐", "字段凭据", "归档类别 / 中间表"], rows),
      "变化量以相邻两轮已验证快照比较。");
  }

  function rsiLatestRound(round, sourceLabels) {
    if (!round) return "";
    var additions = (round.added_tabs || []).filter(function (item) {
      return TAB_BY_CODE[item.tab] && item.institutions > 0;
    }).map(function (item) {
      return esc(TAB_BY_CODE[item.tab].label) + " " + rsiNumber(item.institutions) + " 家";
    });
    var groups = (round.new_source_types || []).map(esc);
    var documents = (round.new_sources || []).map(function (item) {
      return '<li><span>' + esc(item.title) + '</span><small>' + rsiInstitution(item.ktid) + ' · ' +
        esc(sourceLabels[item.dataset] || item.dataset) + '</small></li>';
    });
    var lines = [
      Number.isSafeInteger(round.new_source_count) ? '<p>新增材料 <strong>' + rsiNumber(round.new_source_count) +
        '</strong> 份' + (groups.length ? " · " + groups.join("、") : "") + '</p>' : "",
      additions.length ? '<p>首次有记录 ' + additions.join("、") + '</p>' : "",
      documents.length ? '<ul class="zga-rsi-documents">' + documents.join("") + '</ul>' : ""
    ];
    return lines.some(Boolean)
      ? rsiSection("rsi-latest", (round.label || "最新一轮") + "进展",
        '<div class="zga-rsi-body">' + lines.join("") + '</div>') : "";
  }

  function rsiLayerDetails(archives, typed, labels) {
    var archiveItems = archives.map(function (entry) {
      return rsiRow(esc(labels[entry[0]] || entry[0]),
        [rsiNumber(entry[1].rows), rsiNumber(entry[1].admitted)]);
    });
    var typedItems = typed.map(function (entry) {
      var targets = (entry[1].tabs || []).filter(function (tab) { return TAB_BY_CODE[tab]; });
      return rsiRow(esc(entry[0]), [rsiNumber(entry[1].rows),
        esc(targets.map(function (tab) { return tab + " " + TAB_BY_CODE[tab].label; }).join("、") || "—")]);
    });
    var archiveTable = archiveItems.length ? '<details><summary>查看归档类别</summary>' +
      rsiTable("归档类别", ["来源", "归档记录", "进入核验"], archiveItems) + '</details>' : "";
    var typedTable = typedItems.length ? '<details><summary>查看中间表和关联交付表</summary>' +
      rsiTable("中间表和关联的交付表", ["中间表", "原始观测", "关联交付表"], typedItems) + '</details>' : "";
    return archiveTable + typedTable;
  }

  function rsiCollectionMatrix(counts, ids, families, labels) {
    if (!families.length || !ids.some(function (id) { return counts[id]; })) return "";
    var headings = ["机构"].concat(families.map(function (name) { return labels[name] || name; }));
    var rows = ids.map(function (id) {
      return rsiRow(rsiInstitution(id), families.map(function (key) { return rsiNumber((counts[id] || {})[key]); }));
    });
    return rsiSection("rsi-collection", "各机构采集量", '<details><summary>展开 ' + rsiNumber(ids.length) +
      ' 家机构的归档分布</summary>' + rsiTable("机构归档分布", headings, rows) + '</details>');
  }

  function rsiJobFieldRouting(counts) {
    var labels = [
      ["qualified_typed_field", "已有可回填字段"],
      ["inspect_exact_captured_detail", "已有岗位原页，待提取"],
      ["no_admitted_exact_detail", "待补采岗位原页"],
      ["no_single_posting_url", "现有链接为列表或缺岗位定位"],
      ["ambiguous_posting_key", "岗位编号重复，待核对"],
      ["conflicting_typed_values", "来源字段有冲突，待核对"],
      ["field_has_no_typed_mapping", "待建立字段映射"]
    ];
    var rows = labels.filter(function (item) {
      return Number.isSafeInteger(counts[item[0]]) && counts[item[0]] > 0;
    }).map(function (item) {
      return rsiRow(esc(item[1]), [rsiNumber(counts[item[0]])]);
    });
    return rows.length ? rsiSection("rsi-job-evidence", "招聘字段缺口与原件",
      rsiTable("招聘字段缺口与原件", ["原件情况", "岗位 × 字段"], rows),
      "同一个岗位缺多个字段时分别统计。") : "";
  }

  function rsiLineageDataset(dataset) {
    if (!Object.prototype.hasOwnProperty.call(RSI_SOURCE_LABELS, dataset.dataset)) return "";
    var rows = (dataset.tabs || []).filter(function (entry) {
      return TAB_BY_CODE[entry.tab] && entry.field_values > 0;
    }).map(function (entry) {
      var tab = TAB_BY_CODE[entry.tab];
      var names = (entry.field_names || []).map(function (name) {
        var field = tab.fields.find(function (item) { return item.key === name; });
        return '<li>' + (field ? esc(field.label) + ' ' : '') + '<code>' + esc(name) + '</code></li>';
      });
      return '<li><div class="zga-rsi-lineage-tab"><strong>' + esc(tab.code + " " + tab.label) +
        '</strong><span>' + rsiNumber(entry.field_values) + ' 个字段值 · ' +
        rsiNumber(entry.distinct_field_names) + ' 种字段</span></div>' +
        '<ul class="zga-rsi-lineage-fields">' + names.join("") + '</ul></li>';
    });
    var detail = rows.length ? '<ul class="zga-rsi-lineage-tabs">' + rows.join("") + '</ul>'
      : '<p class="zga-rsi-empty">暂未关联到已有凭据的交付字段。</p>';
    return '<details class="zga-rsi-lineage-source"><summary><strong>' +
      esc(RSI_SOURCE_LABELS[dataset.dataset]) + '</strong> <span>' +
      rsiNumber(dataset.registered_rows) + ' 条归档记录 · 支持 ' +
      rsiNumber(dataset.supported_field_values) + ' 个字段值</span></summary>' + detail + '</details>';
  }

  function rsiSourceFieldLineage(lineage) {
    if (!lineage || lineage.schema !== "zgclab.archive-source-field-lineage.v1" ||
        !Array.isArray(lineage.datasets) || !lineage.datasets.length || !lineage.population) return "";
    var pop = lineage.population;
    var totals = [
      ["已关联归档来源的字段值", pop.tracked_values_with_registered_evidence],
      ["暂无字段级凭据的字段值", pop.published_field_values_without_receipt],
      ["未定位到归档的凭据引用", pop.unresolved_references]
    ];
    var counts = '<dl class="zga-rsi-metrics zga-rsi-lineage-metrics">' + totals.map(function (item) {
      return '<div><dt>' + esc(item[0]) + '</dt><dd>' + rsiNumber(item[1]) + '</dd></div>';
    }).join("") + '</dl>';
    var legacy = ["reviewed_clue", "reviewed_news", "reviewed_social"].map(function (key) {
      return lineage.datasets.find(function (item) { return item.dataset === key; });
    }).filter(Boolean).map(rsiLineageDataset);
    var other = lineage.datasets.filter(function (item) {
      return !["reviewed_clue", "reviewed_news", "reviewed_social"].includes(item.dataset);
    }).map(rsiLineageDataset).filter(Boolean);
    var archiveDetails = other.length ? '<details class="zga-rsi-lineage-other"><summary>其他 ' +
      rsiNumber(other.length) + ' 类归档来源</summary>' + other.join("") + '</details>' : "";
    return rsiSection("rsi-source-field-lineage", "来源支持了哪些交付字段", counts +
      legacy.join("") + archiveDetails,
      "按栏目查看各类来源支持了哪些字段。一个字段值可由多类来源支持，各类计数可能重叠。");
  }

  function rsiPlannedSources(plans) {
    if (!plans.length) return "";
    var rows = plans.map(function (item) {
      return rsiRow(esc(item.label || item.family), [
        esc(RSI_ACTION_LABELS[item.action] || item.action), rsiNumber(item.institutions), rsiNumber(item.first_row_tables)
      ]);
    });
    return rsiSection("rsi-next", "后续采集重点",
      rsiTable("后续采集重点", ["来源类别", "下一步", "涉及机构", "待首次入表的机构 × 栏目"], rows));
  }

  function rsiColdStartQa(summary) {
    if (!summary || summary.schema !== "zgclab.rsi-cold-start-qa.v1") return "";
    var failures = summary.failure_counts;
    var metrics = [
      ["已完成的机构", rsiNumber(summary.verified) + " / " + rsiNumber(summary.attempted)],
      ["有记录的机构 × 栏目", rsiNumber(summary.cells_with_rows) + " / " + rsiNumber(summary.cells_checked)],
      ["生成的核验记录", rsiNumber(summary.accepted_rows)]
    ];
    var body = '<dl class="zga-rsi-metrics">' + metrics.map(function (metric) {
      return '<div><dt>' + metric[0] + '</dt><dd>' + metric[1] + '</dd></div>';
    }).join("") + '</dl>';
    if (summary.incomplete) {
      var reasons = [["robots 规则拒绝", failures.robots_excluded], ["HTTP 访问失败", failures.http_access_error],
        ["仅取得不可用原件", failures.no_usable_original]];
      body += rsiTable("未完成原因", ["原因", "机构数"], reasons.filter(function (reason) {
        return reason[1] > 0;
      }).map(function (reason) {
        return rsiRow(reason[0], [rsiNumber(reason[1])]);
      }));
    }
    if (summary.no_row_intake) {
      var intake = summary.no_row_intake.counts;
      var intakeRows = [
        ["同类来源已准入", intake.targeted_family_admitted],
        ["仅有同类来源线索", intake.targeted_family_lead_only],
        ["未取得对应类别原件", intake.no_targeted_family_original],
        ["机构材料待核具体字段", intake.broad_organization_source]
      ];
      body += rsiTable("有候选材料但未形成记录的栏目（" + rsiNumber(summary.evidence_without_confirmed_row) + " 个）",
        ["来源状态", "栏目数"], intakeRows.map(function (row) {
          return rsiRow(row[0], [rsiNumber(row[1])]);
        }));
      body += '<p class="zga-muted">按采集材料的来源类别统计。每个字段仍需独立核对原件和机构归属。</p>';
    }
    if (summary.targeted_validation) {
      var trials = summary.targeted_validation;
      var trialRows = [
        ["官方登记并表关系（T12）", rsiNumber(trials.registry_rows) + " 条并表记录，" +
          rsiNumber(trials.registry_priority_fields) + " 个重点字段逐条有据；该次验证共覆盖 " +
          rsiNumber(trials.registry_covered_tabs) + " 个栏目"],
        ["法定股东适用性（T10）", rsiNumber(trials.statutory_reused_cells) +
          " 个栏目已复用法定凭据判为不适用"],
        ["发行人股东披露（T10）", rsiNumber(trials.proxy_direct_sources) + " 份发行人原件支持首次入表 " +
          rsiNumber(trials.proxy_rows) + " 条"]
      ];
      body += '<details><summary>独立复用验收</summary><p class="zga-muted">三项独立验证结果，单独列示。</p>' +
        rsiTable("独立复用验收", ["验证内容", "结果"], trialRows.map(function (row) {
          return rsiRow(row[0], [row[1]]);
        })) + "</details>";
    }
    return rsiSection("rsi-cold-start-qa", "冷启动复用验证", body,
      "从核验过的官网入口独立运行，使用零条历史资料。栏目分母只统计完成验证的机构。");
  }

  function rsiAuthorityCatalogTrial(trial) {
    if (!trial || !Array.isArray(trial.institutions)) return "";
    var rows = trial.institutions.map(function (item) {
      return rsiRow(rsiInstitution(String(item.ktid)), [
        rsiNumber(item.direct_originals), rsiNumber(item.reviewed_candidates),
        rsiNumber(item.projected_rows), rsiNumber(item.before_t02) + " → " + rsiNumber(item.after_t02)
      ]);
    });
    return rsiSection("rsi-authority-catalog", "官方裁决目录复跑",
      rsiTable("纽约州税务上诉审裁庭目录", ["机构", "取得原件", "复核候选", "入表记录", "T02 复跑前后"], rows),
      "同一核准官网和零历史基线。目录条目仅用于发现，入表依据为裁决原件和两次独立复核。");
  }

  function rsiEpaDocketTrial(trial) {
    if (!trial || !Array.isArray(trial.institutions)) return "";
    var rows = trial.institutions.map(function (item) {
      return rsiRow(rsiInstitution(String(item.ktid)), [
        rsiNumber(item.docket_matches), rsiNumber(item.direct_orders), rsiNumber(item.disposition_rows),
        item.cold_start_verified ? "已完成" : "仅案卷来源验收"
      ]);
    });
    return rsiSection("rsi-epa-dockets", "EPA 行政案卷试跑",
      rsiTable("EPA 行政案卷试跑", ["机构", "目录匹配", "已核对原件", "结构化处置", "冷启动"], rows),
      "案卷作为独立来源归档。和解、指控和后续修订保留原始程序口径，处置记录计入原始观测表。");
  }

  function rsiRegulatoryAutomation(proof) {
    if (!proof || !Array.isArray(proof.court) || !Array.isArray(proof.ocr)) return "";
    var court = proof.court.map(function (row) {
      return rsiRow(rsiInstitution(String(row.ktid)), [rsiNumber(row.originals),
        rsiNumber(row.before_t02) + " → " + rsiNumber(row.after_t02)]);
    });
    var ocr = proof.ocr.map(function (row) {
      return rsiRow(rsiInstitution(String(row.ktid)), [rsiNumber(row.scanned), rsiNumber(row.observations)]);
    });
    return rsiSection("rsi-regulatory-automation", "监管原件自动处理",
      rsiTable("法院包自动发现", ["机构", "判决原件", "冷启动职能风险前后"], court) +
      rsiTable("扫描件回放", ["机构", "扫描原件", "生成处置观测"], ocr),
      "按核准名册定位法院包。扫描件按固定页数上限读取，每条字段保留页号和 OCR 位置。");
  }

  function rsiIndependentDirectoryTrial(proof) {
    if (!proof || !Array.isArray(proof.institutions)) return "";
    function outcome(before, after, key) {
      return (before ? rsiNumber(before[key]) : "未完成") + " → " +
        (after ? rsiNumber(after[key]) : "未完成");
    }
    var rows = proof.institutions.map(function (row) {
      return rsiRow(rsiInstitution(String(row.ktid)), [
        rsiNumber(row.direct_originals), rsiNumber(row.leads),
        outcome(row.before, row.after, "source_originals"),
        outcome(row.before, row.after, "covered_cells"),
        outcome(row.before, row.after, "field_receipts")
      ]);
    });
    return rsiSection("rsi-independent-directory-trial", "公开目录冷启动复测",
      rsiTable("公开目录冷启动复测", ["机构", "目录原件", "目录线索", "合格来源前后", "有数据子表前后", "有据字段前后"], rows),
      "同一批机构、同一官网入口，使用零条历史资料。前后两次为独立试跑，正式档案按上方覆盖统计。");
  }

  function rsiNewsroomTrial(proof) {
    if (!proof || !Array.isArray(proof.institutions)) return "";
    var labels = Object.fromEntries(TABS.map(function (tab) { return [tab.code, tab.label]; }));
    var rows = proof.institutions.map(function (row) {
      return rsiRow(rsiInstitution(String(row.ktid)), [
        rsiNumber(row.feeds), rsiNumber(row.originals),
        row.status === "verified" ? rsiNumber(row.business_rows) : "未完成",
        rsiNumber(row.field_receipts),
        row.tabs.length ? esc(row.tabs.map(function (tab) { return labels[tab] || tab; }).join("、")) : "—"
      ]);
    });
    return rsiSection("rsi-newsroom-trial", "官方新闻订阅复测",
      rsiTable("官方新闻订阅复测", ["机构", "订阅", "新闻原件", "原件支持的试跑记录", "字段凭据", "子表"], rows),
      "从已批准的机构域名发现官方新闻订阅。采集原件和入表结果分别统计。");
  }


  function rsiOnboardingAutomation(proof) {
    if (!proof || !Array.isArray(proof.institutions)) return "";
    var statuses = {
      improved: "采用第二轮",
      regression: "发现字段回退，已保留首轮",
      no_additional_receipted_fields: "未增加字段凭据，已保留首轮",
      incomplete: "补采未完成，已保留首轮"
    };
    var rows = proof.institutions.map(function (row) {
      return rsiRow(rsiInstitution(String(row.ktid)), [
        rsiNumber(row.tables[0]) + " → " + rsiNumber(row.tables[1]),
        rsiNumber(row.receipts[0]) + " → " + rsiNumber(row.receipts[1]),
        esc(statuses[row.status] || "已保留首轮")
      ]);
    });
    return rsiSection("rsi-onboarding-automation", "新增机构自动化试跑",
      rsiTable("新增机构自动化试跑", ["机构", "首轮 → 补采（15 张表）", "首轮 → 补采（字段凭据）", "采用结果"], rows),
      "用批准名单和官网从零历史资料启动。系统发现来源、填表并根据字段缺口补采一次。");
  }

  function rsiMergerOnboarding(proof) {
    if (!proof) return "";
    var identity = {
      issuer_website_proxy: "官网委托书与 SEC 登记核对一致",
      issuer_website_annual: "官网 10-K 年报与 SEC 登记核对一致"
    };
    var rows = (Array.isArray(proof) ? proof : [proof]).map(function (item) {
      return rsiRow(rsiInstitution(String(item.ktid)), [
        esc(identity[item.identity_basis]),
        rsiNumber(item.candidates),
        "未发现符合条件的决定",
        rsiNumber(item.delivery_tables)
      ]);
    });
    return rsiSection("rsi-eu-merger-onboarding", "欧盟并购来源自动化试跑",
      rsiTable("欧盟并购来源自动化试跑", ["机构", "法人核验", "候选决定", "查询结果", "已验证交付子表"], rows),
      "SEC 目录不可用时，流程用官网申报材料与 SEC 原始登记核对法人，再查同一份欧委会案件库。");
  }

  function rsiFundingAutomation(proof) {
    if (!proof || !Number.isSafeInteger(proof.ktid) || !Number.isSafeInteger(proof.originals)) return "";
    var rows = [rsiRow(rsiInstitution(String(proof.ktid)), [
      rsiNumber(proof.before_t11) + " → " + rsiNumber(proof.after_t11),
      rsiNumber(proof.originals), rsiNumber(proof.field_receipts)
    ])];
    var description = "从机构官网核对登记身份，再从 USAspending 获取机构作为直接受款人的援助记录。";
    if (Number.isSafeInteger(proof.pages_checked)) {
      description += "本轮已核验 " + rsiNumber(proof.pages_checked) + " 页。";
      if (proof.more_pages) description += "目录还有后续结果。";
    }
    if (proof.baseline_student_aid) description += "旧试跑记录来自官网的学生资助信息。";
    if (proof.has_obligation_amount) description += "金额按美元累计义务金额填报，实际支出另计。";
    return rsiSection("rsi-funding-automation", "联邦资助自动化试跑",
      rsiTable("联邦资助自动化试跑", ["机构", "T11 旧试跑记录 → 本轮直接援助", "核验资助原件", "原件支持的字段凭据"], rows),
      description);
  }

  function rsiFieldCoverage(snapshot, auditedTabs) {
    var matrix = snapshot.field_coverage;
    if (!matrix) return "";
    var body = auditedTabs.map(function (tab) {
      var data = matrix[tab.code];
      if (!data) return "";
      var displayed = tab.fields.concat(tab.columns.map(function (key) { return resolveField(tab, key); }),
        Object.values(supplementalFieldDefinitions(tab) || {}));
      var keys = Array.from(new Map(displayed.map(function (field) { return [field.key, field]; })).values());
      var fields = keys.filter(function (field) {
        return !["kt_id","source_url","source_urls","confidence"].includes(field.key);
      });
      var rows = fields.map(function (field) {
        var n = data.fields[field.key] || 0;
        var institutions = data.institutions_by_field ? data.institutions_by_field[field.key] || 0 : null;
        return rsiRow(esc(field.label), [rsiNumber(n), rsiNumber(data.rows - n), rsiNumber(institutions)]);
      });
      return '<details><summary>' + esc(tab.label) + " · " + rsiNumber(data.rows) +
        " 条</summary>" + rsiTable(tab.label + "字段覆盖", ["字段","有值记录","空白或未披露","有值机构"], rows) + "</details>";
    }).join("");
    return rsiSection("rsi-field-coverage", "字段覆盖明细", body,
      "每栏按已展示的记录统计。有值机构按机构去重，每家机构至少有一条记录在该字段有值。");
  }

  function renderRsiView() {
    updateShellCrumb();
    var snapshot = window.ZGCLAB_RSI_VERIFIED || archiveVerification();
    var index = snapshot.institutions || {};
    var ids = Object.keys(index).sort(function (a, b) { return Number(a) - Number(b); });
    var progress = snapshot.rsi_progress || {};
    var rounds = Array.isArray(progress.rounds) ? progress.rounds : [];
    var labels = Object.assign({}, RSI_SOURCE_LABELS, progress.source_labels);
    var auditedTabs = snapshotTabs(snapshot);
    var html = '<div class="zga-page zga-rsi"><div class="zga-page-head"><div><h1>探索进度</h1>' +
      (ids.length ? '<p>' + rsiNumber(ids.length) + ' 家机构 · ' + rsiNumber(ids.length * auditedTabs.length) +
        ' 个机构 × 栏目</p>' : '') +
      '</div><a class="zga-btn zga-btn-sm" href="#/admin/institutions">机构档案</a></div>';
    if (!ids.length) {
      mount(html + '<section class="zga-card zga-rsi-section"><p class="zga-rsi-empty">此快照暂无已验证的机构档案进度。</p></section></div>');
      return;
    }
    var coverage = rsiSummarize(index, ids, auditedTabs);
    var total = coverage.total;
    var sources = Object.entries(snapshot.source_tables || {});
    function isTyped(entry) { return entry[1].typed === true || Boolean(entry[1].by_ktid); }
    var archives = sources.filter(function (entry) { return !isTyped(entry); });
    var typed = sources.filter(isTyped);
    function sourceRows(entries) {
      return entries.length ? entries.reduce(function (sum, entry) { return sum + entry[1].rows; }, 0) : null;
    }
    function stage(label, n, unit, count, countUnit) {
      return '<li><span>' + label + '</span><strong>' + rsiNumber(n) + ' <small>' + unit + '</small></strong>' +
        '<small>' + rsiNumber(count) + ' ' + countUnit + '</small></li>';
    }
    var chain = '<ol class="zga-rsi-chain">' +
      stage("原件采集归档", archives.length || null, "类", sourceRows(archives), "条归档记录") +
      stage("结构化中间表", typed.length || null, "张", sourceRows(typed), "条原始观测") +
      stage("交付子表", auditedTabs.length, "张", total.rows, "条已核验记录") + '</ol>';
    var kpis = [["有记录", total.covered], ["已核实不适用", total.na], ["空栏", total.missing],
      ["各行重点字段齐", total.complete]];
    var measures = '<dl class="zga-rsi-metrics">' + kpis.map(function (item) {
      return '<div><dt>' + item[0] + '</dt><dd>' + rsiNumber(item[1]) + '</dd></div>';
    }).join("") + '</dl>';
    var showGaps = progress.priority_field_gaps === total.gaps;
    var coverageHeadings = ["交付栏", "已核验记录", "有记录", "不适用", "空栏", "各行重点字段齐"];
    if (showGaps) coverageHeadings.push("重点字段待补");
    var tabRows = coverage.tabs.map(function (item) {
      var cells = [item.rows, item.covered, item.na, item.missing, item.complete];
      if (showGaps) cells.push(item.gaps);
      return rsiRow('<span class="zga-rsi-code">' + item.tab.code + '</span> ' + esc(item.tab.label),
        cells.map(rsiNumber));
    });
    html += rsiSection("rsi-chain", "从采集到交付", chain + rsiLayerDetails(archives, typed, labels));
    var extensions = Array.isArray(snapshot.source_extensions) ? snapshot.source_extensions : [];
    if (extensions.length) {
      html += rsiSection("rsi-source-extensions", "新增采集来源",
        rsiTable("新增来源与映射", ["资料类型", "已匹配记录", "机构数", "填写栏目"],
          extensions.map(function (item) {
            var tab = TAB_BY_CODE[item.tab];
            return rsiRow(esc(item.label), [rsiNumber(item.records), rsiNumber(item.institutions),
              esc(tab ? tab.label : item.tab)]);
          })));
    }
    var originalThree = Array.isArray(snapshot.original_three_mappings) ? snapshot.original_three_mappings : [];
    if (originalThree.length) {
      html += rsiSection("rsi-original-three", "原始三表填充结果",
        rsiTable("舆情、线索、社媒到交付栏目", ["原始表", "填写栏目", "入表记录", "机构数"],
          originalThree.map(function (item) {
            var tab = TAB_BY_CODE[item.tab];
            return rsiRow(esc(item.channel), [esc(tab ? tab.label : item.tab), rsiNumber(item.rows),
              rsiNumber(item.institutions)]);
          })), "同一记录使用多个原始表时，各来源分别计数。");
    }
    var fieldCoverage = snapshot.field_coverage || {};
    var extraRoutes = [
      ["T16", "一项机构变更或正式公告",
        "舆情标题和正文、线索原文链接、官方账号公告",
        "识别机构、事项类型、发生时间和公告时间",
        "登记号、生效日和申报日期来自登记记录或法定申报"],
      ["T17", "一个指标、一个报告期间和一种口径",
        "舆情财报报道、线索中的财报链接、官方账号发布帖",
        "提取指标、数值、单位和报告期，区分期末余额与期间累计",
        "从财报附表取得原列单位和合并范围"],
      ["T18", "一笔授予、合同或付款披露",
        "舆情授予报道、线索中的资助或合同链接、官方账号授予公告",
        "提取双方、项目、金额、币种和期间，区分授予、义务额和实际支出",
        "从正式授予或付款记录取得授予编号和金额口径"],
      ["T19", "一项独立发布的研究成果",
        "舆情发布报道、线索中链接的作品、官方账号成果发布帖",
        "提取题名、作者、类型和日期，从正文生成中文摘要",
        "从成果库或出版页取得 DOI、发表载体和正式发表日期"],
      ["T20", "一场会议中的一个分场",
        "舆情活动报道、线索中的议程链接、官方账号活动帖或附件",
        "提取分场名称、日期、起止时间和时区",
        "从主办方议程页或 PDF 提取分场，逐场时间按原件填写"]
    ].filter(function (route) {
      return Number.isInteger((fieldCoverage[route[0]] || {}).original_linked_rows);
    });
    if (extraRoutes.length) {
      var customerQuestions = {
        T16: ["机构何时发生了更名、改组或其他正式变更？", ["event_date", "effective_date"]],
        T17: ["机构规模如何变化？哪些数字可以按同一口径比较？", ["unit", "period_end"]],
        T18: ["谁给谁提供了资助或合同？金额、币种和对应期间是什么？", ["amount", "period"]],
        T19: ["机构发布了哪些报告、论文或政策简报？何时发表？", ["published_date", "authors"]],
        T20: ["活动有哪些分场？各分场何时开始和结束？", ["start_time", "end_time"]]
      };
      var customerView = rsiTable("新增五表档案示例", ["栏目", "客户可以查什么", "示例档案", "关键字段有值"],
        extraRoutes.map(function (route) {
          var code = route[0];
          var definition = TAB_BY_CODE[code];
          var counts = fieldCoverage[code];
          var question = customerQuestions[code];
          var bestId = null;
          var bestCount = 0;
          ids.forEach(function (id) {
            var n = ((index[id] || {})[code] || {}).verified || 0;
            if (n > bestCount) {
              bestId = id;
              bestCount = n;
            }
          });
          var fields = question[1].map(function (key) {
            return esc(resolveField(definition, key).label) + " " +
              rsiNumber(counts.fields[key] || 0) + " / " + rsiNumber(counts.rows);
          });
          return rsiRow(esc(definition.label), [esc(question[0]),
            bestId ? rsiInstitution(bestId, code) + " · " + rsiNumber(bestCount) + " 条" : "—",
            fields.join("<br>")]);
        }));
      var sourceFields = [
        ["舆情表", "title_cn、title_en、summary_cn、summary_en、content、content_cn",
          "url、publish_source、publish_time"],
        ["线索表", "clue_title、clue_summary、original_content、chinese_trans",
          "original_url、report_path、publish_subject、publish_time"],
        ["社媒表", "title、original_content、chinese_translation",
          "content_url、source_url、attachment_urls、media_urls、account_id、publish_time"]
      ];
      var fieldRoutes = [
        ["T16",
          "从舆情标题和正文识别更名、设立、合并或章程变化",
          "用线索的发布主体和正文确认是哪家机构，沿原文地址查登记",
          "从机构账号的发布正文或附件提取变更事项",
          "机构名称、事项类型、事项名称、公告日期",
          "登记号、实际生效日与登记机关"],
        ["T17",
          "从财报报道正文提取带报告期和币种的指标",
          "沿线索原文地址读取财报附表及原有计量单位",
          "从财报发布帖及附件定位报告期与指标",
          "指标名称、金额或数量、单位、报告期间",
          "合并范围、财报原列单位与比较口径"],
        ["T18",
          "从授予或合同报道提取交易双方和对应项目",
          "沿线索原文地址或存证定位授予、合同及付款原件",
          "从授予公告帖正文或附件提取交易对象及披露金额",
          "授予方、接收方、项目、金额、币种、交易类别",
          "交易编号，区分签约金额、承诺金额和实付金额"],
        ["T19",
          "从发布报道的标题、正文和链接定位作品页",
          "从原文链接定位成果页，并从作品正文提取或翻译摘要",
          "从成果发布帖、作品链接或附件定位独立成果",
          "作品题名、类型、作者、发布日期、中文摘要",
          "作者署名、正式发表日期、DOI 和发表载体"],
        ["T20",
          "从活动报道定位主办方、母活动和议程链接",
          "沿线索原文链接或存证读取议程、议程 PDF 或分场页",
          "从活动帖正文、媒体或附件定位分场排期",
          "母活动、分场标题、日期、开场时间",
          "分场结束时间、时区与排期版本"]
      ];
      var lineage = rsiTable("按原始表看新增五表字段",
        ["交付表", "舆情表取什么", "线索表取什么", "社媒表取什么", "可提取字段", "优先回采原件的字段", "三表已覆盖机构"],
        fieldRoutes.map(function (route) {
          var code = route[0];
          var counts = fieldCoverage[code];
          var institutions = counts.original_linked_institutions;
          return rsiRow(esc(code + " " + TAB_BY_CODE[code].label),
            route.slice(1).map(esc).concat(
              Number.isInteger(institutions) ? rsiNumber(institutions) + " / " + rsiNumber(ids.length) : "—"));
        }));
      var linkedTotal = extraRoutes.reduce(function (sum, route) {
        return sum + fieldCoverage[route[0]].original_linked_rows;
      }, 0);
      var extensionTotal = extraRoutes.reduce(function (sum, route) {
        return sum + fieldCoverage[route[0]].rows;
      }, 0);
      var sourceResults = rsiTable("三张原始表的实际入表覆盖",
        ["交付表", "舆情表", "线索表", "社媒表", "未关联三表", "合计"],
        extraRoutes.map(function (route) {
          var code = route[0];
          var counts = fieldCoverage[code];
          var channels = sourceFields.map(function (source) {
            var item = originalThree.find(function (entry) {
              return entry.tab === code && entry.channel === source[0];
            });
            if (!item) return "0 条 · 0 家";
            var example = item.example_kt_id ? "<br>" + rsiInstitution(item.example_kt_id, code) : "";
            return rsiNumber(item.rows) + " 条 · " + rsiNumber(item.institutions) + " 家" + example;
          });
          return rsiRow(esc(code + " " + TAB_BY_CODE[code].label), channels.concat([
            rsiNumber(counts.rows - counts.original_linked_rows) + " 条", rsiNumber(counts.rows) + " 条"
          ]));
        }));
      var sourceMap = rsiTable("原始三表字段入口", ["原始表", "用于提取的字段", "追溯及补采字段"],
        sourceFields.map(function (row) {
          return rsiRow(esc(row[0]), [esc(row[1]), esc(row[2])]);
        }));
      var routeSummary = '<p>新增五表共 <strong>' + rsiNumber(extensionTotal) +
        '</strong> 条，其中 <strong>' + rsiNumber(linkedTotal) +
        '</strong> 条关联原始三表，另有 <strong>' + rsiNumber(extensionTotal - linkedTotal) +
        '</strong> 条未关联这三张表。</p>';
      var sourceRules = '<p>三张原始表统一按机构编号（kt_id）归档。先通过标题和正文识别事项类型，再按原文链接回采财报、授予记录、出版页或议程。发现时间、采集时间及发帖时间各自保留，业务日期按材料披露填写。财务和资助金额沿用原件的币种、期间及口径。</p>' +
        '<p>当前构建可自动读取已提取的批次并生成五张子表。新单位从原始记录自动识别候选、回采原件与提取字段的覆盖，仍按来源类型逐步验证。</p>';
      html += rsiSection("rsi-original-five-design", "原始三表如何生成新增五表",
        routeSummary + customerView + sourceResults +
        '<p>每格统计已入表记录和涉及的机构。样例链接打开相应机构档案。同一记录可关联多张原始表，合计按记录去重。0 条表示本批次尚无该路径的入表记录。</p>' +
        sourceMap + lineage + sourceRules +
        rsiTable("新增五表的取数规则", ["交付表", "三表入口与记录单位", "加工字段", "原件补采", "三表关联记录", "合计入表", "已使用的原始表"],
          extraRoutes.map(function (route) {
            var counts = fieldCoverage[route[0]];
            var channels = originalThree.filter(function (item) { return item.tab === route[0]; });
            return rsiRow(esc(route[0] + " " + TAB_BY_CODE[route[0]].label), [
              '<strong>' + esc(route[1]) + '</strong><br>' + esc(route[2]),
              esc(route[3]), esc(route[4]), rsiNumber(counts.original_linked_rows), rsiNumber(counts.rows),
              channels.length ? channels.map(function (item) {
                var example = item.example_kt_id && Number.isInteger(item.example_rows) ?
                  ' · ' + rsiInstitution(item.example_kt_id, route[0]) + '（' + rsiNumber(item.example_rows) + ' 条）' : '';
                return esc(item.channel) + ' ' + rsiNumber(item.rows) + ' 条' + example;
              }).join('<br>') : '—'
            ]);
          })),
        "用标题、正文、原文链接和机构编号定位记录。三表关联记录包含直接提取和沿链接回采原件两类，每条交付记录只计一次。同一条记录可关联多张原始表。");
    }
    html += rsiSection("rsi-coverage", "当前覆盖", measures +
      rsiTable("各交付栏覆盖", coverageHeadings, tabRows),
      "覆盖按机构 × 栏目计。重点字段齐要求该栏每条记录的重点字段均有值。" +
      (showGaps ? " 共 " + rsiNumber(total.gaps) + " 个机构 × 栏目 × 字段待补。" : ""));
    var contractRuns = snapshot.uk_contract_pipeline_progress;
    if (Array.isArray(contractRuns) && contractRuns.length) {
      html += rsiSection("rsi-uk-contract-pipeline", "英国采购合同自动化实测",
        rsiTable("英国采购合同实测", ["实测方式", "机构数", "检索公告", "生成合同", "已在 T18 的合同"],
          contractRuns.map(function (run) {
            return rsiRow(esc(run.mode), [rsiNumber(run.institutions), rsiNumber(run.notices),
              rsiNumber(run.projected), rsiNumber(run.already_listed)]);
          })), "从供应商公告检索、法定主体匹配，到核对签约公告及生成入表数据。试跑生成数会包含已上线合同。");
    }
    [
      [snapshot.research_seed_progress, "rsi-research-discovery", "研究成果"],
      [snapshot.agenda_seed_progress, "rsi-agenda-discovery", "会议议程"]
    ].forEach(function (route) {
      var seeds = route[0];
      var kind = route[2];
      if (!seeds || !Array.isArray(seeds.inputs)) return;
      var discoverySummary = rsiNumber(seeds.institutions) + " 家 · " +
        rsiNumber(seeds.candidates) + " 个候选链接 · " + rsiNumber(seeds.pending) +
        " 个待回采 · 涉及 " + rsiNumber(seeds.pending_institutions) + " 家";
      html += rsiSection(route[1], "原始三表的" + kind + "候选",
        rsiTable(kind + "候选来源", ["原始表", "已扫描记录", "关联候选的原始记录"],
          seeds.inputs.map(function (item) {
            return rsiRow(esc(item.label), [rsiNumber(item.rows), rsiNumber(item.linked_rows)]);
          })) + '<p>正式' + kind + '档案 ' + rsiNumber(seeds.existing_records) + ' 条。</p>',
        discoverySummary);
    });
    html += rsiFieldCoverage(snapshot, auditedTabs);
    html += rsiOnboardingAutomation(progress.onboarding_automation);
    html += rsiMergerOnboarding(progress.eu_merger_onboarding);
    html += rsiFundingAutomation(progress.funding_automation);
    var live = snapshot.live_onboarding;
    if (live && live.schema === "zgclab.archive-live-onboarding.v1") {
      var liveRows = live.rows.map(function (item) {
        var codes = Object.keys(item.tables);
        var totals = codes.reduce(function (n, code) { return n + item.tables[code]; }, 0);
        return rsiRow(rsiInstitution(item.kt_id), [
          rsiNumber(codes.length) + " / 15",
          rsiNumber(totals),
          rsiNumber(item.auto_department_rows),
          codes.map(function (code) { return esc(TAB_BY_CODE[code].label) + " " + rsiNumber(item.tables[code]); }).join(" · ")
        ]);
      });
      html += rsiSection("rsi-live-onboarding", "三家机构从零采集实测",
        rsiTable("实测交付覆盖", ["机构", "有记录的表", "生成记录", "官网职能自动提取", "产出明细"], liveRows),
        live.date + " · 同一流程从官网入口采集，使用零条历史材料。这里显示本次独立产出。");
    }
    html += rsiColdStartQa(progress.cold_start_qa);
    html += rsiAuthorityCatalogTrial(progress.authority_catalog_trial);
    html += rsiEpaDocketTrial(progress.epa_docket_trial);
    html += rsiRegulatoryAutomation(progress.regulatory_automation);
    html += rsiIndependentDirectoryTrial(progress.independent_directory_trial);
    html += rsiNewsroomTrial(progress.newsroom_trial);
    html += rsiSourceFieldLineage(snapshot.source_field_lineage);
    html += rsiLatestRound(rounds[rounds.length - 1], labels);
    html += rsiRoundHistory(rounds, ids.length);
    html += rsiCollectionMatrix(progress.collection_by_institution || {}, ids,
      archives.map(function (entry) { return entry[0]; }), labels);
    html += rsiJobFieldRouting(progress.job_field_routing || {});
    html += rsiPlannedSources(Array.isArray(progress.next_sources) ? progress.next_sources : []);
    mount(html + '</div>');
  }

  function renderCurrent(opts) {
    opts = opts || {};
    var y = window.scrollY || document.documentElement.scrollTop || 0;
    if (currentView === "list") renderListView();
    else if (currentView === "rsi") renderRsiView();
    else renderDetailView(opts);
    if (opts.preserveScroll) window.scrollTo(0, y);
  }

  function updateShellCrumb() {
    try {
      var crumb = document.getElementById("crumb");
      var inst = currentView === "detail" ? getInstitution(currentKtId) : null;
      var label = currentView === "rsi" ? "探索进度" :
        currentView === "detail" ? (inst && inst.name ? inst.name : "机构详情") : "机构档案";
      if (crumb) {
        crumb.innerHTML = currentView !== "list"
          ? '<b>机构档案</b> / ' + esc(label)
          : '<b>机构档案</b>';
      }
      document.title = label + " · ZGCLab 境外机构数据平台";
    } catch (e) { /* 外壳不在时不阻断模块 */ }
  }

  /* ---------- 弹窗基础 ---------- */
  function openModal(layerHtml) {
    var host = document.querySelector(".admin-app #zga-modal-host");
    if (!host) return;
    host.innerHTML = layerHtml;
    host.hidden = false;
    activeModalClose = closeModal;
    var focusTarget = host.querySelector("input:not([type=checkbox]), select, textarea");
    if (focusTarget) {
      setTimeout(function () {
        try { focusTarget.focus(); } catch (e) { /* ignore */ }
      }, 30);
    }
  }

  function closeModal() {
    closeArchiveFieldHelp();
    var host = document.querySelector(".admin-app #zga-modal-host");
    if (host) {
      host.hidden = true;
      host.innerHTML = "";
    }
    activeModalClose = null;
  }

  function openRecordDetails(code, key, trigger) {
    var def = TAB_BY_CODE[code];
    var entry = findEntry(code, key);
    var host = document.querySelector(".admin-app #zga-modal-host");
    if (!def || !entry || !host) return;
    host.innerHTML = '<dialog class="zga-record-dialog" aria-labelledby="zga-record-dialog-title">' +
      '<header class="zga-modal-head"><h3 id="zga-record-dialog-title">' + esc(def.label) + ' · 记录详情</h3>' +
      '<button type="button" class="zga-icon-btn" data-act="close-record" aria-label="关闭" autofocus>×</button></header>' +
      '<div class="zga-modal-body">' + recordFields(def, entry.row, verifiedCell(currentKtId, code)) + '</div></dialog>';
    host.hidden = false;
    var dialog = host.querySelector("dialog");
    dialog.addEventListener("close", function () {
      host.hidden = true;
      host.replaceChildren();
      if (trigger.isConnected) trigger.focus({ preventScroll: true });
    }, { once: true });
    dialog.showModal();
  }

  function setFormError(form, message) {
    var box = form.querySelector(".zga-form-error");
    if (!box) return;
    box.textContent = message;
    box.hidden = !message;
  }

  /* ---------- 新增 / 编辑弹窗 ---------- */
  function formFieldHtml(field, value) {
    var id = "zga-field-" + field.key;
    var cls = "zga-field" + (field.type === "textarea" ? " is-wide" : "");
    var label = '<label class="' + cls + '" for="' + id + '"><span class="zga-field-label">' +
      esc(field.label) + (field.required ? '<em>*</em>' : '') + '</span>';
    var control = "";
    if (field.type === "textarea") {
      control = '<textarea id="' + id + '" name="' + field.key + '" rows="' + (field.rows || 3) + '" placeholder="请输入' + esc(field.label) + '">' + esc(joinArray(value)) + '</textarea>';
    } else if (field.type === "select") {
      var options = (field.options || []).slice();
      var current = value == null ? "" : String(value);
      if (current && options.indexOf(current) === -1) options.unshift(current);
      control = '<select id="' + id + '" name="' + field.key + '"><option value="">请选择</option>' +
        options.map(function (opt) {
          return '<option value="' + esc(opt) + '"' + (current === String(opt) ? " selected" : "") + '>' + esc(fieldValueLabel(opt, field)) + '</option>';
        }).join("") + '</select>';
    } else if (field.type === "date") {
      control = '<input id="' + id + '" name="' + field.key + '" type="date" value="' + esc(toDateInput(value)) + '">';
    } else if (field.type === "datetime") {
      control = '<input id="' + id + '" name="' + field.key + '" type="datetime-local" value="' + esc(toDateTimeInput(value)) + '">';
    } else if (field.type === "url") {
      control = '<input id="' + id + '" name="' + field.key + '" type="text" inputmode="url" value="' + esc(value == null ? "" : value) + '" placeholder="https://">';
    } else if (field.type === "tags") {
      control = '<input id="' + id + '" name="' + field.key + '" type="text" value="' + esc(joinArray(value)) + '" placeholder="多个值用；分隔">';
    } else {
      control = '<input id="' + id + '" name="' + field.key + '" type="text" value="' + esc(value == null ? "" : value) + '" placeholder="请输入' + esc(field.label) + '">';
    }
    return label + control + '</label>';
  }

  function toDateInput(value) {
    var text = value == null ? "" : String(value);
    var m = text.match(/^\d{4}-\d{2}-\d{2}/);
    return m ? m[0] : "";
  }

  function toDateTimeInput(value) {
    var text = value == null ? "" : String(value).replace(" ", "T");
    var m = text.match(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/);
    return m ? m[0] : "";
  }

  function openRowForm(code, key) {
    var def = TAB_BY_CODE[code];
    if (!def) return;
    var row = null;
    if (key != null && key !== "") {
      var entry = findEntry(code, key);
      if (!entry) return;
      row = entry.row;
    }
    var isEdit = !!row;
    var title = (isEdit ? "编辑" : "新增") + " · " + def.label;
    var fieldsHtml = def.fields.map(function (field) {
      return formFieldHtml(field, row ? row[field.key] : "");
    }).join("");
    var sourceField = resolveField(def, "source_url");
    var confField = { key: "confidence", label: "置信度", type: "select", options: ["高", "中", "低"] };
    var layer = '<div class="zga-modal-layer">' +
      '<div class="zga-modal-mask" data-act="close-modal"></div>' +
      '<form class="zga-modal" data-form="row" data-code="' + def.code + '" data-key="' + (isEdit ? esc(key) : "") + '" novalidate>' +
        '<div class="zga-modal-head"><h3>' + esc(title) + '</h3><button type="button" class="zga-icon-btn" data-act="close-modal" aria-label="关闭">×</button></div>' +
        '<div class="zga-modal-body">' +
          '<div class="zga-form-grid">' + fieldsHtml + '</div>' +
          '<div class="zga-form-common">' +
            formFieldHtml(sourceField, row ? row.source_url : "") +
            formFieldHtml(confField, row ? row.confidence : "") +
          '</div>' +
          '<div class="zga-form-error" hidden></div>' +
        '</div>' +
        '<div class="zga-modal-foot"><button type="button" class="zga-btn" data-act="close-modal">取消</button><button type="submit" class="zga-btn zga-btn-primary">保存</button></div>' +
      '</form>' +
      '</div>';
    openModal(layer);
  }

  function normalizeFieldValue(field, raw) {
    if (field.type === "tags") {
      if (Array.isArray(raw)) return raw;
      return String(raw == null ? "" : raw).split(/[;；,，、\n]+/).map(function (s) {
        return s.trim();
      }).filter(Boolean);
    }
    return String(raw == null ? "" : raw).trim();
  }

  function isEmptyValue(value) {
    if (Array.isArray(value)) return value.length === 0;
    return String(value == null ? "" : value).trim() === "";
  }

  function validLink(text) {
    if (/^[\w.-]+\.[a-z]{2,}(\/\S*)?$/i.test(text)) text = "https://" + text;
    if (!/^https?:\/\/\S+$/i.test(text)) return "";
    return window.ZGCLAB_CORE.safeUrl(text);
  }

  function saveRowForm(form) {
    var code = form.getAttribute("data-code");
    var key = form.getAttribute("data-key") || null;
    var def = TAB_BY_CODE[code];
    if (!def) return;
    var fd = new FormData(form);
    var values = {};
    var errors = [];
    def.fields.forEach(function (field) {
      var value = normalizeFieldValue(field, fd.get(field.key));
      if (field.required && isEmptyValue(value)) errors.push(field.label + "为必填项");
      if (!isEmptyValue(value) && field.type === "date" && !/^\d{4}-\d{2}-\d{2}$/.test(value)) errors.push(field.label + "日期格式不正确");
      if (!isEmptyValue(value) && field.type === "url" && !validLink(value)) errors.push(field.label + "链接格式不正确");
      values[field.key] = value;
    });
    var source = String(fd.get("source_url") || "").trim();
    if (source && !validLink(source)) errors.push("来源链接格式不正确");
    var confidence = String(fd.get("confidence") || "").trim();
    if (confidence && ["高", "中", "低"].indexOf(confidence) === -1 && !/^(0(\.\d+)?|1(\.0+)?)$/.test(confidence)) errors.push("置信度取值不正确");
    if (errors.length) {
      setFormError(form, errors.join("；"));
      return;
    }
    var rows = getRows(currentKtId, code).slice();
    var common = { source_url: source, confidence: confidence };
    var isEdit = key != null && key !== "";
    if (isEdit) {
      var idx = findRowIndex(code, key);
      if (idx === -1) {
        setFormError(form, "记录已不存在，请刷新后重试");
        return;
      }
      var previous = rows[idx];
      rows[idx] = Object.assign({}, previous, values, common);
      if (previous.model_risk_assessment) {
        var evidenceChanged = ["risk_point", "risk_desc", "source_url"].some(function (field) {
          return (previous[field] || "") !== (rows[idx][field] || "");
        });
        if (evidenceChanged) {
          previous.model_risk_assessment.fields.forEach(function (field) {
            if (previous[field] === rows[idx][field]) delete rows[idx][field];
          });
        }
        if (evidenceChanged || previous.risk_level !== rows[idx].risk_level ||
            previous.confidence !== rows[idx].confidence) delete rows[idx].model_risk_assessment;
      }
      if (previous.archive_zh) {
        var translations = Object.assign({}, previous.archive_zh);
        Object.keys(values).forEach(function (field) {
          if (JSON.stringify(previous[field]) !== JSON.stringify(values[field])) delete translations[field];
        });
        rows[idx].archive_zh = translations;
        if (!translations.person_name) delete rows[idx].archive_name_zh_basis;
      }
    } else {
      var inst = getInstitution(currentKtId);
      var record = Object.assign({
        id: newId(),
        kt_id: ktIdValue(),
        archive_id: inst && inst.data_id != null ? inst.data_id : undefined
      }, values, common);
      rows.push(record);
    }
    persistRows(currentKtId, code, rows);
    closeModal();
    renderCurrent({ preserveScroll: true });
    showToast(verifiedCell(currentKtId, code) ? "草稿已更新，仅在本次浏览中可见"
      : storageToast(isEdit ? "已保存修改" : "已新增记录"));
  }

  /* ---------- 删除确认 ---------- */
  function openDelete(code, key) {
    var def = TAB_BY_CODE[code];
    var entry = findEntry(code, key);
    if (!def || !entry) return;
    var firstField = def.fields[0];
    var summary = firstField ? displayValue(entry.row[firstField.key]) : "";
    var layer = '<div class="zga-modal-layer">' +
      '<div class="zga-modal-mask" data-act="close-modal"></div>' +
      '<div class="zga-modal zga-modal-sm" role="dialog" aria-modal="true">' +
        '<div class="zga-modal-head"><h3>删除确认</h3><button type="button" class="zga-icon-btn" data-act="close-modal" aria-label="关闭">×</button></div>' +
        '<div class="zga-modal-body">' +
          '<p class="zga-confirm-text">确定要删除「' + esc(def.label) + '」中的记录' + (summary ? '「' + esc(summary) + '」' : "") + '吗？</p>' +
          '<p class="zga-confirm-hint">' + (verifiedCell(currentKtId, code)
            ? "此操作仅影响本次浏览的草稿，刷新后恢复核验快照。"
            : "删除后将从当前演示数据中移除，刷新后保持删除状态。") + '</p>' +
        '</div>' +
        '<div class="zga-modal-foot"><button type="button" class="zga-btn" data-act="close-modal">取消</button>' +
          '<button type="button" class="zga-btn zga-btn-danger" data-act="confirm-delete" data-code="' + def.code + '" data-key="' + esc(key) + '">删除</button></div>' +
      '</div>' +
      '</div>';
    openModal(layer);
  }

  function doDelete(code, key) {
    var def = TAB_BY_CODE[code];
    if (!def) return;
    var idx = findRowIndex(code, key);
    if (idx === -1) {
      closeModal();
      return;
    }
    var rows = getRows(currentKtId, code).slice();
    rows.splice(idx, 1);
    persistRows(currentKtId, code, rows);
    closeModal();
    renderCurrent({ preserveScroll: true });
    showToast(verifiedCell(currentKtId, code) ? "已从本次浏览的草稿中移除" : storageToast("已删除记录"));
  }

  /* ---------- 下发更新任务弹窗 ---------- */
  function defaultDueDate() {
    var d = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
  }

  function openTaskModal(preset) {
    var inst = getInstitution(currentKtId);
    var instName = inst && inst.name ? inst.name : String(currentKtId);
    var allSelected = preset === "all";
    var currentCode = allSelected ? "" : (preset && TAB_BY_CODE[preset] ? preset : activeTab);
    var availableTabs = TABS.filter(tabAvailable);
    var note = allSelected
      ? "全部更新：对该机构 " + availableTabs.length + " 类子表全部发起数据更新。"
      : "针对「" + (TAB_BY_CODE[currentCode] ? TAB_BY_CODE[currentCode].label : "当前标签") + "」子表发起数据更新。";
    var scopes = availableTabs.map(function (def) {
      var checked = allSelected || def.code === currentCode;
      return '<label class="zga-scope-item"><input type="checkbox" name="scope" value="' + def.code + '"' + (checked ? " checked" : "") + '>' + esc(def.label) + '</label>';
    }).join("");
    var layer = '<div class="zga-modal-layer">' +
      '<div class="zga-modal-mask" data-act="close-modal"></div>' +
      '<form class="zga-modal zga-modal-task" data-form="task" novalidate>' +
        '<div class="zga-modal-head"><h3>下发数据更新任务</h3><button type="button" class="zga-icon-btn" data-act="close-modal" aria-label="关闭">×</button></div>' +
        '<div class="zga-modal-body">' +
          '<div class="zga-task-org">机构：<b>' + esc(instName) + '</b><span>（' + esc(currentKtId) + '）</span></div>' +
          '<div class="zga-scope-head"><span class="zga-field-label">范围<em>*</em></span>' +
            '<div class="zga-scope-actions"><button type="button" class="zga-text-btn" data-act="scope-all">全选</button><button type="button" class="zga-text-btn" data-act="scope-none">清空</button></div>' +
          '</div>' +
          '<div class="zga-scope-grid">' + scopes + '</div>' +
          '<div class="zga-form-grid">' +
            '<label class="zga-field" for="zga-task-priority"><span class="zga-field-label">优先级</span><select id="zga-task-priority" name="priority"><option value="高" selected>高</option><option value="中">中</option><option value="低">低</option></select></label>' +
            '<label class="zga-field" for="zga-task-due"><span class="zga-field-label">截止日期<em>*</em></span><input id="zga-task-due" name="due_date" type="date" value="' + defaultDueDate() + '"></label>' +
          '</div>' +
          '<label class="zga-field is-wide" for="zga-task-note"><span class="zga-field-label">说明</span><textarea id="zga-task-note" name="note" rows="3" placeholder="补充任务说明（可选）">' + esc(note) + '</textarea></label>' +
          '<div class="zga-form-error" hidden></div>' +
        '</div>' +
        '<div class="zga-modal-foot"><button type="button" class="zga-btn" data-act="close-modal">取消</button><button type="submit" class="zga-btn zga-btn-primary">下发</button></div>' +
      '</form>' +
      '</div>';
    openModal(layer);
  }

  function toggleScopes(root, checked) {
    var boxes = root.querySelectorAll('input[name="scope"]');
    for (var i = 0; i < boxes.length; i++) boxes[i].checked = checked;
  }

  function submitTaskForm(form) {
    var fd = new FormData(form);
    var scopes = fd.getAll("scope").filter(function (code) { return !!TAB_BY_CODE[code]; });
    var due = String(fd.get("due_date") || "").trim();
    var errors = [];
    if (!scopes.length) errors.push("请至少勾选一个更新范围");
    if (!due) errors.push("截止日期为必填项");
    else if (!/^\d{4}-\d{2}-\d{2}$/.test(due)) errors.push("截止日期格式不正确");
    if (errors.length) {
      setFormError(form, errors.join("；"));
      return;
    }
    var priority = String(fd.get("priority") || "中");
    if (["高", "中", "低"].indexOf(priority) === -1) priority = "中";
    store.tasks.unshift({
      id: "task-" + newId(),
      kt_id: ktIdValue(),
      scope: scopes,
      priority: priority,
      due_date: due,
      note: String(fd.get("note") || "").trim(),
      status: "已下发",
      created_at: formatNow()
    });
    if (store.tasks.length > 200) store.tasks.length = 200;
    var ok = saveStore();
    closeModal();
    showToast(ok ? "已下发更新任务（演示数据，已写入本地）" : "任务已记录（本地存储不可用，仅本次会话有效）");
  }

  /* ---------- 事件绑定 ---------- */
  function updateCellPreviews(root) {
    root.querySelectorAll(".zga-cell-preview").forEach(function (preview) {
      if (preview.classList.contains("is-expanded")) return;
      preview.nextElementSibling.hidden = preview.scrollHeight <= preview.clientHeight + 1;
    });
  }

  function bindApp(root) {
    if (root.querySelector(".zga-cell-preview")) {
      var observer = new ResizeObserver(function () {
        if (root.isConnected) updateCellPreviews(root);
        else observer.disconnect();
      });
      observer.observe(root);
    }
    root.addEventListener("error", function (event) {
      var node = event.target.closest && event.target.closest(".zga-archive-avatar img");
      if (!node) return;
      var avatar = node.parentNode;
      avatar.setAttribute("aria-label", avatar.getAttribute("aria-label") + "占位");
      node.remove();
    }, true);
    root.addEventListener("click", function (e) {
      var target = e.target && e.target.closest ? e.target.closest("[data-act]") : null;
      if (!target || !root.contains(target)) return;
      var act = target.getAttribute("data-act");
      if (act === "field-help") {
        openArchiveFieldHelp(TAB_BY_CODE[target.getAttribute("data-code")], target.getAttribute("data-help-key"), target);
      } else if (act === "toggle-cell") {
        var preview = target.previousElementSibling;
        var expanded = preview.classList.toggle("is-expanded");
        target.textContent = expanded ? "收起" : "展开";
        target.setAttribute("aria-expanded", String(expanded));
        target.setAttribute("aria-label", target.getAttribute("aria-label").replace(/^(展开|收起)/, expanded ? "收起" : "展开"));
      } else if (act === "expand-row") {
        openRecordDetails(target.getAttribute("data-code"), target.getAttribute("data-key"), target);
      } else if (act === "close-record") {
        target.closest("dialog").close();
      } else if (act === "close-modal") {
        closeModal();
      } else if (act === "tab") {
        var tab = target.getAttribute("data-tab");
        if (TAB_BY_CODE[tab]) {
          activeTab = tab;
          if (!tabPages[activeTab]) tabPages[activeTab] = 1;
          var hash = window.location.hash.split("?");
          var params = new URLSearchParams(hash[1] || "");
          params.set("tab", activeTab);
          history.replaceState(null, "", hash[0] + "?" + params);
          renderDetailTab({ preserveScroll: true });
        }
      } else if (act === "add-row") {
        openRowForm(target.getAttribute("data-code"), null);
      } else if (act === "edit-row") {
        openRowForm(target.getAttribute("data-code"), target.getAttribute("data-key"));
      } else if (act === "delete-row") {
        openDelete(target.getAttribute("data-code"), target.getAttribute("data-key"));
      } else if (act === "confirm-delete") {
        doDelete(target.getAttribute("data-code"), target.getAttribute("data-key"));
      } else if (act === "task-open") {
        openTaskModal(target.getAttribute("data-tab") || activeTab);
      } else if (act === "refresh-all") {
        openTaskModal("all");
      } else if (act === "scope-all") {
        toggleScopes(root, true);
      } else if (act === "scope-none") {
        toggleScopes(root, false);
      } else if (act === "page") {
        var page = parseInt(target.getAttribute("data-page"), 10) || 1;
        var pageTarget = target.getAttribute("data-target");
        if (pageTarget === "list") {
          listPage = page;
          refreshListResults(root);
        } else {
          tabPages[activeTab] = page;
          renderCurrent({ preserveScroll: true });
        }
      } else if (act === "reset-search") {
        listQuery = "";
        listPage = 1;
        var input = root.querySelector("#zga-search-input");
        if (input) input.value = "";
        refreshListResults(root);
      } else if (act === "retry-tab") {
        renderDetailTab({ preserveScroll: true });
      } else if (act === "retry") {
        ZGCLAB_ADMIN(currentView === "detail" ? currentKtId : currentView,
          new URLSearchParams(window.location.hash.split("?")[1] || ""), currentSignal);
      }
    });

    root.addEventListener("submit", function (e) {
      var form = e.target && e.target.closest ? e.target.closest("form[data-form]") : null;
      if (!form || !root.contains(form)) return;
      e.preventDefault();
      var kind = form.getAttribute("data-form");
      if (kind === "search") {
        var input = form.querySelector('input[name="q"]');
        listQuery = input ? input.value : "";
        listPage = 1;
        refreshListResults(root);
      } else if (kind === "row") {
        saveRowForm(form);
      } else if (kind === "task") {
        submitTaskForm(form);
      }
    });

    var searchInput = root.querySelector("#zga-search-input");
    if (searchInput) {
      searchInput.addEventListener("input", function () {
        listQuery = this.value;
        listPage = 1;
        refreshListResults(root);
      });
    }
  }

  /* ---------- 路由入口 ---------- */
  function ZGCLAB_ADMIN(route, params, signal) {
    var currentToken = ++renderToken;
    currentSignal = signal;
    var isList = !route || route === "list" || route === "institutions";

    if (route === "rsi") {
      currentView = "rsi";
    } else if (isList) {
      currentView = "list";
      listPage = 1;
      if (params && typeof params.get === "function") {
        var q = params.get("q");
        if (q != null) listQuery = q;
      }
    } else {
      var nextKt = String(route);
      if (currentView !== "detail" || currentKtId !== nextKt) {
        activeTab = "T01";
        tabPages = {};
      }
      var tabParam = params && typeof params.get === "function" ? params.get("tab") : null;
      if (tabParam && TAB_BY_CODE[tabParam]) activeTab = tabParam;
      currentView = "detail";
      currentKtId = nextKt;
    }

    updateShellCrumb();

    function renderEntry() {
      if (currentView === "detail") renderDetailTab({});
      else renderCurrent();
      window.scrollTo(0, 0);
    }

    if ((currentView === "rsi" && window.ZGCLAB_RSI_VERIFIED && Array.isArray(window.ZGCLAB_RSI_INSTITUTIONS)) ||
        Array.isArray(window.ZGCLAB_INSTITUTIONS)) {
      renderEntry();
      return;
    }

    mount('<div class="zga-page"><div class="zga-card zga-loading">正在加载机构索引…</div></div>');
    ensureIndex().then(function () {
      if (currentRender(currentToken, signal)) renderEntry();
    }).catch(function (err) {
      if (!currentRender(currentToken, signal)) return;
      var message = err && err.message ? err.message : String(err);
      mount('<div class="zga-page"><div class="zga-card zga-error"><h1>机构档案加载失败</h1><p>' +
        esc(message) + '</p><button type="button" class="zga-btn zga-btn-primary" data-act="retry">重新加载</button></div></div>');
    });
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && activeArchiveHelp) {
      var trigger = activeArchiveHelp.trigger;
      closeArchiveFieldHelp();
      trigger.focus();
      e.preventDefault();
    } else if (e.key === "Escape" && activeModalClose && document.querySelector(".admin-app #zga-modal-host:not([hidden])")) {
      e.preventDefault();
      activeModalClose();
    }
  });

  window.ZGCLAB_ADMIN = ZGCLAB_ADMIN;
})();
