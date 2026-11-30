"""Project exact issuer factsheet asset and expense disclosures onto retained fund rows."""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

FIELDS = {
    "fund_ticker": ("TICKER:", r"[A-Z]{5}"),
    "fund_expense_gross_pct": ("EXPENSE RATIO (GROSS)", r"\d+\.\d{2}"),
    "fund_expense_net_pct": ("EXPENSE RATIO (NET)", r"\d+\.\d{2}"),
}
REQUIRED = {*FIELDS, "fund_assets_usd", "fund_metrics_as_of"}
FACTSHEET_PATH = re.compile(
    r"/content/dam/jpm-wm-aem/6circlesfunds/documents/literature/quarterly-fact-sheet/"
    r"(\d{4})/q([1-4])/(?:updated/)?([A-Z]{5})-[A-Za-z0-9_&-]+[_-](\d{8})\.pdf"
)

def metric_patch(item, approved):
    values, refs = item["values"], item["evidence"]
    kid, title, source = item["kt_id"], item["fund_name"], item["source_url"]
    address = urlsplit(source)
    source_path = FACTSHEET_PATH.fullmatch(address.path)
    if (kid != 1056514 or kid not in approved or address.netloc != "www.sixcirclesfunds.com"
            or address.scheme != "https" or address.query or address.fragment or not source_path
            or values.keys() != REQUIRED or refs.keys() != REQUIRED):
        raise ValueError("Unexpected issuer factsheet scope, PDF or metric fields")
    all_refs = [item["fund_identity"]]
    for field, entries in refs.items():
        if len(entries) != (2 if field == "fund_metrics_as_of" else 1):
            raise ValueError("Each issuer metric needs exact labeled disclosure evidence")
        all_refs.extend(entries)
    if (any(evidence_url(ref) != source or not re.fullmatch(r"page:1;line:[1-9]\d*", ref["locator"]) for ref in all_refs)
            or len({ref["sha256"] for ref in all_refs}) != 1):
        raise ValueError("Factsheet evidence must identify the same issuer PDF")
    name = item["fund_identity"]["quote"].replace("Six-Circles ", "Six Circles ", 1).split(" (Formerly ", 1)[0]
    if title != name:
        raise ValueError("Factsheet title must identify the target fund")
    period = date.fromisoformat(values["fund_metrics_as_of"])
    year, quarter, url_ticker, url_day = source_path.groups()
    if (period.year != int(year) or int(quarter) != (period.month - 1) // 3 + 1
            or period.strftime("%Y%m%d") != url_day or period.isoformat() != values["fund_metrics_as_of"]
            or url_ticker != values["fund_ticker"]):
        raise ValueError("Issuer PDF does not match ticker or period")
    for field, (label, literal) in FIELDS.items():
        unit = "" if field == "fund_ticker" else "%"
        match = re.fullmatch(re.escape(label) + r"\s+(" + literal + ")" + unit, refs[field][0]["quote"])
        if not match or match[1] != values[field]:
            raise ValueError("Factsheet value must match its exact label and unit")
    if Decimal(values["fund_expense_gross_pct"]) < Decimal(values["fund_expense_net_pct"]):
        raise ValueError("Gross expense ratio smaller than net")
    assets = re.fullmatch(r"FUND ASSETS\s+\$([\d,]+\.\d{2})\s+Million", refs["fund_assets_usd"][0]["quote"])
    if (not assets or type(values["fund_assets_usd"]) is not int or values["fund_assets_usd"] <= 0
            or Decimal(assets[1].replace(",", "")) * 1_000_000 != values["fund_assets_usd"]):
        raise ValueError("Issuer fund assets need the printed USD million scale")
    for label, ref in zip(("FUND INFORMATION", "FUND FEES AND EXPENSES"), refs["fund_metrics_as_of"], strict=True):
        day = re.fullmatch(re.escape(label) + r"\s+(\d{1,2}/\d{1,2}/\d{4})", ref["quote"])
        if not day or datetime.strptime(day[1], "%m/%d/%Y").date() != period:
            raise ValueError("Fund and fee information must share the reporting date")
    patch = dict(values)
    for field in ("fund_expense_gross_pct", "fund_expense_net_pct"):
        patch[field] += "%"
    return (kid, title, source), patch, {field: source + "#page=1" for field in values}

def fill_six_circles_metrics(group, approved, existing, baseline_sha):
    """Apply first-fill metrics to the exact approved source-and-fund identity."""
    if (group["schema"] != "zgclab.t13-six-circles-factsheet-metrics.v1"
            or group["baseline_sha256"] != baseline_sha):
        raise ValueError("Factsheet metrics require their exact T13 publication baseline")
    targets = defaultdict(list)
    for row in existing:
        targets[row["kt_id"], row["fund_name"], row.get("source_url")].append(row)
    seen, pending = set(), []
    for item in group["rows"]:
        key, patch, links = metric_patch(item, approved)
        ticker = patch["fund_ticker"], patch["fund_metrics_as_of"]
        if ticker in seen or len(targets[key]) != 1 or REQUIRED & targets[key][0].keys():
            raise ValueError("Duplicate factsheet ticker and period, ambiguous fund or occupied field")
        seen.add(ticker)
        pending.append((targets[key][0], patch, links))
    for target, patch, links in pending:
        target.update(patch)
        target.setdefault("field_source_urls", {}).update(links)
    return len(pending)
