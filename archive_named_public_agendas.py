"""Project publisher agenda headings into schedule and whole-event records."""
from collections import Counter
from datetime import date, datetime
import re
from zoneinfo import ZoneInfo

from archive_public_source_additions import evidence_url


def named_public_agendas(group, queue, scope, public_url):
    if not group:
        return [], []
    if (group["schema"] != "public-brookings-named-agenda-rows-v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_manifest_sha256"])
            or not queue or queue["target"] != "T20"):
        raise ValueError("Named agenda must come from the matching original-table queue and capture")
    seeds = {(seed["kt_id"], seed["candidate_url"]): seed for seed in queue["seeds"]}
    parents = {}
    provenance = {}
    event_rows = []
    session_rows = []
    seen = set()

    def official_receipts(kid, url, refs):
        if (kid not in scope or (kid, url) not in seeds or public_url(url) != url
                or not re.fullmatch(r"https://www\.brookings\.edu/events/[a-z0-9-]+/", url)):
            raise ValueError("Named agenda requires the original official event candidate")
        if (any(evidence_url(ref) != url or not ref["pointer"].startswith("/html/") for ref in refs)
                or len({(ref["source_id"], ref["source_sha256"]) for ref in refs}) != 1):
            raise ValueError("Agenda facts must reflect the same official page capture")
        return refs[0]["source_sha256"]

    def parse_long_date(label):
        return datetime.strptime(label, "%A, %B %d, %Y").date().isoformat()

    required = {"event_name", "source_url", "start_date", "end_date"}
    for parent in group["official_event_parents"]:
        kid = int(parent["kt_id"])
        values, refs = parent["values"], parent["field_evidence"]
        url = values["source_url"]
        key = kid, url
        lifecycle = parent["lifecycle_evidence"]
        now_past = lifecycle["source_literal"] == "Past Event"
        if (key in parents or refs.keys() != values.keys() or not required <= values.keys()
                or not now_past or refs["event_name"]["source_literal"] != values["event_name"]
                or refs["source_url"]["source_literal"] != url):
            raise ValueError("Whole event requires an official past event heading and dates")
        digest = official_receipts(kid, url, [lifecycle, *refs.values()])
        day = values["start_date"]
        if day != values["end_date"] or any(parse_long_date(refs[k]["source_literal"]) != day for k in ("start_date","end_date")):
            raise ValueError("Named agenda supports an explicitly dated single-day event")
        if values.get("location") and refs["location"]["source_literal"] != values["location"]:
            raise ValueError("Agenda location must match the official venue")
        clock_keys = {"start_time", "end_time", "event_timezone"}
        period = None
        if values.keys() & clock_keys:
            clock_text = refs["start_time"]["source_literal"]
            timing = re.fullmatch(r"(\d{1,2}:\d{2} [ap]m) - (\d{1,2}:\d{2} [ap]m) (EST|EDT)", clock_text, re.I)
            if not timing or any(refs[k]["source_literal"] != clock_text for k in clock_keys):
                raise ValueError("Whole event clock must be explicit in the original")
            times = tuple(datetime.strptime(timing[i].upper(), "%I:%M %p").strftime("%H:%M") for i in (1, 2))
            start, end = times
            tz = values["event_timezone"]
            local = datetime.fromisoformat(f"{day}T{start}").replace(tzinfo=ZoneInfo("America/New_York"))
            if times != (values["start_time"],values["end_time"]) or start >= end or tz != "America/New_York" or local.tzname() != timing[3].upper():
                raise ValueError("Whole event clock does not match the published local times")
            period = f"{day} {start}–{end} {timing[3].upper()}"
        parents[key] = day, values["event_name"], digest, parent["session_count"]
        seed = seeds[key]
        provenance[key] = tuple(sorted({ref["dataset"] for ref in seed["provenance"]}))
        event = {
            "conference_name": values["event_name"], "conference_name_en": values["event_name"],
            "conference_type": "公开活动", "start_date": day, "end_date": day,
            "schedule_basis": "主办方活动页标为往期",
        }
        if values.get("location"):
            event["location"] = values["location"]
        if period:
            event["host_event_period"] = period
        event_rows.append({"kt_id": kid, "source_url": url, **event,
                           "field_source_urls": dict.fromkeys(event, url)})
    sessions_required = {"event_name", "session_name", "session_date", "source_url"}
    counts = Counter()
    for session in group["rows"]:
        kid = int(session["kt_id"])
        values, refs, binding = session["values"], session["field_evidence"], session["event_binding"]
        url = values["source_url"]
        key = kid, url
        day, name, parent_digest, _ = parents[key]
        identity = key + (values["session_name"],)
        if (session["tab"] != "T20" or values.keys() != sessions_required or refs.keys() != sessions_required
                or identity in seen or values["session_date"] != day or values["event_name"] != name
                or binding["canonical_url"]["source_literal"] != url
                or binding["agenda_heading"]["source_literal"] != "Agenda"
                or parse_long_date(binding["whole_event_date"]["source_literal"]) != day
                or binding["agenda_day"]["source_literal"] != date.fromisoformat(day).strftime("%B %-d")
                or refs["session_name"]["source_literal"] != values["session_name"]
                or official_receipts(kid,url,[*refs.values(),*binding.values()]) != parent_digest):
            raise ValueError("Named session must match its event, date and official agenda heading")
        seen.add(identity)
        counts[key] += 1
        named_session = {**values, "time_basis": "主办方列明分场，未公布逐场时刻"}
        session_rows.append((kid,named_session,provenance[key]))
    if dict(counts) != {key: fields[3] for key, fields in parents.items()}:
        raise ValueError("Whole events and named sessions must have matching agenda counts")
    return event_rows, session_rows
