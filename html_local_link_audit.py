"""Offline audit of duplicate HTML IDs and local references."""
from __future__ import annotations
import argparse
import json
import sys
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

@dataclass
class Issue:
    file: str
    code: str
    line: int
    target: str = ""

@dataclass
class Report:
    files: int
    checked_references: int
    issues: list[Issue]

class Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids: dict[str, int] = {}
        self.duplicates: list[tuple[str, int]] = []
        self.references: list[tuple[str, int, bool]] = []
    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        for name, value in attrs:
            if value is None:
                continue
            if name.lower() == "id":
                if value in self.ids:
                    self.duplicates.append((value, line))
                else:
                    self.ids[value] = line
            if name.lower() in {"href", "src"}:
                self.references.append((value, line, name.lower() == "href"))
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

def _read_document(path: Path) -> Document:
    parser = Document()
    # HTML is commonly UTF-8; errors are replaced to keep diagnostics value-free and scanning resilient.
    parser.feed(path.read_text(encoding="utf-8-sig", errors="replace"))
    parser.close()
    return parser

def audit(root: Path) -> Report:
    root = root.resolve()
    files = sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink() and p.suffix.lower() in {".html", ".htm"})
    documents: dict[Path, Document] = {}
    issues: list[Issue] = []
    references = 0
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            document = _read_document(path)
        except OSError as exc:
            issues.append(Issue(relative, "read_error", 1, exc.__class__.__name__))
            continue
        documents[path.resolve()] = document
        for _identifier, line in document.duplicates:
            issues.append(Issue(relative, "duplicate_id", line))
    for path, document in documents.items():
        relative = path.relative_to(root).as_posix()
        for raw, line, is_href in document.references:
            parts = urlsplit(raw)
            if parts.scheme or parts.netloc:
                continue
            target_text = unquote(parts.path)
            if not target_text:
                target_path = path
            else:
                target_path = (path.parent / Path(target_text)).resolve()
            references += 1
            try:
                target_path.relative_to(root)
            except ValueError:
                issues.append(Issue(relative, "outside_root", line))
                continue
            if not target_path.exists() or not target_path.is_file():
                issues.append(Issue(relative, "missing_target", line))
                continue
            fragment = unquote(parts.fragment)
            if is_href and fragment and target_path.suffix.lower() in {".html", ".htm"}:
                target_doc = documents.get(target_path)
                if target_doc is not None and fragment not in target_doc.ids:
                    issues.append(Issue(relative, "missing_fragment", line))
    issues.sort(key=lambda issue: (issue.file, issue.line, issue.code))
    return Report(len(files), references, issues)

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check local HTML IDs and file links without network access.")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    if not args.directory.is_dir():
        parser.error("directory must exist")
    try:
        report = audit(args.directory)
    except OSError as exc:
        print(f"error: audit failed ({exc.__class__.__name__})", file=sys.stderr)
        return 2
    print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    return 1 if report.issues else 0

if __name__ == "__main__":
    raise SystemExit(main())
