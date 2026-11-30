"""Project dated official grant administration audit recommendations."""
from datetime import date
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

FIELDS = {"report_id", "approved_extension", "recommendation", "funding_scope",
          "publication_date", "landing_id"}


def grant_audit_recommendations(group, approved, existing, public_url, display_value):
    if not group:
        return []
    if group["schema"] != "public-organization-audit-recommendation/v1":
        raise ValueError("Unsupported administrative audit recommendation evidence")
    seen = {(row["kt_id"], row.get("source_url", "").split("#", 1)[0]) for row in existing}
    output = []
    for item in group["rows"]:
        kid, case, refs = item["kt_id"], item["report_id"], item["evidence"]
        day = date.fromisoformat(item["published_date"])
        links = {field: public_url(evidence_url(ref)) for field, ref in refs.items()}
        if (item["tab"] != "T02" or kid not in approved or set(refs) != FIELDS
                or any(not url or urlsplit(url).hostname != "oig.justice.gov" for url in links.values())
                or not re.fullmatch(r"GR-\d{2}-\d{2}-\d{3}", case)
                or day.isoformat() != item["published_date"]
                or refs["landing_id"]["quote"] != case or case not in refs["report_id"]["quote"]
                or refs["publication_date"]["quote"] != day.strftime("%B %-d, %Y")):
            raise ValueError("Grant audit recommendation requires exact OIG certification and report date")
        originals = {"report_id", "approved_extension", "recommendation", "funding_scope"}
        pdf = links["report_id"]
        original_digests = {refs[field]["source_sha256"] for field in originals}
        if (not pdf.endswith(".pdf") or len(original_digests) != 1 or not links["publication_date"] == links["landing_id"]
                or refs["publication_date"]["source_sha256"] != refs["landing_id"]["source_sha256"]
                or any(links[field] != pdf or not re.fullmatch(r"page=[1-9]\d*", refs[field]["pointer"])
                       for field in originals)
                or (kid,pdf) in seen):
            raise ValueError("Grant audit pages must identify one distinct published report")
        record_name, description = (display_value(item[key]) for key in ("title", "description"))
        if not record_name or not description:
            raise ValueError("Audit recommendation needs a factual display summary")
        seen.add((kid,pdf))
        page_links = {key: pdf + "#" + refs[key]["pointer"] for key in originals}
        output.append({"kt_id":kid,"risk_point":record_name,"risk_desc":description,"source_url":pdf,
                       "source_urls":[pdf,page_links["recommendation"],page_links["approved_extension"],links["publication_date"]],
                       "source_document_dates":[{"day":day.isoformat(),"kind":"report_publication_date",
                                                 "url":links["publication_date"]}],
                       "field_source_urls":{"risk_point":page_links["recommendation"],"risk_desc":page_links["funding_scope"]}})
    return output
