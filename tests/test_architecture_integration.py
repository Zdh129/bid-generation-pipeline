"""Independent cross-stage checks; no renderer import, OCR or full generation."""
from __future__ import annotations
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

from docx import Document
import pymupdf
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import bid_model as bm
import bid_pipeline as pipeline
import decision_engine
import run_generation as entry


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')


@pytest.fixture
def project_case(tmp_path,monkeypatch):
    root=tmp_path/'isolated-project';work=root/'work';package=root/'package'
    work.mkdir(parents=True);package.mkdir()
    original=package/'official.txt';original.write_text('容量120mL；功率200W；流量8L/min。')
    digest=hashlib.sha256(original.read_bytes()).hexdigest()
    source=[{'file':'official.txt','page':1,'source_sha256':digest}]
    devices=[{'seq':41,'name':'独立设备甲','params':[
        {'n':'1','index':1,'text':'容量≥100mL','star':False,'sources':deepcopy(source)},
        {'n':'2','index':2,'text':'功率200W','star':False,'sources':deepcopy(source)}]},
        {'seq':7,'name':'独立设备乙','params':[
        {'n':'1','index':1,'text':'流量≥10L/min','star':False,'sources':deepcopy(source)}]}]
    identities={(41,1):'capacity-contract-A',(41,2):'power-contract-A',(7,1):'flow-contract-B'}
    verdicts={identities[(41,1)]:'正偏离',identities[(41,2)]:'无偏离',identities[(7,1)]:'负偏离'}
    offers={identities[(41,1)]:'容量120mL',identities[(41,2)]:'功率200W',identities[(7,1)]:'流量8L/min'}
    params=[];judgements=[]
    for device in devices:
        for p in device['params']:
            identity=identities[(device['seq'],p['index'])]
            params.append({'id':identity,'device_seq':device['seq'],'device':device['name'],'param_n':p['n'],**{k:deepcopy(v) for k,v in p.items() if k!='n'}})
    # Valid local synthetic sources replace handwritten positive rows. The
    # architecture tests still own the same expected values and all assertions.
    from judge_deviations import judge_one,load_corpus,parse_explicit_deviations
    for device in devices:
        supplier=package/f"supplier-{device['seq']}.pdf"
        text=f"型号：M-{device['seq']}\n"+'\n'.join(
            f"{p['index']}、{offers[identities[(device['seq'],p['index'])]]}" for p in device['params'])
        with pymupdf.open() as pdf:
            page=pdf.new_page();page.insert_text((40,40),text,fontname='china-s',fontsize=10);pdf.save(supplier)
        save(work/f"att_corpus/eq{device['seq']}_confirm.json",{'seq':device['seq'],'file':supplier.name,
            'path':str(supplier),'source_file':supplier.name,'source_sha256':hashlib.sha256(supplier.read_bytes()).hexdigest(),
            'kind':'confirm','page_texts':[{'page':1,'text':text,'source':'recognition_import',
                'verification_status':'auto_passed','needs_review':False}]})
    corpus=load_corpus(work/'att_corpus')
    judgements=[judge_one(p,corpus[p['device_seq']],parse_explicit_deviations(corpus[p['device_seq']]),
        peer_requirements=[q['text']for q in params if q['device_seq']==p['device_seq']])for p in params]
    requirements={'devices':[{'seq':d['seq'],'name':d['name']} for d in devices],
        'tech_params':params,'star_clauses':[],'business_requirements_status':'verified','counts':{'tech_params':3}}
    brands={str(d['seq']):{'brand':'已确认品牌','model':f'M-{d["seq"]}'} for d in devices}
    project={'project_name':'独立采购甲','project_code':'PROJECT-A','package_no':'2','bidder_name':'独立投标人甲',
        'addressee':'独立采购方','delivery':'60日历日','warranty':'2年','package_ceiling':1000,'bid_date':'2026-11-03',
        'evidence_selection':{'selections':[]},'deviation_policy':{'positive_as_no_deviation':True,'source':'项目甲已确认政策'}}
    project['_configured_fields']=sorted(project)
    paths={'package_root':str(package),'attachments_dir':str(package),'v8':str(root/'reference-must-not-be-read.docx')}
    Path(paths['v8']).write_bytes(b'poison reference sentinel, not a generation input')
    save(work/'requirements.json',requirements);save(work/'devices.json',devices)
    save(work/'deviation_judgements.json',{'judgements':judgements});save(work/'r9/brand_model_r9.json',brands)
    save(work/'recognition_status.json',{'ready_for_generation':True,'counts':{'documents':1},'documents':[
        {'source_file':'official.txt','path':str(original),'source_sha256':digest,'page_count':1,
         'pages':[{'page':1,'state':'text_layer','verification_status':'human_verified','needs_review':False}]}]})
    (work/'ceiling_prices.csv').write_text('fixture file exists; prices are not interpreted by this boundary test')
    monkeypatch.setattr(entry,'ROOT',root)
    monkeypatch.setattr(entry,'load_paths',lambda _:deepcopy(paths))
    monkeypatch.setattr(entry,'load_project',lambda _:deepcopy(project))
    monkeypatch.setattr(entry,'input_signature',lambda:'a'*64)
    monkeypatch.setattr(entry,'check_configuration',lambda:(deepcopy(paths),deepcopy(project)))
    import entity_sections
    monkeypatch.setattr(entity_sections,'entity_content_status',lambda *args:{'ready_for_generation':True,'missing_count':0})
    model=entry.materialize_model()
    return SimpleNamespace(root=root,work=work,paths=paths,project=project,model=model,devices=devices,raw=judgements,identities=identities)


def forbidden(*args,**kwargs):raise AssertionError('unexpected recomputation or legacy loader')


def test_freeze_and_reuse_do_not_read_v8_or_recompute_decisions(project_case,monkeypatch):
    case=project_case;original_open=Path.open;poison=Path(case.paths['v8']).resolve()
    def guarded_open(path,*args,**kwargs):
        if path.resolve()==poison:raise AssertionError('generation-side V8 read')
        return original_open(path,*args,**kwargs)
    monkeypatch.setattr(Path,'open',guarded_open)
    frozen=entry.materialize_model()
    monkeypatch.setattr(decision_engine,'evaluate',forbidden)
    assert pipeline.read_model(case.work,'a'*64)==frozen
    assert entry.model_for_build('a'*64)['model']==frozen
    assert entry.readiness(model=frozen)['ready']


def test_supplied_model_controls_readiness_policy_and_project(project_case,monkeypatch):
    case=project_case;other=deepcopy(case.project)
    other['deviation_policy']={'positive_as_no_deviation':False}
    other['evidence_selection']=None
    monkeypatch.setattr(entry,'load_project',lambda _:deepcopy(other))
    monkeypatch.setattr(decision_engine,'evaluate',forbidden)
    gate=entry.readiness(model=case.model)
    assert gate['ready']
    assert bm.judgement_index(case.model)[(41,1)]['verdict']=='无偏离'


def test_missing_or_stale_model_cannot_fall_back_to_raw_ready(project_case,monkeypatch):
    case=project_case;monkeypatch.setattr(decision_engine,'evaluate',forbidden)
    monkeypatch.setattr(entry,'input_signature',lambda:'b'*64)
    gate=entry.readiness()
    assert not gate['ready']
    assert any('模型' in message for message in gate['blocking_errors'])
    with pytest.raises(ValueError):entry.model_for_build('b'*64)
    (case.work/'bid_model.json').unlink()
    gate=entry.readiness()
    assert not gate['ready']
    assert any('模型' in message for message in gate['blocking_errors'])
    assert not (case.work/'bid_model.json').exists()


def test_two_projects_and_reordered_devices_keep_exact_clause_identity(project_case):
    case=project_case;other=case.root/'other-work';shutil.copytree(case.work,other)
    data=json.loads((other/'devices.json').read_text());data.reverse();save(other/'devices.json',data)
    raw=json.loads((other/'deviation_judgements.json').read_text());raw['judgements'].reverse();save(other/'deviation_judgements.json',raw)
    project=deepcopy(case.project);project['project_name']='独立采购乙';project['bidder_name']='独立投标人乙'
    project['deviation_policy']={'positive_as_no_deviation':False}
    second=pipeline.freeze_model(case.root,other,case.paths,project,input_fingerprint='b'*64)
    third=pipeline.freeze_model(case.root,case.work,case.paths,case.project,input_fingerprint='a'*64)
    assert third==case.model
    assert second['project_snapshot']['bidder_name']=='独立投标人乙'
    index=bm.judgement_index(second)
    assert index[(41,1)]['id']=='capacity-contract-A'
    assert index[(7,1)]['id']=='flow-contract-B'
    assert index[(41,1)]['verdict']=='正偏离'
    assert index[(41,1)]['offered_text']=='容量120mL'


def test_renderer_and_real_docx_auditor_use_explicit_same_model_index(project_case,monkeypatch):
    import bid_r4_fixes as audit
    case=project_case;monkeypatch.setattr(audit,'load_judgement_index',forbidden)
    index=bm.judgement_index(case.model);devices=bm.devices_for_render(case.model)
    rows,joins=audit.build_param_rows(devices,pipeline.cite_evidence,judgement_index=index)
    assert {r['key']:r['judgement_id'] for r in joins}=={'41#1':'capacity-contract-A','41#2':'power-contract-A','7#1':'flow-contract-B'}
    doc=Document()
    for device in devices:
        table=doc.add_table(rows=1,cols=4)
        for c,text in zip(table.rows[0].cells,['序号','招标参数要求','偏离结论','引用证据']):c.text=text
        for values in rows[device['seq']]:
            for c,text in zip(table.add_row().cells,values):c.text=text
    path=case.root/'audit-fixture.docx';doc.save(path)
    result=audit.audit_docx_param_tables(path,devices,pipeline.cite_evidence,judgement_index=index,row_splits=[])
    assert result['rows_checked']==3 and result['row_mismatch']==0
    doc.tables[0].cell(1,2).text='负偏离';doc.save(path)
    with pytest.raises(audit.VerdictJoinError):audit.audit_docx_param_tables(path,devices,pipeline.cite_evidence,judgement_index=index,row_splits=[])


def test_build_gate_and_child_share_the_identical_frozen_snapshot(project_case,monkeypatch):
    case=project_case;seen=[];snapshots=[];real_snapshot=entry.model_for_build
    def snapshot(fingerprint):
        result=real_snapshot(fingerprint);snapshots.append(result);return result
    def gate(*,model=None):
        seen.append(model);return {'ready':True,'errors':[],'blocking_errors':[]}
    monkeypatch.setattr(entry,'model_for_build',snapshot);monkeypatch.setattr(entry,'readiness',gate)
    monkeypatch.setattr(entry,'runtime_environment',lambda:({},Path('/unused')))
    child_models=[]
    def child(command,**kwargs):
        env=kwargs['env'];stage=Path(env['BID_OUT_DIR'])
        child_models.append(bm.load_model(Path(env['BID_MODEL_PATH']),expected_fingerprint=env['BID_INPUT_FINGERPRINT']))
        (stage/'bid_from_template.docx').write_bytes(b'generated fixture bytes')
        save(stage/'build_meta.json',{'fixture':True})
        return SimpleNamespace(returncode=0,stdout='fixture subprocess')
    monkeypatch.setattr(entry.subprocess,'run',child)
    output=case.root/'result';meta=entry.build(output,draft=True,docx_only=True)
    assert len(seen)==len(snapshots)==1
    assert seen[0] is snapshots[0]['model'],'gate must inspect the exact snapshot sent to generation'
    assert child_models==[snapshots[0]['model']]
    assert bm.load_model(output/'bid_model.json',expected_fingerprint='a'*64)==snapshots[0]['model']
    assert meta['bid_model_sha256']==meta['artifacts']['bid_model.json']['sha256']


def test_child_cannot_change_staged_frozen_model_and_publish(project_case,monkeypatch):
    case=project_case
    monkeypatch.setattr(entry,'readiness',lambda **kwargs:{'ready':True,'errors':[],'blocking_errors':[]})
    monkeypatch.setattr(entry,'runtime_environment',lambda:({},Path('/unused')))
    def child(command,**kwargs):
        stage=Path(kwargs['env']['BID_OUT_DIR'])
        (stage/'bid_from_template.docx').write_bytes(b'generated fixture bytes')
        save(stage/'build_meta.json',{'fixture':True})
        Path(kwargs['env']['BID_MODEL_PATH']).write_text('changed inside child after rendering')
        return SimpleNamespace(returncode=0,stdout='fixture mutated stage snapshot')
    monkeypatch.setattr(entry.subprocess,'run',child)
    with pytest.raises(RuntimeError):entry.build(case.root/'invalid-result',draft=True,docx_only=True)
    assert not (case.root/'invalid-result').exists()
    assert not list(case.root.glob('.generation-stage-*'))


def test_stale_or_unknown_model_stops_build_before_child(project_case,monkeypatch):
    case=project_case;monkeypatch.setattr(entry,'readiness',lambda **kwargs:{'ready':True,'errors':[],'blocking_errors':[]})
    monkeypatch.setattr(entry.subprocess,'run',forbidden);monkeypatch.setattr(decision_engine,'evaluate',forbidden)
    monkeypatch.setattr(entry,'input_signature',lambda:'b'*64)
    with pytest.raises(ValueError):entry.build(case.root/'stale',draft=True)
    assert not (case.root/'stale').exists()
    monkeypatch.setattr(entry,'input_signature',lambda:'a'*64)
    model=deepcopy(case.model);model['schema_version']='unknown-future-version';save(case.work/'bid_model.json',model)
    with pytest.raises(ValueError):entry.build(case.root/'unknown',draft=True)
    assert not (case.root/'unknown').exists()


@pytest.mark.parametrize('metadata_key,value',[('seq',999),('name','无关设备名称'),('params',[])])
def test_render_metadata_cannot_replace_frozen_device_identity(project_case,metadata_key,value):
    model=deepcopy(project_case.model)
    model['devices'][0]['metadata'][metadata_key]=value
    # A producer can calculate a valid JSON digest; semantic validation must
    # still reject extension metadata that changes the renderer's core identity.
    model['provenance']['model_content_sha256']=bm._content_digest(model)
    with pytest.raises(bm.BidModelError):bm.devices_for_render(model)


def test_current_461_semantics_equal_independent_frozen_legacy_baseline():
    baseline=ROOT.parent/'测试记录/架构重构前_20261125'
    if not (baseline/'snapshot_manifest.json').is_file():pytest.skip('local full-material pre-refactor baseline not available')
    frozen=baseline/'frozen_repo';project=json.loads((baseline/'effective_project.json').read_text())
    paths=json.loads((frozen/'config/paths.json').read_text());raw=json.loads((frozen/'work/deviation_judgements.json').read_text())['judgements']
    result=decision_engine.evaluate(raw,project=project,reviews=pipeline.read_reviews(frozen,frozen/'work',project),source_resolver=pipeline.source_resolver(frozen,paths))
    assert result['judgements']==json.loads((baseline/'effective_r10.json').read_text())['judgements']
    assert result['summary']==json.loads((baseline/'legacy_summary.json').read_text())
