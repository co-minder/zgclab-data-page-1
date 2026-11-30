"""Translate scoped audit and publication evidence into customer tables."""

from datetime import date
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url


def audited_metrics(group, existing):
    seen = {(r["kt_id"], r["metric"], r.get("period_end"), r.get("period_kind")) for r in existing}
    for row in group.get("rows", ()):
        kid, values, source = int(row["kt_id"]), row["values"], row["source_fields"]
        evidence = row["field_evidence"]
        day, kind, scale = values["period_end"], values["period_kind"], source["printed_scale"]
        raw = source["raw_amount"]
        key = (kid, values["metric"], day, kind)
        required = {"metric", "value", "unit", "period_end", "filing_type", "period_kind", "source_url"}
        if (row["tab"] != "T17" or values.keys() != required or evidence.keys() != required
                or values["unit"] != "USD" or type(values["value"]) is not int or type(scale) is not int
                or scale not in {1, 1000} or scale != source["amount_precision_usd"]
                or kind not in {"instant", "duration"} or kind != source["target_period_semantics"]
                or date.fromisoformat(day).isoformat() != day or key in seen
                or not re.fullmatch(r"(?:[0-9,]+|\([0-9,]+\))", raw) or not source["entity_scope"]):
            raise ValueError("Audit metric must preserve a distinct report period, scope and original unit")
        number = int(raw.strip("()").replace(",", "")) * (-1 if raw.startswith("(") else 1)
        if number * scale != values["value"]:
            raise ValueError("Audit printed amount and display unit do not agree")
        links = {}
        for field, refs in evidence.items():
            if not refs:
                raise ValueError("Audit fact needs field-level evidence")
            for ref in refs:
                evidence_url(ref)
            receipt = next((ref for ref in refs if ref.get("source_url") == values["source_url"]
                            and type(ref.get("page")) is int and ref["page"] > 0), None)
            if receipt is None and field != "source_url":
                raise ValueError(f"Audit field {field} needs a PDF page")
            links[field] = f"{values['source_url']}#page={receipt['page']}" if receipt else values["source_url"]
        links.update(audited_printed_amount=links["value"], financial_statement_scope=links["metric"])
        seen.add(key)
        yield kid, values["source_url"], key[1:], {
            **{k: v for k, v in values.items() if k != "source_url"},
            "audited_printed_amount": f"{raw}{' 千美元' if scale == 1000 else ' 美元'}",
            "financial_statement_scope": source["entity_scope"],
            "source_channel": "独立审计财报",
            "field_source_urls": links,
        }


def repository_outputs(group, existing, restricted):
    if not group:
        return
    baseline_rows = group["baseline"]["rows"]
    if (group["schema"] != "zgclab.t19-repository-catalog-pilot.v1"
            or type(baseline_rows) is not int or not 0 <= baseline_rows <= len(existing)):
        raise ValueError("Research observations require their catalog baseline")
    def title_key(title):
        return re.sub(r"\W+", "", title.casefold())

    titles = {(r["kt_id"], title_key(r["title"])) for r in existing}
    urls = {(r["kt_id"], r["source_url"].rstrip("/")) for r in existing}
    dois = {(r["kt_id"], r["doi"].casefold()) for r in existing if r.get("doi")}
    for row in group["records"]:
        data, source, evidence = row["fields"], row["source"], row["field_evidence"]
        kid, url, title = int(data["kt_id"]), data["source_url"], data["title"]
        parsed = urlsplit(url)
        title_identity, url_identity = (kid, title_key(title)), (kid, url.rstrip("/"))
        if (parsed.scheme != "https" or parsed.hostname not in {"arch.astate.edu", "research.ibm.com"}
                or source["url"] != url or not re.fullmatch(r"[a-f0-9]{64}", source["sha256"])
                or not evidence.get("title") or not evidence.get("authors") or not (evidence.get("affiliation") or evidence.get("institution_affiliation_pointers"))
                or not evidence.get("abstract") or title_identity in titles or url_identity in urls
                or not title or restricted.search(title)):
            raise ValueError("Repository result requires distinct title and original affiliation evidence")
        precision, period, day = data["date_precision"], data.get("publication_period"), data.get("published_date")
        if precision == "day":
            if period or date.fromisoformat(day).isoformat() != day or not evidence.get("published_date"):
                raise ValueError("Repository publication day needs exact source precision")
        elif day or not evidence.get("publication_period") or not (
                (precision == "year" and re.fullmatch(r"\d{4}", period or ""))
                or (precision == "month" and re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", period or ""))):
            raise ValueError("Repository publication period must preserve year or month precision")
        summary = data["abstract_excerpt"]
        if not summary or len(summary.split()) > 25 or not data["authors"]:
            raise ValueError("Research display requires a bounded original abstract excerpt and author")
        output = {k: data[k] for k in ("title", "output_type", "authors", "publication_venue", "source_channel")}
        links = {"title": url, "authors": url, "summary": url, "publication_venue": url,
                 "published_date" if day else "publication_period": url}
        if doi := data.get("doi"):
            doi_key = (kid, doi.casefold())
            if doi_key in dois or not re.fullmatch(r"10\.\d{4,9}/[A-Za-z0-9;()/_.:-]+", doi):
                raise ValueError("Research DOI is a duplicate or malformed")
            dois.add(doi_key)
            output["doi"] = doi
            links["doi"] = f"https://doi.org/{doi}"
        output.update(published_date=day, publication_period=period, summary=summary, field_source_urls=links)
        titles.add(title_identity)
        urls.add(url_identity)
        yield kid, url, (url_identity[1],), output


def governance_events(group):
    for row in group.get("rows", ()):
        data, receipts = row["fields"], row["field_evidence"]
        url = data["source_url"]
        day, filed = data["event_date"], data["filing_date"]
        accession = data["accession_number"]
        required = {"event_date", "filing_date", "filing_form", "filing_report_date", "accession_number",
                    "legal_entity_name", "governance_changes", "effective_date_basis", "source_url"}
        if (row["tab"] != "T16" or data["event_type"] != "corporate_bylaw_amendment"
                or not required <= data.keys() or not required <= receipts.keys()
                or any(not receipts[name] for name in required)
                or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
                or data["filing_form"] not in {"8-K", "10-Q", "10-K"}
                or any(date.fromisoformat(value).isoformat() != value
                       for value in (day, filed, data["filing_report_date"]))
                or urlsplit(url).hostname not in {"www.intc.com", "www.ibm.com"}
                or not re.fullmatch(r"[a-f0-9]{64}", row["source_sha256"])):
            raise ValueError("Governance event must preserve the issuer filing and its distinct dates")
        yield int(row["ktid"]), url, ("issuer_bylaws", accession), {
            "entity": data["legal_entity_name"],
            "event_type": "内部章程修订",
            "event_title": "章程修订",
            "event_date": day,
            "effective_date": day,
            "governance_filed_day": filed,
            "governance_report_day": data["filing_report_date"],
            "governance_form": data["filing_form"],
            "governance_changes": data["governance_changes"],
            "source_channel": "发行人法定申报文件",
            "field_source_urls": {name: url for name in (
                "entity", "event_title", "event_date", "effective_date", "governance_filed_day",
                "governance_report_day", "governance_form", "governance_changes")},
        }


def irs_form990_metrics(group, existing):
    """Project Form 990 single-filer totals with period and archive-member provenance."""
    if not group:
        return
    if group["schema"] != "zgclab.irs-form990-financial-overlay.v1":
        raise ValueError("Unsupported IRS financial source format")
    instant = {"TotalAssetsEOYAmt", "TotalLiabilitiesEOYAmt", "NetAssetsOrFundBalancesEOYAmt"}
    duration = {"CYTotalRevenueAmt", "CYTotalExpensesAmt", "CYContributionsGrantsAmt",
                "CYProgramServiceRevenueAmt", "CYRevenuesLessExpensesAmt"}
    seen = {(r["kt_id"], r["metric"], r.get("period_end"), r.get("period_kind")) for r in existing}
    for row in group["rows"]:
        kid, fields, refs = row["kt_id"], row["values"], row["field_evidence"]
        url, tag = fields["source_url"], row["tag"]
        start, end = fields["tax_period_start"], fields["tax_period_end"]
        amount, kind = fields["amount"], fields["period_kind"]
        key = kid, fields["metric"], end, kind
        parts = urlsplit(url)
        if (row["tab"] != "T17" or type(kid) is not int or key in seen
                or parts.scheme != "https" or parts.netloc != "apps.irs.gov" or parts.query
                or not re.fullmatch(r"/pub/epostcard/990/xml/\d{4}/[A-Z0-9_]+\.zip", parts.path)
                or parts.fragment != fields["archive_member"]
                or not re.fullmatch(r"\d+_public\.xml", parts.fragment)
                or type(amount) is not int or not (tag in instant and kind == "instant" or tag in duration and kind == "duration")
                or not 350 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 380
                or evidence_url(refs["amount"]) != url or not refs["amount"]["pointer"].endswith("/irs:" + tag)
                or refs["amount"]["quote"] != str(amount) or refs["start"]["quote"] != start or refs["end"]["quote"] != end
                or refs["form"]["quote"] != "990" or refs["single_filer"]["quote"] not in {"false", "0"}
                or len({ref["source_sha256"] for ref in refs.values()}) != 1
                or any(evidence_url(ref) != url for ref in refs.values())):
            raise ValueError("IRS financial metrics must map to an exact IRS return field")
        seen.add(key)
        projected = {"metric":fields["metric"], "value":amount, "unit":"USD", "period_end":end,
                     "period_kind":kind, "filing_type":"IRS Form 990", "source_channel":"IRS 非营利年度申报",
                     "financial_statement_scope":"申报法人汇总", "irs_period_start":start,
                     "irs_return_member":parts.fragment}
        yield kid, url, key[1:], {**projected, "field_source_urls": dict.fromkeys(projected, url)}


def reported_endowment_totals(group, approved, existing):
    """Display entity-level Schedule D amounts without relabeling named funds."""
    if not group:
        return
    if group["schema"] != "zgclab.irs-schedule-d-endowment-totals.v1":
        raise ValueError("Unsupported IRS endowment return format")
    seen = set()
    for item in group["rows"]:
        kid, close, url = (item[key] for key in ("kt_id", "period_end", "source_url"))
        head = item["field_evidence"]
        history = item["history"]
        offsets = [entry["relative_period"] for entry in history]
        old = [r for r in existing if r["kt_id"] == kid and r.get("endowment_reporting_period_end") == close
               and r.get("source_url") == url]
        parts = urlsplit(url)
        if (kid not in approved or (kid, close) in seen or len(old) > 1
                or date.fromisoformat(close).isoformat() != close or head["period_end"]["quote"] != close
                or parts.scheme != "https" or parts.netloc != "apps.irs.gov"
                or not re.fullmatch(r"/pub/epostcard/990/xml/\d{4}/[A-Z0-9_]+\.zip", parts.path)
                or not re.fullmatch(r"\d+_public\.xml", parts.fragment)
                or evidence_url(head["period_end"]) != url or evidence_url(head["filer_ein"]) != url
                or not item["filer"] or not offsets or offsets[0] != 0
                or offsets != sorted(set(offsets)) or any(type(i) is not int or i not in range(5) for i in offsets)):
            raise ValueError("Endowment history must match a unique official return and original relative years")
        values = []
        for entry in history:
            offset, amount, ref = (entry[key] for key in ("relative_period","closing_balance_usd","evidence"))
            locator = "CYEndwmtFundGrp" if offset == 0 else f"CYMinus{offset}YrEndwmtFundGrp"
            if (type(amount) is not int or amount < 0 or ref["quote"] != str(amount) or evidence_url(ref) != url
                    or ref["source_sha256"] != head["period_end"]["source_sha256"]
                    or not ref["pointer"].endswith(f"/irs:{locator}/irs:EndYearBalanceAmt")):
                raise ValueError("Endowment balance must use its original Schedule D reporting column")
            label = "本申报期末" if offset == 0 else f"前 {offset} 年期末"
            values.append(f"{label}　{amount:,} USD")
        seen.add((kid,close))
        fields = {"endowment_balance_history": "\n".join(values), "endowment_accounting_scope": "IRS 申报机构捐赠基金汇总"}
        if name := item.get("separate_named_fund"):
            (named,) = old
            if (named["fund_name"] != name
                    or named.get("endowment_year_end_balance_usd") != history[0]["closing_balance_usd"]
                    or named.get("field_source_urls", {}).get("endowment_year_end_balance_usd") != url):
                raise ValueError("IRS aggregate cannot be separated from an unmatched named fund")
            named.pop("endowment_year_end_balance_usd")
            named.pop("endowment_reporting_period_end")
            named["field_source_urls"].pop("endowment_year_end_balance_usd")
            named["field_source_urls"].pop("endowment_reporting_period_end",None)
            old = []
        if old:
            row, = old
            row.update(fields)
            row.setdefault("field_source_urls", {}).update(dict.fromkeys(fields, url))
        else:
            fields.update(fund_name="捐赠基金（机构汇总）", endowment_reporting_period_end=close,
                          endowment_year_end_balance_usd=history[0]["closing_balance_usd"])
            yield {"kt_id":kid, "source_url":url, **fields, "field_source_urls":dict.fromkeys(fields,url)}


def legal_registration_events(group, public_url):
    """Project filed legal milestones and preserve genuinely separate source dates."""
    if not group:
        return
    if group["schema"] != "zgclab.public-legal-registration-overlay.v1":
        raise ValueError("Unsupported legal registration format")
    required = {"kt_id","entity","event_title","event_type","event_date","source_url","jurisdiction","source_channel"}
    optional = {"effective_date","filing_date","registration_number","document_number"}
    for row in group["rows"]:
        values, receipts = dict(row["values"]), row["field_evidence"]
        source = public_url(values.pop("source_url"))
        kid = values.pop("kt_id")
        if (row["tab"] != "T16" or type(kid) is not int or kid != int(row["ktid"])
                or source != row["source_url"] or not source
                or not required <= row["values"].keys() or not row["values"].keys() <= required | optional
                or not re.fullmatch(r"[a-z0-9:-]+", row["observation_key"])):
            raise ValueError("Legal filing is missing specific registry or issuer provenance")
        links = {field:evidence_url(receipts[field]) for field in ("entity","event_date",*(optional & values.keys()))}
        if links["entity"] != source or links["event_date"] != source:
            raise ValueError("Legal filing entity and date must refer to its own source")
        for field in ("event_date","effective_date","filing_date"):
            if field in values and date.fromisoformat(values[field]).isoformat() != values[field]:
                raise ValueError("Legal event date must retain its original precision")
        if "filing_date" in values:
            values["governance_filed_day"] = values.pop("filing_date")
            links["governance_filed_day"] = links.pop("filing_date")
        if "document_number" in values:
            values["registry_document_number"] = values.pop("document_number")
            links["registry_document_number"] = links.pop("document_number")
        values["field_source_urls"] = dict(sorted(links.items()))
        yield kid, source, (row["observation_key"],), values


def fill_audited_endowment_notes(rows, group, approved):
    if not group:
        return
    if group["schema"] != "audited_endowment_notes/v1":
        raise ValueError("Unsupported audited endowment notes")
    core = {"endowment_accounting_scope", "endowment_balance_history", "endowment_reporting_period_end",
            "endowment_year_end_balance_usd"}
    for item in group["rows"]:
        kid, url, values, refs = (item[k] for k in ("ktid", "target_source_url", "patch", "field_evidence"))
        if kid not in approved:
            continue
        (row,) = (r for r in rows if r["kt_id"]==kid and r["source_url"]==url and
                  r["fund_name"]==item["target_fund_name"])
        day, total = values["endowment_reporting_period_end"], values["endowment_year_end_balance_usd"]
        if (item["tab"] != "T13" or not core <= values.keys() <= core | {"investment_preference"}
                or any(row.get(k) for k in values) or type(total) is not int or total <= 0
                or date.fromisoformat(day).isoformat() != day
                or values["endowment_balance_history"].splitlines()[0] != f"{day}　{total:,} USD"):
            raise ValueError("Audited endowment disclosure would overwrite an existing value or change its scope")
        links = {}
        for key in values:
            sources = refs[key] if isinstance(refs[key],list) else [refs[key]]
            if not sources or any(evidence_url(source) != url for source in sources):
                raise ValueError("Endowment fields must refer to the scope of the original audited note")
            links[key] = url
        row.update(values)
        row.setdefault("field_source_urls", {}).update(links)


def omb_historical_aggregates(group, public_url):
    if not group:
        return
    if (group["schema"] != "omb-historical-fiscal-aggregates/v1"
            or not public_url(group["guide_url"]) or not public_url(group["published_table_url"])
            or any(not re.fullmatch(r"[a-f0-9]{64}", group[key])
                   for key in ("guide_sha256","published_table_sha256"))):
        raise ValueError("Public budget aggregates require the current dataset guide and reconciliation table")
    books = {"authority": (1,"净预算授权额"), "outlays": (2,"净预算支出")}
    seen = set()
    for row in group["rows"]:
        kid, measure, year, amount = (row[key] for key in ("kt_id","metric_key","year","amount_usd_thousands"))
        index, metric = books[measure]
        url = public_url(row["source_url"])
        ref = row["source_evidence"]
        key = kid, measure, year
        if (key in seen or type(kid) is not int or type(year) is not int or year not in range(2022,2026)
                or metric != row["metric"] or not url or type(amount) is not int or not row["scope"]
                or not url.endswith(f"/BUDGET-2027-DB-{index}.xlsx")
                or urlsplit(url).netloc != "www.govinfo.gov"
                or not re.fullmatch(r"[a-f0-9]{64}", ref["source_sha256"])
                or ref["worksheet"] != "xl/worksheets/sheet1.xml"
                or not re.fullmatch(r"[A-Z]{1,3}",ref["column"])
                or not ref["rows"] or ref["rows"] != sorted(set(ref["rows"]))
                or row["reconciled_table_16_1_2025"] is not (year==2025)):
            raise ValueError("Budget row needs a fiscal actual amount and exact workbook location")
        seen.add(key)
        fields = {"metric":metric, "value":amount*1000, "unit":"USD", "period_end":f"{year}-09-30",
                  "period_kind":"duration", "filing_type":"OMB FY2027 版 · 历年实际",
                  "source_channel":"OMB 公共预算数据库", "budget_entity_scope":row["scope"],
                  "budget_printed_amount":f"{amount:,} 千美元"}
        fields["field_source_urls"]={"budget_entity_scope":group["guide_url"], "budget_printed_amount":url}
        if year==2025:
            fields["budget_reconciliation"]="与联邦预算表 16-1 的 2025 财年实际总额一致"
            fields["field_source_urls"]["budget_reconciliation"]=group["published_table_url"]
        yield kid, url, key[1:], fields


def issuer_financing_announcements(group, public_url):
    """Use financing announcement dates and distinct valuation, commitment and credit bases."""
    if not group:
        return
    if group["schema"] != "issuer-financing-announcement-metrics/v1":
        raise ValueError("Financing observations must come from the original announcement")
    metrics = {"announced_amount":{"已募集融资额","公布融资额","公布投资额（融资进展）"},
               "credit_limit":{"循环授信额度"},"post_money":{"投后估值"},"pre_money":{"投前估值"},
               "committed_capital":{"交割时披露的承诺资本"}}
    seen = set()
    for item in group["rows"]:
        kid, value, measure, metric, day = (item[k] for k in ("kt_id","value","metric_key","metric","announced_on"))
        url = public_url(item["source_url"])
        key = kid, measure, day
        refs = item["field_evidence"]
        if (key in seen or type(kid) is not int or type(value) is not int or value <= 0 or not url
                or metric not in metrics[measure] or not item["scope"]
                or date.fromisoformat(day).isoformat() != day
                or refs.keys() != {"value","date"} or any(evidence_url(ref)!=url for ref in refs.values())
                or refs["value"]["source_sha256"]!=refs["date"]["source_sha256"]):
            raise ValueError("Financing figures must preserve the scope, amount and published disclosure day")
        seen.add(key)
        yield kid, url, key[1:], {
            "metric":metric, "value":value, "unit":"USD", "announcement_date":day,
            "filing_type":"机构融资公告", "source_channel":"公司原始公告",
            "financing_measure_basis":item["scope"],
            "field_source_urls":{"financing_measure_basis":url,"announcement_date":url},
        }
