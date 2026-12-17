#!/usr/bin/env python3
"""Sauvegarde à chaud de la base SQLite (antivol.db) et du dossier uploads/."""

import datetime
import os
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("ANTIVOL_DATA_DIR", str(BASE))).resolve()
BACKUP_DIR = Path(os.environ.get("BACKUP_DIR", str(BASE / "backups"))).resolve()
KEEP = max(1, int(os.environ.get("BACKUP_KEEP", "7")))


def main():
    if os.environ.get("TURSO_DATABASE_URL", "").strip() or os.environ.get("TURSO_AUTH_TOKEN", "").strip():
        print(
            "ERREUR : scripts/backup.py sauvegarde uniquement SQLite local. "
            "Aucune archive Turso n'a été créée. Utilisez une procédure "
            "d'export Turso vérifiée et sauvegardez également photo_blobs.",
            file=sys.stderr,
        )
        return 2

    db_path = DATA_DIR / "antivol.db"
    uploads_dir = DATA_DIR / "uploads"

    if not db_path.exists():
        print(f"Base introuvable : {db_path}", file=sys.stderr)
        return 1

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive_path = BACKUP_DIR / f"antivol-backup-{stamp}.tar.gz"

    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / "antivol.db"
        src = sqlite3.connect(str(db_path), timeout=30)
        dst = sqlite3.connect(str(db_copy))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        with tarfile.open(archive_path, "w:gz") as tar:
            tar.add(db_copy, arcname="antivol.db")
            if uploads_dir.exists():
                tar.add(uploads_dir, arcname="uploads")

    # Rotation des anciennes sauvegardes
    backups = sorted(BACKUP_DIR.glob("antivol-backup-*.tar.gz"))
    for old in backups[:-KEEP]:
        old.unlink(missing_ok=True)

    size_kb = archive_path.stat().st_size / 1024
    print(f"Sauvegarde créée : {archive_path} ({size_kb:.1f} Ko, conservation={KEEP})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
