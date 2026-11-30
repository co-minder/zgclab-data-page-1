"""Project dated statutory accounts by local reporting holder and ultimate parent."""
from calendar import month_name
from collections import defaultdict
from datetime import date
import re
import unicodedata

from archive_public_source_additions import evidence_url

BASE = "https://find-and-update.company-information.service.gov.uk/company/"
FILERS = {
    1056630: (
        "00122953", "IBM United Kingdom Holdings Limited", "International Business Machines Corporation",
        "ordinary equity and voting rights", "intemationalbusinessmachines",
    ),
    2572960: (
        "08126561", "Cisco Systems Holdings UK Limited", "Cisco Systems, Inc.",
        "ownership interest and voting rights", "ciscosystemsinc",
    ),
}
CORE_FIELDS = {"entity_name", "filing_holder", "filing_stake_percent", "filing_stake_basis",
               "filing_period_end", "scope_in_filing"}
OPTIONAL_FIELDS = {"filing_holding_route", "filing_operating_status", "filing_registered_office_country"}
OPERATING_STATUSES = {"trading", "non-trading", "dormant", "in liquidation"}

def identity(name):
    normalized = unicodedata.normalize("NFKC", name).casefold()
    return "".join(char for char in normalized if char.isalnum())

def filing_url(ref):
    first, last = ref["first_ocr_line"], ref["last_ocr_line"]
    page = ref["pdf_page"]
    if any(type(value) is not int or value < 1 for value in (first, last, page)) or first > last:
        raise ValueError("Invalid filed accounts page locator")
    return evidence_url({**ref, "locator": f"pdf-page={page};ocr-lines={first}-{last}"})

def verified_values(item, approved):
    kid, fields, refs = item["kt_id"], item["fields"], item["evidence"]
    if type(kid) is not int or kid not in approved or kid not in FILERS:
        raise ValueError("UK subsidiary filer is outside approved scope")
    number, holder, ultimate, basis, source_name = FILERS[kid]
    url = item["source_url"]
    period = date.fromisoformat(fields["filing_period_end"])
    period_text = f"{period.day} {month_name[period.month]} {period.year}"
    origin = re.fullmatch(re.escape(BASE) + number + r"/filing-history/[A-Za-z0-9_-]+/document", url)
    evidence_names = {"holding", "ownership_scope", "ultimate_parent", "period"}
    if kid == 2572960:
        evidence_names.add("direct_marker")
    if (not origin or not CORE_FIELDS <= fields.keys() <= CORE_FIELDS | OPTIONAL_FIELDS
            or any(not isinstance(v, str) or not v.strip() for k, v in fields.items() if k != "filing_stake_percent")
            or fields["filing_holder"] != holder or fields["filing_stake_basis"] != basis
            or refs.keys() != evidence_names or any(filing_url(ref) != url for ref in refs.values())
            or len({ref["source_sha256"] for ref in refs.values()}) != 1
            or source_name not in identity(refs["ultimate_parent"]["quote"])
                and identity(ultimate) not in identity(refs["ultimate_parent"]["quote"])
            or period.isoformat() != fields["filing_period_end"] or period_text not in refs["period"]["quote"]
            or fields["scope_in_filing"] not in {"direct", "indirect"}
            or fields.get("filing_operating_status", "trading") not in OPERATING_STATUSES
            or type(fields["filing_stake_percent"]) is not int
            or fields["filing_stake_percent"] not in {89, 100}
            or identity(fields["entity_name"]) not in identity(refs["holding"]["quote"])
            or str(fields["filing_stake_percent"]) + "%" not in refs["holding"]["quote"]):
        raise ValueError("Filed accounts evidence does not establish an exact scoped interest")
    if kid == 2572960 and fields["scope_in_filing"] == "direct" and fields.get("filing_holding_route") != holder:
        raise ValueError("Direct reporting-holder relationship requires the filed controller")
    if kid == 1056630 and fields.get("filing_holding_route") not in {holder, "IBM United Kingdom Limited"}:
        raise ValueError("Unknown IBM UK holding chain")
    values = dict(fields, filing_ultimate_parent=ultimate)
    values["filing_stake_percent"] = f"{values['filing_stake_percent']}%"
    values["filing_stake_basis"] = {
        "ordinary equity and voting rights": "普通股权益及表决权",
        "ownership interest and voting rights": "所有权权益及表决权",
    }[basis]
    values["scope_in_filing"] = {"direct": "申报方直接持有", "indirect": "申报方间接持有"}[fields["scope_in_filing"]]
    if status := values.get("filing_operating_status"):
        values["filing_operating_status"] = {
            "trading": "运营", "non-trading": "无经营活动", "dormant": "休眠", "in liquidation": "清算中",
        }[status]
    evidence_for = {"filing_holder": "ultimate_parent", "filing_ultimate_parent": "ultimate_parent",
                    "scope_in_filing": "direct_marker" if kid == 2572960 else "ownership_scope",
                    "filing_stake_basis": "ownership_scope", "filing_period_end": "period",
                    "filing_holding_route": "ownership_scope"}
    links = {field: f"{url}#page={refs[evidence_for.get(field, 'holding')]['pdf_page']}" for field in values}
    return values, links

def apply_filed_subsidiaries(group, approved, existing):
    """Merge first exact named fills and keep later disclosures as separately dated observations."""
    if group["schema"] != "zgclab.t12-companies-house-subsidiary-holdings.v1":
        raise ValueError("Unexpected Companies House accounts overlay")
    by_name = defaultdict(list)
    for row in existing:
        by_name[row["kt_id"], identity(row["entity_name"])].append(row)
    incoming = set()
    mutations, additions = [], []
    for item in group["rows"]:
        values, links = verified_values(item, approved)
        kid = item["kt_id"]
        entity = values["entity_name"]
        key = kid, identity(entity)
        period_key = key, values["filing_period_end"]
        if period_key in incoming:
            raise ValueError("Duplicate company and reporting period in filed accounts")
        incoming.add(period_key)
        matches = by_name[key]
        expected = item["existing_entity_name"]
        if expected and not any(row["entity_name"] == expected for row in matches):
            raise ValueError("Filed company no longer matches its exact proposed target")
        published_period = [row for row in matches if row.get("filing_period_end") == values["filing_period_end"]]
        if published_period:
            if len(published_period) != 1 or any(published_period[0].get(k) != v for k, v in values.items() if k != "entity_name"):
                raise ValueError("Conflicting disclosures in the same company and reporting period")
            continue
        old = [row for row in matches if row["entity_name"] == expected and not row.get("filing_period_end")]
        if len(old) > 1:
            raise ValueError("Ambiguous undated base for filed company")
        values["filing_relationship_coverage"] = (
            "已有关系补充" if old else "已有关系的另一报告期" if matches else "新增披露关系"
        )
        links["filing_relationship_coverage"] = links["filing_period_end"]
        home = item["source_url"]
        if old:
            values.pop("entity_name")
            links.pop("entity_name")
            mutations.append((old[0], values, links))
        else:
            new = dict(kt_id=kid, control_basis="subsidiary", source_url=home, source_urls=[home],
                       field_source_urls=links, **values)
            additions.append(new)
        old_row = old[0] if old else None
        by_name[key] = [row for row in matches if row is not old_row]
        display_name = old_row["entity_name"] if old_row is not None else entity
        by_name[key].append(dict(kt_id=kid, **({"entity_name": display_name} | values)))
    for row, values, links in mutations:
        row.update(values)
        row.setdefault("field_source_urls", {}).update(links)
    return additions
