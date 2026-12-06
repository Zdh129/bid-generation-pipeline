"""Actual staged entrypoint fingerprints every active inventory dependency."""
from pathlib import Path
import importlib.util,json,sys
import pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tools'),str(R/'tests'),str(R/'.deps')]
from test_inventory_source_authority import raster_bundle
spec=importlib.util.spec_from_file_location('inventory_main_under_test',R/'tools/run_generation.py');main=importlib.util.module_from_spec(spec);spec.loader.exec_module(main)

@pytest.mark.parametrize('which',['facts','review','original_raster','inspection_preview'])
def test_same_length_active_inventory_file_mutations_invalidate_generation_signature(raster_bundle,tmp_path,monkeypatch,which):
 pages,spec,pack,review=raster_bundle;root=tmp_path/'fingerprint-project';(root/'config').mkdir(parents=True);(root/'work').mkdir()
 project={'inventory_source_fact_packs':[spec]};(root/'config/project.json').write_text(json.dumps(project));(root/'config/paths.json').write_text('{}')
 monkeypatch.setattr(main,'ROOT',root);monkeypatch.delenv('BID_PATHS_CONFIG',raising=False);monkeypatch.delenv('BID_PROJECT_CONFIG',raising=False)
 facts=json.loads(pack.read_text());target={'facts':pack,'review':review,'original_raster':Path(facts['source']['source_path']),
  'inspection_preview':Path(facts['source_review']['inspection_previews'][0]['path'])}[which]
 original=target.read_bytes();before=main.input_signature()
 if which in {'facts','review'}:changed=original.replace(b'  "',b'\t "',1);assert changed!=original
 else:changed=original[:-1]+bytes([original[-1]^1])
 assert len(changed)==len(original);target.write_bytes(changed)
 assert main.input_signature()!=before and json.loads((root/'config/project.json').read_text())==project
 target.write_bytes(original);assert main.input_signature()==before
