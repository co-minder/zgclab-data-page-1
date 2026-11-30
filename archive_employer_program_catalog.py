"""Project stable employer recruitment programs with source-linked Chinese summaries."""
import re
from urllib.parse import urljoin

from archive_public_source_additions import evidence_url


FEED = "https://www.jpmorganchase.com/services/json/v1/careers/programs.US.en.json"
EMPLOYER = "JPMorgan Chase & Co."
PROGRAM_TYPES = {"Full-Time": "全职培养", "Internship": "实习", "School Programs & Apprenticeships": "学徒与校园"}


def employer_programs(group, approved, existing, public_url):
    if not group:
        return
    if (group["schema"] != "jpm_public_student_program_selection/v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("Unknown employer program catalogue")
    kid = 1056514
    if kid not in approved:
        raise ValueError("Recruitment programme outside approved publisher")
    urls = {row["source_url"] for row in existing if row["kt_id"] == kid}
    seen = set()
    for row in group["rows"]:
        ident, detail, proof = row["program_id"], public_url(row["source_url"]), row["proof"]
        native, heading = proof["native"], proof["heading"]
        expected = {"title", "type", "level", "locations", "url", "description"}
        if (row["kt_id"] != kid or not re.fullmatch(r"[a-z0-9]{6,30}", ident) or not detail or ident in seen or detail in urls
                or set(native) != expected or len({r["source_sha256"] for r in native.values()}) != 1
                or any(evidence_url(ref) != FEED or ref["pointer"] != f"/{ident}/{key}" for key, ref in native.items())
                or urljoin(FEED,native["url"]["source_literal"]) != detail or evidence_url(heading) != detail):
            raise ValueError("Recruitment programme must bind to its public employer listing and detail")
        options = {k: r["source_literal"] for k,r in native.items()}
        category = PROGRAM_TYPES[options["type"]]
        references = {"job_content": proof["duties"], "job_requirement": proof["requirements"]}
        for field, refs in references.items():
            if (not refs or any(evidence_url(ref)!=detail or ref["source_sha256"]!=heading["source_sha256"] for ref in refs)
                    or not isinstance(row[field], str) or not re.search(r"[\u4e00-\u9fff]",row[field])):
                raise ValueError("Recruitment text must be linked to the appropriate official disclosure")
        if not options["locations"] or not all(isinstance(v,str) and v for v in options["locations"]):
            raise ValueError("Expected publisher-specified catalogue locations")
        seen.add(ident)
        urls.add(detail)
        yield {
            "kt_id":kid, "job_position":options["title"], "org_name":EMPLOYER,
            "job_content":row["job_content"], "job_requirement":row["job_requirement"],
            "location":"、".join(options["locations"]), "source_url":detail,
            "recruitment_program_type":"官网项目说明 · "+category,
            "field_source_urls":{"job_position":FEED,"location":FEED,"recruitment_program_type":FEED,
                                 "job_content":detail,"job_requirement":detail},
        }
