"""Complete recruiting categories and reference codes from public IBM Research postings."""
from collections import defaultdict
import re

JOB_LINK = re.compile(r"https://www[.]zurich[.]ibm[.]com/careers/(20[0-9]{2}_[0-9]{3})[.]html")
IDENTITY = ("kt_id", "job_position", "source_url")
TYPES = {
    "Internship": "实习",
    "Master's Thesis": "硕士论文项目",
    "Internship or Master's Thesis": "实习或硕士论文项目",
    "PhD Position": "博士生岗位",
    "Research Engineers / Research Scientists": "研究工程师或研究科学家",
    "Research Scientist": "研究科学家",
}

def fill_ibm_requisition_fields(existing, group, public_url):
    if group["schema"] != "ibm_research_public_requisition_fields/v1":
        raise ValueError("IBM recruiting data must use archived public postings")
    by_identity = defaultdict(list)
    for row in existing:
        by_identity[tuple(row.get(field) for field in IDENTITY)].append(row)
    patches, seen = [], set()
    for item in group["rows"]:
        target = item["match"]
        key = tuple(target[field] for field in IDENTITY)
        kid, title, url = key
        route = JOB_LINK.fullmatch(url)
        label = item["employer_label"]
        if (kid != 1056630 or not route or public_url(url) != url
                or key in seen or len(by_identity[key]) != 1 or label not in TYPES
                or title != f"{label} {item['employer_title']}"
                or not re.fullmatch(r"[0-9a-f]{64}", item["source_sha256"])
                or not item["source_id"] or item["raw_locator"] != f"job-originals/{route[1]}.html"
                or set(item["html_paths"]) != {"label", "title", "ref"}
                or any(not locator.startswith("/html/") for locator in item["html_paths"].values())
                or item["employer_reference"] != f"Ref. {route[1]}"):
            raise ValueError("IBM posting identifier or employer heading differs")
        row = by_identity[key][0]
        fields = {"recruitment_program_type": "岗位公告 · "+TYPES[label], "requisition_reference": route[1]}
        if fields != item["values"] or any(row.get(field) for field in fields):
            raise ValueError("Recruiting details may only fill the exact source-backed vacant fields")
        seen.add(key)
        patches.append((row, fields, url))
    for row, fields, url in patches:
        row.update(fields)
        row.setdefault("field_source_urls", {}).update(dict.fromkeys(fields, url))
    return len(patches)
