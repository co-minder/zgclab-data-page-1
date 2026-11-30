"""Financial metadata from completed public SEC award-agreement disclosures."""
from datetime import date, datetime
from decimal import Decimal
import re

SCHEMA = "zgclab.sec-final-award-agreements.v1"
SEC_FILERS = {1056630: "51143"}
AGREEMENT = re.compile(
    r"^On (?P<date>[A-Z][a-z]+ \d+, \d{4}), (?P<recipient>[^()]+?) "
    r"\(“(?P<alias>[^”]+)”\), an (?P<issuer>[^,]+) subsidiary, finalized an award agreement with "
    r"the (?P<agency>[^()]+?) \(the “Department”\) providing an incentive of up to an aggregate "
    r"\$(?P<amount>\d[\d,.]*) (?P<unit>million|billion) under the (?P<program>[^()]+?)\s*$"
)
TRANCHES = re.compile(
    r"^As part of the transaction, the Department made available \$(?P<closing>\d[\d,.]*) "
    r"(?P<first_unit>million|billion) of the award at closing to be used for eligible expenses "
    r"and an additional \$(?P<conditional>\d[\d,.]*) (?P<second_unit>million|billion) "
    r"will be granted upon the achievement of contractual milestones\."
)
CONTROL = re.compile(
    r"^([^ ]+) retains a controlling ownership interest and controlling financial interest in ([^.]+)\. "
    r"Accordingly, \2 is consolidated in \1's financial statements"
)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
SOURCE_PATH = re.compile(
    r"https://www\.sec\.gov/Archives/edgar/data/(\d+)/(\d{18})/([a-z0-9]+)-(\d{8})\.htm"
)


def money(value, unit):
    amount = Decimal(value.replace(",", "")) * {"million": 10**6, "billion": 10**9}[unit]
    if amount <= 0 or amount != amount.to_integral_value():
        raise ValueError("Invalid disclosed amount")
    return int(amount)


def disclosed_fields(signed, payment, control):
    """Project only the public financial terms and the subsidiary's legal capacity."""
    agreement, tranches, relationship = AGREEMENT.fullmatch(signed), TRANCHES.fullmatch(payment), CONTROL.fullmatch(control)
    if not agreement or not tranches or not relationship:
        raise ValueError("Filing must disclose a finalized agreement and distinct amount bases")
    fields, terms = agreement.groupdict(), tranches.groupdict()
    if relationship.groups() != (fields["issuer"], fields["alias"]):
        raise ValueError("Filing does not bind the recipient to the issuer")
    day = datetime.strptime(fields["date"], "%B %d, %Y").date().isoformat()
    ceiling = money(fields["amount"], fields["unit"])
    available = money(terms["closing"], terms["first_unit"])
    conditional = money(terms["conditional"], terms["second_unit"])
    if available + conditional != ceiling:
        raise ValueError("Award tranches do not reconcile to the disclosed ceiling")
    return {
        "transaction_kind": "联邦资助签约披露",
        "program": fields["program"],
        "counterparty": fields["agency"],
        "recipient": fields["recipient"],
        "funding_recipient_capacity": "上市发行人的纳入合并报表子公司",
        "amount": ceiling,
        "currency": "USD",
        "period": day,
        "funding_signed_date": day,
        "funding_amount_basis": "已签约协议的最高资助额",
        "funding_closing_available_usd": available,
        "funding_milestone_conditional_usd": conditional,
    }


def sec_agreement_rows(group, approved):
    if not group:
        return
    if group["schema"] != SCHEMA:
        raise ValueError("Unknown SEC award agreement schema")
    seen = set()
    for row in group["rows"]:
        kid, source = row["kt_id"], row["source_url"]
        path = SOURCE_PATH.fullmatch(source)
        if (type(kid) is not int or kid not in approved or not path
                or SEC_FILERS.get(kid) != path[1]
                or int(path[2][:10]) != int(path[1])
                or row["tab"] != "T18"
                or not row["original_sources"]):
            raise ValueError("SEC award agreement must bind to an approved issuer")
        period_date = date.fromisoformat(f"{path[4][:4]}-{path[4][4:6]}-{path[4][6:]}")
        proof = row["field_evidence"]
        if (set(proof) != {"agreement", "tranches", "control"}
                or any(ref["source_url"] != source or not re.fullmatch(r"[a-f0-9]{64}", ref["sha256"])
                       or not ref["pointer"].startswith("/html/body/ix:continuation[") for ref in proof.values())
                or len({ref["sha256"] for ref in proof.values()}) != 1
                or len({ref["pointer"].rsplit("/div[", 1)[0] for ref in proof.values()}) != 1
                or len({ref["pointer"] for ref in proof.values()}) != 3):
            raise ValueError("SEC agreement, tranches and recipient control need distinct same-note evidence")
        fields = disclosed_fields(*(proof[name]["financial_literal"] for name in ("agreement", "tranches", "control")))
        if not DATE.fullmatch(fields["period"]) or date.fromisoformat(fields["period"]) > period_date:
            raise ValueError("Final signing date exceeds the reporting period")
        accession = f"{path[2][:10]}-{path[2][10:12]}-{path[2][12:]}"
        fields["sec_filing_accession"] = accession
        if row["values"] != fields:
            raise ValueError("Projected content differs from the signed amounts in the filing")
        key = (kid, fields["recipient"], fields["counterparty"], fields["program"], fields["period"])
        if key in seen:
            raise ValueError("Repeated completed SEC award agreement")
        seen.add(key)
        yield row, fields
