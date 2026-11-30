"""Project historical settlement amounts stated in archived court filings."""
import re
from urllib.parse import urlsplit


def receivership_settlements(group, approved, existing, public_url, display_value):
    if group["schema"] != "public-court-filed-receivership-settlement/v1":
        raise ValueError("Unsupported receivership settlement evidence")
    seen = {(row["kt_id"], row.get("source_url", "").split("#", 1)[0]) for row in existing}
    output = []
    for item in group["rows"]:
        kid, values, refs = (item[key] for key in ("kt_id", "values", "evidence"))
        refs_needed = {"identity", "filing_stamp", "filing_settlement", "declaration_stamp", "declaration_settlement"}
        pdf = public_url(values["source_url"])
        if (kid not in approved or kid != 1000490
                or item["legal_name"] != "Center for Strategic and International Studies, Inc."
                or item["tab"] != "T03" or set(refs) != refs_needed
                or item["case_id"] != "3:11-cv-00292" or item["settlement_amount_usd"] != 65000
                or item["filing_date"] != "2024-11-08" or (kid, pdf) in seen
                or item["status"] != "historical_settlement_reported_in_court_filing"):
            raise ValueError("Settlement must match the approved institution, filing and case")
        links = {}
        for key, ref in refs.items():
            href = public_url(ref["source_url"])
            url = urlsplit(href or "")
            if ((url.scheme, url.netloc) != ("https", "www.lpf-law.com")
                    or not url.path.endswith(".pdf") or url.query or url.fragment
                    or not re.fullmatch(r"page=[1-9]\d*", ref["pointer"])
                    or not re.fullmatch(r"[0-9a-f]{64}", ref["source_sha256"])
                    or ref["locator_type"] not in {"pdf_page", "pdf_page_ocr"}
                    or not ref["quote"]):
                raise ValueError("Settlement requires exact archived native court filing evidence")
            links[key] = href + "#" + ref["pointer"]
        for kind in ("filing", "declaration"):
            stamp, row = (refs[f"{kind}_{key}"] for key in ("stamp", "settlement"))
            if (stamp["source_sha256"] != row["source_sha256"] or stamp["source_url"] != row["source_url"]
                    or "Filed 11/08/24" not in stamp["quote"]
                    or row["quote"].count(item["case_id"][2:]) != 1 or "65,000.00" not in row["quote"]):
                raise ValueError("Case number and settlement amount must occur in each stamped filing's table")
        if (pdf != refs["filing_settlement"]["source_url"]
                or item["legal_name"] not in refs["identity"]["quote"] or item["case_id"] not in refs["identity"]["quote"]):
            raise ValueError("Primary settlement filing and historical case identity disagree")
        title = display_value(values["risk_point"])
        desc = display_value(values["risk_desc"])
        if not title or not desc:
            raise ValueError("A factual public description is required")
        seen.add((kid, pdf))
        output.append({
            "kt_id": kid, "risk_point": title, "risk_desc": desc, "source_url": pdf,
            "source_urls": [pdf, links["filing_settlement"], links["declaration_settlement"], links["identity"]],
            "field_source_urls": {"risk_point": links["filing_settlement"], "risk_desc": links["declaration_settlement"],
                                  "source_document_dates": links["filing_stamp"]},
            "source_document_dates": [{"day": item["filing_date"], "kind": "court_filing_date", "url": links["filing_stamp"]}],
        })
    return output
