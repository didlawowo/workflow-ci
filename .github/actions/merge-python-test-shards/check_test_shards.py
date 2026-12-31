"""Verify partition membership, reports and raw coverage before combining them."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def check(count, manifests):
    if not 2 <= count <= 8 or len(manifests) != count:
        raise ValueError("unexpected shard count")
    nodes = manifests[0]["nodeids"]
    if (
        not isinstance(nodes, list)
        or not nodes
        or not all(isinstance(n, str) and n for n in nodes)
    ):
        raise ValueError("missing test collection")
    files = sorted({n.split("::", 1)[0] for n in nodes})
    for i, data in enumerate(manifests, 1):
        if (
            data["shard"] != i
            or data["count"] != count
            or data["nodeids"] != nodes
            or data["all"] != files
        ):
            raise ValueError(f"inconsistent collection in shard {i}")
        selected = files[i - 1 :: count]
        if data["selected"] != selected:
            raise ValueError(f"invalid partition in shard {i}")
        selected_set = set(selected)
        expected = sum(n.split("::", 1)[0] in selected_set for n in nodes)
        if data["items"] != expected:
            raise ValueError(f"unexpected item count in shard {i}")


def combine(count, folder):
    from coverage import CoverageData

    manifests = [
        json.loads((folder / f"manifest-{i}.json").read_text())
        for i in range(1, count + 1)
    ]
    check(count, manifests)
    for pattern in ("manifest-*.json", "coverage-data-*", "pytest-report-*.xml"):
        if len(list(folder.glob(pattern))) != count:
            raise ValueError("extra or missing shard result")
    combined = CoverageData()
    combined.erase()
    for i, manifest in enumerate(manifests, 1):
        report = ET.parse(folder / f"pytest-report-{i}.xml").getroot()
        suites = (
            [report] if report.tag == "testsuite" else report.findall("./testsuite")
        )
        if (
            not suites
            or sum(int(s.attrib["tests"]) for s in suites) != manifest["items"]
        ):
            raise ValueError(f"incomplete JUnit evidence in shard {i}")
        root = Path(manifest["root"])
        if not root.is_absolute():
            raise ValueError("invalid shard workspace")
        data = CoverageData(basename=str(folder / f"coverage-data-{i}"))
        data.read()
        if not data.measured_files() and manifest["items"]:
            raise ValueError(f"missing coverage in shard {i}")
        if manifest["items"]:

            def local_path(name, base=root):
                path = Path(name)
                return (
                    str(Path.cwd() / path.relative_to(base))
                    if path.is_relative_to(base)
                    else name
                )

            combined.update(data, map_path=local_path)
    combined.write()


if __name__ == "__main__":
    try:
        combine(int(sys.argv[1]), Path(sys.argv[2]))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ET.ParseError,
    ) as error:
        print(f"::error::Invalid Python shard evidence ({type(error).__name__})")
        sys.exit(1)
