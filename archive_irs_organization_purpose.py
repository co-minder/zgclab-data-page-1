"""Project explicit T01 nonprofit purpose and legal formation year from Form 990."""
from collections import defaultdict
from datetime import date
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

FILER_IDS = {
    1000480: "951958142",
    1000490: "521501082",
    1001190: "520742294",
    1001210: "530196577",
    1001270: "208084828",
    1001290: "131628168",
    1001350: "134174402",
}
H = "/irs:Return/irs:ReturnHeader"
F = "/irs:Return/irs:ReturnData/irs:IRS990"
S = "/irs:Return/irs:ReturnData/irs:IRS990ScheduleO/irs:SupplementalInformationDetail"
FIELDS = {"irs_reported_formation_year", "irs_organization_purpose", "irs_purpose_reporting_period_end"}
POINTERS = {
    "filer_ein": H + "/irs:Filer/irs:EIN",
    "filer_name": H + "/irs:Filer/irs:BusinessName/*[starts-with(local-name(),'BusinessNameLine')]",
    "return_type": H + "/irs:ReturnTypeCd",
    "single_filer": F + "/irs:GroupReturnForAffiliatesInd",
    "period_start": H + "/irs:TaxPeriodBeginDt",
    "period_end": H + "/irs:TaxPeriodEndDt",
    "formation": F + "/irs:FormationYr",
    "part_iii_line_1": F + "/irs:MissionDesc",
}
SCHEDULE_PROOFS = {"mission_schedule_label", "mission_schedule_text"}

def validated_values(item, approved):
    kid, values, proof = item["kt_id"], item["values"], item["proof"]
    if (kid not in approved or kid not in FILER_IDS or values.keys() != FIELDS
            or set(proof) not in (set(POINTERS), set(POINTERS) | SCHEDULE_PROOFS)
            or any(proof[slot]["pointer"] != path for slot, path in POINTERS.items())):
        raise ValueError("Unexpected organization purpose filing or locator")
    source = evidence_url(proof["formation"])
    address = urlsplit(source)
    native_member = re.fullmatch(r"/pub/epostcard/990/xml/(20\d{2})/\1_TEOS_XML_\d{2}[A-Z]\.zip", address.path)
    if (address.netloc != "apps.irs.gov" or address.query or not native_member
            or not re.fullmatch(r"\d{18}_public\.xml", address.fragment)
            or any(evidence_url(ref) != source for ref in proof.values())
            or len({ref["source_sha256"] for ref in proof.values()}) != 1
            or proof["filer_ein"]["quote"] != FILER_IDS[kid] or proof["return_type"]["quote"] != "990"
            or proof["single_filer"]["quote"] not in {"0", "false"}):
        raise ValueError("Purpose must use the exact approved single-organization IRS return")
    start, end = (date.fromisoformat(proof[field]["quote"]) for field in ("period_start", "period_end"))
    formation = proof["formation"]["quote"]
    if (not 350 <= (end - start).days + 1 <= 380 or not re.fullmatch(r"[12]\d{3}", formation)
            or int(formation) > end.year or values["irs_reported_formation_year"] != formation
            or values["irs_purpose_reporting_period_end"] != end.isoformat()):
        raise ValueError("Formation year and purpose period must retain the filed values")
    purpose = proof["part_iii_line_1"]["quote"]
    if re.search(r"\bsee\s+schedule o\b", purpose, re.I):
        label, continuation = (proof.get(key) for key in ("mission_schedule_label", "mission_schedule_text"))
        match = label and re.fullmatch(re.escape(S) + r"\[([1-9]\d*)\]/irs:FormAndLineReferenceDesc", label["pointer"])
        if (not match or not continuation or continuation["pointer"] != f"{S}[{match[1]}]/irs:ExplanationTxt"
                or not re.search(r"\bpart III\s*,\s*line 1\b.*\bmission\b", label["quote"], re.I)):
            raise ValueError("Schedule O passage must continue Part III line 1")
        purpose = continuation["quote"]
    elif SCHEDULE_PROOFS & proof.keys():
        raise ValueError("Unexpected Schedule O supplemental purpose")
    if purpose != values["irs_organization_purpose"] or not 25 <= len(purpose) <= 2200:
        raise ValueError("Purpose must match the filer's declared mission")
    return values, source

def fill_irs_purposes(group, approved, rows, baseline_sha):
    if (group["schema"] != "zgclab.t01-irs-purpose-overlay.v1"
            or group["baseline_sha256"] != baseline_sha):
        raise ValueError("Purpose overlay requires exact protected T01 baseline")
    scopes = defaultdict(list)
    for row in rows:
        scopes[row["kt_id"], row["kt_org_name"]].append(row)
    seen, pending = set(), []
    for item in group["rows"]:
        kid = item["kt_id"]
        target = scopes[kid, item["target_org_name"]]
        if kid in seen or len(target) != 1 or FIELDS & target[0].keys():
            raise ValueError("Purpose first fill requires one distinct exact institution")
        seen.add(kid)
        values, source = validated_values(item, approved)
        pending.append((target[0], values, source))
    for row, values, source in pending:
        row.update(values)
        row.setdefault("field_source_urls", {}).update(dict.fromkeys(values, source))
    return len(pending)
