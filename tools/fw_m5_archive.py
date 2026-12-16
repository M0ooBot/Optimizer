"""Hash and verify the complete on-disk M5 evidence archive."""

from hashlib import file_digest

from tools.fw_m3_benchmark import read_json
from tools.fw_m3_benchmark_evidence import atomic, encoded


def archive_inventory(output):
    from tools.fw_m5_benchmark import M5_FOLLOWUP, comparison_order, comparison_pairs, expected_sample, validate_sample

    manifest = read_json(output / "comparison.json")

    paths = [output / name for name in ("comparison.json", "samples.json", "comparison-timing.json")]
    for round_name, arms in comparison_order(manifest):
        paths.extend(output / f"audit-{round_name}-{kind}.json" for kind in comparison_pairs(manifest))
        for arm in arms:
            folder = output / f"{round_name}-{arm}"
            expected = (expected_sample(folder.name, manifest["arms"][arm], manifest)
                        if manifest.get("experiment") == M5_FOLLOWUP else None)
            validate_sample(folder, expected=expected)
            paths.extend(path for path in folder.rglob("*") if path.is_file())
    for folder in output.glob("recovery-*"):
        if (folder / "client.json").is_file():
            validate_sample(folder)
            paths.extend(path for path in folder.rglob("*") if path.is_file())
    records = {}
    for path in sorted(paths):
        if path.name == "request.lock":
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(output.resolve()):
            raise ValueError(f"Archive member escapes the evidence directory: {path}")
        with path.open("rb") as stream:
            records[path.relative_to(output).as_posix()] = dict(
                sha256=file_digest(stream, "sha256").hexdigest(), bytes=path.stat().st_size)
    return dict(schema="fw-m5-evidence-inventory-v1", files=records)


def seal(output, *, verify=False):
    manifest_path = output / "archive.json"
    inventory = archive_inventory(output)
    if verify:
        if read_json(manifest_path) != inventory:
            raise ValueError("Archived campaign evidence differs from its inventory")
    else:
        atomic(manifest_path, encoded(inventory))
