"""Fill missing publication metadata from explicitly cited publisher originals."""
from collections import defaultdict
from datetime import date
import re

from archive_public_source_additions import evidence_url


def apply_research_metadata(records, group, public_url):
    if not group:
        return
    if (group["schema"] != "zgclab.t19-official-field-backfill.v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["baseline_sha256"])):
        raise ValueError("Publication metadata requires its sealed source batch")
    by_work = defaultdict(list)
    for row in records:
        by_work[(row["kt_id"], row["source_url"], row["title"])].append(row)
    updates = []
    seen = set()
    allowed = {"authors", "publication_period", "published_date"}
    for item in group["rows"]:
        identity = item["match"]
        key = item["kt_id"], identity["source_url"], identity["title"]
        members = by_work.get(key, ())
        values, refs = item["fields"], item["field_evidence"]
        if (item["tab"] != "T19" or len(members) != 1 or key in seen
                or not values or not values.keys() <= allowed or refs.keys() != values.keys()
                or any(members[0].get(field) for field in values)):
            raise ValueError("Publication metadata must target unique missing fields of an existing work")
        seen.add(key)
        links = {}
        for field, value in values.items():
            evidence = refs[field]
            urls = [public_url(evidence_url(ref)) for ref in evidence]
            if not urls or any(not url for url in urls):
                raise ValueError("Publication field is missing an original source")
            if field == "authors":
                if (not isinstance(value, list) or not value or any(url != key[1] for url in urls)
                        or any(not isinstance(author, str) or not author.strip() or len(author) > 120 for author in value)):
                    raise ValueError("Authors must come from the existing work's own publication")
            elif field == "publication_period":
                period = re.fullmatch(r"([0-9]{4})年（第([0-9]+)期）", value)
                if (period is None or len(evidence) != 2 or evidence[1]["quote"] != key[1]
                        or urls[0] != urls[1]
                        or evidence[0]["quote"] != f"BPEA | {period[1]} No. {period[2]}"):
                    raise ValueError("Publication period must match the issue caption and its original work link")
            elif field == "published_date":
                updated = members[0].get("updated_date")
                if (date.fromisoformat(value).isoformat() != value or (updated and value > updated)
                        or len(evidence) != 1 or urls[0] != key[1]
                        or evidence[0].get("json_pointer") != "/datePublished"
                        or evidence[0]["quote"][:10] != value):
                    raise ValueError("The exact publication day must be identified separately from updates")
            links[field] = urls[0]
        updates.append((members[0], values, links))
    for row, values, links in updates:
        row.update(values)
        row.setdefault("field_source_urls", {}).update(links)
