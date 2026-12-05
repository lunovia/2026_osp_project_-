"""Read-only EumBang data/photo backup. Never restores or changes Firebase."""
import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

NODES = ('users', 'rooms', 'reviews', 'handovers', 'inquiries', 'visit_calendars', 'favorites')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode()


def snapshot(db):
    return {node: db.child(node).get().val() for node in NODES}


def create_backup(db, uploads, output):
    uploads, output = Path(uploads).resolve(), Path(output).absolute()
    if uploads.exists() and not uploads.is_dir():
        raise ValueError('Upload path is not a folder.')
    # A backup under uploads could recursively include itself.
    if output.resolve().is_relative_to(uploads):
        raise ValueError('Choose a backup folder outside uploads.')
    data = snapshot(db)
    if data != snapshot(db):
        raise ValueError('Database changed during reading; retry when writes are paused.')
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(output, 0o700)
    photos = output / 'photos'
    photos.mkdir(mode=0o700)
    hashes = {}
    # Include unreferenced files too: older uploads must not be discarded.
    for source in sorted(uploads.iterdir()) if uploads.is_dir() else []:
        if source.is_symlink():
            raise ValueError('Upload symlinks are not supported.')
        if not source.is_file():
            continue
        dest = photos / source.name
        shutil.copyfile(source, dest)
        os.chmod(dest, 0o600)
        hashes[source.name] = digest(dest.read_bytes())
        if hashes[source.name] != digest(source.read_bytes()):
            raise ValueError('Photo changed during copying; retry when writes are paused.')
    if data != snapshot(db):
        raise ValueError('Database changed while copying photos; backup is incomplete.')
    missing = []
    for node in ('rooms', 'reviews', 'handovers'):
        for record in (data[node] or {}).values():
            if not isinstance(record, dict):
                continue
            for name in record.get('images', []):
                if name not in hashes:
                    missing.append(name)
    payload = encode(data)
    manifest = dict(created_at=datetime.now(timezone.utc).isoformat(), nodes=list(NODES),
                    database_sha256=digest(payload), photos=hashes,
                    source_folder_present=uploads.is_dir(),
                    missing_photos=sorted(set(missing)), complete=not missing and uploads.is_dir())
    # Exclusive creation: existing backups are never overwritten.
    for name, contents in [('database.json', payload), ('manifest.json', encode(manifest))]:
        with (output / name).open('xb') as file:
            os.chmod(file.name, 0o600)
            file.write(contents)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--uploads', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path,
                        help='New private directory OUTSIDE the repository')
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error('Store private backups outside the repository.')
    from database import RoomDBhandler
    manifest = create_backup(RoomDBhandler().db, args.uploads, args.output)
    print(f"Backup: {len(manifest['photos'])} photos; {len(manifest['missing_photos'])} missing references")
    return 0 if manifest['complete'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
