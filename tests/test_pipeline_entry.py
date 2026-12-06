import csv
import importlib.util
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from ceiling_prepare import validate_ceiling_csv
from repo_paths import validate_project
from judge_deviations import generate


def test_rejects_ceiling_total_mismatch(tmp_path):
    import pytest
    p=tmp_path/'c.csv'
    with p.open('w',newline='') as f:
        csv.writer(f).writerows([['限价'],['序号','名称','参数','单位','数量','单价','合价'],['1','设备','','台','2','10','20']])
    assert validate_ceiling_csv(p,20)['count']==1
    with pytest.raises(ValueError,match='合计'):
        validate_ceiling_csv(p,21)
    p.write_text(p.read_text().replace('数量,单价','单价,数量'))
    with pytest.raises(ValueError,match='列顺序'):
        validate_ceiling_csv(p,20)


def test_generation_does_not_read_reference_and_ignores_rejected_evidence(tmp_path):
    param={'id':'P01-1','device_seq':1,'device':'设备','param_n':'1','star':True,'text':'容量：≥10mL'}
    (tmp_path/'requirements.json').write_text(json.dumps({'tech_params':[param]}))
    corpus=tmp_path/'att_corpus';corpus.mkdir()
    (corpus/'eq01_confirm.json').write_text(json.dumps({'seq':1,'file':'确认函.pdf','kind':'confirm','page_texts':[{'page':1,'text':'容量：20mL','verification_status':'rejected'}]}))
    # 故意没有devices.json/V8答案，且不读取它们。
    result=generate(tmp_path)
    assert result['evaluation_enabled'] is False
    assert result['v8_compared']==0
    assert result['judgements'][0]['verdict']=='无证据待确认'
    assert not result['judgements'][0]['evidence']


def test_real_project_cannot_silently_inherit_examples():
    errors=validate_project({'project_name':'示例采购项目','package_ceiling':float('nan')})
    assert any('示例' in e for e in errors)
    assert any('package_ceiling' in e for e in errors)


def test_recognition_task_reuse_requires_exact_source_sha_and_physical_page(tmp_path):
    from run_generation import write_recognition_tasks
    (tmp_path/'recognition_request.json').write_text(json.dumps({'package_root':'/data','documents':[
        {'source_file':'a.pdf','source_sha256':'a'*64,'pages':[1,2]},
        {'source_file':'copy/a.pdf','source_sha256':'a'*64,'pages':[1]},
        {'source_file':'other/a.pdf','source_sha256':'b'*64,'pages':[1]}]}))
    (tmp_path/'recognition_quality_request.json').write_text(json.dumps({'pages':[
        {'source_file':'a.pdf','source_sha256':'b'*64,'page':1,'check':'must not attach'},
        {'source_file':'a.pdf','source_sha256':'a'*64,'page':2,'check':'source page skew'}]}))
    report=write_recognition_tasks(tmp_path)
    assert (report['source_page_records'],report['unique_page_tasks'])==(4,3)
    assert report['tasks'][0]['source_files']==['a.pdf','copy/a.pdf']
    assert report['tasks'][0]['quality_flags']==[]
    assert report['tasks'][1]['quality_flags']==[{'check':'source page skew'}]


def test_failed_build_does_not_publish_template_as_finished_bid(tmp_path, monkeypatch):
    import pytest
    import run_generation as entry
    monkeypatch.setattr(entry,'ROOT',tmp_path)
    monkeypatch.setattr(entry,'check_configuration',lambda:({},{}))
    monkeypatch.setattr(entry,'readiness',lambda **kwargs:{'ready':True,'errors':[]})
    monkeypatch.setattr(entry,'runtime_environment',lambda:({},Path('/unneeded')))
    snapshot=tmp_path/'fixture-model.json';snapshot.write_text('{}')
    import hashlib
    monkeypatch.setattr(entry,'model_for_build',lambda fingerprint:{'path':snapshot,'sha256':hashlib.sha256(snapshot.read_bytes()).hexdigest(),'model':{}})
    class Result:
        returncode=1
        stdout='模板复制后发生错误'
    def fail(*args,**kwargs):
        stage=Path(kwargs['env']['BID_OUT_DIR'])
        (stage/'bid_from_template.docx').write_bytes(b'template-only')
        return Result()
    monkeypatch.setattr(entry.subprocess,'run',fail)
    output=tmp_path/'out'
    with pytest.raises(RuntimeError,match='未发布成品'):
        entry.build(output)
    assert not output.exists()
    assert not list(tmp_path.glob('.generation-stage-*'))
    assert list((tmp_path/'work/failed_runs').glob('*.log'))


def test_source_confirmation_dates_are_not_rewritten_as_bid_signature_date():
    from docx import Document
    from bid_r3_fixes import date_consistency_report
    doc=Document();doc.add_paragraph('投标日期：2026年11月3日');doc.add_paragraph('日期：2026年11月3日')
    table=doc.add_table(rows=2,cols=2)
    table.cell(0,0).text='招标文件要求的设备（技术）参数'
    table.cell(0,1).text='投标设备（技术）参数'
    table.cell(1,1).text='容量20ml 厂家日期：2026年11月1日'
    report=date_consistency_report(doc,['投标设备（技术）参数\n容量20ml 厂家日期：2026年11月1日'],{'iso':'2026-11-03'})
    assert report['pass']
    assert report['source_dates'][0]['date']=='2026-11-01'
    assert '2026年11月1日' in table.cell(1,1).text


def test_rebased_artifact_paths_do_not_change_unrelated_prefixes():
    from run_generation import rebase_paths
    old,new=Path('/tmp/stage'),Path('/tmp/output')
    result=rebase_paths({'pdf':'/tmp/stage/result.pdf','external':'/tmp/stage-other/input.pdf'},old,new)
    assert result['pdf']=='/tmp/output/result.pdf'
    assert result['external']=='/tmp/stage-other/input.pdf'


def test_draft_cannot_bypass_stale_source_integrity(tmp_path,monkeypatch):
    import pytest
    import run_generation as entry
    monkeypatch.setattr(entry,'check_configuration',lambda:({},{}))
    monkeypatch.setattr(entry,'model_for_build',lambda fingerprint:{'model':{}})
    monkeypatch.setattr(entry,'readiness',lambda **kwargs:{'ready':False,'errors':['识别来源已变化'],'blocking_errors':['识别来源已变化']})
    with pytest.raises(ValueError,match='草稿也不能绕过'):
        entry.build(tmp_path/'invalid',draft=True)
    assert not (tmp_path/'invalid').exists()


def test_continuous_pagination_hides_cover_without_restarting_body(monkeypatch):
    from docx import Document
    from docx.oxml.ns import qn
    import bid_r3_fixes as pagination
    doc=Document();doc.add_paragraph('封面');doc.add_section();doc.add_paragraph('投标函')
    monkeypatch.setattr(pagination,'load_project',lambda root:{'layout':{'pagination':'continuous'}})
    result=pagination.apply_page_numbering(doc,lambda run,**kw:None)
    assert result['mode']=='continuous'
    assert doc.sections[0].different_first_page_header_footer
    assert not doc.sections[1].different_first_page_header_footer
    assert doc.sections[0]._sectPr.find(qn('w:pgNumType')).get(qn('w:start'))=='1'
    assert doc.sections[1]._sectPr.find(qn('w:pgNumType')).get(qn('w:start')) is None
    assert not doc.sections[0].first_page_footer._element.findall('.//'+qn('w:instrText'))


def test_formal_quote_rejects_pending_offered_fields_but_allows_unpriced_v8_blank(tmp_path):
    import pytest
    from docx import Document
    from run_generation import verify_formal_quote
    doc=Document();t=doc.add_table(rows=2,cols=3)
    for c,value in zip(t.rows[0].cells,['序号','投标设备（技术）参数','投标单价']):c.text=value
    for c,value in zip(t.rows[1].cells,['1','【待确认】','____']):c.text=value
    path=tmp_path/'bid.docx';doc.save(path)
    with pytest.raises(RuntimeError,match='展示字段待确认'):verify_formal_quote(path)
    t.cell(1,1).text='容量20ml';doc.save(path)
    verify_formal_quote(path)
