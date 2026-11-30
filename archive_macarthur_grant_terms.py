"""Add precisely reported MacArthur grant terms to existing award rows."""
from collections import defaultdict
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

SOURCES = {
    1001190: ("Atlantic Council of the United States", "atlantic-council-of-the-united-states-1433"),
    1001270: ("Center for a New American Security", "center-for-a-new-american-security-41789"),
    1001290: ("Council on Foreign Relations", "council-on-foreign-relations-252"),
}
TERM = re.compile(r"((?:19|20)\d{2})\s*\(\s*(?:(\d+)\s+years?)?\s*(?:(\d+)\s+months?)?\s*\)")
FIELDS = {"grant_duration_months", "grant_funder_category"}

def grant_term(heading):
    match = TERM.fullmatch(heading)
    if not match:
        raise ValueError("Missing grant duration in donor card heading")
    months = 12 * int(match[2] or 0) + int(match[3] or 0)
    if not 1 <= months <= 240:
        raise ValueError("Grant duration is outside the published whole-month range")
    return match[1], months

def award_identity(row):
    keys = ("kt_id","source_url","funder_name","award_year","funder_amount","assistance_purpose")
    content = json.dumps([row[key] for key in keys], ensure_ascii=False, separators=(",", ":"))
    return sha256(content.encode()).hexdigest()

def known_grantee_url(kid):
    return f"https://www.macfound.org/grantee/{SOURCES[kid][1]}/"

def fill_macarthur_terms(group, approved, existing, baseline_sha):
    """Verify source literals and merge fields of the same published award."""
    if (group["schema"] != "zgclab.t11-macarthur-grant-terms.v1"
            or group["baseline_sha256"] != baseline_sha):
        raise ValueError("MacArthur awards require their exact T11 baseline")
    indexed = defaultdict(list)
    for row in existing:
        if row.get("funder_name") == "MacArthur Foundation" and all(row.get(k) for k in
                ("kt_id", "source_url", "award_year", "funder_amount", "assistance_purpose")):
            indexed[award_identity(row)].append(row)
    seen, pending = set(), []
    for item in group["rows"]:
        kid, digest, values, refs = item["kt_id"], item["target_award_sha256"], item["values"], item["evidence"]
        targets = indexed[digest]
        if (kid not in approved or kid not in SOURCES or digest in seen or len(targets) != 1
                or not {"grant_duration_months"} <= values.keys() <= FIELDS
                or set(refs) != {"issuer_grantee","heading","amount","purpose"} | ({"category"} if "grant_funder_category" in values else set())):
            raise ValueError("Grant term requires one exact approved award")
        seen.add(digest)
        row = targets[0]
        source = known_grantee_url(kid)
        if (row["kt_id"] != kid or row["source_url"] != source or FIELDS & row.keys()
                or any(evidence_url(ref) != source or not ref["xpath"].startswith("/html/") for ref in refs.values())
                or len({ref["sha256"] for ref in refs.values()}) != 1
                or refs["issuer_grantee"]["quote"] != SOURCES[kid][0]):
            raise ValueError("Publication or public grantee source differs from exact award")
        year, months = grant_term(refs["heading"]["quote"])
        card_path = refs["heading"]["xpath"].rsplit("/",2)[0]
        if (year != row["award_year"] or type(values["grant_duration_months"]) is not int
                or months != values["grant_duration_months"]
                or not re.fullmatch(r"\$\d[\d,]*", refs["amount"]["quote"])
                or not row["funder_amount"].startswith(refs["amount"]["quote"] + "（")
                or refs["purpose"]["quote"] != row["assistance_purpose"]
                or any(not ref["xpath"].startswith(card_path + "/") for key,ref in refs.items() if key != "issuer_grantee")):
            raise ValueError("Award provenance must bind term, purpose, and amount to the same grant card")
        if category := values.get("grant_funder_category"):
            link = urlsplit(refs["category"]["category_url"])
            if (category != refs["category"]["quote"] or not 1 <= len(category) <= 90
                    or link.scheme != "https" or link.netloc != "www.macfound.org"
                    or not re.fullmatch(r"/programs/(?:bigbets|field-support|pastwork)/[a-z0-9_-]+/",link.path)):
                raise ValueError("Grant category must be declared on the donor card")
        pending.append((row,values,source))
    for row, values, source in pending:
        row.update(values)
        row.setdefault("field_source_urls",{}).update(dict.fromkeys(values,source))
    return len(pending)
