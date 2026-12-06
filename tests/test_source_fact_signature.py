"""Exercise the actual staged entrypoint's external-byte fingerprint."""
from pathlib import Path
import importlib.util,json,sys
import pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tools'),str(R/'.deps')]
spec=importlib.util.spec_from_file_location('stage_fact_main',R/'tools/run_generation.py');main=importlib.util.module_from_spec(spec);spec.loader.exec_module(main)

@pytest.mark.parametrize('which',['facts','review'])
def test_same_length_external_bytes_invalidate_actual_input_signature(tmp_path,monkeypatch,which):
 monkeypatch.delenv('BID_PROJECT_CONFIG',raising=False);monkeypatch.delenv('BID_PATHS_CONFIG',raising=False);monkeypatch.setattr(main,'ROOT',tmp_path)
 (tmp_path/'config').mkdir();(tmp_path/'work').mkdir()
 facts=tmp_path/'facts.json';review=tmp_path/'review.json';facts.write_text('{"value":1}');review.write_text('{"state":1}')
 import hashlib
 sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
 project={'source_fact_packs':[{'facts_path':str(facts),'facts_sha256':sha(facts),'review_path':str(review),'review_sha256':sha(review)}]}
 (tmp_path/'config/project.json').write_text(json.dumps(project));(tmp_path/'config/paths.json').write_text('{}')
 before=main.input_signature();target=facts if which=='facts'else review;old=target.read_bytes();target.write_bytes(old.replace(b'1',b'2'))
 assert len(target.read_bytes())==len(old)and main.input_signature()!=before
 assert json.loads((tmp_path/'config/project.json').read_text())==project
 target.write_bytes(old);assert main.input_signature()==before
