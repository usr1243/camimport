#!/bin/bash
# CamImport installieren. Deinstallieren:
#   launchctl bootout gui/$(id -u)/com.camimport.agent
#   rm ~/Library/LaunchAgents/com.camimport.agent.plist; rm -r ~/Applications/CamImport.app
#   (Daten liegen in ~/Library/Application Support/CamImport)
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
APPDIR="$HOME/Library/Application Support/CamImport"
LA="$HOME/Library/LaunchAgents/com.camimport.agent.plist"
LABEL=com.camimport.agent

mkdir -p "$APPDIR" "$HOME/Library/Logs" "$HOME/Applications" "$HOME/Library/LaunchAgents"
cp "$SRC/camimport.py" "$SRC/ui_server.py" "$SRC/ui_window.js" "$SRC/ui.html" "$SRC/CamImport.applescript" "$APPDIR/"
# Startdatei mit sprechendem Namen (der Dienst startet diese, nicht python3 direkt)
cp "$SRC/launcher.sh" "$APPDIR/CamImport"
chmod 755 "$APPDIR/CamImport"
# config nur anlegen, wenn es noch keine gibt (Einstellungen bleiben bei Updates erhalten)
[ -f "$APPDIR/config.json" ] || cp "$SRC/config.default.json" "$APPDIR/config.json"
/usr/bin/python3 -m py_compile "$APPDIR/camimport.py" "$APPDIR/ui_server.py"

sed "s#__HOME__#$HOME#g" "$SRC/com.camimport.agent.plist" > "$LA"
plutil -lint "$LA"

rm -rf "$HOME/Applications/CamImport.app"
osacompile -l JavaScript -o "$HOME/Applications/CamImport.app" "$SRC/CamImportApp.js"
ICONFILE=$(/usr/libexec/PlistBuddy -c "Print :CFBundleIconFile" "$HOME/Applications/CamImport.app/Contents/Info.plist" 2>/dev/null || echo applet)
cp "$SRC/CamImport.icns" "$HOME/Applications/CamImport.app/Contents/Resources/${ICONFILE%.icns}.icns"
touch "$HOME/Applications/CamImport.app"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$LA"
echo "Installiert. Programm: ~/Applications/CamImport.app  (ins Dock ziehen)"
launchctl print "gui/$(id -u)/$LABEL" | head -5
