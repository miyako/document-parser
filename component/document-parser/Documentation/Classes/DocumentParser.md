# DocumentParser

`cs.documentParser.DocumentParser.new()` creates a synchronous, offline parser.
An optional target may be `macOS-universal` or `Windows-x64`.

`convertFile($file; $format)` accepts a 4D File and `md` (the default), `json`,
`html`, or `text`. It returns an object with `ok`, and on success `value` is
the UTF-8 output as Text. Parse JSON explicitly with `JSON Parse($result.value)`.
The result also includes `stdout`, `stderr` and `exitCode` for an executed
process. On failure, `error.code` and `error.message` describe the problem.
Diagnostics and warnings may appear on stderr even when conversion succeeds.

`version()` and `capabilities()` return the CLI's version and format list as
Text in `value`. Calls run synchronously, with a 600-second worker timeout.
