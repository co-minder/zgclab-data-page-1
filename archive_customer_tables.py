"""Build additional institution views from signed source ledgers and exact originals."""
import csv
from datetime import date as calendar_date, datetime, timedelta
from hashlib import sha256
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import io
import json
import re

FILES = {
    "T16": "registration_event",
    "T17": "financial_metric",
    "T18": "funding_transaction",
    "T19": "research_output",
    "T20": "event_session",
}
METRICS = {
    "Assets": "总资产", "Liabilities": "总负债", "NetIncomeLoss": "净利润",
    "EarningsPerShareDiluted": "稀释每股收益", "OperatingIncomeLoss": "营业利润",
    "StockholdersEquity": "股东权益", "NetCashProvidedByUsedInOperatingActivities": "经营活动现金流净额",
    "RevenueFromContractWithCustomerExcludingAssessedTax": "营业收入", "Revenues": "收入",
    "InterestIncomeExpenseNet": "净利息收入",
    "RevenueFromContractWithCustomerIncludingAssessedTax": "客户合同收入（含征收税费）",
}
CIVILIAN_RESEARCH = re.compile(
    r"\b(education|schools?|learning|students?|universit(?:y|ies)|housing|labor|labour|"
    r"economy|economic|economics|productivity|tax|employment|wages?|inflation|banking|"
    r"families|child care|workforce|long.term care|social mobility|economic growth)\b", re.I
)
RESTRICTED = re.compile(
    r"\b(weapon|weapons|military|defen[cs]e|nuclear|cyber\w*|intelligence|biological|"
    r"biosecurity|pathogen|warfare|counterterrorism|attack|missile|army|navy)\b", re.I
)
PUBLIC_RESEARCH_KIND = {"research_report": "研究报告", "research_article": "研究文章",
                        "research_report_release": "研究报告发布"}
CIVILIAN_ORGS = {1001210, 1001290, 1001190, 1002550}

ORIGINAL_CHANNELS = {"reviewed_news": "舆情表", "reviewed_clue": "线索表", "reviewed_social": "社媒表"}


def extension_tables(root, sums, scope, read_signed, public_url, supplemental, *, funding_details=(), named_sessions=()):
    tables = {tab: {} for tab in FILES}
    raw_financial_periods = {}

    def add(tab, ktid, url, key, **fields):
        if type(ktid) is not int or ktid not in scope:
            raise ValueError("Additional archive row is outside the approved roster")
        url = public_url(url)
        if url:
            clean = {k: v for k, v in fields.items() if v is not None and v != ""}
            tables[tab].setdefault((ktid, *key), {"kt_id": ktid, "source_url": url, **clean})

    def observations(table):
        path = f"raw-observations/{table}.jsonl"
        return [json.loads(line) for line in read_signed(root, sums, path).splitlines()]

    for row, channels in original_mapped_rows(root, sums, read_signed, supplemental or {}, "institution_activity", "T16"):
        event = row["values"]
        add("T16", row["kt_id"], event["source_url"], ("activity", event["source_url"], event["event_title"]),
            entity=event["entity"], event_type=event["event_type"], event_title=event["event_title"],
            event_date=event.get("event_date"), announcement_date=event.get("announcement_date"),
            source_channel="、".join(channels))

    for obs in observations("statutory_registration_events"):
        d = obs["values"]
        add("T16", obs["ktid"], d["evidence_url"], (d["filing_document_number"],),
            entity=d["filed_entity_name"], event_type=d["filing_type"],
            jurisdiction=d.get("registry_jurisdiction_code"), event_date=d["filed_day"],
            effective_date=d.get("effective_day"), registration_number=d["registration_number"])

    for obs in observations("financial_filing_facts"):
        d = obs["values"]
        key = (d["accession_number"], d["concept_name"], d["fiscal_period_end"])
        raw_financial_periods.setdefault((obs["ktid"], *key), (d.get("period_kind"), d.get("period_start")))
        add("T17", obs["ktid"], d["evidence_url"], key,
            metric=METRICS.get(d["concept_name"], d["concept_name"]), value=d["fact_value"],
            unit=d["unit"], period_end=d["fiscal_period_end"], filing_type=d["form_type"])

    for obs in observations("funding_payment_disclosures"):
        d = obs["values"]
        if obs["ktid"] in CIVILIAN_ORGS:
            add("T18", obs["ktid"], d["evidence_url"], (obs["observation_key"],),
                transaction_kind={"paid_during_reporting_year": "报告期已披露付款",
                                  "approved_for_future_payment": "已批准待付",
                                  "paid_for_term_year": "任期年度已披露付款"}[d["payment_state"]],
                program=d.get("disclosed_purpose"), counterparty=d["funding_agency"],
                amount=d["disclosed_amount"], period=d["reporting_year"])

    for batch, tab, fields, key_fields in (
        ("original_funding", "T18", ("transaction_kind", "program", "counterparty", "recipient", "amount", "currency", "period", "announcement_date",
            "funding_transaction_id", "funding_amount_basis", "funding_purpose"),
         ("transaction_kind", "program", "period")),
        ("original_research", "T19", ("title", "output_type", "authors", "summary", "published_date", "publication_period",
              "summary_basis", "publication_venue"),
         ("source_url",)),
    ):
        for row, channels in original_mapped_rows(root, sums, read_signed, supplemental or {}, batch, tab):
            d = row["values"]
            key = tuple(str(d.get(field, "")).rstrip("/") for field in key_fields)
            projected = {field: d[field] for field in fields if field in d}
            source_columns = {"summary_basis", "publication_venue"} & projected.keys() if tab == "T19" else set()
            if source_columns:
                projected["field_source_urls"] = {field: d["source_url"] for field in sorted(source_columns)}
            add(tab, row["kt_id"], d["source_url"], key, source_channel="、".join(channels), **projected)

    from archive_sec_award_agreements import sec_agreement_rows
    agreements = list(sec_agreement_rows((supplemental or {}).get("sec_award_agreements"), scope))
    agreement_sources = original_source_index(root, sums, read_signed, [row for row, _ in agreements])
    for row, fields in agreements:
        channels = original_channels(agreement_sources, row)
        source = row["source_url"]
        key = ("sec_award_agreement", fields["recipient"], fields["counterparty"], fields["program"], fields["period"])
        add("T18", row["kt_id"], source, key, **fields, source_channel="、".join(channels),
            field_source_urls=dict.fromkeys(fields, source))

    for row in (supplemental or {}).get("research", {}).get("rows", []):
        values = dict(row["values"])
        url = values.pop("source_url")
        if (row["tab"] != "T19" or set(values) != {"title", "output_type", "published_date", "authors", "summary"}
                or set(row["field_evidence"]) != set(row["values"])
                or RESTRICTED.search(values["title"])):
            raise ValueError("Research output does not match its supported source mapping")
        add("T19", row["kt_id"], url, (url.rstrip("/"),), **values)

    known_titles = {(ktid, row["title"].casefold()) for (ktid, *_), row in tables["T19"].items()}
    for row in (supplemental or {}).get("crossref", {}).get("rows", []):
        d = row["values"]
        url = d["source_url"]
        date = row["publication_parts"]
        precision = row["date_precision"]
        if (row["tab"] != "T19" or set(d) != {"title", "output_type", "authors", "source_url"}
                or not row["institution_link_evidence"] or set(row["field_evidence"]) != set(d)
                or not url.startswith("https://doi.org/") or url.removeprefix("https://doi.org/") != row["doi"]
                or precision not in {"year", "month"} or len(date) != {"year": 1, "month": 2}[precision]
                or any(type(n) is not int for n in date) or not 1900 <= date[0] <= 2100
                or (precision == "month" and not 1 <= date[1] <= 12) or RESTRICTED.search(d["title"])):
            raise ValueError("Crossref original does not bind the claimed metadata")
        if (row["kt_id"], d["title"].casefold()) in known_titles:
            continue
        period = str(date[0]) + ("年" if precision == "year" else f"年{date[1]}月")
        add("T19", row["kt_id"], url, (url,), title=d["title"], authors=d["authors"],
            output_type="期刊论文" if row["kt_id"] == 1001210 else "机构研究人员署名论文",
            publication_period=period)

    for row in (supplemental or {}).get("scholarly_rss", {}).get("rows", []):
        d = row["values"]
        url = d["source_url"]
        precision = row["publication_date_precision"]
        if (row["tab"] != "T19" or not url.startswith("https://arch.astate.edu/")
                or not row["discovery_evidence"] or not row["directory_issuer_evidence"]
                or set(row["field_evidence"]) != set(d) or precision not in {"day", "year"}
                or RESTRICTED.search(re.sub(r"\bcultural intelligence\b", "", d["title"], flags=re.I))):
            raise ValueError("Scholarly feed item must bind to its official article original")
        date = d.get("published_date")
        year = row["publisher_year"]
        if type(year) is not int or not 1900 <= year <= 2100:
            raise ValueError("Scholarly feed publication year is invalid")
        if (precision == "day" and (not date or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date)
                                   or int(date[:4]) != year)) or (precision == "year" and date):
            raise ValueError("Scholarly feed date precision differs from the article original")
        add("T19", row["kt_id"], url, (url.rstrip("/"),), title=d["title"], authors=d["authors"],
            output_type="机构成果库论文", published_date=date,
            publication_period=f"{year}年" if precision == "year" else None)

    path = "source-tables/project_and_publication.csv"
    ledger = csv.DictReader(io.StringIO(read_signed(root, sums, path).decode("utf-8-sig")))
    for d in ledger:
        kind = PUBLIC_RESEARCH_KIND.get(d["kind"])
        if (int(d["ktid"]) in CIVILIAN_ORGS and kind and d["evidence_policy"] == "evidence"
                and CIVILIAN_RESEARCH.search(d["title"]) and not RESTRICTED.search(d["title"])):
            add("T19", int(d["ktid"]), d["url"], (d["url"].rstrip("/"),), title=d["title"],
                output_type=kind, published_date=d.get("published_at"))

    if supplemental:
        for row in supplemental.get("warn", {}).get("rows", []):
            d = row["values"]
            count = d["reported_affected_employees"]
            if (type(count) is not int or count < 0 or not row["source_url"].startswith("https://edd.ca.gov/")
                    or any(field not in row["field_evidence"] for field in (
                        "reported_affected_employees", "warn_notice_day", "reported_effective_day",
                        "notice_legal_employer", "california_county", "reported_notice_type"))):
                raise ValueError("Workforce notice requires exact public notice fields")
            dates = (d["warn_notice_day"], d["reported_effective_day"])
            add("T17", row["ktid"], row["source_url"], ("warn", row["source_sha256"], row["field_evidence"]["reported_affected_employees"]["pointer"]),
                metric="雇主变动公告涉及人数", value=count, unit="人", filing_type="加州 WARN 公告",
                notice_day=dates[0], reported_effective_day=dates[1], notice_area=d["california_county"],
                notice_type=d["reported_notice_type"])
        for row in supplemental.get("colorado", {}).get("observations", []):
            d = row["values"]
            add("T16", row["ktid"], row["source_url"], (d["state_charity_document_id"],),
                entity=d["state_filed_legal_name"], event_type="慈善宗旨申报", jurisdiction="美国科罗拉多州",
                event_date=d["state_charity_purpose_filed_at"].split("T")[0],
                registration_number=d["state_charity_entity_id"])
        fac = supplemental.get("fac")
        if fac:
            for row in fac["rows"]:
                d = row["values"]
                add("T18", row["ktid"], row["source_url"], (d["report_id"], d["audit_award_reference"]),
                    transaction_kind="审计支出", program=d["audit_program_name"],
                    counterparty=d.get("pass_through_entity_name"),
                    amount=d["audited_amount_expended_usd"], currency="USD",
                    period=d["audit_fiscal_period_start"] + " 至 " + d["audit_fiscal_period_end"])
        for row in supplemental.get("sessions", []):
            keys = ("event_name", "session_name", "session_date", "start_time", "end_time")
            d = {k: row[k] for k in keys}
            add("T20", row["kt_id"], row["source_url"], tuple(d.values()), **d)
    for row, channels in original_mapped_rows(root, sums, read_signed, supplemental or {}, "original_sessions", "T20"):
        d = row["values"]
        keys = ("event_name", "session_name", "session_date", "start_time", "end_time")
        values = {k: d.get(k) for k in keys}
        clock = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
        day = calendar_date.fromisoformat(d["session_date"])
        if (day.isoformat() != d["session_date"] or not clock.fullmatch(d["start_time"])
                or (d.get("end_time") and (not clock.fullmatch(d["end_time"])
                                        or d["end_time"] <= d["start_time"]))
                or not {"event_name","session_name","session_date","start_time"} <= row["field_evidence"].keys()
                or (d.get("end_time") and "end_time" not in row["field_evidence"])):
            raise ValueError("Agenda fields must reflect explicitly scheduled session times")
        add("T20", row["kt_id"], d["source_url"], tuple(values.values()), **values,
            time_basis="主办方原定议程", source_channel="、".join(channels))
    from archive_csrc_market_approvals import csrc_approvals
    from archive_sec_annual import sec_annual_metrics
    from archive_source_catalogs import audited_metrics, governance_events, irs_form990_metrics, legal_registration_events, repository_outputs
    details = (("T16", governance_events((supplemental or {}).get("issuer_governance", {}))),
               ("T16", legal_registration_events((supplemental or {}).get("public_legal_registrations"), public_url)),
               ("T16", csrc_approvals((supplemental or {}).get("csrc_financial_market_approvals"), scope,
                                      tables["T16"].values(), tab="T16")),
               ("T17", audited_metrics((supplemental or {}).get("audited_financials", {}), tables["T17"].values())),
               ("T19", repository_outputs((supplemental or {}).get("repository_catalog"), tables["T19"].values(), RESTRICTED)))
    for tab, rows in details:
        for kid, url, key, values in rows:
            add(tab, kid, url, key, **values)
    for kid, url, values in civic_research_rows((supplemental or {}).get("civic_research", {}), public_url):
        add("T19", kid, url, (url.rstrip("/"),), **values)
    known_publications = {(row["kt_id"], row["source_url"].rstrip("/")) for row in tables["T19"].values()}
    for group in (supplemental or {}).get("discovered_research", {}).get("catalogs", []):
        for kid, url, values in discovered_research_rows(group, public_url):
            key = (kid, url.rstrip("/"))
            if key not in known_publications:
                add("T19", kid, url, (key[1],), **values)
                known_publications.add(key)
    from archive_t19_public_metadata import apply_research_metadata
    apply_research_metadata(tables["T19"].values(), (supplemental or {}).get("t19_metadata"), public_url)
    apply_research_abstracts(tables["T19"].values(), (supplemental or {}).get("research_abstracts", {}), public_url)
    apply_research_translations(tables["T19"].values(), (supplemental or {}).get("research_translations", {}))
    for group in ("issuer_agenda", "issuer_session_transcripts", "historical_investor_agendas",
                  "public_forum_agendas", "first_party_business_sessions"):
        for kid, url, values in official_session_rows((supplemental or {}).get(group, {}), public_url):
            add("T20", kid, url, tuple(values[k] for k in ("event_name", "session_name", "session_date", "start_time")), **values)

    from archive_t20_agenda_timezones import apply_agenda_timezone_fills
    apply_agenda_timezone_fills(
        tables["T20"].values(), (supplemental or {}).get("official_t20_agenda_timezone_fills"), public_url
    )

    existing = {(row["kt_id"], row["source_url"], row.get("session_name"), row.get("session_date"))
                for row in tables["T20"].values()}
    for kid, values, channels in named_sessions:
        details = values.copy()
        url = details.pop("source_url")
        identity = kid, url, details["session_name"], details["session_date"]
        if identity not in existing:
            add("T20", kid, url, ("named_agenda", *identity[1:]), **details,
                source_channel="、".join(ORIGINAL_CHANNELS[channel] for channel in channels),
                field_source_urls=dict.fromkeys(details, url))
            existing.add(identity)

    annuals = [(supplemental or {}).get("sec_annual"), *(supplemental or {}).get("additional_sec_annual", [])]
    for group in annuals:
        for kid, url, key, values in sec_annual_metrics(group, tables["T17"].values(), METRICS):
            add("T17", kid, url, ("sec_annual", *key), **values)
    for kid, url, key, values in irs_form990_metrics(
        (supplemental or {}).get("irs_form990_financial"), tables["T17"].values()
    ):
        add("T17", kid, url, ("irs_form990", *key), **values)
    from archive_source_catalogs import issuer_financing_announcements, omb_historical_aggregates
    for kid, url, key, values in omb_historical_aggregates((supplemental or {}).get("omb_historical_aggregates"), public_url):
        if kid in scope:
            add("T17", kid, url, ("omb_history", *key), **values)
    for kid, url, key, values in issuer_financing_announcements(
        (supplemental or {}).get("issuer_financing_announcements"), public_url
    ):
        if kid in scope:
            add("T17", kid, url, ("issuer_financing", *key), **values)
    official_financial = tuple(tables["T17"].items())
    for row, channels in original_mapped_rows(root, sums, read_signed, supplemental or {}, "original_financial", "T17"):
        d = row["values"]
        source = public_url(d["source_url"])
        if not source:
            continue
        matches = [
            existing for key, existing in official_financial
            if same_financial_fact(existing, row["kt_id"], d, source, raw_financial_periods.get(key, (None, None)))
        ]
        if len(matches) == 1:
            existing = matches[0]
            source_channels = filter(None, existing.get("source_channel", "").split("、"))
            existing["source_channel"] = "、".join(dict.fromkeys((*source_channels, *channels)))
            links = [public_url(ref["url"]) for ref in row["original_sources"]]
            existing["source_urls"] = list(dict.fromkeys(filter(None, (
                existing["source_url"], *existing.get("source_urls", []), source, *links,
            ))))
            continue
        fields = ("metric", "value", "unit", "period_end", "filing_type", "announcement_date", "period_kind",
                  "period_start", "financial_statement_scope", "budget_entity_scope")
        values = {key: d[key] for key in fields if key in d}
        key = tuple(str(d.get(field, "")).rstrip("/") for field in ("metric", "period_end", "period_kind"))
        values.update(reconciled_quarter_evidence(d, row["field_evidence"].get("unit"), public_url))
        detail_sources = values.get("field_source_urls", {}).copy()
        for field in ("period_start", "financial_statement_scope"):
            evidence = row["field_evidence"].get(field)
            if field in values and isinstance(evidence, dict):
                if url := public_url(evidence.get("source_url")):
                    detail_sources[field] = url
        if detail_sources:
            values["field_source_urls"] = detail_sources
        add("T17", row["kt_id"], source, key, source_channel="、".join(channels), **values)
    from archive_t17_catalog_facts import official_catalog_quarter_facts
    for kid, url, key, values in official_catalog_quarter_facts(
        (supplemental or {}).get("official_catalog_quarter_facts"), scope, tables["T17"].values(), public_url
    ):
        add("T17", kid, url, ("official_catalog_quarter", *key), **values)
    from archive_education_history import education_history_rows
    for row in education_history_rows(
        (supplemental or {}).get("official_archived_education_arrangements"), "T16", scope,
        tables["T16"].values(), public_url,
    ):
        details = dict(row)
        kid, source = details.pop("kt_id"), details.pop("source_url")
        add("T16", kid, source, ("education_history", source), **details)
    for index, row in enumerate(funding_details):
        details = dict(row)
        kid, source = details.pop("kt_id"), details.pop("source_url")
        add("T18", kid, source, ("official_funding", index), **details)
    return {tab: [row for _, row in sorted(data.items(), key=lambda item: (item[0][0], str(item[0][1:]))) ]
            for tab, data in tables.items()}



def reconciled_quarter_evidence(values, receipt, public_url):
    if not receipt or receipt.get("basis") != "filed_full_year_minus_same_start_filed_nine_months_matches_issuer_quarter":
        return {}

    source = public_url(receipt["source_url"])
    annual, interim = receipt["annual"], receipt["nine_months"]
    prior_end = calendar_date.fromisoformat(interim["end"])
    required_fields = (values["period_start"], values["period_end"])
    if (not source or not re.fullmatch(r"https://data[.]sec[.]gov/api/xbrl/companyfacts/CIK[0-9]{10}[.]json", source)
            or not re.fullmatch(r"[a-f0-9]{64}", receipt["source_sha256"])
            or receipt["pointer"] != "/facts/us-gaap/RevenueFromContractWithCustomerExcludingAssessedTax/units/USD"
            or (annual["form"], annual["fp"], interim["form"], interim["fp"]) != ("10-K", "FY", "10-Q", "Q3")
            or (annual["fy"], annual["start"]) != (interim["fy"], interim["start"])
            or not annual["start"] < interim["end"] < annual["end"]
            or ((prior_end + timedelta(days=1)).isoformat(), annual["end"]) != required_fields
            or (receipt["period_start"], receipt["period_end"]) != required_fields
            or values["unit"] != "USD" or values["period_kind"] != "quarter"
            or receipt["reconciled_usd"] != values["value"]
            or annual["val"] - interim["val"] != values["value"]):
        raise ValueError("Quarter currency reconciliation differs from the issuer and statutory filings")

    label = "同财年 SEC 美元全年累计收入减前九个月，与发行人季度值一致"
    return {"fiscal_currency_basis": label,
            "field_source_urls": {"unit": source, "fiscal_currency_basis": source}}


def same_financial_fact(existing, ktid, candidate, source, raw_period):
    if existing["kt_id"] != ktid or any(
            existing.get(field) != candidate[field] for field in ("metric", "value", "unit", "period_end")):
        return False
    raw_kind, raw_start = raw_period
    period_kind = existing.get("period_kind") or raw_kind
    if not period_kind or period_kind != candidate.get("period_kind"):
        return False
    existing_start = (existing.get("period_start") or existing.get("sec_period_start")
                      or existing.get("irs_period_start") or raw_start)
    candidate_start = candidate.get("period_start")
    if existing_start or candidate_start:
        if existing_start != candidate_start:
            return False
    elif period_kind == "duration" and existing["source_url"] != source:
        return False
    scope_fields = ("financial_statement_scope", "budget_entity_scope")
    original_scope = tuple(candidate.get(field) for field in scope_fields)
    official_scope = tuple(existing.get(field) for field in scope_fields)
    if any(original_scope) or any(official_scope):
        return original_scope == official_scope
    return existing["source_url"] == source


def civic_research_rows(group, public_url):
    if group and group.get("schema") != "zgclab.archive-civic-t19-native-pilot.v1":
        raise ValueError("Unsupported civic research source format")
    for row in group.get("rows", []):
        values = dict(row["values"])
        evidence = row["field_evidence"]
        url = values.pop("source_url")
        dates = {"published_date", "updated_date"}.intersection(values)
        if (row["_target_tab"] != "T19" or row["table"] != "research_publications"
                or url != row["source_url"] or not public_url(url)
                or not {"title", "output_type", "summary"} <= values.keys()
                or not values.keys() <= {"title", "output_type", "summary", "authors", "published_date", "updated_date"}
                or not values.keys() <= evidence.keys()
                or RESTRICTED.search(values["title"])):
            raise ValueError("Civic publication fields do not match their source observations")
        for key in dates:
            label = {"published_date": "Published", "updated_date": "Updated"}[key]
            if evidence[key]["label"]["quote"] != label or calendar_date.fromisoformat(values[key]).isoformat() != values[key]:
                raise ValueError("Civic publication date must retain the publisher's date label")
        values["field_source_urls"] = {key: url for key in values}
        yield int(row["ktid"]), url, values


def discovered_research_rows(group, public_url):
    if group["schema"] not in {"zgclab.t19-openai-catalog-pilot.v1", "zgclab.t19-publisher-catalog.v1"}:
        raise ValueError("Unsupported official research catalog format")
    identity = group["identity"]
    homepage = public_url(identity["official_website"])
    kid = identity["ktid"]
    if not homepage or not identity["source_ids"] or not re.fullmatch(r"[a-f0-9]{64}", group["capture_manifest_sha256"]):
        raise ValueError("Research catalog is missing its approved website or archived source")
    authority = urlsplit(homepage).netloc
    for row in group["rows"]:
        values = dict(row["values"])
        url = values.pop("source_url")
        evidence = row["field_evidence"]
        catalog = row["discovery_evidence"]
        if (row["ktid"] != kid or row["_target_tab"] != "T19" or row["table"] != "research_publications"
                or url != row["source_url"] or catalog["quote"] != url
                or not public_url(url) or not public_url(catalog["source_url"])
                or any(urlsplit(value).netloc != authority for value in (url, catalog["source_url"]))
                or not catalog["pointer"] or not re.fullmatch(r"[a-f0-9]{64}", catalog["source_sha256"])
                or not {"title", "output_type"} <= values.keys()
                or not values.keys() <= {"title", "output_type", "summary", "authors", "published_date"}
                or not values.keys() <= evidence.keys() or RESTRICTED.search(values["title"])):
            raise ValueError("Research catalog row does not match its institution or official work")
        source_fields = values.keys() - {"output_type"}
        if any(evidence[key]["source_url"] != url or not evidence[key]["pointer"]
               or evidence[key]["source_sha256"] != row["source_sha256"] for key in source_fields):
            raise ValueError("Research work fields require locatable references to the same original")
        if "published_date" in values:
            date = values.pop("published_date")
            if (evidence["published_date"]["date_basis"] != "publisher article header"
                    or calendar_date.fromisoformat(date).isoformat() != date):
                raise ValueError("Research work date requires an explicit original page heading")
            date_ref = evidence["published_date"]
            if date_ref.get("date_label") == "Published on":
                literal = date_ref["quote"].removeprefix("Published on ")
                if datetime.strptime(literal, "%m-%d-%Y").date().isoformat() != date:
                    raise ValueError("Publisher's explicit posting date differs from the article header")
                values["published_date"] = date
            else:
                values["publisher_date"] = date
        if evidence.get("summary", {}).get("summary_basis") == "publisher opening excerpt":
            values["summary_basis"] = "出版方开篇节选"
        values["field_source_urls"] = {key: url for key in values if key != "output_type"}
        yield kid, url, values


def apply_research_abstracts(rows, group, public_url):
    if not group:
        return
    if group["schema"] != "zgclab.t19-publisher-abstract-excerpts.v1":
        raise ValueError("Unsupported publisher abstract bundle")
    indexed = {(row["kt_id"], row["source_url"]): row for row in rows if not row.get("summary")}
    for receipt in group["rows"]:
        row = indexed.pop((receipt["ktid"], receipt["source_url"]), None)
        excerpt = receipt["summary"]
        source = public_url(receipt["abstract_url"])
        if (row is None or receipt["title"] != row["title"] or not isinstance(excerpt, str)
                or not 0 < len(excerpt.split()) <= 18 or not source or not receipt["pointer"]
                or not re.fullmatch(r"[a-f0-9]{64}", receipt["source_sha256"])):
            raise ValueError("Publisher abstract does not bind to the existing research work")
        row["summary"] = excerpt
        row.setdefault("field_source_urls", {})["summary"] = source
        if basis := receipt.get("summary_basis"):
            if basis not in {"出版方摘要节选", "出版方正文节选", "论文开篇节选（OCR）"}:
                raise ValueError("Unexpected research summary source label")
            row["summary_basis"] = basis
            row["field_source_urls"]["summary_basis"] = source


def apply_research_translations(rows, group):
    if not group:
        return
    if group["schema"] != "zgclab.t19-abstract-translations.v1":
        raise ValueError("Unsupported research translation bundle")
    indexed = {(row["kt_id"], row["source_url"]): row for row in rows if row.get("summary")}
    for receipt in group["rows"]:
        row = indexed.pop((receipt["ktid"], receipt["source_url"]), None)
        translation = receipt["summary_zh"]
        if (row is None or sha256(row["summary"].encode()).hexdigest() != receipt["abstract_sha256"]
                or not isinstance(translation, str) or len(translation) > 1500
                or not re.search(r"[\u4e00-\u9fff]", translation)):
            raise ValueError("Research translation does not bind to the published source abstract")
        row["summary_zh"] = translation


def official_session_rows(group, public_url):
    if group and group.get("schema") != "official_event_session_custody/v1":
        raise ValueError("Unsupported official session source format")
    sources = {(src["sha256"], src["url"]) for src in group.get("sources", [])}
    required = {"event_name", "session_name", "session_date", "start_time", "session_timezone", "time_basis"}
    clock = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
    for row in group.get("rows", []):
        values = {key: value for key, value in row["values"].items() if value is not None}
        url = values.pop("source_url")
        evidence = row["field_evidence"]
        if (row["tab"] != "T20" or not public_url(url) or not required <= values.keys()
                or not values.keys() <= required | {"end_time"} or not values.keys() <= evidence.keys()
                or any(not public_url(ref["source_url"]) or (ref["source_sha256"], ref["source_url"]) not in sources
                       or not ref["pointer"] for ref in evidence.values())
                or RESTRICTED.search(values["session_name"])
                or calendar_date.fromisoformat(values["session_date"]).isoformat() != values["session_date"]
                or not clock.fullmatch(values["start_time"])
                or ("end_time" in values and (not clock.fullmatch(values["end_time"])
                                               or values["end_time"] <= values["start_time"]))):
            raise ValueError("Official session must retain the source clock and field references")
        ZoneInfo(values["session_timezone"])
        values["field_source_urls"] = {key: evidence[key]["source_url"] for key in values}
        yield int(row["kt_id"]), url, values


def original_mapped_rows(root, sums, read_signed, supplement, batch, tab):
    candidates = supplement.get(batch, {}).get("rows", [])
    if not candidates:
        return
    originals = original_source_index(root, sums, read_signed, candidates)
    for row in candidates:
        event = row["values"]
        required = {"T16": ("entity", "event_title", "event_type"),
                    "T17": ("metric", "value", "unit", "period_end", "filing_type"),
                    "T18": ("transaction_kind", "program", "amount", "currency", "period"),
                    "T19": ("title", "output_type"),
                    "T20": ("event_name", "session_name", "session_date", "start_time")}
        if (not row["original_sources"] or row.get("tab") != tab or not row.get("field_evidence")
                or any(event.get(k) is None or event[k] == "" for k in (*required[tab], "source_url"))
                or RESTRICTED.search(event.get("event_title") or event.get("title") or event.get("program") or event.get("session_name") or "")):
            raise ValueError("Published row must bind its expected public original fields")
        yield row, original_channels(originals, row)


def original_source_index(root, sums, read_signed, candidates):
    names = {ref["dataset"] for row in candidates for ref in row["original_sources"]}
    if not names <= ORIGINAL_CHANNELS.keys():
        raise ValueError("Unknown original table for institution activity")
    originals = {}
    for name in names:
        path = f"source-tables/{name}.csv"
        csv_rows = csv.DictReader(io.StringIO(read_signed(root, sums, path).decode("utf-8-sig")))
        originals[name] = {(int(row["ktid"]), row["source_id"]): row["url"] for row in csv_rows}
    return originals


def original_channels(originals, row):
    channels = set()
    for ref in row["original_sources"]:
        if originals[ref["dataset"]].get((row["kt_id"], ref["source_id"])) != ref["url"]:
            raise ValueError("Record no longer matches its original table entry")
        channels.add(ORIGINAL_CHANNELS[ref["dataset"]])
    if not channels:
        raise ValueError("Record requires at least one original table entry")
    return sorted(channels)


def read_supplement(path, checksum):
    if path is None and checksum is None:
        return None
    if path is None or not checksum or not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise ValueError("Additional source bundle requires its SHA-256 digest")
    data = path.read_bytes()
    if sha256(data).hexdigest() != checksum:
        raise ValueError("Additional source bundle changed")
    return json.loads(data)


def original_seed_progress(queue, root, scope, read_signed, published, *, tab="T19"):
    """Reconcile an original-table queue with the published records of the same tab."""
    title_field = {"T19": "title", "T20": "event_name"}[tab]
    manifest = (root / "delivery.json").read_bytes()
    sums = json.loads(manifest)["files"]
    if (queue["schema"] != f"{tab.lower()}_seed_queue_v1" or queue["target"] != tab
            or queue["delivery_sha256"] != sha256(manifest).hexdigest()
            or queue["delivered_institutions"] != len(scope)
            or not 0 <= queue["institutions_with_official_hosts"] <= len(scope)
            or set(queue["inputs"]) != set(ORIGINAL_CHANNELS)):
        raise ValueError(f"{tab} seed queue does not match the verified original inputs")

    def url_key(url):
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.port or parsed.username:
            raise ValueError(f"{tab} candidate requires a public HTTPS URL")
        return parsed.hostname.removeprefix("www."), parsed.path.rstrip("/")

    def title_key(title):
        return tuple(re.findall(r"[a-z0-9]+", title.casefold()))

    originals = {}
    for name in sorted(ORIGINAL_CHANNELS):
        relative = f"source-tables/{name}.csv"
        inputs = queue["inputs"][name]
        archived = list(csv.DictReader(io.StringIO(read_signed(root, sums, relative).decode("utf-8-sig"))))
        if inputs["sha256"] != sums[relative] or inputs["normalized_rows"] != len(archived):
            raise ValueError(f"{tab} seed queue input differs from its signed table")
        originals[name] = {(int(row["ktid"]), row["source_id"]): row for row in archived}
    url_index = {(row["kt_id"], urlsplit(row["source_url"]).hostname.removeprefix("www."),
                  urlsplit(row["source_url"]).path.rstrip("/")) for row in published if row.get("source_url")}
    title_index = {(row["kt_id"], title_key(row[title_field])) for row in published}
    seen = set()
    next_ids = set()
    pending = 0
    hits = {name: set() for name in originals}
    for seed in queue["seeds"]:
        kid, url = seed["kt_id"], seed["candidate_url"]
        key = kid, *url_key(url)
        if (kid not in scope or key in seen or not seed["provenance"]
                or seed["verification_state"] != "pending_publisher_verification"):
            raise ValueError(f"{tab} candidate is duplicated, outside scope or has the wrong state")
        seen.add(key)
        for ref in seed["provenance"]:
            name = ref["dataset"]
            row = originals[name].get((kid, ref["source_id"]))
            matched_url = ref["publisher_url_seen"]
            if (not row or row["locator"] != ref["locator"] or url_key(matched_url) != key[1:]
                    or ref["binding"] == "direct_url" and url_key(row["url"]) != key[1:]
                    or ref["binding"] == "explicit_text_link" and matched_url not in row["text"]
                    or ref["binding"] not in {"direct_url", "explicit_text_link"}):
                raise ValueError(f"{tab} candidate does not resolve to its signed source row")
            hits[name].add((kid, ref["source_id"]))
        if key not in url_index and (kid, title_key(key[2].rsplit("/", 1)[-1])) not in title_index:
            pending += 1
            next_ids.add(kid)
    return {"institutions": len(scope), "candidates": len(seen), "pending": pending,
            "pending_institutions": len(next_ids), "existing_records": len(published),
            "inputs": [{"label": ORIGINAL_CHANNELS[name], "rows": queue["inputs"][name]["normalized_rows"],
                        "linked_rows": len(hits[name])} for name in ORIGINAL_CHANNELS]}


def uk_contract_pipeline_progress(runs, scope, published):
    """Expose the scope of the pipeline test and its overlap with the archive."""
    labels = {"archived_cohort": "多机构原件重放", "fresh_online": "零缓存线上采集"}
    deployed = {(row["kt_id"], row.get("funding_transaction_id")) for row in published}
    if {run["kind"] for run in runs} != set(labels) or len(runs) != len(labels):
        raise ValueError("Contract pipeline proof needs both measured runs")
    result = []
    for run in runs:
        count, notices = run["institutions"], run["notices"]
        projected = run["projected"]
        keys = {(row["kt_id"], row["transaction"]) for row in projected}
        if (type(count) is not int or not 1 <= count <= len(scope)
                or type(notices) is not int or not 0 <= notices <= count * 20
                or len(keys) != len(projected) or len({kid for kid, _ in keys}) > count
                or any(type(kid) is not int or kid not in scope or
                       not re.fullmatch(r"ocds-h6vhtk-[a-f0-9]{6}/[a-zA-Z0-9_-]+", transaction)
                       for kid, transaction in keys)):
            raise ValueError("Contract pipeline run proof differs from its scoped inputs")
        result.append({"mode": labels[run["kind"]], "institutions": count, "notices": notices,
                       "projected": len(keys), "already_listed": len(keys & deployed)})
    return result
