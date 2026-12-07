# document-parser

A 4D component wrapping the offline [extract-cli](https://github.com/miyako/extract-cli)
document converter. It bundles pinned extract-cli **v0.1.2** executables for
macOS universal and Windows x64; no models, Python, or runtime downloads.

After a release is published, install it with the 4D Dependency manager using
`miyako/document-parser`, or place the released `.4dbase` in `Components/`.

```4d
var $parser : cs.documentParser.DocumentParser
var $result : Object
$parser:=cs.documentParser.DocumentParser.new()
$result:=$parser.convertFile(File("/RESOURCES/report.pdf"); "md")
If ($result.ok)
	// $result.value is Markdown text
End if
```

`convertFile` produces Markdown (default), DoclingDocument JSON, HTML, or plain
text. JSON is returned as Text; call `JSON Parse` to obtain an object.
`version()` and `capabilities()` expose the bundled CLI's version and formats.
See the [class reference](component/document-parser/Documentation/Classes/DocumentParser.md)
for errors and behavior.

Supported inputs include text, Markdown, HTML, CSV/TSV, PDF, DOC/DOCX,
XLS/XLSX, PPT/PPTX, RTF, EML, MHTML, and Outlook MSG. OpenDocument and EPUB
are detected but not parsed. PDF extraction needs a text layer: **there is no
OCR**, so scanned pages do not yield their image text. PDF layout and table
reconstruction use heuristics, not neural models, and may be less reliable on
complex layouts. CLI diagnostics are available in `stderr`, including warnings
for documents with no text. This wrapper does not expose PDF passwords.

## Compared with docling-4d

[docling-4d](https://github.com/miyako/docling-4d) includes OCR, neural PDF
layout/table models, audio transcription and chunking; choose it when these
capabilities matter. extract-cli has no OCR or audio support and does not
provide chunks or DCLX. Its released macOS and Windows executables are about
2.55 MB and 1.45 MB respectively, versus the 863 MB compressed docling-4d
0.1.6 release (which includes models). For text-based inputs it can be a
smaller, offline alternative. It also reads legacy DOC/XLS/PPT and mail
formats, and the underlying CLI supports password-protected PDFs (not exposed
by this wrapper). These are capability comparisons, not a quality benchmark.
Both projects emit DoclingDocument JSON; their exact results need not match.

## Build

Install GitHub CLI and authenticate if needed, then run:

```sh
python3 scripts/fetch_extract.py
python3 scripts/compile_component.py --tool4d /path/to/tool4d
python3 scripts/package_component.py --repository miyako/document-parser --tag 0.1.0
```

The fetch step verifies both assets against SHA-256 digests committed in the
script before installing either. It does not build or submodule extract-cli.
Compilation requires tool4d on macOS and builds the generic x86-64 and macOS
ARM64 component targets. Packaging refuses missing or stale compiled outputs;
its archive is unsigned and is not by itself a notarized release. The source is
MIT licensed; extract-cli is also MIT licensed.

Run the host checks with `python3 scripts/test_4d.py --tool4d /path/to/tool4d`.
For the compiled package, add `--component build/release-test/document-parser.4dbase`
after packaging with `--unpack-test`. The PDF test fixture comes from the
[extract-cli v0.1.2 corpus](https://github.com/miyako/extract-cli/tree/v0.1.2/test/corpus).

## Release

The manually dispatched **Release** workflow defaults to a non-publishing
acceptance run. It verifies the upstream hashes, runs the CLI on macOS Intel
and Windows x64, compiles and tests the component with tool4D on Apple Silicon,
signs the macOS CLI and 4D library, notarizes and staples a DMG, and tests the
ZIP rebuilt from that DMG. It uploads the signed artifacts and evidence.
Signing requires the six `APPLE_DEVELOPER_ID_CERTIFICATE`,
`APPLE_DEVELOPER_ID_CERTIFICATE_PASSWORD`, `KEYCHAIN_PASSWORD`,
`NOTARYTOOL_APPLE_ID`, `NOTARYTOOL_TEAM_ID`, and `NOTARYTOOL_PASSWORD`
Actions secrets. Secret names alone do not prove credentials are valid.

A new version is set with the **Bump version** dispatch, which writes the
version into `template.json` and `package.json` and pushes the commit. It
refuses a version that does not increase or that already has a tag or release,
so it must run before every publishing dispatch.

Publishing is a separate explicit choice on a dispatch from `main`. The workflow
checks the tag is available, creates it only after acceptance, publishes the
assets and compares their downloaded bytes. A failure after tag creation may
require manual cleanup. The ZIP itself cannot be stapled; its contents come
from the accepted, stapled DMG. Native Windows and Intel macOS **4D host**
execution remain separate checks; the workflow's native CLI checks are not a
substitute.
