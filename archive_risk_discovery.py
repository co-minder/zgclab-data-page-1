"""Add evidence-linked DeepSeek institutional risk observations to the archive."""
from archive_risk_assessment import LEVELS, CHINA


def risk_observations(group, tab, approved, existing, public_url, display_value):
    if group["schema"] != "public-risk-discovery/v1":
        raise ValueError("Unsupported risk observation schema")
    seen = {(r["kt_id"], r["risk_point"], r.get("source_url")) for r in existing}
    for item in group["rows"]:
        if item["tab"] not in {"T02", "T03"} or item["kt_id"] not in approved:
            raise ValueError("Risk observation outside approved institutions and tables")
        if item["tab"] != tab:
            continue
        title, desc, reason = (display_value(item[k]) for k in ("title", "description", "reason"))
        level, confidence = item["level"], item["confidence"]
        urls = list(dict.fromkeys(public_url(d["url"]) for d in item["documents"]))
        if (not title or not desc or not reason or not urls
                or any(not url or not url.startswith("https://") for url in urls)
                or level not in LEVELS or confidence not in LEVELS - {"未识别到风险"}):
            raise ValueError("Risk observation lacks valid text, sources or assessment")
        key = (item["kt_id"], title, urls[0])
        if key in seen:
            continue
        seen.add(key)
        row = {"kt_id": item["kt_id"], "risk_point": title, "risk_desc": desc,
               "source_url": urls[0], "source_urls": urls,
               "field_source_urls": {"risk_point": urls, "risk_desc": urls}}
        if tab == "T03":
            for field, entry in (("org_name", "organization"), ("relationship", "relationship")):
                row[field] = display_value(item[entry])
                if not row[field]:
                    raise ValueError("Association requires a named institution and relationship")
                row["field_source_urls"][field] = urls
        scores = {"risk_level": level, "confidence": confidence}
        notes = " ".join(d["summary"] for d in item["documents"])
        fields = [key for key, value in scores.items() if value != "证据不足"]
        row.update({key: scores[key] for key in fields})
        row["model_risk_assessment"] = {
            "scope": "涉华事项" if CHINA.search(notes) and CHINA.search(title + desc) else "一般事项",
            "reason": reason,
            "fields": fields,
            "insufficient": [key for key in scores if key not in fields],
            "generated_entry": True,
        }
        yield row
