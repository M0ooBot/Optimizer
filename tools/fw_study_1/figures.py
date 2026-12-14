"""Package the Study 1 Markdown gallery as a portable offline figure archive."""

from argparse import ArgumentParser
from dataclasses import dataclass, field
import hashlib
from html import escape
import json
from pathlib import Path, PurePosixPath
import re
import struct
from tempfile import NamedTemporaryFile
from urllib.parse import quote, urlsplit
import zipfile

CHECKOUT = Path(__file__).resolve().parents[2]
GALLERY = CHECKOUT / "docs/studies/fw-study-1/FIGURES.md"
IMAGE = re.compile(r"!\[([^\]]+)\]\(([^)]+\.png)\)")
INLINE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`")


@dataclass
class Figure:
    heading: str
    path: PurePosixPath | None = None
    alt: str = ""
    paragraphs: list[str] = field(default_factory=list)


def gallery_sections(markdown):
    title, intro, figures = "", [], []
    markdown = markdown.replace("\r\n", "\n")
    for block in re.split(r"\n[ \t]*\n", markdown.strip()):
        block = block.strip()
        if block.startswith("# "):
            if title:
                raise ValueError("Gallery must have exactly one level-one heading")
            title = block.removeprefix("# ")
        elif block.startswith("## "):
            figures.append(Figure(block.removeprefix("## ")))
        elif match := IMAGE.fullmatch(block):
            if not figures or figures[-1].path is not None:
                raise ValueError("Add exactly one PNG under each figure heading")
            alt, path = match.groups()
            path = PurePosixPath(path)
            if path.is_absolute() or ".." in path.parts or any(":" in p or "\\" in p for p in path.parts):
                raise ValueError(f"Unsafe relative gallery path: {path}")
            figures[-1].path, figures[-1].alt = path, alt
        elif figures:
            figures[-1].paragraphs.append(block)
        else:
            intro.append(block)
    if not title or not figures or any(figure.path is None for figure in figures):
        raise ValueError("Expected a titled gallery with one PNG for each figure")
    if len({figure.path for figure in figures}) != len(figures):
        raise ValueError("Each figure must have a distinct PNG path")
    return title, intro, figures


def image_bytes(folder, path):
    image = folder.joinpath(*path.parts).resolve()
    if not image.is_relative_to(folder):
        raise ValueError(f"PNG must resolve under the gallery folder: {path}")
    data = image.read_bytes()
    if len(data) < 33 or data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError(f"Invalid PNG header: {path}")
    width, height = struct.unpack(">II", data[16:24])
    if width == 0 or height == 0:
        raise ValueError(f"Invalid PNG dimensions: {path}")
    return data, width, height


def inline_html(text):
    parts = []
    last = 0
    for token in INLINE.finditer(text):
        parts.append(escape(text[last:token.start()]))
        label, url, bold, code = token.groups()
        if label is not None:
            # The gallery carries web provenance. Strip unsupported or unsafe
            # URL schemes from other text while keeping its visible label.
            scheme = urlsplit(url).scheme.lower()
            parts.append(f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'
                         if scheme in {"http", "https"} else escape(label))
        elif bold is not None:
            parts.append(f"<strong>{escape(bold)}</strong>")
        else:
            parts.append(f"<code>{escape(code)}</code>")
        last = token.end()
    parts.append(escape(text[last:]))
    return "".join(parts)


def paragraphs_html(paragraphs):
    return "\n".join(f"<p>{inline_html(' '.join(block.splitlines()))}</p>" for block in paragraphs)


STYLE = """
:root { color-scheme: light; color: #172a34; background: #f6f7f4;
  font: 16px/1.55 system-ui, sans-serif; }
body { margin: 0; }
main { width: min(76rem, calc(100% - 2.5rem)); margin: 0 auto; }
header { padding: clamp(1.5rem, 6vw, 4rem) 0 0.5rem; }
h1 { margin: 0; font-size: clamp(2rem, 5vw, 3.75rem); line-height: 1.06; letter-spacing: -.035em; }
h2 { margin: 0 0 .8rem; font-size: clamp(1.2rem, 2.3vw, 1.65rem); line-height: 1.22; }
p { max-width: 68ch; margin: .65rem 0; }
a { color: #075775; text-underline-offset: .17em; }
a:focus-visible { outline: 3px solid #0088ad; outline-offset: 3px; }
nav { margin: 1.25rem 0 2rem; padding: 1rem clamp(1rem, 3vw, 1.5rem);
  border: 1px solid #ccd5d6; border-radius: .7rem; background: #fff; }
nav ol { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(15rem, 100%), 1fr));
  gap: .32rem 1.7rem; list-style: none; margin: 0; padding: 0; }
article { scroll-margin-top: 1rem; border-top: 1px solid #ccd5d6;
  padding: 1.5rem 0 1.8rem; }
img { display: block; width: auto; height: auto; max-width: 100%; max-height: 73vh;
  object-fit: contain; border-radius: .35rem; background: white; }
.metadata { color: #4a5e68; font-size: .87rem; }
footer { border-top: 1px solid #ccd5d6; margin: 1rem 0 2rem; padding-top: .8rem; }
@media print { nav, .download { display: none; } article { break-inside: avoid; } }
"""


def render(title, introduction, figures, inventory):
    nav = []
    articles = []
    for i, (figure, item) in enumerate(zip(figures, inventory, strict=True), 1):
        key = f"figure-{i:02d}"
        path = quote(figure.path.as_posix(), safe="/")
        label = escape(figure.heading)
        nav.append(f'<li><a href="#{key}">{label}</a></li>')
        articles.append(
            f'<article id="{key}"><h2>{label}</h2>'
            f'<a href="{path}"><img src="{path}" loading="lazy" decoding="async"'
            f' alt="{escape(figure.alt, quote=True)}" width="{item["width_px"]}"'
            f' height="{item["height_px"]}"></a>'
            f'{paragraphs_html(figure.paragraphs)}'
            f'<p class="metadata"><a class="download" href="{path}" download>Download PNG</a>'
            f' · {item["width_px"]} × {item["height_px"]} px</p></article>'
        )
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{STYLE}</style></head>\n<body><main>"
        f"<header><h1>{escape(title)}</h1>{paragraphs_html(introduction)}</header>"
        f'<nav aria-label="Figure index"><ol>{"".join(nav)}</ol></nav>'
        f'{"".join(articles)}<footer><p><a href="FIGURES.md">Original captions in Markdown</a>'
        ' · <a href="inventory.json">Image inventory and SHA-256 hashes</a></p></footer>'
        "</main></body></html>\n"
    )


def package(gallery, output):
    output = output.resolve()
    if output.is_relative_to(CHECKOUT) or output.suffix.lower() != ".zip":
        raise ValueError("Choose a .zip output path outside the checkout")
    gallery = gallery.resolve()
    markdown = gallery.read_bytes()
    title, introduction, figures = gallery_sections(markdown.decode("utf-8-sig"))
    output.parent.mkdir(parents=True, exist_ok=True)
    inventory = []
    with NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False) as stream:
        staging = Path(stream.name)
    try:
        with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for figure in figures:
                data, width, height = image_bytes(gallery.parent, figure.path)
                path = figure.path.as_posix()
                inventory.append(dict(path=path, heading=figure.heading, alt=figure.alt,
                                      width_px=width, height_px=height, bytes=len(data),
                                      sha256=hashlib.sha256(data).hexdigest()))
                archive.writestr(path, data)
            archive.writestr("FIGURES.md", markdown)
            archive.writestr("index.html", render(title, introduction, figures, inventory))
            archive.writestr("inventory.json", json.dumps(
                dict(gallery="FIGURES.md", count=len(inventory), images=inventory),
                ensure_ascii=False, indent=2,
            ) + "\n")
        staging.replace(output)
    finally:
        staging.unlink(missing_ok=True)
    return len(inventory)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--gallery", type=Path, default=GALLERY)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    count = package(args.gallery, args.output)
    print(f"Packaged {count} figures in {args.output.resolve()}")
