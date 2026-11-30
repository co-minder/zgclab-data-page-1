"""Fill selected prime-assistance rows with the authority's purpose and signed day."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import re

SCHEMA = "zgclab.t11-prime-award-purpose.v1"
HOST = "https://api.usaspending.gov/api/v2/awards/"
SCOPE = {1002550: ("ARKANSAS STATE UNIVERSITY", "TRMDNABWE872")}
AGENCIES = {"Department of Education", "Department of the Interior", "Department of Agriculture"}
FIELDS = {"assistance_purpose": "/description", "funding_signed_date": "/date_signed"}

def fingerprint(row):
    fields = ("kt_id", "funder_name", "funding_time", "funder_amount", "source_url")
    literal = json.dumps([row[k] for k in fields], ensure_ascii=False, separators=(",",":"))
    return sha256(literal.encode()).hexdigest()

def normalized_purpose(s):
    return " ".join(s.split())

def fill_prime_award_purposes(group, approved, existing, public_url):
    if group["schema"] != SCHEMA:
        raise ValueError("Unsupported T11 source schema")
    idx = {}
    for entry in existing:
        if (entry.get("kt_id") in SCOPE and entry.get("funder_name") in AGENCIES
                and (entry.get("source_url") or "").startswith(HOST)
                and all(entry.get(k) for k in ("funding_time", "funder_amount"))):
            idx.setdefault(fingerprint(entry), []).append(entry)
    pending = []
    seen = set()
    for record in group["rows"]:
        kid, source = record["kt_id"], record["source_url"]
        key, proof = record["target_sha256"], record["evidence"]
        award = re.fullmatch(re.escape(HOST)+r"(\d+)/", source)
        matched = idx.get(key, [])
        if (type(kid) is not int or kid not in approved or kid not in SCOPE or not award or not matched
                or len(matched)!=1 or public_url(source)!=source or key in seen or set(proof)!=set(FIELDS)):
            raise ValueError("T11 supplement must target one unique approved prime award")
        target=matched[0]
        seen.add(key)
        recipient, uei = SCOPE[kid]
        if (target["kt_id"]!=kid or target["source_url"]!=source or record["award_id"]!=award[1]
                or (record["recipient_name"],record["recipient_uei"])!=(recipient,uei)
                or record["awarding_agency"]!=target["funder_name"]
                or record["award_type"] not in {"03","04","05"}
                or set(FIELDS)&target.keys()
                or not re.fullmatch(r"[a-f0-9]{64}",record["source_sha256"])):
            raise ValueError("Award recipient, identity, financial assistance category or destination differs")
        start,end = (str(date.fromisoformat(record[key])) for key in ("performance_start","performance_end"))
        amount = re.fullmatch(r"([\d,]+\.\d{2}) USD（累计义务金额）",target["funder_amount"])
        if not amount or Decimal(amount[1].replace(",","")) != Decimal(record["total_obligation"]) or not start<=end or target["funding_time"]!=f"{start} 至 {end}":
            raise ValueError("Award performance period or obligations differ from the retained row")
        for key,pointer in FIELDS.items():
            ref=proof[key]
            if (set(ref)!={"pointer","literal"} or ref["pointer"]!=pointer
                    or not isinstance(ref["literal"],str) or not ref["literal"].strip()):
                raise ValueError("Award supplemental field lacks an official literal")
        purpose=normalized_purpose(proof["assistance_purpose"]["literal"])
        signed=proof["funding_signed_date"]["literal"]
        if not 25<=len(purpose)<=480 or str(date.fromisoformat(signed))!=signed or signed>end:
            raise ValueError("Invalid published purpose or separately declared signing date")
        pending.append((target,source,purpose,signed))
    for target,source,purpose,signed in pending:
        target.update(assistance_purpose=purpose,funding_signed_date=signed)
        target.setdefault("field_source_urls",{}).update(dict.fromkeys(FIELDS,source))
    return len(pending)
