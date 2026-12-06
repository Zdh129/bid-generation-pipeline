"""Portable executable selection and isolated evidence-conversion boundaries."""
from pathlib import Path
from types import SimpleNamespace
import os
import sys
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_generation as entry
import evidence_chain as chain


def executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('test executable; never launched')
    path.chmod(0o755)
    return path


@pytest.fixture
def no_installations(monkeypatch, tmp_path):
    monkeypatch.setattr(entry.platform, 'system', lambda: 'Linux')
    monkeypatch.setattr(entry.shutil, 'which', lambda name, path=None: None)
    return tmp_path / 'optional-runtime'


def test_explicit_soffice_precedes_path_and_optional_runtime(monkeypatch, tmp_path):
    explicit = executable(tmp_path / 'chosen/soffice')
    other = executable(tmp_path / 'path/soffice')
    monkeypatch.setattr(entry.shutil, 'which', lambda name, path=None: str(other) if name == 'soffice' else None)
    assert entry._find_soffice({'BID_SOFFICE': str(explicit), 'PATH': 'test-path'}, tmp_path) == explicit


def test_invalid_explicit_soffice_does_not_silently_select_another_binary(monkeypatch, tmp_path):
    other = executable(tmp_path / 'path/soffice')
    monkeypatch.setattr(entry.shutil, 'which', lambda name, path=None: str(other) if name == 'soffice' else None)
    with pytest.raises(FileNotFoundError, match='BID_SOFFICE'):
        entry._find_soffice({'BID_SOFFICE': str(tmp_path / 'missing'), 'PATH': 'test-path'}, tmp_path)


@pytest.mark.parametrize('name', ['soffice', 'libreoffice'])
def test_system_path_precedes_existing_optional_bundle(monkeypatch, tmp_path, name):
    system = executable(tmp_path / 'system' / name)
    executable(tmp_path / 'native/libreoffice-headless/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice')
    monkeypatch.setattr(entry.shutil, 'which', lambda command, path=None: str(system) if command == name else None)
    assert entry._find_soffice({'PATH': 'system-only'}, tmp_path) == system


def test_mac_user_application_is_discovered_without_runtime(monkeypatch, tmp_path, no_installations):
    monkeypatch.setattr(entry.platform, 'system', lambda: 'Darwin')
    monkeypatch.setattr(entry.Path, 'home', lambda: tmp_path)
    binary = executable(tmp_path / 'Applications/LibreOffice.app/Contents/MacOS/soffice')
    assert entry._find_soffice({'PATH': ''}, no_installations) == binary


def test_windows_program_files_are_discovered_without_path(monkeypatch, tmp_path, no_installations):
    monkeypatch.setattr(entry.platform, 'system', lambda: 'Windows')
    binary = executable(tmp_path / 'program-files/LibreOffice/program/soffice.exe')
    assert entry._find_soffice({'PATH': '', 'PROGRAMFILES': str(tmp_path / 'program-files')}, no_installations) == binary


def test_only_an_existing_executable_bundle_can_be_a_final_fallback(tmp_path, no_installations):
    binary = executable(no_installations / 'native/libreoffice-headless/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice')
    assert entry._find_soffice({'PATH': ''}, no_installations) == binary
    binary.unlink()
    with pytest.raises(FileNotFoundError, match='BID_SOFFICE'):
        entry._find_soffice({'PATH': ''}, no_installations)


def test_runtime_environment_keeps_system_path_first_and_fonts_optional(monkeypatch, tmp_path):
    binary = executable(tmp_path / 'lo/soffice')
    runtime = tmp_path / 'runtime'
    (runtime / 'bin/override').mkdir(parents=True)
    monkeypatch.setattr(entry, 'ROOT', tmp_path)
    monkeypatch.setenv('BID_SOFFICE', str(binary))
    monkeypatch.setenv('BID_RUNTIME_ROOT', str(runtime))
    monkeypatch.setenv('PATH', str(tmp_path / 'system-bin'))
    monkeypatch.delenv('FONTCONFIG_FILE', raising=False)
    env, selected = entry.runtime_environment()
    assert selected == binary
    assert env['PATH'].split(os.pathsep) == [str(tmp_path / 'system-bin'), str(runtime / 'bin/override')]
    assert 'FONTCONFIG_FILE' not in env
    assert os.environ['PATH'] == str(tmp_path / 'system-bin')


def test_native_evidence_uses_an_isolated_original_copy_and_fresh_profile_without_custom_fonts(monkeypatch, tmp_path):
    source = tmp_path / 'source.docx'
    original = b'independent source bytes'
    source.write_bytes(original)
    source.with_suffix('.pdf').write_bytes(b'not an acceptable conversion cache')
    binary = executable(tmp_path / 'system-soffice')
    monkeypatch.setattr(entry, 'runtime_environment', lambda: ({'PATH': ''}, binary))
    monkeypatch.setattr(chain, '__file__', str(tmp_path / 'tools/evidence_chain.py'))
    calls = []

    def convert(command, **kwargs):
        incoming = Path(command[-1])
        out = Path(command[command.index('--outdir') + 1])
        assert command[0] == str(binary) and incoming != source
        assert incoming.read_bytes() == original
        assert '-env:UserInstallation=' in command[1]
        assert str(source.with_suffix('.pdf')) not in command
        assert 'FONTCONFIG_FILE' not in kwargs['env']
        converted = out / 'source.pdf'
        converted.write_bytes(b'%PDF-independent-new-conversion\n' + b'x' * 150)
        calls.append((command[1], converted))
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    monkeypatch.setattr(chain.subprocess, 'run', convert)
    for _ in range(2):
        with chain._independent_native_pdf(source) as converted:
            assert converted.read_bytes().startswith(b'%PDF-independent-new-conversion')
        assert not converted.exists()
    assert calls[0][0] != calls[1][0]
    assert source.read_bytes() == original


def test_custom_fontconfig_is_copied_with_an_isolated_cache(monkeypatch, tmp_path):
    source = tmp_path / 'source.docx'
    source.write_bytes(b'original')
    binary = executable(tmp_path / 'soffice')
    config = tmp_path / 'fonts.conf'
    content = b'<fontconfig><dir>fonts</dir><cachedir>original-cache</cachedir></fontconfig>'
    config.write_bytes(content)
    monkeypatch.setattr(entry, 'runtime_environment', lambda: ({'FONTCONFIG_FILE': str(config)}, binary))

    def convert(command, **kwargs):
        copied = Path(kwargs['env']['FONTCONFIG_FILE'])
        assert copied != config
        cache = ET.parse(copied).getroot().findall('cachedir')
        assert len(cache) == 1 and Path(cache[0].text).parent == kwargs['cwd']
        out = Path(command[command.index('--outdir') + 1])
        (out / 'source.pdf').write_bytes(b'%PDF-new\n' + b'x' * 150)
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    monkeypatch.setattr(chain.subprocess, 'run', convert)
    with chain._independent_native_pdf(source) as converted:
        assert converted.is_file()
    assert config.read_bytes() == content


@pytest.mark.parametrize('returncode,output', [(1, b'%PDF-' + b'x' * 150), (0, b'bad')])
def test_failed_or_missing_conversion_is_not_treated_as_independent_evidence(monkeypatch, tmp_path, returncode, output):
    source = tmp_path / 'source.docx'
    source.write_bytes(b'original')
    binary = executable(tmp_path / 'soffice')
    monkeypatch.setattr(entry, 'runtime_environment', lambda: ({}, binary))
    monkeypatch.setattr(chain, '__file__', str(tmp_path / 'tools/evidence_chain.py'))

    def convert(command, **kwargs):
        out = Path(command[command.index('--outdir') + 1])
        (out / 'source.pdf').write_bytes(output)
        return SimpleNamespace(returncode=returncode, stdout='', stderr='conversion failed')

    monkeypatch.setattr(chain.subprocess, 'run', convert)
    with pytest.raises(RuntimeError, match='独立原件转换失败'):
        with chain._independent_native_pdf(source):
            pytest.fail('failed conversion was accepted')
