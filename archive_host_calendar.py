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


def education_scheduled_events(group, approved, existing, public_url):
    if not group:
        return
    if group["schema"] != "official_education_scheduled_incidents/v1":
        raise ValueError("Unexpected education calendar schema")
    source = group["source"]
    url = public_url(source["source_url"])
    if (not url or source["source_kind"] != "official_professional_education_term_table"
            or not re.fullmatch(r"[a-f0-9]{64}", source["source_sha256"])):
        raise ValueError("Education schedule requires the official calendar original")
    seen = {(r["kt_id"], r["conference_name"].casefold(), r.get("start_date")) for r in existing}
    required = {"conference_name", "conference_name_en", "conference_type", "start_date", "source_url"}
    for row in group["rows"]:
        kid = int(row["kt_id"])
        values = row["values"]
        evidence = row["field_evidence"]
        day = values["start_date"]
        key = kid, values["conference_name"].casefold(), day
        if (kid not in approved or row["tab"] != "T15" or values["source_url"] != url
                or not required <= values.keys() or not values.keys() <= required | {"location"}
                or evidence.keys() != values.keys() or date.fromisoformat(day).isoformat() != day
                or row["source_fields"]["schedule_status"] != "officially_scheduled"
                or any(ref["source_url"] != url or ref["source_sha256"] != source["source_sha256"]
                       or ref["source_id"] != source["source_id"] or not ref["pointer"] for ref in evidence.values())):
            raise ValueError("Education event fields need exact calendar references")
        if key not in seen:
            seen.add(key)
            yield {"kt_id": kid, **values, "schedule_basis": "校方日历所列排期",
                   "field_source_urls": {key: url for key in sorted(values.keys() | {"schedule_basis"})}}


def fill_official_event_topics(rows, fills, public_url):
    for item in fills:
        target = int(item["ktid"]), item["target_conference_name"], item["target_source_url"], item["target_start_date"]
        matches = [row for row in rows if (row["kt_id"], row["conference_name"], row["source_url"], row.get("start_date")) == target]
        (receipt,) = item["field_evidence"]["topic"]
        if len(matches) > 1:
            matches = [row for row in matches if
                       row.get("event_field_evidence", {}).get("conference_type", {}).get("url") == receipt["official_event_url"]]
        topic = item["patch"]["topic"]
        origin = public_url(receipt["url"])
        if (item["tab"] != "T15" or len(matches) != 1 or matches[0].get("topic") or origin != target[2]
                or not topic or not receipt["locator"] or not receipt["quote"]
                or not re.fullmatch(r"[a-f0-9]{64}", receipt["sha256"])):
            raise ValueError("Event topic must fill a unique existing meeting with exact source evidence")
        matches[0]["topic"] = topic
        matches[0].setdefault("field_source_urls", {})["topic"] = origin


def official_education_event_pages(group, approved, existing, public_url):
    """Match whole public events to the organizer's directory and event pages."""
    if not group:
        return
    if (group["schema"] != "official_education_scheduled_incidents/v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("Official education pages require an archived source capture")
    sources = {(item["source_id"], item["source_sha256"], item["source_url"]) for item in group["sources"]}

    def link(ref):
        url = public_url(ref["source_url"])
        if (not url or not ref["pointer"] or (ref["source_id"], ref["source_sha256"], url) not in sources):
            raise ValueError("Education activity fields must cite an exact source page")
        return url

    seen = {(row["kt_id"], row["conference_name"].casefold(), row.get("start_date")) for row in existing}
    required = {"conference_name", "conference_name_en", "start_date", "end_date", "location", "source_url"}
    for row in group["rows"]:
        kid = int(row["kt_id"])
        values, refs, route = (row[field] for field in ("values", "field_evidence", "route_evidence"))
        first, last = values["start_date"], values["end_date"]
        url = public_url(values["source_url"])
        if (row["tab"] != "T15" or kid not in approved or not url
                or not required <= values.keys() or not values.keys() <= required | {"conference_type"}
                or refs.keys() != values.keys()
                or not date.fromisoformat(first).isoformat() == first <= last == date.fromisoformat(last).isoformat()
                or row["source_fields"]["schedule_status"] != "official_listing_past"
                or refs["source_url"]["quote"] != url or route["catalog"]["quote"] != url
                or link(route["catalog"]) != link(refs["source_url"])
                or link(route["official_event_status"]) != url or route["official_event_status"]["quote"] != "Past Event"
                or link(route["issuer_program_statement"]) != url):
            raise ValueError("Past education activity must match the listed organizer event and dates")
        links = {key: link(ref) for key, ref in refs.items()}
        if any(ref != url for key, ref in links.items() if key != "source_url"):
            raise ValueError("Education event content must be sourced from the exact event page")
        key = kid, values["conference_name"].casefold(), first
        if key not in seen:
            seen.add(key)
            links["schedule_basis"] = url
            yield {"kt_id": kid, **values, "schedule_basis": "主办方活动页标为往期", "field_source_urls": links}


def official_academic_forum_series(group, approved, existing, public_url):
    if not group:
        return
    if (group["schema"] != "official_education_scheduled_incidents/v1"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("Academic forum series requires official source capture")
    from archive_public_source_additions import evidence_url
    from urllib.parse import urljoin
    labels = {"officially_reported_held": "校方档案确认已举办", "official_save_the_date": "校方预告日期"}
    seen = {(row["kt_id"], row["conference_name"].casefold(), row.get("start_date")) for row in existing}
    required = {"conference_name","conference_name_en","conference_type","organizers","source_url","start_date"}
    for row in group["rows"]:
        kid = int(row["kt_id"])
        v, refs, route = (row[k] for k in ("values","field_evidence","route_evidence"))
        status = row["source_fields"]["schedule_status"]
        day, url = v["start_date"], public_url(v["source_url"])
        if (row["tab"] != "T15" or kid not in approved or not url
                or not required <= v.keys() or not v.keys() <= required | {"location"}
                or v.keys() != refs.keys() or status not in labels
                or date.fromisoformat(day).isoformat() != day or evidence_url(route["status"]) != url):
            raise ValueError("Forum edition needs an official event, status and date")
        links = {field:evidence_url(ref) for field,ref in refs.items()}
        series = evidence_url(route["series_host"])
        if (links["organizers"] != series or links["source_url"] != series
                or urljoin(series, refs["source_url"]["source_literal"]) != url
                or links["conference_name"] != url or links["start_date"] != url
                or urlsplit(series).hostname != urlsplit(url).hostname):
            raise ValueError("Forum edition lacks a matching organizer listing")
        key = kid, v["conference_name"].casefold(), day
        if key not in seen:
            seen.add(key)
            links["schedule_basis"] = url
            yield {"kt_id":kid, **v, "schedule_basis":labels[status], "field_source_urls":links}


def community_education_events(group, approved, existing, public_url):
    if not group:
        return
    if group.get("schema") != "official_community_education_events/v1":
        raise ValueError("Unexpected public event catalog schema")
    seen = {(row["kt_id"], row["source_url"]) for row in existing}
    required = {"conference_name", "conference_type", "start_date", "end_date", "schedule_basis", "source_url"}
    for item in group["rows"]:
        kid, values = item["kt_id"], item["values"]
        if kid not in approved:
            continue
        url = public_url(values["source_url"])
        origin = urlsplit(url or "")
        catalog = urlsplit(item["catalog_url"])
        first, last = values["start_date"], values["end_date"]
        if (not url or origin.netloc not in {"academy.openai.com", "forum.openai.com"}
                or catalog.netloc != origin.netloc or catalog.scheme != "https"
                or catalog.path != "/public/events" or catalog.query != "state=past"
                or not re.fullmatch(r"/public/(?:clubs/[a-z0-9-]+/)?events/[a-z0-9-]+", origin.path)
                or not required <= values.keys() <= required | {"location"}
                or not date.fromisoformat(first).isoformat() == first <= last == date.fromisoformat(last).isoformat()
                or any(not re.fullmatch(r"[a-f0-9]{64}", item[k]) for k in ("source_sha256", "catalog_sha256"))):
            raise ValueError("Public event fields require a matching organizer detail page")
        key = kid, url
        if key not in seen:
            seen.add(key)
            yield {"kt_id": kid, **values, "source_url": url,
                   "field_source_urls": {name: url for name in sorted(values)}}


def fill_community_event_details(rows, details, source_group, approved):
    if not details:
        return
    if details["schema"] != "zgclab.t15-community-event-details.v1" or not source_group:
        raise ValueError("Community event details require their public event originals")
    indexed = {(row["kt_id"], row.get("source_url"), row.get("start_date")): row for row in rows}
    sources = {(item["kt_id"], item["values"]["source_url"], item["values"]["start_date"]): item
               for item in source_group["rows"]}
    for item in details["rows"]:
        kid = item["kt_id"]
        if kid not in approved:
            continue
        key = (kid, item["source_url"], item["start_date"])
        source, row = sources[key], indexed.pop(key)
        if (source["source_sha256"] != item["source_sha256"]
                or row["conference_name"] != item["conference_name"]
                or not re.fullmatch(r"[a-f0-9]{64}", item["topic_input_sha256"])
                or not re.fullmatch(r"/props/pageProps/event/description/\d+", item["topic_pointer"])
                or len(item["topic"]) > 110 or not re.search(r"[\u4e00-\u9fff]", item["topic"])
                or row.get("topic")):
            raise ValueError("Community event topic requires the same source and event scope")
        links = {"topic": key[1]}
        row["topic"] = item["topic"]
        if "location" in item:
            if (row.get("location") or not item["location"]
                    or not re.fullmatch(r"/props/pageProps/event/description/\d+", item["location_pointer"])):
                raise ValueError("Community event venue requires an explicit official entry")
            row["location"] = item["location"]
            links["location"] = key[1]
        row.setdefault("field_source_urls", {}).update(links)


def issuer_earnings_events(group, approved, existing, public_url):
    if not group:
        return
    from urllib.parse import urljoin
    from archive_public_source_additions import evidence_url
    if group["schema"] != "official_issuer_earnings_calendar/v1" or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"]):
        raise ValueError("Issuer calendar requires its exact public capture")
    seen = {(row["kt_id"], row.get("source_url")) for row in existing}
    required = {"conference_name", "conference_name_en", "conference_type", "start_date", "source_url"}
    for item in group["rows"]:
        kid = int(item["kt_id"])
        if kid not in approved:
            continue
        values, refs, route = (item[k] for k in ("values", "field_evidence", "route_evidence"))
        url = public_url(values["source_url"])
        day = values["start_date"]
        index = evidence_url(route["series_edge"])
        root = urlsplit(index)
        if (item["tab"] != "T15" or not url or values.keys() != required or refs.keys() != required
                or root.hostname != urlsplit(url).hostname or root.path != "/news-events/ir-calendar/past"
                or urljoin(index, route["series_edge"]["source_literal"]) != url
                or evidence_url(route["series_date"]) != index or evidence_url(refs["source_url"]) != index
                or any(evidence_url(refs[key]) != url for key in required - {"source_url"})
                or date.fromisoformat(day).isoformat() != day
                or item["source_fields"]["schedule_status"] != "official_past_calendar_listing"):
            raise ValueError("Investor event does not match the original issuer calendar and detail page")
        if (kid, url) not in seen:
            seen.add((kid, url))
            yield {"kt_id": kid, **values, "schedule_basis": "发行人官网历史活动日历",
                   "field_source_urls": {k: url for k in sorted(required | {"schedule_basis"})}}


def civilian_main_events(group, approved, existing, public_url):
    if not group:
        return
    from urllib.parse import urljoin
    from archive_public_source_additions import evidence_url
    if (group["schema"]!="official_civilian_main_event_projection/v1"
            or not re.fullmatch(r"[a-f0-9]{64}",group["capture_sha256"])):
        raise ValueError("Main event rows require an official public catalog")
    required={"conference_name","conference_name_en","conference_type","start_date","source_url"}
    optional={"location","organizers","organization_roles"}
    seen={(r["kt_id"],r.get("source_url")) for r in existing}
    for item in group["rows"]:
        kid,values,refs,route,scope=(int(item["kt_id"]),item["values"],item["field_evidence"],
                                    item["route_evidence"],item["source_fields"])
        if kid not in approved:
            continue
        url=public_url(values["source_url"])
        index=evidence_url(route["directory_edge"])
        target=urljoin(index,route["directory_edge"]["source_literal"])
        day=values["start_date"]
        record_scope=scope["record_scope"]
        if (item["tab"]!="T15" or not url or not public_url(index) or (kid,url) in seen
                or not required <= values.keys() <= required | optional or refs.keys()!=values.keys()
                or date.fromisoformat(day).isoformat()!=day or urlsplit(index).hostname!=urlsplit(url).hostname
                or any(evidence_url(ref)!=url for ref in refs.values())):
            raise ValueError("Whole event must match original official title, date and catalog")
        if record_scope=="standalone_webinar":
            if target!=url or evidence_url(route["directory_date"])!=index:
                raise ValueError("Webinar date requires the matching directory entry")
            label="官方教育活动目录所列日期"
        elif record_scope=="main_event":
            if evidence_url(route["event_landing_canonical"])!=target or evidence_url(route["webcast_format"])!=url:
                raise ValueError("Main event announcement must match the catalog and original agenda")
            label="主办方公布的活动日期"
        else:
            raise ValueError("A sub-session does not belong in whole events")
        seen.add((kid,url))
        yield {"kt_id":kid,**values,"schedule_basis":label,
               "field_source_urls":dict.fromkeys(sorted(values.keys() | {"schedule_basis"}),url)}

def official_cfr_education_webinars(group, queue, approved, existing, public_url):
    """Project visible publisher dates for education webinars. No session clock is implied."""
    if not group:
        return
    from datetime import datetime, timezone
    from archive_customer_tables import ORIGINAL_CHANNELS
    from archive_public_source_additions import evidence_url
    if (group["schema"] != "public-cfr-education-event-v1" or not queue or queue["target"] != "T20"
            or not re.fullmatch(r"[a-f0-9]{64}", group["capture_sha256"])):
        raise ValueError("Webinar records require archived publisher pages and source-table references")
    seeds = {(row["kt_id"], row["candidate_url"]): row for row in queue["seeds"]}
    seeded = set()
    current = {(row["kt_id"], str(row.get("source_url","")).rstrip("/")) for row in existing}
    required = {"conference_name", "conference_type", "start_date", "location", "source_url"}
    for row in group["rows"]:
        kid = row["kt_id"]
        values, fields, basis = row["values"], row["field_evidence"], row["calendar_basis"]
        url = public_url(values["source_url"])
        key = kid, url
        if (kid not in approved or key not in seeds or key in seeded or row["tab"] != "T15" or not url
                or not re.fullmatch(r"https://www\.cfr\.org/education/events/[a-z0-9-]+", url)
                or values.keys() != required or fields.keys() != required):
            raise ValueError("Webinar must match its archived original-table candidate")
        receipt = [*fields.values(), basis]
        if (any(evidence_url(ref) != url for ref in receipt)
                or len({ref["source_sha256"] for ref in receipt}) != 1):
            raise ValueError("Webinar content must cite one exact publisher page")
        time = datetime.fromisoformat(basis["source_literal"])
        day = values["start_date"]
        if (datetime.strptime(fields["start_date"]["source_literal"], "%B %d, %Y").date().isoformat() != day
                or time.tzinfo is None or time.astimezone(timezone.utc).date().isoformat() != day
                or values["conference_name"] != fields["conference_name"]["source_literal"]
                or fields["conference_type"]["source_literal"] != "Webinar" or values["conference_type"] != "线上研讨会"
                or fields["location"]["source_literal"] != "Virtual event" or values["location"] != "线上"
                or fields["source_url"]["source_literal"] != url):
            raise ValueError("Webinar fields must match the publisher's visible titles and dates")
        seeded.add(key)
        if key not in current:
            channels = {ORIGINAL_CHANNELS[ref["dataset"]] for ref in seeds[key]["provenance"]}
            links = dict.fromkeys(sorted(required | {"schedule_basis"}), url)
            yield {"kt_id": kid, **values, "schedule_basis": "主办方活动页所列公开日期",
                   "source_channel": "、".join(sorted(channels)), "field_source_urls": links}
