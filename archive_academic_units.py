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
