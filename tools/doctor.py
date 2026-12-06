#!/usr/bin/env python3
"""Check local release prerequisites without reading tender materials."""
import argparse
import importlib.metadata
import json
import platform
import shutil
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf', action='store_true', help='also require Poppler for the full PDF demo')
    args = parser.parse_args()
    errors = []
    if sys.version_info < (3, 12):
        errors.append('Python 3.12 or newer is required; this release is verified on CPython 3.12.')
    versions = {}
    for package in ('jsonschema', 'python-docx', 'PyMuPDF', 'Pillow', 'numpy', 'lxml', 'scipy', 'pypdfium2', 'pikepdf'):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            errors.append('Missing Python dependency: ' + package)
    office = None
    env = {}
    try:
        from run_generation import runtime_environment
        env, path = runtime_environment()
        office = str(path)
    except (OSError, ImportError) as exc:
        errors.append(str(exc))
    poppler = {name: shutil.which(name, path=env.get('PATH')) for name in ('pdftotext', 'pdfinfo')}
    if args.pdf and not all(poppler.values()):
        errors.append('PDF mode requires pdftotext and pdfinfo from Poppler on PATH.')
    report = {'ready': not errors, 'python': platform.python_version(), 'platform': platform.system(),
              'dependencies': versions, 'libreoffice': office, 'poppler': poppler, 'errors': errors}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
