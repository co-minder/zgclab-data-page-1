"""Apply source-backed event-wide timezone statements to existing T20 slots."""
from datetime import datetime
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from archive_public_source_additions import evidence_url


IDENTITY = ("kt_id", "event_name", "session_name", "session_date", "start_time", "source_url")
ISSUERS = {"www.brookings.edu": {"www.brookings.edu"}, "www.cfr.org": {"www.cfr.org", "assets.cfr.org"}}
ANCHOR = re.compile(r"all times(?: listed below)? are in Eastern(?: (?P<offset>Standard|Daylight))? Time\.?", re.I)
SHA256 = re.compile(r"[0-9a-f]{64}")
ZONE = "America/New_York"


def _key(row):
    return tuple(row[field] for field in IDENTITY)


def apply_agenda_timezone_fills(records, group, public_url):
    """Apply only missing timezones after validating the whole signed source batch."""
    if not group:
        return
    if (group.get("schema") != "official_t20_agenda_timezone_fills/v1"
            or not re.fullmatch(r"manifest-[0-9a-f]{20}\.json", group["baseline_manifest"])
            or not SHA256.fullmatch(group["baseline_asset_sha256"])):
        raise ValueError("Unsupported archive timezone proof")
    indexed = {}
    for row in records:
        indexed.setdefault(_key(row), []).append(row)
    replacements = []
    seen = set()
    for item in group["rows"]:
        target = item["target"]
        key = _key(target)
        candidates = indexed.get(key, ())
        if (set(target) != set(IDENTITY) or len(candidates) != 1 or key in seen
                or item["previous_value"] is not None or candidates[0].get("session_timezone")
                or item["values"] != {"session_timezone": ZONE}
                or set(item["field_evidence"]) != {"session_timezone"}):
            raise ValueError("Agenda timezone must identify one existing empty field")
        ref = item["field_evidence"]["session_timezone"]
        source = public_url(evidence_url(ref))
        issuer = public_url(ref["issuer_page"])
        matching = ANCHOR.fullmatch(ref["source_literal"])
        digital = re.fullmatch(r"pdf-layout:page=([1-9][0-9]*);line=[1-9][0-9]*", ref["pointer"])
        if (not source or source != target["source_url"] or not issuer or not digital or not matching
                or not source.endswith(".pdf") or urlsplit(source).hostname not in ISSUERS.get(urlsplit(issuer).hostname, ())
                or ref["iana_basis"] != "explicit whole-program timezone heading"
                or not SHA256.fullmatch(ref["issuer_page_sha256"])
                or not SHA256.fullmatch(ref["capture_manifest_sha256"])):
            raise ValueError("Agenda timezone must bind an approved issuer and exact agenda heading")
        offset = matching["offset"]
        if offset:
            observed = datetime.fromisoformat(f"{target['session_date']}T{target['start_time']}").replace(tzinfo=ZoneInfo(ZONE))
            required = {"standard": "EST", "daylight": "EDT"}[offset.casefold()]
            if observed.tzname() != required:
                raise ValueError("Agenda timezone offset does not match the scheduled date")
        seen.add(key)
        replacements.append((candidates[0], source + "#page=" + digital[1]))
    for row, source_page in replacements:
        row["session_timezone"] = ZONE
        row.setdefault("field_source_urls", {})["session_timezone"] = source_page
