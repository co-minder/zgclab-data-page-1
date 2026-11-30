"""Project scoped public fund and award disclosures into existing tables."""
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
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


def subgrant_transaction(kid, source, funder, agency, prime_id, day, amount, public_id, reports):
    """Project one Treasury first-tier report with its reporting basis."""
    row = {
        "kt_id": kid, "source_url": source, "transaction_kind": "联邦转拨申报",
        "counterparty": funder, "funding_agency": agency, "funding_prime_id": prime_id,
        "funding_report_action_date": day, "amount": amount, "currency": "USD",
        "funding_amount_basis": "转拨申报所列金额",
        "funding_reports_for_same_award": reports,
    }
    if public_id:
        row["funding_transaction_id"] = public_id
    original_fields = ("counterparty", "funding_agency", "funding_prime_id", "funding_report_action_date",
                       "amount", "funding_transaction_id")
    row["field_source_urls"] = {field: source for field in original_fields if field in row}
    return row


def education_transaction(award):
    """Use the validated IES project disclosure and retain its exact award period."""
    source = award["source_url"]
    row = {
        "kt_id": award["kt_id"], "source_url": source, "transaction_kind": "项目直接授予",
        "program": award["ies_project_title"], "counterparty": award["funder_name"],
        "amount": award["funder_amount"].removeprefix("$").replace(",", ""), "currency": "USD",
        "period": award["ies_project_period"], "funding_award_year": award["award_year"],
        "funding_transaction_id": award["ies_award_id"], "funding_amount_basis": "项目页所列授予额",
    }
    row["field_source_urls"] = dict.fromkeys(
        ("program", "counterparty", "amount", "period", "funding_award_year", "funding_transaction_id"), source
    )
    return row


def prime_award_transactions(observations, approved):
    """One direct award per record, with cumulative obligation and outlay in separate fields."""
    seen = set()
    labels = {"grant": "联邦直接拨款", "cooperative_agreement": "联邦合作协议"}
    for item in observations:
        kid, award, source = item["kt_id"], item["award_id"], item["source_url"]
        obligation, outlay = item["obligation_usd"], item.get("outlay_usd")
        signed, start, end = item["signed_date"], item["performance_start"], item["performance_end"]
        key = (kid, award)
        if (type(kid) is not int or kid not in approved or key in seen
                or not re.fullmatch(r"ASST_[A-Z]+_[A-Za-z0-9_.-]+_\d{3,4}", award)
                or not re.fullmatch(r"https://api\.usaspending\.gov/api/v2/awards/\d+/?", source)
                or not re.fullmatch(r"[a-f0-9]{64}", item["source_sha256"])
                or item["instrument"] not in labels or not item["awarding_agency"] or start > end
                or not all(date.fromisoformat(day).isoformat() == day for day in (signed, start, end))
                or not re.fullmatch(r"-?\d+\.\d{2}", obligation)):
            raise ValueError("Primary award requires an exact agency original, amount and report dates")
        if outlay is not None and not re.fullmatch(r"-?\d+\.\d{2}", outlay):
            raise ValueError("Primary award outlay must retain a separate exact USD amount")
        seen.add(key)
        row = {
            "kt_id": kid, "source_url": source, "transaction_kind": labels[item["instrument"]],
            "counterparty": item["awarding_agency"], "funding_transaction_id": award,
            "amount": obligation, "currency": "USD", "funding_amount_basis": "累计义务金额",
            "period": f"{start} 至 {end}", "funding_signed_date": signed,
        }
        for field, source_field in (
            ("funding_agency", "funding_agency"), ("funding_total_outlay", "outlay_usd"),
            ("funding_assistance_listing", "assistance_listing_title"), ("funding_assistance_code", "assistance_listing_code"),
        ):
            if source_field in item:
                row[field] = item[source_field]
        row["field_source_urls"] = dict.fromkeys((field for field in row if field not in {
            "kt_id", "source_url", "transaction_kind", "currency", "funding_amount_basis"
        }), source)
        yield row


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


def fill_gleif_relationships(rows, group, baseline_sha):
    """Apply exact first fills with separate legal registration and consolidation sources."""
    if (group["schema"] != "zgclab.t12-gleif-existing-fills.v1"
            or group["baseline_sha256"] != baseline_sha):
        raise ValueError("GLEIF fields require their exact T12 publication baseline")
    index = defaultdict(list)
    for row in rows:
        index[row["kt_id"], row["entity_name"]].append(row)
    updated = set()
    types = {"direct_consolidation": "IS_DIRECTLY_CONSOLIDATED_BY",
             "ultimate_consolidation": "IS_ULTIMATELY_CONSOLIDATED_BY"}
    for item in group["rows"]:
        key = item["kt_id"], item["existing_entity_name"]
        values, refs = item["values"], item["field_evidence"]
        metadata = item["source_fields"]
        lei, parent = metadata["gleif_lei"], metadata["parent_lei"]
        if (item["tab"] != "T12" or key in updated or len(index[key]) != 1
                or not all(re.fullmatch(r"[0-9A-Z]{20}", code) for code in (lei, parent))
                or metadata["legal_entity_registration_status"] != "ISSUED"
                or metadata["relationship_registration_status"] != "PUBLISHED"
                or values.keys() != refs.keys() or "incorporation_jurisdiction" not in values
                or values.keys() - {"incorporation_jurisdiction", "control_basis"}):
            raise ValueError("GLEIF source needs a unique existing registrant and published relationship")
        row, = index[key]
        links = {}
        for field, value in values.items():
            ref = refs[field]
            url = evidence_url(ref)
            path = urlsplit(url)
            identity = ref["identity_evidence"]
            if (row.get(field) or path.hostname != "api.gleif.org"
                    or not path.path.startswith(f"/api/v1/lei-records/{parent}/")
                    or any(urlsplit(evidence_url(r)).hostname != "api.gleif.org" for r in identity)
                    or not {lei, parent} <= {r["quote"] for r in identity}):
                raise ValueError("Existing GLEIF field must be empty and identify both LEIs")
            if field == "incorporation_jurisdiction":
                if (not re.fullmatch(r"[A-Z]{2}(?:-[A-Z0-9]{1,4})?", value)
                        or ref["quote"] != value or not ref["pointer"].endswith("/attributes/entity/jurisdiction")
                        or not path.path.endswith(("/direct-children", "/ultimate-children"))):
                    raise ValueError("GLEIF jurisdiction must use the legal registration field")
            else:
                statuses = ref["status_evidence"]
                expected_path = "/direct-child-relationships" if value == "direct_consolidation" else "/ultimate-child-relationships"
                if (ref["quote"] != types[value] or not path.path.endswith(expected_path)
                        or not ref["pointer"].endswith("/attributes/relationship/type")
                        or {r["quote"] for r in statuses} != {"ACTIVE", "PUBLISHED"}
                        or any(evidence_url(r) != url for r in statuses)):
                    raise ValueError("GLEIF accounting consolidation needs an active published relationship")
            links[field] = url
        updated.add(key)
        row.update(values)
        row.setdefault("field_source_urls", {}).update(links)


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
                   and (row["fields"].get("dept_name_en") or row["fields"].get("dept_name")) == item["target_dept_name_en"]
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


def fill_roster_affiliations(current, group, baseline_sha):
    """Fill only an exact role with an official affiliation on its recorded roster day."""
    if not group:
        return
    if (group["schema"] != "zgclab.t07-dated-roster-affiliation.v1"
            or group["input_hashes"]["accepted"] != baseline_sha):
        raise ValueError("Roster affiliations require the exact accepted baseline")
    identity_fields = ("person_name", "position", "source_url", "staff_status")
    indexed = defaultdict(list)
    for record in current:
        indexed[(record["kt_id"], *(record.get(k) for k in identity_fields))].append(record)
    seen = set()
    for item in group["rows"]:
        identity = item["match"]
        source = item["source_identity"]
        captured_at = datetime.fromisoformat(source["captured_at"])
        day = captured_at.astimezone(timezone.utc).date().isoformat()
        key = (item["kt_id"], *(identity[k] for k in identity_fields))
        refs = item["source_fields"]["current_org"]
        if (item["tab"] != "T07" or identity.keys() != set(identity_fields) or key in seen
                or captured_at.tzinfo is None or len(indexed[key]) != 1
                or identity["source_url"] != source["source_url"]
                or identity["staff_status"] != f"官网名录列示（{day} UTC）"
                or item["values"].keys() != {"current_org"} or item["source_fields"].keys() != {"current_org"}
                or not refs or not item["values"]["current_org"].strip()
                or any(evidence_url(ref) != source["source_url"] or ref["source_id"] != source["source_id"]
                       or ref["source_sha256"] != source["source_sha256"] for ref in refs)):
            raise ValueError("Roster affiliation must match a dated role and its official source")
        seen.add(key)
        row, = indexed[key]
        if row.get("current_org"):
            raise ValueError("Roster affiliation would replace a published institution")
        row["current_org"] = item["values"]["current_org"]
        row.setdefault("field_source_urls", {})["current_org"] = source["source_url"]


def fill_prime_assistance_names(funders, primary_awards):
    """Use the same award endpoint and awarding party to fill its published program name."""
    endpoint = re.compile(r"https://api\.usaspending\.gov/api/v2/awards/[0-9]+/?")
    indexed = defaultdict(list)
    for row in funders:
        url = row.get("source_url") or ""
        if endpoint.fullmatch(url):
            indexed[row["kt_id"], url.rstrip("/")].append(row)
    filled = []
    for award in primary_awards:
        title, source = award.get("funding_assistance_listing"), award["source_url"]
        matches = indexed.get((award["kt_id"], source.rstrip("/")), ())
        if not title or len(matches) != 1:
            continue
        row, = matches
        if not row.get("award_program") and row.get("funder_name") == award["counterparty"]:
            row["award_program"] = title
            row.setdefault("field_source_urls", {})["award_program"] = source
            filled.append(row)
    return filled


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


def fill_retained_recruitment(existing, group, baseline_sha, *, allowed_fields=frozenset({"job_requirement", "location"})):
    """Fill the exact retained posting variant, preserving employer date and qualification language."""
    if group["baseline_sha256"] != baseline_sha:
        raise ValueError("Retained recruitment fields require their exact published baseline")
    indexed = defaultdict(list)
    for row in existing:
        key = (row["kt_id"], row.get("job_position"), row.get("source_url"),
               row.get("publish_date") or None, row.get("location") or None)
        indexed[key].append(row)
    used = set()
    for item in group["rows"]:
        variant = item["target_variant"]
        source = item["target_source_url"]
        key = (int(item["ktid"]), item["target_job_position"], source, variant["publish_date"], variant["location"])
        values, evidence = item["patch"], item["field_evidence"]
        if (item["tab"] != "T08" or key in used or len(indexed[key]) != 1
                or not values or values.keys() != evidence.keys()
                or not values.keys() <= allowed_fields):
            raise ValueError("Recruitment fields need a unique posting variant and specific missing fields")
        row, = indexed[key]
        for field, value in values.items():
            refs = evidence[field]
            if (row.get(field) or not isinstance(value, str) or not value.strip()
                    or not refs or any(evidence_url(ref) != source for ref in refs)):
                raise ValueError("Recruitment field must be blank and match the original posting")
            row[field] = value
            row.setdefault("field_source_urls", {})[field] = source
        used.add(key)


def fill_event_agendas(existing, group, baseline_sha):
    """Apply officially scheduled appearances only to their exact original event record."""
    if group["schema"] != "zgclab.t15-official-agenda-fields.v1" or group["baseline_sha256"] != baseline_sha:
        raise ValueError("Agenda replay requires its exact event baseline")
    indexed = defaultdict(list)
    for row in existing:
        indexed[row["kt_id"], row.get("conference_name"), row.get("start_date"), row["source_url"]].append(row)
    used = set()
    labels = {"participants": "official_published_agenda_listed", "organizers": "explicit_public_organizer_clause"}
    for item in group["rows"]:
        source = item["source_url"]
        key = item["kt_id"], item["existing_conference_name"], item["existing_start_date"], source
        values, refs, bases = (item[name] for name in ("values", "field_evidence", "source_fields"))
        if (item["tab"] != "T15" or key in used or len(indexed[key]) != 1
                or not re.fullmatch(r"https://www[.]brookings[.]edu/events/[a-z0-9-]+/", source)
                or not values.keys() <= labels.keys() or "participants" not in values or values.keys() != refs.keys()
                or any(evidence_url(ref) != source for ref in item["event_identity_evidence"].values())):
            raise ValueError("Agenda fields must match a distinct official event and its title and date")
        row, = indexed[key]
        for field, value in values.items():
            if (row.get(field) or not isinstance(value, list) or not value or any(not n.strip() for n in value)
                    or len(set(value)) != len(value) or bases[field + "_basis"] != labels[field]):
                raise ValueError("An agenda may only first-fill an explicit party or scheduled appearance")
            witnesses = refs[field]
            if field == "participants":
                if (not isinstance(witnesses, list) or [r["quote"] for r in witnesses] != value
                        or any(evidence_url(r["agenda_session"]) != source for r in witnesses)):
                    raise ValueError("Each scheduled participant must be named in a specific original session")
            else:
                witnesses = [witnesses]
            if any(evidence_url(ref) != source for ref in witnesses):
                raise ValueError("Agenda field is missing its exact official source")
            row[field] = value
            row.setdefault("event_field_evidence", {})[field] = {"kind": labels[field], "url": source}
        used.add(key)


def apply_named_projects(group, approved, existing, baseline_sha):
    """Add scoped project partners and fill names or award periods in existing partnerships."""
    if not group:
        return []
    if (group["schema"] != "zgclab.t14-official-named-projects.v1"
            or group["baseline_sha256"] != baseline_sha):
        raise ValueError("Named project replay requires the exact partnership baseline")
    nsf = re.compile(r"https://api[.]nsf[.]gov/services/v1/awards/[0-9]+[.]json")
    ies = re.compile(r"https://ies[.]ed[.]gov/use-work/awards/[a-z0-9-]+")
    indexed = defaultdict(list)
    for row in existing:
        indexed[row["kt_id"], row["source_url"], row.get("party_a"), row.get("party_b")].append(row)
    seen = {(r["kt_id"], r.get("project_name"), frozenset((r.get("party_a"), r.get("party_b"))))
            for r in existing}

    def verified_fields(item, new):
        values, evidence, source = item["values"], item["field_evidence"], item["source_url"]
        fields = {"project_name", "project_award_period"}
        if new:
            fields |= {"party_a", "party_b", "source_url", "cooperation_status"}
        start, end = values["project_award_period"].split(" 至 ")
        kinds = {"ies_direct_award_period", "ies_supplement_award_period"} if new else {"nsf_award_period"}
        if (item["tab"] != "T14" or item["kt_id"] not in approved
                or values.keys() != fields or evidence.keys() != fields - {"source_url"}
                or not (ies if new else nsf).fullmatch(source)
                or item["source_fields"]["project_period_basis"] not in kinds
                or any(not isinstance(v, str) or not v.strip() for v in values.values())
                or start > end or any(date.fromisoformat(d).isoformat() != d for d in (start, end))):
            raise ValueError("Named project must preserve its agency, parties and award-period basis")
        links = {}
        for field, refs in evidence.items():
            if not isinstance(refs, list):
                refs = [refs]
            if not refs or any(evidence_url(ref) != source for ref in refs):
                raise ValueError("Named project fields need their exact official original")
            links[field] = source
        return values, links

    for item in group["existing_field_fills"]:
        values, links = verified_fields(item, False)
        key = item["kt_id"], item["source_url"], item["existing_party_a"], item["existing_party_b"]
        matches = indexed.get(key, ())
        if len(matches) != 1 or any(matches[0].get(k) for k in values):
            raise ValueError("Named project must fill an exact existing partnership")
        row, = matches
        row.update(values)
        row.setdefault("field_source_urls", {}).update(links)

    added = []
    for item in group["rows"]:
        values, links = verified_fields(item, True)
        parties = frozenset((values["party_a"], values["party_b"]))
        key = item["kt_id"], values["project_name"], parties
        if values["source_url"] != item["source_url"] or len(parties) != 2 or key in seen:
            raise ValueError("Named project record must have a distinct counterpart")
        seen.add(key)
        added.append({"kt_id": item["kt_id"], **values, "source_urls": [item["source_url"]],
                      "field_source_urls": links})
    return added


def fill_proxy_share_fields(existing, observations, checked):
    """Expose the number and class already located in an exact proxy table."""
    indexed = defaultdict(list)
    for row in existing:
        indexed[row["kt_id"], row["shareholder_name"], row.get("shareholding_ratio")].append(row)
    verified = {(r["source_id"], r["holder_name"]): r for r in checked}
    if len(verified) != len(checked):
        raise ValueError("Repeated proxy proof for the same source and shareholder")
    updated = []
    seen = set()
    for item in observations:
        values = item["values"]
        if (item.get("_target_tab") != "T10" or values.get("relation_type") != "beneficial_ownership"
                or values.get("role") != "issuer" or type(values.get("reported_shares")) is not int):
            continue
        source = item["source_url"]
        key = (int(item["ktid"]), values["holder_name"], values["shareholding_ratio"])
        candidates = [row for row in indexed[key] if source in (row.get("source_urls") or [row["source_url"]])]
        if not candidates:
            continue
        number, security = values["reported_shares"], values["securities_class"]
        proof = verified.pop((item["source_id"], values["holder_name"]), None)
        if not proof:
            continue
        fields = proof["fields"]
        shares = fields["reported_shares"]
        if (len(candidates) != 1 or key in seen or number <= 0
                or security not in {"common stock", "Class A common stock"}
                or proof["source_sha256"] != item["source_sha256"] or proof["source_url"] != source
                or int(proof["kt_id"]) != int(item["ktid"]) or proof["shareholding_ratio"] != values["shareholding_ratio"]
                or shares["value"] != number or fields["securities_class"]["value"] != security
                or not shares["pointer"] or not fields["securities_class"]["pointer"]
                or shares["source_literal"].replace(",", "").strip() != str(number)
                or not re.fullmatch(r"[a-f0-9]{64}", item["source_sha256"])
                or urlsplit(source).scheme != "https"):
            raise ValueError("Share count and class require the same exact proxy holding and evidence")
        row, = candidates
        seen.add(key)
        links = row.setdefault("field_source_urls", {})
        if row.get("reported_share_count", number) != number or row.get("reported_share_class", security).casefold() != security.casefold():
            raise ValueError("Proxy figures conflict with an exact sourced holding")
        if "reported_share_count" not in row:
            row.update(reported_share_count=number, reported_share_class=security)
            links.update(reported_share_count=source, reported_share_class=source)
        for target, original in (("proxy_ownership_table_day", "table_ownership_as_of"),
                                 ("proxy_referenced_holding_day", "referenced_owner_information_as_of")):
            if day := item.get("source_fields", {}).get(original):
                if (date.fromisoformat(day).isoformat() != day
                        or not item["source_field_evidence"][original].get("pointer") or row.get(target)):
                    raise ValueError("Proxy holding date must preserve its own statement or footnote scope")
                row[target], links[target] = day, source
        updated.append(row)
    if verified:
        raise ValueError("A verified proxy field has no exact publication match")
    return updated


def fill_official_identity_profiles(existing, group, baseline_sha):
    """Preserve filing and registry semantics when enriching exact approved profiles."""
    if group["schema"] != "zgclab.t01-official-profile-first-fills.v1" or group["baseline_sha256"] != baseline_sha:
        raise ValueError("Official profile replay requires its exact publication baseline")
    indexed = defaultdict(list)
    for row in existing:
        indexed[row["kt_id"]].append(row)
    registry = {"legal_entity_type", "registered_legal_name", "legal_formation_jurisdiction",
                "registration_number", "registry_entity_status"}
    types = {
        "dc_foreign_corporate_registration": ("maps2.dcgis.dc.gov", registry - {"legal_formation_jurisdiction"}),
        "dc_domestic_corporate_registration": ("maps2.dcgis.dc.gov", registry),
        "ny_domestic_corporate_registration": ("data.ny.gov", registry),
        "sec_registrant_and_filed_business_address": ("data.sec.gov", {
            "registered_legal_name", "legal_formation_jurisdiction", "sec_cik",
            "sec_business_city", "sec_business_region", "sec_business_postal_code"}),
        "gleif_legal_registration_and_headquarters": ("api.gleif.org", {
            "registered_legal_name", "legal_formation_jurisdiction", "registration_number",
            "gleif_lei", "gleif_headquarters_city", "gleif_headquarters_region", "gleif_headquarters_country"}),
    }
    seen = set()
    for item in group["rows"]:
        kid, source = item["kt_id"], item["source_url"]
        values, refs = item["values"], item["field_evidence"]
        host, fields = types[item["source_fields"]["profile_authority"]]
        if (item["tab"] != "T01" or len(indexed[kid]) != 1 or kid in seen
                or not values or not values.keys() <= fields or values.keys() != refs.keys()
                or urlsplit(source).hostname != host
                or any(not isinstance(v, str) or not v.strip() for v in values.values())
                or ("sec_cik" in values and not re.fullmatch(r"[0-9]{10}", values["sec_cik"]))
                or ("gleif_lei" in values and not re.fullmatch(r"[A-Z0-9]{20}", values["gleif_lei"]))):
            raise ValueError("Official profile fields must preserve distinct agency scope and unique institution")
        row, = indexed[kid]
        for field, value in values.items():
            if row.get(field) or evidence_url(refs[field]) != source:
                raise ValueError("Profile fields must first-fill from the exact official registry or filing")
            row[field] = value
            row.setdefault("field_source_urls", {})[field] = source
        seen.add(kid)


def fill_fund_factsheets(existing, group, baseline_sha):
    """Fill objectives and inception dates for each exact named fund."""
    if group["baseline_sha256"] != baseline_sha:
        raise ValueError("Fund factsheets require their exact publication baseline")
    indexed = defaultdict(list)
    for row in existing:
        indexed[row["kt_id"], row["fund_name"], row.get("source_url")].append(row)
    used = set()
    for item in group["rows"]:
        source = item["target_source_url"]
        key = int(item["ktid"]), item["target_fund_name"], source
        values, evidence = item["patch"], item["field_evidence"]
        fields = {"investment_preference", "fund_inception_date"}
        if (item["tab"] != "T13" or len(indexed[key]) != 1 or key in used
                or not fields <= values.keys() <= fields | {"fund_inception_context"}
                or values.keys() != evidence.keys()
                or any(not isinstance(v, str) or not v.strip() for v in values.values())
                or date.fromisoformat(values["fund_inception_date"]).isoformat() != values["fund_inception_date"]):
            raise ValueError("Fund factsheets require a distinct fund and explicit inception date")
        row, = indexed[key]
        for field, value in values.items():
            refs = evidence[field]
            if not isinstance(refs, list):
                refs = [refs]
            if row.get(field) or not refs or any(evidence_url(ref) != source for ref in refs):
                raise ValueError("Fund objective or date must be empty and cite the exact factsheet")
            row[field] = value
            row.setdefault("field_source_urls", {})[field] = source
        used.add(key)


def fill_endowment_disclosures(existing, disclosures):
    """Keep audited fiscal closing balances separate from payments and spending."""
    index = defaultdict(list)
    for row in existing:
        index[row["kt_id"], row["fund_name"], row.get("source_url")].append(row)
    seen = set()
    supplemental = {"endowment_year_end_balance_usd", "investment_preference", "fund_oversight_body"}
    for item in disclosures:
        source = item["target_source_url"]
        key = int(item["ktid"]), item["target_fund_name"], source
        fields, evidence = item["patch"], item["field_evidence"]
        amount = fields["endowment_year_end_balance_usd"]
        if (item["tab"] != "T13" or key in seen or len(index[key]) != 1
                or not fields.keys() <= supplemental or fields.keys() != evidence.keys()
                or urlsplit(source).hostname != "apps.irs.gov"
                or type(amount) is not int or amount < 0
                or evidence["endowment_year_end_balance_usd"][0]["quote"] != str(amount)):
            raise ValueError("Endowment fields need a specific fund and exact year-end balance")
        row, = index[key]
        end = row["endowment_reporting_period_end"]
        if date.fromisoformat(end).isoformat() != end:
            raise ValueError("The existing endowment has no fiscal period end")
        for field, value in fields.items():
            refs = evidence[field]
            if row.get(field) or not refs or any(evidence_url(ref) != source for ref in refs):
                raise ValueError("Endowment fields must first-fill from the exact official fiscal report")
            row[field] = value
            row.setdefault("field_source_urls", {})[field] = source
        seen.add(key)


def filed_institutional_holdings(group, approved, existing):
    """Use an exact historic share class, report date and institutional filer."""
    if group is None:
        return
    if group["schema"] != "zgclab.t10-web-consumer-delta.v1":
        raise ValueError("Unsupported institutional holding observation")
    identity = ("kt_id", "shareholder_name", "ownership_structure_as_of")
    seen = {tuple(row.get(field) for field in identity) for row in existing}

    def sourced(record):
        original = record["schedule13g_evidence"]
        source = original["source"]
        url = source["url"]
        parsed = urlsplit(url)
        evidence = original["field_evidence"]
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or int(original["kt_id"]) not in approved
                or date.fromisoformat(original["report_as_of"]).isoformat() != original["report_as_of"]
                or not re.fullmatch(r"[0-9A-Z]{9}", original["cusip"])
                or original["security_class"] != "Common Stock"
                or not re.fullmatch(r"\d+(?:\.\d+)?%", original["ratio_as_filed"])
                or type(original["share_count"]) is not int or original["share_count"] <= 0
                or not re.fullmatch(r"[a-f0-9]{64}", source["sha256"])
                or any(not evidence.get(field) or not all(ref.get("xpath") and ref.get("quote") for ref in evidence[field])
                       for field in ("filer", "issuer_name", "aggregate_shares", "security_class",
                                     "ownership_structure_as_of", "ratio_as_filed"))):
            raise ValueError("Share filing lacks date, class or locatable fields")
        key = (int(original["kt_id"]), original["reporting_institution"], original["report_as_of"])
        return key, original["share_count"], original["ratio_as_filed"], url

    changed = set()
    for item in group["patch_existing"]:
        key, quantity, filed_ratio, url = sourced(item)
        before, after = item["before"], item["after"]
        matches = [row for row in existing if row == before]
        ratio = before["shareholding_ratio"]
        if (len(matches) != 1 or key in changed or tuple(before[field] for field in identity) != key
                or before["shareholding"] != ratio or not re.fullmatch(r"\d+(?:\.\d+)?%", ratio)
                or Decimal(filed_ratio[:-1]).quantize(Decimal(ratio[:-1]), rounding=ROUND_HALF_UP) != Decimal(ratio[:-1])
                or after != {**before, "shareholding": f"{quantity:,} 股普通股（{ratio}）",
                               "source_urls": list(dict.fromkeys([*before["source_urls"], url])),
                               "field_source_urls": {**before.get("field_source_urls", {}), "shareholding": url,
                                                     "shareholding_ratio": before["source_url"]}}):
            raise ValueError("Share quantity must fill a single exact row and keep its disclosed ratio")
        matches[0].update(after, reported_share_count=quantity, reported_share_class=item["schedule13g_evidence"]["security_class"])
        matches[0]["field_source_urls"] = {**after["field_source_urls"], "reported_share_count": url, "reported_share_class": url}
        changed.add(key)
    for item in group["append_historical"]:
        key, quantity, ratio, url = sourced(item)
        projected = item["row"]
        if (key in seen or tuple(projected.get(field) for field in identity) != key
                or projected["source_url"] != url or projected["source_urls"] != [url]
                or projected["shareholding"] != f"{quantity:,} 股普通股（{ratio}）"
                or projected["shareholding_ratio"] != ratio
                or projected["field_source_urls"] != dict.fromkeys(
                    ("shareholding", "shareholding_ratio", "ownership_structure_as_of"), url)
                or set(projected) != set(identity) | {"shareholding", "shareholding_ratio", "institution_nature",
                                                     "source_url", "source_urls", "field_source_urls"}):
            raise ValueError("Historical share filing would change a prior holding or confuse reporting dates")
        seen.add(key)
        yield {**projected, "reported_share_count": quantity, "reported_share_class": item["schedule13g_evidence"]["security_class"],
               "field_source_urls": {**projected["field_source_urls"], "reported_share_count": url, "reported_share_class": url}}


def recruitment_programs(group, approved, existing):
    """Display a dated call and general program rules with different source scope."""
    def key(kid, values):
        return kid, values["job_position"], values["source_url"]

    seen = {key(row["kt_id"], row) for row in existing}
    categories = {
        "dated_public_fellowship_cycle": "招募公告",
        "role_category_guidance": "岗位类别说明",
        "program_eligibility_guidance": "项目资格说明",
    }
    required = {"job_position", "job_content", "job_requirement", "org_name", "source_url"}
    for kind in ("rows", "program_guidance"):
        for item in group.get(kind, ()):
            values, evidence = item["values"], item["field_evidence"]
            kid, category = item["kt_id"], item["recruitment_scope"]
            allowed = required | {"location"}
            if kind == "rows":
                allowed.add("application_deadline")
            if (item["tab"] != "T08" or type(kid) is not int or kid not in approved
                    or not required <= values.keys() <= allowed or values.keys() != evidence.keys()
                    or any(not isinstance(value, str) or not value.strip() for value in values.values())
                    or (category == "dated_public_fellowship_cycle") != (kind == "rows")):
                raise ValueError("Unexpected recruitment program fields")
            label = categories[category]
            if kind == "rows":
                day = values["application_deadline"]
                cycle = item["source_fields"]["cycle"]
                if date.fromisoformat(day).isoformat() != day or not re.fullmatch(r"\d{4}–\d{2}", cycle):
                    raise ValueError("A dated call requires its published cohort and exact deadline")
                label = f"{cycle} 届{label}"
            links = {}
            for field, refs in evidence.items():
                urls = [evidence_url(ref) for ref in refs]
                if not urls:
                    raise ValueError("Recruitment fields need official evidence")
                links[field] = urls[0]
            current = key(kid, values)
            source = values["source_url"]
            if current in seen or source != links["source_url"]:
                raise ValueError("Recruitment program must have a distinct exact source and role")
            seen.add(current)
            links["recruitment_program_type"] = source
            yield dict(kt_id=kid, **values, recruitment_program_type=label,
                       source_urls=[source], field_source_urls=links)


def historical_trademark_profiles(group, approved, existing, baseline_sha):
    """Add exactly dated trademark evidence with the role printed in the document."""
    if group is None:
        return
    if group["baseline_sha256"] != baseline_sha:
        raise ValueError("Trademark evidence requires its exact organization baseline")
    roles = {
        ("named trademark assignor", "assignment execution date"): "转让方 · 商标转让签署日",
        ("listed trademark renewal owner", "renewal approval date"): "续展权利人 · 商标续展批准日",
    }
    seen = set()
    for row in group["rows"]:
        kid, values = int(row["ktid"]), row["values"]
        source = row["source_url"]
        matches = [candidate for candidate in existing if candidate["kt_id"] == kid]
        if (kid not in approved or kid in seen or row["target_candidate"] != "T01" or len(matches) != 1
                or row["current_legal_form"] is not False
                or urlsplit(source).hostname != "ttabvue.uspto.gov"):
            raise ValueError("Historical trademark document must match one authorized institution")
        existing_profile, = matches
        archived_name = existing_profile["kt_org_name_en"]
        if archived_name == "IBM" and kid == 1056630:
            archived_name = "International Business Machines Corporation"
        entity_name = values["legal_entity_name"]
        def normalize(name):
            terms = re.findall("[a-z0-9]+", name.casefold())
            if terms and terms[-1] == "corp":
                terms[-1] = "corporation"
            return "".join(terms)

        crosscheck = row["identity_crosscheck"]
        if (normalize(crosscheck["entity_name"]) != normalize(entity_name)
                or not crosscheck["source_id"].startswith(f"enrichment:{kid}:")
                or not re.fullmatch(r"https://data\.sec\.gov/submissions/CIK\d{10}\.json", crosscheck["source_url"])
                or not re.fullmatch(r"[a-f0-9]{64}", crosscheck["source_sha256"])):
            raise ValueError("Historical trademark name needs its exact verified institution binding")
        day = values["record_context_day"]
        if normalize(entity_name) != normalize(archived_name) or date.fromisoformat(day).isoformat() != day:
            raise ValueError("Trademark record identifies a different legal entity or date")
        cites = {}
        for field in ("legal_entity_name", "legal_form_as_reported", "organization_jurisdiction_as_reported",
                      "record_context_day", "record_context_day_basis", "record_role"):
            refs = row["field_evidence"][field]
            if not refs or any(evidence_url(ref) != source or ref["source_sha256"] != row["source_sha256"]
                               for ref in refs):
                raise ValueError("Historical trademark field lacks exact record evidence")
            match = re.search(r"page=([1-9]\d*)", refs[-1]["locator"])
            cites[field] = f"{source}#page={match[1]}" if match else source
        label = roles[values["record_role"], values["record_context_day_basis"]]
        additions = {"trademark_legal_entity": "legal_entity_name",
                     "trademark_legal_form": "legal_form_as_reported",
                     "trademark_organization_jurisdiction": "organization_jurisdiction_as_reported",
                     "trademark_record_context": "record_context_day"}
        for target, original in additions.items():
            if existing_profile.get(target):
                raise ValueError("Trademark evidence cannot replace an existing dated projection")
            existing_profile[target] = f"{day}（{label}）" if original == "record_context_day" else values[original]
            existing_profile.setdefault("field_source_urls", {})[target] = cites[original]
        seen.add(kid)


def education_procurement_awards(group, approved):
    """Keep public education contract obligations separate from assistance and spending."""
    if not group:
        return
    if group["schema"] != "zgclab.education-procurement-award-overlay.v1":
        raise ValueError("Unsupported public education contract format")
    seen = set()
    pointers = {
        "award_id": "/generated_unique_award_id", "awarding_agency": "/awarding_agency/toptier_agency/name",
        "funding_agency": "/funding_agency/toptier_agency/name", "obligation_usd": "/total_obligation",
        "performance_start": "/period_of_performance/start_date", "performance_end": "/period_of_performance/end_date",
        "recipient_name": "/recipient/recipient_name", "recipient_uei": "/recipient/recipient_uei",
        "signed_date": "/date_signed", "type_code": "/type", "type_description": "/type_description",
    }
    for item in group["rows"]:
        kid, award, source = item["kt_id"], item["award_id"], item["source_url"]
        refs, digest = item["field_evidence"], item["source_sha256"]
        start, end, signed = (item[k] for k in ("performance_start","performance_end","signed_date"))
        origin = item["official_public_url"]
        if (type(kid) is not int or kid not in approved or (kid, award) in seen
                or item["instrument"] != "procurement_contract"
                or not re.fullmatch(r"CONT_AWD_[A-Za-z0-9_.-]+_\d{4}_[A-Za-z0-9_.-]+_\d{4}", award)
                or not re.fullmatch(r"https://api\.usaspending\.gov/api/v2/awards/\d+/", source)
                or origin != "https://www.usaspending.gov/award/" + award
                or item["awarding_agency"] != "Department of Education" or item["funding_agency"] != item["awarding_agency"]
                or not re.fullmatch(r"[A-Z0-9]{12}", item["recipient_uei"]) or not item["recipient_name"]
                or not re.fullmatch(r"\d+\.\d{2}", item["obligation_usd"]) or "outlay_usd" in item
                or start > end or not all(date.fromisoformat(day).isoformat() == day for day in (signed,start,end))
                or refs.keys() != pointers.keys()
                or any(ref["pointer"] != pointers[field] or ref["source_url"] != source
                       or ref["source_sha256"] != digest for field, ref in refs.items())
                or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError("Education contract requires a precise award, recipient, amount and period")
        for key in pointers.keys() - {"obligation_usd", "type_code", "type_description"}:
            if refs[key]["source_literal"] != item[key]:
                raise ValueError("Education contract value differs from its original")
        if (Decimal(str(refs["obligation_usd"]["source_literal"])) != Decimal(item["obligation_usd"])
                or refs["type_code"]["source_literal"] != "C" or refs["type_description"]["source_literal"] != "DELIVERY ORDER"):
            raise ValueError("Education contract instrument or obligation differs from the original")
        seen.add((kid,award))
        record = {"kt_id": kid, "source_url": source, "source_urls": [origin, source],
                  "transaction_kind": "联邦采购合同（交付订单）", "counterparty": item["awarding_agency"],
                  "recipient": item["recipient_name"], "funding_agency": item["funding_agency"],
                  "funding_transaction_id": award, "amount": item["obligation_usd"], "currency": "USD",
                  "funding_amount_basis": "累计义务金额", "funding_signed_date": signed, "period": f"{start} 至 {end}"}
        record["field_source_urls"] = dict.fromkeys(("transaction_kind","counterparty","recipient","funding_agency",
                                                     "funding_transaction_id","amount","funding_signed_date","period"), source)
        yield record


def disclosed_institution_funding(group, approved, existing, public_url):
    if not group:
        return
    if group["schema"] != "official_institution_funding/v1":
        raise ValueError("Funding must use the official grant or transaction record")
    required = {"funder_name", "funder_amount", "funding_time", "assistance_purpose"}
    seen = {(row["kt_id"], *(row.get(name) for name in sorted(required))) for row in existing}
    for item in group["rows"]:
        kid = item["ktid"]
        if kid not in approved:
            continue
        values, refs = (item[k] for k in ("values", "field_evidence"))
        sources = [public_url(url) for url in values["source_urls"]]
        links = {field: evidence_url(ref) for field, ref in refs.items()}
        declared = values["field_source_urls"]
        url = public_url(item["source_url"])
        key = (kid, *(values[name] for name in sorted(required)))
        if (item["tab"] != "T11" or kid != values["kt_id"] or not url or url != values["source_url"]
                or url not in sources or None in sources or not required <= declared.keys()
                or any(link not in sources or declared.get(field) != link
                       for field, link in links.items() if field != "entity")
                or declared.keys() != links.keys() - {"entity"}
                or not values["funding_amount_basis"] or key in seen):
            raise ValueError("Funding details need distinct and locatable source fields")
        seen.add(key)
        yield {**values, "field_source_urls": {**declared, "funding_amount_basis": links["funder_amount"]}}


def institution_public_communications(group, approved, existing, baseline_sha, public_url):
    """Fill first-party descriptions and add linked public publishing portals."""
    if not group:
        return
    if (group["schema"] != "zgclab.archive-t09-public-communications.v1"
            or group["baseline_sha256"] != baseline_sha
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("Communications overlay does not match its captured archive")

    def name(kid, value):
        return kid, value.rstrip("/")

    old = {name(row["kt_id"], row["network_assets"]): row for row in existing}
    for item in group["existing_only_patches"]:
        kid, values, refs = (item[field] for field in ("kt_id","values","field_evidence"))
        if kid not in approved:
            continue
        row = old[name(kid,item["network_assets"])]
        sources = {evidence_url(ref) for ref in refs["asset_desc"]}
        if (item["tab"] != "T09" or values.keys() != {"asset_desc"} or row.get("asset_desc")
                or not values["asset_desc"] or len(sources) != 1 or not all(public_url(url) for url in sources)):
            raise ValueError("Asset description requires an original supporting institutional page")
        row.update(values)
        row.setdefault("field_source_urls", {})["asset_desc"] = sources.pop()
    added = set()
    required = {"asset_type", "asset_desc", "network_assets", "source_url", "observed_date"}
    from urllib.parse import urljoin
    for item in group["additions"]:
        kid, values, refs = (item[field] for field in ("kt_id","values","field_evidence"))
        if kid not in approved:
            continue
        url = public_url(values["source_url"])
        index = evidence_url(refs["network_assets"])
        key = name(kid,values["network_assets"])
        if (item["tab"] != "T09" or values.keys() != required or not url or item["network_assets"] != values["network_assets"]
                or url != values["network_assets"] or not public_url(index) or key in old or key in added
                or urljoin(index, refs["network_assets"]["source_literal"]).rstrip("/") != url.rstrip("/")
                or evidence_url(refs["source_url"]) != url or evidence_url(refs["asset_type"]) != index
                or {evidence_url(ref) for ref in refs["asset_desc"]} != {index,url}
                or date.fromisoformat(values["observed_date"]).isoformat() != values["observed_date"]):
            raise ValueError("Publishing portal requires a unique first-party link and the canonical portal")
        added.add(key)
        yield {"kt_id":kid, **values, "field_source_urls":{"asset_desc":url, "asset_type":index}}


def announced_education_partnerships(group, approved, existing, public_url):
    if not group:
        return
    if (group["schema"] != "official_education_partnership_projection/v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("Partnerships require an official announcement capture")
    required = {"party_a","party_b","cooperation_status","project_name","project_announced_day","source_url"}
    seen = {(r["kt_id"],r.get("party_b"),r.get("source_url")) for r in existing}
    for item in group["rows"]:
        kid, values, refs = int(item["kt_id"]), item["values"], item["field_evidence"]
        if kid not in approved:
            continue
        url = public_url(values["source_url"])
        day = values["project_announced_day"]
        key = kid, values["party_b"], url
        if (item["tab"] != "T14" or values.keys() != required or refs.keys() != required or not url or key in seen
                or date.fromisoformat(day).isoformat() != day
                or refs["project_announced_day"]["date_basis"] != "official announcement display date"
                or evidence_url(item["route_evidence"]["announcement_title"]) != url
                or any(evidence_url(ref) != url for ref in refs.values())):
            raise ValueError("Partnership must bind both organizations to its distinct published announcement")
        seen.add(key)
        yield {"kt_id":kid, **values, "field_source_urls":dict.fromkeys(sorted(required),url)}


def historical_proxy_ownership(group, approved, existing, public_url):
    if not group:
        return
    if (group["schema"] != "official_historical_proxy_projection/v1"
            or not re.fullmatch(r"[a-f0-9]{64}",group["capture_sha256"])):
        raise ValueError("Historical proxy tables require the official venue and capture")
    required = {"shareholder_name","reported_share_count","reported_share_class",
                "shareholding_ratio","proxy_ownership_table_day","source_url"}

    def identity(kid, name, day):
        return kid, re.sub(r"\W+", "", name.casefold()), day

    seen = {identity(r["kt_id"],r["shareholder_name"],r.get("proxy_ownership_table_day") or r.get("ownership_structure_as_of"))
            for r in existing}
    for item in group["rows"]:
        kid, values, refs = int(item["kt_id"]), item["values"], item["field_evidence"]
        if kid not in approved:
            continue
        url = public_url(values["source_url"])
        amount, ratio, day = (values[k] for k in ("reported_share_count","shareholding_ratio","proxy_ownership_table_day"))
        key = identity(kid,values["shareholder_name"],day)
        if (item["tab"] != "T10" or values.keys() != required or refs.keys() != required or not url or key in seen
                or values["reported_share_class"].casefold() != "common stock"
                or type(amount) is not int or amount <= 0 or not re.fullmatch(r"\d+(?:\.\d+)?%",ratio)
                or not 0 < Decimal(ratio[:-1]) <= 100 or date.fromisoformat(day).isoformat() != day
                or any(evidence_url(ref) != url for ref in refs.values())):
            raise ValueError("Historical proxy must bind corporate owner, class, quantity and dated table")
        seen.add(key)
        yield {"kt_id":kid, **values, "shareholding": f"{amount:,} 股普通股（{ratio}）",
               "field_source_urls":dict.fromkeys(sorted(required | {"shareholding"}),url)}


def institutional_academic_sites(group, approved, existing, baseline_sha, public_url):
    if not group:
        return
    if (group["schema"] != "zgclab.t12-academic-branch-evidence.v1" or group["baseline_sha256"] != baseline_sha
            or not re.fullmatch(r"[a-f0-9]{64}",group["capture_sha256"])):
        raise ValueError("Academic sites require the official directory and the original archive snapshot")
    required = {"entity_name","country","control_basis","business_description","source_url"}
    labels = {"教学分校（合同安排）":"contractual_academic_campus",
              "校外教学点（合作办学）":"partner_teaching_site"}
    directory = public_url(group["official_website"])
    seen = {(r["kt_id"],r["entity_name"].casefold()) for r in existing}
    for item in group["rows"]:
        kid, values, refs = (item[k] for k in ("kt_id","values","field_evidence"))
        if kid not in approved:
            continue
        url = public_url(values["source_url"])
        key = kid, values["entity_name"].casefold()
        links = {k:[evidence_url(x) for x in refs[k]] if isinstance(refs[k],list) else [evidence_url(refs[k])]
                 for k in sorted(required - {"source_url"})}
        if (item["tab"] != "T12" or not url or not directory or values.keys()!=required
                or item["relation_scope"]!="academic_operations_only" or key in seen
                or values["control_basis"] not in labels or not item["named_contractual_partner"]
                or links["entity_name"] != [url] or links["country"] != [url]
                or any((urlsplit(ref).hostname or "").removeprefix("www.") != (urlsplit(directory).hostname or "").removeprefix("www.") for field in links.values() for ref in field)
                or len(set(links["control_basis"])) < 2):
            raise ValueError("Academic sites need an explicit teaching relationship and original official corroboration")
        seen.add(key)
        yield {"kt_id":kid, **values, "control_basis":labels[values["control_basis"]],
               "field_source_urls":{key:refs[-1] for key,refs in links.items()}}


def fill_existing_proxy_fields(rows, group, approved, baseline_sha, public_url):
    if not group:
        return
    if (group["schema"] != "official_existing_proxy_field_first_fill/v1"
            or group["baseline_sha256"] != baseline_sha
            or not re.fullmatch(r"[a-f0-9]{64}",group["capture_sha256"])):
        raise ValueError("Existing share fields require their archived source table")
    required = {"reported_share_count", "reported_share_class", "proxy_ownership_table_day"}
    for item in group["rows"]:
        kid = int(item["kt_id"])
        if kid not in approved:
            continue
        target, values, refs = (item[k] for k in ("target","values","field_evidence"))
        url = public_url(target["source_url"])
        identity = ("shareholder_name","shareholding_ratio","source_url")
        (row,) = (r for r in rows if r["kt_id"]==kid and all(r.get(k)==target[k] for k in identity))
        count, security, day = (values[k] for k in ("reported_share_count","reported_share_class","proxy_ownership_table_day"))
        if (item["tab"] != "T10" or int(target["kt_id"]) != kid or not url
                or values.keys()!=required or refs.keys()!=required or any(row.get(k) for k in values)
                or type(count) is not int or count <= 0 or security.casefold() != "common stock"
                or date.fromisoformat(day).isoformat() != day
                or any(evidence_url(ref) != url or ref["source_sha256"] != group["source_sha256"] for ref in refs.values())):
            raise ValueError("Existing holdings may only use exact empty fields from their own proxy statement")
        row.update(values)
        row.setdefault("field_source_urls", {}).update(dict.fromkeys(sorted(required),url))


def documented_award_details(group, approved, existing):
    if not group:
        return
    if group["schema"] != "official-prime-award-detail-overlay/v1":
        raise ValueError("Additional grants require their original public award record")
    records = {(row["kt_id"],row["award_id"]):row for row in group["rows"]}
    selections = {(row["kt_id"],row.get("funding_transaction_id")):row for row in existing}
    for transaction in prime_award_transactions(
        (row for row in group["rows"] if row["kt_id"] in approved), approved
    ):
        item = records[(transaction["kt_id"],transaction["funding_transaction_id"])]
        title, recipient = item["project_title"], item["recipient_name"]
        refs = item["field_evidence"]
        if (not title or not recipient or refs["project_title"]["pointer"]!="/description"
                or refs["project_title"]["quote"]!=title or refs["recipient_name"]["pointer"]!="/recipient/recipient_name"):
            raise ValueError("Grant program and recipient require their exact source fields")
        key = transaction["kt_id"], transaction["funding_transaction_id"]
        if prior := selections.get(key):
            if prior["source_url"].rstrip("/") != transaction["source_url"].rstrip("/"):
                raise ValueError("Public award identifier has conflicting official endpoints")
            for field, value in (("program",title),("recipient",recipient)):
                if not prior.get(field):
                    prior[field] = value
                    prior.setdefault("field_source_urls", {})[field] = prior["source_url"]
        else:
            transaction.update(program=title,recipient=recipient)
            transaction["field_source_urls"].update(dict.fromkeys(("program","recipient"),transaction["source_url"]))
            yield transaction


def public_taleo_roles(group, approved, existing, public_url):
    if not group:
        return
    from urllib.parse import parse_qs
    if group["schema"] != "official-public-taleo-requisitions/v1":
        raise ValueError("Job postings must come from the official public recruitment board")

    def identity(url, leaf):
        parsed = urlsplit(url or "")
        if parsed.scheme != "https" or parsed.netloc != "phe.tbe.taleo.net" or parsed.path != f"/phe02/ats/careers/v2/{leaf}":
            return None
        query = parse_qs(parsed.query)
        if query.get("org") != ["ARKASTAT2"] or len(query.get("cws",[])) != 1:
            return None
        return query

    indexed = defaultdict(list)
    for row in existing:
        if query := identity(row.get("source_url"),"viewRequisition"):
            if len(query.get("rid",[])) == 1:
                indexed[(row["kt_id"],query["rid"][0])].append(row)
    extra = {"employment_status","employment_category","posted_pay"}
    seen = set()
    for item in group["rows"]:
        kid, rid = item["kt_id"], item["requisition_id"]
        if kid not in approved:
            continue
        key = kid,rid
        url = public_url(item["posting_url"])
        posting = identity(url,"viewRequisition")
        directory = item["directory_evidence"]
        link = identity(evidence_url(directory),"searchResults")
        values, refs = item["values"],item["field_evidence"]
        if (key in seen or not posting or not link or posting.get("cws") != link.get("cws")
                or posting.get("rid") != [rid] or directory["quote"] != url
                or evidence_url(item["posting_title"]) != url
                or any(evidence_url(ref) != url for ref in refs.values())):
            raise ValueError("Posting must be the exact institution requisition from the public board")
        seen.add(key)
        if prior := indexed.get(key):
            for row in prior:
                for field in sorted(extra & values.keys()):
                    if not row.get(field):
                        row[field]=values[field]
                        row.setdefault("field_source_urls",{})[field]=url
            continue
        expected = extra - {"posted_pay"} | {"location","application_deadline","org_name","job_content","job_requirement"}
        if (posting["cws"] != ["47"] or not expected <= values.keys() <= expected | {"posted_pay"}
                or date.fromisoformat(values["application_deadline"]).isoformat()!=values["application_deadline"]
                or date.fromisoformat(item["observed_on"]).isoformat()!=item["observed_on"]
                or not values["org_name"].endswith(item["unit"]) or not item["position"]
                or any(not re.search(r"[\u4e00-\u9fff]",values[field]) for field in ("job_content","job_requirement"))):
            raise ValueError("Student roles must retain their exact location, deadline, and source-bound summaries")
        output={"kt_id":kid,"job_position":item["position"],"accessed_date":item["observed_on"],
                "source_url":url,**values}
        output["field_source_urls"]=dict.fromkeys(sorted(refs.keys() | {"org_name","job_position"}),url)
        yield output


def civic_workforce_partnerships(group, approved, existing, public_url):
    if not group:
        return
    if group["schema"]!="official-civic-workforce-announcements/v1":
        raise ValueError("Expected original civic education partnership announcements")
    required={"kt_id","party_a","party_b","project_name","project_announced_day","cooperation_status","source_url"}
    seen={(r["kt_id"],r.get("party_b"),r.get("source_url")) for r in existing}
    for row in group["rows"]:
        kid,values,refs=row["ktid"],row["values"],row["field_evidence"]
        if kid not in approved:
            continue
        url=public_url(row["source_url"])
        key=kid,values["party_b"],url
        day=values["project_announced_day"]
        if (row["tab"]!="T14" or kid!=values["kt_id"] or not required <= values.keys() <= required | {"time_period"}
                or key in seen or not url or url!=values["source_url"]
                or date.fromisoformat(day).isoformat()!=day
                or not values.keys()-{"kt_id","source_url"} <= refs.keys()
                or any(evidence_url(ref)!=url or ref["source_sha256"]!=row["source_sha256"] for ref in refs.values())):
            raise ValueError("Civic workforce announcement must identify each distinct participating institution")
        seen.add(key)
        yield {**values,"field_source_urls":dict.fromkeys(sorted(values.keys()-{"kt_id","source_url"}),url)}


def issuer_named_investors(group, approved, existing):
    """Publish named investment disclosures while preserving the disclosed date basis."""
    if group["schema"] != "issuer_disclosed_investor_relationships/v1":
        raise ValueError("Unexpected issuer investment disclosure schema")
    required = {
        "shareholder_name", "institution_nature", "investment_time", "other_summary",
        "investment_disclosure_basis", "source_url",
    }
    seen = {
        (row["kt_id"], row["shareholder_name"].casefold().strip())
        for row in existing if row.get("shareholder_name")
    }
    for item in group["rows"]:
        kid, values, evidence = item["kt_id"], item["values"], item["field_evidence"]
        if (item["tab"] != "T10" or type(kid) is not int or kid not in approved
                or values.keys() != required or evidence.keys() != required
                or any(not isinstance(value, str) or not value.strip() for value in values.values())):
            raise ValueError("Unexpected issuer investment disclosure fields")
        urls = {field: [evidence_url(ref) for ref in refs] for field, refs in evidence.items()}
        if (any(not refs for refs in urls.values()) or values["source_url"] not in urls["source_url"]
                or values["source_url"] not in urls["shareholder_name"]):
            raise ValueError("Investment disclosure requires issuer evidence for the named relationship")
        key = kid, values["shareholder_name"].casefold().strip()
        if key in seen:
            raise ValueError("Investment disclosure duplicates an existing relationship")
        seen.add(key)
        links = {field: refs[0] for field, refs in urls.items()}
        source_urls = list(dict.fromkeys([values["source_url"], *sorted(
            {url for refs in urls.values() for url in refs} - {values["source_url"]}
        )]))
        yield {**values, "kt_id": kid, "source_urls": source_urls, "field_source_urls": links}


CIVIL_PDF_PATHS = {
    "www.gsaig.gov": "/sites/default/files/",
    "www.govinfo.gov": "/content/pkg/USCOURTS-",
    "oig.nasa.gov": "/wp-content/uploads/",
}
CIVIL_FIELDS = {
    "T02": {"risk_point", "risk_desc"},
    "T03": {"risk_point", "risk_desc", "org_name", "relationship"},
}


def official_disposition_pdf_link(ref, public_url, paths):
    url = ref["source_url"]
    page = ref["physical_page"]
    quote = ref["quote"]
    parts = urlsplit(url)
    prefix = paths.get(parts.hostname)
    if (set(ref) != {"source_url", "source_sha256", "physical_page", "locator_type", "quote"}
            or public_url(url) != url or parts.scheme != "https" or parts.netloc != parts.hostname
            or not prefix or not parts.path.startswith(prefix) or not parts.path.endswith(".pdf")
            or parts.query or parts.fragment or ref["locator_type"] != "pdf_page" or type(page) is not int
            or page < 1 or not re.fullmatch(r"[a-f0-9]{64}", ref["source_sha256"])
            or not isinstance(quote, str) or not 0 < len(quote.strip()) <= 500):
        raise ValueError("Disposition requires a locatable official PDF")
    return f"{url}#page={page}"


def official_disposition_rows(packets, tab, approved, existing, public_url, display_value, *, schema, paths):
    """Project field citations for one sealed official disposition family."""
    fields = CIVIL_FIELDS[tab]
    seen = {(row["kt_id"], row.get("risk_point")) for row in existing}
    seen_sources = {(row["kt_id"], row.get("source_url")) for row in existing}
    for packet in packets:
        if (set(packet) != {"schema", "status", "case", "evidence", "candidate_rows"}
                or packet["schema"] != schema
                or packet["status"] != "candidate_only"):
            raise ValueError("Unsupported disposition proof")
        kid = packet["case"]["ktid"]
        rows = packet["candidate_rows"]
        if (type(kid) is not int or kid not in approved or not packet["case"].get("subject_legal_name")
                or not packet["case"].get("counterparty_legal_name") or not rows
                or len(rows) != len({row["tab"] for row in rows})
                or any(row["tab"] not in CIVIL_FIELDS or row["ktid"] != kid for row in rows)):
            raise ValueError("Disposition must match the approved institution and archive tabs")
        evidence = {
            key: official_disposition_pdf_link(ref, public_url, paths)
            for key, ref in packet["evidence"].items()
        }
        for row in rows:
            if row["tab"] != tab:
                continue
            values, refs = row["fields"], row["field_evidence"]
            urls = values["source_urls"]
            source = values["source_url"]
            if (set(row) != {"tab", "ktid", "fields", "field_evidence"}
                    or set(values) != fields | {"source_url", "source_urls"} or set(refs) != fields
                    or any(not isinstance(values[key], str) or display_value(values[key]) != values[key] for key in fields)
                    or (tab == "T03" and values["org_name"] != packet["case"]["counterparty_legal_name"])
                    or not isinstance(urls, list) or not urls or urls[0] != source
                    or len(urls) != len(set(urls)) or not set(urls) <= set(evidence.values())
                    or any(not isinstance(keys, list) or not keys or not set(keys) <= evidence.keys() for keys in refs.values())):
                raise ValueError("Disposition contains unsupported fields or sources")
            links = {key: list(dict.fromkeys(evidence[ref] for ref in keys)) for key, keys in refs.items()}
            if (set(urls) != {link for refs in links.values() for link in refs}
                    or (kid, values["risk_point"]) in seen or (kid, source) in seen_sources):
                raise ValueError("Disposition evidence is missing or would duplicate an existing record")
            seen.add((kid, values["risk_point"]))
            seen_sources.add((kid, source))
            primary_links = {field: urls[0] for field, urls in links.items()}
            yield {**values, "kt_id": kid, "field_source_urls": primary_links}


def civil_dispositions(packets, tab, approved, existing, public_url, display_value):
    return official_disposition_rows(
        packets, tab, approved, existing, public_url, display_value,
        schema="zgclab.civil-docket-candidate-review.v1", paths=CIVIL_PDF_PATHS,
    )


def gao_procurement_reviews(packets, approved, existing, public_url, display_value):
    """Publish the adverse effect on the named bidder or contractor."""
    for packet in packets:
        case = packet["case"]
        primary_case = case["case_id"].split("; ", 1)[0]
        expected_path = f"/content/pkg/GAOREPORTS-{primary_case}/pdf/GAOREPORTS-{primary_case}.pdf"
        if (not re.fullmatch(r"(?:GAO-[0-9]+-[0-9]+|B-[0-9]+)", primary_case)
                or case["institution_role"] not in {"affected prime contractor", "affected bidder and protester"}
                or not case["finding_actor"] or case["finding_actor"] == case["subject_legal_name"]
                or not case["effect"] or not packet["candidate_rows"]
                or any(row["tab"] != "T03" for row in packet["candidate_rows"])
                or any(urlsplit(ref["source_url"]).path != expected_path for ref in packet["evidence"].values())):
            raise ValueError("GAO review must identify the affected institution and its own decision")
    return official_disposition_rows(
        packets, "T03", approved, existing, public_url, display_value,
        schema="zgclab.gao-procurement-review.v1",
        paths={"www.govinfo.gov": "/content/pkg/GAOREPORTS-"},
    )


UK_FTS_PACKAGE = "https://www.find-tender.service.gov.uk/api/1.0/"
UK_PAYMENT_DETAILS = "https://payments-transparency-register.supplier-information.find-tender.service.gov.uk/Home/Details/"
UK_PROCUREMENT_CORE = {
    "transaction_kind", "program", "counterparty", "recipient", "amount", "currency", "period",
    "funding_transaction_id", "funding_amount_basis", "funding_signed_date", "announcement_date",
    "uk_buyer_reference", "uk_contract_notice_id", "source_url",
}
UK_PROCUREMENT_AWARD = {
    "uk_award_amount", "uk_award_date", "uk_award_published_date", "uk_award_source_url",
}
UK_PROCUREMENT_PAYMENT = {
    "uk_payment_amount", "uk_payment_date", "uk_payment_published_date", "uk_payment_source_url",
}


def uk_procurement_contracts(group, approved, existing):
    """Project each Office notice chain as one contract and keep its payment and award fields separate."""
    if not group:
        return
    if group["schema"] != "zgclab.uk-procurement-notices.v1":
        raise ValueError("Unknown UK procurement disclosure schema")
    seen = {(row["kt_id"], row.get("funding_transaction_id")) for row in existing}
    for record in group["rows"]:
        kid, values, evidence = record["kt_id"], record["values"], record["field_evidence"]
        signed = UK_PROCUREMENT_CORE | ({"uk_signed_amount_gross"} & values.keys())
        award = UK_PROCUREMENT_AWARD | ({"uk_award_amount_gross"} & values.keys()) if (
            (UK_PROCUREMENT_AWARD | {"uk_award_amount_gross"}) & values.keys()
        ) else set()
        payment = UK_PROCUREMENT_PAYMENT if UK_PROCUREMENT_PAYMENT & values.keys() else set()
        if (record["tab"] != "T18" or type(kid) is not int or kid not in approved
                or values.keys() != signed | award | payment or values["currency"] != "GBP"
                or values["transaction_kind"] != "英国采购签订合同"
                or values["funding_amount_basis"] != "英国签订合同披露金额（不含 VAT）"
                or not re.fullmatch(r"\d{6}-\d{4}", values["uk_contract_notice_id"])):
            raise ValueError("UK contract disclosure has unexpected fields or an unapproved supplier")
        for field in ("program", "counterparty", "recipient", "uk_buyer_reference"):
            if not isinstance(values[field], str) or not values[field].strip():
                raise ValueError("UK disclosure requires an exact project, legal parties and buyer reference")
        identity = record["supplier_binding"]
        if " ".join(identity["legal_name"].casefold().split()) != " ".join(values["recipient"].casefold().split()):
            raise ValueError("UK contract recipient must use the verified legal supplier")
        if identifier := identity.get("identifier"):
            if (identifier["scheme"] != "GB-COH" or not re.fullmatch(r"[A-Z0-9]{8}", identifier["id"])
                    or not re.fullmatch(r"https://find-and-update\.company-information\.service\.gov\.uk/company/"
                                        + re.escape(identifier["id"]) + r"/filing-history/[A-Za-z0-9]+/document",
                                        identity["parent_evidence"]["source_url"])
                    or not re.fullmatch(r"[a-f0-9]{64}", identity["parent_evidence"]["sha256"])
                    or not identity["parent_evidence"]["pointer"] or not identity["parent_evidence"]["parent"]):
                raise ValueError("UK subsidiary requires an exact legal registration and proof of group identity")
        elif (" d/b/a " not in values["recipient"].casefold()
              or not re.fullmatch(r"GB-FTS-\d+", identity.get("local_party_id", ""))):
            raise ValueError("UK release-local party ID requires the notice's explicit trading alias")

        transaction = values["funding_transaction_id"]
        if not re.fullmatch(r"ocds-h6vhtk-[0-9a-f]{6}/[A-Za-z0-9_-]+", transaction):
            raise ValueError("UK contract must use its OCID and contract identifier")
        ocid = transaction.split("/", 1)[0]
        source = UK_FTS_PACKAGE + "ocdsReleasePackages/" + values["uk_contract_notice_id"]
        capture = UK_FTS_PACKAGE + "ocdsRecordPackages/" + ocid
        digest = record["capture_sha256"]
        if (source != values["source_url"] or capture != record["capture_url"]
                or not re.fullmatch(r"[a-f0-9]{64}", digest) or (kid, transaction) in seen):
            raise ValueError("UK contract requires one exact Cabinet Office source per contract")
        seen.add((kid, transaction))

        monetary = {"amount", "uk_signed_amount_gross", "uk_award_amount", "uk_award_amount_gross", "uk_payment_amount"}
        for field in values.keys() & monetary:
            amount = values[field]
            if (type(amount) not in {int, float} or not Decimal(str(amount)).is_finite()
                    or amount <= 0 or Decimal(str(amount)).as_tuple().exponent < -2):
                raise ValueError("UK procurement amount must preserve the disclosed GBP precision")
        if (values.get("uk_signed_amount_gross", values["amount"]) < values["amount"]
                or (award and values.get("uk_award_amount_gross", values["uk_award_amount"]) < values["uk_award_amount"])):
            raise ValueError("UK gross amount cannot be lower than the disclosed net amount")
        date_fields = {"funding_signed_date", "announcement_date", "uk_award_date", "uk_award_published_date",
                       "uk_payment_date", "uk_payment_published_date"}
        dates = {field: date.fromisoformat(values[field]) for field in values.keys() & date_fields}
        start, end = map(date.fromisoformat, values["period"].split(" 至 "))
        if (any(d.isoformat() != values[f] for f, d in dates.items())
                or start > end or dates["funding_signed_date"] > min(dates["announcement_date"], end)
                or (award and not dates["uk_award_date"] <= dates["uk_award_published_date"] <= dates["announcement_date"])
                or (payment and not dates["funding_signed_date"] <= dates["uk_payment_date"] <= dates["uk_payment_published_date"])):
            raise ValueError("UK disclosure dates must preserve award, signing and payment chronology")

        signed_fields = {
            "program": r"(?:contracts/\d+/title|tender/title)", "counterparty": "buyer/name",
            "recipient": r"awards/\d+/suppliers/0/name", "amount": r"contracts/\d+/value/amount",
            "currency": r"contracts/\d+/value/currency", "period": r"contracts/\d+/period",
            "funding_signed_date": r"contracts/\d+/dateSigned", "announcement_date": "date",
            "funding_transaction_id": r"contracts/\d+/id", "uk_buyer_reference": "tender/id",
            "uk_contract_notice_id": "id",
        }
        if "uk_signed_amount_gross" in values:
            signed_fields["uk_signed_amount_gross"] = r"contracts/\d+/value/amountGross"
        award_fields = {}
        if award:
            award_source = values["uk_award_source_url"]
            if not re.fullmatch(re.escape(UK_FTS_PACKAGE) + r"ocdsReleasePackages/\d{6}-\d{4}", award_source) or award_source == source:
                raise ValueError("Award fields must link to their distinct official notice")
            award_fields = {"uk_award_amount": r"awards/\d+/value/amount", "uk_award_date": r"awards/\d+/date",
                            "uk_award_published_date": "date"}
            if "uk_award_amount_gross" in values:
                award_fields["uk_award_amount_gross"] = r"awards/\d+/value/amountGross"
        payment_fields = {}
        if payment:
            payment_source = values["uk_payment_source_url"]
            if not re.fullmatch(re.escape(UK_PAYMENT_DETAILS) + r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", payment_source):
                raise ValueError("Payment must link to the official payment receipt")
            payment_fields = {"uk_payment_amount": "Payment register/Payment value (excluding VAT)",
                              "uk_payment_date": "Payment register/Date payment made",
                              "uk_payment_published_date": "Payment register/Date payment was published"}

        if evidence.keys() != signed_fields.keys() | award_fields.keys() | payment_fields.keys():
            raise ValueError("UK disclosures require references for each source field")
        links = {}
        for fields, field_url in ((signed_fields, source), (award_fields, values.get("uk_award_source_url"))):
            if not fields:
                continue
            positions = set()
            contract_positions = set()
            award_positions = set()
            for field, path in fields.items():
                ref = evidence[field]
                pointer = re.fullmatch(r"(/records/0/releases/\d+)/(" + path + ")", ref["pointer"])
                if (ref["source_url"] != field_url or ref["source_sha256"] != digest
                        or ref.get("capture_url") != capture or not pointer):
                    raise ValueError("UK OCDS source references must point to their own notice and field")
                positions.add(pointer[1])
                parts = pointer[2].split("/")
                if parts[0] == "contracts":
                    contract_positions.add(parts[1])
                elif parts[0] == "awards":
                    award_positions.add(parts[1])
                links[field] = field_url
            if len(positions) != 1 or len(contract_positions) > 1 or len(award_positions) > 1:
                raise ValueError("UK disclosure fields cannot mix multiple release or contract positions")
        receipt_hashes = set()
        for field, pointer in payment_fields.items():
            ref = evidence[field]
            if (ref["source_url"] != payment_source or ref["pointer"] != pointer
                    or not re.fullmatch(r"[a-f0-9]{64}", ref["source_sha256"])):
                raise ValueError("UK payment fields must reference the labeled receipt values")
            receipt_hashes.add(ref["source_sha256"])
            links[field] = payment_source
        if len(receipt_hashes) > 1:
            raise ValueError("UK payment fields must describe just one receipt")

        output = dict(values)
        for field, label in (("funding_signed_date", "uk_contract_signed_date"), ("recipient", "uk_supplier")):
            output[label] = output.pop(field)
            links[label] = links.pop(field)
        links["funding_amount_basis"] = source
        yield {**output, "kt_id": kid, "field_source_urls": links,
               "source_urls": list(dict.fromkeys(links.values()))}


def authority_agreements(group, approved, existing, public_url, display_value):
    """Keep concluded administrative agreements distinct from their underlying allegations."""
    if group["schema"] != "official_administrative_agreement/v1":
        raise ValueError("Invalid administrative agreement source")
    existing_keys = {(row["kt_id"], row.get("source_url")) for row in existing}
    for record in group["rows"]:
        kid, values, refs = record["kt_id"], record["values"], record["evidence"]
        if (type(kid) is not int or kid not in approved or record["tab"] != "T05"
                or not record["legal_name"] or set(refs) != {"order", "conditions", "agreement", "scope"}
                or set(values) != {"risk_point", "risk_desc", "source_url", "public_notice_url"}
                or any(not isinstance(values[key], str) or display_value(values[key]) != values[key]
                       for key in ("risk_point", "risk_desc"))):
            raise ValueError("Administrative agreement falls outside the archive field scope")
        for ref in refs.values():
            if (not re.fullmatch(r"https://www\.pmddtc\.state\.gov/sys_attachment\.do\?sys_id=[a-f0-9]{32}",
                                 ref["source_url"])
                    or public_url(ref["source_url"]) != ref["source_url"]
                    or not re.fullmatch(r"[a-f0-9]{64}", ref["source_sha256"])
                    or type(ref["physical_page"]) is not int or ref["physical_page"] < 1
                    or not ref["anchors"]):
                raise ValueError("Administrative agreement requires locatable Department of State originals")
        order = values["source_url"]
        notice = values["public_notice_url"]
        if (refs["order"]["source_url"] != order or refs["conditions"]["source_url"] != order
                or record["legal_name"] not in refs["order"]["anchors"]
                or not re.fullmatch(r"https://2021-2025\.state\.gov/[a-z0-9-]+/", notice)
                or public_url(notice) != notice or (kid, order) in existing_keys):
            raise ValueError("Administrative agreement source is duplicated or differs from its binding")
        existing_keys.add((kid, order))
        yield {"kt_id": kid, "risk_point": values["risk_point"], "risk_desc": values["risk_desc"],
               "source_url": order, "source_urls": [order, notice],
               "field_source_urls": {"risk_point": order,
                                     "risk_desc": f"{order}#page={refs['conditions']['physical_page']}"}}


def trade_notice_digest(group, scope, previous, public_url, display_value):
    """Project historical notices attributed to their issuer by the official digest author."""
    if group["schema"] != "official_trade_notice_digest/v1":
        raise ValueError("Invalid official trade digest schema")
    seen = {(row["kt_id"], row.get("source_url")) for row in previous}
    for case in group["rows"]:
        kid = case["kt_id"]
        document = case["source_url"]
        issuer = case["issuer_original"]
        day = case["announcement_date"]
        page_number = case["physical_page"]
        if (case["tab"] != "T05" or type(kid) is not int or kid not in scope
                or not case["institution_legal_name"]
                or not re.fullmatch(r"https://www\.jetro\.go\.jp/form5/pub/pcb/nl[0-9]{4}/files/nl[0-9]{4}\.pdf", document)
                or not re.fullmatch(r"https://www\.mofcom\.gov\.cn/zwgk/zcfb/art/[0-9]{4}/art_[a-f0-9]{32}\.html", issuer)
                or public_url(document) != document or public_url(issuer) != issuer
                or not re.fullmatch(r"[a-f0-9]{64}", case["source_sha256"])
                or type(page_number) is not int or page_number <= 0
                or date.fromisoformat(day).isoformat() != day
                or any(not isinstance(case[key], str) or display_value(case[key]) != case[key]
                       for key in ("risk_point", "risk_desc"))):
            raise ValueError("Trade notice requires an approved identity and exact official date and source")
        page = f"{document}#page={page_number}"
        if (kid, page) in seen:
            raise ValueError("Duplicate trade notice evidence")
        seen.add((kid, page))
        yield {
            "kt_id": kid, "risk_point": case["risk_point"], "risk_desc": case["risk_desc"],
            "source_url": page, "source_urls": [page, issuer],
            "field_source_urls": {"risk_point": issuer, "risk_desc": page, "source_document_dates": issuer},
            "source_document_dates": [{"kind": "regulatory_order_public_notice_date", "day": day, "url": issuer}],
        }


def fbi_administered_statutory_entity(group, approved, existing):
    """Project the statutory administrative assignment with its separate relationship qualifier."""
    if not group:
        return
    if group["schema"] != "zgclab.uscode-fbi-administrative-assignment.v1" or len(group["rows"]) != 1:
        raise ValueError("Unexpected statutory assignment record")
    item, = group["rows"]
    kid, values, evidence = item["kt_id"], item["values"], item["field_evidence"]
    entity = "National Gang Intelligence Center"
    source = "https://uscode.house.gov/us/usc/119-120/t34/s41507/"
    description = "《美国法典》第34编第41507(a)节规定，该中心设在美国联邦调查局并由其管理。"
    clause = "to be housed at and administered by the Federal Bureau of Investigation"
    relation_path = '//p[@class="statutory-body" and normalize-space(translate(., " ", " "))="(a) Establishment"]/following-sibling::p[1]'
    pointers = {"entity_name": ('//h3[@class="section-head"]', entity),
                "control_basis": (relation_path, clause), "business_description": (relation_path, clause)}
    if (kid != 1000110 or kid not in approved or item["tab"] != "T12"
            or item["statutory_relation_kind"] != "administrative_subordination"
            or item["statutory_citation"] != "34 U.S.C. § 41507(a)"
            or values != {"entity_name": entity, "control_basis": "explicit_control",
                          "business_description": description, "source_url": source}
            or evidence.keys() != pointers.keys()
            or any(row["kt_id"] == kid and row["entity_name"].strip().casefold() == entity.casefold()
                   for row in existing)):
        raise ValueError("Public statute does not support the distinct scoped administrative entity")
    digest = "c97a0e5195876d9d855f7481d5ff43b27819ce7d1cba4c2a2f36ca4ae5c94691"
    for field, (path, literal) in pointers.items():
        ref, = evidence[field]
        if (evidence_url(ref) != source or ref["source_sha256"] != digest
                or ref["pointer"] != path or ref["source_literal"] != literal):
            raise ValueError("Statutory source must match the captured provision verbatim")
    yield {**values, "kt_id": kid, "source_urls": [source], "field_source_urls": dict.fromkeys(pointers, source),
           "statutory_control_evidence": {"kind": "administrative_subordination", "url": source}}


def published_institutional_announcements(group, scope, previous, public_url, display_value):
    """Bind a dated official briefing and its archived dispatch to the named institution."""
    if group["schema"] != "published_institutional_announcement/v1":
        raise ValueError("Invalid institutional announcement schema")
    seen = {(row["kt_id"], row.get("source_url")) for row in previous}
    for row in group["rows"]:
        kid, day = row["kt_id"], row["announced_on"]
        issuer, values, evidence = row["issuer_url"], row["values"], row["evidence"]
        source = values["source_url"]
        if (row["tab"] != "T05" or type(kid) is not int or kid not in scope
                or row["announcement_kind"] != "dated_spokesperson_briefing"
                or date.fromisoformat(day).isoformat() != day
                or not re.fullmatch(r"https://www\.mfa\.gov\.cn/web/fyrbt_[0-9]+/[0-9]{6}/t[0-9]{8}_[0-9]+\.shtml", issuer)
                or f"/t{day.replace('-', '')}_" not in issuer
                or not re.fullmatch(r"https://en\.chinadiplomacy\.org\.cn/[0-9]{4}-[0-9]{2}/[0-9]{2}/content_[0-9]+\.shtml", source)
                or public_url(issuer) != issuer or public_url(source) != source
                or set(values) != {"risk_point", "risk_desc", "source_url"}
                or set(evidence) != {"publisher", "dated_announcement", "institutional_measures"}
                or any(not isinstance(values[field], str) or display_value(values[field]) != values[field]
                       for field in ("risk_point", "risk_desc")) or (kid, source) in seen):
            raise ValueError("Announcement requires a dated original issuer and named organization scope")
        if (len({ref["source_sha256"] for ref in evidence.values()}) != 1
                or any(ref["source_url"] != source or not re.fullmatch(r"[a-f0-9]{64}", ref["source_sha256"])
                       or not ref["pointer"].startswith("/html/") or not ref["anchors"] for ref in evidence.values())):
            raise ValueError("Announcement does not bind to its dated publication evidence")
        seen.add((kid, source))
        yield {**values, "kt_id": kid, "source_urls": [source, issuer],
               "field_source_urls": {"risk_point": issuer, "risk_desc": source, "source_document_dates": issuer},
               "source_document_dates": [{"kind": "announced_public_briefing_date", "day": day, "url": issuer}]}


def reported_court_dispositions(packets, approved, existing, public_url, display_value):
    """Project an appellate holding with the court opinion and its sealed public reproduction."""
    seen = {(row["kt_id"], row.get("source_url")) for row in existing}
    fields = CIVIL_FIELDS["T03"]
    for packet in packets:
        if (set(packet) != {"schema", "status", "case", "evidence", "candidate_rows"}
                or packet["schema"] != "zgclab.reported-court-disposition-review.v1"
                or packet["status"] != "candidate_only"):
            raise ValueError("Unsupported reported appellate disposition")
        case = packet["case"]
        kid = case["ktid"]
        docket = case["docket"]
        row, = packet["candidate_rows"]
        values, refs = row["fields"], row["field_evidence"]
        evidence = packet["evidence"]
        if (type(kid) is not int or kid not in approved
                or not re.fullmatch(r"20\d{2}-\d+", docket)
                or case["disposition"] != "affirmance_with_costs_of_summary_judgment_dismissing_indemnity_claim"
                or case["archived_capture_is_public_reproduction"] is not True
                or case["published_original_available_on_web"] is not True
                or set(row) != {"tab", "ktid", "fields", "field_evidence"} or row["tab"] != "T03" or row["ktid"] != kid
                or set(values) != fields | {"source_url", "source_urls"} or set(refs) != fields
                or any(not isinstance(values[key], str) or display_value(values[key]) != values[key] for key in fields)
                or values["org_name"] != case["counterparty_legal_name"]
                or set(evidence) != {"case", "court", "date", "scope", "parties", "holding"}
                or any(not isinstance(items, list) or not items or not set(items) <= evidence.keys()
                       for items in refs.values())):
            raise ValueError("Appellate decision does not support the scoped archive record")
        if (docket not in evidence["case"]["quote"].replace("–", "-")
                or not all(name.upper() in evidence["parties"]["quote"].upper()
                           for name in (case["subject_legal_name"], case["counterparty_legal_name"]))
                or "dismissing the cause of action for common-law indemnification" not in evidence["scope"]["quote"]
                or "affirmed, with costs" not in evidence["holding"]["quote"]
                or "Appellate Division" not in evidence["court"]["quote"]
                or datetime.strptime(evidence["date"]["quote"], "%d %B %Y").date().isoformat() != case["decision_on"]):
            raise ValueError("Appellate record must bind the parties to the exact indemnity outcome")
        links = {}
        captures = set()
        originals = set()
        for label, ref in evidence.items():
            source = ref["published_original"]
            page = ref["published_original_page"]
            mirror = ref["capture_url"]
            digest = ref["capture_sha256"]
            if (ref["capture_kind"] != "public_court_text_reproduction" or ref["locator_type"] != "html_xpath"
                    or type(page) is not int or page < 1 or not ref["pointer"].startswith("/html/body/")
                    or not ref["quote"] or not re.fullmatch(r"[a-f0-9]{64}", digest)
                    or not re.fullmatch(r"https://www\.nycourts\.gov/courts/ad2/Handdowns/20\d{2}/Decisions/D\d+[.]pdf", source)
                    or not re.fullmatch(r"https://case-law\.vlex\.com/vid/[a-z0-9-]+-\d+", mirror)
                    or public_url(source) != source or public_url(mirror) != mirror):
                raise ValueError("Appellate evidence requires a court original and locatable public reproduction")
            links[label] = f"{source}#page={page}"
            captures.add((mirror, digest))
            originals.add(source)
        official = links["holding"]
        if (len(captures) != 1 or len(originals) != 1 or values["source_url"] != official
                or values["source_urls"] != [official, next(iter(captures))[0]] or (kid, official) in seen):
            raise ValueError("Appellate decision sources must agree without a duplicate record")
        seen.add((kid, official))
        yield {**values, "kt_id": kid, "field_source_urls": {key: links[items[0]] for key, items in refs.items()}}
