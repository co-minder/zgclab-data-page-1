"""Apply sealed recruitment type fields to existing exact T08 job records."""
from collections import defaultdict
import re
from urllib.parse import urlsplit

SCHEMA = "zgclab.t08-employer-categories.v1"
FIELDS = {"employment_category", "employment_status"}
HASH = re.compile(r"[a-f0-9]{64}")
BOARD = "https://boards-api.greenhouse.io/v1/boards/centerforstrategicandinternationalstudiesinc/jobs?content=true"
POSTING = re.compile(r"https://job-boards[.]greenhouse[.]io/centerforstrategicandinternationalstudiesinc/jobs/[1-9][0-9]*")
KEYS = ("kt_id", "job_position", "source_url", "publish_date", "location")
LABELS = {
    "atlantic_employer_detail": {"employment_status": "Employment Type:", "employment_category": "Job Category:"},
    "taleo_employer_detail": {"employment_status": "Employment Status:", "employment_category": "Type of Employment:"},
}
ALLOWED_DETAIL = {
    "atlantic_employer_detail": {
        "employment_status": {"Full-Time", "Part-Time"},
        "employment_category": {"Staff", "Fellowship", "Internship"},
    },
    "taleo_employer_detail": {
        "employment_status": {"Full time (29-40 Hrs)", "Part time (Up to 28 Hrs)", "Adjunct (Up to 28 hours)"},
        "employment_category": {"Faculty", "Staff", "Student"},
    },
}
WEEKLY = re.compile(r"(?:\d{1,2}(?:[-–]\d{1,2})?) hours/week")


def key(row):
    return tuple(row.get(name) for name in KEYS)


def fill_t08_employer_categories(group, approved, existing):
    if not group:
        return 0
    if group["schema"] != SCHEMA or not HASH.fullmatch(group["baseline_sha256"]):
        raise ValueError("Recruitment categories require a sealed source replay")
    indexed = defaultdict(list)
    for row in existing:
        indexed[key(row)].append(row)

    staged = []
    seen = set()
    for item in group["rows"]:
        route, match = item["route"], item["match"]
        record = key(match)
        kid, title, source, _, _ = record
        url = urlsplit(source)
        company_site = (route == "atlantic_employer_detail" and kid == 1001190 and
                        url.netloc == "www.atlanticcouncil.org" and not url.query and
                        re.fullmatch(r"/job-opportunity/[a-z0-9-]+/", url.path))
        campus_ats = (route == "taleo_employer_detail" and kid == 1002550 and
                      url.netloc == "phe.tbe.taleo.net" and
                      url.path == "/phe02/ats/careers/v2/viewRequisition" and
                      re.fullmatch(r"cws=40&org=ARKASTAT2&rid=[0-9]+", url.query))
        greenhouse = route == "greenhouse_employer_board" and kid == 1000490 and source == BOARD
        citation = item["citation"]
        fields, refs = item["values"], item["field_evidence"]
        if (item["tab"] != "T08" or set(match) != set(KEYS) or type(kid) is not int or kid not in approved or
                not title or record in seen or len(indexed[record]) != 1 or url.scheme != "https" or url.fragment or
                not (company_site or campus_ats or greenhouse) or not fields or
                fields.keys() != refs.keys() or not fields.keys() <= FIELDS or
                (greenhouse and not POSTING.fullmatch(citation)) or (not greenhouse and citation != source)):
            raise ValueError("Recruitment category must target one existing approved employer record")
        (row,) = indexed[record]
        indices = set()
        for field, value in fields.items():
            ref = refs[field]
            pointer = ref.get("pointer", "")
            quote = ref.get("quote", "")
            if (row.get(field) or not isinstance(value, str) or not value.strip() or not quote or
                    not HASH.fullmatch(ref.get("source_sha256", "")) or ref.get("source_url") != source):
                raise ValueError("Recruitment category must fill a blank field supported by its official source")
            if not greenhouse:
                if (ref.get("locator_type") != "html_xpath" or not pointer.startswith("/html/") or
                        ref.get("label") != LABELS[route][field] or quote != value or
                        value not in ALLOWED_DETAIL[route][field] or bool(ref.get("tail")) != bool(company_site)):
                    raise ValueError("Expected explicit employer detail-page category")
                if field == "employment_status" and re.search(r"\b(?:half|part)[ -]time\b", title, re.I) and value.lower().startswith("full"):
                    raise ValueError("Conflicting work schedule in employer title and labelled field")
                continue
            name = "title" if field == "employment_category" else "content"
            ref_match = re.fullmatch(r"/jobs/([0-9]+)/" + name, pointer)
            if ref.get("locator_type") != "json_pointer" or not ref_match:
                raise ValueError("Expected a locatable employer board category or work schedule")
            indices.add(ref_match[1])
            if field == "employment_category":
                if value != "Internship" or not re.search(r"\bintern\b", quote, re.I) or quote != title:
                    raise ValueError("Expected an explicitly advertised internship")
                continue
            if (not ref.get("html_xpath", "").startswith("/") or not HASH.fullmatch(ref.get("text_sha256", "")) or
                    not (value == "Full-Time" and quote.rstrip(" ,").lower() in {"full-time", "full time"} or
                         WEEKLY.fullmatch(value) or
                         value.startswith("Full-Time (") and value.endswith(")") and WEEKLY.fullmatch(value[11:-1]))):
                raise ValueError("Expected an explicit work schedule within the job board posting")
        if len(indices) > 1 or len({ref["source_sha256"] for ref in refs.values()}) != 1:
            raise ValueError("Recruitment category evidence crosses job postings")
        seen.add(record)
        staged.append((row, fields, citation))
    for row, fields, citation in staged:
        row.update(fields)
        row.setdefault("field_source_urls", {}).update(dict.fromkeys(fields, citation))
    return len(staged)
