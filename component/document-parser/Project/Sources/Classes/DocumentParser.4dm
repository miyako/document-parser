property _cli : cs._CLI

Class constructor($target : Text)
	If ($target="")
		Case of
			: (Is macOS)
				$target:="macOS-universal"
			: (Is Windows)
				$target:="Windows-x64"
		End case
	End if
	This._cli:=cs._CLI.new("extract"; $target)

Function version()->$result : Object
	$result:=This._cli.execute(New collection("--version"))
	If ($result.ok)
		$result.value:=$result.stdout
	End if

Function capabilities()->$result : Object
	$result:=This._cli.execute(New collection("formats"))
	If ($result.ok)
		$result.value:=$result.stdout
	End if

Function convertFile($file : 4D.File; $format : Text)->$result : Object
	If ($file=Null)
		return New object("ok"; False; "error"; New object("code"; "invalid_input"; "message"; "A File is required"))
	End if
	If (Not($file.exists))
		return New object("ok"; False; "error"; New object("code"; "invalid_input"; "message"; "The input file does not exist"))
	End if
	If ($format="")
		$format:="md"
	End if
	If (($format#"md") & ($format#"json") & ($format#"html") & ($format#"text"))
		return New object("ok"; False; "error"; New object("code"; "invalid_options"; "message"; "Format must be md, json, html or text"))
	End if
	$result:=This._cli.execute(New collection("convert"; "--to"; $format; $file))
	If ($result.ok)
		$result.value:=$result.stdout
	End if
