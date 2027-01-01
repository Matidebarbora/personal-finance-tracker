#!/bin/sh
# Builds Wallet.app, a double-click launcher for the web app. Run again if you move the project.
#   scripts/make_app.sh [destination]      (default: ~/Applications/Wallet.app)
# For testing: WALLET_DB, PORT and OPEN_CMD override the database, port and browser command.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
APP=${1:-"$HOME/Applications/Wallet.app"}
PORT=${PORT:-8765}
DB=${WALLET_DB:-"$ROOT/finances.db"}
OPEN_CMD=${OPEN_CMD:-/usr/bin/open}

[ -x "$ROOT/.venv/bin/python" ] || { echo "Falta .venv: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
[ -f "$ROOT/web/frontend/dist/index.html" ] || (cd "$ROOT/web/frontend" && npm install && npm run build)

SRC=$(mktemp)
trap 'rm -f "$SRC"' EXIT
cat > "$SRC" <<APPLESCRIPT
property projectDir : "$ROOT"
property dbPath : "$DB"
property thePort : "$PORT"
property openCmd : "$OPEN_CMD"
property serverPid : ""

on appURL()
	return "http://127.0.0.1:" & thePort
end appURL

on isUp()
	try
		do shell script "/usr/bin/curl -sf -m 1 " & appURL() & "/api/meta | /usr/bin/grep -q periods"
		return true
	on error
		return false
	end try
end isUp

-- the build time in the URL stops the browser from showing a cached, outdated page
on showApp()
	set stamp to do shell script "/usr/bin/stat -f %m " & quoted form of (projectDir & "/web/frontend/dist/index.html")
	do shell script openCmd & " " & quoted form of (appURL() & "/?v=" & stamp)
end showApp

on run
	set serverPid to ""
	if not isUp() then
		set serverPid to do shell script "cd " & quoted form of projectDir & " || exit 1; WALLET_DB=" & quoted form of dbPath & " PORT=" & thePort & " .venv/bin/python web/server.py >> \$HOME/Library/Logs/Wallet.log 2>&1 & echo \$!"
		repeat 50 times
			if isUp() then exit repeat
			delay 0.2
		end repeat
		if not isUp() then
			display alert "Wallet no pudo arrancar" message "Revisa ~/Library/Logs/Wallet.log"
			quit
			return
		end if
	end if
	showApp()
end run

-- clicking the Dock icon again brings the page back
on reopen
	showApp()
end reopen

on quit
	if serverPid is not "" then
		try
			do shell script "kill " & serverPid
		end try
		set serverPid to ""
	end if
	continue quit
end quit
APPLESCRIPT

mkdir -p "$(dirname "$APP")"
rm -rf "$APP"
/usr/bin/osacompile -s -o "$APP" "$SRC"
echo "Creada: $APP"
