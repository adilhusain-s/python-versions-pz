"""Stage only complete artifacts from successful native build jobs."""
import json
import subprocess
from pathlib import Path
import os
import shutil

from generate_partial_manifest import parse_filename


def stage(root, dest, tag, single_artifact=None):
    staged = []
    # download-artifact v8 extracts a single match directly into the root.
    archives = sorted(root.glob("*/*.tar.gz"))
    if single_artifact:
        archives.extend(root.glob("*.tar.gz"))
    for archive in archives:
        parsed = parse_filename(archive.name)
        if not parsed or parsed["version"] != tag:
            raise ValueError(f"Unexpected archive: {archive}")
        cell = f"{tag}-{parsed['arch']}-{parsed['platform_version']}"
        artifact_name = single_artifact if archive.parent == root else archive.parent.name
        if artifact_name != f"python-tar-{cell}":
            raise ValueError(f"Unexpected artifact directory: {archive}")
        subprocess.run(["tar", "-tzf", archive], stdout=subprocess.DEVNULL, check=True)
        stem = archive.name.removesuffix(".tar.gz")
        reports = [f"{stem}.sbom.json", f"trivy-{stem}-vuln.json", f"trivy-{stem}-secret.json",
                   "trivy-gate-result.json", "trivy-gate.log"]
        dest.mkdir(exist_ok=True)
        for report in reports:
            path = archive.parent / report
            if not path.stat().st_size:
                raise ValueError(f"Empty report: {path}")
            if report.endswith(".json"):
                data = json.loads(path.read_text())
                if report == "trivy-gate-result.json" and data.get("block") is not False:
                    raise ValueError(f"Security gate failed: {cell}")
            target = f"{cell}-{report}" if report.startswith("trivy-gate") else report
            shutil.copyfile(path, dest / target)
        shutil.copyfile(archive, dest / archive.name)
        staged.append(cell)
    return staged


if __name__ == "__main__":
    cells = stage(Path("artifact"), Path("publish"), os.environ["TAG"], os.getenv("SINGLE_ARTIFACT"))
    if not cells or len(cells) != int(os.environ["EXPECTED"]):
        raise SystemExit("Expected exactly one validated tarball per build artifact")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print("Validated builds", *cells, sep="\n- ", file=summary)
