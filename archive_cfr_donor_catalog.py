#!/usr/bin/env python3
"""Project organizational donors from CFR's FY2026 restricted support catalogue."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import unicodedata

from lxml import html


URL = "https://www.cfr.org/annual-report-2026/donor-listing-2025-26"
KTID = 1001290
TITLE = "2025–26 Donor Listing"
SECTION = "Restricted Operating and Endowment Support"
SCHEMA = "official_cfr_restricted_donor_catalog/v1"
PERIOD = "2025–26 财年（年报名录）"
SUMMARY = "年报名录按项目列示；未披露这项捐助的金额或具体日期"
PROGRAMS = {
    "Corporate and Foundation Matching Gifts": "企业与基金会配捐",
    "Daughters and Sons Meeting Series": "Daughters and Sons 会议系列",
    "David Rockefeller Studies Program": "戴维·洛克菲勒研究项目",
    "Fellowship Program": "研究员项目",
    "Meetings Program": "会议项目",
    "National Program": "全国项目",
    "Outreach Program": "公共联络项目",
    "Richard Haass Center for Education": "理查德·哈斯教育中心",
    "Stephen M. Kellen Term Member Program": "斯蒂芬·凯伦定期会员项目",
}
ORG_FORM = re.compile(
    r"\b(?:foundation|fund|trust|insurance|corp(?:oration)?|company|inc|ltd|llc|"
    r"institute|philanthrop(?:y|ies)|advisors)\b", re.I,
)
NAMED_ORGS = {"coefficient giving", "founders pledge"}
AMBIGUOUS = re.compile(r"\b(?:anonymous|estate of|in (?:memory|honor) of)\b", re.I)
FIELDS = {
    "funder_name", "institution_nature", "funding_time",
    "award_program", "assistance_purpose", "other_summary",
}


def compact(value):
    return " ".join(value.split())


def name_key(value):
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"[^\W_]+", normalized.replace("’", "").replace("'", "")))


def organization(value):
    return (2 <= len(value) <= 160 and not AMBIGUOUS.search(value)
            and (bool(ORG_FORM.search(value)) or name_key(value) in NAMED_ORGS))


def key(row):
    return row["kt_id"], name_key(row["funder_name"]), row["award_program"], row["funding_time"]


def baseline_rows(path):
    source = path.read_text()
    return json.loads(source.split("=", 1)[1].strip().removesuffix(";"))


def values_for(name, program):
    nature = "企业与基金会配捐（年报名录）" if program == "Corporate and Foundation Matching Gifts" else "机构项目捐助（年报名录）"
    return {
        "kt_id": KTID, "funder_name": name, "institution_nature": nature,
        "funding_time": PERIOD, "award_program": program,
        "assistance_purpose": PROGRAMS[program], "other_summary": SUMMARY,
        "source_url": URL,
    }


def exactly_one(values, label):
    if len(values) != 1:
        raise ValueError(f"Expected one {label}, got {len(values)}")
    return values[0]


def collect(raw, existing):
    fingerprint = sha256(raw).hexdigest()
    doc = html.fromstring(raw)
    root = doc.getroottree()
    if doc.xpath("//link[@rel='canonical']/@href") != [URL]:
        raise ValueError("CFR canonical URL changed")
    title = exactly_one(doc.xpath("//main//h1[normalize-space(.)=$title]", title=TITLE), "report title")
    scope = exactly_one(doc.xpath("//main//h2[normalize-space(.)=$section]", section=SECTION), "restricted giving section")
    context = exactly_one(doc.xpath(
        "//main//p[contains(normalize-space(.), 'various private sources')]/span",),
        "private donor scope",
    )

    def proof(node, tail=False, excerpt=None):
        suffix = "/following-sibling::text()[1]" if tail else ""
        xpath = root.getpath(node) + suffix
        result = doc.xpath(xpath)
        original = exactly_one(result, "literal locator")
        value = compact(original if isinstance(original, str) else original.text_content())
        if excerpt is not None and excerpt not in value:
            raise ValueError("Excerpt is absent from cited element")
        return {"source_url": URL, "source_sha256": fingerprint, "xpath": xpath,
                "quote": excerpt or value}

    seen = {key(r) for r in existing
            if "funder_name" in r and "award_program" in r and "funding_time" in r}
    group = []
    skipped = Counter()
    for program in PROGRAMS:
        node = exactly_one(doc.xpath("//main//p/span/strong[normalize-space(.)=$label]", label=program), program)
        if node.xpath("preceding::h2[1]") != [scope]:
            raise ValueError("Program is outside restricted giving section")
        heading = proof(node)
        for member in [node, *node.itersiblings()]:
            if member is not node and member.tag != "br":
                break
            if member.tail is None:
                continue
            name = compact(member.tail).rstrip("*†‡")
            if not name:
                continue
            if not organization(name):
                skipped[program] += 1
                continue
            data = values_for(name, program)
            identity = key(data)
            if identity in seen:
                continue
            seen.add(identity)
            refs = {
                "funder_name": proof(member, tail=True, excerpt=name),
                "institution_nature": heading, "award_program": heading,
                "funding_time": proof(title), "assistance_purpose": heading,
                "other_summary": proof(scope),
            }
            group.append({"tab": "T11", "ktid": KTID, "values": data, "field_evidence": refs})
    return {"schema": SCHEMA, "source_url": URL, "source_sha256": fingerprint,
            "source_context": proof(context, excerpt="members, corporations, and foundations"),
            "nonorganization_lines_excluded": dict(skipped), "rows": group}


def checked_rows(group, approved, existing, public_url):
    """Yield exact, distinct T11 rows from the published donor acknowledgement."""
    if not group or KTID not in approved:
        return
    if (group["schema"] != SCHEMA or public_url(group["source_url"]) != URL
            or urlsplit(URL).hostname != "www.cfr.org"
            or not re.fullmatch(r"[a-f0-9]{64}", group["source_sha256"])):
        raise ValueError("Invalid CFR restricted-giving bundle")
    seen = {key(r) for r in existing
            if "funder_name" in r and "award_program" in r and "funding_time" in r}
    for row in group["rows"]:
        refs, values = row["field_evidence"], row["values"]
        name, program = values["funder_name"], values["award_program"]
        if (row["tab"] != "T11" or row["ktid"] != KTID or program not in PROGRAMS
                or not organization(name) or values != values_for(name, program)
                or set(refs) != FIELDS
                or any(ref["source_url"] != URL or ref["source_sha256"] != group["source_sha256"]
                       or not ref["xpath"].startswith("/html/body/main/") or not ref["quote"]
                       for ref in refs.values())
                or refs["funder_name"]["quote"] != name
                or any(refs[f]["quote"] != program for f in ("institution_nature","award_program","assistance_purpose"))
                or refs["funding_time"]["quote"] != TITLE or refs["other_summary"]["quote"] != SECTION):
            raise ValueError("CFR row differs from the supported disclosure")
        identity = key(values)
        if identity not in seen:
            seen.add(identity)
            yield {**values, "field_source_urls": dict.fromkeys(sorted(FIELDS), URL)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = baseline_rows(args.baseline)
    data = collect(args.original.read_bytes(), rows)
    projection = list(checked_rows(data, {KTID}, rows, lambda url: url))
    assert len(projection) == len(data["rows"])
    data["baseline_sha256"] = sha256(args.baseline.read_bytes()).hexdigest()
    data["baseline_rows"] = len(rows)
    data["counts"] = dict(Counter(r["award_program"] for r in projection))
    args.output.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2)+"\n")


if __name__ == "__main__":
    main()
