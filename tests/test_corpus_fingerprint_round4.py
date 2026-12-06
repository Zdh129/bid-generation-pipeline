from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import run_generation


def test_same_length_imported_text_change_invalidates_frozen_inputs(tmp_path,monkeypatch):
    monkeypatch.setattr(run_generation,'ROOT',tmp_path)
    monkeypatch.setattr(run_generation,'load_paths',lambda root:{})
    monkeypatch.setattr(run_generation,'load_project',lambda root:{})
    monkeypatch.delenv('BID_PATHS_CONFIG',raising=False)
    monkeypatch.delenv('BID_PROJECT_CONFIG',raising=False)
    corpus=tmp_path/'work/att_corpus';corpus.mkdir(parents=True)
    p=corpus/'eq01_confirm.json';p.write_text('{"text":"100 V"}')
    first=run_generation.input_signature()
    p.write_text('{"text":"200 V"}')
    assert run_generation.input_signature()!=first
    second=run_generation.input_signature();assert second==run_generation.input_signature()
    p.unlink();assert run_generation.input_signature()!=second
