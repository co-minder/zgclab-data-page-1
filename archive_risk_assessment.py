"""Apply evidence-bound, explicitly labelled assessments to published risk records."""
from hashlib import sha256
import json
import re


SCHEMA = "zgclab.archive-risk-assessment.v1"
TABS = {"T02", "T03", "T04", "T05"}
LEVELS = {"低", "中", "高", "证据不足", "未识别到风险"}
SCOPES = {"涉华事项", "一般事项"}
CHINA = re.compile(r"中国|涉华|在华|对华|驻华|中方|China\b|Chinese\b", re.I)


def receipt_key(tab, row):
    identity = [tab, *(row.get(field) for field in ("kt_id", "risk_point", "risk_desc", "source_url"))]
    return sha256(json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def apply_assessments(files, group):
    if group.get("schema") != SCHEMA:
        raise ValueError("Unsupported risk assessment bundle")
    assessments = group["assessments"]
    used = set()
    for filename, text in list(files.items()):
        if (tab := filename.split("_", 1)[0]) not in TABS:
            continue
        prefix = f"window.ZGCLAB_INST_{tab} = "
        rows = json.loads(text.removeprefix(prefix).strip().removesuffix(";"))
        changed = False
        for row in rows:
            key = receipt_key(tab, row)
            if key not in assessments:
                continue
            value = assessments[key]
            if (value["risk_level"] not in LEVELS or value["confidence"] not in LEVELS - {"未识别到风险"}
                    or value["scope"] not in SCOPES
                    or not isinstance(value["reason"], str) or not 8 <= len(value["reason"]) <= 180
                    or value["scope"] == "涉华事项" and not CHINA.search(
                        " ".join(str(row.get(field) or "") for field in ("risk_point", "risk_desc")))):
                raise ValueError("Risk assessment does not match its evidence schema")
            filled = []
            for field in ("risk_level", "confidence"):
                if value[field] != "证据不足" and not row.get(field):
                    row[field] = value[field]
                    filled.append(field)
            if filled or value["risk_level"] == "证据不足" or value["confidence"] == "证据不足":
                row["model_risk_assessment"] = {"scope": value["scope"], "reason": value["reason"], "fields": filled,
                                                "insufficient": [field for field in ("risk_level", "confidence")
                                                                 if value[field] == "证据不足" and not row.get(field)]}
                changed = True
            used.add(key)
        if changed:
            files[filename] = prefix + json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + ";\n"
    if assessments.keys() - used:
        raise ValueError("Risk assessment source text no longer matches the snapshot")
