"""Ship StickFrame + Agency to the VPS (Docker, behind the host's Caddy at studio.riaznur.com).

    .venv\\Scripts\\python scripts\\deploy_vps.py [--secrets] [--models] [--state] [--caddy]

Always: code (tar over ssh, no media, no secrets) -> docker compose build + up.
--secrets  rebuild /opt/projects/stickframe/secrets.env (mode 600) from the local keyring. Values travel only
           through ssh stdin; nothing is printed or written locally.
--models   copy models/kokoro once (338 MB).
--state    copy the two databases (consistent SQLite snapshots) so the server continues where this PC stopped.
--caddy    add the studio.riaznur.com site with a login; the password is sent to Telegram, never printed.
"""
from __future__ import annotations

import io
import secrets as pysecrets
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HOST = "timeline-vps"
DEST = "/opt/projects/stickframe"
CADDYFILE = "/opt/projects/riaznur/Caddyfile"
SKIP_DIRS = {".venv", "data", "renders", "projects", "exports", "backups", "logs", "models", "release", "node_modules",
             "__pycache__", ".pytest_cache", "tests", "style-reference"}
SKIP_FILES = {".env", "secrets.env"}


def ssh(cmd: str, data: bytes | None = None, check: bool = True) -> str:
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", HOST, cmd], input=data, capture_output=True, timeout=3600)
    if check and r.returncode != 0:
        raise SystemExit(f"remote command failed ({r.returncode}): {r.stderr.decode(errors='replace')[-800:]}")
    return r.stdout.decode(errors="replace")


def code_tar() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        def filt(ti: tarfile.TarInfo):
            parts = Path(ti.name).parts
            if any(p in SKIP_DIRS for p in parts) or Path(ti.name).name in SKIP_FILES:
                return None
            if parts[:2] == ("frontend", "src") or ti.name.endswith((".pyc", ".db", ".wal", ".shm", ".mp4", ".wav")):
                return None
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = "root"
            return ti
        for p in sorted(ROOT.iterdir()):
            tar.add(p, arcname=p.name, filter=filt)
    return buf.getvalue()


def push_code() -> None:
    blob = code_tar()
    print(f"code: {len(blob) / 1e6:.1f} MB")
    ssh(f"mkdir -p {DEST}/work {DEST}/models && rm -rf {DEST}/app.new && mkdir {DEST}/app.new && "
        f"tar xzf - -C {DEST}/app.new && rm -rf {DEST}/app.old && ([ -d {DEST}/app ] && mv {DEST}/app {DEST}/app.old || true) "
        f"&& mv {DEST}/app.new {DEST}/app && cp {DEST}/app/deploy/compose.yml {DEST}/compose.yml && chown -R 1500 {DEST}/work",
        blob)


def push_secrets() -> None:
    from backend.core import secrets
    lines, names = [], []
    for name in secrets.CREDENTIAL_NAMES:
        v = secrets.get_secret(name)
        if v and "'" not in v and "\n" not in v:
            lines.append(f"{name}='{v}'")
            names.append(name)
    ssh(f"umask 077 && cat > {DEST}/secrets.env && chmod 600 {DEST}/secrets.env", ("\n".join(lines) + "\n").encode())
    print("secrets:", ", ".join(names))


def push_models() -> None:
    have = ssh(f"ls -l {DEST}/models/kokoro 2>/dev/null || true")
    if "kokoro-v1.0.onnx" in have and "voices-v1.0.bin" in have:
        print("models: already there")
        return
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        tar.add(ROOT / "models" / "kokoro", arcname="kokoro")
    ssh(f"tar xf - -C {DEST}/models", buf.getvalue())
    print(f"models: {len(buf.getvalue()) / 1e6:.0f} MB copied")


def push_state() -> None:
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as td, tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in ("stickframe.db", "agency.db"):
            src = sqlite3.connect(str(ROOT / "data" / name))
            out = Path(td) / name
            dst = sqlite3.connect(str(out))
            src.backup(dst)
            src.close()
            if name == "agency.db":
                # the PC stays paused (only one publisher); the server copy runs. Windows media paths mean nothing there.
                dst.execute("delete from kv where key='paused'")
                dst.execute("update videos set video_path=null, thumb_path=null where status not in ('ready','scheduled')")
                dst.commit()
            dst.close()
            tar.add(out, arcname=f"data/{name}")
    ssh(f"cd {DEST} && docker compose stop web >/dev/null 2>&1; mkdir -p work/data && "
        f"rm -f work/data/stickframe.db-wal work/data/stickframe.db-shm && tar xzf - -C work && chown -R 1500 work",
        buf.getvalue())
    print("state: databases copied")


CADDY_BLOCK = """
# StickFrame Studio + the autonomous YouTube agency (/opt/projects/stickframe). Joins the riaznur_proxy
# network as stickframe-web. Behind Cloudflare like the other riaznur.com subdomains (same origin cert).
# Login required: the app itself trusts whoever reaches it. Host is rewritten to the app's allow-list.
studio.riaznur.com {
	tls /etc/caddy/certs/origin.pem /etc/caddy/certs/origin.key
	import hardening
	import applog
	basic_auth {
		owner HASH
	}
	reverse_proxy stickframe-web:8765 {
		header_up Host 127.0.0.1
		transport http {
			read_timeout 300s
		}
	}
}
"""


def push_caddy() -> None:
    cur = ssh(f"cat {CADDYFILE}")
    if "studio.riaznur.com" in cur:
        print("caddy: site already configured")
        return
    pw = pysecrets.token_urlsafe(18)
    h = ssh("docker exec -i riaznur-caddy-1 caddy hash-password", f"{pw}\n{pw}\n".encode()).strip().splitlines()[-1]
    if not h.startswith("$2"):
        raise SystemExit("caddy hash-password failed")
    new = cur.rstrip("\n") + "\n" + CADDY_BLOCK.replace("HASH", h)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    ssh(f"cp {CADDYFILE} {CADDYFILE}.bak-{stamp}-before-stickframe && cat > /tmp/Caddyfile.sf && "
        f"docker run --rm -e ACME_EMAIL=\"$(docker exec riaznur-caddy-1 printenv ACME_EMAIL)\" -v /tmp/Caddyfile.sf:/etc/caddy/Caddyfile:ro -v /opt/projects/riaznur/certs:/etc/caddy/certs:ro "
        f"caddy:2-alpine caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1 && "
        # write in place: the container bind-mounts this file by inode
        f"cat /tmp/Caddyfile.sf > {CADDYFILE} && rm /tmp/Caddyfile.sf && docker restart riaznur-caddy-1 >/dev/null",
        new.encode())
    from agency import telegram
    telegram.send("StickFrame Studio login (https://studio.riaznur.com)\nuser: owner\npassword: " + pw +
                  "\n\nSave it in your password manager, then you can delete this message.")
    print("caddy: studio.riaznur.com added (login sent to Telegram)")


def up() -> None:
    out = ssh(f"cd {DEST} && docker compose up -d --build 2>&1 | tail -5")
    print(out.strip())


if __name__ == "__main__":
    args = set(sys.argv[1:])
    push_code()
    if "--secrets" in args:
        push_secrets()
    if "--models" in args:
        push_models()
    if "--state" in args:
        push_state()
    if "--no-up" in args:
        print(ssh(f"cd {DEST} && docker compose build 2>&1 | tail -3").strip())
    else:
        up()
    if "--caddy" in args:
        push_caddy()
    print(ssh("docker ps --filter name=stickframe-web --format '{{.Names}} {{.Status}}'").strip())
