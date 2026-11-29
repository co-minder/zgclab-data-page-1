"""Project organizer schedules alongside existing participation dates."""
from datetime import date
import re
from urllib.parse import urlsplit

SOURCE_KIND = "organizer_conference_directory_card"
FIELDS = {"location", "organizers"}


def key(target):
    if target["tab"] != "T15":
        raise ValueError("An organizer schedule must target a meeting")
    return target["ktid"], target["conference_name"], target["source_url"]


def source_url(source):
    url = source["url"]
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or
            source["method"] != SOURCE_KIND or not source["publisher"] or
            not re.fullmatch(r"[a-f0-9]{64}", source["source_sha256"]) or
            not source["locator"].startswith("/html/") or not source["quote"]):
        raise ValueError("Organizer schedule has no qualified calendar source")
    return url


def host_calendar(delivery, group, baseline_sha):
    if group is None:
        return {}
    if (group["schema"] != "zgclab.organizer-host-schedule-pilot.v1"
            or group["baseline_delivery_sha256"] != baseline_sha):
        raise ValueError("Organizer schedules require their exact archive baseline")
    meetings = [row for row in delivery if row["tab"] == "T15"]
    if group["baseline_t15_rows"] != len(meetings):
        raise ValueError("Organizer schedule meeting baseline differs")
    updates = {}
    for item in group["first_fills"]:
        match_key = key(item["target"])
        kid, title, origin = match_key
        matches = [
            row for row in meetings
            if row["ktid"] == kid and row["fields"].get("conference_name") == title and
            row["fields"].get("source_url") == origin
        ]
        if len(matches) != 1 or match_key in updates:
            raise ValueError("Organizer schedule must bind exactly one existing institution event")
        row = matches[0]
        prior = item["prior_source"]
        if not any(ref.get("source_id") == prior["source_id"] and ref.get("url") == origin
                   for ref in row["citations"]):
            raise ValueError("Organizer query does not match the original participation citation")
        for field, value in item["expected_prior_fields"].items():
            if (row["fields"].get(field) or "") != value:
                raise ValueError("An organizer schedule cannot overwrite revised evidence")
        values = item["fields"]
        if not values or not values.keys() <= FIELDS or set(item["field_evidence"]) != values.keys():
            raise ValueError("Unexpected organizer fields")
        links = {}
        for field, value in values.items():
            refs = item["field_evidence"][field]
            if row["fields"].get(field) or not isinstance(value, str) or not value.strip() or len(refs) != 1:
                raise ValueError("Organizer schedule must fill a blank using one source")
            links[field] = source_url(refs[0])
        updates[match_key] = (row, dict(values), links)
    if len(group["whole_event_schedules"]) != len(updates):
        raise ValueError("Schedule and first-fill counts differ")
    output = {}
    for item in group["whole_event_schedules"]:
        row, values, links = updates.pop(key(item["target"]))
        scope = item["scope_evidence"]
        start, appearance, end = (scope[name] for name in ("start_date", "participant_appearance_date", "end_date"))
        if (scope["scope"] != "whole_conference_schedule" or scope["prior_date_scope"] != "participant_appearance"
                or appearance != row["fields"].get("start_date") or not start <= appearance <= end
                or any(date.fromisoformat(day).isoformat() != day for day in (start, appearance, end))
                or item["conference_location"] != (values.get("location") or row["fields"].get("location"))):
            raise ValueError("Organizer interval does not match the participation scope")
        values.update(host_event_period=f"{start} 至 {end}", participant_appearance_date=appearance)
        links.update(host_event_period=source_url(item["source"]), participant_appearance_date=item["target"]["source_url"])
        output[id(row)] = values, links
    return output
