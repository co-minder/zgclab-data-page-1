"""Project scoped public fund and award disclosures into existing tables."""
from datetime import date
import re
from urllib.parse import urlsplit


def evidence_url(ref):
    url = ref.get("url", ref.get("source_url"))
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or not re.fullmatch(r"[a-f0-9]{64}", ref.get("sha256", ref.get("source_sha256", "")))
            or not ref.get("xpath", ref.get("locator")) or not ref.get("quote", ref.get("literal"))):
        raise ValueError("A supplemental field must have a locatable official original")
    return url


def append_public(published, cells, tab, rows):
    for row in rows:
        cell = cells[f"{row['kt_id']}/{tab}"]
        cell["supplemental_rows"] = cell.get("supplemental_rows", 0) + 1
        published[tab].append(row)


def managed_funds(group, approved, existing):
    seen = {(row["kt_id"], row["fund_name"].strip().casefold()) for row in existing}
    for item in group.get("rows", ()):
        kid, values, evidence = item["kt_id"], item["values"], item["field_evidence"]
        basic = {"fund_name", "fund_management_body", "source_url"}
        fields = basic | ({"investment_approver"} & values.keys())
        if (item["tab"] != "T13" or type(kid) is not int or kid not in approved or set(values) != fields
                or set(evidence) != fields or any(not isinstance(values[k], str) or not values[k].strip() for k in fields)):
            raise ValueError("Unexpected fund disclosure fields")
        notes = item["scope_notes"]
        if not ("affiliate_role" in notes or notes.get("instrument") == "internal faculty research award program"):
            raise ValueError("Missing fund management relationship")
        links = {}
        for field, refs in evidence.items():
            urls = [evidence_url(ref) for ref in refs]
            if not urls:
                raise ValueError("Missing fund disclosure source")
            links[field] = urls[0]
        key = kid, values["fund_name"].strip().casefold()
        if key in seen:
            raise ValueError("Fund disclosure would duplicate a published record")
        if values["source_url"] not in {links["source_url"], links["fund_name"]}:
            raise ValueError("Fund disclosure must cite the fund name or its official directory")
        seen.add(key)
        output = {field: values[field] for field in basic}
        if "investment_approver" in values:
            approval = values["investment_approver"]
            if not ("documented sub-adviser approval" in approval or notes.get("approval_scope") == "2020-21 award only"):
                raise ValueError("Fund decision scope is not explicit")
            output["fund_specific_decision"] = approval
            links["fund_specific_decision"] = links.pop("investment_approver")
        output.update(kt_id=kid, source_urls=list(dict.fromkeys((values["source_url"], *links.values()))), field_source_urls=links)
        yield output


def education_awards(group, approved, existing):
    seen = {(r["kt_id"], r.get("ies_award_id")) for r in existing if r.get("ies_award_id")}
    seen_sources = {(r["kt_id"], url) for r in existing for url in (r.get("source_urls") or [r.get("source_url")])}
    for item in group.get("rows", ()):
        kid, values = int(item["ktid"]), item["values"]
        evidence = item["field_evidence"]
        source = item["source_url"]
        award = values["award_id"]
        start, end = values["award_period_start"], values["award_period_end"]
        if (kid not in approved or item["target_candidate"] != ["T11"] or item["award_id"] != award
                or not re.fullmatch(r"[A-Z][0-9A-Z]{5,18}", award)
                or values["recipient_role"] != "direct_awardee" or item["issuer"] != values["issuer"]
                or values["issuer"] != "Institute of Education Sciences, U.S. Department of Education"
                or not re.fullmatch(r"https://ies\.ed\.gov/use-work/awards/[a-z0-9-]+", source)
                or (kid, source) in seen_sources or (kid, award) in seen
                or values["posted_award_year_precision"] != "year"
                or not re.fullmatch(r"\d{4}", values["posted_award_year"])
                or values["award_period_precision"] != "day" or start > end
                or any(date.fromisoformat(day).isoformat() != day for day in (start, end))
                or values["amount_currency"] != "USD" or not re.fullmatch(r"\$[\d,]+(?:\.\d{2})?", values["posted_award_amount"])):
            raise ValueError("Education award is outside the approved project identity and precision")
        if evidence.get("issuer") != [{"basis": "verified_official_origin", "url": source, "sha256": item["source_sha256"]}]:
            raise ValueError("Education award lacks official issuer origin evidence")
        fields = {"award_id", "assistance_purpose", "award_program", "project_title",
                  "posted_award_year", "posted_award_amount", "amount_basis", "award_period_start",
                  "award_period_end", "recipient_role", "recipient_name"}
        for field in fields:
            if not values[field] or not evidence[field] or any(
                    evidence_url(ref) != source or ref["sha256"] != item["source_sha256"] for ref in evidence[field]):
                raise ValueError("Education award field is missing exact project evidence")
        seen.add((kid, award))
        seen_sources.add((kid, source))
        output = dict(
            kt_id=kid, funder_name="美国教育科学研究所（IES）", institution_nature="教育科研项目直接资助",
            ies_award_id=award, ies_project_title=values["project_title"], ies_project_period=f"{start} 至 {end}",
            award_program=values["award_program"], award_year=values["posted_award_year"],
            assistance_purpose=values["assistance_purpose"], funder_amount=values["posted_award_amount"],
            other_summary="金额为资助机构项目页所列授予额。", source_url=source, source_urls=[source],
        )
        if topics := values.get("program_topics"):
            refs = evidence.get("program_topics", ())
            if not refs or any(evidence_url(ref) != source for ref in refs):
                raise ValueError("Project topics require exact source")
            output["activity_preference"] = "、".join(topics)
        output["field_source_urls"] = dict.fromkeys(
            (k for k in output if k not in {"kt_id", "source_url", "source_urls"}), source
        )
        yield output


def education_partnerships(group, awards, existing):
    index = {(row["kt_id"], row["ies_award_id"]): row for row in awards}
    seen = {(row["kt_id"], row.get("source_url")) for row in existing}
    for item in group.get("collaborations", ()):
        kid, award, source = int(item["ktid"]), item["award_id"], item["source_url"]
        match = index[kid, award]
        fields = ("party_a", "party_b", "project_title", "cooperation_status")
        if (source != match["source_url"] or (kid, source) in seen
                or item["project_title"] != match["ies_project_title"] or item["party_a"] == item["party_b"]
                or evidence_url(item["award_period_context"]) != source
                or any(not item[field] or evidence_url(item["field_evidence"][field]) != source for field in fields)):
            raise ValueError("Project partnership must match the exact education award and both parties")
        seen.add((kid, source))
        output = dict(kt_id=kid, party_a=item["party_a"], party_b=item["party_b"],
                      project_name=item["project_title"], project_award_period=match["ies_project_period"],
                      cooperation_status="官方项目页确认双方已建立该研究合作",
                      source_url=source, source_urls=[source])
        output["field_source_urls"] = dict.fromkeys(
            ("party_a", "party_b", "project_name", "project_award_period", "cooperation_status"), source
        )
        yield output
