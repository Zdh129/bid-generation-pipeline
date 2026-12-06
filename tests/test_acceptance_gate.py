import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import run_generation as entry


def fixture_output(tmp_path, monkeypatch, *, draft=False):
    out=tmp_path/'out';out.mkdir()
    artifacts={}
    for name in ('bid_from_template.docx','bid_from_template.pdf','bid_model.json'):
        (out/name).write_bytes(name.encode())
        artifacts[name]={'sha256':hashlib.sha256((out/name).read_bytes()).hexdigest()}
    (out/'build_meta.json').write_text(json.dumps({'input_signature':'current','draft':draft,'artifacts':artifacts,'bid_model_sha256':artifacts['bid_model.json']['sha256']}))
    reference=tmp_path/'v8.docx';reference.write_bytes(b'reference')
    monkeypatch.setattr(entry,'ROOT',tmp_path)
    monkeypatch.setattr(entry,'input_signature',lambda:'current')
    monkeypatch.setattr(entry,'load_paths',lambda root:{'v8':str(reference)})
    monkeypatch.setattr(entry,'load_frozen_model',lambda path,fingerprint:{'fixture':True})
    return out


def test_changed_artifact_is_rejected_before_score(tmp_path,monkeypatch):
    out=fixture_output(tmp_path,monkeypatch)
    (out/'bid_from_template.docx').write_bytes(b'replaced by positive control')
    with pytest.raises(ValueError,match='产物缺失、已变化'):
        entry.accept(out)


def test_external_group_style_change_invalidates_generation_signature(tmp_path,monkeypatch):
    external=tmp_path/'external-style.json';external.write_text('{"groups":[]}')
    monkeypatch.setattr(entry,'ROOT',tmp_path)
    monkeypatch.setattr(entry,'load_paths',lambda root:{})
    monkeypatch.setattr(entry,'load_project',lambda root:{'quote_group_styles':str(external)})
    before=entry.input_signature()
    external.write_text('{"groups":[{"changed":true}]}')
    assert entry.input_signature()!=before


def test_100_score_cannot_override_draft_or_pending_sources(tmp_path,monkeypatch):
    import check_layout,score_against_v8
    out=fixture_output(tmp_path,monkeypatch,draft=True)
    monkeypatch.setattr(check_layout,'run_checks',lambda *args:{'summary':{}})
    monkeypatch.setattr(score_against_v8,'score',lambda *args,**kwargs:{'score':100,'blocked_99':False,'blockers_99':[]})
    monkeypatch.setattr(entry,'readiness',lambda **kwargs:{'ready':False,'errors':['来源页仍待识别或复核']})
    report=entry.accept(out)
    assert report['accepted'] is False
    assert any('草稿' in s for s in report['blockers'])
    assert any('来源页' in s for s in report['blockers'])
    layout=json.loads((out/'acceptance_layout.json').read_text())
    assert layout['source']['docx_sha256']==hashlib.sha256((out/'bid_from_template.docx').read_bytes()).hexdigest()
