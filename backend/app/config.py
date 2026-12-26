import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if value and key.strip() not in os.environ:
            os.environ[key.strip()] = value.strip()


_load_env()

API_PORT = int(os.environ.get("AGENTS_API_PORT", 8710))
AUTH_PORT = int(os.environ.get("AUTH_PORT", 8711))
WEB_PORT = int(os.environ.get("WEB_PORT", 8700))
PUBLIC_HOST = os.environ.get("PUBLIC_HOST") or "localhost"
AUTH_URL = os.environ.get("AUTH_INTERNAL_URL", f"http://127.0.0.1:{AUTH_PORT}")
HTTPS_CERT, HTTPS_KEY = os.environ.get("HTTPS_CERT", ""), os.environ.get("HTTPS_KEY", "")
HTTPS = bool(HTTPS_CERT and HTTPS_KEY)
PUBLIC_URL = os.environ.get("PUBLIC_URL") or f"{'https' if HTTPS else 'http'}://{PUBLIC_HOST}:{WEB_PORT}"
# The same web server under further names (EXTRA_HOSTS, comma separated).
EXTRA_HOSTS = [h.strip().lower() for h in os.environ.get("EXTRA_HOSTS", "").split(",") if h.strip()]
# the names other devices use for this machine; empty when the console is only used on it
REMOTE_HOSTS = [h for h in dict.fromkeys([PUBLIC_HOST.lower(), *EXTRA_HOSTS]) if h not in ("localhost", "127.0.0.1", "::1")]
ALLOWED_ORIGINS = {PUBLIC_URL.rstrip("/")} | {f"{'https' if HTTPS else 'http'}://{h}:{WEB_PORT}" for h in EXTRA_HOSTS}
FS_ROOT = Path(os.environ.get("AGENTS_FS_ROOT") or Path.home()).expanduser().resolve()
DB_PATH = ROOT / "backend" / "agents.db"
SCROLLBACK_BYTES = int(os.environ.get("AGENTS_SCROLLBACK_BYTES", 512 * 1024))
