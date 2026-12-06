#!/usr/bin/env python3
"""Build a deterministic source ZIP using a publication allowlist."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ('tools', 'tests', 'schema', 'standards', 'examples', 'docs', '.github')
ROOT_FILES = ('README.md', 'HANDOVER.md', 'VERSION', '.gitignore', 'RELEASE_NOTES.md',
              'requirements.txt', 'requirements-dev.txt', 'requirements-ocr.txt', 'requirements.lock.txt')
DENIED_PARTS = {'__pycache__', '.pytest_cache', '.venv', '.deps', '.git', 'output', 'work', 'data', 'cache', 'smoke', 'config', 'isolated_runner', 'logs', 'dist'}


def publication_files():
    files = [ROOT / name for name in ROOT_FILES if (ROOT / name).is_file()]
    files += sorted((ROOT / 'config').glob('*.example.json'))
    for name in DIRECTORIES:
        for path in (ROOT / name).rglob('*'):
            if (path.is_file() and not path.is_symlink()
                    and not set(path.relative_to(ROOT).parts) & DENIED_PARTS
                    and path.name != '.DS_Store' and path.suffix not in {'.pyc', '.pdf', '.docx', '.xls', '.xlsx'}):
                files.append(path)
    return sorted(set(files), key=lambda path: path.relative_to(ROOT).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    version = (ROOT / 'VERSION').read_text().strip()
    if not version or any(c not in '0123456789.-' for c in version):
        raise ValueError('VERSION must contain a numeric release version.')
    prefix = 'bid-generation-pipeline-' + version
    args.output.mkdir(parents=True, exist_ok=True)
    archive = args.output / (prefix + '.zip')
    files = publication_files()
    manifest = {'version': version, 'files': [
        {'path': p.relative_to(ROOT).as_posix(), 'bytes': p.stat().st_size,
         'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]}
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as output:
        payloads = [(p.relative_to(ROOT).as_posix(), p.read_bytes()) for p in files]
        payloads.append(('MANIFEST.json', (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode()))
        for name, data in payloads:
            info = zipfile.ZipInfo(prefix + '/' + name, date_time=(2026, 12, 6, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            output.writestr(info, data)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (args.output / 'SHA256SUMS').write_text(digest + '  ' + archive.name + '\n')
    print(json.dumps({'archive': str(archive), 'files': len(files), 'sha256': digest}, ensure_ascii=False))


if __name__ == '__main__':
    main()
