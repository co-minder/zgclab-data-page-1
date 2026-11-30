"""Project official document dates with the original scope of each date."""

from collections import defaultdict
from datetime import date
import re


RISK_DATE_KINDS = {
    "report_document_date", "source_document_date", "records_schedule_case_closure_date",
    "report_publication_date", "regulatory_document_date", "decision_document_date",
    "historical_audit_as_of_date", "regulatory_order_effective_date", "regulatory_order_public_notice_date",
    "regulatory_order_termination_date", "regulatory_order_termination_notice_date",
    "regulatory_decision_issue_date",
}


def fill_risk_source_dates(tab, records, group, baseline_sha, public_url):
    """Link each public date to exactly one existing row, without changing discovery or ratings."""
    if group["schema"] != "official_risk_existing_row_dates/v1" or group["existing_table_sha256"][tab] != baseline_sha:
        raise ValueError("Official document dates require their exact archived publication baseline")
    index = defaultdict(list)
    for row in records:
        index[row["kt_id"], row["source_url"]].append(row)
    grouped = defaultdict(list)
    seen = set()
    for item in group["rows"]:
        if item["tab"] != tab:
            continue
        key = int(item["kt_id"]), item["key_source_url"]
        day, kind = item["date"], item["date_kind"]
        url = public_url(item["source_url"])
        marker = key, kind
        if (len(index[key]) != 1 or marker in seen or kind not in RISK_DATE_KINDS or not url
                or date.fromisoformat(day).isoformat() != day or not item["source_pointer_verified"]
                or not re.fullmatch(r"[0-9a-f]{64}", item["source_sha256"])
                or not item["verified_locator"] or not item["source_literal"]
                or index[key][0].get("discover_time") != item["existing_discover_time"]):
            raise ValueError("Official date needs a single existing row and an exact original locator")
        page = re.fullmatch(r"page:([1-9][0-9]*)", item["verified_locator"])
        if page and not url.rsplit("#", 1)[-1].startswith("page="):
            url = url.split("#", 1)[0] + "#page=" + page[1]
        grouped[key].append({"day": day, "kind": kind, "url": url})
        seen.add(marker)
    for key, values in grouped.items():
        row, = index[key]
        if row.get("source_document_dates"):
            raise ValueError("Official date batch would replace existing document dates")
        row["source_document_dates"] = sorted(values, key=lambda chunk: (chunk["day"], chunk["kind"]))
        row.setdefault("field_source_urls", {})["source_document_dates"] = values[0]["url"]


def fill_founding_dates(records, group, baseline_sha):
    """Fill establishment dates with source precision and narrowly scoped value corrections."""
    from archive_public_source_additions import evidence_url

    if group["schema"] != "zgclab.t01-authoritative-founding.v1" or group["baseline_sha256"] != baseline_sha:
        raise ValueError("Official founding facts require their exact profile baseline")
    indexed = defaultdict(list)
    for row in records:
        indexed[row["kt_id"]].append(row)
    seen = set()
    bases = {
        "issuer_declared_legal_formation", "issuer_declared_legal_incorporation",
        "issuer_declared_organization_founding", "issuer_declared_institution_formation_by_merger",
        "irs_public_return_declared_formation_year", "issuer_declared_corporate_founding",
        "charter_declared_legal_incorporation", "issuer_declared_nonprofit_organization_founding",
    }
    for item in group["rows"]:
        kid, source = item["kt_id"], item["source_url"]
        old, values = item["previous_value"], item["values"]
        precision, day = values["founding_date_precision"], values["kt_establish_time"]
        refs = item["field_evidence"]["kt_establish_time"]
        if (item["tab"] != "T01" or len(indexed[kid]) != 1 or kid in seen
                or set(values) != {"kt_establish_time", "founding_date_precision", "founding_date_basis", "founding_source_url"}
                or values["founding_date_basis"] not in bases or precision not in {"day", "year"}
                or (precision == "day" and date.fromisoformat(day).isoformat() != day)
                or (precision == "year" and not re.fullmatch(r"[12][0-9]{3}", day))
                or values["founding_source_url"] != source or not refs
                or source not in {evidence_url(ref) for ref in refs}):
            raise ValueError("Establishment date must preserve a unique profile, original precision and meaning")
        row, = indexed[kid]
        allowed = item["patch_kind"] == "first_fill" and old is None
        allowed |= item["patch_kind"] == "reviewed_correction" and kid == 1056630 and old == "2009"
        if not allowed or (row.get("kt_establish_time") or None) != old:
            raise ValueError("Establishment date would replace a different existing claim")
        row.update(values)
        row.setdefault("field_source_urls", {})["kt_establish_time"] = source
        seen.add(kid)


def fill_roster_classifications(rows, group, approved, full_roster):
    if not group:
        return
    if (group["schema"] != "zgclab.archive-roster-classification.v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["roster_sha256"])):
        raise ValueError("Display classifications require the selected institution roster")
    by_id = {record["kt_id"]: record for record in group["rows"]}
    if set(by_id) != full_roster or len(by_id) != len(group["rows"]):
        raise ValueError("Roster classifications do not match the institution scope")
    required = {"kt_org_name", "kt_country", "kt_type"}
    for row in rows:
        kid = row["kt_id"]
        if kid not in approved:
            continue
        record = by_id[kid]
        values = record["values"]
        if values.keys() != required or not all(isinstance(value,str) and value.strip() for value in values.values()):
            raise ValueError("Institution roster labels are incomplete")
        fill = {field: value for field, value in values.items() if not row.get(field)}
        if fill:
            row.update(fill)
            row["roster_classification_fields"] = sorted(fill)
