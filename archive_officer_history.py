"""Fill professional histories from a signed public issuer officer table."""
from collections import defaultdict
import re
from urllib.parse import urlsplit
import unicodedata

IDENTITY = ("kt_id", "person_name", "position", "source_url")
ISSUER_HOSTS = {1056514: "www.jpmorganchase.com"}
def person_key(name):
    words = unicodedata.normalize("NFKC", name).casefold()
    return tuple(x for x in re.findall(r"[a-z]+", words) if len(x)>1)

def fill_officer_history(rows, batch, public_url, display_value):
    if batch.get("schema") != "issuer_public_officer_history/v1":
        raise ValueError("Unsupported issuer public officer history")
    existing = defaultdict(list)
    for row in rows:
        existing[tuple(row.get(k) for k in IDENTITY)].append(row)
    planned, seen = [], set()
    for item in batch["rows"]:
        match, source = item["match"], item["source_url"]
        identity = tuple(match[k] for k in IDENTITY)
        current = existing[identity]
        page = item["physical_page"]
        alias = person_key(item["source_name"])
        person = person_key(match["person_name"])
        # James is the name used in the filing for this existing issuer role.
        if match["kt_id"] == 1056514 and person == ("jamie","dimon") and alias == ("james","dimon"):
            person = alias
        if (set(match) != set(IDENTITY) or identity in seen or len(current)!=1 or current[0].get("career_exp")
                or not alias or alias!=person or public_url(source)!=source
                or urlsplit(source).hostname!=ISSUER_HOSTS.get(match["kt_id"])
                or not urlsplit(source).path.startswith("/content/dam/jpmc/jpmorgan-chase-and-co/investor-relations/")
                or not urlsplit(source).path.endswith(".pdf")
                or not re.fullmatch(r"[0-9a-f]{64}", item["source_sha256"])
                or type(page) is not int or page<1 or not item["source_fragments"]):
            raise ValueError("Officer history must match a vacant role and exact public filing")
        value = display_value(item["career_exp"])
        if not value:
            raise ValueError("Missing public professional history")
        seen.add(identity)
        planned.append((current[0], value, source + "#page=" + str(page)))
    for row, value, citation in planned:
        row["career_exp"] = value
        row.setdefault("field_source_urls", {})["career_exp"] = citation
    return len(planned)
