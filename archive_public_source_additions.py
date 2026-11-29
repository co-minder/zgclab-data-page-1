"""Project scoped public fund and award disclosures into existing tables."""
from datetime import date
import re
from urllib.parse import urlsplit


def evidence_url(ref):
    url = ref.get("url", ref.get("source_url"))
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or not re.fullmatch(r"[a-f0-9]{64}", ref.get("sha256", ref.get("source_sha256", "")))
            or not ref.get("xpath", ref.get("locator", ref.get("pointer")))
            or not ref.get("quote", ref.get("literal", ref.get("source_literal")))):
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
        output = {field: values[field] for field in ("fund_name", "fund_management_body", "source_url")}
        if "investment_approver" in values:
            approval = values["investment_approver"]
            if not ("documented sub-adviser approval" in approval or notes.get("approval_scope") == "2020-21 award only"):
                raise ValueError("Fund decision scope is not explicit")
            output["fund_specific_decision"] = approval
            links["fund_specific_decision"] = links.pop("investment_approver")
        output.update(kt_id=kid, source_urls=list(dict.fromkeys((values["source_url"], *links.values()))), field_source_urls=links)
        yield output


def merge_education_replay(previous, replay):
    """Keep the source-backed collaboration sidecar while merging exact award observations."""
    if replay is None:
        return previous
    family = "IES official award and project registry"
    if replay["source_family"] != family or set(replay) != {"audit", "rows", "source_family"}:
        raise ValueError("Native award replay does not match the IES source schema")
    records = {}
    for group in (previous, replay):
        seen = set()
        for record in group.get("rows", ()):
            key = int(record["ktid"]), record["award_id"]
            if key in seen:
                raise ValueError("IES batch contains a repeated recipient and award")
            seen.add(key)
            if key in records and records[key] != record:
                raise ValueError("The same IES award has a different sealed observation")
            records[key] = record
    return {**previous, "source_family": family, "rows": list(records.values())}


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
    originals = {(int(row["ktid"]), row["award_id"]): row["source_sha256"] for row in group.get("rows", ())}
    seen = {(row["kt_id"], row.get("source_url")) for row in existing}
    for item in group.get("collaborations", ()):
        kid, award, source = int(item["ktid"]), item["award_id"], item["source_url"]
        match = index[kid, award]
        fields = ("party_a", "party_b", "project_title", "cooperation_status")
        source_digest = originals[kid, award]
        if (source != match["source_url"] or (kid, source) in seen
                or item["source_sha256"] != source_digest
                or item["award_period_context"]["sha256"] != source_digest
                or any(item["field_evidence"][field]["sha256"] != source_digest for field in fields)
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


def issuer_subsidiaries(group, approved, existing):
    """Keep issuer registration jurisdiction and reporting date distinct from ownership fields."""
    exact = {}
    for row in existing:
        exact.setdefault((row["kt_id"], row["entity_name"]), []).append(row)
    seen = {(kid, name.casefold().strip()) for kid, name in exact}
    updated = set()

    def fields_for(item, business_fields):
        kid = item["kt_id"]
        values = item["values"]
        evidence = item["field_evidence"]
        if (type(kid) is not int or kid not in approved or item["tab"] != "T12"
                or values.keys() != business_fields or evidence.keys() != business_fields
                or any(not isinstance(value, str) or not value.strip() for value in values.values())):
            raise ValueError("Unexpected issuer subsidiary fields")
        day = item["source_fields"]["subsidiary_disclosure_as_of"]
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("Subsidiary disclosure date must be an exact calendar day")
        evidence = {**evidence, "subsidiary_disclosure_as_of": item["source_field_evidence"]["subsidiary_disclosure_as_of"]}
        links = {key: evidence_url(refs[0]) for key, refs in evidence.items()}
        return {**values, "subsidiary_disclosure_as_of": day}, links

    for item in group.get("existing_field_fills", ()):
        key = (item["kt_id"], item["existing_entity_name"])
        targets = exact.get(key, ())
        if (len(targets) != 1 or key in updated
                or targets[0].get("incorporation_jurisdiction") or targets[0].get("subsidiary_disclosure_as_of")):
            raise ValueError("Registration evidence must fill an exact existing subsidiary")
        values, links = fields_for(item, {"incorporation_jurisdiction"})
        row, = targets
        row.update(values)
        row.setdefault("field_source_urls", {}).update(links)
        updated.add(key)
    for item in group.get("rows", ()):
        fields = {"entity_name", "incorporation_jurisdiction", "control_basis", "source_url"}
        if "intermediate_controller" in item["values"]:
            fields.add("intermediate_controller")
        values, links = fields_for(item, fields)
        kid = item["kt_id"]
        key = (kid, values["entity_name"].casefold().strip())
        if (key in seen or values["control_basis"] != "subsidiary"
                or values["source_url"] != links["entity_name"]):
            raise ValueError("Issuer exhibit does not support a distinct listed subsidiary")
        seen.add(key)
        yield dict(kt_id=kid, **values, source_urls=[values["source_url"]], field_source_urls=links)


def unit_directory_updates(delivery, group, baseline_sha):
    if group is None:
        return {}
    units = [row for row in delivery if row["tab"] == "T06"]
    if (group["schema"] != "zgclab.t06-scoped-parent-section-proof.v1"
            or group["w82"]["sha256"] != baseline_sha or group["w82"]["total"] != len(units)):
        raise ValueError("Unit directory requires its exact archive baseline")
    output = {}
    for item in group["existing_only_patches"]:
        matches = [row for row in units if row["ktid"] == int(item["ktid"])
                   and row["fields"].get("dept_name_en") == item["target_dept_name_en"]
                   and row["fields"].get("source_url") == item["target_source_url"]]
        if item["tab"] != "T06" or len(matches) != 1 or id(matches[0]) in output:
            raise ValueError("Unit directory must match one distinct existing department")
        row, = matches
        values, evidence = item["patch"], item["field_evidence"]
        if (not values or not values.keys() <= {"dept_function", "parent_unit_name"}
                or values.keys() != evidence.keys()):
            raise ValueError("Unexpected unit directory fields")
        links = {}
        for field, value in values.items():
            if row["fields"].get(field) or not isinstance(value, str) or not value.strip() or not evidence[field]:
                raise ValueError("Unit directory may fill an empty field with source evidence")
            urls = [evidence_url(ref) for ref in evidence[field]]
            links[field] = urls[0]
        output[id(row)] = values, links
    return output


def professional_bio_updates(delivery, group):
    if group is None:
        return {}
    staff = [row for row in delivery if row["tab"] == "T07"]
    output = {}
    allowed = {"career_exp", "current_org", "person_name_en", "staff_status"}
    for item in group["rows"]:
        identity, values = item["match"], item["values"]
        if (item["tab"] != "T07" or identity.keys() != {"person_name", "position", "source_url"}
                or not values or not values.keys() <= allowed or values.keys() != item["field_evidence"].keys()
                or any(not isinstance(value, str) or not value.strip() for value in values.values())
                or ("staff_status" in values and values["staff_status"] != "current")):
            raise ValueError("Professional profiles require an exact published role and supported fields")
        matches = [row for row in staff if row["ktid"] == item["kt_id"] and
                   all(row["fields"].get(key) == value for key, value in identity.items())]
        blank = {key: sum(not row["fields"].get(key) for row in matches) for key in values}
        if not matches or len(matches) != item["baseline_match_count"] or blank != item["baseline_blank_rows_by_field"]:
            raise ValueError("Professional profile no longer matches its recorded role baseline")
        links = {}
        for field, refs in item["field_evidence"].items():
            urls = [evidence_url(ref) for ref in refs]
            if not urls:
                raise ValueError("Professional profile requires source evidence")
            links[field] = urls[-1]
        for row in matches:
            if id(row) in output:
                raise ValueError("Professional profile repeats a role")
            missing = {key: value for key, value in values.items() if not row["fields"].get(key)}
            if missing:
                output[id(row)] = missing, {key: links[key] for key in missing}
    return output


def cordis_partnerships(group, approved, existing, baseline_sha):
    if group is None:
        return
    if group["baseline_sha256"] != baseline_sha:
        raise ValueError("CORDIS records require their exact overlap baseline")
    seen = {(r["kt_id"], source) for r in existing for source in (r.get("source_urls") or [r.get("source_url")])}
    for item in group["rows"]:
        kid, fields = int(item["ktid"]), item["fields"]
        source, project = fields["source_url"], fields["project_id"]
        if (kid not in approved or item["tab"] != "T14" or (kid, source) in seen
                or not re.fullmatch(r"[0-9]+", project)
                or source != f"https://cordis.europa.eu/project/id/{project}/reporting"
                or evidence_url(item["official_attachment_edge"]) != source
                or fields.keys() != item["field_evidence"].keys()):
            raise ValueError("CORDIS project needs an exact published report and participant")
        links = {}
        for field, refs in item["field_evidence"].items():
            urls = [evidence_url(ref) for ref in refs]
            if not urls or any(urlsplit(url).hostname != "cordis.europa.eu" for url in urls):
                raise ValueError("CORDIS field needs an official source")
            links[field] = urls[-1]
        start, end = fields["project_start"], fields["project_end"]
        if start > end or any(date.fromisoformat(day).isoformat() != day for day in (start, end)):
            raise ValueError("CORDIS project period must have ordered calendar days")
        seen.add((kid, source))
        record = dict(kt_id=kid, party_a=fields["party_a"], party_b=fields["party_b"],
                      project_name=fields["project_title"], cordis_project_period=f"{start} 至 {end}",
                      source_url=source, source_urls=[source])
        citations = dict(party_a=links["party_a"], party_b=links["party_b"], project_name=links["project_title"],
                         cordis_project_period=links["project_start"], cooperation_status=links["cooperation_status"])
        if fields.get("joint_activity"):
            begin, finish = fields["activity_start"], fields["activity_end"]
            if not start <= begin <= finish <= end or any(
                    date.fromisoformat(day).isoformat() != day for day in (begin, finish)):
                raise ValueError("CORDIS activity period is outside the registered project")
            record.update(cooperation_status=f"共同举办教育活动 · {fields['joint_activity']}",
                          cordis_participation=f"{begin} 至 {finish}（活动日期）")
            citations["cordis_participation"] = links["activity_start"]
        else:
            begin = fields["participation_start"]
            if not start <= begin <= end or date.fromisoformat(begin).isoformat() != begin or fields["participation_exit_literal"] != "open":
                raise ValueError("CORDIS participation requires its original host dates")
            record.update(cooperation_status="项目最终报告列为接待机构",
                          cordis_participation=f"{begin}（登记开始；退出日期原表记作 open）")
            citations["cordis_participation"] = links["participation_start"]
        record["field_source_urls"] = citations
        yield record
