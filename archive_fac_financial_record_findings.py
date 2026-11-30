"""Project independently audited financial-record findings into the archive."""
import re
from urllib.parse import urlsplit


def fac_financial_record_findings(group, tab, approved, existing, public_url, display_value):
    if group["schema"] != "public-fac-financial-record-findings/v1":
        raise ValueError("Unsupported FAC financial-record finding evidence")
    seen = {(row["kt_id"], row.get("source_url", "").split("#", 1)[0]) for row in existing}
    output = []
    for item in group["rows"]:
        if item["tab"] != tab:
            continue
        kid, refs = item["kt_id"], item["evidence"]
        required = {"subject", "finding", "condition", "scope", "reported_status"}
        if tab == "T02":
            required.add("classification")
        if (kid not in approved or tab not in {"T02", "T04"} or set(refs) != required
                or not re.fullmatch(r"\d{4}-\d{3}", item["finding_id"])
                or item["finding_id"] not in refs["finding"]["quote"]
                or str(item["fiscal_year"]) != item["finding_id"][:4]):
            raise ValueError("An exact approved FAC audit finding is required")
        links = {}
        for field, ref in refs.items():
            source = public_url(ref["source_url"])
            location = urlsplit(source or "")
            pointer = ref["pointer"]
            if (location.scheme != "https" or location.netloc != "app.fac.gov"
                    or location.query or location.fragment
                    or not re.fullmatch(r"/dissemination/report/pdf/\d{4}-\d{2}-(?:GSAFAC|CENSUS)-\d+", location.path)
                    or ref["locator_type"] != "pdf_page" or not re.fullmatch(r"page=[1-9]\d*", pointer)
                    or not re.fullmatch(r"[0-9a-f]{64}", ref["source_sha256"]) or not ref["quote"]):
                raise ValueError("FAC evidence requires a public audit PDF and exact page")
            links[field] = source + "#" + pointer
        pdf = refs["finding"]["source_url"]
        originals = required - {"reported_status"}
        if (any(refs[field]["source_url"] != pdf
                or refs[field]["source_sha256"] != refs["finding"]["source_sha256"] for field in originals)
                or (kid, pdf) in seen):
            raise ValueError("FAC evidence must identify one distinct auditor finding")
        title, description = (display_value(item["values"][field]) for field in ("risk_point", "risk_desc"))
        if not title or not description:
            raise ValueError("FAC finding needs a factual title and description")
        seen.add((kid, pdf))
        output.append({"kt_id": kid, "risk_point": title, "risk_desc": description,
                       "source_url": pdf, "source_urls": list(dict.fromkeys([pdf, *links.values()])),
                       "field_source_urls": {"risk_point": links["finding"], "risk_desc": links["condition"]}})
    return output
