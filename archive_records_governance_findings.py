"""Project sealed, public organization-level recordkeeping evidence into T04."""
from calendar import month_name
from datetime import date
import re
from urllib.parse import unquote, urlsplit

from archive_public_source_additions import evidence_url
from nara_administrative_profile import POSTURE, PROFILE, verify_registry_evidence


SCHEMA = "t04_public_administrative_recordkeeping_replay/v1"
PROFILES = {
    "regulator_allegations_resolved_by_final_settlement_order": {
        "hosts": {"yosemite.epa.gov", "www.epa.gov"},
        "primary": "final_order",
        "description": ("finding", "final_order", "no_admission_of_facts"),
        "dates": {"order_filed_on": ("regulatory_document_date", "filing_stamp")},
    },
    "final_public_audit_finding": {
        "hosts": {"oig.justice.gov", "www.gao.gov", "www.oversight.gov", "www.stateoig.gov"},
        "primary": "finding",
        "description": ("finding", "impact", "corrective_action"),
        "dates": {"report_published_on": ("report_publication_date", "publication_date")},
    },
    "final_audit_finding_reported_in_official_followup": {
        "hosts": {"www.epa.gov"},
        "primary": "finding",
        "description": ("finding", "audit_issued", "followup_status"),
        "dates": {},
    },
    "closed_records_disposition_finding": {
        "hosts": {"www.archives.gov", "archives.gov"},
        "primary": "finding",
        "description": ("finding", "retention", "partial_restoration", "case_closed"),
        "dates": {"closure_letter_on": ("records_schedule_case_closure_date", "closure_date")},
    },
}


PROFILES[POSTURE] = PROFILE


def _source_key(value):
    parsed = urlsplit(value)
    return parsed.hostname.casefold(), unquote(parsed.path).rstrip("/")


def _located_url(ref, hosts, public_url):
    address = public_url(evidence_url({**ref, "quote": ref["evidence_fragment"]}))
    if not address:
        raise ValueError("Records finding evidence requires a public original")
    parsed = urlsplit(address)
    if (parsed.scheme != "https" or parsed.hostname not in hosts
            or ref["object_path"] != "objects/" + ref["source_sha256"]):
        raise ValueError("Records finding must retain its original authority and object")
    if ref["locator_type"] == "pdf_page":
        pointer = re.fullmatch(r"page=[1-9][0-9]*", ref["pointer"])
        if not pointer:
            raise ValueError("Records finding needs a physical PDF page")
        address = address.split("#", 1)[0] + "#" + pointer[0]
    elif ref["locator_type"] != "html_xpath" or not ref["pointer"].startswith("/html/"):
        raise ValueError("Unsupported records finding locator")
    return address


def _document_dates(date_roles, supported, evidence, hosts, public_url):
    if not date_roles.keys() <= supported.keys():
        raise ValueError("Unexpected records finding document date role")
    result = []
    for role, day in sorted(date_roles.items()):
        kind, field = supported[role]
        parsed = date.fromisoformat(day)
        english = f"{month_name[parsed.month]} {parsed.day}, {parsed.year}"
        literal = evidence[field]["evidence_fragment"]
        if parsed.isoformat() != day or not (day in literal or english in literal):
            raise ValueError("Records finding document date must match the original")
        url = _located_url(evidence[field], hosts, public_url)
        result.append({"day": day, "kind": kind, "url": url})
    return result


def records_governance_findings(group, approved, existing, public_url, display_value):
    """Validate source posture, authority and provenance before returning any additions."""
    if group.get("schema") != SCHEMA or not group.get("rows"):
        raise ValueError("Unexpected records governance findings bundle")
    verify_registry_evidence(group)
    seen = {(row["kt_id"], _source_key(row["source_url"]))
            for row in existing if row.get("source_url")}
    existing_points = {(row["kt_id"], row["risk_point"]) for row in existing if row.get("risk_point")}
    cases = set()
    output = []
    for item in group["rows"]:
        kid, case = item["kt_id"], item["case_id"]
        profile = PROFILES.get(item["source_posture"])
        values, evidence = item["values"], item["evidence"]
        if (item["tab"] != "T04" or type(kid) is not int or kid not in approved
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,79}", case)
                or (kid, case) in cases or profile is None or not item["subject_scope"]
                or set(values) != {"risk_point", "risk_desc", "source_url"}
                or values["source_url"] != evidence["finding"]["source_url"]):
            raise ValueError("Unexpected records governance finding institution, case, or posture")
        point, desc = (display_value(values[key]) for key in ("risk_point", "risk_desc"))
        if not all(isinstance(value, str) and value for value in (point, desc)):
            raise ValueError("Records governance findings require public display text")
        if item["source_posture"] == "regulator_allegations_resolved_by_final_settlement_order":
            if not re.search(r"未承认或否认|不承认也不否认|neither admits nor denies", desc, re.I):
                raise ValueError("Settlement description must preserve no admission of specific facts")
        primary, refs, hosts = profile["primary"], profile["description"], profile["hosts"]
        citations = {field: _located_url(evidence[field], hosts, public_url)
                     for field in dict.fromkeys((primary, *refs))}
        main = citations[primary].split("#", 1)[0]
        links = list(dict.fromkeys(citations[field] for field in refs))
        source_keys = {(kid, _source_key(url)) for url in links + [main]}
        if source_keys & seen or (kid, point) in existing_points:
            raise ValueError("Records governance findings duplicate an existing case")
        seen.update(source_keys)
        existing_points.add((kid, point))
        cases.add((kid, case))
        record = {"kt_id": kid, "risk_point": point, "risk_desc": desc, "source_url": main,
                  "source_urls": list(dict.fromkeys([main, *links])),
                  "field_source_urls": {"risk_point": citations[primary], "risk_desc": citations["finding"]}}
        dates = _document_dates(item["document_date_roles"], profile["dates"], evidence, hosts, public_url)
        if dates:
            record["source_document_dates"] = dates
            record["field_source_urls"]["source_document_dates"] = dates[0]["url"]
        output.append(record)
    return output
