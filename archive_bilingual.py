"""Attach Chinese display translations while retaining the original archive cells."""
from hashlib import sha256
import json
import re

SCHEMA = "zgclab.archive-bilingual.v1"
HAN = re.compile(r"[\u3400-\u9fff]")
WORD = re.compile(r"[A-Za-z]{2,}")
SENTENCE = re.compile(r"(?:[A-Za-z]{2,}[ -]+){3}[A-Za-z]{2,}")
EXCLUDED = re.compile(r"(?:^|_)(?:url|urls|link|links|date|day|year|days|time|datetime|ticker|lei|doi|id|ids|"
                      r"accession|code|number|value|amount|figures|ratio|usd|size|timezone|precision|verified|"
                      r"source|confidence|ref|reference|handle|username)(?:_|$)")
SPECIAL_TEXT = {"source_channel","funding_source","time_basis","time_period","cooperation_status",
                "period_kind","period","funding_amount_basis","financing_measure_basis","financial_currency_basis"}
NAMES = {"person_name","dept_manager","authors","participants"}
EXISTING_TRANSLATIONS = {"dept_function":"dept_function_zh","summary":"summary_zh"}
CODES = re.compile(r"(?:[A-Z][A-Z0-9._&/-]{0,12}|\d[\d.,%+\- /]*|[A-Z]{1,3}[-:]?\d[A-Z0-9.:-]*)\Z")
URL = re.compile(r"^(?:https?://|www\.|mailto:|@)|^\w+\.(?:com|org|net|edu|gov|io)(?:/|$)", re.I)
TERMS = {
    "consolidated": "合并报表", "current": "现任", "interim": "临时任职", "former": "曾任",
    "full-time": "全职", "part-time": "兼职", "full time": "全职", "part time": "兼职",
    "quarter": "季度", "fiscal_year": "财年", "duration": "期间累计", "instant": "期末余额",
    "total_revenue": "营业收入", "issuer_earnings_release_unaudited": "发行人财报（未经审计）",
    "IBM": "国际商业机器公司", "RAND": "兰德公司", "FBI": "美国联邦调查局",
    "DHS": "美国国土安全部", "OpenAI": "OpenAI 公司",
    "Brookings": "布鲁金斯学会", "The Brookings Institution": "布鲁金斯学会",
    "RAND Corporation": "兰德公司", "Arkansas State University": "阿肯色州立大学",
    "USD": "美元", "GBP": "英镑", "EUR": "欧元", "CAD": "加拿大元", "CNY": "人民币",
    "United States": "美国", "United Kingdom": "英国", "Canada": "加拿大", "China": "中国",
}


def source_text(field, value):
    if isinstance(value, list) and field in {"tags","tag","details_tags"} and all(isinstance(item,str) for item in value):
        return "、".join(value)
    return value if isinstance(value,str) else ""


def category(field):
    return "name" if field in NAMES else "text"


def source_key(field,text):
    return sha256((category(field)+"\0"+text).encode()).hexdigest()


def needs_chinese(field, text):
    if text in TERMS:
        return True
    if field in {"network_assets","tags_raw","irs_return_member","founding_date_basis"} or field.endswith("_zh"):
        return False
    if field not in SPECIAL_TEXT and EXCLUDED.search(field):
        return False
    if not text or len(text)>6000 or URL.search(text) or CODES.fullmatch(text) or not WORD.search(text):
        return False
    han=len(HAN.findall(text))
    if field in NAMES:
        return not han
    return not han or (SENTENCE.search(text) and han < max(12, len(WORD.findall(text))))


def candidate_fields(row):
    for field,value in row.items():
        text=source_text(field,value).strip()
        if not needs_chinese(field,text) or field in {"person_name_en","kt_org_name_en","dept_name_en","conference_name_en"}:
            continue
        already=EXISTING_TRANSLATIONS.get(field)
        if already and isinstance(row.get(already),str) and HAN.search(row[already]):
            continue
        yield field,text


def enrich(files,group):
    if group.get("schema")!=SCHEMA:
        raise ValueError("Invalid archive translation schema")
    translations=group["translations"]
    person_updates=group.get("staff",[])
    by_staff={}
    for item in person_updates:
        match=item["match"]
        key=tuple(match.get(k) or "" for k in ("kt_id","source_url","person_name","position"))
        if key in by_staff and by_staff[key]!=item["values"]:
            raise ValueError("Conflicting personnel translation identity")
        by_staff[key]=item["values"]
    for path,payload in list(files.items()):
        is_table=re.fullmatch(r"(T\d{2})_.+\.js",path)
        if not is_table:
            continue
        tab=is_table[1]
        marker=f"window.ZGCLAB_INST_{tab} = "
        rows=json.loads(payload.removeprefix(marker).strip().removesuffix(";"))
        changed=False
        for row in rows:
            values={}
            for field,text in candidate_fields(row):
                entry=TERMS.get(text) or translations.get(source_key(field,text))
                if entry and isinstance(entry,str) and HAN.search(entry) and entry!=text:
                    values[field]=entry
            if tab=="T07":
                key=tuple(row.get(k) or "" for k in ("kt_id","source_url","person_name","position"))
                if receipt:=by_staff.get(key):
                    for field in ("person_name","position"):
                        entry=receipt.get(field+"_zh")
                        if isinstance(entry,str) and HAN.search(entry) and entry!=row.get(field):
                            values[field]=entry
                    if receipt.get("person_name_zh_basis") and "person_name" in values:
                        row["archive_name_zh_basis"]=receipt["person_name_zh_basis"]
            if values:
                changed=True
                row["archive_zh"]=values
        if changed:
            files[path]=marker+json.dumps(rows,ensure_ascii=False,separators=(",",":"))+";\n"
