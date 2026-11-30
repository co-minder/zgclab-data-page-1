"""Enrich an exact existing iCIMS requisition from the official public posting."""
from datetime import date
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

FIELD_NAMES = ("posted_pay", "recruitment_unit", "recruitment_function")


def fill_icims_fields(group, approved, existing):
    if not group:
        return
    if (group["schema"]!="public_icims_native_jobs/v1"
            or not re.fullmatch(r"[a-f0-9]{64}",group["capture_sha256"])):
        raise ValueError("iCIMS fields require their exact replay packet")
    seen=set()
    indexes={}
    for row in existing:
        if row.get("publish_date") and row.get("source_url"):
            indexes.setdefault((row["kt_id"],row["source_url"],row["publish_date"]),[]).append(row)
    for item in group["rows"]:
        kid,job,values,refs,route=(item[name] for name in ("kt_id","posting_id","values","field_evidence","route"))
        if type(kid) is not int or kid not in approved or (kid,job) in seen:
            raise ValueError("Duplicate or out-of-scope iCIMS requisition")
        seen.add((kid,job))
        canonical=values["source_url"]
        p=urlsplit(canonical)
        inner=evidence_url(route["board_frame"])
        employer=evidence_url(route["employer_frame"])
        board=route["employer_frame"]["source_literal"]
        detail=canonical+"?in_iframe=1"
        listing_source=route["board_frame"]["source_literal"]
        match=re.fullmatch(r"/jobs/([0-9]{2,12})/[A-Za-z0-9%._-]+/job",p.path)
        if (not match or not re.fullmatch(r"\d{4}-"+re.escape(match[1]),job)
                or not re.fullmatch(r"[a-z0-9-]+\.icims\.com",p.hostname or "") or p.query or p.fragment
                or urlsplit(employer).hostname!="www.brookings.edu" or kid!=1001210
                or {urlsplit(u).netloc for u in (board,inner,listing_source,detail)}!={p.netloc}
                or inner!=board or evidence_url(refs["source_url"])!=listing_source
                or refs["source_url"]["source_literal"]!=detail
                or refs["job_position"]["source_literal"]!=f"{values['job_position']} (Job ID: {job})"
                or date.fromisoformat(values["publish_date"]).isoformat()!=values["publish_date"]):
            raise ValueError("iCIMS source is not the exact role listed by the employer")
        rows=indexes.get((kid,canonical,values["publish_date"]),[])
        if len(rows)!=1 or rows[0]["job_position"]!=values["job_position"]:
            raise ValueError("iCIMS projection does not identify an existing dated job exactly")
        (row,)=rows
        digest=refs["job_position"]["source_sha256"]
        for field in FIELD_NAMES:
            if field not in values:
                continue
            ref=refs[field]
            if evidence_url(ref)!=detail or ref["source_sha256"]!=digest or ref["source_literal"]!=values[field]:
                raise ValueError("iCIMS field is not present in the archived job detail")
            if not row.get(field):
                row[field]=values[field]
                row.setdefault("field_source_urls",{})[field]=detail
