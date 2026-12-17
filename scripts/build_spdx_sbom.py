"""Build a machine-readable SPDX 2.3 SBOM (JSON) for Stile.

Reads the facts from the repo so the file cannot drift from what the image
is built from:

  Dockerfile               base image and apk packages
  nginx/, docker-entrypoint.d/, sites/*.conf.template, compose.yaml
                           Stile's own files, listed with SHA-1 and SHA-256

This describes the source, not a built image. The base image is a floating
tag (nginx-unprivileged:stable-alpine) and openssl is installed unpinned, so
their versions resolve at build time and are not asserted here. For exact
versions, scan the built image with ./sbom.sh (ADMIN_GUIDE.md section 8).

Stile has no license file and no version number yet, so both are
NOASSERTION. Parked sites (sites/*.conf.template.off) are not rendered and
are left out.

The output is only rewritten when its content changes. The creation time
and document namespace are new on every run, so they are ignored when
comparing; a run that finds no change leaves the file alone.

Usage:
    python3 scripts/build_spdx_sbom.py            # writes manifest/sbom.spdx.json
    python3 scripts/build_spdx_sbom.py -o out.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Declared licenses, from each project's own metadata. Not a legal review.
LICENSES = {
    "nginx": "BSD-2-Clause",
    "openssl": "Apache-2.0",
}

# Why each apk package is added. A package in the Dockerfile that is missing
# here stops the build, so a new dependency cannot slip in unexplained.
APK_PURPOSE = {
    "openssl": "the openssl command; 40-local-ca.sh issues the local CA and site certificates with it",
}


def stile_files() -> list[Path]:
    files = [ROOT / "Dockerfile", ROOT / "compose.yaml", ROOT / "nginx" / "nginx.conf"]
    files += sorted((ROOT / "nginx" / "snippets").glob("*.conf"))
    files += sorted((ROOT / "docker-entrypoint.d").glob("*"))
    files += sorted((ROOT / "sites").glob("*.conf.template"))
    return [f for f in files if f.is_file()]


def file_entry(path: Path, index: int) -> dict:
    data = path.read_bytes()
    rel = path.relative_to(ROOT).as_posix()
    ftype = "SOURCE" if path.suffix in (".sh", "") or path.name == "Dockerfile" else "OTHER"
    return {
        "SPDXID": f"SPDXRef-File-{index}",
        "fileName": f"./{rel}",
        "checksums": [
            {"algorithm": "SHA1", "checksumValue": hashlib.sha1(data).hexdigest()},
            {"algorithm": "SHA256", "checksumValue": hashlib.sha256(data).hexdigest()},
        ],
        "fileTypes": [ftype],
        "licenseConcluded": "NOASSERTION",
        "licenseInfoInFiles": ["NOASSERTION"],
        "copyrightText": "NOASSERTION",
    }


def verification_code(files: list[dict]) -> str:
    sha1s = sorted(c["checksumValue"] for f in files for c in f["checksums"] if c["algorithm"] == "SHA1")
    return hashlib.sha1("".join(sha1s).encode()).hexdigest()


def parse_dockerfile() -> tuple[str, str, list[str]]:
    text = (ROOT / "Dockerfile").read_text()
    m = re.search(r"^FROM\s+(\S+)", text, re.M)
    if not m:
        raise SystemExit("Dockerfile has no FROM line")
    image, _, tag = m.group(1).partition(":")
    joined = re.sub(r"\\\n", " ", text)
    apks: list[str] = []
    for m in re.finditer(r"apk add\s+(.*?)(?:&&|$)", joined, re.M):
        apks += [w for w in m.group(1).split() if not w.startswith("-")]
    return image, tag or "latest", apks


def pkg(spdxid, name, version, download, license_declared, purl=None,
        supplier="NOASSERTION", comment=None, purpose=None) -> dict:
    p = {
        "SPDXID": spdxid,
        "name": name,
        "downloadLocation": download,
        "filesAnalyzed": False,
        "supplier": supplier,
        "licenseConcluded": "NOASSERTION",
        "licenseDeclared": license_declared,
        "copyrightText": "NOASSERTION",
    }
    if version:
        p["versionInfo"] = version
    if purpose:
        p["primaryPackagePurpose"] = purpose
    if purl:
        p["externalRefs"] = [{"referenceCategory": "PACKAGE-MANAGER",
                              "referenceType": "purl", "referenceLocator": purl}]
    if comment:
        p["comment"] = comment
    return p


def build() -> dict:
    packages: list[dict] = []
    rels: list[dict] = []

    files = [file_entry(f, i) for i, f in enumerate(stile_files(), 1)]
    app_id = "SPDXRef-Package-stile"
    packages.append({
        "SPDXID": app_id,
        "name": "stile",
        "downloadLocation": "NOASSERTION",
        "filesAnalyzed": True,
        "packageVerificationCode": {"packageVerificationCodeValue": verification_code(files)},
        "supplier": "Organization: CyberClarities",
        "licenseConcluded": "NOASSERTION",
        "licenseDeclared": "NOASSERTION",
        "licenseInfoFromFiles": ["NOASSERTION"],
        "copyrightText": "NOASSERTION",
        "primaryPackagePurpose": "CONTAINER",
        "hasFiles": [f["SPDXID"] for f in files],
        "comment": "Shared Nginx reverse proxy. Built as the stile:local image. "
                   "No license file and no version number yet.",
    })
    rels.append({"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES",
                 "relatedSpdxElement": app_id})
    for f in files:
        rels.append({"spdxElementId": app_id, "relationshipType": "CONTAINS",
                     "relatedSpdxElement": f["SPDXID"]})

    image, tag, apks = parse_dockerfile()
    owner, _, repo = image.rpartition("/")
    img_id = f"SPDXRef-Container-{repo}-{tag}"
    packages.append(pkg(
        img_id, image, tag, f"https://hub.docker.com/r/{image}",
        LICENSES["nginx"], purl=f"pkg:docker/{image}@{tag}", purpose="CONTAINER",
        comment="Base image (FROM in Dockerfile), published by nginxinc on Docker Hub. "
                "The license is nginx's own; the image also carries Alpine packages under "
                "their own licenses. The tag floats: the nginx release, the Alpine release "
                "and every package in it change on rebuild. Pin by digest for a "
                "reproducible image.",
    ))
    rels.append({"spdxElementId": app_id, "relationshipType": "DEPENDS_ON",
                 "relatedSpdxElement": img_id})

    for name in apks:
        if name not in APK_PURPOSE:
            raise SystemExit(f"apk package {name} in Dockerfile has no entry in APK_PURPOSE")
        sid = f"SPDXRef-APK-{name}"
        packages.append(pkg(
            sid, name, None, "NOASSERTION", LICENSES.get(name, "NOASSERTION"),
            purl=f"pkg:apk/alpine/{name}", purpose="APPLICATION",
            comment=f"apk add in Dockerfile, for {APK_PURPOSE[name]}. Unpinned; the "
                    "version resolves at build time. Run 'apk info -v' in the container "
                    "for the exact version.",
        ))
        rels.append({"spdxElementId": app_id, "relationshipType": "DEPENDS_ON",
                     "relatedSpdxElement": sid})

    parked = sorted(p.name for p in (ROOT / "sites").glob("*.conf.template.off"))
    comment = ("Generated from the source tree by scripts/build_spdx_sbom.py. Describes "
               "what the image is built from, not a built image: the base image tag "
               "floats and apk packages are unpinned, so their versions are not asserted. "
               "Run ./sbom.sh on the host for an image-level SBOM with exact versions. "
               "licenseConcluded is NOASSERTION throughout: declared licenses are the "
               "projects' own metadata, not a legal review. Not listed: syft, which "
               "sbom.sh runs to scan the image and which is not part of it.")
    if parked:
        comment += " Parked sites, not rendered: " + ", ".join(parked) + "."

    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "stile",
        "documentNamespace": f"https://spdx.org/spdxdocs/stile-{uuid.uuid4()}",
        "creationInfo": {
            "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "creators": ["Organization: CyberClarities", "Tool: stile-build_spdx_sbom"],
            "licenseListVersion": "3.25",
        },
        "comment": comment,
        "documentDescribes": [app_id],
        "packages": packages,
        "files": files,
        "relationships": rels,
    }


def _comparable(doc: dict) -> dict:
    """The document minus what differs on every run."""
    doc = dict(doc)
    doc.pop("documentNamespace", None)
    info = dict(doc.get("creationInfo") or {})
    info.pop("created", None)
    doc["creationInfo"] = info
    return doc


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--output", default=str(ROOT / "manifest" / "sbom.spdx.json"))
    args = ap.parse_args()
    out = Path(args.output)
    doc = build()
    summary = f"{len(doc['packages'])} packages, {len(doc['files'])} files"
    if out.is_file():
        try:
            old = json.loads(out.read_text())
        except ValueError:
            old = None
        if old is not None and _comparable(old) == _comparable(doc):
            print(f"Unchanged {out}: {summary}")
            return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"Wrote {out}: {summary}")


if __name__ == "__main__":
    main()
