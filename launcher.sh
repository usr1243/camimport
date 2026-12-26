#!/bin/sh
# Wird als "CamImport" installiert, damit macOS in "Anmeldeobjekte" diesen Namen statt python3 zeigt.
exec /usr/bin/python3 "$(dirname "$0")/camimport.py" "$@"
