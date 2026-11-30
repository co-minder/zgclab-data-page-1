#!/usr/bin/env python3
"""Project a verified institution delivery into private inputs for build_protected.py."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import ipaddress
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import parse_qsl, unquote, urlsplit, urlunsplit

HERE = Path(__file__).resolve().parent
APPROVED_IDS = {
    1000110, 1000480, 1000490, 1000580, 1000760, 1001140, 1001150,
    1001190, 1001210, 1001270, 1001290, 1001350, 1002550, 1055920,
    1056514, 1056587, 1056630, 2572960, 2575920, 5775050,
}
FILES = {
    "T01": "basic", "T02": "function_risk", "T03": "relation_risk",
    "T04": "held_data_risk", "T05": "china_activity_risk", "T06": "dept",
    "T07": "staff", "T08": "recruit", "T09": "network_asset",
    "T10": "shareholder", "T11": "funder", "T12": "controlled_entity",
    "T13": "fund", "T14": "cooperation", "T15": "conference",
}
RISK_FIELDS = "risk_point risk_desc risk_level discover_time"
RAW_TABLE_REFERENCE_TABS = {
    "regulatory_dispositions": ("T02", "T03", "T04", "T05"),
    "financial_filing_facts": ("T01",),
    "statutory_registration_events": ("T01",),
    "records_governance_documents": ("T04",),
    "records_retention_items": ("T04",),
    "records_governance_date_observations": ("T04",),
    "funding_payment_disclosures": ("T11",),
}
T01_REGISTRY_FIELDS = ("registration_number", "registry_first_filing_day", "charter_effective_day")
DISPLAY_FIELDS = {
    "T01": (
        "kt_org_name kt_org_name_en kt_org_short_name kt_type kt_country kt_station kt_establish_time "
        "kt_superior_dept kt_website kt_profile details_tags " + " ".join(T01_REGISTRY_FIELDS)
    ),
    "T02": RISK_FIELDS, "T03": RISK_FIELDS + " org_name relationship",
    "T04": RISK_FIELDS, "T05": RISK_FIELDS,
    "T06": "dept_name dept_name_en dept_manager dept_function tag parent_unit_name chart_as_of chart_period_label",
    "T07": "person_name person_name_en position current_org staff_status appointment_announced_day appointment_effective_day career_exp",
    "T08": "job_position org_name job_content job_requirement location publish_date application_deadline accessed_date",
    "T09": "asset_type asset_desc network_assets observed_date",
    "T10": "shareholder_name institution_nature business_description investment_preference other_summary shareholding shareholding_ratio ownership_structure_as_of investment_time tags",
    "T11": "funder_name award_program award_year statement_fiscal_period_end assistance_purpose institution_nature business_description activity_preference other_summary funding_time funder_amount tags",
    "T12": "entity_name control_basis intermediate_controller country shareholding_ratio ownership_structure_as_of consolidation_report_date consolidation_source_url statement_fiscal_period_end financial_separation_day business_description investment_time",
    "T13": ("fund_name funding_source fund_management_body investment_approver investment_preference portfolio_organizations "
            "fund_announced_date endowment_reporting_period_end"),
    "T14": "party_a party_b cooperation_status tags time_period",
    "T15": "conference_name conference_type organization_roles topic start_date end_date location organizers participant_organizations participants",
}
PUBLIC_FIELD_SOURCE_FIELDS = {
    "T06": ("dept_name_en", "dept_function"),
    "T08": ("location", "job_content", "job_requirement", "org_name", "publish_date", "accessed_date"),
    "T09": ("asset_desc",),
    "T10": ("ownership_structure_as_of",),
    "T12": ("control_basis", "shareholding_ratio", "ownership_structure_as_of"),
    "T07": ("appointment_announced_day", "appointment_effective_day", "staff_status", "current_org"),
    "T13": ("fund_management_body", "fund_announced_date", "funding_source"),
    "T14": ("time_period",),
    "T15": ("organization_roles",),
}
IDENTITIES = {
    "T01": ("kt_org_name", "kt_org_name_en"), "T02": ("risk_point",),
    "T03": ("risk_point",), "T04": ("risk_point",), "T05": ("risk_point",),
    "T06": ("dept_name",), "T07": ("person_name", "position"),
    "T08": ("job_position",), "T09": ("asset_type", "network_assets"),
    "T10": ("shareholder_name",), "T11": ("funder_name",),
    "T12": ("entity_name",), "T13": ("fund_name",), "T14": ("party_a", "party_b"),
    "T15": ("conference_name",),
}
SAFE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,99}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
RAW_INTERNAL_COLUMNS = {"source_id", "source_sha256", "hash_basis", "raw_locator", "observation_key", "field_evidence"}
PRIVATE_TEXT = re.compile(
    r"(?:cos:|s3:|oss:|file://|/home/ubuntu|/Users/|/var/folders/|/tmp/|"
    r"\.local/state/|(?:^|[\s/])(?:objects|text)/[0-9a-f]{10}|"
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|\+\d[\d ().-]{7,}\d|"
    r"\b\d{3}[- .]\d{3}[- .]\d{4}\b|\(\d{2,4}\)\s*\d{3,4}[- .]\d{4})",
    re.I,
)
SECRET_PARAM = re.compile(r"token|signature|credential|password|secret|api[_-]?key|authorization|^sig$|^key$", re.I)
STATUSES = {
    "has_supported_rows", "filled_with_open_fields", "evidence_without_confirmed_row",
    "source_gap", "no_source", "evidence_gap", "awaiting_applicability", "not_applicable",
    "no_source_passages", "no_evidence", "collection_gap",
}


def digest(data):
    return sha256(data).hexdigest()


def authenticated_file(root, checksums, relative):
    expected = checksums.get(relative)
    if not isinstance(expected, str) or not SHA.fullmatch(expected):
        raise ValueError(f"Missing delivery checksum: {relative}")
    file_path = (root / relative).resolve(strict=True)
    if not file_path.is_relative_to(root):
        raise ValueError(f"Delivery file escapes package: {relative}")
    data = file_path.read_bytes()
    if digest(data) != expected:
        raise ValueError(f"Delivery checksum mismatch: {relative}")
    return data


def scope(value, preview=False):
    if (not isinstance(value, list) or not value or any(type(x) is not int for x in value)
            or len(set(value)) != len(value) or not set(value) <= APPROVED_IDS
            or (not preview and set(value) != APPROVED_IDS)):
        raise ValueError("Delivery institution scope does not match the approved list")
    return set(value)


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid verified aggregate count")
    return value


def public_url(value):
    if not isinstance(value, str) or len(value) > 1500 or not value:
        return None
    if re.search(r"[\x00-\x20\\]", value) or PRIVATE_TEXT.search(unquote(value)):
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if (parts.scheme not in {"http", "https"} or parts.username or parts.password
                or not host or "." not in host or parts.port not in {None, 80, 443}):
            return None
        host = host.rstrip(".")
        if host.endswith((".local", ".internal", ".localhost", ".test", ".invalid")):
            return None
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            if not re.fullmatch(r"[a-z0-9.-]+\.[a-z][a-z0-9-]*", host, re.I):
                return None
        else:
            if not addr.is_global:
                return None
        if any(SECRET_PARAM.search(key) for key, _ in parse_qsl(parts.query, keep_blank_values=True)):
            return None
    except ValueError:
        return None
    # Preserve the published return member identifier for IRS ZIP archives.
    member = ""
    if (parts.scheme == "https" and host == "apps.irs.gov" and not parts.query
            and re.fullmatch(r"/pub/epostcard/990/xml/\d{4}/\d{4}_TEOS_XML_\d{2}[A-Z]\.zip", parts.path)
            and re.fullmatch(r"\d{18}_public\.xml", parts.fragment)):
        member = parts.fragment
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, member))


def display_value(value):
    if isinstance(value, str):
        value = value.strip()
        if value and len(value) <= 1200 and not PRIVATE_TEXT.search(value):
            return value
    elif type(value) is int:
        return value
    elif isinstance(value, list) and len(value) <= 20:
        keep = [display_value(v) for v in value if isinstance(v, str)]
        if any(v is not None for v in keep):
            return [v for v in keep if v is not None]
    return None


def publication_row(row):
    tab = row["tab"]
    fields = row["fields"]
    links = list(dict.fromkeys(
        link for citation in row["citations"] if isinstance(citation, dict)
        if (link := public_url(citation.get("url")))
    ))
    if not links:
        return None
    public = {"kt_id": row["ktid"]}
    aliases = {
        "T10": {"investment_time": "investment_or_funding_time"},
        "T11": {"funding_time": "investment_or_funding_time", "activity_preference": "investment_preference_domains"},
        "T12": {"investment_time": "investment_or_funding_time"},
    }.get(tab, {})
    for field in DISPLAY_FIELDS[tab].split():
        value = fields.get(field)
        if not value and field in aliases:
            value = fields.get(aliases[field])
        if field in {"kt_website", "consolidation_source_url"} or (
            field == "network_assets" and isinstance(value, str) and "://" in value
        ):
            value = public_url(value)
        elif tab == "T08" and field == "job_requirement" and isinstance(value, str) and "\n" in value:
            lines = display_value(value.splitlines())
            value = "\n".join(lines) if lines else None
        else:
            value = display_value(value)
        if value is not None:
            public[field] = value
    if tab == "T11" and not public.get("funder_name"):
        for name_field in T11_NAME_FIELDS[1:]:
            name = display_value(fields.get(name_field))
            if isinstance(name, str):
                public["funder_name"] = name
                break
    if tab == "T01":
        if not any(public.get(field) for field in IDENTITIES[tab]):
            return None
    elif not all(public.get(field) for field in IDENTITIES[tab]):
        return None
    if tab == "T10" and not public.get("shareholding") and public.get("shareholding_ratio"):
        public["shareholding"] = public["shareholding_ratio"]
    if tab == "T12" and public.get("consolidation_source_url"):
        if source := public_url(fields.get("source_url")):
            public["source_url"] = source
            links = [source, *(link for link in links if link != source)]
    else:
        public["source_url"] = links[0]
    public["source_urls"] = links[:6]
    if tab == "T06" and public.get("dept_manager"):
        snapshots = []
        for cite in row["citations"]:
            proof = cite.get("role_snapshot", {})
            if (proof.get("archive_unit") != fields.get("dept_name") or
                    not cite.get("field_locations", {}).get("dept_manager")):
                continue
            role = display_value(proof.get("source_role"))
            day = proof.get("observed_or_reported_day")
            meaning = proof.get("date_meaning")
            origin = public_url(cite.get("url"))
            if (not role or not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or
                    meaning not in {"issuer_explicit_as_of", "sealed_directory_observed_on"} or not origin):
                raise ValueError("Department head snapshot is incomplete")
            snapshots.append({"role": role, "day": day, "meaning": meaning, "url": origin})
        if len(snapshots) > 1:
            raise ValueError("Department head snapshot is ambiguous")
        if snapshots:
            public["dept_manager_evidence"] = snapshots[0]
    if tab == "T15":
        event_proofs = {}
        allowed = {
            "conference_type": {"genre_explicit_in_exact_official_event_title"},
            "location": {"official_event_page_venue_or_online_format", "actual_virtual_audience_from_organizer_recap",
                         "published_own_event_schedule_venue", "approved_participant_calendar_location",
                         "issuer_announced_virtual_webcast_for_exact_held_meeting", "retrospective_university_location",
                         "scheduled_dated_workshop_venue"},
            "start_date": {"official_calendar_scheduled_local_start_day", "meeting_held_day_from_filed_item_5_07",
                           "actual_opening_day", "held_previous_local_day_relative_to_publisher_dateline",
                           "retrospectively_reported_first_conference_day", "published_own_event_schedule_day"},
            "end_date": {"actual_proceeding_close_day", "official_calendar_scheduled_local_end_day",
                         "retrospectively_reported_last_conference_day"},
            "organizers": {"corporate_issuer_named_in_its_held_stockholders_meeting", "hearing_subcommittee_of_the_house",
                           "both_institutions_explicitly_cohosted", "explicit_institutional_host"},
            "organization_roles": {"past_tense_institutional_cohost", "organizer_identified_by_scheduled_calendar",
                                   "confirmed_issuer_speaker", "convener_of_its_own_annual_stockholders_meeting",
                                   "past_tense_speaking_attested_by_speaker_org", "witness_speaking_in_proceedings",
                                   "past_tense_institutional_host", "issuer_program_explicit_presenter",
                                   "named_sponsor_in_prospective_conference_announcement"},
        }
        for cite in row["citations"]:
            for field, kind in cite.get("event_field_semantics", {}).items():
                if field not in public:
                    continue
                origin = public_url(cite.get("url"))
                if (kind not in allowed.get(field, ()) or not origin or field in event_proofs
                        or not cite.get("field_locations", {}).get(field)):
                    raise ValueError("Event field does not have a unique qualified original")
                event_proofs[field] = {"kind": kind, "url": origin}
        if event_proofs:
            public["event_field_evidence"] = event_proofs
    if tab in {"T10", "T12"}:
        transaction = [cite for cite in row["citations"] if cite.get("investment_time_semantics")]
        if transaction:
            cite, = transaction
            kind = cite["investment_time_semantics"]
            url = public_url(cite.get("url"))
            if (kind not in {"completed share issuance and sale", "issuer-confirmed acquisition completion"}
                    or not url or not cite.get("field_locations", {}).get("investment_time")
                    or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", public.get("investment_time", ""))):
                raise ValueError("Transaction closing date is missing its exact source or basis")
            public["investment_time_evidence"] = {"kind": kind, "url": url}
    for field, source_field in (
        ("statement_fiscal_period_end", "reporting_period_source_url"),
        ("financial_separation_day", "financial_separation_source_url"),
    ):
        if not (day := public.get(field)):
            continue
        if field == "financial_separation_day" and public.get("control_basis") != "historical_accounting_consolidation":
            raise ValueError("Financial separation requires a historical accounting record")
        sources = set()
        for cite in row["citations"]:
            locator = cite.get("field_locations", {}).get(field)
            if locator and (url := public_url(cite.get("url"))):
                if field == "financial_separation_day" and (page := re.search(r"#page=([1-9]\d*);", locator)):
                    url += "#page=" + page[1]
                sources.add(url)
        if len(sources) != 1 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise ValueError("Date of a filing period or separation has no unique public source")
        public[source_field], = sources
    field_sources = {}
    for field in PUBLIC_FIELD_SOURCE_FIELDS.get(tab, ()):
        if field not in public:
            continue
        candidates = {
            url for cite in row["citations"]
            if isinstance(cite.get("field_locations", {}).get(field), str)
            and cite["field_locations"][field]
            and (url := public_url(cite.get("url")))
        }
        if len(candidates) == 1:
            field_sources[field], = candidates
    if field_sources:
        public["field_source_urls"] = field_sources
    return public


REGULATORY_EVENTS = {
    "adjudicated_merits", "court_judgment_on_penalty", "cease_and_desist_order",
    "civil_money_penalty_order", "cease_and_desist_termination", "records_disposition_case",
    "appellate_judgment_reversal_remand", "court_entered_consent_decree",
}
REGULATORY_CONTEXT_ONLY = {
    ("issuer_reported_court_approved_civil_settlement", "issuer_reported_historical_civil_settlement_wave42"),
    ("regulator_preliminary_coordination_report", "edpb_reported_openai_historical_controls_wave49"),
    ("agency_proposed_consent_public_comment", "official_regulatory_event"),
    ("court_reported_prior_party_dismissal", "official_regulatory_event"),
    ("criminal_guilty_plea_and_sentencing_report", "official_regulatory_event"),
}
REGULATORY_DISPLAY_FIELDS = (
    "issuer", "subject_legal_name", "case_id", "operative_section", "merits_status",
    "disposition_status_at_event", "conduct_from", "conduct_through", "context_period_literal",
    "decision_issued_on", "finality_reported_on", "regulatory_effective_on", "termination_on",
    "published_notice_on", "penalty_amount", "penalty_currency",
    "conduct_summary", "case_closed_on", "historical_incident_on", "records_affected", "record_digitization_year",
)


def regulatory_source_rows(root, checksums, entry, approved_scope):
    payload = authenticated_file(root, checksums, "raw-observations/regulatory_dispositions.jsonl")
    if digest(payload) != entry["jsonl_sha256"]:
        raise ValueError("Regulatory facts are outside the sealed raw table")
    records = [json.loads(line) for line in payload.splitlines()]
    if len(records) != count(entry["rows"]) or entry["targets"]:
        raise ValueError("Regulatory facts must be source observations only")
    counts = Counter()
    seen = set()
    public = {}
    for row in records:
        kid = row["ktid"]
        identity = row["observation_key"]
        fields, evidence = row["values"], row["field_evidence"]
        if (kid not in approved_scope or identity in seen or row["_target_tab"] is not None
                or set(fields) != set(evidence)):
            raise ValueError("Invalid regulatory source fact")
        counts[kid] += 1
        seen.add(identity)
        kind = fields.get("event_kind")
        method = row.get("_audit", {}).get("extraction_method")
        if (kind, method) in REGULATORY_CONTEXT_ONLY:
            # The raw archive retains historical context without an official docket.
            if kind == "criminal_guilty_plea_and_sentencing_report" and not (
                    re.fullmatch(r"https://www[.]epa[.]gov/archive/epapages/newsroom_archive/newsreleases/[a-f0-9]{32}[.]html",
                                 row.get("source_url", ""))
                    and fields.get("merits_status") == "guilty_plea_and_sentence_reported_by_epa"
                    and "case_id" not in fields):
                raise ValueError("Criminal outcome context differs from its official source")
            continue
        epa_amendment = (
            kind == "consent_order_amendment"
            and method == "official_epa_regulatory_disposition_v1"
            and fields.get("disposition_status_at_event") == "consent_order_amended"
            and "penalty_amount" not in fields
            and re.fullmatch(r"https://yosemite[.]epa[.]gov/oa/rhc/epaadmin[.]nsf/Filings/[0-9a-f]{32}/[%]24File/[^/?#]+[.]pdf",
                             row.get("source_url", ""), re.I)
        )
        if kind not in REGULATORY_EVENTS and not epa_amendment:
            raise ValueError("Invalid regulatory source fact")
        sources = {}
        output = {"event_kind": kind}
        for field in REGULATORY_DISPLAY_FIELDS:
            if field not in fields:
                continue
            value = display_value(fields[field])
            if value is None:
                raise ValueError("Missing or private regulatory display value")
            output[field] = value
            field_sources = []
            for ref in [evidence[field], *row.get("supporting_field_evidence", {}).get(field, ())]:
                url = public_url(ref["source_url"])
                if not url or not SHA.fullmatch(ref["source_sha256"]):
                    raise ValueError("Regulatory source field is missing its original")
                page = ref.get("physical_page")
                if page is not None:
                    if type(page) is not int or page <= 0 or "#" in url:
                        raise ValueError("Invalid PDF regulatory source location")
                    url += f"#page={page}"
                if url not in field_sources:
                    field_sources.append(url)
            sources[field] = field_sources
        if not {"issuer", "subject_legal_name", "case_id"} <= set(output):
            raise ValueError("Regulatory source lacks its subject and official docket")
        if fields["event_kind"] == "appellate_judgment_reversal_remand":
            extra = row["source_fields"]
            issue_day = extra["judgment_docket_issue_day"]
            ref = extra["docket_issue_evidence"]
            docket = public_url(ref["source_url"])
            docket_url = urlsplit(docket) if docket else None
            case_file = re.escape(fields["case_id"]) + r"\.html"
            matched = re.match(r"^([A-Za-z]{3} [0-9]{1,2} [0-9]{4}) Judgment Issued\.", ref["quote"])
            if (not docket_url or docket_url.hostname != "www.supremecourt.gov"
                    or not re.search(case_file, docket, re.I)
                    or ref.get("locator_type") != "html_xpath" or not ref.get("pointer")
                    or not SHA.fullmatch(ref["source_sha256"]) or not matched
                    or datetime.strptime(matched[1], "%b %d %Y").date().isoformat() != issue_day):
                raise ValueError("Appellate judgment issuance lacks its exact official docket entry")
            output["judgment_docket_issue_day"] = issue_day
            sources["judgment_docket_issue_day"] = [docket]
        output["sources"] = sources
        public.setdefault(kid, []).append(output)
    if any(counts[kid] != count(entry["by_ktid"][str(kid)]) for kid in approved_scope):
        raise ValueError("Regulatory source scope differs from the manifest")
    return public


ATLANTIC_REGISTRY_SCOPE = 1001190
ATLANTIC_REGISTRY_NUMBER = "0000509895"
ATLANTIC_FILING_KEY = f"atlantic-history:irs-schedule-r:2025-12-31:KRS:{ATLANTIC_REGISTRY_NUMBER}"
ATLANTIC_REGISTRY_KEY = f"atlantic-history:polish-krs:{ATLANTIC_REGISTRY_NUMBER}:deregistration"
ATLANTIC_FILING_URL = "https://apps.irs.gov/pub/epostcard/990/xml/2026/2026_TEOS_XML_10A.zip#202632869349302283_public.xml"
ATLANTIC_REGISTRY_SOURCE = (
    "https://api-krs.ms.gov.pl/api/krs/OdpisPelny/"
    f"{ATLANTIC_REGISTRY_NUMBER}?rejestr=P&format=json"
)
KRS_SEARCH = "https://www.gov.pl/web/sprawiedliwosc/wyszukiwarka-krs1"


def atlantic_history_panel(root, checksums, entry, approved_scope):
    if ATLANTIC_REGISTRY_SCOPE not in approved_scope:
        return {}
    payload = authenticated_file(root, checksums, "raw-observations/ownership_disclosures.jsonl")
    if digest(payload) != entry["jsonl_sha256"]:
        raise ValueError("Historical ownership sources differ from their sealed table")
    keys = (ATLANTIC_FILING_KEY, ATLANTIC_REGISTRY_KEY)
    matched = {}
    for line in payload.splitlines():
        row = json.loads(line)
        key = row["observation_key"]
        if row["ktid"] != ATLANTIC_REGISTRY_SCOPE or key not in keys:
            continue
        if key in matched or "_target_tab" not in row or row["_target_tab"] is not None:
            return {}
        matched[key] = row
    if set(matched) != set(keys):
        return {}

    filing, registry = (matched[key] for key in keys)
    origins = (
        (filing, ATLANTIC_FILING_URL, "sealed_original",
         "enrichment:1001190:481b5f7b92d9b6d0dee624c1",
         "de1dc00b87f4f54dca71613fc23db6c12971232c4baa285aed91d0517ee80dac"),
        (registry, ATLANTIC_REGISTRY_SOURCE, "sealed_corporate_projection",
         "enrichment:1001190:ece363fddb8bd1a570366a01",
         "3e5077c122b18f62b9a4ba696ee260478dd5a8730d11cbad9f0fa168b4a36926"),
    )
    for observation, url, basis, source_id, original_sha in origins:
        if (observation.get("source_url"), observation.get("hash_basis"),
                observation.get("source_id"), observation.get("source_sha256"),
                observation["values"].get("evidence_url")) != (url, basis, source_id, original_sha, url):
            return {}
    if registry.get("_audit", {}).get("extraction_method") != "polish_krs_corporate_lifecycle":
        return {}

    filing_values = filing["values"]
    registry_values = registry["values"]
    extra = registry.get("source_fields", {})
    prior_name = filing_values.get("owned_entity_name")
    if (not prior_name or extra.get("child_legal_name_prior_to_liquidation") != prior_name
            or registry_values.get("company_registry_id") != ATLANTIC_REGISTRY_NUMBER
            or filing_values.get("relation_type") != "direct_control"
            or filing_values.get("role") != "historical_reporting_parent"
            or extra.get("registry_status") != "deregistered"):
        return {}
    filing_fields = ("issuer_name", "owned_entity_name", "relation_type", "statement_fiscal_period_end")
    for key in filing_fields:
        ref = filing.get("field_evidence", {}).get(key, {})
        if ref.get("locator_type") != "xml_xpath" or not ref.get("pointer") or not ref.get("source_literal"):
            return {}

    dates = ("liquidation_opening_registered_on", "deregistration_recorded_on", "deregistration_final_on")
    registry_checks = [
        (registry.get("field_evidence", {}), "owned_entity_name", "child_legal_name_in_liquidation",
         registry_values.get("owned_entity_name")),
        (registry.get("field_evidence", {}), "company_registry_id", "child_krs_number", ATLANTIC_REGISTRY_NUMBER),
        *((registry.get("source_field_evidence", {}), key, key, extra.get(key))
          for key in (*dates, "registry_status", "child_legal_name_prior_to_liquidation")),
    ]
    for evidence, key, located, value in registry_checks:
        ref = evidence.get(key, {})
        upstream = ref.get("upstream_field_references", ())
        if (ref.get("locator_type") != "json_pointer" or ref.get("pointer") != f"/values/{located}"
                or not value or ref.get("source_literal") != value or not isinstance(upstream, list)
                or not any(
                    isinstance(proof, dict) and proof.get("source_url") == ATLANTIC_REGISTRY_SOURCE
                    and proof.get("source_id") == "official:krs:RejP:0000509895:extract-2026-11-04"
                    and proof.get("source_sha256") == "ff520a75c9eade7e1428805d5be87ddbec93e8ebb93e2d4a597eca8e7250144a"
                    for proof in upstream)):
            return {}

    period = filing_values.get("statement_fiscal_period_end")
    ordered = (period, *(extra[key] for key in dates))
    if not all(isinstance(item, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", item) for item in ordered):
        return {}
    try:
        days = [datetime.strptime(item, "%Y-%m-%d").date() for item in ordered]
    except ValueError:
        return {}
    if not all(first < later for first, later in zip(days, days[1:])):
        return {}
    issuer, reported, registered = (display_value(item) for item in (
        filing_values.get("issuer_name"), prior_name, registry_values.get("owned_entity_name")))
    if not issuer or not reported or not registered:
        return {}
    return {ATLANTIC_REGISTRY_SCOPE: {
        "filing": {"issuer": issuer, "entity": reported, "relation": "direct_control", "period_end": period,
                   "url": ATLANTIC_FILING_URL},
        "registry": {"entity": registered, "number": ATLANTIC_REGISTRY_NUMBER, "status": "deregistered",
                     "liquidation_registered": extra[dates[0]], "removal_recorded": extra[dates[1]],
                     "removal_effective": extra[dates[2]], "search_url": KRS_SEARCH},
    }}



GOVERNANCE_CATEGORIES = (
    "return_review", "conflict_governance", "written_whistleblower_policy",
    "written_document_retention_policy", "public_disclosure",
)


def governance_filings(root, checksums, entry, approved_scope):
    relative = "raw-observations/policy_findings.jsonl"
    content = authenticated_file(root, checksums, relative)
    if digest(content) != entry["jsonl_sha256"]:
        raise ValueError("Governance source rows differ from the raw manifest")
    grouped = {}
    for line in content.splitlines():
        row = json.loads(line)
        if row.get("_audit", {}).get("extraction_method") != "verified_irs_form_990_part_vi":
            continue
        kid = row["ktid"]
        values = row["values"]
        category = row["_audit"]["source_category"]
        url = urlsplit(row["source_url"])
        period = row["source_fields"]
        start, end = period["reporting_period_begin"], period["reporting_period_end"]
        if (kid != 1001190 or kid not in approved_scope or row["_target_tab"] is not None
                or row["source_id"] != "enrichment:1001190:481b5f7b92d9b6d0dee624c1"
                or row["source_sha256"] != "de1dc00b87f4f54dca71613fc23db6c12971232c4baa285aed91d0517ee80dac"
                or values["document_kind"] != "official_irs_form990_governance_disclosure"
                or values["disposition"] != "self_reported_governance_policy"
                or values["subject_name"] != "ATLANTIC COUNCIL OF THE UNITED STATES INC"
                or values["subject_name"] != values["issuer_name"]
                or period["legal_filer_name"] != values["subject_name"] or period["filer_ein"] != "520742294"
                or values["evidence_url"] != row["source_url"]
                or url.scheme != "https" or url.netloc != "apps.irs.gov" or url.query
                or not re.fullmatch(r"/pub/epostcard/990/xml/\d{4}/[A-Z0-9_]+\.zip", url.path)
                or not re.fullmatch(r"\d+_public\.xml", url.fragment)
                or category not in GOVERNANCE_CATEGORIES
                or datetime.strptime(start, "%Y-%m-%d") > datetime.strptime(end, "%Y-%m-%d")):
            raise ValueError("Invalid self-reported Form 990 governance disclosure")
        key = (kid, start, end, row["source_url"])
        if category in grouped.setdefault(key, set()):
            raise ValueError("Duplicate governance disclosure category")
        grouped[key].add(category)
    result = {}
    for (kid, start, end, url), categories in sorted(grouped.items()):
        result.setdefault(kid, []).append({
            "period_start": start, "period_end": end, "url": url,
            "categories": [key for key in GOVERNANCE_CATEGORIES if key in categories],
        })
    return result


def kharon_legal_entity_observations(root, checksums, entry, approved_scope):
    data = authenticated_file(root, checksums, "raw-observations/organization_profiles.jsonl")
    if digest(data) != entry["jsonl_sha256"]:
        raise ValueError("Organization evidence differs from the raw manifest")
    kid = 1055920
    lei = "254900UHM6K5676L4822"
    url = f"https://api.gleif.org/api/v1/lei-records/{lei}"
    sid = "enrichment:1055920:592f64e98b64380dfb683ae7"
    sha = "6e28bb702138990a90e74da44adeae8a62b06104847ecfa62d996e407ab249c7"
    specs = {
        "legal_entity_name": ("/data/attributes/entity/legalName/name", "1NTEGER, LLC"),
        "trading_or_operating_name": ("/data/attributes/entity/otherNames/0/name", "Kharon"),
        "legal_entity_creation_day": ("/data/attributes/entity/creationDate", "2016-01-05T00:00:00Z"),
        "registry_number": ("/data/attributes/entity/registeredAs", "5928862"),
        "lei": ("/data/id", lei),
    }
    observations = {}
    for line in data.splitlines():
        row = json.loads(line)
        if (row.get("_audit") or {}).get("extraction_method") != "official_gleif_legal_entity_creation":
            continue
        identity = (row.get("ktid"), row.get("source_id"), row.get("source_url"), row.get("source_sha256"),
                    row.get("observation_key"), row.get("hash_basis"), row.get("_target_tab"))
        expected = (kid, sid, url, sha, f"kharon-gleif-legal-entity:{lei}", "sealed_original", None)
        if (kid not in approved_scope or observations or identity != expected
                or row.get("values") != {"organization_name": "1NTEGER, LLC", "evidence_url": url}):
            raise ValueError("Unexpected legal entity observation for Kharon")
        fields, refs = row["source_fields"], row["source_field_evidence"]
        output = {"url": url}
        for field, (location, literal) in specs.items():
            ref = refs[field]
            reference = tuple(ref.get(key) for key in
                              ("source_id", "source_sha256", "source_url", "locator_type", "pointer", "source_literal"))
            value = literal[:10] if field == "legal_entity_creation_day" else literal
            if reference != (sid, sha, url, "json_pointer", location, literal) or fields.get(field) != value:
                raise ValueError("Kharon legal entity observation differs from its GLEIF original")
            output[field] = value
        observations[kid] = output
    return observations


def source_tables(root, checksums, approved_scope, coverage):
    sources = {}
    for name, entry in coverage.get("source_tables", {}).items():
        if not SAFE_NAME.fullmatch(name):
            raise ValueError("Invalid source table name")
        if type(entry) is int:
            sources[name] = {"rows": count(entry)}
        elif isinstance(entry, dict) and "rows" in entry:
            sources[name] = {"rows": count(entry["rows"])}
            if "admitted_evidence" in entry:
                sources[name]["admitted"] = count(entry["admitted_evidence"])

    raw = "raw-observations/manifest.json"
    if raw not in checksums:
        if (root / raw).exists() or "raw_observations_sha256" in coverage:
            raise ValueError("Raw observation manifest is not bound to the verified delivery")
        return sources
    raw_manifest = authenticated_file(root, checksums, raw)
    if coverage.get("raw_observations_sha256", digest(raw_manifest)) != digest(raw_manifest):
        raise ValueError("Coverage references a different raw observation manifest")
    manifest = json.loads(raw_manifest)
    if manifest.get("status") != "verified" or scope(manifest.get("institutions"), True) != approved_scope:
        raise ValueError("Raw observation manifest has a different verified scope")
    for name, entry in manifest["tables"].items():
        columns = entry["columns"]
        n_rows = count(entry["rows"])
        targets = entry["targets"]
        by_ktid = entry["by_ktid"]
        scope_keys = {str(k) for k in approved_scope}
        if (not SAFE_NAME.fullmatch(name) or not isinstance(columns, list)
                or not all(isinstance(field, str) and SAFE_NAME.fullmatch(field) for field in columns)
                or not isinstance(targets, dict) or not set(targets) <= set(FILES)
                or not set(by_ktid) <= scope_keys or sum(count(n) for n in by_ktid.values()) != n_rows):
            raise ValueError("Invalid raw observation aggregate")
        sources[name] = {
            "rows": n_rows, "tabs": sorted(set(targets).union(RAW_TABLE_REFERENCE_TABS.get(name, ()))),
            "by_ktid": by_ktid,
            "columns": [column for column in columns if column not in RAW_INTERNAL_COLUMNS],
        }
        if name == "regulatory_dispositions":
            sources[name]["facts"] = regulatory_source_rows(root, checksums, entry, approved_scope)
        if name == "organization_profiles":
            identities = kharon_legal_entity_observations(root, checksums, entry, approved_scope)
            if identities:
                sources[name]["legal_entity_observations"] = identities
        if name == "policy_findings":
            filings = governance_filings(root, checksums, entry, approved_scope)
            if filings:
                sources[name]["governance_filings"] = filings
        if name == "ownership_disclosures":
            historical = atlantic_history_panel(root, checksums, entry, approved_scope)
            if historical:
                sources[name]["historical_affiliations"] = historical
    return sources


def profile_source_links(receipts):
    links = {}
    for receipt in receipts:
        if receipt["tab"] != "T01":
            continue
        field = receipt["field"]
        if field in T01_REGISTRY_FIELDS:
            raw_table = "statutory_entity_certifications"
        elif field == "kt_establish_time" and receipt.get("round") == "issuer_founding_first_fill":
            raw_table = "organization_profiles"
        else:
            continue
        by_field = links.setdefault(receipt["ktid"], {})
        value_links = by_field.setdefault((field, receipt["value"]), [])
        for ref in receipt["evidence"]:
            if ref.get("raw_table") == raw_table:
                url = public_url(ref.get("url"))
                if url and url not in value_links:
                    value_links.append(url)
    return links


def officer_status_links(root, checksums, receipts):
    approved = {}
    for receipt in receipts:
        if (receipt["tab"], receipt["field"], receipt.get("round")) != (
                "T07", "staff_status", "verified_issuer_officer_disclosure"):
            continue
        evidence, = receipt["evidence"]
        approved[evidence["observation_key"]] = (receipt["ktid"], receipt["value"], evidence)
    snapshots = {}
    if not approved:
        return snapshots
    raw_path = "raw-observations/public_professional_roles.jsonl"
    for line in authenticated_file(root, checksums, raw_path).splitlines():
        row = json.loads(line)
        expected = approved.pop(row["observation_key"], None)
        if expected is None:
            continue
        ktid, role, evidence = expected
        if (ktid, role, evidence["source_id"], evidence["source_sha256"]) != (
                row["ktid"], row["values"].get("role_status"), row["source_id"], row["source_sha256"]):
            raise ValueError("Public career status differs from its raw field evidence")
        day = row["values"].get("effective_day") if role == "former" else row["source_fields"].get("observed_day")
        origin = public_url(row["source_url"])
        if (role not in {"current", "former"} or not origin or not isinstance(day, str)
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)):
            raise ValueError("Public career status has an unverified date or source")
        snapshots[ktid, row["source_id"]] = {"status": role, "day": day, "url": origin}
    if approved:
        raise ValueError("An officer status receipt has no approved original observation")
    return snapshots


def statutory_control_links(root, checksums, receipts):
    manifest_path = "raw-observations/manifest.json"
    if manifest_path not in checksums:
        return {}
    table = "ownership_disclosures"
    manifest = json.loads(authenticated_file(root, checksums, manifest_path))
    entry = manifest["tables"].get(table)
    if entry is None:
        return {}
    payload = authenticated_file(root, checksums, f"raw-observations/{table}.jsonl")
    if digest(payload) != entry["jsonl_sha256"]:
        raise ValueError("Statutory control source differs from sealed ownership disclosures")
    qualified = {}
    for line in payload.splitlines():
        observation = json.loads(line)
        if observation.get("source_fields", {}).get("statutory_relation_kind") != "administrative_subordination":
            continue
        if observation["values"].get("relation_type") == "explicit_control":
            key = (observation["ktid"], observation["observation_key"])
            if key in qualified:
                raise ValueError("Statutory control observation is ambiguous")
            qualified[key] = observation

    links = {}
    for receipt in receipts:
        if receipt["tab"] != "T12" or receipt["field"] != "control_basis" or receipt["value"] != "explicit_control":
            continue
        kid = receipt["ktid"]
        for ref in receipt["evidence"]:
            if (ref.get("proof") != "typed_raw_observation" or ref.get("raw_table") != table
                    or ref.get("raw_column") != "relation_type"):
                continue
            observation = qualified.get((kid, ref.get("observation_key")))
            if observation is None:
                continue
            relation = observation["field_evidence"]["relation_type"]
            qualifier = observation.get("source_field_evidence", {}).get("statutory_relation_kind", {})
            source = (ref.get("source_id"), ref.get("source_sha256"), ref.get("url"))
            if not source[0] or not SHA.fullmatch(source[1] or "") or not public_url(source[2]):
                continue
            if (source != (relation.get("source_id"), relation.get("source_sha256"), relation.get("source_url"))
                    or source != (qualifier.get("source_id"), qualifier.get("source_sha256"), qualifier.get("source_url"))
                    or ref.get("pointer") != relation.get("pointer") or not relation.get("pointer")
                    or not qualifier.get("pointer")):
                continue
            name = observation["values"]["owned_entity_name"]
            key = (kid, name, source[0], relation["pointer"])
            links[key] = {"kind": "administrative_subordination", "url": source[2]}
    return links


def statutory_control_for_row(row, public, links):
    if row["tab"] != "T12" or public.get("control_basis") != "explicit_control":
        return None
    linked_url = public.get("field_source_urls", {}).get("control_basis")
    matches = [links[key] for cite in row["citations"]
               if (key := (row["ktid"], public["entity_name"], cite.get("source_id"),
                           cite.get("field_locations", {}).get("control_basis"))) in links
               and links[key]["url"] == public_url(cite.get("url")) == linked_url]
    if not matches:
        return None
    if any(match != matches[0] for match in matches[1:]):
        raise ValueError("Statutory control requires one linked controlling source")
    return matches[0]




T11_NAME_FIELDS = ("funder_name", "funder_name_zh", "funder_name_en")
T11_EVIDENCE_FIELDS = {
    *T11_NAME_FIELDS, "funder_amount", "assistance_purpose", "award_program", "award_year", "funding_time",
}
T11_EMPTY_IDENTITY = {"", "-", "--", "未知", "暂无数据", "未披露", "unknown", "n/a"}


def funding_receipt_key(record):
    return record[0], record[1], tuple(record[2])


def funding_record_key(row):
    if (stable := row.get("rsi_record_identity")) is not None:
        return funding_receipt_key(stable)
    fields = row["fields"]
    # Match the T11 legacy identity used by the archive publisher.
    titles = (str(fields.get(field) or "").casefold().strip()
              for field in ("funder_name_en", "funder_name_zh", "funder_name"))
    title = next((name for name in titles if name not in T11_EMPTY_IDENTITY), "")
    period = str(fields.get("funding_time") or "").casefold().strip()
    return row["ktid"], "T11", (title, period if period not in T11_EMPTY_IDENTITY else "")


def funding_source_receipts(receipts):
    index = {}
    for receipt in receipts:
        if receipt["tab"] == "T11" and receipt["field"] in T11_EVIDENCE_FIELDS:
            index.setdefault(funding_receipt_key(receipt["record"]), []).append(receipt)
    return index


def funding_field_sources(row, public, receipts):
    if row["tab"] != "T11":
        return {}
    links = {}
    matches = receipts.get(funding_record_key(row), ())
    fields = Counter(ref["field"] for ref in matches)
    name_origin = next((field for field in T11_NAME_FIELDS
                        if display_value(row["fields"].get(field)) == public.get("funder_name")), None)
    for receipt in matches:
        field = receipt["field"]
        if field in T11_NAME_FIELDS and field != name_origin:
            continue
        displayed_field = "funder_name" if field == name_origin else field
        if (fields[field] != 1 or (receipt["ktid"], receipt["tab"]) != (row["ktid"], row["tab"])
                or displayed_field not in public or receipt["value"] != public[displayed_field]
                or receipt["value"] != row["fields"].get(field)):
            continue
        originals = set()
        for ref in receipt["evidence"]:
            source_id, url, quote = ref.get("source_id"), public_url(ref.get("url")), ref.get("quote")
            pointer = ref.get("pointer")
            if not source_id or not url or not quote or not any(
                cite.get("source_id") == source_id and public_url(cite.get("url")) == url
                and cite.get("quote") == quote
                and (not pointer or (cite.get("field_locations") or {}).get(field) == pointer)
                for cite in row["citations"]
            ):
                break
            originals.add((source_id, url))
        else:
            if len(originals) == 1:
                (_, links[displayed_field]), = originals
    return links




T14_PROJECT_METHOD = "verified_public_project_announcements_wave40"
T14_PROJECT_COLUMNS = {
    "party_a": "party_a_name", "party_b": "party_b_name",
    "cooperation_status": "relationship_status", "source_url": "evidence_url",
}


def partnership_record_key(row):
    if (record := row.get("rsi_record_identity")) is not None:
        return funding_receipt_key(record)
    fields = row["fields"]
    def identity_value(value):
        return " ".join(str(value or "").split()).casefold()

    period = next((identity_value(fields.get(field))
                   for field in ("time_period", "start_date", "source_url")
                   if identity_value(fields.get(field)) not in T11_EMPTY_IDENTITY), "")
    return row["ktid"], "T14", (identity_value(fields.get("party_a")), identity_value(fields.get("party_b")), period)


def partnership_announcements(root, checksums, receipts):
    """Bind public metadata to the accepted record identified by its typed field receipts."""
    observations = {}
    for receipt in receipts:
        if receipt["tab"] != "T14" or receipt["field"] not in T14_PROJECT_COLUMNS:
            continue
        for ref in receipt["evidence"]:
            observation_key = ref.get("observation_key")
            if (ref.get("proof") == "typed_raw_observation" and ref.get("raw_table") == "collaborations"
                    and isinstance(observation_key, str) and observation_key.startswith("public-project-announcement:")):
                observations.setdefault((receipt["ktid"], observation_key), []).append((receipt, ref))
    if not observations:
        return {}
    raw_path = "raw-observations/collaborations.jsonl"
    raw_manifest = json.loads(authenticated_file(root, checksums, "raw-observations/manifest.json"))
    payload = authenticated_file(root, checksums, raw_path)
    if raw_manifest["tables"]["collaborations"]["jsonl_sha256"] != digest(payload):
        raise ValueError("Project observations differ from the verified source table")

    results = {}
    for line in payload.splitlines():
        raw = json.loads(line)
        references = observations.pop((raw["ktid"], raw["observation_key"]), None)
        if references is None:
            continue
        if raw.get("_target_tab") != "T14" or raw["_audit"].get("extraction_method") != T14_PROJECT_METHOD:
            raise ValueError("Project metadata requires a verified announcement observation")
        source = (raw["source_id"], raw["source_sha256"], raw["source_url"])
        url = public_url(source[2])
        if not url or url != source[2] or not SHA.fullmatch(source[1]):
            raise ValueError("Project metadata has no public original")
        values = {}
        bound_refs = {}
        keys = set()
        for receipt, ref in references:
            field = receipt["field"]
            column = T14_PROJECT_COLUMNS[field]
            field_proof = raw["field_evidence"][column]
            if (field in values or receipt["value"] != raw["values"][column]
                    or ref["raw_column"] != column
                    or (ref["source_id"], ref["source_sha256"], ref["url"]) != source
                    or ref["pointer"] != field_proof.get("pointer") or ref["quote"] != field_proof.get("quote")):
                raise ValueError("Project observation did not reproduce the accepted field")
            values[field] = receipt["value"]
            bound_refs[field] = ref
            keys.add(funding_receipt_key(receipt["record"]))
        if len(keys) != 1 or set(values) != set(T14_PROJECT_COLUMNS):
            raise ValueError("Project metadata has no single accepted partnership identity")
        key, = keys
        if key != partnership_record_key({"ktid": raw["ktid"], "fields": values}) or key in results:
            raise ValueError("Project metadata is ambiguous for the accepted partnership")

        extra = raw["source_fields"]
        if extra.get("date_semantics") != "announcement_publication":
            raise ValueError("Project announcement date has an unsupported meaning")
        meta, links = {}, {}
        for column, public_field in (("project_name", "project_name"), ("announced_day", "project_announced_day")):
            value = extra.get(column)
            if value is None and column == "project_name":
                continue
            proof = extra["field_evidence"][column]
            pointer = proof.get("pointer")
            if (not isinstance(value, str) or value != display_value(value)
                    or (proof.get("source_id"), proof.get("source_sha256"), proof.get("source_url")) != source
                    or not isinstance(pointer, str) or not pointer
                    or not any(
                        cite["source_id"] == source[0] and cite["url"] == url
                        and cite["locator"] == pointer and cite["quote"] == proof.get("quote")
                        for cite in raw["_citations"]
                    )):
                raise ValueError("Project metadata is missing its verified original locator")
            if column == "announced_day":
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    raise ValueError("Invalid project announcement date")
                datetime.strptime(value, "%Y-%m-%d")
            page = re.search(r"#page=([1-9]\d*);", pointer) if proof["locator_type"] == "pdf_line_range" else None
            meta[public_field] = value
            links[public_field] = f"{url}#page={page[1]}" if page else url
        results[key] = (values, bound_refs, meta, links)
    if observations:
        raise ValueError("An accepted project announcement is missing its raw observation")
    return results


def add_partnership_announcement(row, projection, announcements):
    key = partnership_record_key(row)
    match = announcements.pop(key, None)
    if match is None:
        return
    values, refs, metadata, links = match
    if any(row["fields"].get(field) != value for field, value in values.items()) or any(
        not any(
            cite.get("source_id") == ref["source_id"] and cite.get("url") == ref["url"]
            and cite.get("quote") == ref["quote"]
            and cite.get("field_locations", {}).get(field) == ref["pointer"]
            for cite in row["citations"]
        ) for field, ref in refs.items()
    ):
        raise ValueError("Project metadata disagrees with the accepted partnership row")
    projection.update(metadata)
    projection.setdefault("field_source_urls", {}).update(links)


def original_column_identity(row):
    if row["tab"] == "T11":
        return funding_record_key(row)
    if stable := row.get("rsi_record_identity"):
        return funding_receipt_key(stable)
    name = str(row["fields"].get("fund_name") or "").casefold().strip()
    return (row["ktid"], row["tab"], (name,))


def original_field_updates(root, sums, scope, delivery, updates):
    """Project batch fields by exact posting or archive identity with per-field links."""
    from archive_customer_tables import original_channels, original_source_index

    originals = original_source_index(root, sums, authenticated_file, updates)
    existing = {}
    additions = []
    allowed_fields = {
        "T08": {"application_deadline"},
        "T11": {"funding_time"},
        "T13": {"investment_preference"},
    }
    new_funding_fields = {"funder_name_en", "funder_amount", "assistance_purpose"}
    for item in updates:
        tab, kid, fields = item["tab"], item["kt_id"], item["values"]
        if tab not in allowed_fields or type(kid) is not int or kid not in scope:
            raise ValueError("Original column update is outside the approved archive scope")
        channels = original_channels(originals, item)
        if tab == "T08":
            match = item["match"]
            if set(match) != {"job_position", "source_url"}:
                raise ValueError("Recruitment update requires exact title and posting URL")
            matching = [row for row in delivery if row["tab"] == tab and row["ktid"] == kid
                        and all(row["fields"].get(key) == value for key, value in match.items())]
        else:
            identity = item["target_record"]
            matching = [row for row in delivery if row["tab"] == tab and row["ktid"] == kid
                        and original_column_identity(row) == funding_receipt_key(identity)] if identity else []
        adding = tab == "T11" and item["target_record"] is None
        source_url = public_url(fields.get("source_url")) if adding else None
        fields_to_publish = new_funding_fields if adding else allowed_fields[tab]
        expected_keys = fields_to_publish | ({"source_url"} if adding else set())
        if set(fields) != expected_keys or set(item["source_fields"]) != fields_to_publish:
            raise ValueError("Unexpected fields in original column update")
        links = {}
        for field, evidence in item["source_fields"].items():
            urls = []
            for ref in evidence:
                url = public_url(ref.get("source_url", ref.get("url")))
                sha = ref.get("sha256", ref.get("source_sha256"))
                locator = ref.get("xpath", ref.get("pointer"))
                if not url or not sha or not re.fullmatch(r"[a-f0-9]{64}", sha) or not locator:
                    raise ValueError("Original column update lacks locatable source evidence")
                urls.append(url)
            if not urls or not display_value(fields[field]):
                raise ValueError("Original column update lacks a value or evidence")
            links[field] = urls[0]
        if tab == "T08":
            from datetime import date
            day = fields["application_deadline"]
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError("Application deadline must be a calendar day")
        if adding:
            if (not source_url or any(source_url != url for url in links.values()) or
                    any(row["ktid"] == kid and row["tab"] == tab and
                        row["fields"].get("source_url") == source_url for row in delivery) or
                    any(row["kt_id"] == kid and row["source_url"] == source_url for row in additions)):
                raise ValueError("New grant needs a distinct, exact institutional source")
            addition = publication_row({"tab": tab, "ktid": kid, "fields": fields,
                                        "citations": [{"url": source_url}]})
            addition["field_source_urls"] = {**links, "funder_name": links["funder_name_en"]}
            addition["source_channel"] = "、".join(channels)
            additions.append(addition)
        else:
            if len(matching) != 1 or id(matching[0]) in existing:
                raise ValueError(f"Original column update must match one distinct {tab} record")
            existing[id(matching[0])] = (fields, links, channels)
    return existing, additions


def merge_federal_subgrants(archived, observations, expected_sha256):
    """Preserve earlier reports and enrich matching identities from native replay."""
    if observations is None and expected_sha256 is None:
        return archived
    if observations is None or not expected_sha256 or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("Federal subgrant observations require their replay digest")
    raw = observations.read_bytes()
    if digest(raw) != expected_sha256:
        raise ValueError("Federal subgrant replay differs from its digest")
    previous = {row["source_report_key"]: row for row in (archived or {}).get("rows", ())}
    existing = set()
    for line in raw.splitlines():
        row = json.loads(line)
        key = row["source_report_key"]
        if key in existing:
            raise ValueError("Federal subgrant replay repeats a report key")
        existing.add(key)
        if key in previous:
            before = previous[key]
            if any(row[field] != before[field] for field in
                   ("ktid", "opaque_subaward_key", "source_report_fingerprint", "prime_public_url")):
                raise ValueError("Federal subgrant report identity changed")
        previous[key] = row
    groups = Counter((row["ktid"], row["opaque_subaward_key"]) for row in previous.values())
    return {"rows": [{**row, "reports_for_same_subaward": groups[row["ktid"], row["opaque_subaward_key"]]}
                     for row in previous.values()]}


def federal_subgrant_description_index(group, approved_scope):
    if group is None:
        return {}
    if group["schema"] != "zgclab.t18-civilian-subgrant-descriptions.v1":
        raise ValueError("Unexpected Treasury subgrant description evidence")
    output = {}
    for item in group["rows"]:
        kid, key = item["kt_id"], item["source_report_key"]
        evidence = item["field_evidence"]
        original = evidence["source_literal"]
        value = item["description"]
        if (type(kid) is not int or kid not in approved_scope or item["tab"] != "T18" or key in output
                or any(not re.fullmatch(r"[0-9a-f]{64}", item[f])
                       for f in ("source_report_key", "source_report_fingerprint", "original_snapshot_sha256"))
                or not re.fullmatch(r"[0-9a-f]{64}", evidence["source_sha256"])
                or evidence["source_url"] != "https://api.usaspending.gov/api/v2/search/spending_by_award/"
                or not re.fullmatch(r"/results/\d+/Sub-Award Description", evidence["pointer"])
                or not re.fullmatch(rf"{kid}-page-\d+\.json", evidence["receipt_file"])
                or item["awarding_agency"] not in {"Department of Education", "Department of Housing and Urban Development"}
                or not isinstance(original, str) or value != " ".join(original.split())
                or display_value(value) != value or not 26 <= len(value) <= 1200
                or len(re.findall(r"\b[A-Za-z]{3,}\b", value)) < 4):
            raise ValueError("Treasury subgrant description lacks exact scoped original evidence")
        output[key] = item
    return output


def federal_subgrant_rows(group, approved_scope, *, transactions=False, descriptions=None):
    """Map first-tier reports without interpreting reported amounts as payments."""
    from datetime import date

    projected = {}
    fields = {
        "recipient_legal_name", "recipient_uei", "pass_through_organization",
        "prime_awarding_agency", "subaward_action_day", "subaward_reported_amount_usd",
        "award_basis", "prime_award_id",
    }
    counts = Counter()
    description_index = federal_subgrant_description_index(descriptions, approved_scope)
    described = set()
    for record in group.get("rows", ()):
        kid, data = record["ktid"], record["values"]
        evidence = record["field_evidence"]
        source = public_url(record["prime_public_url"])
        group_key = record["opaque_subaward_key"]
        report_key = record["source_report_key"]
        reports = record["reports_for_same_subaward"]
        group_id = (kid, group_key)
        expected = fields | ({"subaward_public_id"} & data.keys())
        if (type(kid) is not int or kid not in approved_scope or set(data) != expected
                or set(evidence) != expected
                or record["source_url"] != "https://api.usaspending.gov/api/v2/search/spending_by_award/"
                or record["observation_kind"] != "treasury_reported_first_tier_sub_grant"
                or not re.fullmatch(r"https://www\.usaspending\.gov/award/ASST_[A-Z]+_[A-Za-z0-9_.-]+_\d{3,4}", source or "")
                or any(not re.fullmatch(r"[0-9a-f]{64}", record[key])
                       for key in ("source_sha256", "source_report_key", "source_report_fingerprint", "opaque_subaward_key"))
                or report_key != digest(json.dumps(
                    [kid, group_key, record["source_report_fingerprint"]], separators=(",", ":")
                ).encode())
                or type(reports) is not int or reports < 1 or report_key in projected):
            raise ValueError("Federal subgrant report identity or archived source is invalid")
        locations = {
            key: (item.get("locator", item.get("pointer", "")), item.get("literal", item.get("quote")))
            for key, item in evidence.items()
        }
        if (not all(isinstance(quote, str) and quote and re.fullmatch(r"/results/\d+/[^/]+", pointer)
                    for pointer, quote in locations.values()) or
                len({pointer.split("/")[2] for pointer, _ in locations.values()}) != 1):
            raise ValueError("Federal subgrant fields must bind one reported row")
        subaward = data.get("subaward_public_id")
        if subaward and (not re.fullmatch(r"(?:[A-Z]{1,6}-?)?[0-9]{2,24}(?:-[0-9]{2,16}){0,2}", subaward)
                         or locations["subaward_public_id"][1] != subaward
                         or locations["subaward_public_id"][0].rsplit("/", 1)[-1] != "Sub-Award ID"):
            raise ValueError("Federal subaward identifier differs from its original")
        day, amount = data["subaward_action_day"], data["subaward_reported_amount_usd"]
        funder = display_value(data["pass_through_organization"])
        agency = display_value(data["prime_awarding_agency"])
        award = display_value(data["prime_award_id"])
        if (not funder or not agency or not award or date.fromisoformat(day).isoformat() != day
                or not re.fullmatch(r"-?(?:0|[1-9]\d*)\.\d{2}", amount)
                or data["award_basis"] != "source_reported_first_tier_sub_grant_snapshot"):
            raise ValueError("Federal subgrant requires a reported amount, date and parties")
        counts[group_id] += 1
        fields_with_links = ("funder_name", "funder_amount", "funding_time",
                             "prime_award_id", "prime_awarding_agency")
        if subaward:
            fields_with_links += ("subaward_public_id",)
        description = description_index.get(report_key)
        if description and (
            description["kt_id"] != kid or description["prime_public_url"] != source
            or description["awarding_agency"] != agency
            or description["source_report_fingerprint"] != record["source_report_fingerprint"]
            or description["original_snapshot_sha256"] != record["source_sha256"]
            or description["reported_amount"] != amount or description["reported_action_day"] != day
            or description["reported_amount_basis"] != data["award_basis"]
        ):
            raise ValueError("Treasury project description does not match the identical published report")
        if transactions:
            from archive_public_source_additions import subgrant_transaction
            row = subgrant_transaction(kid, source, funder, agency, award, day, amount, subaward, reports)
        else:
            row = {
                **({"subaward_public_id": subaward} if subaward else {}),
                "kt_id": kid, "funder_name": funder, "institution_nature": "联邦转拨资助披露",
                "funding_time": day, "funder_amount": f"USD {amount}",
                "prime_award_id": award, "prime_awarding_agency": agency,
                "other_summary": (f"同一转拨编号有 {reports} 条不同申报，金额分别列示。" if reports > 1 else ""),
                "source_url": source, "source_urls": [source],
                "field_source_urls": dict.fromkeys(fields_with_links, source),
            }
        if description:
            row["funding_subaward_description"] = description["description"]
            row["field_source_urls"]["funding_subaward_description"] = source
            described.add(report_key)
        projected[report_key] = group_id, reports, row
    if any(counts[group_id] != total for group_id, total, _ in projected.values()):
        raise ValueError("Federal subgrant report group counts are inconsistent")
    if described != description_index.keys():
        raise ValueError("Treasury project descriptions did not resolve to existing accepted reports")
    return [row for _, _, row in projected.values()]


def read_delivery(root, preview, updates=(), subgrants=None, host_schedules=None, unit_directories=None,
                  professional_bios=None, *, subgrant_descriptions=None):
    from archive_host_calendar import host_calendar
    from archive_public_source_additions import professional_bio_updates, unit_directory_updates
    delivery_bytes = (root / "delivery.json").read_bytes()
    manifest = json.loads(delivery_bytes)
    sums = manifest["files"]
    delivery = json.loads(authenticated_file(root, sums, "accepted.json"))
    coverage = json.loads(authenticated_file(root, sums, "coverage.json"))
    receipts = json.loads(authenticated_file(root, sums, "field-evidence.json"))
    approved_scope = scope(coverage["institutions"], preview)
    if (manifest.get("status", "verified" if preview else None) != "verified"
            or coverage["status"] != "verified" or coverage.get("failures") or
            count(manifest["rows"]) != len(delivery) or scope(manifest["institutions"], preview) != approved_scope
            or count(manifest["field_receipts"]) != len(receipts)):
        raise ValueError("Delivery is unverified or inconsistent")
    for tab in FILES:
        authenticated_file(root, sums, f"tables/{tab}.csv")
    cells = coverage["after"]["cells"]
    all_cells = {f"{ktid}/{tab}" for ktid in approved_scope for tab in FILES}
    if set(cells) != all_cells:
        raise ValueError("Coverage does not match delivery scope")

    counts = Counter()
    published = {tab: [] for tab in FILES}
    profile_links = profile_source_links(receipts)
    officer_links = officer_status_links(root, sums, receipts)
    control_links = statutory_control_links(root, sums, receipts)
    funders = funding_source_receipts(receipts)
    announcements = partnership_announcements(root, sums, receipts)
    overlay, new_funders = original_field_updates(root, sums, approved_scope, delivery, updates)
    calendar = host_calendar(delivery, host_schedules, digest(delivery_bytes))
    unit_fields = unit_directory_updates(delivery, unit_directories, digest(delivery_bytes))
    bio_fields = professional_bio_updates(delivery, professional_bios)
    for row in delivery:
        kid, tab = row["ktid"], row["tab"]
        key = f"{kid}/{tab}"
        if (type(kid) is not int or key not in all_cells or not isinstance(row["fields"], dict)
                or not isinstance(row["citations"], list)
                or row["fields"].get("kt_id", kid) not in (kid, str(kid))):
            raise ValueError("Archive row is outside the verified delivery")
        counts[key] += 1
        projection = publication_row(row)
        if projection is not None:
            if tab == "T14" and announcements:
                add_partnership_announcement(row, projection, announcements)
            funding_links = funding_field_sources(row, projection, funders)
            if funding_links:
                projection.setdefault("field_source_urls", {}).update(funding_links)
            control = statutory_control_for_row(row, projection, control_links)
            if control:
                projection["statutory_control_evidence"] = control
            if tab == "T01" and kid in profile_links:
                links = list(dict.fromkeys(
                    link for field in T01_REGISTRY_FIELDS
                    for link in profile_links[kid].get((field, projection.get(field)), ())
                ))
                if links:
                    projection["registry_source_urls"] = links
                founding = profile_links[kid].get(("kt_establish_time", projection.get("kt_establish_time")), ())
                if founding:
                    projection["founding_source_url"] = founding[0]
            if tab == "T07":
                matching = [officer_links[kid, ref["source_id"]] for ref in row["citations"]
                            if (kid, ref["source_id"]) in officer_links]
                if len(matching) > 1:
                    raise ValueError("A public role has more than one accepted status proof")
                if matching:
                    projection["staff_status_evidence"] = matching[0]
            if change := overlay.pop(id(row), None):
                values, links, channels = change
                for field, value in values.items():
                    if projection.get(field) and projection[field] != value:
                        raise ValueError("Original column update would replace a different published value")
                    projection[field] = display_value(value)
                projection.setdefault("field_source_urls", {}).update(links)
                projection["source_channel"] = "、".join(channels)
            if source_patch := calendar.pop(id(row), None) or unit_fields.pop(id(row), None) or bio_fields.pop(id(row), None):
                values, links = source_patch
                projection.update(values)
                projection.setdefault("field_source_urls", {}).update(links)
            published[tab].append(projection)
    if announcements:
        raise ValueError("A project announcement has no matching published record")
    for key, cell in cells.items():
        if count(cell["rows"]) != counts[key]:
            raise ValueError("Coverage and accepted rows do not agree")
    if overlay or calendar or unit_fields or bio_fields:
        raise ValueError("A supplemental field update has no published record")
    new_funders.extend(federal_subgrant_rows(subgrants or {}, approved_scope, descriptions=subgrant_descriptions))
    for row in new_funders:
        cell = cells[f"{row['kt_id']}/T11"]
        cell["supplemental_rows"] = cell.get("supplemental_rows", 0) + 1
    published["T11"].extend(new_funders)
    sources = source_tables(root, sums, approved_scope, coverage)
    return approved_scope, cells, published, sources


ENTRY = re.compile(r"^\s*\{\s*kt_id:\s*(\d+),")
SUMMARY = "window.ZGCLAB_ARCHIVE_VERIFIED = "


def populated_business_field(value):
    if isinstance(value, str):
        return value.strip().casefold() not in T11_EMPTY_IDENTITY | {"—", "–", "未公开", "not disclosed"}
    if isinstance(value, list):
        return any(populated_business_field(item) for item in value)
    return type(value) in {int, float}


def literal(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def rsi_index(index, summary):
    roster = "window.ZGCLAB_INSTITUTIONS = "
    if index.count(roster) != 1:
        raise ValueError("Archive publication requires one institution index")
    fields = ("status", "verified", "missing", "partial")
    institutions = {
        ktid: {tab: {name: cell[name] for name in fields} for tab, cell in cells.items()}
        for ktid, cells in summary["institutions"].items()
    }
    source_tables = {
        name: {**{key: table[key] for key in ("rows", "admitted", "tabs") if key in table},
               "typed": "by_ktid" in table}
        for name, table in summary["source_tables"].items()
    }
    projection = {
        "institutions": institutions, "source_tables": source_tables,
        **{name: summary[name] for name in ("rsi_progress", "source_field_lineage", "source_extensions", "original_three_mappings", "field_coverage",
                                        "live_onboarding", "research_seed_progress", "agenda_seed_progress", "uk_contract_pipeline_progress",
                                        "roster_delivery_coverage") if name in summary},
    }
    return (index.replace(roster, "window.ZGCLAB_RSI_INSTITUTIONS = ", 1)
            + "window.ZGCLAB_RSI_VERIFIED = " + literal(projection) + ";\n")


def baseline_rows(path, tab):
    text = path.read_text(encoding="utf-8")
    pattern = rf"^window\.ZGCLAB_INST_{tab}\s*=\s*(\[.*?\]);\s*\Z"
    match = re.search(pattern, text, re.M | re.S)
    if not match:
        raise ValueError(f"Invalid baseline tab: {tab}")
    rows = json.loads(match.group(1))
    if not isinstance(rows, list) or any(type(row.get("kt_id")) is not int or row["kt_id"] not in APPROVED_IDS for row in rows):
        raise ValueError(f"Baseline tab contains institution outside approved scope: {tab}")
    return rows


CHECKLIST_STATUS = {
    "admitted_source_present", "verified_visual_source_present", "awaiting_capture",
    "awaiting_alternative_source", "awaiting_source_discovery", "awaiting_visual_review", "capture_unusable",
    "discovery_context_only", "not_applicable",
}


def collection_checklist(root, approved_scope):
    delivery = json.loads((root / "delivery.json").read_bytes())
    name = "collection-matrix.json"
    if name not in delivery["files"]:
        return {}
    matrix = json.loads(authenticated_file(root, delivery["files"], name))
    summary = matrix["summary"]
    if (scope(summary["institutions"], True) != approved_scope or summary["cells"] != len(matrix["rows"])
            or summary["source_coverage_sha256"] != delivery["files"]["coverage.json"]):
        raise ValueError("Collection checklist differs from the approved roster or coverage")
    grouped = {}
    for row in matrix["rows"]:
        ktid = row["ktid"]
        family = row["source_family"]
        if (ktid not in approved_scope or not SAFE_NAME.fullmatch(family) or row["status"] not in CHECKLIST_STATUS
                or not row["covered_tabs"] or not set(row["covered_tabs"]) <= set(FILES)):
            raise ValueError("Invalid public checklist row")
        entries = grouped.setdefault(ktid,{})
        if family in entries:
            raise ValueError("Duplicated collection checklist family")
        links = list(dict.fromkeys(url for doc in row["documents"]
            if (doc["evidence_policy"] == "evidence" or doc.get("visual_verified"))
            and (url := public_url(doc["url"]))))
        entries[family] = {
            "name": display_value(row["source_name"]), "status":row["status"], "count":count(row["admitted_count"]),
            "tabs":row["covered_tabs"], "fields":display_value(row["expected_raw_fields"]),
            "methods":display_value(row["methods"]), "sources":links,
            "rendered":sum(1 for doc in row["documents"] if doc["evidence_policy"] == "evidence"
                           and doc.get("capture_format") == "browser_rendered_dom"),
        }
    if set(grouped) != approved_scope or any(len(items)!=summary["source_families"] for items in grouped.values()):
        raise ValueError("Collection checklist does not cover the approved institutions and families")
    return {ktid:list(items.values()) for ktid,items in grouped.items()}


def nonprofit_shareholder_filing_scope(group, approved):
    if group is None:
        return {}
    signed = json.dumps(group, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if digest(signed.encode()) != "0b12f000b7900279bd474543ec969c2fa4a6dfebe455ab4849198cd93ceb61ee":
        raise ValueError("Unexpected nonprofit Form 990 proof; replay the exact original first")
    notes = {}
    for case in group["cases"]:
        kid = case["kt_id"]
        source = public_url(case["source_url"])
        entity = public_url(case["entity_source_url"])
        if kid not in approved or not source or not entity:
            raise ValueError("Nonprofit legal scope exceeds the roster or its public evidence")
        period = f"{case['tax_period_start']} 至 {case['tax_period_end']}"
        notes[kid] = {
            "applicability": {
                "reason": f"Form 990（{period}）第 VI 部分第 6 项填写无成员或股东。该申报期的股东情况不适用。",
                "authority": "Form 990 申报原件", "source_url": source, "entity_source_url": entity,
            },
            "filing_context": {
                "reason": f"Form 990（{period}）第 IV 部分第 33、34、35a 项均回答否，申报期内未列示相关或受控实体。",
                "source_url": source,
            },
        }
    return notes


def panel(cell, shown):
    def fields(key):
        return [x for x in cell.get(key, []) if isinstance(x, str) and SAFE_NAME.fullmatch(x)]
    status = cell["status"]
    result = {
        "verified": count(cell["rows"]), "shown": shown,
        "passages": count(cell["source_passages"]), "reviewed": count(cell.get("attempted_passages", 0)),
        "status": status if status in STATUSES else "collection_gap",
        "missing": fields("focus_missing"), "partial": fields("focus_partial"),
    }
    if status == "not_applicable":
        basis = cell.get("applicability",{})
        result["applicability"] = {"reason":display_value(basis.get("reason")),
                                   "authority":display_value(basis.get("authority")),
                                   "source":public_url(basis.get("source_url"))}
        if entity_source := public_url(basis.get("entity_source_url")):
            result["applicability"]["entity_source"] = entity_source
        if system_source := public_url(basis.get("system_membership_evidence", {}).get("source_url")):
            result["applicability"]["system_source"] = system_source
        guidance = basis.get("statutory_evidence", {}).get("registrar_guidance_no_owners", {})
        if guidance_source := public_url(guidance.get("source_url")):
            result["applicability"]["guidance_source"] = guidance_source
    if context := cell.get("filing_context"):
        result["filing_context"] = {"reason": display_value(context["reason"]),
                                    "source": public_url(context["source_url"])}
    return result


LINEAGE_SCHEMA = "zgclab.archive-source-field-lineage.v1"
LINEAGE_DATASETS = {
    "reviewed_clue": "历史线索", "reviewed_news": "新闻舆情", "reviewed_social": "社交媒体",
    "institution": "机构与官方账号", "recruitment": "招聘", "ownership_disclosure": "股权披露",
    "funding_and_funds": "资助与基金", "event": "会议活动", "project_and_publication": "项目与出版",
    "policy_and_risk": "政策与风险",
}
LINEAGE_METHODS = {"exact_source_id", "exact_staged_passage_parent", "exact_registered_original_locator"}
LINEAGE_REASONS = {
    "missing_source_id", "source_not_registered", "source_institution_mismatch", "source_url_mismatch",
    "source_digest_mismatch", "ambiguous_registered_dataset", "ambiguous_registered_original",
    "typed_field_not_in_signed_mapping",
}
LINEAGE_POPULATION = set("""
    distinct_source_ids institutions populated_published_field_values published_business_rows
    published_field_values_without_receipt receipt_references registered_intake_rows resolved_references
    source_ids_in_multiple_datasets tracked_field_values tracked_values_supported_by_multiple_datasets
    tracked_values_with_any_unresolved_reference tracked_values_with_no_resolved_reference
    tracked_values_with_registered_evidence unresolved_references
""".split())


def lineage_keys(value, expected):
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError("Invalid field lineage schema")


def lineage_counts(value, allowed):
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError("Invalid field lineage count categories")
    return {key: count(n) for key, n in value.items()}


def verified_source_field_lineage(lineage, root, approved_scope, sources, delivery_bytes):
    """Accept aggregate counts and known business field names bound to the verified release."""
    lineage_keys(lineage, {
        "schema", "delivery_sha256", "field_evidence_sha256", "population", "datasets",
        "resolved_references_by_method", "unresolved_references_by_reason", "unresolved_references_by_tab",
    })
    manifest = json.loads(delivery_bytes)
    field_hash = manifest["files"]["field-evidence.json"]
    if (lineage["schema"] != LINEAGE_SCHEMA or lineage["delivery_sha256"] != digest(delivery_bytes)
            or lineage["field_evidence_sha256"] != field_hash):
        raise ValueError("Field lineage references a different verified release")
    receipts = json.loads(authenticated_file(root, manifest["files"], "field-evidence.json"))
    receipt_fields = {tab: Counter() for tab in FILES}
    for receipt in receipts:
        receipt_fields[receipt["tab"]][receipt["field"]] += 1
    lineage_keys(lineage["population"], LINEAGE_POPULATION)
    pop = lineage_counts(lineage["population"], LINEAGE_POPULATION)
    methods = lineage_counts(lineage["resolved_references_by_method"], LINEAGE_METHODS)
    reasons = lineage_counts(lineage["unresolved_references_by_reason"], LINEAGE_REASONS)
    by_tab = lineage["unresolved_references_by_tab"]
    lineage_keys(by_tab, set(FILES))
    by_tab = {tab: lineage_counts(values, LINEAGE_REASONS) for tab, values in by_tab.items()}
    reason_totals = Counter()
    for values in by_tab.values():
        reason_totals.update(values)
    if (reason_totals != Counter(reasons) or pop["institutions"] != len(approved_scope)
            or pop["published_business_rows"] != manifest["rows"]
            or pop["tracked_field_values"] != len(receipts)
            or pop["receipt_references"] != sum(len(receipt["evidence"]) for receipt in receipts)
            or pop["resolved_references"] != sum(methods.values())
            or pop["unresolved_references"] != sum(reasons.values())
            or pop["receipt_references"] != pop["resolved_references"] + pop["unresolved_references"]
            or pop["tracked_field_values"] != (pop["tracked_values_with_registered_evidence"]
                                              + pop["tracked_values_with_no_resolved_reference"])
            or pop["populated_published_field_values"] != (pop["tracked_field_values"]
                                                         + pop["published_field_values_without_receipt"])
            or pop["distinct_source_ids"] > pop["registered_intake_rows"]
            or pop["source_ids_in_multiple_datasets"] > pop["distinct_source_ids"]
            or pop["tracked_values_supported_by_multiple_datasets"] > pop["tracked_values_with_registered_evidence"]
            or pop["tracked_values_with_any_unresolved_reference"] > min(pop["tracked_field_values"], pop["unresolved_references"])):
        raise ValueError("Field lineage totals differ from the verified archive")

    datasets = lineage["datasets"]
    if not isinstance(datasets, list) or len(datasets) != len(LINEAGE_DATASETS):
        raise ValueError("Field lineage does not cover the archive source groups")
    seen_datasets = set()
    ref_total = 0
    rows_total = 0
    fields_total = 0
    for item in datasets:
        lineage_keys(item, {"dataset", "label", "registered_rows", "supported_tabs", "supported_field_values", "tabs"})
        dataset = item["dataset"]
        if (dataset in seen_datasets or dataset not in LINEAGE_DATASETS
                or item["label"] != LINEAGE_DATASETS[dataset]
                or count(item["registered_rows"]) != sources[dataset]["rows"]):
            raise ValueError("Invalid field lineage source group")
        seen_datasets.add(dataset)
        rows_total += item["registered_rows"]
        tabs = item["tabs"]
        if not isinstance(tabs, list) or len(tabs) != len(FILES):
            raise ValueError("Field lineage does not cover all delivery tabs")
        seen_tabs = set()
        tab_support = 0
        fields = 0
        for entry in tabs:
            lineage_keys(entry, {"tab", "field_values", "distinct_field_names", "field_names", "resolved_references"})
            tab = entry["tab"]
            names = entry["field_names"]
            field_count = count(entry["field_values"])
            refs = count(entry["resolved_references"])
            if (tab in seen_tabs or tab not in FILES or not isinstance(names, list)
                    or any(not isinstance(name, str) or not SAFE_NAME.fullmatch(name)
                           or name not in receipt_fields[tab] for name in names)
                    or len(set(names)) != len(names) or len(names) != count(entry["distinct_field_names"])
                    or bool(names) != bool(field_count) or not len(names) <= field_count <= refs
                    or bool(refs) != bool(field_count)
                    or field_count > sum(receipt_fields[tab][name] for name in names)):
                raise ValueError("Invalid field lineage tab statistics")
            seen_tabs.add(tab)
            fields += field_count
            tab_support += bool(field_count)
            ref_total += refs
        if fields != count(item["supported_field_values"]) or tab_support != count(item["supported_tabs"]):
            raise ValueError("Invalid field lineage source totals")
        fields_total += fields
    supported = pop["tracked_values_with_registered_evidence"]
    overlap = pop["tracked_values_supported_by_multiple_datasets"]
    if (rows_total != pop["registered_intake_rows"] or ref_total != pop["resolved_references"]
            or not supported + overlap <= fields_total <= supported + (len(datasets) - 1) * overlap):
        raise ValueError("Field lineage source totals differ from the verified archive")
    return lineage


def verify_cold_start_qa(value, approved_scope):
    """Keep the reusable-collection QA view separate from accepted archive records."""
    numbers = {"cohorts", "attempted", "verified", "incomplete", "cells_checked", "cells_with_rows",
               "accepted_rows", "evidence_without_confirmed_row", "source_needed", "not_applicable_cells"}
    failure_fields = {"robots_excluded", "http_access_error", "no_usable_original"}
    required = numbers | {"schema", "failure_counts", "proof_sha256"}
    if (not isinstance(value, dict) or set(value) - {"no_row_intake", "targeted_validation"} != required
            or value["schema"] != "zgclab.rsi-cold-start-qa.v1"
            or any(type(value[field]) is not int or value[field] < 0 for field in numbers)
            or not isinstance(value["proof_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])):
        raise ValueError("Invalid cold-start QA summary shape")
    failure_counts = value["failure_counts"]
    if (not isinstance(failure_counts, dict) or set(failure_counts) != failure_fields
            or any(type(count) is not int or count < 0 for count in failure_counts.values())):
        raise ValueError("Invalid cold-start QA failure counts")
    if (not 1 <= value["cohorts"] <= value["attempted"] <= len(approved_scope)
            or value["attempted"] != value["verified"] + value["incomplete"]
            or sum(failure_counts.values()) != value["incomplete"]
            or value["cells_checked"] != value["verified"] * len(FILES)
            or value["cells_checked"] != (value["cells_with_rows"] + value["evidence_without_confirmed_row"]
                                          + value["source_needed"] + value["not_applicable_cells"])
            or value["accepted_rows"] < value["cells_with_rows"]):
        raise ValueError("Cold-start QA totals do not reconcile")
    if "no_row_intake" in value:
        verify_cold_start_intake(value["no_row_intake"], value["evidence_without_confirmed_row"])
    if "targeted_validation" in value:
        verify_cold_start_targeted_validation(value["targeted_validation"])


def verify_cold_start_targeted_validation(value):
    fields = {"registry_rows", "registry_covered_tabs", "registry_priority_fields",
              "statutory_reused_cells", "proxy_rows", "proxy_direct_sources"}
    if (not isinstance(value, dict) or set(value) != fields | {"proof_sha256"}
            or any(type(value[field]) is not int or value[field] <= 0 for field in fields)
            or not isinstance(value["proof_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])
            or value["registry_covered_tabs"] > len(FILES)
            or value["registry_priority_fields"] > 5):
        raise ValueError("Invalid targeted cold-start validation summary")


def verify_cold_start_intake(value, no_row_cells):
    categories = {"broad_organization_source", "no_targeted_family_original",
                  "targeted_family_admitted", "targeted_family_lead_only"}
    if (not isinstance(value, dict) or set(value) != {"audit_sha256", "counts"}
            or not isinstance(value["audit_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["audit_sha256"])):
        raise ValueError("Invalid cold-start no-record intake diagnostic")
    amounts = value["counts"]
    if (not isinstance(amounts, dict) or set(amounts) != categories
            or any(type(count) is not int or count < 0 for count in amounts.values())
            or sum(amounts.values()) != no_row_cells):
        raise ValueError("Cold-start intake diagnosis does not match the no-record columns")


def verify_authority_catalog_trial(value, approved_scope):
    fields = {"ktid", "direct_originals", "reviewed_candidates", "projected_rows",
              "before_t02", "after_t02"}
    measurement = fields - {"ktid"}
    if (not isinstance(value, dict) or set(value) != {"proof_sha256", "institutions"}
            or not isinstance(value["proof_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])
            or not isinstance(value["institutions"], list) or not value["institutions"]):
        raise ValueError("Invalid authority catalog trial")
    seen = set()
    for case in value["institutions"]:
        if (not isinstance(case, dict) or set(case) != fields
                or type(case["ktid"]) is not int or case["ktid"] not in approved_scope or case["ktid"] in seen
                or any(type(case[field]) is not int or case[field] < 0 for field in measurement)
                or not case["projected_rows"] <= case["reviewed_candidates"] <= case["direct_originals"]
                or case["projected_rows"] > case["after_t02"]):
            raise ValueError("Authority catalog trial differs from its approved institutions or evidence totals")
        seen.add(case["ktid"])


def verify_epa_docket_trial(value, approved_scope):
    fields = {"ktid", "docket_matches", "direct_orders", "disposition_rows", "cold_start_verified"}
    counts = ("docket_matches", "direct_orders", "disposition_rows")
    if (not isinstance(value, dict) or set(value) != {"proof_sha256", "institutions"}
            or not isinstance(value["proof_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])
            or not isinstance(value["institutions"], list) or not value["institutions"]):
        raise ValueError("Invalid EPA docket trial")
    seen = set()
    for item in value["institutions"]:
        if (not isinstance(item, dict) or set(item) != fields
                or type(item["ktid"]) is not int or item["ktid"] not in approved_scope or item["ktid"] in seen
                or type(item["cold_start_verified"]) is not bool
                or any(type(item[key]) is not int or item[key] < 0 for key in counts)
                or not item["disposition_rows"] <= item["direct_orders"] <= item["docket_matches"]):
            raise ValueError("EPA docket trial differs from its approved institutions or evidence totals")
        seen.add(item["ktid"])


def verify_regulatory_automation(value, approved_scope):
    if (not isinstance(value, dict) or set(value) != {"proof_sha256", "court", "ocr"}
            or not isinstance(value["proof_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])):
        raise ValueError("Invalid regulatory automation report")
    for lane, columns in (("court", {"originals", "before_t02", "after_t02"}),
                          ("ocr", {"scanned", "observations"})):
        rows = value[lane]
        if not isinstance(rows, list) or not rows:
            raise ValueError("Regulatory automation lane must contain verified results")
        seen = set()
        for row in rows:
            if (not isinstance(row, dict) or set(row) != columns | {"ktid"}
                    or type(row["ktid"]) is not int or row["ktid"] not in approved_scope or row["ktid"] in seen
                    or any(type(row[column]) is not int or row[column] < 0 for column in columns)
                    or (lane == "ocr" and row["observations"] > row["scanned"])):
                raise ValueError("Regulatory automation outcome differs from scope or evidence totals")
            seen.add(row["ktid"])


def verify_independent_directory_trial(value, approved_scope):
    required = {"proof_sha256", "institutions"}
    metrics = {"source_originals", "rows", "covered_cells", "field_receipts"}
    if (not isinstance(value, dict) or set(value) != required
            or not isinstance(value["proof_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])
            or not isinstance(value["institutions"], list) or not value["institutions"]):
        raise ValueError("Invalid independent directory trial")
    seen = set()
    for case in value["institutions"]:
        if (not isinstance(case, dict) or set(case) != {"ktid", "before", "after", "direct_originals", "leads"}
                or type(case["ktid"]) is not int or case["ktid"] not in approved_scope or case["ktid"] in seen
                or any(type(case[key]) is not int or case[key] < 0 for key in ("direct_originals", "leads"))):
            raise ValueError("Independent directory trial is outside its approved scope")
        for stage in (case["before"], case["after"]):
            if stage is not None and (
                    not isinstance(stage, dict) or set(stage) != metrics
                    or any(type(stage[key]) is not int or stage[key] < 0 for key in metrics)
                    or stage["covered_cells"] > min(15, stage["rows"])):
                raise ValueError("Invalid independently verified cold start measurements")
        seen.add(case["ktid"])


def verify_newsroom_trial(value, approved_scope):
    if (not isinstance(value, dict) or set(value) != {"proof_sha256", "institutions"}
            or not isinstance(value["proof_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])
            or not isinstance(value["institutions"], list) or not value["institutions"]):
        raise ValueError("Invalid newsroom trial")
    seen = set()
    metrics = {"feeds", "originals", "business_rows", "field_receipts"}
    for case in value["institutions"]:
        if (not isinstance(case, dict) or set(case) != metrics | {"ktid", "status", "tabs"}
                or type(case["ktid"]) is not int or case["ktid"] not in approved_scope or case["ktid"] in seen
                or case["status"] not in {"verified", "incomplete"}
                or any(type(case[k]) is not int or case[k] < 0 for k in metrics)
                or not isinstance(case["tabs"], list) or case["tabs"] != sorted(set(case["tabs"]))
                or any(not re.fullmatch(r"T(?:0[1-9]|1[0-5])", tab) for tab in case["tabs"])
                or len(case["tabs"]) > case["business_rows"]
                or (case["status"] == "incomplete" and any(case[k] for k in ("business_rows", "field_receipts")))):
            raise ValueError("Newsroom trial differs from its approved institutions or evidence")
        seen.add(case["ktid"])



def verify_onboarding_automation(value, approved_scope):
    if (not isinstance(value, dict) or set(value) != {"proof_sha256", "institutions"}
            or not isinstance(value["proof_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["proof_sha256"])
            or not isinstance(value["institutions"], list) or not value["institutions"]):
        raise ValueError("Invalid onboarding automation proof")
    seen = set()
    for case in value["institutions"]:
        if (not isinstance(case, dict) or set(case) != {"ktid", "tables", "receipts", "selected_round", "status"}
                or type(case["ktid"]) is not int or case["ktid"] not in approved_scope or case["ktid"] in seen
                or type(case["selected_round"]) is not int or case["selected_round"] not in (1, 2)
                or case["status"] not in {"improved", "regression", "no_additional_receipted_fields", "incomplete"}
                or (case["selected_round"] == 2) != (case["status"] == "improved")):
            raise ValueError("Invalid onboarding automation case")
        for key, maximum in (("tables", 15), ("receipts", None)):
            values = case[key]
            if (not isinstance(values, list) or len(values) != 2
                    or any(type(n) is not int or n < 0 or (maximum is not None and n > maximum) for n in values)):
                raise ValueError("Invalid onboarding automation counts")
        seen.add(case["ktid"])

def verified_funding_automation(path, expected_sha256, approved_scope):
    proof_bytes = path.read_bytes()
    if digest(proof_bytes) != expected_sha256:
        raise ValueError("Funding automation proof checksum differs")
    proof = json.loads(proof_bytes)
    versions = {"zgclab.archive-usaspending-cold-start-proof.v1", "zgclab.archive-usaspending-cold-start-proof.v2"}
    if set(proof) != {"schema", "before", "after"} or proof["schema"] not in versions:
        raise ValueError("Invalid funding automation proof")
    paginated = proof["schema"].endswith(".v2")
    before, after = proof["before"], proof["after"]
    case_keys = {"ktid", "cohort_sha256", "delivery_sha256", "business_rows", "covered_tables",
                 "field_receipts", "funding_rows", "new_award_field_lineage", "awards"}
    for case in (before, after):
        if (not isinstance(case, dict) or set(case) != case_keys
                or type(case["ktid"]) is not int or case["ktid"] not in approved_scope
                or any(not isinstance(case[key], str) or not re.fullmatch(r"[a-f0-9]{64}", case[key])
                       for key in ("cohort_sha256", "delivery_sha256"))
                or any(type(case[key]) is not int or case[key] < 0
                       for key in ("business_rows", "covered_tables", "field_receipts", "funding_rows"))
                or case["funding_rows"] > case["business_rows"] or not 0 <= case["covered_tables"] <= 15):
            raise ValueError("Invalid funding automation case")
    if (before["ktid"] != after["ktid"] or before["cohort_sha256"] == after["cohort_sha256"]
            or before["delivery_sha256"] == after["delivery_sha256"]
            or after["funding_rows"] <= 0
            or (paginated and not before["new_award_field_lineage"])
            or (not paginated and (before["new_award_field_lineage"] or before["awards"] is not None))):
        raise ValueError("Funding automation proof does not compare the same cold-start institution")
    awards = after["awards"]
    award_keys = {"status", "summary_sha256", "attempts"}
    if paginated:
        award_keys.add("families_with_more_pages")
    if (not isinstance(awards, dict) or set(awards) != award_keys
            or awards["status"] not in {"completed", "partial"}
            or not isinstance(awards["summary_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", awards["summary_sha256"])):
        raise ValueError("Missing USAspending capture receipt")
    assistance = awards["attempts"]["assistance"]
    originals = assistance["captured"]
    pages = assistance.get("pages", [])
    if paginated and (
        not isinstance(pages, list) or not 2 <= len(pages) <= 3
        or any(type(page["candidates"]) is not int or not 0 <= page["candidates"] <= 5
               or type(page["has_more"]) is not bool or not re.fullmatch(r"[a-f0-9]{64}", page["sha256"])
               for page in pages)
        or [page["page"] for page in pages] != list(range(1, len(pages) + 1))
        or not all(page["has_more"] for page in pages[:-1])
        or pages[-1]["has_more"] != assistance["has_more"]
        or sum(page["candidates"] for page in pages) != assistance["candidates"]
    ):
        raise ValueError("Invalid retained page statistics for funding comparison")
    maximum = 15 if paginated else 8
    if (assistance["status"] not in {"completed", "partial"} or type(originals) is not int
            or not 1 <= originals <= maximum or type(assistance["candidates"]) is not int
            or not originals <= assistance["candidates"] <= maximum):
        raise ValueError("Invalid count of verified assistance originals")
    fields = after["new_award_field_lineage"]
    if not isinstance(fields, list) or not fields:
        raise ValueError("No federal assistance field receipts verified")
    counts = {}
    for row in fields:
        if (not isinstance(row, dict)
                or set(row) != {"source_family", "source_kind", "tab", "field", "field_receipts"}
                or row["source_family"] != "funding_and_funds"
                or row["source_kind"] != "official_usaspending_assistance_award" or row["tab"] != "T11"
                or not isinstance(row["field"], str) or not re.fullmatch(r"[a-z_]{1,60}", row["field"])
                or row["field"] in counts or type(row["field_receipts"]) is not int
                or not 1 <= row["field_receipts"] <= after["funding_rows"]):
            raise ValueError("Invalid federal assistance field lineage")
        counts[row["field"]] = row["field_receipts"]
    receipts = sum(counts.values())
    direct_rows = counts.get("source_url", 0)
    if (receipts > after["field_receipts"] or not 1 <= direct_rows <= min(originals, after["funding_rows"])
            or (not paginated and direct_rows != after["funding_rows"])):
        raise ValueError("Funding comparison does not link T11 rows to verified assistance")
    # This reviewed baseline is the A-State website's item on student financial aid.
    baseline_student_aid = (
        expected_sha256 == "9d6cd3ae2ff6f42c8c2a74273b34d1b835bca8730b2afeedb21816f809195fff"
    )
    return {"ktid": after["ktid"], "before_t11": before["funding_rows"], "after_t11": direct_rows,
            "originals": originals, "field_receipts": receipts, "has_obligation_amount": "funder_amount" in counts,
            "baseline_student_aid": baseline_student_aid,
            **({"pages_checked": len(pages), "more_pages": assistance["has_more"]} if paginated else {})}


def verified_rsi_progress(path, root, approved_scope, cells, sources):
    progress = json.loads(path.read_bytes())
    if "funding_automation" in progress:
        raise ValueError("Funding automation requires its separately verified proof")
    delivery_bytes = (root / "delivery.json").read_bytes()
    if (progress["release"] != root.name
            or progress["delivery_manifest_sha256"] != digest(delivery_bytes)):
        raise ValueError("RSI progress references a different verified release")
    collection = progress["collection_by_institution"]
    intake = progress["source_labels"]
    expected_intake = {key for key, item in sources.items() if "by_ktid" not in item}
    if set(collection) != {str(ktid) for ktid in approved_scope} or set(intake) != expected_intake:
        raise ValueError("RSI progress does not match the archive source inventory")
    if any(set(row) != expected_intake for row in collection.values()):
        raise ValueError("RSI collection counts do not cover all source groups")
    if any(sum(count(row[key]) for row in collection.values()) != sources[key]["rows"] for key in intake):
        raise ValueError("RSI collection counts do not match the verified release")
    latest = progress["rounds"][-1]
    manifest = json.loads(delivery_bytes)
    measured = {
        "rows": manifest["rows"],
        "covered_cells": sum(bool(cell["rows"]) for cell in cells.values()),
        "not_applicable_cells": sum(cell["status"] == "not_applicable" for cell in cells.values()),
        "priority_complete_cells": sum(bool(cell["rows"]) and not cell["focus_missing"] and not cell["focus_partial"]
                                       for cell in cells.values()),
        "source_documents": sum(sources[key]["rows"] for key in intake),
        "field_receipts": manifest["field_receipts"],
        "source_types": len(intake),
        "observation_types": len(sources) - len(intake),
    }
    if any(latest.get(key) != value for key, value in measured.items()):
        raise ValueError("RSI progress measurements differ from the verified archive")
    job_routing = progress.get("job_field_routing", {})
    job_statuses = {
        "qualified_typed_field", "inspect_exact_captured_detail", "no_admitted_exact_detail",
        "no_single_posting_url", "ambiguous_posting_key", "conflicting_typed_values",
        "field_has_no_typed_mapping",
    }
    if (not isinstance(job_routing, dict) or set(job_routing) - job_statuses
            or any(type(value) is not int or value < 0 for value in job_routing.values())):
        raise ValueError("RSI progress has an invalid job evidence summary")
    if "eu_merger_onboarding" in progress:
        proofs = progress["eu_merger_onboarding"]
        if isinstance(proofs, dict):
            proofs = [proofs]
        if not isinstance(proofs, list) or not proofs:
            raise ValueError("Invalid EU merger onboarding proofs")
        seen = set()
        for proof in proofs:
            if (not isinstance(proof, dict)
                    or set(proof) != {"ktid", "delivery_tables", "status", "identity_basis", "candidates", "discovery_sha256"}
                    or type(proof["ktid"]) is not int or proof["ktid"] not in approved_scope or proof["ktid"] in seen
                    or type(proof["delivery_tables"]) is not int or proof["delivery_tables"] != 15
                    or type(proof["candidates"]) is not int or proof["candidates"] != 0
                    or proof["status"] != "no_qualifying_candidate"
                    or proof["identity_basis"] not in {"issuer_website_proxy", "issuer_website_annual"}
                    or not re.fullmatch(r"[0-9a-f]{64}", proof["discovery_sha256"])):
                raise ValueError("Invalid EU merger onboarding proof")
            seen.add(proof["ktid"])
    if "onboarding_automation" in progress:
        verify_onboarding_automation(progress["onboarding_automation"], approved_scope)
    if "cold_start_qa" in progress:
        verify_cold_start_qa(progress["cold_start_qa"], approved_scope)
    if "authority_catalog_trial" in progress:
        verify_authority_catalog_trial(progress["authority_catalog_trial"], approved_scope)
    if "epa_docket_trial" in progress:
        verify_epa_docket_trial(progress["epa_docket_trial"], approved_scope)
    if "regulatory_automation" in progress:
        verify_regulatory_automation(progress["regulatory_automation"], approved_scope)
    if "independent_directory_trial" in progress:
        verify_independent_directory_trial(progress["independent_directory_trial"], approved_scope)
    if "newsroom_trial" in progress:
        verify_newsroom_trial(progress["newsroom_trial"], approved_scope)
    return progress


def build(root, baseline, output, preview=False, rsi_progress=None, funding_proof=None, funding_proof_sha256=None,
          customer_tables=None, customer_tables_sha256=None, federal_subgrant_observations=None,
          federal_subgrant_sha256=None, ies_award_observations=None, ies_award_sha256=None,
          prime_award_observations=None, prime_award_sha256=None,
          sec_annual_observations=None, sec_annual_sha256=None,
          gleif_observations=None, gleif_sha256=None,
          named_project_observations=None, named_project_sha256=None,
          agenda_observations=None, agenda_sha256=None,
          profile_observations=None, profile_sha256=None,
          founding_observations=None, founding_sha256=None):
    from archive_customer_tables import FILES as EXTRA_FILES, extension_tables, read_supplement
    root, baseline, output = [p.resolve() for p in (root, baseline, output)]
    if (output in (root, baseline) or output.is_relative_to(root) or output.is_relative_to(HERE)
            or any((p / ".git").exists() for p in [output, *output.parents])):
        raise ValueError("Use a private output directory outside the Git worktree and delivery")
    supplement = read_supplement(customer_tables, customer_tables_sha256) or {}
    if sec_annual := read_supplement(sec_annual_observations, sec_annual_sha256):
        supplement["sec_annual"] = sec_annual
    subgrants = merge_federal_subgrants(
        supplement.get("federal_subgrants"), federal_subgrant_observations, federal_subgrant_sha256
    )
    if subgrants is not None:
        supplement["federal_subgrants"] = subgrants
    approved_scope, cells, published, sources = read_delivery(
        root, preview, supplement.get("original_field_updates", ()), supplement.get("federal_subgrants"),
        supplement.get("host_schedules"), supplement.get("unit_directories"), supplement.get("professional_bios"),
        subgrant_descriptions=supplement.get("civilian_subgrant_descriptions")
    )
    from archive_public_source_additions import (
        announced_education_partnerships, append_public, apply_named_projects, cordis_partnerships, disclosed_institution_funding, education_awards, education_partnerships, education_transaction,
        filed_institutional_holdings, fill_endowment_disclosures, fill_event_agendas, fill_fund_factsheets, fill_gleif_relationships, fill_official_identity_profiles, fill_prime_assistance_names, fill_proxy_share_fields, fill_retained_recruitment, fill_roster_affiliations,
        historical_trademark_profiles, issuer_subsidiaries, managed_funds, merge_education_replay,
        education_procurement_awards, prime_award_transactions, recruitment_programs
    )
    fill_roster_affiliations(
        published["T07"], supplement.get("roster_affiliations"),
        json.loads((root / "delivery.json").read_bytes())["files"]["accepted.json"],
    )
    ies = merge_education_replay(
        supplement.get("ies_awards", {}), read_supplement(ies_award_observations, ies_award_sha256)
    )
    if ies:
        supplement["ies_awards"] = ies
    awards = list(education_awards(ies, approved_scope, published["T11"]))
    append_public(published, cells, "T11", awards)
    append_public(published, cells, "T11", disclosed_institution_funding(
        supplement.get("official_funding_by_institution"), approved_scope, published["T11"], public_url
    ))
    append_public(published, cells, "T14", education_partnerships(ies, awards, published["T14"]))
    append_public(published, cells, "T14", cordis_partnerships(
        supplement.get("cordis_partnerships"), approved_scope, published["T14"],
        json.loads((root / "delivery.json").read_bytes())["files"]["accepted.json"]
    ))
    named_projects = read_supplement(named_project_observations, named_project_sha256)
    if named_projects:
        t14_base = baseline_rows(baseline / ("T14_" + FILES["T14"] + ".js"), "T14")
        shared = [row for row in t14_base if row["kt_id"] not in approved_scope]
        basis = f"window.ZGCLAB_INST_T14 = {literal(shared + published['T14'])};\n"
        append_public(published, cells, "T14", apply_named_projects(
            named_projects, approved_scope, published["T14"], digest(basis.encode()),
        ))
    append_public(published, cells, "T14", announced_education_partnerships(
        supplement.get("education_partnership_announcements"), approved_scope, published["T14"], public_url
    ))
    from archive_public_source_additions import civic_workforce_partnerships
    append_public(published, cells, "T14", civic_workforce_partnerships(
        supplement.get("civic_workforce_partnerships"), approved_scope, published["T14"], public_url
    ))
    append_public(published, cells, "T13", managed_funds(supplement.get("managed_funds", {}), approved_scope, published["T13"]))
    append_public(published, cells, "T12", issuer_subsidiaries(
        supplement.get("issuer_subsidiaries", {}), approved_scope, published["T12"]
    ))
    append_public(published, cells, "T10", filed_institutional_holdings(
        supplement.get("institutional_holdings"), approved_scope, published["T10"]
    ))
    append_public(published, cells, "T08", recruitment_programs(
        supplement.get("recruitment_programs", {}), approved_scope, published["T08"]
    ))
    proxy_file = "raw-observations/ownership_disclosures.jsonl"
    delivery_checksums = json.loads((root / "delivery.json").read_bytes())["files"]
    proxy_share_rows = []
    if proxy_fields := supplement.get("verified_proxy_numbers"):
        if proxy_fields["raw_observations_sha256"] != delivery_checksums[proxy_file]:
            raise ValueError("Proxy field verification requires its exact archived observations")
        proxy_share_rows = fill_proxy_share_fields(
            published["T10"], (json.loads(line) for line in authenticated_file(root, delivery_checksums, proxy_file).splitlines()),
            proxy_fields["rows"],
        )
    from archive_public_source_additions import fill_existing_proxy_fields, historical_proxy_ownership
    if proxy_ownership := supplement.get("current_proxy_first_fills"):
        old = baseline_rows(baseline / ("T10_" + FILES["T10"] + ".js"), "T10")
        shared = [row for row in old if row["kt_id"] not in approved_scope]
        basis = f"window.ZGCLAB_INST_T10 = {literal(shared + published['T10'])};\n"
        fill_existing_proxy_fields(published["T10"],proxy_ownership,approved_scope,digest(basis.encode()),public_url)
    append_public(published, cells, "T10", historical_proxy_ownership(
        supplement.get("historical_proxy_ownership"), approved_scope, published["T10"], public_url
    ))
    historical_trademark_profiles(
        supplement.get("historical_trademark_profiles"), approved_scope, published["T01"],
        json.loads((root / "delivery.json").read_bytes())["files"]["accepted.json"]
    )
    index = (baseline / "index.js").read_text(encoding="utf-8")
    entries = [int(m.group(1)) for line in index.splitlines() if (m := ENTRY.match(line))]
    if len(entries) != len(APPROVED_IDS) or set(entries) != APPROVED_IDS:
        raise ValueError("Baseline site does not match the approved institution list")
    index = "\n".join(line for line in index.splitlines() if not line.startswith(SUMMARY)) + "\n"

    summary = {"institutions": {}, "source_tables": sources,
               "collection_checklist": collection_checklist(root, approved_scope)}
    if rsi_progress is not None:
        progress = verified_rsi_progress(rsi_progress, root, approved_scope, cells, sources)
        if (lineage := progress.pop("source_field_lineage", None)) is not None:
            summary["source_field_lineage"] = verified_source_field_lineage(
                lineage, root, approved_scope, sources, (root / "delivery.json").read_bytes()
            )
        summary["rsi_progress"] = progress
    if funding_proof is not None or funding_proof_sha256 is not None:
        if funding_proof is None or funding_proof_sha256 is None or rsi_progress is None:
            raise ValueError("Funding automation requires proof, its checksum, and verified RSI progress")
        summary["rsi_progress"]["funding_automation"] = verified_funding_automation(
            funding_proof, funding_proof_sha256, approved_scope,
        )
    source_extensions = []
    for name, label, tab, collection in (
        ("fac", "联邦审计工作簿", "T18", "rows"),
        ("colorado", "州慈善申报", "T16", "observations"),
        ("sessions", "主办方独立议程 PDF", "T20", None),
        ("issuer_agenda", "发行人活动排期原件", "T20", "rows"),
        ("issuer_session_transcripts", "主办方公开分场实录", "T20", "rows"),
        ("historical_investor_agendas", "公开投资者会议排期", "T20", "rows"),
        ("first_party_business_sessions", "企业官网投资者会议分场排期", "T20", "rows"),
        ("public_forum_agendas", "官方论坛分场排期", "T20", "rows"),
        ("education_event_calendar", "校方专业教育项目日历", "T15", "rows"),
        ("education_organizer_events", "教育研究中心官方活动档案", "T15", "rows"),
        ("academic_forum_series", "校方区域发展论坛系列档案", "T15", "rows"),
        ("community_education_events", "主办方公开教育与社区活动目录", "T15", "rows"),
        ("issuer_earnings_calendar", "发行人官网财报电话会日历", "T15", "rows"),
        ("education_partnership_announcements", "官方学术与培训合作公告", "T14", "rows"),
        ("civic_workforce_partnerships", "机构官网职业教育合作公告", "T14", "rows"),
        ("civilian_main_events", "教育研讨会和投资者活动官方目录", "T15", "rows"),
        ("public_taleo_roles", "校方招聘门户中的公开岗位与薪酬", "T08", "rows"),
        ("jpm_student_programs", "雇主官网的校园招聘和培养项目目录", "T08", "rows"),
        ("icims_exact_recruitment_fields", "iCIMS 官网职位薪酬与所属项目", "T08", "rows"),
        ("cfr_restricted_donor_catalog", "CFR 年报机构项目捐助名录", "T11", "rows"),
        ("audited_endowment_notes", "经审计的捐赠基金附注", "T13", "rows"),
        ("audited_endowment_components", "审计附注的捐赠基金分项与拨付", "T13", "rows"),
        ("astate_official_endowments", "校区审计附注与具名捐赠基金", "T13", "rows"),
        ("public_communications", "机构官网发布入口", "T09", "additions"),
        ("official_funding_by_institution", "捐助方年报项目资助与财政部成交记录", "T11", "rows"),
        ("public_legal_registrations", "官方法人登记与公司细则原件", "T16", "rows"),
        ("csrc_financial_market_approvals", "中国证监会核准的历史持股安排", "T12", "rows"),
        ("csrc_financial_market_approvals", "中国证监会机构设立和股权变更批复", "T16", "rows"),
        ("official_event_topics", "校方日历和主办方活动页主题", "T15", "rows"),
        ("civic_research", "机构官方教育成果目录与作品页", "T19", "rows"),
        ("crossref", "Crossref DOI 登记", "T19", "rows"),
        ("scholarly_rss", "学术成果库订阅与作品原件", "T19", "rows"),
        ("warn", "加州雇主变动公告", "T17", "rows"),
        ("omb_historical_aggregates", "OMB 公共预算数据库历史实际汇总", "T17", "rows"),
        ("issuer_financing_announcements", "公司融资原始公告", "T17", "rows"),
        ("documented_award_details", "美国联邦直接授予官方详情", "T18", "rows"),
        ("official_catalog_quarter_facts", "发行人财报目录与 SEC 季度申报", "T17", "records"),
        ("sec_award_agreements", "SEC 申报中的正式资助协议", "T18", "rows"),
        ("historical_proxy_ownership", "官方历史委托书机构持股表", "T10", "rows"),
        ("issuer_named_investors", "企业公告和投资方组合披露", "T10", "rows"),
        ("authority_agreements", "监管机关最终命令与行政和解", "T05", "rows"),
        ("trade_notice_digests", "官方贸易简报所载行政公告", "T05", "rows"),
        ("institutional_announcements", "官方发布会公布的机构措施", "T05", "rows"),
        ("institutional_academic_sites", "大学官网教学分校和合作教学点", "T12", "rows"),
        ("fbi_statutory_assignment", "联邦成文法指定行政管理关系", "T12", "rows"),
        ("federal_subgrants", "联邦转拨资助披露", "T11", "rows"),
        ("federal_subgrants", "联邦一级转拨申报明细", "T18", "rows"),
        ("ies_awards", "教育科学研究所项目库", "T11", "rows"),
        ("ies_awards", "教育科学研究所项目授予明细", "T18", "rows"),
        ("managed_funds", "基金发行人事实资料与校方基金规则", "T13", "rows"),
        ("issuer_subsidiaries", "年报附表的子公司与注册地", "T12", "rows"),
        ("professional_bios", "官方职业履历与任职名录", "T07", "rows"),
        ("roster_affiliations", "带日期的官网名录归属", "T07", "rows"),
        ("cordis_partnerships", "欧盟项目终期报告", "T14", "rows"),
        ("historical_trademark_profiles", "美国商标历史文献中的组织信息", "T01", "rows"),
        ("audited_financials", "非营利机构审计财报与公立大学校区分表", "T17", "rows"),
        ("irs_form990_financial", "IRS 非营利机构年度财务原件", "T17", "rows"),
        ("irs_endowment_totals", "IRS 附表 D 捐赠基金历年余额", "T13", "rows"),
        ("education_procurement_contracts", "联邦教育部采购合同原件", "T18", "rows"),
        ("sec_annual", "SEC 历年 10-K 财务指标", "T17", "rows"),
        ("issuer_governance", "发行人章程变更法定申报", "T16", "rows"),

    ):
        group = supplement.get(name)
        if group is None:
            continue
        rows = group[collection] if collection is not None else group
        ids = {int(row.get("kt_id", row.get("ktid"))) for row in rows}
        if not ids <= approved_scope:
            raise ValueError("Supplemental source exceeds the archive scope")
        source_extensions.append({"label": label, "tab": tab, "records": len(rows), "institutions": len(ids)})
    if discovered_research := supplement.get("discovered_research"):
        rows = [row for group in discovered_research["catalogs"] for row in group["rows"]]
        ids = {row["ktid"] for row in rows}
        if not ids <= approved_scope:
            raise ValueError("Official research catalog exceeds the archive scope")
        source_extensions.append({"label": "机构官网研究目录自动发现", "tab": "T19", "records": len(rows),
                                  "institutions": len(ids)})
    other_annuals = [row for group in supplement.get("additional_sec_annual", []) for row in group["rows"]]
    if other_annuals:
        ids = {row["ktid"] for row in other_annuals}
        if not ids <= approved_scope:
            raise ValueError("Annual disclosure sources exceed the archive scope")
        source_extensions.append({"label": "新增机构 SEC 年报财务指标", "tab": "T17",
                                  "records": len(other_annuals), "institutions": len(ids)})
    if host_schedules := supplement.get("host_schedules"):
        schedules = host_schedules["whole_event_schedules"]
        source_extensions.append({"label": "主办方年度会历", "tab": "T15", "records": len(schedules),
                                  "institutions": len({item["target"]["ktid"] for item in schedules})})
    if directory := supplement.get("unit_directories"):
        rows = directory["existing_only_patches"]
        source_extensions.append({"label": "院系与研究中心官方目录", "tab": "T06", "records": len(rows),
                                  "institutions": len({item["ktid"] for item in rows})})
    if holdings := supplement.get("institutional_holdings"):
        filings = holdings["patch_existing"] + holdings["append_historical"]
        source_extensions.append({"label": "机构股东持股申报（Schedule 13G）", "tab": "T10", "records": len(filings),
                                  "institutions": len({item["schedule13g_evidence"]["kt_id"] for item in filings})})
    if programs := supplement.get("recruitment_programs"):
        rows = programs["rows"] + programs["program_guidance"]
        source_extensions.append({"label": "官网项目招募与资格指南", "tab": "T08", "records": len(rows),
                                  "institutions": len({item["kt_id"] for item in rows})})
    if repository := supplement.get("repository_catalog"):
        records = repository["records"]
        source_extensions.append({"label": "机构成果库与研究成果官方目录", "tab": "T19", "records": len(records),
                                  "institutions": len({item["fields"]["kt_id"] for item in records})})
    prime_awards = list(prime_award_transactions(
        read_supplement(prime_award_observations, prime_award_sha256) or [], approved_scope
    ))
    if prime_awards:
        source_extensions.append({"label": "联邦主授予官方详情", "tab": "T18", "records": len(prime_awards),
                                  "institutions": len({row["kt_id"] for row in prime_awards})})
    assistance_names = fill_prime_assistance_names(published["T11"], prime_awards)
    if assistance_names:
        source_extensions.append({"label": "联邦资助目录项目名称", "tab": "T11",
                                  "records": len(assistance_names),
                                  "institutions": len({row["kt_id"] for row in assistance_names})})
    gleif = read_supplement(gleif_observations, gleif_sha256)
    if gleif:
        source_extensions.append({"label": "GLEIF 法定注册与会计合并关系", "tab": "T12",
                                  "records": len(gleif["rows"]),
                                  "institutions": len({row["kt_id"] for row in gleif["rows"]})})
    if named_projects:
        for key, label in (("rows", "IES 项目伙伴与资助期"), ("existing_field_fills", "NSF 项目名称与资助期")):
            rows = named_projects[key]
            source_extensions.append({"label": label, "tab": "T14", "records": len(rows),
                                      "institutions": len({row["kt_id"] for row in rows})})
    agenda = read_supplement(agenda_observations, agenda_sha256)
    if agenda:
        source_extensions.append({"label": "主办方官网活动议程与列名", "tab": "T15",
                                  "records": len(agenda["rows"]),
                                  "institutions": len({row["kt_id"] for row in agenda["rows"]})})
    retained_job_content = supplement.get("retained_job_content")
    if retained_job_content:
        rows = retained_job_content["rows"]
        source_extensions.append({"label": "雇主原件中的岗位职责", "tab": "T08", "records": len(rows),
                                  "institutions": len({row["ktid"] for row in rows})})
    retained_recruitment = supplement.get("retained_recruitment_fields")
    if retained_recruitment:
        rows = retained_recruitment["rows"]
        source_extensions.append({"label": "雇主招聘原件中的资格与地点", "tab": "T08", "records": len(rows),
                                  "institutions": len({row["ktid"] for row in rows})})
    if proxy_share_rows:
        source_extensions.append({"label": "代理声明持股股数与股类", "tab": "T10",
                                  "records": len(proxy_share_rows),
                                  "institutions": len({row["kt_id"] for row in proxy_share_rows})})
    fund_factsheet_fields = supplement.get("fund_factsheet_fields")
    if fund_factsheet_fields:
        rows = fund_factsheet_fields["rows"]
        source_extensions.append({"label": "基金事实表投资目标和成立日", "tab": "T13", "records": len(rows),
                                  "institutions": len({row["ktid"] for row in rows})})
    official_profiles = read_supplement(profile_observations, profile_sha256)
    if official_profiles:
        rows = official_profiles["rows"]
        source_extensions.append({"label": "官方机构登记、备案与总部", "tab": "T01",
                                  "records": len(rows),
                                  "institutions": len({row["kt_id"] for row in rows})})
    endowment_disclosures = supplement.get("endowment_disclosure_fields", [])
    if endowment_disclosures:
        source_extensions.append({"label": "IRS 捐赠基金报告期末余额与政策", "tab": "T13",
                                  "records": len(endowment_disclosures),
                                  "institutions": len({row["ktid"] for row in endowment_disclosures})})
    risk_dates = supplement.get("official_risk_dates")
    if risk_dates:
        if risk_dates["raw_observations_sha256"] != delivery_checksums["raw-observations/policy_findings.jsonl"]:
            raise ValueError("Official risk dates require the same raw public findings")
        if not {r["tab"] for r in risk_dates["rows"]} <= {"T02", "T03", "T04", "T05"}:
            raise ValueError("Unexpected target for public source dates")
        for tab in ("T02", "T03", "T04", "T05"):
            matches = {(r["kt_id"], r["key_source_url"]) for r in risk_dates["rows"] if r["tab"] == tab}
            if matches:
                source_extensions.append({"label": "官方文档、公告与处理日期", "tab": tab, "records": len(matches),
                                          "institutions": len({kid for kid, _ in matches})})
    founding = read_supplement(founding_observations, founding_sha256)
    if founding:
        rows = founding["rows"]
        source_extensions.append({"label": "机构沿革与成立原件", "tab": "T01", "records": len(rows),
                                  "institutions": len({row["kt_id"] for row in rows})})
    unit_batches = [supplement.get("academic_units"), *supplement.get("academic_unit_catalogs", [])]
    unit_rows = [row for batch in unit_batches if batch for row in batch["rows"]]
    if unit_rows:
        ids = {int(row["kt_id"]) for row in unit_rows}
        if not ids <= approved_scope:
            raise ValueError("Academic unit directory exceeds the archive scope")
        source_extensions.append({"label": "机构官方业务、院系与服务单位目录", "tab": "T06",
                                  "records": len(unit_rows), "institutions": len(ids)})
    if college_directory := supplement.get("college_departments"):
        from archive_academic_units import apply_college_directory
        added = apply_college_directory(college_directory, approved_scope, published["T06"], public_url)
        append_public(published, cells, "T06", added)
        if added:
            source_extensions.append({"label": "大学学院官网的院系与上级单位", "tab": "T06",
                                      "records": len(added), "institutions": len({r["kt_id"] for r in added})})
    if programs := supplement.get("department_programs"):
        from archive_academic_units import apply_department_programs
        apply_department_programs(programs, college_directory, published["T06"], public_url)
        source_extensions.append({"label": "院系官网公布的专业与证书", "tab": "T06",
                                  "records": len(programs["rows"]),
                                  "institutions": len({r["kt_id"] for r in programs["rows"]})})
    if live := supplement.get("live_onboarding"):
        if (live["schema"] != "zgclab.archive-live-onboarding.v1" or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", live["date"])
                or not live["rows"] or len({r["kt_id"] for r in live["rows"]}) != len(live["rows"])):
            raise ValueError("Invalid public cold-start results")
        for case in live["rows"]:
            if (case["kt_id"] not in approved_scope or not set(case["tables"]) <= FILES.keys()
                    or not case["tables"] or any(type(v) is not int or v < 1 for v in case["tables"].values())
                    or not 0 <= case["auto_department_rows"] <= case["tables"].get("T06", 0)
                    or not all(re.fullmatch(r"[a-f0-9]{64}", case[name]) for name in ("coverage_sha256", "delivery_sha256"))):
                raise ValueError("Cold-start case is outside the published archive scope")
        summary["live_onboarding"] = live
    transfers = [supplement.get("history_transfer_agreements"), *supplement.get("degree_transfer_agreements", [])]
    agreements = []
    if any(transfers):
        from archive_history_transfer_agreements import transfer_agreements
        for transfer in transfers:
            projected = list(transfer_agreements(transfer, approved_scope, published["T14"], public_url))
            agreements.extend(projected)
            append_public(published, cells, "T14", projected)
    if agreements:
        source_extensions.append({"label": "大学官网转学协议目录与原件", "tab": "T14",
                                  "records": len(agreements),
                                  "institutions": len({r["kt_id"] for r in agreements})})
    if source_extensions:
        summary["source_extensions"] = source_extensions
    from archive_academic_units import academic_units
    for batch in unit_batches:
        append_public(published, cells, "T06", academic_units(batch, approved_scope, published["T06"], public_url))
    translations = {}
    for item in supplement.get("department_translations", {}).get("cases", []):
        if item["verdict"] != "supported" or item["eligibility"] != "english_display_candidate":
            continue
        key = item["ktid"], item["unit"], item["accepted_value"]
        if item["tab"] != "T06" or item["business_field"] != "dept_function" or key in translations:
            raise ValueError("Invalid or duplicate department translation")
        translations[key] = item
    for row in published["T06"]:
        item = translations.pop((row["kt_id"], row.get("dept_name"), row.get("dept_function")), None)
        if item is None:
            continue
        rendered = display_value(item["candidate_zh"])
        link = public_url(item["source_url"])
        if not isinstance(rendered, str) or not rendered or not link:
            raise ValueError("Department translation does not have text and a public original")
        row["dept_function_zh"] = rendered
        row.setdefault("field_source_urls", {})["dept_function_zh"] = [link]
    if translations:
        raise ValueError("An original department mandate changed since translation")
    if department_functions := supplement.get("department_function_zh"):
        if department_functions["schema"] != "zgclab.t06-mandate-translations.v1":
            raise ValueError("Unsupported department translation bundle")
        targets = {(row["kt_id"], row["dept_name"], row.get("field_source_urls", {}).get("dept_function")): row
                   for row in published["T06"] if row.get("dept_function")
                   and isinstance(row.get("field_source_urls", {}).get("dept_function"), str)
                   and not row.get("dept_function_zh")}
        for item in department_functions["rows"]:
            link = public_url(item["source_url"])
            row = targets.pop((item["kt_id"], item["dept_name"], link), None)
            rendered = display_value(item["translation"])
            if (not row or digest(row["dept_function"].encode()) != item["function_sha256"]
                    or not isinstance(rendered, str) or not re.search(r"[\u4e00-\u9fff]", rendered)):
                raise ValueError("Department translation must match the original published mandate")
            row["dept_function_zh"] = rendered
            row["field_source_urls"]["dept_function_zh"] = link
    files = {}
    visible_tabs = Counter()
    filing_notes = nonprofit_shareholder_filing_scope(supplement.get("nonprofit_shareholder_scope"), approved_scope)
    from archive_named_public_agendas import named_public_agendas
    named_events, named_sessions = named_public_agendas(
        supplement.get("public_named_agendas"), supplement.get("t20_original_seed_queue"), approved_scope, public_url
    )
    from archive_risk_discovery import risk_observations, scope_collected_risk
    china_ratings = supplement.get("archive_china_ratings", {})
    for tab, name in FILES.items():
        filename = f"{tab}_{name}.js"
        rows = baseline_rows(baseline / filename, tab)
        shared = [row for row in rows if row["kt_id"] not in approved_scope]
        if tab == "T07" and (histories := supplement.get("issuer_public_officer_history")):
            from archive_officer_history import fill_officer_history
            count = fill_officer_history(published[tab], histories, public_url, display_value)
            source_extensions.append({"label": "发行人公开申报中的高管任职履历", "tab": tab,
                                      "records": count,
                                      "institutions": len({row["match"]["kt_id"] for row in histories["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T15":
            from archive_host_calendar import civilian_main_events, community_education_events, education_scheduled_events, fill_community_event_details, fill_official_event_topics, issuer_earnings_events, official_academic_forum_series, official_education_event_pages
            if agenda:
                basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
                fill_event_agendas(published[tab], agenda, digest(basis.encode()))
            fill_official_event_topics(published[tab], supplement.get("official_event_topics", {}).get("rows", []), public_url)
            append_public(published, cells, tab, education_scheduled_events(
                supplement.get("education_event_calendar"), approved_scope, published[tab], public_url
            ))
            append_public(published, cells, tab, official_education_event_pages(
                supplement.get("education_organizer_events"), approved_scope, published[tab], public_url
            ))
            append_public(published, cells, tab, official_academic_forum_series(
                supplement.get("academic_forum_series"), approved_scope, published[tab], public_url
            ))
            append_public(published, cells, tab, community_education_events(
                supplement.get("community_education_events"), approved_scope, published[tab], public_url
            ))
            fill_community_event_details(published[tab], supplement.get("community_event_details"),
                                         supplement.get("community_education_events"), approved_scope)
            append_public(published, cells, tab, issuer_earnings_events(
                supplement.get("issuer_earnings_calendar"), approved_scope, published[tab], public_url
            ))
            append_public(published, cells, tab, civilian_main_events(
                supplement.get("civilian_main_events"), approved_scope, published[tab], public_url
            ))
            from archive_host_calendar import official_cfr_education_webinars
            webinars = list(official_cfr_education_webinars(
                supplement.get("public_cfr_webinars"), supplement.get("t20_original_seed_queue"), approved_scope,
                published[tab], public_url
            ))
            if webinars:
                append_public(published, cells, tab, webinars)
                source_extensions.append({"label": "CFR 教育活动官网公开日期和场地", "tab": tab,
                                          "records": len(webinars),
                                          "institutions": len({row["kt_id"] for row in webinars})})
                summary["source_extensions"] = source_extensions
            existing_events = {(row["kt_id"], str(row.get("source_url", "")).rstrip("/"))
                               for row in published[tab]}
            append_public(published, cells, tab, (row for row in named_events
                          if (row["kt_id"], row["source_url"].rstrip("/")) not in existing_events))
            for key, label in (("official_organizer_t15_fields", "主办方活动页明确的主题、日期和类型"),
                               ("cfr_education_topics", "CFR 教育活动原件中的课程主题")):
                if organizer_fields := supplement.get(key):
                    from archive_organizer_t15_fields import apply_organizer_t15_fields
                    apply_organizer_t15_fields(published[tab], organizer_fields, public_url)
                    source_extensions.append({"label": label, "tab": tab,
                                              "records": len(organizer_fields["rows"]),
                                              "institutions": len({row["ktid"] for row in organizer_fields["rows"]})})
                    summary["source_extensions"] = source_extensions
        if tab == "T09" and (communications := supplement.get("public_communications")):
            from archive_public_source_additions import institution_public_communications
            basis = digest(f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n".encode())
            append_public(published,cells,tab,institution_public_communications(
                communications, approved_scope, published[tab], basis, public_url
            ))
        if tab == "T13":
            from archive_source_catalogs import fill_audited_endowment_notes, reported_endowment_totals
            if fund_factsheet_fields:
                basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
                fill_fund_factsheets(published[tab], fund_factsheet_fields, digest(basis.encode()))
            if endowment_disclosures:
                fill_endowment_disclosures(published[tab], endowment_disclosures)
            append_public(published, cells, tab, reported_endowment_totals(
                supplement.get("irs_endowment_totals"), approved_scope, published[tab]
            ))
            fill_audited_endowment_notes(published[tab], supplement.get("audited_endowment_notes"), approved_scope)
        if tab == "T12" and gleif:
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            fill_gleif_relationships(published[tab], gleif, digest(basis.encode()))
        if tab == "T12" and (academic_sites := supplement.get("institutional_academic_sites")):
            from archive_public_source_additions import institutional_academic_sites
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            append_public(published,cells,tab,institutional_academic_sites(
                academic_sites, approved_scope, published[tab], digest(basis.encode()), public_url
            ))
        if tab == "T12" and (approval_data := supplement.get("csrc_financial_market_approvals")):
            from archive_csrc_market_approvals import csrc_approvals
            append_public(published, cells, tab, csrc_approvals(approval_data, approved_scope, published[tab], tab=tab))
        if tab == "T12" and (statutory_assignment := supplement.get("fbi_statutory_assignment")):
            from archive_public_source_additions import fbi_administered_statutory_entity
            append_public(published, cells, tab, fbi_administered_statutory_entity(
                statutory_assignment, approved_scope, published[tab]
            ))
        if tab == "T12" and (filed_accounts := supplement.get("uk_filed_subsidiary_accounts")):
            from archive_uk_filed_subsidiaries import apply_filed_subsidiaries
            new_entities = apply_filed_subsidiaries(filed_accounts, approved_scope, published[tab])
            append_public(published, cells, tab, new_entities)
            source_extensions.append({"label": "英国公司登记年度财务报表所列持股及表决权", "tab": tab,
                                      "records": len(filed_accounts["rows"]),
                                      "institutions": len({row["kt_id"] for row in filed_accounts["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T08" and retained_recruitment:
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            fill_retained_recruitment(published[tab], retained_recruitment, digest(basis.encode()))
        if tab == "T08" and retained_job_content:
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            fill_retained_recruitment(published[tab], retained_job_content, digest(basis.encode()), allowed_fields={"job_content"})
        if tab == "T08" and (extra_jobs := supplement.get("public_taleo_roles")):
            from archive_public_source_additions import public_taleo_roles
            append_public(published,cells,tab,public_taleo_roles(
                extra_jobs,approved_scope,published[tab],public_url
            ))
        if tab == "T08" and (catalogue := supplement.get("jpm_student_programs")):
            from archive_employer_program_catalog import employer_programs
            append_public(published, cells, tab, employer_programs(catalogue, approved_scope, published[tab], public_url))
        if tab == "T11" and (donor_catalogue := supplement.get("cfr_restricted_donor_catalog")):
            from archive_cfr_donor_catalog import checked_rows
            append_public(published, cells, tab, checked_rows(donor_catalogue, approved_scope, published[tab], public_url))
        if tab == "T13" and (campus_endowments := supplement.get("astate_official_endowments")):
            from archive_astate_endowments import astate_endowments
            append_public(published, cells, tab, astate_endowments(campus_endowments, approved_scope, published[tab], public_url))
        if tab == "T08" and (icims_fields := supplement.get("icims_exact_recruitment_fields")):
            from archive_icims_fields import fill_icims_fields
            fill_icims_fields(icims_fields, approved_scope, published[tab])
        if tab == "T13" and (components := supplement.get("audited_endowment_components")):
            from archive_audited_endowment_components import apply_audited_endowment_components
            append_public(published, cells, tab, apply_audited_endowment_components(
                published[tab], components, approved_scope, public_url
            ))
        if tab == "T10" and (investors := supplement.get("issuer_named_investors")):
            from archive_public_source_additions import issuer_named_investors
            append_public(published, cells, tab, issuer_named_investors(investors, approved_scope, published[tab]))
        if risk_dates and tab in risk_dates["existing_table_sha256"]:
            from archive_official_dates import fill_risk_source_dates
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            fill_risk_source_dates(tab, published[tab], risk_dates, digest(basis.encode()), public_url)
        if tab in {"T02", "T03"} and (civil := supplement.get("civil_dispositions")):
            from archive_public_source_additions import civil_dispositions
            append_public(published, cells, tab, civil_dispositions(
                civil, tab, approved_scope, published[tab], public_url, display_value
            ))
        if tab == "T03" and (reviews := supplement.get("gao_procurement_reviews")):
            from archive_public_source_additions import gao_procurement_reviews
            rows = list(gao_procurement_reviews(reviews, approved_scope, published[tab], public_url, display_value))
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "美国政府问责局采购审查和异议决定", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T03" and (rulings := supplement.get("reported_court_dispositions")):
            from archive_public_source_additions import reported_court_dispositions
            rows = list(reported_court_dispositions(rulings, approved_scope, published[tab], public_url, display_value))
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "纽约州上诉判决原文与公开镜像", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T03" and (settlements := supplement.get("public_receivership_settlements")):
            from archive_receivership_settlements import receivership_settlements
            rows = receivership_settlements(settlements, approved_scope, published[tab], public_url, display_value)
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "法院收录的接管和解报告", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T05" and (agreements := supplement.get("authority_agreements")):
            from archive_public_source_additions import authority_agreements
            append_public(published, cells, tab, authority_agreements(
                agreements, approved_scope, published[tab], public_url, display_value
            ))
        if tab == "T05" and (trade_digest := supplement.get("trade_notice_digests")):
            from archive_public_source_additions import trade_notice_digest
            append_public(published, cells, tab, trade_notice_digest(
                trade_digest, approved_scope, published[tab], public_url, display_value
            ))
        if tab in {"T02", "T04"} and (fac_findings := supplement.get("fac_financial_record_findings")):
            from archive_fac_financial_record_findings import fac_financial_record_findings
            rows = list(fac_financial_record_findings(
                fac_findings, tab, approved_scope, published[tab], public_url, display_value
            ))
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "联邦审计清算所公开财务审计报告", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T04" and (corrections := supplement.get("publication_data_corrections")):
            from archive_publication_data_corrections import publication_data_corrections
            rows = publication_data_corrections(corrections, approved_scope, published[tab], public_url, display_value)
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "机构官网公开数据更正", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T04" and (recordkeeping := supplement.get("official_t04_records_governance")):
            from archive_records_governance_findings import records_governance_findings
            rows = records_governance_findings(recordkeeping, approved_scope, published[tab], public_url, display_value)
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "监管和档案机构的记录保存文书", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T05" and (outcomes := supplement.get("official_civilian_competition_outcomes")):
            from archive_t05_civilian_competition import official_civilian_competition_outcomes
            rows = official_civilian_competition_outcomes(
                outcomes, approved_scope, published[tab], public_url, display_value
            )
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "市场监管总局公开经营者集中审查决定", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T05" and (sec_orders := supplement.get("sec_final_commercial_orders")):
            from archive_t05_sec_orders import project_sec_commercial_orders
            rows = list(project_sec_commercial_orders(sec_orders, approved_scope, published[tab], public_url, display_value))
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "SEC 公开的涉华商业最终行政命令", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T05" and (announcements := supplement.get("institutional_announcements")):
            from archive_public_source_additions import published_institutional_announcements
            append_public(published, cells, tab, published_institutional_announcements(
                announcements, approved_scope, published[tab], public_url, display_value
            ))
        if tab == "T08" and (greenhouse := supplement.get("greenhouse_civilian_fields")):
            from archive_greenhouse_civilian_fields import fill_greenhouse_civilian_fields
            filled = fill_greenhouse_civilian_fields(greenhouse, approved_scope, published[tab])
            source_extensions.append({"label": "雇主 Greenhouse 招聘原件部门和职责", "tab": tab,
                                      "records": filled,
                                      "institutions": len({row["ktid"] for row in greenhouse["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T14" and (education_terms := supplement.get("official_education_cooperation_lifecycle")):
            from archive_education_cooperation_lifecycle import apply_education_cooperation_lifecycle
            append_public(published, cells, tab, apply_education_cooperation_lifecycle(
                education_terms, approved_scope, published[tab], public_url
            ))
            source_extensions.append({"label": "教育合作原件中的协议周期和合作方角色", "tab": tab,
                                      "records": len(education_terms["rows"]),
                                      "institutions": len({row["kt_id"] for row in education_terms["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T14":
            from archive_education_history import education_history_rows
            for key, label in (
                ("official_archived_education_arrangements", "合作双方公布的协议与历史项目"),
                ("official_university_agreement_archive", "校方国际合作协议原件"),
            ):
                if arrangements := supplement.get(key):
                    rows = education_history_rows(arrangements, tab, approved_scope, published[tab], public_url)
                    append_public(published, cells, tab, rows)
                    source_extensions.append({"label": label, "tab": tab,
                                              "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
                    summary["source_extensions"] = source_extensions
        if tab == "T14" and (shared_education := supplement.get("official_shared_education_cooperation")):
            from archive_shared_education_cooperation import official_shared_education_rows
            shared_rows = official_shared_education_rows(shared_education, approved_scope, published[tab], public_url)
            append_public(published, cells, tab, shared_rows)
            source_extensions.append({"label": "企业和政府原件共同记载的教育合作", "tab": tab,
                                      "records": len(shared_rows),
                                      "institutions": len({row["kt_id"] for row in shared_rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T13" and (metrics := supplement.get("six_circles_factsheet_metrics")):
            from archive_six_circles_metrics import fill_six_circles_metrics
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            filled = fill_six_circles_metrics(metrics, approved_scope, published[tab], digest(basis.encode()))
            source_extensions.append({"label": "基金发行人季度事实表的资产和费用率", "tab": tab,
                                      "records": filled,
                                      "institutions": len({row["kt_id"] for row in metrics["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T08" and (requisitions := supplement.get("ibm_requisition_fields")):
            from archive_ibm_requisition_fields import fill_ibm_requisition_fields
            filled = fill_ibm_requisition_fields(published[tab], requisitions, public_url)
            source_extensions.append({"label": "雇主原件列明的招募类别及编号", "tab": tab,
                                      "records": filled,
                                      "institutions": len({row["match"]["kt_id"] for row in requisitions["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T08" and (employer_categories := supplement.get("t08_employer_categories")):
            from archive_t08_employer_categories import fill_t08_employer_categories
            filled = fill_t08_employer_categories(employer_categories, approved_scope, published[tab])
            source_extensions.append({"label": "雇主原件所列用工工时与聘用类别", "tab": tab,
                                      "records": filled,
                                      "institutions": len({row["match"]["kt_id"] for row in employer_categories["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T09" and (official_accounts := supplement.get("official_public_social_accounts")):
            from archive_t09_public_accounts import official_public_social_accounts
            rows = official_public_social_accounts(official_accounts, approved_scope, published[tab], public_url)
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "机构官网页脚列出的公开账号", "tab": tab,
                                      "records": len(rows),
                                      "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T02" and (recommendations := supplement.get("grant_audit_recommendations")):
            from archive_public_audit_recommendations import grant_audit_recommendations
            rows = grant_audit_recommendations(recommendations, approved_scope, published[tab], public_url, display_value)
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "监察长公开资助项目交付审计", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T03" and (governance := supplement.get("civil_governance_outcomes")):
            from archive_civil_governance_outcomes import civil_governance_outcomes
            rows = list(civil_governance_outcomes(governance, approved_scope, published[tab], public_url, display_value))
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "州监管协议与联邦拨款初步裁定", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab == "T03" and (state_reviews := supplement.get("state_procurement_reviews")):
            from archive_state_procurement_reviews import state_procurement_reviews
            rows = list(state_procurement_reviews(state_reviews, approved_scope, published[tab], public_url, display_value))
            append_public(published, cells, tab, rows)
            source_extensions.append({"label": "州立法机构采购程序审查", "tab": tab,
                                      "records": len(rows), "institutions": len({row["kt_id"] for row in rows})})
            summary["source_extensions"] = source_extensions
        if tab in {"T02", "T03"} and (observations := supplement.get("archive_risk_discovery")):
            rows = list(risk_observations(observations, tab, approved_scope, published[tab], public_url, display_value))
            append_public(published, cells, tab, rows)
            if rows:
                source_extensions.append({"label": "公开材料的对华风险分析", "tab": tab,
                                          "records": len(rows),
                                          "institutions": len({row["kt_id"] for row in rows})})
                summary["source_extensions"] = source_extensions
        for row in published[tab]:
            scope_collected_risk(tab, row, china_ratings)
        shown = Counter(row["kt_id"] for row in published[tab])
        for kid in sorted(approved_scope):
            cell = cells[f"{kid}/{tab}"]
            if added := cell.get("supplemental_rows"):
                cell = {**cell, "rows": cell["rows"] + added}
                if cell["status"] in {"not_applicable", "collection_gap"} or cell["rows"] == added:
                    cell["status"] = "filled_with_open_fields"
            if kid in filing_notes:
                if tab == "T10":
                    if cell["rows"] or shown[kid]:
                        raise ValueError("Nonprofit scope opinion conflicts with a published shareholder")
                    cell = {**cell, "status": "not_applicable", "focus_missing": [], "focus_partial": [],
                            "applicability": filing_notes[kid]["applicability"]}
                elif tab == "T12":
                    cell = {**cell, "filing_context": filing_notes[kid]["filing_context"]}
            summary["institutions"].setdefault(kid, {})[tab] = panel(cell, shown[kid])
            visible_tabs[kid] += int(shown[kid] > 0)
        if tab == "T01" and (official_profiles or founding):
            from archive_official_dates import fill_founding_dates
            basis = digest(f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n".encode())
            if official_profiles:
                fill_official_identity_profiles(published[tab], official_profiles, basis)
            if founding:
                fill_founding_dates(published[tab], founding, basis)

        if tab == "T01" and (roster := supplement.get("approved_roster_classifications")):
            from archive_official_dates import fill_roster_classifications
            fill_roster_classifications(published[tab], roster, approved_scope, APPROVED_IDS)

        if tab == "T01" and (purposes := supplement.get("irs_organization_purpose")):
            from archive_irs_organization_purpose import fill_irs_purposes
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            filled = fill_irs_purposes(purposes, approved_scope, published[tab], digest(basis.encode()))
            source_extensions.append({"label": "IRS 机构申报的法律设立年份及宗旨", "tab": tab,
                                      "records": filled, "institutions": filled})
            summary["source_extensions"] = source_extensions
        if tab == "T11" and (grant_terms := supplement.get("macarthur_grant_terms")):
            from archive_macarthur_grant_terms import fill_macarthur_terms
            basis = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
            enriched = fill_macarthur_terms(grant_terms, approved_scope, published[tab], digest(basis.encode()))
            source_extensions.append({"label": "基金会授予公示中的资助期限与类别", "tab": tab,
                                      "records": enriched,
                                      "institutions": len({row["kt_id"] for row in grant_terms["rows"]})})
            summary["source_extensions"] = source_extensions
        if tab == "T11" and (award_purposes := supplement.get("t11_prime_award_purposes")):
            from archive_t11_public_award_purposes import fill_prime_award_purposes
            filled = fill_prime_award_purposes(award_purposes, approved_scope, published[tab], public_url)
            source_extensions.append({"label": "美国联邦直接授予项目用途和协议签署日", "tab": tab,
                                      "records": filled,
                                      "institutions": len({row["kt_id"] for row in award_purposes["rows"]})})
            summary["source_extensions"] = source_extensions
        files[filename] = f"window.ZGCLAB_INST_{tab} = {literal(shared + published[tab])};\n"
    funding_details = federal_subgrant_rows(
        subgrants or {}, approved_scope, transactions=True,
        descriptions=supplement.get("civilian_subgrant_descriptions"),
    )
    description_rows = [row for row in funding_details if "funding_subaward_description" in row]
    if description_rows:
        source_extensions.append({"label": "财政部一级转拨申报原始项目说明", "tab": "T18",
                                  "records": len(description_rows),
                                  "institutions": len({row["kt_id"] for row in description_rows})})
        summary["source_extensions"] = source_extensions
    t11_descriptions = [row for row in published["T11"] if row.get("funding_subaward_description")]
    if t11_descriptions:
        source_extensions.append({"label": "一级转拨资助来源的原始项目说明", "tab": "T11",
                                  "records": len(t11_descriptions),
                                  "institutions": len({row["kt_id"] for row in t11_descriptions})})
        summary["source_extensions"] = source_extensions
    funding_details.extend(education_transaction(award) for award in awards)
    funding_details.extend(prime_awards)
    from archive_public_source_additions import documented_award_details, uk_procurement_contracts
    funding_details.extend(documented_award_details(
        supplement.get("documented_award_details"), approved_scope, funding_details
    ))
    funding_details.extend(education_procurement_awards(supplement.get("education_procurement_contracts"), approved_scope))
    uk_contracts = list(uk_procurement_contracts(supplement.get("uk_procurement_contracts"), approved_scope, funding_details))
    funding_details.extend(uk_contracts)
    extra = extension_tables(root, json.loads((root / "delivery.json").read_bytes())["files"],
                             approved_scope, authenticated_file, public_url, supplement,
                             funding_details=funding_details, named_sessions=named_sessions)
    if named_sessions:
        source_extensions.append({"label": "原始三表回采主办方活动和分场议程", "tab": "T20",
                                  "records": len(named_sessions),
                                  "institutions": len({kid for kid, _, _ in named_sessions})})
        summary["source_extensions"] = source_extensions
    if metadata := supplement.get("t19_metadata"):
        source_extensions.append({"label": "出版社原件的署名、期次与发布日期", "tab": "T19",
                                  "records": len(metadata["rows"]),
                                  "institutions": len({row["kt_id"] for row in metadata["rows"]})})
        summary["source_extensions"] = source_extensions
    if uk_contracts:
        keys = {(row["kt_id"], row["funding_transaction_id"]) for row in uk_contracts}
        accepted = [row for row in extra["T18"] if (row["kt_id"], row.get("funding_transaction_id")) in keys]
        if len(accepted) != len(keys):
            raise ValueError("Accepted UK contracts must enter the delivery exactly once")
        source_extensions.append({"label": "英国政府采购合同公告和付款登记", "tab": "T18", "records": len(accepted),
                                  "institutions": len({row["kt_id"] for row in accepted})})
        summary["source_extensions"] = source_extensions
    for tab, name in EXTRA_FILES.items():
        rows = extra[tab]
        shown = Counter(row["kt_id"] for row in rows)
        for kid in approved_scope:
            n = shown[kid]
            summary["institutions"][kid][tab] = {"verified": n, "shown": n, "passages": 0, "reviewed": 0,
                                                 "status": "filled" if n else "collection_gap", "missing": [], "partial": []}
            visible_tabs[kid] += int(n > 0)
        files[f"{tab}_{name}.js"] = f"window.ZGCLAB_INST_{tab} = {literal(rows)};\n"
    education_changes = [r for r in extra["T16"] if r.get("source_channel") == "机构公开合作档案"]
    if education_changes:
        source_extensions.append({"label": "机构公开教育合作沿革", "tab": "T16",
                                  "records": len(education_changes),
                                  "institutions": len({row["kt_id"] for row in education_changes})})
        summary["source_extensions"] = source_extensions
    summary["additional_tables"] = {tab: len(rows) for tab, rows in extra.items()}
    if contract_runs := supplement.get("uk_contract_pipeline_progress"):
        from archive_customer_tables import uk_contract_pipeline_progress
        summary["uk_contract_pipeline_progress"] = uk_contract_pipeline_progress(
            contract_runs, approved_scope, extra["T18"]
        )
    from archive_customer_tables import original_seed_progress
    for tab, label in (("T19", "research_seed_progress"), ("T20", "agenda_seed_progress")):
        if seed_queue := supplement.get(f"{tab.lower()}_original_seed_queue"):
            summary[label] = original_seed_progress(
                seed_queue, root, approved_scope, authenticated_file, extra[tab], tab=tab
            )
    metadata_fields = {"kt_id", "source_urls", "field_source_urls", "source_url", "roster_classification_fields", "model_risk_assessment", "risk_scope", "china_evidence_url"}
    coverage_by_field = {}
    for tab, rows in {**published, **extra}.items():
        counts = Counter()
        institutions_by_field = {}
        for row in rows:
            for field, value in row.items():
                if field not in metadata_fields and populated_business_field(value):
                    counts[field] += 1
                    institutions_by_field.setdefault(field, set()).add(row["kt_id"])
        coverage_by_field[tab] = {"rows": len(rows), "fields": dict(sorted(counts.items())),
                                  "institutions_by_field": {
                                      field: len(institutions_by_field[field]) for field in sorted(institutions_by_field)
                                  }}
        if tab in EXTRA_FILES:
            linked_rows = [
                row for row in rows
                if {"舆情表", "线索表", "社媒表"}.intersection(row.get("source_channel", "").split("、"))
            ]
            coverage_by_field[tab]["original_linked_rows"] = len(linked_rows)
            coverage_by_field[tab]["original_linked_institutions"] = len({row["kt_id"] for row in linked_rows})
    summary["field_coverage"] = coverage_by_field
    original_three = []
    for tab, rows in {**published, **extra}.items():
        mapped = [row for row in rows if row.get("source_channel")]
        for channel in ("舆情表", "线索表", "社媒表"):
            matches = [row for row in mapped if channel in row["source_channel"].split("、")]
            if matches:
                counts = Counter(row["kt_id"] for row in matches)
                mapping = {"tab": tab, "channel": channel, "rows": len(matches), "institutions": len(counts)}
                if tab in EXTRA_FILES:
                    example = min(counts, key=lambda kid: (-counts[kid], kid))
                    mapping.update(example_kt_id=example, example_rows=counts[example])
                original_three.append(mapping)
    if original_three:
        summary["original_three_mappings"] = original_three

    index_lines = []
    for line in index.splitlines():
        m = ENTRY.match(line)
        if m and int(m.group(1)) in approved_scope:
            line = re.sub(r"(?<=coverage: )\d+", str(visible_tabs[int(m.group(1))]), line, count=1)
        index_lines.append(line)
    index_body = "\n".join(index_lines) + "\n"
    files["index.js"] = index_body

    if bilingual := supplement.get("archive_bilingual"):
        from archive_bilingual import enrich
        enrich(files, bilingual)

    from archive_tag_rules import apply_tag_rules
    apply_tag_rules(files)

    if images := supplement.get("archive_public_images"):
        from archive_images import add_images
        add_images(files, images, approved_scope)

    from archive_roster_coverage import delivery_coverage
    logos = supplement.get("archive_public_images", {}).get("institutions", {})
    summary["roster_delivery_coverage"] = delivery_coverage(files, approved_scope, logos)
    files["rsi.js"] = rsi_index(index_body, summary)
    if "rsi_progress" in summary:
        for report in ("authority_catalog_trial", "epa_docket_trial", "regulatory_automation", "independent_directory_trial", "newsroom_trial", "onboarding_automation", "eu_merger_onboarding", "funding_automation"):
            summary["rsi_progress"].pop(report, None)
    files["index.js"] = index_body + SUMMARY + literal(summary) + ";\n" + files["index.js"][len(index_body):]

    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    if output.stat().st_mode & 0o077:
        raise ValueError("Archive output directory must be private (chmod 700)")
    for name, data in files.items():
        with tempfile.NamedTemporaryFile(dir=output, mode="w", encoding="utf-8", delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(output / name)
    return {"institutions": len(approved_scope), "shown": sum(len(x) for x in published.values()), "source_tables": len(sources), "additional_tables": summary["additional_tables"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, default=HERE / "data" / "institutions")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preview", action="store_true", help="Accept a verified subset for an isolated preview")
    parser.add_argument("--rsi-progress", type=Path)
    parser.add_argument("--funding-proof", type=Path)
    parser.add_argument("--funding-proof-sha256")
    parser.add_argument("--customer-tables", type=Path)
    parser.add_argument("--customer-tables-sha256")
    parser.add_argument("--federal-subgrant-observations", type=Path)
    parser.add_argument("--federal-subgrant-sha256")
    parser.add_argument("--ies-award-observations", type=Path)
    parser.add_argument("--ies-award-sha256")
    parser.add_argument("--prime-award-observations", type=Path)
    parser.add_argument("--prime-award-sha256")
    parser.add_argument("--sec-annual-observations", type=Path)
    parser.add_argument("--sec-annual-sha256")
    parser.add_argument("--gleif-observations", type=Path)
    parser.add_argument("--gleif-sha256")
    parser.add_argument("--named-project-observations", type=Path)
    parser.add_argument("--named-project-sha256")
    parser.add_argument("--agenda-observations", type=Path)
    parser.add_argument("--agenda-sha256")
    parser.add_argument("--profile-observations", type=Path)
    parser.add_argument("--profile-sha256")
    parser.add_argument("--founding-observations", type=Path)
    parser.add_argument("--founding-sha256")
    args = parser.parse_args()
    try:
        report = build(args.delivery, args.baseline, args.output, args.preview, args.rsi_progress,
                       args.funding_proof, args.funding_proof_sha256, args.customer_tables, args.customer_tables_sha256,
                       args.federal_subgrant_observations, args.federal_subgrant_sha256,
                       args.ies_award_observations, args.ies_award_sha256,
                       args.prime_award_observations, args.prime_award_sha256,
                       args.sec_annual_observations, args.sec_annual_sha256,
                       args.gleif_observations, args.gleif_sha256,
                       args.named_project_observations, args.named_project_sha256,
                       args.agenda_observations, args.agenda_sha256,
                       args.profile_observations, args.profile_sha256,
                       args.founding_observations, args.founding_sha256)
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.exit(1, f"Archive release refused: {exc}\n")
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
