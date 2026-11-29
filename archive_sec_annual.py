"""Project SEC annual financial facts into the institution financial table."""
from datetime import date
from decimal import Decimal
import re


def sec_annual_metrics(group, existing, metric_labels):
    if not group:
        return
    if group["schema"] != "zgclab.archive-sec-historical-overlay.v1":
        raise ValueError("Unexpected SEC annual metrics replay format")
    seen = {(r["kt_id"], r["metric"], r["period_end"], r["unit"])
            for r in existing if r.get("period_end")}
    for row in group["rows"]:
        d = row["values"]
        source, kid = d["source_url"], row["ktid"]
        native = row["original_sec_observation"]
        v = native["values"]
        refs = native["field_evidence"]
        cik, accession = v["issuer_cik"], d["accession_number"]
        symbol, kind, unit = d["metric"], d["period_kind"], d["unit"]
        day, filed = d["period_end"], d["filed_date"]
        start = d["period_start"]
        metric = metric_labels[symbol]
        overall_key = (kid, metric, day, unit)
        expected = {
            "accession_number": accession, "concept_name": symbol, "concept_namespace": "us-gaap",
            "fact_value": d["value"], "filing_date": filed, "fiscal_period_end": day, "fiscal_year": d["fiscal_year"],
            "form_type": "10-K", "period_kind": kind, "unit": unit, "evidence_url": source,
        }
        if (row["tab"] != "T17" or kid != native["ktid"] or row["observation_key"] != native["observation_key"]
                or source != f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
                or row["source_url"] != source or native["source_url"] != source or d["filing_type"] != "10-K"
                or not re.fullmatch(r"\d{10}", cik) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
                or overall_key in seen or unit not in {"USD", "USD/shares"} or kind not in {"instant", "duration"}
                or (unit == "USD/shares") != (symbol == "EarningsPerShareDiluted")
                or not (date.fromisoformat(day).isoformat() == day <= date.fromisoformat(filed).isoformat() == filed)
                or any(v.get(k) != value or not refs.get(k, {}).get("pointer") for k, value in expected.items())
                or not Decimal(str(d["value"])).is_finite()):
            raise ValueError("SEC annual metric must preserve the issuer, official concept and period")
        if kind == "duration":
            days = (date.fromisoformat(day) - date.fromisoformat(start)).days + 1
            if not 350 <= days <= 380 or v["period_start"] != start or not refs["period_start"]["pointer"]:
                raise ValueError("SEC period flow must cover an exact full financial year")
        elif start is not None or v.get("period_start"):
            raise ValueError("SEC balance must preserve the point-in-time basis")
        filed_doc = native["source_fields"]["sec_primary_document"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.htm[l]?", filed_doc):
            raise ValueError("SEC filing path is invalid")
        annual_report = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{filed_doc}"
        seen.add(overall_key)
        values = {
            "metric": metric, "value": d["value"], "unit": unit, "period_end": day, "filing_type": "10-K",
            "period_kind": kind, "source_channel": "SEC 年度财务数据", "sec_filed_date": filed,
            "sec_financial_year": d["fiscal_year"], "sec_accession": accession, "sec_report": annual_report,
        }
        if start:
            values["sec_period_start"] = start
        values["field_source_urls"] = {
            **dict.fromkeys(("metric", "value", "unit", "period_end", "period_kind", "sec_period_start"), source),
            **dict.fromkeys(("sec_filed_date", "sec_financial_year", "sec_accession", "sec_report"), annual_report),
        }
        yield kid, source, (accession,symbol,unit), values
