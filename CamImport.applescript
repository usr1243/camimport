on run
	set p to POSIX path of (path to home folder) & "Library/Application Support/CamImport/ui_server.py"
	do shell script "/usr/bin/python3 " & quoted form of p & " >/dev/null 2>&1 &"
end run
