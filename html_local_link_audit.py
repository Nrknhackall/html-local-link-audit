"""Offline audit of duplicate HTML IDs and local references."""
from __future__ import annotations
import argparse
import json
import os
import stat
import sys
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

REPARSE_POINT = 0x400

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

def _is_reparse_point(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & REPARSE_POINT)

def audit(root: Path) -> Report:
    root = root.resolve()
    files: list[Path] = []
    pending = [root]
    issues: list[Issue] = []
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda entry: (entry.name.casefold(), entry.name))
        except OSError as exc:
            relative = directory.relative_to(root).as_posix() or "."
            issues.append(Issue(relative, "read_error", 1, exc.__class__.__name__))
            continue
        for entry in entries:
            path = Path(entry.path)
            relative = path.relative_to(root).as_posix()
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError as exc:
                issues.append(Issue(relative, "read_error", 1, exc.__class__.__name__))
                continue
            if _is_reparse_point(info):
                continue
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif stat.S_ISREG(info.st_mode) and path.suffix.lower() in {".html", ".htm"}:
                files.append(path)
    files.sort(key=lambda path: path.relative_to(root).as_posix().casefold())
    documents: dict[Path, Document] = {}
    references = 0
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            document = _read_document(path)
        except OSError as exc:
            issues.append(Issue(relative, "read_error", 1, exc.__class__.__name__))
            continue
        documents[path] = document
        for _identifier, line in document.duplicates:
            issues.append(Issue(relative, "duplicate_id", line))
    for path, document in documents.items():
        relative = path.relative_to(root).as_posix()
        for raw, line, is_href in document.references:
            try:
                parts = urlsplit(raw)
            except ValueError:
                references += 1
                issues.append(Issue(relative, "invalid_reference", line))
                continue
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
