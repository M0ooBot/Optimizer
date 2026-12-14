"""Verify Study 1 evidence offline, or create its inventory with --write."""

import argparse
import hashlib
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

from tools.aero29 import verify_evidence as original


ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = ROOT / "docs/studies/fw-study-1"
SOURCE = ROOT / "tools/fw_study_1"
INVENTORY = DOCUMENTS / "evidence.sha256"
LIMIT_BYTES = 45_000_000
PINNED = {
    "evidence.sha256": "dca3e83f569dfd10478a04798fa65ad24febccdec02e7a999efc3c92246fb4ea",
    "baseline/manifest.json": "f72f7528f79ed9d74cb8191b169170450d70f8268ae8df625877ba6116f1ff21",
    "baseline/b19-frozen.tar.gz": "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8",
    "RESULTS.md": "1ca59defdde2f31826e6cbe79b9b2e8b8422658afd0107add3273d7c9529c5a3",
}
LINK = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^()\s]+))(?:\s+['\"][^\n]*?['\"])?\s*\)")
REFERENCE = re.compile(r"^\s{0,3}\[[^\]\n]+\]:\s*(?:<([^>\n]+)>|(\S+))",re.M)
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$",re.M)
EXPLICIT_ID = re.compile(r'\b(?:id|name)=["\']([^"\']+)["\']')
TEXT_EXTENSIONS = {".avl",".csv",".dat",".html",".json",".jsonl",".md",".py",".sha256",".svg",".txt",
                   ".yaml",".yml",".xml",".toml",".ps1",".sh"}


def canonical(path):
    raw = path.read_bytes()
    if path.suffix.lower() in TEXT_EXTENSIONS or re.fullmatch(r"\.af\d+",path.suffix):
        return raw.replace(b"\r\n",b"\n")
    return raw


def digest(path):
    return hashlib.sha256(canonical(path)).hexdigest()


def evidence_files():
    entries=[]
    for tree in (DOCUMENTS,SOURCE):
        for path in tree.rglob("*"):
            relative=path.relative_to(tree)
            if path==INVENTORY or any(part.startswith(".") or part=="__pycache__" for part in relative.parts):
                continue
            if path.suffix in {".pyc",".pyo"} or not path.is_file():
                continue
            if not path.resolve().is_relative_to(tree.resolve()):
                raise ValueError(f"Evidence points outside {tree.relative_to(ROOT)}: {relative}")
            if path.stat().st_size>=LIMIT_BYTES:
                raise ValueError(f"Evidence file reaches 45 MB: {path.relative_to(ROOT)}")
            entries.append(path)
    return sorted(entries,key=lambda path:path.relative_to(ROOT).as_posix())


def build_inventory(entries):
    return "".join(f"{digest(path)}  {path.relative_to(ROOT).as_posix()}\n" for path in entries)


def anchors(path):
    text=path.read_text(encoding="utf-8-sig")
    declared=set(EXPLICIT_ID.findall(text))
    seen={}
    if path.suffix.lower()==".md":
        for label in HEADING.findall(text):
            label=re.sub(r"\[([^\]]*)\]\([^)]*\)",r"\1",label)
            slug=re.sub(r"[^\w\-\s]", "",label.lower()).replace(" ","-")
            count=seen.get(slug,0)
            seen[slug]=count+1
            declared.add(slug if count==0 else f"{slug}-{count}")
    return declared


def verify_links():
    checked=set()
    for source in sorted(DOCUMENTS.rglob("*.md")):
        text=source.read_text(encoding="utf-8-sig")
        text=re.sub(r"^ {0,3}(```+|~~~+).*?\n.*?^ {0,3}\1[^\n]*", "",text,flags=re.M|re.S)
        for target in [left or right for pattern in (LINK,REFERENCE) for left,right in pattern.findall(text)]:
            parsed=urlsplit(target)
            if parsed.scheme or parsed.netloc:
                continue
            path_text=unquote(parsed.path)
            if path_text.startswith("/"):
                path=(ROOT/path_text.lstrip("/")).resolve()
            else:
                path=(source.parent/path_text).resolve() if path_text else source
            fragment=unquote(parsed.fragment)
            message=f"{source.relative_to(ROOT)} -> {target}"
            if not path.is_relative_to(ROOT) or not path.exists():
                raise ValueError(f"Broken local link: {message}")
            if fragment and path.suffix.lower() in {".md",".html"} and fragment not in anchors(path):
                raise ValueError(f"Unknown local link anchor: {message}")
            checked.add((source,path,fragment))
    return len(checked)


def verify_frozen():
    """Pin the archive and existing inventory independently of the new inventory."""
    for name, expected in PINNED.items():
        path=original.STUDY/name
        if digest(path)!=expected:
            raise ValueError(f"Frozen baseline changed: {path.relative_to(ROOT)}")
    return original.verify_hashes()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true",help="Update the Study 1 inventory after verifying links and original data")
    args=parser.parse_args()
    try:
        old=verify_frozen()
        entries=evidence_files()
        expected=build_inventory(entries)
        linked=verify_links()
        if args.write:
            temporary=INVENTORY.with_name(f".{INVENTORY.name}.tmp")
            temporary.write_text(expected,encoding="utf-8",newline="\n")
            temporary.replace(INVENTORY)
        else:
            actual=INVENTORY.read_text(encoding="utf-8")
            if actual!=expected:
                current=set(actual.splitlines())
                wanted=set(expected.splitlines())
                first=next(iter(sorted(wanted-current or current-wanted)), "  inventory order or formatting")
                raise ValueError(f"Study 1 evidence changed: {first.partition('  ')[2]}")
        print(f"Verified {len(entries)} Study 1 file hashes and {linked} local links. Original study verified {old}.")
    except (ValueError,OSError,KeyError) as error:
        print(f"Evidence verification failed: {error}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
