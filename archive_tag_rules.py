"""Generate display classifications from existing archive fields."""
import json
import re

RULES = {
    "T01": ("details_tags", ("kt_type",), [
        ("企业", "机构类型为企业、公司或商业组织", r"企业|公司|商业|company|business|corporation"),
        ("政府机构", "机构类型为政府部门或公共机构", r"政府|公共机构|government"),
        ("教育科研机构", "机构类型为教育或科研机构", r"大学|教育|科研|university|education"),
        ("非营利机构", "机构类型为非营利组织、基金会或智库", r"ngo|非营利|基金会|智库|non.?profit"),
        ("其他机构", "现有机构类型未命中上述选项", None),
    ]),
    "T06": ("tag", ("dept_name", "parent_unit_name", "dept_function", "dept_function_zh", "dept_programs"), [
        ("教学与培养", "名称或职能涉及院系、课程、招生或人才培养", r"学院|学系|教学|课程|学生|招生|college|school|student|degree|curricul|teaching"),
        ("研究与政策", "名称或职能涉及研究、政策分析或咨询", r"研究|政策|智库|分析|research|policy|analys|consult"),
        ("技术与数据", "名称或职能涉及技术、工程、数据或计算", r"技术|工程|数据|计算|人工智能|technology|engineering|data|comput"),
        ("行政与治理", "名称或职能涉及行政管理、法务、财务或人事", r"行政|法务|财务|人事|运营|管理|董事|administrat|finance|legal|governance|operations"),
        ("合作与传播", "名称或职能涉及伙伴关系、传播或公共活动", r"合作|合作伙伴|传播|公共活动|partnership|communications|outreach"),
        ("其他部门", "已有部门记录，现有资料未命中上述职能", None),
    ]),
    "T10": ("tags", ("institution_nature", "shareholder_name", "business_description", "reported_share_class"), [
        ("资产管理", "股东性质或名称显示资管、投资管理或受托管理", r"资产管理|投资管理|受托|资管|asset management|investment management|vanguard|blackrock|state street|geode|fidelity"),
        ("基金与信托", "名称或性质含基金、信托、养老金", r"基金|信托|养老金|fund\b|trust|pension"),
        ("银行与金融机构", "名称或性质含银行、证券或保险", r"银行|证券|保险|bank|securities|insurance"),
        ("公司股东", "名称或性质列明为企业或公司", r"企业|公司|corporation|inc\b|limited\b|llc\b"),
        ("个人股东", "性质明确列为个人或自然人", r"自然人|个人股东|individual"),
        ("其他股东", "已有股东记录，现有资料未命中上述类型", None),
    ]),
    "T11": ("tags", ("business_description", "assistance_purpose", "award_program", "ies_project_title",
                     "funding_subaward_description", "other_summary", "activity_preference", "grant_funder_category"), [
        ("教育与人才培养", "项目名称或用途涉及教育、课程、学生或培训", r"教育|培训|课程|学生|学徒|education|student|school|workforce|curricul|training"),
        ("科研与技术", "项目名称或用途涉及研究、科学、工程或技术", r"研究|技术|工程|科学|人工智能|research|technology|engineering|science"),
        ("医疗与公共卫生", "项目名称或用途涉及医疗、卫生或健康", r"医疗|卫生|健康|health|medical|clinical"),
        ("公共政策与社会服务", "项目名称或用途涉及政策分析、公共管理、公益或社区服务", r"公共政策|社会服务|社区|政策|公益|public policy|community|public service"),
        ("环境与能源", "项目名称或用途涉及环境、气候或能源", r"环境|气候|能源|environment|climate|energy"),
        ("其他资助", "已有资助记录，现有资料未命中上述用途", None),
    ]),
    "T14": ("tags", ("project_name", "cooperation_status", "transfer_entry_degree", "transfer_target_degree", "partner_role"), [
        ("教育与人才培养", "协议或项目涉及教学、课程、转学、学位或培训", r"教育|教学|课程|学生|学位|培训|学分|转学|education|student|course|degree|training|credit"),
        ("科研合作", "项目明确涉及研究、科研或科研成果", r"研究|科研|科学|research|science"),
        ("会议与交流", "合作形式包括研讨、访问、活动或交流", r"会议|论坛|研讨|工作坊|交流|访问|seminar|workshop|exchange|conference|symposium"),
        ("商业与技术合作", "项目涉及商业服务、产品、技术或投资", r"商业|产品|技术|投资|产业|产业化|commercial|product|technology|investment"),
        ("公共事务与社会服务", "项目涉及公共事务、社区服务、公益或政策", r"公共事务|社区|公益|社会服务|政策|public affairs|community|social service|policy"),
        ("其他合作", "已有项目记录，现有资料未命中上述类型", None),
    ]),
}


def apply_tag_rules(files):
    help_rules={}
    for name,text in list(files.items()):
        tab=name.split("_",1)[0]
        if tab not in RULES:
            continue
        field, source_fields, rules=RULES[tab]
        help_rules[tab]={field:[{"label":label,"rule":rule} for label,rule,_ in rules]}
        patterns=[(label,re.compile(pattern,re.I)) for label,_,pattern in rules if pattern]
        prefix=f"window.ZGCLAB_INST_{tab} = "
        rows=json.loads(text.removeprefix(prefix).strip().removesuffix(";"))
        for row in rows:
            source=" ".join(str(row.get(key) or "") for key in source_fields)
            tags=[label for label,pattern in patterns if pattern.search(source)]
            row["archive_rule_tags"]={field:(tags[:1] if tab=="T01" else tags[:3]) or [rules[-1][0]]}
        files[name]=prefix+json.dumps(rows,ensure_ascii=False,separators=(",",":"))+";\n"
    files["index.js"]+="window.ZGCLAB_ARCHIVE_TAG_RULES = "+json.dumps(help_rules,ensure_ascii=False,separators=(",",":"))+";\n"
