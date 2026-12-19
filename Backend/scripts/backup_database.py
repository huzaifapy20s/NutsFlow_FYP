"""Create a private PostgreSQL custom-format backup without logging credentials.

Run from Backend: python scripts/backup_database.py
"""
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Config
from sqlalchemy.engine import make_url


def backup_database(prefix="before_uom"):
    if not prefix.replace("_", "").isalnum():
        raise ValueError("Backup prefix must contain letters, numbers or underscores.")
    url = make_url(Config.SQLALCHEMY_DATABASE_URI)
    if url.get_backend_name() != "postgresql":
        raise RuntimeError("This backup command supports PostgreSQL only.")
    executable = shutil.which("pg_dump")
    if not executable and os.name == "nt":
        candidates = sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin/pg_dump.exe"))
        executable = str(candidates[-1]) if candidates else None
    if not executable:
        raise RuntimeError("Install PostgreSQL client tools and add pg_dump to PATH.")
    directory = Path(__file__).resolve().parents[1] / "backups"
    directory.mkdir(exist_ok=True)
    path = directory / f"{prefix}_{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.dump"
    environment = os.environ.copy()
    environment["PGPASSWORD"] = url.password or ""
    command = [executable, "--host", url.host or "localhost", "--port", str(url.port or 5432),
               "--username", url.username or "postgres", "--dbname", url.database,
               "--format=custom", "--file", str(path), "--no-password"]
    subprocess.run(command, env=environment, check=True)
    if path.stat().st_size == 0:
        raise RuntimeError("The database backup is empty.")
    restore = Path(executable).with_name("pg_restore.exe" if os.name == "nt" else "pg_restore")
    subprocess.run([str(restore), "--list", str(path)], check=True, stdout=subprocess.DEVNULL)
    return path


if __name__ == "__main__":
    print(backup_database())
