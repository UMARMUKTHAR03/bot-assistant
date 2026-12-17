"""Take a timestamped, consistent snapshot of each SQLite file without overwriting it."""
import argparse
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def backup(source, destination):
    root = destination / datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    root.mkdir(parents=True, mode=0o700)
    for path in source.glob("*.sqlite3"):
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(root / path.name)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise RuntimeError("Backup failed integrity check.")
    for path in source.glob("*.projects"):
        shutil.copytree(path, root / path.name, symlinks=True)
    return root


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(backup(args.source, args.destination))
