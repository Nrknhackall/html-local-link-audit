import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from html_local_link_audit import audit

ROOT = Path(__file__).resolve().parents[1]

class HtmlAuditTests(unittest.TestCase):
    def make(self, td, name, body):
        p = Path(td) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
        return p

    def test_valid_local_files_and_fragments(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "index.html", '<a href="other.html#part">ok</a><img src="img.png">')
            self.make(td, "other.html", '<div id="part">x</div>')
            (Path(td) / "img.png").write_bytes(b"fixture")
            report = audit(Path(td))
            self.assertEqual(report.issues, [])
            self.assertEqual(report.checked_references, 2)

    def test_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "index.html", '<p id="x"></p>\n<div id="x"></div>')
            issue = audit(Path(td)).issues[0]
            self.assertEqual((issue.code, issue.line), ("duplicate_id", 2))

    def test_missing_file_and_fragment(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "index.html", '<a href="absent.html#x">a</a><a href="#absent">b</a>')
            codes = [i.code for i in audit(Path(td)).issues]
            self.assertEqual(set(codes), {"missing_target", "missing_fragment"})

    def test_external_and_non_http_urls_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "index.html", '<a href="https://example.invalid/x">x</a><a href="mailto:a@b">m</a><img src="data:image/png,x">')
            self.assertEqual(audit(Path(td)).issues, [])
            self.assertEqual(audit(Path(td)).checked_references, 0)

    def test_malformed_url_is_reported_without_aborting_scan(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "index.html", '<a href="http://[broken">x</a>')
            report = audit(Path(td))
            self.assertEqual(report.files, 1)
            self.assertEqual(report.checked_references, 1)
            self.assertEqual(
                [(issue.code, issue.line, issue.target) for issue in report.issues],
                [("invalid_reference", 1, "")],
            )

    def test_path_escape_is_reported_without_reading_outside(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "site/index.html", '<a href="../../secret.html">x</a>')
            issue = audit(Path(td) / "site").issues[0]
            self.assertEqual(issue.code, "outside_root")
            self.assertEqual(issue.target, "")

    def test_encoded_filename_and_nested_relative_path(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "sub/index.html", '<a href="../a%20b.html">x</a>')
            self.make(td, "a b.html", '<p>ok</p>')
            self.assertEqual(audit(Path(td)).issues, [])

    def test_source_is_not_changed(self):
        with tempfile.TemporaryDirectory() as td:
            path = self.make(td, "index.html", '<p id="same"></p><p id="same"></p>')
            before = path.read_bytes()
            audit(Path(td))
            self.assertEqual(path.read_bytes(), before)

    def test_cli_exit_codes_and_no_network_claim(self):
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good"
            bad = Path(td) / "bad"
            good.mkdir(); bad.mkdir()
            self.make(good, "index.html", '<a href="https://example.invalid">external</a>')
            self.make(bad, "index.html", '<a href="missing.html">safe private label</a>')
            ok = subprocess.run([sys.executable, str(ROOT / "html_local_link_audit.py"), str(good)], capture_output=True, text=True, errors="replace")
            ng = subprocess.run([sys.executable, str(ROOT / "html_local_link_audit.py"), str(bad)], capture_output=True, text=True, errors="replace")
            self.assertEqual((ok.returncode, ng.returncode), (0, 1))
            self.assertNotIn("safe private label", ng.stdout)

    def test_only_html_files_counted(self):
        with tempfile.TemporaryDirectory() as td:
            self.make(td, "index.html", '<p>ok</p>')
            self.make(td, "readme.txt", '<p id="x"></p>')
            self.assertEqual(audit(Path(td)).files, 1)

    def test_directory_junction_is_not_traversed(self):
        if os.name != "nt":
            self.skipTest("directory junctions are Windows-specific")
        with tempfile.TemporaryDirectory(prefix="html-link-junction ") as td:
            root = Path(td) / "site"
            outside = Path(td) / "outside"
            root.mkdir()
            outside.mkdir()
            self.make(outside, "secret.html", '<p id="same"></p><p id="same"></p>')
            junction = root / "assets"
            created = subprocess.run(
                ["cmd.exe", "/c", "mklink", "/J", str(junction), str(outside)],
                capture_output=True, text=True, check=False,
            )
            if created.returncode:
                self.skipTest("directory junction creation is unavailable")
            self.make(root, "index.html", '<p id="inside"></p>')
            report = audit(root)
            self.assertEqual(report.files, 1)
            self.assertEqual(report.issues, [])

if __name__ == "__main__":
    unittest.main()
