"""Project completed state procurement reviews using the underlying official PDF pages."""
from datetime import date
import re
from urllib.parse import parse_qs, urlsplit

SCHEMA = "zgclab.state-procurement-review.v1"
FIELDS = {"risk_point", "risk_desc", "org_name", "relationship"}
RECEIPTS = {"report", "agenda", "case", "finding"}


def state_procurement_reviews(packets, approved, existing, public_url, display_value):
    seen_points = {(row["kt_id"], row.get("risk_point")) for row in existing}
    seen_urls = {(row["kt_id"], row.get("source_url")) for row in existing}
    for packet in packets:
        if (packet["schema"] != SCHEMA or packet["status"] != "candidate_only" or
                set(packet) != {"schema", "status", "case", "evidence", "candidate_rows"}):
            raise ValueError("Expected a sealed state procurement review")
        case, evidence = packet["case"], packet["evidence"]
        kid, identifier = case["ktid"], case["case_id"]
        (candidate,) = packet["candidate_rows"]
        values, fields = candidate["fields"], candidate["field_evidence"]
        if (type(kid) is not int or kid not in approved or candidate["tab"] != "T03" or candidate["ktid"] != kid or
                not re.fullmatch(r"RA[0-9]{6,14}", identifier) or
                date.fromisoformat(case["decision_on"]).isoformat() != case["decision_on"] or
                case["status"] != "legislative_review_complete_retrospective_request_recorded" or
                case["institution_role"] != "procurement authority and requesting party" or
                set(evidence) != RECEIPTS or set(values) != FIELDS | {"source_url", "source_urls"} or
                set(fields) != FIELDS or values["org_name"] != case["counterparty_legal_name"] or
                any(not isinstance(values[field], str) or not values[field] or
                     display_value(values[field]) != values[field] for field in FIELDS) or
                any(not refs or not set(refs) <= RECEIPTS for refs in fields.values())):
            raise ValueError("State procurement review lacks expected parties, fields, and review disposition")
        links = {}
        original = set()
        for label, ref in evidence.items():
            url = ref["source_url"]
            p = urlsplit(url)
            query = parse_qs(p.query, strict_parsing=True)
            parts = query.get("path", [])
            page = ref["physical_page"]
            if (p.scheme != "https" or p.netloc not in {"arkleg.state.ar.us", "www.arkleg.state.ar.us"} or
                    p.path != "/Home/FTPDocument" or p.fragment or set(query) != {"path"} or len(parts) != 1 or
                    not re.fullmatch(r"/Assembly/Meeting Attachments/[0-9]{3}/[0-9]+/[A-Za-z0-9 .,\-]+[.]pdf", parts[0]) or
                    public_url(url) != url or type(page) is not int or page < 1 or ref["locator_type"] != "pdf_page" or
                    not re.fullmatch(r"[a-f0-9]{64}", ref["source_sha256"]) or not ref["quote"]):
                raise ValueError("State procurement review needs a locatable official PDF page")
            links[label] = url + f"#page={page}"
            original.add((url, ref["source_sha256"]))
        documented_case = evidence["case"]["quote"]
        if (len(original) != 1 or any(item not in documented_case for item in
                (identifier, case["subject_legal_name"], case["counterparty_legal_name"])) or
                "not submitted for legislative review" not in evidence["finding"]["quote"] or
                "review and/or approval is complete" not in evidence["report"]["quote"] or
                "Ratification" not in evidence["agenda"]["quote"]):
            raise ValueError("Missing institutional procurement review facts")
        source, sources = values["source_url"], values["source_urls"]
        expected = {links[name] for refs in fields.values() for name in refs}
        point = (kid, values["risk_point"])
        if (source != links["finding"] or source != sources[0] or len(sources) != len(set(sources)) or
                set(sources) != expected or point in seen_points or (kid, source) in seen_urls):
            raise ValueError("State procurement review would duplicate or misstate the source")
        seen_points.add(point)
        seen_urls.add((kid, source))
        yield {**values, "kt_id": kid, "field_source_urls": {field: links[refs[0]] for field,refs in fields.items()}}
