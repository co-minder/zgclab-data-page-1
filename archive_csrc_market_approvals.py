"""Project establishment and equity approvals without asserting current ownership."""
from datetime import date
import re
from urllib.parse import urlsplit

SCHEMA = "zgclab.csrc-market-approvals.v1"
ENTITIES = {
    (1056514, "摩根大通证券（中国）有限公司"): "establishment",
    (1056514, "摩根大通期货有限公司"): "equity_change",
}
EVENTS = {"establishment": "核准设立", "equity_change": "核准股权变更"}
CSRC = "https://www.csrc.gov.cn/csrc/"
ISSUER_PREFIX = "https://www.jpmorganchina.com.cn/en/about-us/"
ATTACHMENT_DIR = "/files/"

def reference(ref, expected):
    url, pointer = ref["source_url"], ref["pointer"]
    if (url != expected or not re.fullmatch(r"[a-f0-9]{64}", ref["sha256"])
            or not re.match(r"/(?:html/body|w:document/w:body)/",pointer)
            or not isinstance(ref["quote"], str) or not ref["quote"].strip()):
        raise ValueError("Unbound CSRC or organization source")
    return ref["quote"]

def csrc_approvals(group, approved, existing=(), *, tab):
    if not group:
        return
    if group.get("schema") != SCHEMA or tab not in {"T12", "T16"}:
        raise ValueError("Unsupported CSRC guidance")
    identities = {(r["kt_id"],r.get("entity_name", r.get("entity"))) for r in existing}
    seen = set()
    for row in group["rows"]:
        kid, entity, kind = row["kt_id"], row["entity_name"], row["kind"]
        doc, holder_url, issuer = row["source_url"], row["holder_source_url"], row["issuer_url"]
        path = re.fullmatch(re.escape(CSRC) + r"(c\d+)/(c\d+)/content\.shtml", doc)
        if (type(kid) is not int or kid not in approved or ENTITIES.get((kid,entity)) != kind
                or not path or not issuer.startswith(ISSUER_PREFIX)
                or (kid,entity) in identities or (kid,doc) in seen):
            raise ValueError("CSRC entity does not match approved institutional identity or already exists")
        seen.add((kid,doc))
        if kind == "equity_change":
            stem = f"{CSRC}{path[1]}/{path[2]}/{path[2][1:]}{ATTACHMENT_DIR}"
            if not holder_url.startswith(stem) or not holder_url.endswith(".docx") or urlsplit(holder_url).query:
                raise ValueError("CSRC ownership table must be attached to the exact approval")
        elif holder_url != doc:
            raise ValueError("Establishment holding must be in the regulator's original table")
        refs = row["evidence"]
        if set(refs) != {"decision","number","date","holder","issuer"}:
            raise ValueError("CSRC approval requires five original evidence bindings")
        approval = reference(refs["decision"], doc)
        number = reference(refs["number"], doc)
        day_text = reference(refs["date"], doc)
        holder_text = reference(refs["holder"], holder_url)
        issuer_text = reference(refs["issuer"], issuer)
        raw_date = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", day_text)
        signed_date = date(*map(int,raw_date.groups())).isoformat() if raw_date else ""
        percent = row["direct_holder_approved_ratio"]
        holder = row["direct_holder"]
        old_ratio = row.get("direct_holder_previous_ratio")
        holder_cells = holder_text.split("|")
        if kind == "equity_change":
            same_holding = (len(holder_cells) == 6 and (holder_cells[1], holder_cells[3], holder_cells[5]) ==
                            (holder, old_ratio, percent))
        else:
            same_holding = len(holder_cells) == 4 and (holder_cells[1], holder_cells[3]) == (holder, percent)
        if (not signed_date or not re.fullmatch(r"证监许可〔"+signed_date[:4]+r"〕\d+号",number)
                or entity not in approval
                or not re.fullmatch(r"(?:100|[1-9]?\d)%",percent)
                or not same_holding
                or (kind=="equity_change" and (not old_ratio
                    or "J.P. Morgan Futures Company Limited" not in issuer_text or "核准你公司股权变更" not in approval))
                or (kind=="establishment" and (old_ratio is not None or "核准设立" not in approval
                    or "J.P. Morgan Securities (China) Company Limited" not in issuer_text))):
            raise ValueError("CSRC terms must reproduce the approval and exact direct owner")
        links = list(dict.fromkeys([doc,holder_url,issuer]))
        if tab=="T16":
            values = {
                "entity": entity, "event_type": EVENTS[kind], "jurisdiction": "中国",
                "event_title": f"中国证监会{EVENTS[kind]}：{entity}",
                "event_date": signed_date, "csrc_approval_number": number, "source_channel": "证券监管机关行政许可",
            }
            yield kid,doc,("csrc_market_approval",number),{
                **values,"source_urls":links,"field_source_urls":dict.fromkeys(values,doc),
            }
            continue
        fields = {
            "kt_id":kid,"entity_name":entity,"country":"中国",
            "control_basis":f"历史{EVENTS[kind]}安排",
            "filing_holder":holder,"filing_stake_percent":percent,
            "filing_stake_basis":"证监会历史批复所列直接持股比例",
            "csrc_approval_date":signed_date,"csrc_approval_number":number,
        }
        if old_ratio:
            fields["csrc_preapproval_direct_ratio"]=old_ratio
        field_sources = dict.fromkeys(sorted(fields.keys()-{"kt_id"}),doc)
        field_sources.update(dict.fromkeys({"filing_holder","filing_stake_percent","filing_stake_basis"},holder_url))
        if old_ratio:
            field_sources["csrc_preapproval_direct_ratio"]=holder_url
        yield {**fields,"source_url":doc,"source_urls":links,"field_source_urls":field_sources}
