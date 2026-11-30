"""Project historical China-related commercial findings from official SEC orders."""
from datetime import datetime
import re

from archive_public_source_additions import official_disposition_pdf_link

SCHEMA = "zgclab.t05-sec-final-commercial-orders.v1"
SEC_PATHS = {"www.sec.gov": "/files/litigation/admin/"}
SEC_ORDER = re.compile(r"https://www\.sec\.gov/files/litigation/admin/(\d{4})/34-(\d+)\.pdf")
RELEASE_DATE = re.compile(r"Release No\. (\d+) / ([A-Z][a-z]+ \d{1,2}, \d{4})")
REMEDY = re.compile(
    r"disgorgement of \$([\d,]+) and prejudgment interest of \$([\d,]+), "
    r"for a total payment of \$([\d,]+)"
)
CHINA_COMMERCIAL_SCOPE = re.compile(
    r"business in The People’s Republic of China, "
    r"Hong Kong, and other countries in the Asia-Pacific region\."
)
SEC_RESPONDENTS = {1056514: ("JPMorgan Chase & Co.", "摩根大通")}


def project_sec_commercial_orders(group, approved, existing, public_url, display_value):
    if group["schema"] != SCHEMA:
        raise ValueError("Unsupported SEC commercial order format")
    seen = {(row["kt_id"], row.get("source_url", "").split("#", 1)[0]) for row in existing}
    evidence_keys = {"release", "respondent", "scope", "ordered_relief", "disposition", "findings"}
    for record in group["rows"]:
        kid, source = record["kt_id"], record["source_url"]
        path = SEC_ORDER.fullmatch(source)
        if (type(kid) is not int or kid not in approved or kid not in SEC_RESPONDENTS
                or record["tab"] != "T05" or not path or (kid, source) in seen
                or set(record["evidence"]) != evidence_keys):
            raise ValueError("SEC decision is outside scope or already represented")
        refs = record["evidence"]
        links = {key: official_disposition_pdf_link(ref, public_url, SEC_PATHS) for key, ref in refs.items()}
        if any(ref["source_url"] != source for ref in refs.values()) or len({r["source_sha256"] for r in refs.values()}) != 1:
            raise ValueError("SEC order references must belong to the same original")
        quotes = {key: ref["quote"] for key, ref in refs.items()}
        legal, name = SEC_RESPONDENTS[kid]
        release = RELEASE_DATE.fullmatch(quotes["release"])
        remedy = REMEDY.fullmatch(quotes["ordered_relief"])
        if (not release or release[1] != path[2] or quotes["respondent"] != f"against {legal}"
                or not CHINA_COMMERCIAL_SCOPE.fullmatch(quotes["scope"]) or not remedy
                or quotes["findings"] != "Chinese SOEs. A number of the referral hires resulted in business for JPMorgan APAC."
                or quotes["disposition"] != "Pursuant to Section 21C of the Exchange Act, Respondent cease and desist"):
            raise ValueError("SEC order identity, official result or explicit China scope not bound")
        issued = datetime.strptime(release[2], "%B %d, %Y").date().isoformat()
        disgorgement, interest, total = (int(amount.replace(",", "")) for amount in remedy.groups())
        if issued[:4] != path[1] or min(disgorgement, interest) <= 0 or disgorgement + interest != total:
            raise ValueError("SEC dates or exact payment bases do not reconcile")
        point = f"美国证券交易委员会历史行政命令：{name}亚太投行业务推荐招聘案"
        description = (
            f"SEC 依据公司和解要约，于 {issued} 作出停止及禁止令（编号 34-{release[1]}）。"
            "命令记载其在中国内地、香港及亚太其他地区经营投行业务，并记载中国国有企业推荐招聘涉及的商业往来。"
            f"命令要求缴付追缴款 {disgorgement:,} 美元、裁决前利息 {interest:,} 美元，合计 {total:,} 美元。"
        )
        if display_value(point) != point or display_value(description) != description:
            raise ValueError("SEC description exceeds archive display fields")
        seen.add((kid, source))
        yield {
            "kt_id": kid, "risk_point": point, "risk_desc": description, "source_url": source,
            "source_urls": [source, *dict.fromkeys(links.values())],
            "field_source_urls": {"risk_point": links["release"], "risk_desc": links["scope"]},
            "source_document_dates": [{"kind": "regulatory_decision_issue_date", "day": issued,
                                       "url": links["release"]}],
        }
