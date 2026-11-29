#!/usr/bin/env python3
"""Create the encrypted static Pages deployment in docs/. Password stays local."""
from __future__ import annotations

import argparse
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-dir", type=Path, default=HERE / "data" / "institutions",
                        help="Use previously verified private archive inputs")
    parser.add_argument("--output-dir", type=Path, default=OUT, help="Build to an isolated directory")
    args = parser.parse_args()
    output = args.output_dir
    password = os.environ.get("ZGCLAB_BUILD_PASSWORD")
    if password is None and PASSWORD_FILE.is_file():
        password = PASSWORD_FILE.read_text().rstrip("\r\n")
    if password is None:
        password = getpass.getpass("Pages access password: ")
    if not password:
        raise SystemExit("Password cannot be empty")
    previous = None
    if (output / "index.html").is_file():
        match = re.search(r'data-manifest="([^"]+)"', (output / "index.html").read_text())
        if match and (output / match[1]).is_file():
            previous = json.loads((output / match[1]).read_text())
    salt = base64.b64decode(previous["salt"]) if previous else os.urandom(16)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(password.encode())
    aes = AESGCM(key)
    if previous:
        try:
            encrypted = (output / previous["assets"]["index.html"]).read_bytes()
            aes.decrypt(encrypted[:12], encrypted[12:], b"index.html")
        except Exception:
            previous = None
            salt = os.urandom(16)
            key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(password.encode())
            aes = AESGCM(key)
    paths = [HERE / name for name in ["index.html", "styles.css", "app.js", "core.js", "query.js", "explorer.js", "tools.js", "service-config.js", "service-client.js", "projects.js", "projects.css", "research.js", "research.css", "assistant.js", "assistant.css", "systems/systems.js", "systems/echarts.min.js"]]
    archive = args.archive_dir
    archive_tabs = sorted(archive.glob("T[0-9][0-9]_*.js"))
    expected = [f"T{index:02}" for index in range(1, 21)]
    if [path.name[:3] for path in archive_tabs] != expected:
        raise SystemExit("Build all 20 institution archive snapshots before publishing.")
    paths += [HERE / "admin/admin.js", HERE / "admin/admin.css"]
    paths += sorted((HERE / "data").glob("*.js"))
    meta = json.loads((HERE / "data/meta.js").read_text().split("=", 1)[1].strip().removesuffix(";"))
    paths += sorted((HERE / "data/details" / meta["version"]).glob("*.js"))
    simulation = HERE / "data/simulation/meta.js"
    if simulation.is_file():
        sim_meta = json.loads(simulation.read_text().split("=", 1)[1].strip().removesuffix(";"))
        paths += sorted((HERE / "data/simulation").glob("*.js"))
        paths += sorted((HERE / "data/simulation/details" / sim_meta["version"]).glob("*.js"))
    (output / "encrypted").mkdir(parents=True, exist_ok=True)
    assets = {}
    total_bytes = 0
    reused = 0
    archive_paths = [archive / "index.js", *archive_tabs]
    if (rsi_preview := archive / "rsi.js").is_file():
        archive_paths.append(rsi_preview)
    archive_assets = [(f"data/institutions/{path.name}", path) for path in archive_paths]
    files = [(path.relative_to(HERE).as_posix(), path) for path in paths] + archive_assets
    for name, path in files:
        raw = path.read_bytes()
        if previous and name in previous["assets"]:
            old_name = previous["assets"][name]
            old_data = (output / old_name).read_bytes()
            if gzip.decompress(aes.decrypt(old_data[:12], old_data[12:], name.encode())) == raw:
                assets[name] = old_name
                total_bytes += len(old_data)
                reused += 1
                continue
        iv = os.urandom(12)
        data = iv + aes.encrypt(iv, gzip.compress(raw, compresslevel=9, mtime=0), name.encode())
        encrypted_name = "encrypted/" + hashlib.sha256(data).hexdigest() + ".bin"
        (output / encrypted_name).write_bytes(data)
        assets[name] = encrypted_name
        total_bytes += len(data)
    manifest = {
        "version": hashlib.sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()[:20],
        "salt": base64.b64encode(salt).decode(), "iterations": ITERATIONS,
        "cipher": "AES-256-GCM", "kdf": "PBKDF2-SHA256", "assets": assets,
    }
    name = "manifest-" + manifest["version"] + ".json"
    (output / name).write_text(json.dumps(manifest, separators=(",", ":")))
    gate_assets = {name: (HERE / name).read_bytes() for name in ("access.js", "access.css")}
    for asset, content in gate_assets.items():
        (output / asset).write_bytes(content)
    (output / "favicon.svg").write_bytes((HERE / "favicon.svg").read_bytes())
    gate_version = hashlib.sha256(gate_assets["access.js"] + gate_assets["access.css"]).hexdigest()[:20]
    gate = (HERE / "access.html").read_text().replace("ACCESS_MANIFEST", name).replace("ACCESS_VERSION", gate_version)
    (output / "index.html").write_text(gate)
    (output / ".nojekyll").touch()
    print(json.dumps({"out": str(output), "version": manifest["version"], "encrypted_assets": len(assets), "reused_assets": reused, "encrypted_mb": round(total_bytes / 1024 / 1024, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
