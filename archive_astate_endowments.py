"""Project official audited campus accounts and named arts endowments into T13."""
from datetime import date
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

KID=1002550
AUDIT_ROOT="/about/campus-offices/required-documents/"
NEWS_ROOT="/about/news/"
CORE={"fund_name","investment_preference","source_url"}
AGGREGATE=CORE|{"endowment_accounting_scope","endowment_reporting_period_end",
                "endowment_year_end_balance_usd","endowment_balance_history"}
NAMED=CORE|{"fund_announced_date","funding_source"}


def astate_endowments(group, approved, existing, public_url):
    if not group:
        return
    if group["schema"]!="astate_official_endowments/v1":
        raise ValueError("Invalid university endowment disclosure")
    by_name={(r["kt_id"],r["fund_name"].strip().casefold()) for r in existing}
    existing_urls={(r["kt_id"],r["source_url"]) for r in existing if r.get("source_url")}
    for item in group["rows"]:
        kid, values, refs = (item[k] for k in ("kt_id","values","field_evidence"))
        if item["tab"]!="T13" or type(kid) is not int or kid!=KID or kid not in approved or values.keys()!=refs.keys():
            raise ValueError("Endowment record is outside the approved A-State campus")
        source=public_url(values["source_url"])
        urls={key:[evidence_url(r) for r in value] for key,value in refs.items()}
        if not source or source!=urls["source_url"][0] or any(not links for links in urls.values()):
            raise ValueError("Missing exact official endowment receipt")
        audited=item["basis"]=="audited_campus_aggregate"
        prefix=AUDIT_ROOT if audited else NEWS_ROOT
        for candidate in [source,*(url for links in urls.values() for url in links)]:
            parsed=urlsplit(candidate)
            if parsed.netloc!="www.astate.edu" or not parsed.path.startswith(prefix) or parsed.fragment or parsed.query:
                raise ValueError("Endowment receipt leaves the official source route")
        if audited:
            if values.keys()!=AGGREGATE:
                raise ValueError("Unexpected campus balance fields")
            periods=item["audited_periods"]
            days=[v["day"] for v in periods]
            if (not days or days!=sorted(set(days),reverse=True)
                    or any(date.fromisoformat(d).isoformat()!=d for d in days)
                    or values["endowment_reporting_period_end"]!=days[0]
                    or values["endowment_year_end_balance_usd"]!=periods[0]["usd"]):
                raise ValueError("Inconsistent original portfolio dates or balance")
            lines=[]
            for p in periods:
                if any(type(p[k]) is not int or p[k]<0 for k in ("usd","nonexpendable","expendable")):
                    raise ValueError("Campus balances must be exact whole dollars")
                if p["usd"]!=p["nonexpendable"]+p["expendable"] or p["amount_ref"] not in refs["endowment_balance_history"]:
                    raise ValueError("Campus balance does not match its reported split")
                lines.append(f"{p['day']}　{p['usd']:,} USD（不可支用 {p['nonexpendable']:,}；可支用 {p['expendable']:,}）")
            if values["endowment_balance_history"]!="\n".join(lines):
                raise ValueError("Published history diverges from the audited balances")
        elif (item["basis"]!="official_named_arts_endowment" or not NAMED<=values.keys()<=NAMED|{"fund_specific_decision"}
              or values["fund_name"] not in refs["fund_name"][0]["quote"]
              or date.fromisoformat(values["fund_announced_date"]).isoformat()!=values["fund_announced_date"]):
            raise ValueError("Named fund must preserve its title and announcement date")
        key=kid,values["fund_name"].strip().casefold()
        source_key=kid,source
        if key in by_name or source_key in existing_urls:
            raise ValueError("Endowment source or fund name would duplicate a published T13 record")
        by_name.add(key)
        existing_urls.add(source_key)
        yield {"kt_id":kid,**values,"field_source_urls":{field:links[0] for field,links in urls.items()},
               "source_urls":list(dict.fromkeys(links for group in urls.values() for links in group))}
