"""Publish institution-level risk assessments with an explicit China impact basis."""
import re

from archive_risk_assessment import LEVELS, TABS


CHINA_NEXUS = re.compile(r"中国|涉华|在华(?!盛顿)|对华|驻华|中方|\bChina\b|\bChinese\b", re.I)
LEGACY_ACTIONS = {
    # These existing historical records describe direct effects on transactions in China.
    ("T05", 1000760, "https://www.jetro.go.jp/form5/pub/pcb/nl2303/files/nl2303.pdf#page=2"): (
        "禁止从事与中国有关的进出口活动",
        "2023 年公告对涉华进出口及在华新增投资设置限制。",
        "https://www.mofcom.gov.cn/zwgk/zcfb/art/2023/art_3ca86f0ee24240b4b0772c3b193a4d8e.html",
    ),
    ("T05", 1055920, "https://en.chinadiplomacy.org.cn/2023-12/27/content_116904869.shtml"): (
        "禁止中国境内的组织和个人同该公司进行有关交易、合作",
        "2023 年公布的措施直接涉及中国境内的财产、交易与合作。",
        "https://www.mfa.gov.cn/eng/xw/fyrbt/lxjzh/202405/t20240530_11347666.html",
    ),
}


def scope_collected_risk(tab, row, ratings):
    """Keep collected facts while rating them only against the China impact criterion."""
    if tab not in TABS or row.get("risk_scope") == "涉华":
        return
    summary = " ".join(str(row.get(k) or "") for k in ("risk_point", "risk_desc", "org_name", "relationship"))
    record = LEGACY_ACTIONS.get((tab, row["kt_id"], row.get("source_url")))
    if record and record[0] in summary:
        row.update(risk_scope="涉华", china_impact=record[1], china_evidence_url=record[2])
    else:
        row["risk_scope"] = "待评估" if CHINA_NEXUS.search(summary) else "未见涉华依据"
    row.update(risk_level="证据不足", confidence="证据不足")
    row.pop("model_risk_assessment", None)
    if row["risk_scope"] != "涉华":
        return
    rating = ratings.get(str(row["kt_id"]))
    if not rating or rating["source_url"] != row["china_evidence_url"]:
        return
    if (rating["level"] not in LEVELS or rating["confidence"] not in LEVELS - {"未识别到风险"}
            or not isinstance(rating["reason"], str) or not 12 <= len(rating["reason"]) <= 150):
        raise ValueError("Invalid source-linked China risk rating")
    row.update(risk_level=rating["level"], confidence=rating["confidence"],
               model_risk_assessment={"scope": "涉华事项", "reason": rating["reason"],
                                      "fields": ["risk_level", "confidence"], "insufficient": []})


def risk_observations(group, tab, approved, existing, public_url, display_value):
    if group["schema"] == "public-risk-discovery/v1":
        # The previous schema could record general observations and supplied no impact evidence.
        return
    if group["schema"] != "public-risk-discovery/v2":
        raise ValueError("Unsupported risk observation schema")
    seen = {(r["kt_id"], r["risk_point"], r.get("source_url")) for r in existing}
    for item in group["rows"]:
        if item["tab"] not in {"T02", "T03"} or item["kt_id"] not in approved:
            raise ValueError("Risk observation outside approved institutions and tables")
        if item["tab"] != tab:
            continue
        title, desc, reason, impact = (display_value(item[k]) for k in ("title", "description", "reason", "china_impact"))
        level, confidence = item["level"], item["confidence"]
        docs = item["documents"]
        urls = list(dict.fromkeys(public_url(d["url"]) for d in docs))
        evidence = item["china_evidence"]
        evidence_url = None
        if isinstance(evidence, str) and 16 <= len(evidence) <= 550 and CHINA_NEXUS.search(evidence):
            evidence_url = next((public_url(d["url"]) for d in docs if evidence in d["summary"]), None)
        if (not title or not desc or not reason or not impact or not urls
                or not evidence_url
                or any(not url or not url.startswith("https://") for url in urls)
                or level not in LEVELS or confidence not in LEVELS - {"未识别到风险"}):
            raise ValueError("Risk observation lacks valid China impact evidence or assessment")
        key = (item["kt_id"], title, evidence_url)
        if key in seen:
            continue
        seen.add(key)
        row = {"kt_id": item["kt_id"], "risk_point": title, "risk_desc": desc,
               "source_url": evidence_url, "source_urls": urls, "risk_scope": "涉华",
               "china_impact": impact, "china_evidence_url": evidence_url,
               "field_source_urls": {"risk_point": urls, "risk_desc": urls, "china_impact": evidence_url}}
        if tab == "T03":
            for field, entry in (("org_name", "organization"), ("relationship", "relationship")):
                row[field] = display_value(item[entry])
                if not row[field]:
                    raise ValueError("Association requires a named institution and relationship")
                row["field_source_urls"][field] = urls
        scores = {"risk_level": level, "confidence": confidence}
        fields = [key for key, value in scores.items() if value != "证据不足"]
        row.update(scores)
        row["model_risk_assessment"] = {
            "scope": "涉华事项",
            "reason": reason,
            "fields": fields,
            "insufficient": [key for key in scores if key not in fields],
            "generated_entry": True,
        }
        yield row
