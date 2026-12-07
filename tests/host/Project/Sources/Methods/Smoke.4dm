//%attributes = {"invisible":true}
var $ignored : Integer
var $parameter; $target; $format : Text
var $request; $report; $result; $json : Object
var $requestFile; $statusFile; $input; $pdf; $bad : 4D.File
var $parser : cs.documentParser.DocumentParser
var $cases : Collection
var HOST_StatusFile : 4D.File
var HOST_Phase; HOST_PreviousHandler : Text
$ignored:=Get database parameter(User param value; $parameter)
If (Is Windows)
	$requestFile:=File($parameter; fk platform path)
Else
	$requestFile:=File($parameter; fk posix path)
End if
$request:=JSON Parse($requestFile.getText())
If (Is Windows)
	$statusFile:=File($request.status; fk platform path)
Else
	$statusFile:=File($request.status; fk posix path)
End if
HOST_StatusFile:=$statusFile
HOST_Phase:="starting"
HOST_PreviousHandler:=Method called on error(ek local)
ON ERR CALL("Host_error"; ek local)
$target:="macOS-universal"
If (Is Windows)
	$target:="Windows-x64"
End if
$parser:=cs.documentParser.DocumentParser.new($target)
$input:=$requestFile.parent.file("input 日本語 ' $() ; quote.txt")
$input.setText("Hello world")
$report:=New object("success"; True; "finished"; False; "compiled"; $parser._cli.compiled; "cases"; New collection)
If ($report.compiled#$request.expectCompiled)
	$report.success:=False
End if
HOST_Phase:="conversions"
For each ($format; New collection("md"; "json"; "html"; "text"))
	$result:=$parser.convertFile($input; $format)
	$report.cases.push($result)
	If (Not($result.ok) | (Position("Hello world"; $result.value)=0))
		$report.success:=False
	End if
End for each
$report.invalidFormat:=$parser.convertFile($input; "chunks")
$report.missing:=$parser.convertFile($requestFile.parent.file("missing.txt"); "md")
$report.default:=$parser.convertFile($input)
If (Is Windows)
	$pdf:=File($request.pdf; fk platform path)
Else
	$pdf:=File($request.pdf; fk posix path)
End if
$report.pdf:=$parser.convertFile($pdf; "md")
$json:=JSON Parse($report.cases[1].value)
$report.jsonSchema:=$json.schema_name
$bad:=$requestFile.parent.file("bad.pdf")
$bad.setText("%PDF-1.4\nnot a PDF")
$report.invalidPdf:=$parser.convertFile($bad; "md")
$report.version:=$parser.version()
$report.formats:=$parser.capabilities()
If ($report.invalidFormat.ok | $report.missing.ok | $report.invalidPdf.ok | Not($report.default.ok) | Not($report.pdf.ok) | Not($report.version.ok) | Not($report.formats.ok))
	$report.success:=False
End if
$report.finished:=True
ON ERR CALL(HOST_PreviousHandler; ek local)
$statusFile.setText(JSON Stringify($report))
QUIT 4D
