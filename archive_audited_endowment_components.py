"""Apply additive T13 patches from two pinned institutional audits."""
import re

SOURCES = {
    1001210: ("Brookings’ Endowment", "https://www.brookings.edu/wp-content/uploads/2025/11/2025-Brookings-Institution-FS.pdf",
              "e58e2d63a1f6e55109d6256f3ec661b1400a16702708229212bdd034143721a6", "2025-06-30", 466637000),
    1001290: ("CFR’s endowment fund", "https://assets.cfr.org/images/2026-Council-on-Foreign-Relations-FS/2026-Council-on-Foreign-Relations-FS.pdf",
              "fa5dd16b43c537c74349057ccb1185a724998600597704d339d7975c8f9f7c37", "2026-06-30", 800206700),
}
INNOVATION = "Innovation Fund for Foreign Affairs"
EXISTING_FIELDS = {"endowment_restriction_breakdown", "endowment_spending_appropriation", "endowment_spending_policy"}
NEW_FIELDS = {"fund_name", "source_url", "fund_inception_date", "funding_source", "investment_preference",
              "fund_specific_decision", "endowment_spending_appropriation"}


def apply_audited_endowment_components(rows, group, approved, public_url):
    if not group:
        return []
    if group["schema"] != "audited_endowment_components/v1":
        raise ValueError("Unknown audit component bundle")
    changes, additions = [], []
    seen = set()
    for item in group["rows"]:
        kid, name = item["kt_id"], item["target_fund_name"]
        if (type(kid) is not int or kid not in approved or kid not in SOURCES or (kid,name) in seen
                or item["tab"]!="T13"):
            raise ValueError("Unexpected audit scope or duplicate row")
        seen.add((kid,name))
        fund, url, digest, day, total = SOURCES[kid]
        values, refs = item["values"], item["field_evidence"]
        if (public_url(url)!=url or values.keys()!=refs.keys()
                or any(not rr or any(r["source_url"]!=url or r["source_sha256"]!=digest
                       or not re.fullmatch(r"pdf:page=[1-9][0-9]*",r["pointer"])
                       or not r["quote"].strip() for r in rr) for rr in refs.values())
                or any(not isinstance(value, str) or not value.strip() for value in values.values())):
            raise ValueError("Audited fields require exact source and page")
        links = dict.fromkeys(sorted(refs),url)
        if name==fund:
            (target,) = [r for r in rows if r["kt_id"]==kid and r["fund_name"]==fund and r["source_url"]==url]
            if (values.keys()!=EXISTING_FIELDS or any(target.get(k) for k in values)
                    or target.get("endowment_reporting_period_end")!=day or target.get("endowment_year_end_balance_usd")!=total):
                raise ValueError("Audited fund update would overwrite a value or change its scope")
            changes.append((target,values,links))
        elif (kid==1001290 and name==INNOVATION and values.keys()==NEW_FIELDS
                and values["fund_name"]==name and values["source_url"]==url and values["fund_inception_date"]=="2021-06-30"):
            if any(r["kt_id"]==kid and r["fund_name"].casefold()==name.casefold() for r in rows):
                raise ValueError("Named audit fund already exists")
            additions.append({"kt_id":kid,**values,"source_urls":[url],"field_source_urls":links})
        else:
            raise ValueError("Unexpected named audit fund")
    for row, values, links in changes:
        row.update(values)
        row.setdefault("field_source_urls",{}).update(links)
    return additions
