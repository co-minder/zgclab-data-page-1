"""Attach small public images to protected institution and staff views."""
import json
import re
from urllib.parse import urlsplit


REMOTE_IMAGE = re.compile(r"https://upload[.]wikimedia[.]org/wikipedia/commons/[A-Za-z0-9/%_.()~+-]+\Z")
IMAGE = re.compile(r"data:image/webp;base64,[A-Za-z0-9+/]+={0,2}\Z")
RECORD_TABLES = {
    "T15": ("T15_conference.js", ("conference_name",)),
    "T19": ("T19_research_output.js", ("title",)),
    "T20": ("T20_event_session.js", ("event_name", "session_name")),
}


def add_images(files, group, scope):
    if group.get("schema") != "zgclab.archive-public-images.v1":
        raise ValueError("Unrecognized image collection")
    logos = group["institutions"]
    if set(map(int,logos)) - scope or any(len(url)>12000 or not IMAGE.fullmatch(url) for url in logos.values()):
        raise ValueError("Institution image is outside the approved collection")
    files["index.js"] += "window.ZGCLAB_ARCHIVE_LOGOS = " + json.dumps(logos,separators=(",",":")) + ";\n"
    portraits = {}
    for item in group["staff"]:
        image = item.get("image")
        profile = item.get("profile_url")
        if profile:
            parsed = urlsplit(profile)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("Staff profile must be a public HTTPS URL")
        key = tuple(item["match"].get(field) or "" for field in ("kt_id","source_url","person_name","position"))
        if (image and (len(image)>24000 or not IMAGE.fullmatch(image)) or not (image or profile) or key[0] not in scope):
            raise ValueError("Staff image is outside the approved collection")
        entry = {"archive_portrait":image, "archive_portrait_profile":profile,
                 "archive_portrait_credit":item.get("credit")}
        entry = {field:value for field,value in entry.items() if value}
        if portraits.setdefault(key,entry)!=entry:
            raise ValueError("Conflicting public portraits")
    name = "T07_staff.js"
    marker = "window.ZGCLAB_INST_T07 = "
    rows=json.loads(files[name].removeprefix(marker).strip().removesuffix(";"))
    applied=set()
    for row in rows:
        key=tuple(row.get(field) or "" for field in ("kt_id","source_url","person_name","position"))
        if portrait:=portraits.get(key):
            row.update(portrait)
            applied.add(key)
    if portraits.keys()-applied:
        raise ValueError("Public portrait no longer matches the archive")
    if applied:
        files[name]=marker+json.dumps(rows,ensure_ascii=False,separators=(",",":"))+";\n"


    add_record_images(files, group.get("records", ()), scope)


def add_record_images(files, entries, scope):
    matches = {}
    for item in entries:
        code, match = item["table"], item["match"]
        _, title_keys = RECORD_TABLES[code]
        keys = ("kt_id", "source_url", *title_keys)
        if set(match) != set(keys) or match["kt_id"] not in scope or not all(match.values()):
            raise ValueError("Record image is outside the approved scope")
        image, source, credit = item["image"], item["source"], item["credit"]
        url = urlsplit(source)
        if len(image) > 50000 or not IMAGE.fullmatch(image):
            raise ValueError("Record image must be a small embedded WebP")
        if url.scheme != "https" or not url.hostname or url.username or url.password or not 0 < len(credit) <= 180:
            raise ValueError("Record image requires a public source and concise credit")
        key = tuple(match[name] for name in keys)
        asset = {"archive_record_image": image, "archive_record_image_source": source,
                 "archive_record_image_credit": credit}
        collection = matches.setdefault(code, {})
        if key in collection:
            raise ValueError("Repeated record image match")
        collection[key] = asset

    for code, images in matches.items():
        filename, title_keys = RECORD_TABLES[code]
        marker = f"window.ZGCLAB_INST_{code} = "
        rows = json.loads(files[filename].removeprefix(marker).strip().removesuffix(";"))
        remaining = images.copy()
        for row in rows:
            key = tuple(row.get(field) for field in ("kt_id", "source_url", *title_keys))
            if key in images:
                if key not in remaining:
                    raise ValueError("Record image matches multiple rows")
                row.update(remaining.pop(key))
        if remaining:
            raise ValueError("Public image no longer matches a published record")
        files[filename] = marker + json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + ";\n"
