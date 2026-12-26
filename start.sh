#!/usr/bin/env bash
# Start auth, backend and web in the background (ports from .env, see env.sh; a port in use
# by another program is replaced by the next free one).
# Logs: .run/dev.log   Stop with ./stop.sh
set -euo pipefail
cd "$(dirname "$0")"
RUN=.run
PIDFILE=$RUN/agents.pid
LOG=$RUN/dev.log
PORTFILE=$RUN/ports
APP_DIR=$(pwd -P)
given_url=${PUBLIC_URL:-}
mkdir -p "$RUN"

if [[ -f $PIDFILE ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  [[ -f $PORTFILE ]] && source "$PORTFILE"
  source ./env.sh
  echo "Already running (pid $(cat "$PIDFILE")): $PUBLIC_URL"
  exit 0
fi
rm -f "$PORTFILE"
source ./env.sh
# A configured PUBLIC_URL (e.g. a reverse proxy) points at the web port: that one can't move then.
fixed_url=${given_url:-$(_env_get PUBLIC_URL)}

listeners() { lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null || true; }
# lsof only shows our own processes, so a connection attempt finds those of other users
in_use() { [[ -n $(listeners "$1") ]] || (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# Leftovers of this installation are not a reason to start a second one next to them.
for p in $(listeners "$WEB_PORT") $(listeners "$AUTH_PORT") $(listeners "$AGENTS_API_PORT"); do
  cwd=$(lsof -a -p "$p" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')
  if [[ $cwd == "$APP_DIR" || $cwd == "$APP_DIR"/* ]]; then
    echo "Signal Tower is still running here (pid $p). Run ./stop.sh first." >&2
    exit 1
  fi
done

taken=" "
pick() {  # pick NAME: keep the port in $NAME if it is free, else take the next free one
  local name=$1 want=${!1} port=${!1}
  while in_use "$port" || [[ $taken == *" $port "* ]]; do
    port=$((port + 1))
    if ((port > want + 100)); then echo "No free port from $want" >&2; exit 1; fi
  done
  if [[ $port != "$want" ]]; then
    if [[ $name == WEB_PORT && -n $fixed_url ]]; then
      echo "Port $want is in use and PUBLIC_URL is set: free the port or change WEB_PORT and PUBLIC_URL." >&2
      exit 1
    fi
    echo "Port $want is in use, taking $port ($name)."
  fi
  taken+="$port "
  printf -v "$name" '%s' "$port"
}
pick WEB_PORT
pick AUTH_PORT
pick AGENTS_API_PORT
# the services read the environment before .env; stop.sh reads the file
export WEB_PORT AUTH_PORT AGENTS_API_PORT
printf 'WEB_PORT=%s\nAUTH_PORT=%s\nAGENTS_API_PORT=%s\n' "$WEB_PORT" "$AUTH_PORT" "$AGENTS_API_PORT" > "$PORTFILE"
PUBLIC_URL=$given_url
source ./env.sh
URL=$PUBLIC_URL

# Install when dependencies are missing or a manifest changed since the last install.
stale() { local d=$1; [[ ! -f $d/node_modules/.package-lock.json ]] || [[ -n $(find "$d/package.json" "$d/package-lock.json" -newer "$d/node_modules/.package-lock.json" 2>/dev/null) ]]; }
if stale .; then npm install; fi  # the root's own tools; "setup" covers the parts
if stale web || stale auth || [[ ! -d backend/.venv ]]; then npm run setup; fi

set -m  # own process group, so stop.sh can end every child at once
nohup npm run dev > "$LOG" 2>&1 &
echo $! > "$PIDFILE"
set +m

printf "Starting"
for _ in $(seq 1 60); do
  if ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    echo; echo "Failed to start. Last log lines:" >&2; tail -n 30 "$LOG" >&2
    rm -f "$PIDFILE"; exit 1
  fi
  if curl -kfsS -o /dev/null $WEB_SCHEME://127.0.0.1:$WEB_PORT 2>/dev/null \
     && lsof -nP -iTCP:$AGENTS_API_PORT -sTCP:LISTEN -t >/dev/null 2>&1 \
     && lsof -nP -iTCP:$AUTH_PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo; echo "Running: $URL  (logs: $LOG)"; exit 0
  fi
  printf "."; sleep 1
done
echo
missing=()
lsof -nP -iTCP:$AUTH_PORT -sTCP:LISTEN -t >/dev/null 2>&1 || missing+=("auth :$AUTH_PORT")
lsof -nP -iTCP:$AGENTS_API_PORT -sTCP:LISTEN -t >/dev/null 2>&1 || missing+=("backend :$AGENTS_API_PORT")
curl -kfsS -o /dev/null $WEB_SCHEME://127.0.0.1:$WEB_PORT 2>/dev/null || missing+=("web :$WEB_PORT")
echo "Not up after 60s: ${missing[*]}. Last log lines:" >&2
tail -n 30 "$LOG" >&2
./stop.sh >/dev/null
exit 1
