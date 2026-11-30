"""Apply employer-verified native Greenhouse fields to exact existing T08 postings."""
from collections import defaultdict
from datetime import date
import re
from urllib.parse import urlsplit

BOARD_PATTERN = re.compile(r"/v1/boards/([a-z0-9_-]+)/jobs")
HASH = re.compile(r"[0-9a-f]{64}")
FIELDS = {"job_content", "recruitment_unit"}
# This registry binds an approved institution to its employer-owned public tenant.
BOARDS = {1000490: "centerforstrategicandinternationalstudiesinc"}


def fill_greenhouse_civilian_fields(group, approved, existing):
    if not group:
        return 0
    digest = group["capture_sha256"]
    if group["schema"] != "zgclab.t08-greenhouse-civilian-fields.v1" or not HASH.fullmatch(digest):
        raise ValueError("Expected a sealed Greenhouse public-board replay")
    indexed = defaultdict(list)
    for row in existing:
        key = (row["kt_id"], row.get("job_position"), row.get("source_url"),
               row.get("publish_date") or None, row.get("location") or None)
        indexed[key].append(row)

    def point(ref, source):
        path = ref.get("pointer", "")
        hit = re.fullmatch(r"/jobs/([0-9]+)/(.+)", path)
        if (not hit or ref.get("locator_type") != "json_pointer" or
                ref.get("source_url") != source or ref.get("source_sha256") != digest):
            raise ValueError("Expected a source-bound public job JSON pointer")
        return hit.groups()

    updates = []
    seen = set()
    for item in group["rows"]:
        kid, title, source = (item[key] for key in ("ktid", "target_job_position", "target_source_url"))
        variant = item["target_variant"]
        day = variant["publish_date"]
        job = item["posting_id"]
        board = urlsplit(source)
        match = BOARD_PATTERN.fullmatch(board.path)
        values, evidence = item["patch"], item["field_evidence"]
        key = (kid, title, source, day, variant["location"])
        if (item["tab"] != "T08" or type(kid) is not int or kid not in approved or
                type(job) is not int or job <= 0 or (kid, job) in seen or len(indexed[key]) != 1 or
                not isinstance(day, str) or date.fromisoformat(day).isoformat() != day or
                board.scheme != "https" or board.netloc != "boards-api.greenhouse.io" or
                board.query != "content=true" or board.fragment or not match or
                BOARDS.get(kid) != match[1] or not values or values.keys() != evidence.keys() or
                not values.keys() <= FIELDS):
            raise ValueError("Greenhouse replay does not identify an approved exact posting")
        posting = f"https://job-boards.greenhouse.io/{match[1]}/jobs/{job}"
        if item["posting_url"] != posting:
            raise ValueError("Greenhouse posting URL differs from the employer tenant and job ID")
        identity = [point(ref, source) for ref in item["identity_evidence"]]
        if ([name for _, name in identity] != ["id", "title", "first_published"] or
                len({index for index, _ in identity}) != 1):
            raise ValueError("Expected one exact Greenhouse job ID, title and first publication date")
        job_index = identity[0][0]
        row, = indexed[key]
        for field, value in values.items():
            refs = evidence[field]
            path = "departments/0/name" if field == "recruitment_unit" else "content"
            if (row.get(field) or not isinstance(value, str) or not value.strip() or not refs or
                    any(point(ref, source) != (job_index, path) for ref in refs) or
                    (field == "job_content" and (len(refs) < 2 or any(
                        not ref.get("html_xpath", "").startswith("/") or
                        not HASH.fullmatch(ref.get("source_text_sha256", "")) or
                        type(ref.get("match_rule")) is not int for ref in refs)))):
                raise ValueError("Expected a blank field and evidence from one retained Greenhouse posting")
        updates.append((row, values, posting))
        seen.add((kid, job))
    for row, values, posting in updates:
        row.update(values)
        row.setdefault("field_source_urls", {}).update(dict.fromkeys(values, posting))
    return len(updates)
