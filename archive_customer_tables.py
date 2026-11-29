"""Build additional institution views from signed source ledgers and exact originals."""
import csv
from hashlib import sha256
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


def extension_tables(root, sums, scope, read_signed, public_url, supplemental):
    tables = {tab: {} for tab in FILES}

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

    for obs in observations("statutory_registration_events"):
        d = obs["values"]
        add("T16", obs["ktid"], d["evidence_url"], (d["filing_document_number"],),
            entity=d["filed_entity_name"], event_type=d["filing_type"],
            jurisdiction=d.get("registry_jurisdiction_code"), event_date=d["filed_day"],
            effective_date=d.get("effective_day"), registration_number=d["registration_number"])

    for obs in observations("financial_filing_facts"):
        d = obs["values"]
        add("T17", obs["ktid"], d["evidence_url"], (d["accession_number"], d["concept_name"], d["fiscal_period_end"]),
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

    for row in (supplemental or {}).get("research", {}).get("rows", []):
        values = dict(row["values"])
        url = values.pop("source_url")
        if (row["tab"] != "T19" or set(values) != {"title", "output_type", "published_date", "authors", "summary"}
                or set(row["field_evidence"]) != set(row["values"])
                or RESTRICTED.search(values["title"])):
            raise ValueError("Research output does not match its supported source mapping")
        add("T19", row["kt_id"], url, (url.rstrip("/"),), **values)

    path = "source-tables/project_and_publication.csv"
    ledger = csv.DictReader(io.StringIO(read_signed(root, sums, path).decode("utf-8-sig")))
    for d in ledger:
        kind = PUBLIC_RESEARCH_KIND.get(d["kind"])
        if (int(d["ktid"]) in CIVILIAN_ORGS and kind and d["evidence_policy"] == "evidence"
                and CIVILIAN_RESEARCH.search(d["title"]) and not RESTRICTED.search(d["title"])):
            add("T19", int(d["ktid"]), d["url"], (d["url"].rstrip("/"),), title=d["title"],
                output_type=kind, published_date=d.get("published_at"))

    if supplemental:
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
    return {tab: [row for _, row in sorted(data.items(), key=lambda item: (item[0][0], str(item[0][1:]))) ]
            for tab, data in tables.items()}


def read_supplement(path, checksum):
    if path is None and checksum is None:
        return None
    if path is None or not checksum or not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise ValueError("Additional source bundle requires its SHA-256 digest")
    data = path.read_bytes()
    if sha256(data).hexdigest() != checksum:
        raise ValueError("Additional source bundle changed")
    return json.loads(data)
