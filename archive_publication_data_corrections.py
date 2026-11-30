"""Project dated official notices of corrected public quantitative data."""
from datetime import date
import re
from urllib.parse import urlsplit

HOSTS = {1001210: "www.brookings.edu", 1001290: "www.cfr.org"}


def publication_data_corrections(group, approved, existing, public_url, display_value):
    if group["schema"] != "public-first-party-publication-data-corrections/v1":
        raise ValueError("Unsupported publication correction evidence")
    seen = {(row["kt_id"], row.get("source_url", "").split("#", 1)[0]) for row in existing}
    output = []
    for item in group["rows"]:
        kid, values, refs = (item[k] for k in ("kt_id", "values", "evidence"))
        href = public_url(values["source_url"])
        url = urlsplit(href or "")
        day = date.fromisoformat(item["publication_date"]).isoformat()
        if (kid not in approved or item["status"] != "historical_publication_corrected" or item["tab"] != "T04"
                or url.scheme != "https" or kid not in HOSTS or url.netloc != HOSTS[kid]
                or url.query or url.fragment or not url.path.startswith("/articles/")
                or (kid, href) in seen or set(refs) != {"title", "correction", "publication_date"}
                or not refs["publication_date"]["quote"].startswith(day + "T")):
            raise ValueError("Publication correction must have exact approved institutional scope and date")
        if (len({ref["source_sha256"] for ref in refs.values()}) != 1
                or any(ref["source_url"] != href or ref["locator_type"] != "html_xpath"
                       or not ref["pointer"].startswith("/html/") or not ref["quote"]
                       or not re.fullmatch(r"[0-9a-f]{64}", ref["source_sha256"]) for ref in refs.values())):
            raise ValueError("Publication correction evidence must identify the same native capture")
        title = display_value(values["risk_point"])
        description = display_value(values["risk_desc"])
        if not title or not description:
            raise ValueError("Publication correction needs a factual title and description")
        seen.add((kid, href))
        output.append({
            "kt_id": kid,
            "risk_point": title,
            "risk_desc": description,
            "source_url": href,
            "source_urls": [href],
            "field_source_urls": {"risk_point": href, "risk_desc": href, "source_document_dates": href},
            "source_document_dates": [{"day": day, "kind": "article_publication_date", "url": href}],
        })
    return output
