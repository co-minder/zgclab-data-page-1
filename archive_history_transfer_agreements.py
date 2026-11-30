"""Project signed university transfer articulation agreements into cooperation T14."""
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

PURPOSE = re.compile(
    r"The purpose of this Agreement is to facilitate the transfer and degree completion of students earning the "
    r"(?P<entry>Associate of (?:Applied )?(?:Arts|Science)(?:(?: in | - )[A-Za-z][A-Za-z &-]*?)?) "
    r"at [A-Za-z0-9 &-]+? to the "
    r"(?P<degree>Bachelor of (?:Arts|Science) in [A-Za-z][A-Za-z &-]*?)"
    r"(?: at [A-Za-z0-9 &-]+)?[.]"
)


def transfer_degree_fields(literal, major):
    """Extract original-language degrees only from an exact purpose clause."""
    match = PURPOSE.fullmatch(" ".join(literal.split()))
    if not match:
        return {}
    entry, degree = match.group("entry", "degree")
    if degree.rsplit(" in ", 1)[-1] != major:
        return {}
    return {"transfer_entry_degree": entry, "transfer_target_degree": degree}



def party_key(name):
    text = " ".join(re.findall(r"[a-z0-9]+", name.casefold()))
    return " " + re.sub(r"\basu\b", "arkansas state university",
                         re.sub(r"\bu of a\b", "university of arkansas", text)) + " "


def transfer_agreements(group, approved, existing, public_url):
    if not group:
        return
    catalog = group["catalog_url"]
    prefix = "https://www.astate.edu/admissions-and-aid/undergraduate-admissions/transfer-partnerships-with-other-institutions/"
    majors = {"Accounting": "会计学理学学士转学衔接", "Sociology": "社会学文学学士转学衔接",
              "English": "英语文学学士转学衔接", "Communication Studies": "传播学文学学士转学衔接"}
    schema = group["schema"]
    subject_label = majors.get(group.get("major"))
    if schema == "official_history_transfer_agreements/v1":
        subject_label = "历史学学士转学衔接"
    elif schema != "official_degree_transfer_agreements/v1":
        raise ValueError("Unexpected transfer agreement source schema")
    if (not subject_label or catalog != prefix + "index.html"
            or not re.fullmatch(r"[a-f0-9]{64}", group["catalog_sha256"])):
        raise ValueError("Transfer agreements need the official catalog receipt")
    required = {"party_a", "party_b", "project_name", "cooperation_status", "source_url"}
    existing_urls = {row.get("source_url") for row in existing}
    seen = set()
    for row in group["rows"]:
        kid, values, refs = row["kt_id"], row["values"], row["field_evidence"]
        if kid not in approved:
            continue
        url = public_url(values["source_url"])
        key = kid, values["party_b"].casefold(), values["project_name"]
        if schema == "official_degree_transfer_agreements/v1":
            partner = row["catalog_partner"]
            names = sorted((party_key(partner["source_literal"]), party_key(values["party_b"])), key=len)
            if (evidence_url(partner) != catalog or partner["source_sha256"] != group["catalog_sha256"]
                    or not names[0].strip() or names[0] not in names[1]):
                raise ValueError("PDF institution differs from the catalogue partner")
        if (type(kid) is not int or kid != 1002550 or row["tab"] != "T14" or values["project_name"] != subject_label
                or not required <= values.keys() <= required | {"time_period"}
                or refs.keys() != values.keys() or key in seen or url in existing_urls or not url
                or not url.startswith(prefix + "agreements-with-other-schools/")
                or urlsplit(url).query or urlsplit(url).fragment
                or evidence_url(refs["source_url"]) != catalog
                or refs["source_url"]["source_sha256"] != group["catalog_sha256"]
                or refs["source_url"]["source_literal"] != url
                or any(evidence_url(refs[field]) != url or refs[field]["source_sha256"] != row["pdf_sha256"]
                       for field in refs.keys() - {"source_url"})
                or values["party_a"] != refs["party_a"]["source_literal"]
                or values["party_b"] != refs["party_b"]["source_literal"]):
            raise ValueError("Transfer agreement must retain distinct institutions and its linked official PDF")
        seen.add(key)
        existing_urls.add(url)
        major = "History" if schema == "official_history_transfer_agreements/v1" else group["major"]
        degrees = transfer_degree_fields(refs["project_name"]["source_literal"], major)
        links = {field: evidence_url(ref) for field, ref in refs.items() if field != "source_url"}
        links.update({field: url + "#page=1" for field in degrees})
        yield {"kt_id": kid, **values, **degrees, "field_source_urls": links}
