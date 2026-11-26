#!/usr/bin/env python3
"""Create the encrypted static Pages deployment in docs/. Password stays local."""
from __future__ import annotations

import base64
import getpass
import gzip
import hashlib
import json
import os
import re
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

HERE = Path(__file__).resolve().parent
OUT = HERE / "docs"
PASSWORD_FILE = HERE / ".runtime" / "pages-password"
ITERATIONS = 600_000


def main() -> None:
    password = os.environ.get("ZGCLAB_BUILD_PASSWORD")
    if password is None and PASSWORD_FILE.is_file():
        password = PASSWORD_FILE.read_text().rstrip("\r\n")
    if password is None:
        password = getpass.getpass("Pages access password: ")
    if not password:
        raise SystemExit("Password cannot be empty")
    previous = None
    if (OUT / "index.html").is_file():
        match = re.search(r'data-manifest="([^"]+)"', (OUT / "index.html").read_text())
        if match and (OUT / match[1]).is_file():
            previous = json.loads((OUT / match[1]).read_text())
    salt = base64.b64decode(previous["salt"]) if previous else os.urandom(16)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(password.encode())
    aes = AESGCM(key)
    if previous:
        try:
            encrypted = (OUT / previous["assets"]["index.html"]).read_bytes()
            aes.decrypt(encrypted[:12], encrypted[12:], b"index.html")
        except Exception:
            previous = None
            salt = os.urandom(16)
            key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(password.encode())
            aes = AESGCM(key)
    paths = [HERE / name for name in ["index.html", "styles.css", "app.js", "core.js", "query.js", "explorer.js", "tools.js", "service-config.js", "service-client.js", "projects.js", "projects.css", "research.js", "research.css", "assistant.js", "assistant.css", "systems/systems.js", "systems/echarts.min.js"]]
    archive = HERE / "data" / "institutions"
    archive_tabs = sorted(archive.glob("T[0-9][0-9]_*.js"))
    if [path.name[:3] for path in archive_tabs] != [f"T{index:02}" for index in range(1, 16)]:
        raise SystemExit("Build the 15 institution archive snapshots in data/institutions/ before publishing.")
    paths += [HERE / "admin/admin.js", HERE / "admin/admin.css", archive / "index.js", *archive_tabs]
    paths += sorted((HERE / "data").glob("*.js"))
    meta = json.loads((HERE / "data/meta.js").read_text().split("=", 1)[1].strip().removesuffix(";"))
    paths += sorted((HERE / "data/details" / meta["version"]).glob("*.js"))
    simulation = HERE / "data/simulation/meta.js"
    if simulation.is_file():
        sim_meta = json.loads(simulation.read_text().split("=", 1)[1].strip().removesuffix(";"))
        paths += sorted((HERE / "data/simulation").glob("*.js"))
        paths += sorted((HERE / "data/simulation/details" / sim_meta["version"]).glob("*.js"))
    (OUT / "encrypted").mkdir(parents=True, exist_ok=True)
    assets = {}
    total_bytes = 0
    reused = 0
    for path in paths:
        name = path.relative_to(HERE).as_posix()
        raw = path.read_bytes()
        if previous and name in previous["assets"]:
            old_name = previous["assets"][name]
            old_data = (OUT / old_name).read_bytes()
            if gzip.decompress(aes.decrypt(old_data[:12], old_data[12:], name.encode())) == raw:
                assets[name] = old_name
                total_bytes += len(old_data)
                reused += 1
                continue
        iv = os.urandom(12)
        data = iv + aes.encrypt(iv, gzip.compress(raw, compresslevel=9, mtime=0), name.encode())
        encrypted_name = "encrypted/" + hashlib.sha256(data).hexdigest() + ".bin"
        (OUT / encrypted_name).write_bytes(data)
        assets[name] = encrypted_name
        total_bytes += len(data)
    manifest = {
        "version": hashlib.sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()[:20],
        "salt": base64.b64encode(salt).decode(), "iterations": ITERATIONS,
        "cipher": "AES-256-GCM", "kdf": "PBKDF2-SHA256", "assets": assets,
    }
    name = "manifest-" + manifest["version"] + ".json"
    (OUT / name).write_text(json.dumps(manifest, separators=(",", ":")))
    for asset in ["access.js", "access.css", "favicon.svg"]:
        (OUT / asset).write_bytes((HERE / asset).read_bytes())
    gate = (HERE / "access.html").read_text().replace("ACCESS_MANIFEST", name).replace("ACCESS_VERSION", manifest["version"])
    (OUT / "index.html").write_text(gate)
    (OUT / ".nojekyll").touch()
    print(json.dumps({"out": str(OUT), "version": manifest["version"], "encrypted_assets": len(assets), "reused_assets": reused, "encrypted_mb": round(total_bytes / 1024 / 1024, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
