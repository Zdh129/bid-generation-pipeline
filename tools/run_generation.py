#!/usr/bin/env python3
"""生成侧统一入口：准备、判定、草稿/正式构建与独立阳性对照评估。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
if (ROOT/'.deps').is_dir():sys.path.insert(0,str(ROOT/'.deps'))
from repo_paths import load_paths, load_project, validate_project


def write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(path.suffix+'.tmp')
    staged.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    staged.replace(path)


def rebase_paths(value, previous: Path, current: Path):
    if isinstance(value,dict):return {k:rebase_paths(v,previous,current) for k,v in value.items()}
    if isinstance(value,list):return [rebase_paths(v,previous,current) for v in value]
    if isinstance(value,str) and (value==str(previous) or value.startswith(str(previous)+os.sep)):
        return str(current)+value[len(str(previous)):]
    return value


def input_signature() -> str:
    """防止构建期间输入或代码变化产生混合版本的成品。"""
    files=[ROOT/'config/project.json',ROOT/'config/paths.json']
    for override in ('BID_PATHS_CONFIG','BID_PROJECT_CONFIG'):
        if os.environ.get(override):files.append(Path(os.environ[override]))
    files += [ROOT/'work'/name for name in ('devices.json','requirements.json','ceiling_prices.csv','deviation_judgements.json','r9/brand_model_r9.json','recognition_status.json','page_assets.json','entity_profile.json','reviewed_decisions.json','quote_row_splits.json','quote_group_styles.json','evidence_selection.json')]
    # Imported/source-native text is an input even when edited text happens
    # to have the same character count in recognition_status.json.
    files += list((ROOT/'work'/'att_corpus').glob('*.json'))
    files += list((ROOT/'tools').glob('*.py'))
    files += list((ROOT/'schema').glob('*.json'))
    paths=load_paths(ROOT)
    project=load_project(ROOT)
    from source_illustrations import illustration_dependency_paths
    files += illustration_dependency_paths(project, ROOT.parent)
    from reviewed_source_facts import source_fact_dependency_paths
    files += source_fact_dependency_paths(project.get('source_fact_packs'), ROOT)
    from inventory_source_facts import inventory_dependency_paths
    files += inventory_dependency_paths(project.get('inventory_source_fact_packs'),ROOT)
    form=project.get('form_template') or {}
    if isinstance(form,dict) and isinstance(form.get('path'),str):
        form_path=Path(form['path']).expanduser()
        files.append(form_path if form_path.is_absolute() else ROOT/form_path)
    for key in ('quote_row_splits','quote_group_styles','reviewed_decisions','evidence_selection'):
        spec=project.get(key)
        if isinstance(spec,str) and spec:
            configured=Path(spec).expanduser()
            files.append(configured if configured.is_absolute() else ROOT/configured)
    if paths.get('template_dir'):files += list(Path(paths['template_dir']).glob('*.docx'))
    source_status=ROOT/'work/recognition_status.json'
    if source_status.is_file():
        for source in json.loads(source_status.read_text()).get('documents',[]):
            if source.get('pages') and source.get('path'):files.append(Path(source['path']))
    asset_status=ROOT/'work/page_assets.json'
    if asset_status.is_file():
        for asset in json.loads(asset_status.read_text()).get('assets',[]):
            if asset.get('image_path'):files.append(Path(asset['image_path']))
    digest=hashlib.sha256()
    for path in sorted(set(files),key=str):
        digest.update(str(path).encode());digest.update(b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b'missing')
    return digest.hexdigest()


def verify_formal_quote(docx_path: Path):
    from docx import Document
    doc=Document(docx_path)
    for table in doc.tables:
        headers=[''.join(c.text.split()) for c in table.rows[0].cells]
        matches=[i for i,h in enumerate(headers) if '投标设备' in h and '参数' in h]
        if not matches:continue
        column=matches[0]
        pending=[]
        for row_number,row in enumerate(table.rows[1:],2):
            if '合计' in row.cells[0].text:continue
            value=row.cells[column].text.strip()
            if not value or any(marker in value for marker in ('【待确认】','【待填】','无证据待确认')):
                pending.append(row_number)
        if pending:raise RuntimeError(f'正式报价表仍有{len(pending)}个投标参数展示字段待确认，未发布')
        return
    raise RuntimeError('正式文档缺少含投标参数的报价表，未发布')


def _find_soffice(env: dict, runtime: Path) -> Path:
    """Resolve a local LibreOffice executable without requiring a bundled runtime."""
    def executable(path):
        path = Path(path).expanduser()
        return path.is_file() and (os.name == 'nt' or os.access(path, os.X_OK))

    explicit = env.get('BID_SOFFICE')
    if explicit:
        selected = shutil.which(explicit, path=env.get('PATH', ''))
        candidate = Path(selected) if selected else Path(explicit).expanduser()
        if executable(candidate):
            return candidate.resolve()
        raise FileNotFoundError('BID_SOFFICE 未指向可执行的 LibreOffice：' + explicit)
    for name in ('soffice', 'libreoffice'):
        selected = shutil.which(name, path=env.get('PATH', ''))
        if selected and executable(selected):
            return Path(selected).resolve()

    installed = []
    if platform.system() == 'Darwin':
        for directory in (Path('/Applications'), Path.home()/'Applications'):
            for app in ('LibreOffice.app', 'LibreOfficeDev.app'):
                installed.append(directory/app/'Contents/MacOS/soffice')
    elif platform.system() == 'Windows':
        for variable in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            directory = env.get(variable)
            if directory:
                base = Path(directory)
                for prefix in (base, base/'Programs'):
                    installed.append(prefix/'LibreOffice/program/soffice.exe')
    for candidate in installed:
        if executable(candidate):
            return candidate.resolve()

    # A pre-existing optional runtime is a final fallback, never a prerequisite.
    for relative in ('native/libreoffice-headless/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice',
                     'native/libreoffice-headless/libreoffice/program/soffice',
                     'native/libreoffice-headless/libreoffice/program/soffice.exe'):
        candidate = runtime/relative
        if executable(candidate):
            return candidate.resolve()
    raise FileNotFoundError('未找到 LibreOffice。请安装并加入 PATH，或设置 BID_SOFFICE 为可执行文件路径。')


def runtime_environment() -> tuple[dict, Path]:
    env = os.environ.copy()
    runtime = Path(env.get('BID_RUNTIME_ROOT') or Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies')
    soffice = _find_soffice(env, runtime)
    extras = [str(p) for p in (runtime/'bin/override', runtime/'bin/fallback', runtime/'native/poppler/bin', runtime/'native/poppler/poppler/bin') if p.is_dir()]
    if extras:
        env['PATH'] = os.pathsep.join(([env['PATH']] if env.get('PATH') else []) + extras)
    if (ROOT/'.deps').is_dir():
        env['PYTHONPATH']=str(ROOT/'.deps')+(os.pathsep+env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    # 本机字体配置只影响导出进程，不修改系统或运行时目录。
    fontconfig = ROOT/'config/fonts.local.conf'
    if fontconfig.is_file():
        env['FONTCONFIG_FILE'] = str(fontconfig)
    return env, soffice


def check_configuration() -> tuple[dict, dict]:
    paths, project = load_paths(ROOT), load_project(ROOT)
    errors = validate_project(project)
    for key in ('package_root','template_dir','tender_dir','attachments_dir'):
        if not paths.get(key) or not Path(paths[key]).is_dir():
            errors.append(f'资料目录缺失或不存在：{key}')
    if errors:
        raise ValueError('；'.join(errors))
    return paths, project


def prepare(recognition: Path | None = None) -> dict:
    paths, project = check_configuration()
    with tempfile.TemporaryDirectory(prefix='.generation-prepare-',dir=ROOT) as temporary:
        staged_work=Path(temporary)/'work';staged_work.mkdir()
        report=_prepare_to(paths,project,staged_work,recognition)
        actual_work=ROOT/'work'
        for path in staged_work.rglob('*.json'):
            write_json(path,rebase_paths(json.loads(path.read_text(encoding='utf-8')),staged_work,actual_work))
        report=rebase_paths(report,staged_work,actual_work)
        backup=None;moved=[]
        if actual_work.exists():
            history=ROOT/'work_history';history.mkdir(exist_ok=True)
            backup=history/datetime.now(timezone.utc).strftime('prepare-%Y%m%dT%H%M%S%fZ')
            actual_work.rename(backup)
        try:
            staged_work.rename(actual_work)
            # 保留与本次识别输入独立的人工复核、对照标准、缓存及失败日志。
            for name in ('reviewed_decisions.json','reviewed_fields.json','quote_row_splits.json','quote_group_styles.json','evidence_selection.json','recognition_quality_request.json','v8_benchmark.json','v8_self_comparison.json','fontcache','failed_runs','att_cache_r10'):
                if backup and (backup/name).exists():
                    (backup/name).rename(actual_work/name);moved.append(name)
            write_recognition_tasks(actual_work)
            report['previous_work']=str(backup) if backup else None
            write_json(actual_work/'preparation_report.json',report)
        except Exception:
            for name in moved:(actual_work/name).rename(backup/name)
            shutil.rmtree(actual_work,ignore_errors=True)
            if backup:backup.rename(actual_work)
            raise
        return report


def write_recognition_tasks(work: Path) -> dict:
    """Deduplicate only identical original bytes and physical page numbers."""
    request=json.loads((work/'recognition_request.json').read_text())
    tasks={};records=0
    for source in request.get('documents',[]):
        for page in source['pages']:
            records+=1;key=(source['source_sha256'],page)
            task=tasks.setdefault(key,{'source_sha256':key[0],'page':page,'source_files':[],'quality_flags':[]})
            if source['source_file'] not in task['source_files']:task['source_files'].append(source['source_file'])
    quality=work/'recognition_quality_request.json'
    if quality.is_file():
        for row in json.loads(quality.read_text()).get('pages',[]):
            task=tasks.get((row.get('source_sha256'),row.get('page')))
            if task and row.get('source_file') in task['source_files']:
                task['quality_flags'].append({key:row[key] for key in ('check','estimated_skew_deg') if key in row})
    report={'package_root':request['package_root'],'purpose':'按原件SHA256与原物理页去重，非识别结果',
            'source_page_records':records,'unique_page_tasks':len(tasks),
            'tasks':list(tasks.values()),'recognition_run':False}
    write_json(work/'recognition_request_deduplicated.json',report)
    return report


def _prepare_to(paths: dict, project: dict, work: Path, recognition: Path | None) -> dict:
    from prepare_generation_inputs import prepare as prepare_inputs
    from ceiling_prepare import prepare_ceiling
    env, soffice = runtime_environment()
    # 转换只读取本地XLS；独立进程不影响另一个窗口的识别任务。
    previous = os.environ.get('FONTCONFIG_FILE')
    try:
        if env.get('FONTCONFIG_FILE'):os.environ['FONTCONFIG_FILE']=env['FONTCONFIG_FILE']
        ceiling = prepare_ceiling(paths, project, work/'ceiling_prices.csv', soffice)
    finally:
        if previous is None:os.environ.pop('FONTCONFIG_FILE',None)
        else:os.environ['FONTCONFIG_FILE']=previous
    data = prepare_inputs(paths, project, work, recognition)
    import pymupdf
    tender = Path(paths['tender_dir'])
    main_pdf = paths.get('tender_file')
    if not main_pdf:
        candidates = [p for p in tender.glob('*.pdf') if '附件' not in p.name]
        if len(candidates) != 1:raise ValueError('请通过tender_file配置唯一的主招标PDF')
        main_pdf = candidates[0]
    pdf = pymupdf.open(main_pdf)
    try:text='\n'.join(page.get_text('text') for page in pdf)
    finally:pdf.close()
    for relative in ('tender_text/example-tender.txt','r7/tender_main_raw.txt'):
        path=work/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8')
    annex = [p for p in tender.glob('*.pdf') if '附件3' in p.name]
    if len(annex)==1:
        pdf=pymupdf.open(annex[0])
        try:annex_text='\n'.join(page.get_text('text') for page in pdf)
        finally:pdf.close()
        (work/'tender_text/annex3-example-params.txt').write_text(annex_text,encoding='utf-8')
    devices=json.loads((work/'devices.json').read_text())
    if {d['seq'] for d in devices} != {d['seq'] for d in ceiling['items']}:
        raise ValueError('限价表与技术参数的设备编号不一致')
    from bid_r3_fixes import resolve_bid_date
    req_path=work/'requirements.json';req=json.loads(req_path.read_text())
    if project.get('business_content_confirmed') is True and project.get('commercial_items') and project.get('qualification_commitments'):
        req['business_requirements_status']='verified'
        req['business_confirmation_source']=project.get('business_confirmation_source','项目明确确认的商业内容配置')
        write_json(req_path,req)
    status=json.loads((work/'recognition_status.json').read_text())
    from page_asset_bridge import validate_page_assets
    assets=validate_page_assets(recognition,status.get('documents',[])) if recognition else []
    write_json(work/'page_assets.json',{'assets':assets})
    requested=[]
    for doc in status.get('documents',[]):
        pages=[p['page'] for p in doc.get('pages',[]) if p.get('needs_review') or p.get('state')=='pending_recognition']
        if pages:requested.append({'source_file':doc['source_file'],'source_sha256':doc['source_sha256'],'pages':pages})
    write_json(work/'recognition_request.json',{'package_root':paths['package_root'],'purpose':'待外部识别或复核页面，不包含正文','documents':requested})
    report={'status':'prepared','prepared_at':datetime.now(timezone.utc).isoformat(),'inputs':data,'ceiling':ceiling,'bid_date':resolve_bid_date(work/'tender_text/example-tender.txt'),'recognition_input':str(recognition) if recognition else None,'generation_reads_v8':False}
    return report


def load_frozen_model(path: Path, fingerprint: str) -> dict:
    from bid_model import load_model
    return load_model(path, expected_fingerprint=fingerprint)


def materialize_model() -> dict:
    from bid_pipeline import freeze_model
    signature=input_signature()
    work=ROOT/'work'
    model=freeze_model(ROOT,work,load_paths(ROOT),load_project(ROOT),input_fingerprint=signature)
    if input_signature()!=signature:
        raise ValueError('冻结投标模型期间输入或代码变化，未发布模型')
    write_json(work/'bid_model.json',model)
    return model


def model_for_build(fingerprint: str) -> dict:
    path=ROOT/'work/bid_model.json'
    if not path.is_file():raise ValueError('缺少冻结投标模型，请先运行model或judge')
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    model=load_frozen_model(path,fingerprint)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=before:
        raise ValueError('读取投标模型期间文件变化，请重试')
    return {'path':path,'sha256':before,'model':model}


def judge() -> dict:
    from judge_deviations import generate
    project=load_project(ROOT)
    result=generate(ROOT/'work',source_fact_packs=project.get('source_fact_packs'),inventory_source_fact_packs=project.get('inventory_source_fact_packs'))
    materialize_model()
    return result


def readiness(*, model=None) -> dict:
    work=ROOT/'work';errors=[];frozen=None
    for relative in ('devices.json','requirements.json','ceiling_prices.csv','r9/brand_model_r9.json','deviation_judgements.json','recognition_status.json'):
        if not (work/relative).is_file():errors.append('缺少'+relative)
    status={}
    if (work/'recognition_status.json').is_file():status=json.loads((work/'recognition_status.json').read_text())
    recognition_ready=status.get('ready_for_generation') is True
    if not recognition_ready:errors.append('资料识别或复核尚未全部就绪')
    documents=status.get('documents',[])
    if not isinstance(documents,list) or not documents or any(not isinstance(d,dict) for d in documents) or not any(d.get('pages') for d in documents):
        errors.append('识别来源清单为空或没有可核验页面')
        documents=[]
    declared_count=(status.get('counts') or {}).get('documents')
    if declared_count is not None and declared_count!=len(documents):
        errors.append('识别来源清单与文档总数不一致')
    source_names=[d.get('source_file') for d in documents]
    if len(set(source_names))!=len(source_names):errors.append('识别来源清单包含重复文件')
    # 不能把过期或被外部修改的识别状态作为当前文件的就绪证明。
    paths=load_paths(ROOT);project=load_project(ROOT);package=Path(paths.get('package_root',ROOT/'data')).resolve()
    for document in documents:
        if not document.get('pages'):continue
        page_numbers=[p.get('page') for p in document['pages']]
        if len(set(page_numbers))!=len(page_numbers) or any(not isinstance(p,int) or isinstance(p,bool) or p<1 for p in page_numbers):
            errors.append('识别来源页码无效或重复：'+str(document.get('source_file')))
        if document.get('page_count') is not None and len(page_numbers)!=document['page_count']:
            errors.append('识别来源页面覆盖不完整：'+str(document.get('source_file')))
        source=(package/document.get('source_file','')).resolve()
        expected=document.get('source_sha256')
        if not source.is_relative_to(package) or not source.is_file() or not expected:
            errors.append('识别来源无效：'+str(document.get('source_file')));continue
        if hashlib.sha256(source.read_bytes()).hexdigest()!=expected:
            errors.append('识别来源已变化，需重新准备：'+str(document['source_file']))
        if any(p.get('needs_review') or p.get('state')=='pending_recognition' or p.get('verification_status') in ('unverified','needs_review','rejected') for p in document['pages']):
            errors.append('来源页仍待识别或复核：'+str(document['source_file']))
    req={}
    if (work/'requirements.json').is_file():
        req=json.loads((work/'requirements.json').read_text())
        if req.get('business_requirements_status') not in ('verified','approved','human_verified'):
            errors.append('商务要求和资格声明内容尚未确认')
    if (work/'deviation_judgements.json').is_file():
        js=json.loads((work/'deviation_judgements.json').read_text()).get('judgements',[])
        expected_rows=req.get('tech_params',[])
        ids=[j.get('id') for j in js];expected_ids=[r.get('id') for r in expected_rows]
        if not expected_rows or len(set(ids))!=len(ids) or set(ids)!=set(expected_ids) or len(js)!=len(expected_rows):
            errors.append('参数判定数量、唯一标识或覆盖范围不完整')
        expected_map={p.get('id'):p for p in expected_rows}
        for j in js:
            p=expected_map.get(j.get('id'))
            if not p:continue
            if j.get('verdict') not in ('响应','无偏离','正偏离','负偏离','待确认','无证据待确认'):
                errors.append('参数结论缺失或非法：'+str(j.get('id')))
            if j.get('req_text')!=p.get('text') or j.get('device_seq')!=p.get('device_seq'):
                errors.append('判定与当前招标参数不匹配：'+str(j.get('id')))
            if p.get('needs_review'):
                errors.append('招标参数原文仍待复核：'+str(j.get('id')))
        # Status, renderer and post-render assertions share one frozen result.
        try:
            from bid_model import validate_model, judgement_index
            if model is None:
                from bid_pipeline import read_model
                frozen=read_model(work,input_signature())
            else:
                validate_model(model)
                if model['provenance']['input_fingerprint']!=input_signature():
                    raise ValueError('投标模型输入指纹已过时，请重新model或judge')
                frozen=model
            js=list(judgement_index(frozen).values())
            project=frozen['project_snapshot']
        except (ValueError,FileNotFoundError) as exc:
            errors.append('冻结投标模型无效：'+str(exc))
        pending=[j['id'] for j in js if j.get('verdict') in ('待确认','无证据待确认')]
        if pending:errors.append(f'{len(pending)}条参数结论待确认')
        conflicts=[j['id'] for j in js if j.get('source_conflict') is True]
        if conflicts:errors.append(f'{len(conflicts)}条材料存在相反声明待项目复核')
    else:pending=[]
    pending_fields=[]
    if (work/'r9/brand_model_r9.json').is_file():
        if frozen is not None:
            from bid_model import brands_for_render
            brands=brands_for_render(frozen)
        else:brands=json.loads((work/'r9/brand_model_r9.json').read_text())
        if not isinstance(brands,dict) or any(not isinstance(v,dict) for v in brands.values()):
            errors.append('品牌型号清单格式不合法');brands={}
        expected_seqs={str(p['device_seq']) for p in req.get('tech_params',[]) if 'device_seq' in p}
        if not expected_seqs or set(brands)!=expected_seqs:
            errors.append('品牌型号清单的设备覆盖范围不完整')
        for seq, values in brands.items():
            for field in ('brand','model'):
                value=values.get(field)
                if not isinstance(value,str) or not value.strip() or any(s in str(value) for s in ('待确认','待填','未提供')):
                    pending_fields.append(f'{seq}.{field}')
        if pending_fields:errors.append(f'{len(pending_fields)}个品牌或型号字段待确认')
    selection=project.get('evidence_selection', 'work/evidence_selection.json')
    if isinstance(selection,str):
        selection_path=Path(selection);selection_path=selection_path if selection_path.is_absolute() else ROOT/selection_path
        selection=json.loads(selection_path.read_text()) if selection_path.is_file() else None
    if not isinstance(selection,dict) or not isinstance(selection.get('selections'),list) or any(not isinstance(r,dict) or r.get('status')!='confirmed' for r in selection.get('selections',[])):
        errors.append('附件彩页选择方案尚未确认')
    from entity_sections import entity_content_status
    prepared_date=project.get('bid_date')
    if (work/'preparation_report.json').is_file():
        prepared_date=json.loads((work/'preparation_report.json').read_text()).get('bid_date') or prepared_date
    entity=entity_content_status(project,prepared_date)
    if not entity['ready_for_generation']:
        errors.append(f"主体、业绩或签章资料尚有{entity['missing_count']}个字段待确认")
    assets_path=work/'page_assets.json'
    if assets_path.is_file():
        from page_asset_bridge import load_page_asset
        asset_data=json.loads(assets_path.read_text())
        for asset in asset_data.get('assets',[]):
            try:load_page_asset(work,Path(asset['source_path']),asset['page'])
            except (ValueError,FileNotFoundError) as exc:errors.append('外部页面图映射失效：'+str(exc))
    pending_terms=('资料识别或复核尚未全部就绪','来源页仍待识别或复核','商务要求和资格声明内容尚未确认','条参数结论待确认','条材料存在相反声明待项目复核','个品牌或型号字段待确认','附件彩页选择方案尚未确认','主体、业绩或签章资料尚有','招标参数原文仍待复核')
    blocking=[e for e in errors if not any(term in e for term in pending_terms)]
    return {'ready':not errors,'errors':errors,'blocking_errors':blocking,'pending_judgements':pending,'pending_fields':pending_fields,'recognition':status,'entity_content':entity}


def build(output: Path, *, draft: bool=False, docx_only: bool=False) -> dict:
    check_configuration()
    signature=input_signature()
    snapshot=model_for_build(signature)
    gate=readiness(model=snapshot['model'])
    if not gate['ready'] and not draft:
        raise ValueError('正式成品尚未就绪：'+'；'.join(gate['errors'])+'。草稿验证可显式使用--draft。')
    if gate.get('blocking_errors'):
        raise ValueError('输入完整性校验未通过，草稿也不能绕过：'+'；'.join(gate['blocking_errors']))
    # 即便草稿也不能忽略基础输入缺失。
    missing=[e for e in gate['errors'] if e.startswith('缺少')]
    if missing:raise ValueError('；'.join(missing))
    output=output.resolve()
    if output.exists():raise FileExistsError(f'输出目录已存在，保留已有结果：{output}')
    output.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='.generation-stage-',dir=output.parent))
    env,_=runtime_environment();env.update(BID_OUT_DIR=str(stage),BID_RECOGNITION_EXTERNAL='1',BID_PDF_IMAGE_PASSTHROUGH='0')
    shutil.copyfile(snapshot['path'],stage/'bid_model.json')
    if hashlib.sha256((stage/'bid_model.json').read_bytes()).hexdigest()!=snapshot['sha256']:
        shutil.rmtree(stage,ignore_errors=True)
        raise ValueError('复制投标模型期间文件变化，未启动生成')
    env.update(BID_MODEL_PATH=str(stage/'bid_model.json'),BID_INPUT_FINGERPRINT=signature)
    env['BID_DRAFT_ONLY']='1' if docx_only else '0'
    env['BID_DRAFT_MODE']='1' if draft else '0'
    try:
        result=subprocess.run([sys.executable,str(ROOT/'tools/build_bid_r10.py')],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        (stage/'build.log').write_text(result.stdout,encoding='utf-8')
        meta_path=stage/'build_meta.json'
        if result.returncode or not meta_path.is_file():
            raise RuntimeError(f'构建失败，退出{result.returncode}；未发布成品。'+result.stdout[-1200:])
        for required in ['bid_from_template.docx']+([] if docx_only else ['bid_from_template.pdf']):
            if not (stage/required).is_file() or not (stage/required).stat().st_size:
                raise RuntimeError('构建缺少产物：'+required)
        meta=json.loads(meta_path.read_text())
        frozen_path=stage/'bid_model.json'
        if not frozen_path.is_file() or hashlib.sha256(frozen_path.read_bytes()).hexdigest()!=snapshot['sha256']:
            raise RuntimeError('构建期间冻结投标模型被改写或缺失，未发布成品')
        if input_signature()!=signature or hashlib.sha256(snapshot['path'].read_bytes()).hexdigest()!=snapshot['sha256']:
            raise RuntimeError('构建期间输入、模板或生成代码发生变化，未发布混合版本成品；请重跑')
        if not draft:
            selection_path=stage/'evidence_selection.json'
            if not selection_path.is_file() or json.loads(selection_path.read_text()).get('status')!='confirmed':
                raise RuntimeError('附件选择尚未全部确认，未发布正式成品')
            verify_formal_quote(stage/'bid_from_template.docx')
        meta.update(status='draft_pending_recognition' if draft else 'generated_pending_acceptance',recognition_gate=gate,mode='docx_only' if docx_only else 'docx_pdf',generation_reads_v8=False,input_signature=signature)
        meta['bid_model_sha256'] = snapshot['sha256']
        meta['draft'] = draft
        meta['artifacts'] = {name: {'sha256':hashlib.sha256((stage/name).read_bytes()).hexdigest(),
                                  'bytes':(stage/name).stat().st_size}
                             for name in ('bid_from_template.docx','bid_from_template.pdf','bid_model.json') if (stage/name).is_file()}
        meta['docx']=str(output/'bid_from_template.docx')
        meta['pdf']=str(output/'bid_from_template.pdf') if not docx_only else None
        write_json(meta_path,meta)
        for report_path in stage.rglob('*.json'):
            if report_path.name=='bid_model.json':continue
            write_json(report_path,rebase_paths(json.loads(report_path.read_text()),stage,output))
        stage.rename(output)
        return meta
    except Exception as exc:
        try:
            log_dir=ROOT/'work/failed_runs';log_dir.mkdir(parents=True,exist_ok=True)
            failure=log_dir/(stage.name.lstrip('.')+'.json')
            write_json(failure,{'status':'failed','error':str(exc),'published':False})
            if (stage/'build.log').exists():shutil.copy2(stage/'build.log',failure.with_suffix('.log'))
            diagnostics=log_dir/(failure.stem+'_diagnostics')
            for name in ('date_check.json','toc_verify.json','verdict_join_audit.json','evidence_selection.json'):
                if (stage/name).is_file():
                    diagnostics.mkdir(exist_ok=True);shutil.copy2(stage/name,diagnostics/name)
        finally:
            shutil.rmtree(stage,ignore_errors=True)
        raise


def accept(output: Path) -> dict:
    """Independent post-build V8 acceptance; reference content never enters generation."""
    output=output.resolve();meta_path=output/'build_meta.json'
    if not meta_path.is_file():raise FileNotFoundError('缺少构建元数据：'+str(meta_path))
    meta=json.loads(meta_path.read_text())
    if meta.get('input_signature')!=input_signature():
        raise ValueError('构建与当前输入/代码版本不一致，请重建后验收')
    for name in ('bid_from_template.docx','bid_from_template.pdf','bid_model.json'):
        path=output/name;expected=meta.get('artifacts',{}).get(name,{})
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected.get('sha256'):
            raise ValueError('产物缺失、已变化或缺少构建SHA256：'+name)
    if meta.get('bid_model_sha256')!=meta['artifacts']['bid_model.json']['sha256']:
        raise ValueError('发布模型回执与产物SHA256不一致')
    published_model=load_frozen_model(output/'bid_model.json',meta['input_signature'])
    reference=load_paths(ROOT).get('v8')
    if not reference or not Path(reference).is_file():raise ValueError('请在paths配置V8阳性对照路径')
    from check_layout import run_checks
    layout=run_checks(None,str(output/'bid_from_template.docx'),str(output/'bid_from_template.pdf'))
    layout['source']={key:str(output/name) for key,name in (('docx','bid_from_template.docx'),('pdf','bid_from_template.pdf'))}
    layout['source'].update({key:meta['artifacts'][name]['sha256']
                            for key,name in (('docx_sha256','bid_from_template.docx'),('pdf_sha256','bid_from_template.pdf'))})
    write_json(output/'acceptance_layout.json',layout)
    from score_against_v8 import score
    evaluation=score(output/'bid_from_template.docx',Path(reference),work_dir=ROOT/'work',layout_report=layout)
    write_json(output/'v8_score.json',evaluation)
    gate=readiness(model=published_model)
    blockers=[row['message'] for row in evaluation.get('blockers_99',[])]
    if evaluation.get('blocked_99') and not blockers:blockers.append('V8复现评分硬门槛未满足')
    if meta.get('draft') is not False:blockers.append('核查草稿不能作为正式99分成品')
    if not gate['ready']:blockers.extend(gate['errors'])
    total=evaluation.get('score', evaluation.get('total_score',0))
    if not isinstance(total,(int,float)) or total<99:blockers.append('整本V8复现得分低于99')
    report={'status':'accepted_99' if not blockers else 'below_99','target_score':99,'score':total,
            'accepted':not blockers,'blockers':blockers,'input_signature':meta['input_signature'],
            'artifacts':meta['artifacts'],'evaluation':str(output/'v8_score.json'),
            'scope':'V8项目复现验收，不是招标评委评分'}
    write_json(output/'acceptance_99.json',report)
    return report


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--paths',type=Path,help='本机路径配置JSON')
    parser.add_argument('--project',type=Path,help='本机项目配置JSON')
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare',help='准备生成输入，接入另窗口识别结果，不运行OCR');p.add_argument('--recognition',type=Path)
    sub.add_parser('model',help='从当前证据、复核和配置冻结统一投标模型')
    sub.add_parser('judge',help='从当前证据生成判定底稿，不读V8')
    sub.add_parser('status',help='列出识别和参数待确认项')
    p=sub.add_parser('build',help='构建并事务发布成品或核查草稿');p.add_argument('--output',type=Path,required=True);p.add_argument('--draft',action='store_true');p.add_argument('--docx-only',action='store_true')
    p=sub.add_parser('run',help='准备、判定、构建');p.add_argument('--recognition',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--draft',action='store_true');p.add_argument('--docx-only',action='store_true')
    p=sub.add_parser('accept',help='对已构建整本执行独立V8比较和99分验收');p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.paths:os.environ['BID_PATHS_CONFIG']=str(args.paths.resolve())
    if args.project:os.environ['BID_PROJECT_CONFIG']=str(args.project.resolve())
    try:
        if args.command=='prepare':report=prepare(args.recognition)
        elif args.command=='judge':report=judge()
        elif args.command=='model':
            m=materialize_model();report={'status':'model_frozen','n_params':len(m['clauses'])}
        elif args.command=='status':report=readiness()
        elif args.command=='build':report=build(args.output,draft=args.draft,docx_only=args.docx_only)
        elif args.command=='accept':report=accept(args.output)
        else:
            prepare(args.recognition);judge();report=build(args.output,draft=args.draft,docx_only=args.docx_only)
        # 只打印摘要，逐页材料原文保留在本机文件中。
        print(json.dumps({k:report[k] for k in ('status','ready','errors','docx','pdf','n_params','n_star','verdict_counts','score','accepted','target_score') if k in report},ensure_ascii=False))
        return 1 if report.get('accepted') is False else 0
    except (ValueError,FileNotFoundError,FileExistsError,RuntimeError,subprocess.TimeoutExpired) as exc:
        print('生成侧错误：'+str(exc),file=sys.stderr);return 1


if __name__=='__main__':
    raise SystemExit(main())
