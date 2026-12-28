# HTML Local Link Audit

Offline static audit for a directory of `.html` and `.htm` files. The tool finds duplicate `id` values, missing local files, missing fragments in scanned HTML documents, and references that escape the selected root. It does not follow symbolic links, Windows junctions, or other reparse points, fetch remote URLs, or modify files. Python 3.11+; standard library only.

## Usage

```powershell
python html_local_link_audit.py .\site
python -m unittest discover -s tests -v
```

The JSON report contains relative file names, line numbers, and issue codes; it does not include HTML contents or link labels. Malformed URLs that cannot be parsed are reported as `invalid_reference`. Exit codes: `0` clean, `1` findings, `2` audit I/O failure. External and scheme URLs such as `https:`, `mailto:`, and `data:` are skipped. Local `href` and `src` targets are URL-decoded and checked beneath the selected directory.

## License

MIT. See [LICENSE](LICENSE).
