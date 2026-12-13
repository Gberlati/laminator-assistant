"""Install matching JSON profiles for Orca builds that only ship binary .opc caches."""

import argparse
import os
import re
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from laminator.core import home
from laminator.engines import ENGINES


def unpack(archive, version, destination):
    prefix = f"OrcaSlicer-{version}/resources/profiles/"
    total = count = 0
    with tarfile.open(archive, "r|gz") as entries:
        for item in entries:
            if not (item.isfile() and item.name.startswith(prefix) and item.name.endswith(".json")):
                continue
            relative = Path(item.name[len(prefix) :])
            total += item.size
            if relative.is_absolute() or ".." in relative.parts or total > 300_000_000:
                raise ValueError("Invalid profile archive")
            file = destination / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as dest:
                dest.write(entries.extractfile(item).read())
            count += 1
    if not (destination / "OrcaFilamentLibrary.json").is_file():
        raise ValueError("Missing OrcaFilamentLibrary manifest")
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=ENGINES["orca"].app_version())
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    version = args.version
    if not version or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        parser.error("Specify --version X.Y.Z")
    location = home() / "profiles" / "orca" / version
    if location.exists():
        parser.exit(message=f"Already installed: {location}\n")
    location.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=location.parent) as work:
        if not args.archive:
            url = f"https://codeload.github.com/OrcaSlicer/OrcaSlicer/tar.gz/refs/tags/v{version}"
            args.archive = Path(work) / "source.tar.gz"
            urllib.request.urlretrieve(url, args.archive)
        dest = Path(work) / "profiles"
        count = unpack(args.archive, version, dest)
        os.rename(dest, location)
        print(f"{count} profiles and manifests in {location}")
