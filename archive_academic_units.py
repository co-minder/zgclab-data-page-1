"""Project distinct academic and public service units named by official university directories."""
import re
from urllib.parse import urljoin, urlsplit

from archive_public_source_additions import evidence_url


def unit_key(value):
    return tuple(re.findall(r"\w+", value.casefold().replace("&", " and ")))


def academic_units(group, approved, existing, public_url):
    if not group:
        return
    if (group["schema"] != "official_academic_unit_projection/v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("Academic directory intake requires its pinned capture")
    seen = {(row["kt_id"], unit_key(name)) for row in existing
            for name in (row.get("dept_name"), row.get("dept_name_en")) if name}
    expected = {"dept_name", "dept_name_en", "dept_function", "source_url"}
    for row in group["rows"]:
        kid = int(row["kt_id"])
        values, refs, route = (row[field] for field in ("values", "field_evidence", "route_evidence"))
        name, url = values["dept_name"], public_url(values["source_url"])
        if (row["tab"] != "T06" or kid not in approved or not url or refs.keys() != expected
                or values.keys() != expected or not values["dept_function"] or values["dept_name_en"] != name):
            raise ValueError("Academic unit needs an in-scope name, function and official original")
        links = {field: evidence_url(ref) for field, ref in refs.items()}
        listed = evidence_url(route["directory_href"])
        if (urlsplit(listed).hostname != urlsplit(url).hostname
                or urljoin(listed, route["directory_href"]["source_literal"]) != url
                or links["source_url"] != listed or evidence_url(route["directory_name"]) != listed
                or evidence_url(route["direct_child_heading"]) != url or links["dept_function"] != url):
            raise ValueError("Academic unit original must be the linked directory child")
        key = kid, unit_key(name)
        if key in seen:
            raise ValueError("Academic directory would duplicate an existing unit")
        seen.add(key)
        yield {"kt_id": kid, **values, "field_source_urls": links}


def apply_college_directory(group, approved, rows, public_url):
    """Fill college membership on exact names, or add a newly listed department."""
    if not group:
        return []
    if (group["schema"] != "official_college_directory_projection/v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("College directory intake requires its captured listing")
    by_name = {}
    for row in rows:
        for name in {row.get("dept_name"), row.get("dept_name_en")} - {None, ""}:
            by_name.setdefault((row["kt_id"], unit_key(name)), {})[id(row)] = row
    added = []
    seen = set()
    expected = {"dept_name", "dept_name_en", "parent_unit_name", "source_url"}
    for record in group["rows"]:
        kid = record["kt_id"]
        v, refs = record["values"], record["field_evidence"]
        if (record["tab"] != "T06" or type(kid) is not int or kid not in approved
                or v.keys() != expected or refs.keys() != expected):
            raise ValueError("Invalid or out-of-scope college directory row")
        name, parent, url = v["dept_name"], v["parent_unit_name"], public_url(v["source_url"])
        links = {field: evidence_url(ref) for field, ref in refs.items()}
        listing = links["source_url"]
        heading = record["child_heading"]
        leaf = lambda label: unit_key(re.sub(r"^(?:Department|School) of ", "", label))
        if (not url or not name or not parent or v["dept_name_en"] != name
                or refs["dept_name"]["source_literal"] != name or refs["dept_name_en"]["source_literal"] != name
                or refs["parent_unit_name"]["source_literal"] != parent or len(set(links.values())) != 1
                or urlsplit(listing).netloc != urlsplit(url).netloc
                or not urlsplit(url).path.startswith(urlsplit(listing).path.removesuffix("index.html"))
                or urljoin(listing, refs["source_url"]["source_literal"]) != url
                or evidence_url(heading) != url or leaf(heading["source_literal"]) != leaf(name)):
            raise ValueError("College membership must match the first-party listing and its child")
        key = kid, unit_key(name)
        if key in seen:
            raise ValueError("Duplicate college directory record")
        seen.add(key)
        matches = by_name.get(key, {})
        if matches:
            if len(matches) == 1:
                row = next(iter(matches.values()))
                if not row.get("parent_unit_name"):
                    row["parent_unit_name"] = parent
                    row.setdefault("field_source_urls", {})["parent_unit_name"] = listing
            continue
        added.append({"kt_id": kid, **v, "field_source_urls": links})
    return added


def apply_department_programs(group, directory, rows, public_url):
    """Attach named programs to exact department rows using sealed child pages."""
    if not group:
        return
    if (not directory or group["schema"] != "official_department_programs/v1"
            or group["capture_sha256"] != directory["capture_sha256"]):
        raise ValueError("Program capture differs from the verified college directory")
    origins = {
        (r["kt_id"], unit_key(r["values"]["dept_name"]), r["values"]["source_url"]):
        r["child_heading"]["source_sha256"] for r in directory["rows"]
    }
    targets = {}
    for row in rows:
        targets.setdefault((row["kt_id"], unit_key(row["dept_name"])), []).append(row)
    for entry in group["rows"]:
        key = entry["kt_id"], unit_key(entry["dept_name"])
        url = public_url(entry["source_url"])
        capture_hash = origins.pop((*key, url), None)
        matches = targets.get(key, [])
        if entry["tab"] != "T06" or not url or not capture_hash or len(matches) != 1 or not entry["programs"]:
            raise ValueError("Programs must bind to exactly one listed department and an official page")
        (row,) = matches
        if row.get("dept_programs"):
            raise ValueError("Existing department programs would be overwritten")
        programs = []
        for ref in entry["programs"]:
            name = ref["source_literal"]
            if (evidence_url(ref) != url or ref["source_sha256"] != capture_hash
                    or not name or len(name) > 155 or name in programs):
                raise ValueError("Program label does not match its first-party department original")
            programs.append(name)
        row["dept_programs"] = programs
        row.setdefault("field_source_urls", {})["dept_programs"] = url
