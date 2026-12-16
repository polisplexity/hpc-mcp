"""Build a deterministic, allowlisted HPC MCP source archive on Linux."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "polisplexity-hpc-mcp-local.zip"
LIST = "SOURCE_FILES.txt"
TOP_LEVEL = {
    "README.md", "CONTRIBUTING.md", "INSTALL.md", "MASTER_TEST_RECORD.md", "LICENSE",
    LIST, "requirements.txt", "constraints-linux-py310.txt",
}
DIRECTORIES = {"cases", "docs", "hpc_mcp", "registry", "schemas", "tests", "tools"}
EXCLUDED = {"__pycache__", "profiles", "runs", "scratch", "artifacts", "venv"}


def read_source(root, name):
    parts = name.split("/")
    if ((len(parts) == 1 and name not in TOP_LEVEL)
            or (len(parts) > 1 and parts[0] not in DIRECTORIES)
            or any(not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", part)
                   or part.casefold() in EXCLUDED for part in parts)):
        raise ValueError(f"Invalid public source path: {name}")
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Source links are not allowed: {name}")
    if not path.is_file():
        raise ValueError(f"Missing regular source file: {name}")
    return path.read_bytes()


def collect(root):
    listing = read_source(root, LIST)
    names = listing.decode("ascii").splitlines()
    if names != sorted(names) or len({name.casefold() for name in names}) != len(names):
        raise ValueError("Source list must be sorted and unique")
    if not TOP_LEVEL.issubset(names):
        raise ValueError("Source list is missing required package files")
    return {name: listing if name == LIST else read_source(root, name) for name in names}


def checksum_lines(files):
    return "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode("ascii")


def package(root, destination):
    files = collect(root)
    checksums = checksum_lines(files)
    inventory = [{"path": name, "bytes": len(data), "sha256": sha256(data).hexdigest()}
                 for name, data in files.items()]
    buffer = BytesIO()
    # ZIP_STORED and a fixed timestamp keep bytes independent of zlib and file mtimes.
    with ZipFile(buffer, "w") as archive:
        for name, data in sorted({**files, "MANIFEST.sha256": checksums}.items()):
            info = ZipInfo("hpc-mcp/" + name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    outputs = {
        ARCHIVE: buffer.getvalue(),
        "MANIFEST.sha256": checksums,
        "FILES.json": (json.dumps(inventory, indent=2) + "\n").encode("ascii"),
    }
    outputs["SHA256SUMS"] = checksum_lines(outputs)
    destination.mkdir(mode=0o700)
    for name, data in outputs.items():
        with (destination / name).open("xb") as stream:
            stream.write(data)
    return {"archive": ARCHIVE, "source_files": len(files), "bytes": len(outputs[ARCHIVE]),
            "sha256": sha256(outputs[ARCHIVE]).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="A new directory under an existing parent")
    args = parser.parse_args()
    print(json.dumps(package(ROOT, args.destination), indent=2))
