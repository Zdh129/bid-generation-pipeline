#!/usr/bin/env python3
"""Fully synthetic prepare→judge→freeze→DOCX demo in an isolated code copy.

Run from a release checkout: python examples/full_pipeline_demo.py --output demo-out
All names, dates, identifiers, prices and evidence are invented. Always builds
an explicitly marked draft. It does not run OCR, call an API, or change the
checkout's config/work/output. Dependencies must already be installed.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.dont_write_bytecode=True

NOTICE='完全合成资料，仅用于软件流水线演示，不用于真实投标。'
BID_DATE='2030-01-15'


def save(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def default_repo():
    for parent in Path(__file__).resolve().parents:
        if (parent/'tools/run_generation.py').is_file():return parent
    raise ValueError('请将脚本放在发布包 examples/ 下，或显式指定 --repo 仓库目录')


def make_pdf(path, lines):
    import pymupdf
    path.parent.mkdir(parents=True,exist_ok=True)
    with pymupdf.open() as pdf:
        page=pdf.new_page(width=595,height=842)
        for i,text in enumerate(lines):
            page.insert_text((45,55+i*24),text,fontname='china-s',fontsize=12)
        pdf.save(path)


def make_template(path):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm,Pt,RGBColor
    from docx.oxml.ns import qn
    doc=Document();section=doc.sections[0];section.page_width=Mm(210);section.page_height=Mm(297);section.footer_distance=Mm(9)
    doc.styles['Title'].font.color.rgb=RGBColor(0,0,0)
    for border in doc.styles['Title'].element.xpath('./w:pPr/w:pBdr/w:bottom'):border.set(qn('w:val'),'nil')
    style=doc.styles['Normal'];style.font.name='Times New Roman';style.font.size=Pt(12)
    style.element.rPr.rFonts.set(qn('w:eastAsia'),'宋体')
    for text in ['投标文件','项目名称：合成演练设备采购','项目编号：SYNTHETIC-DEMO-001',
                 '包号：1','投标人：合成演练有限公司','投标日期：2030年1月15日',NOTICE]:
        p=doc.add_paragraph(text,style='Title' if text=='投标文件' else None)
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    doc.add_heading('模板正文占位（由生成器替换）',level=1)
    path.parent.mkdir(parents=True,exist_ok=True);doc.save(path)


def project_config():
    # Deliberately non-real identifiers: never publish an actual ID/bank number.
    profile={k:'不适用（合成演练）' for k in ['postal_code','fax','website','qualification_level','remarks']}
    profile.update(registered_address='合成城市虚构路1号',contact_name='合成人甲',contact_phone='DEMO-01',
        organization_type='完全虚构的演示主体',established_date='2029-01-01',employee_count=0,
        business_license_number='DEMO-REG',registered_capital='合成演练值100',
        bank_name='合成演练银行（虚构）',bank_account='DEMO-000',business_scope=NOTICE,
        representative_mode='legal',legal_representative={'name':'合成人甲','technical_title':'合成字段','phone':'DEMO-01',
            'gender':'合成字段','position':'演示负责人','id_number':'DEMO-ID'},
        technical_lead={'name':'合成人乙','technical_title':'合成字段','phone':'DEMO-01'},
        staff_counts={k:0 for k in ['project_managers','senior_titles','intermediate_titles','junior_titles','technicians']})
    return {'project_name':'合成演练设备采购','project_code':'SYNTHETIC-DEMO-001','package_no':'1',
        'bidder_name':'合成演练有限公司','addressee':'合成需求方（虚构）','agent_name':'合成代理机构（虚构）',
        'package_ceiling':10000.0,'delivery':'合成约定30日内','warranty':'合成约定1年','bid_date':BID_DATE,
        'business_content_confirmed':True,'business_confirmation_source':'本脚本自主构造的合成测试输入，非真实招标确认',
        'business_evidence_verification_status':'synthetic_fixture_only',
        'commercial_items':[['演示范围',NOTICE,'无偏离'],['交货期','合成约定30日内','无偏离'],['质保期','合成约定1年','无偏离']],
        'qualification_commitments':[NOTICE], 'warranty_commitment_paragraphs':[NOTICE,'演示质保字段：{warranty}。'],
        'entity_profile':profile,
        'performances':[{'project_name':'合成历史项目（未实际发生）','invoice_number':'DEMO-NOT-AN-INVOICE',
            'invoice_amount':1000,'invoice_total':1000,'contract_amount':1000,'contract_date':'2029-01-01','client_name':'合成客户（虚构）'}],
        'evidence_selection':{'selections':[]},'deviation_policy':{'positive_as_no_deviation':True,'source':'合成演示表达规则'},
        'plans':{k:[{'title':'合成演练说明','body':[NOTICE,'本节仅验证配置到文档的映射，不构成真实履约方案。']}] for k in ['implementation','service','training']}}


def fixtures(runner, reference=None):
    import pymupdf
    package=runner/'data/synthetic-package';tender=package/'tender';templates=package/'templates';attachments=package/'attachments'
    supplier=attachments/'设备信息/包1-01 合成恒温试验仪/技术参数确认函.pdf'
    main=tender/'合成招标文件.pdf';annex=tender/'附件3_合成参数.pdf'
    make_pdf(main,['合成演练设备采购招标文件',NOTICE,'项目编号：SYNTHETIC-DEMO-001','投标文件递交的截止时间',
                   '包1：2030年1月15日9时00分','交付期为合成约定30日内，质保期为合成约定1年。'])
    make_pdf(annex,['合成采购技术参数（非真实招标要求）',NOTICE,'（一）合成恒温试验仪','技术参数：',
                    '1、用途：用于合成资料演示。','2、控温范围：20-80℃。','★3、容积：≥100L。'])
    make_pdf(supplier,['完全合成的技术参数确认函',NOTICE,'设备名称：合成恒温试验仪','品牌：合成仪器品牌','投标型号：SYN-100',
                       '1、用途：用于合成资料演示。','2、控温范围：20-80℃。','3、容积：100L。'])
    make_template(templates/'合成投标模板.docx')
    ceiling=tender/'合成限价.csv';ceiling.write_text('合成限价表\n序号,名称,参数,单位,数量,单价,合价\n1,合成恒温试验仪,合成字段,台,1,10000,10000\n',encoding='utf-8')
    paths={key:str(path)for key,path in {'package_root':package,'tender_dir':tender,'template_dir':templates,
        'attachments_dir':attachments,'draft_dir':package/'draft','tender_file':main,'annex3_pdf':annex,'ceiling_csv':ceiling,
        'v8':reference or package/'optional-reference-not-provided.docx'}.items()}
    save(runner/'config/paths.json',paths);save(runner/'config/project.json',project_config())
    documents=[]
    for path in [main,annex,supplier]:
        with pymupdf.open(path)as pdf:
            # This is authored synthetic text, not an OCR result or a claim of human review.
            pages=[{'page':i+1,'text':p.get_text('text'),'verification_status':'auto_passed','needs_review':False,'confidence':1.0}for i,p in enumerate(pdf)]
        documents.append({'source_file':path.relative_to(package).as_posix(),'source_sha256':digest(path),'pages':pages})
    recognition=runner/'data/synthetic_recognition.json';save(recognition,{'documents':documents,
        'synthetic_authored_fixture_only':True,'human_review_claimed':False,'OCR_or_API_called':False})
    return recognition,paths


def private_environment(output, soffice=None, poppler_bin=None):
    # Do not mutate os.environ or reuse inherited real-project BID_* settings.
    env={k:v for k,v in os.environ.items()if not k.startswith('BID_')and k not in {'PYTHONPATH','FONTCONFIG_FILE','LO_EXPORT_IN','LO_EXPORT_OUT'}}
    for name in ['tmp','cache']:(output/name).mkdir(exist_ok=True)
    env.update(TMPDIR=str(output/'tmp'),TMP=str(output/'tmp'),TEMP=str(output/'tmp'),XDG_CACHE_HOME=str(output/'cache'),
               PYTHONDONTWRITEBYTECODE='1',PYTHONPYCACHEPREFIX=str(output/'cache/pycache'))
    if poppler_bin:
        env['PATH']=str(poppler_bin)+os.pathsep+env.get('PATH','')
    if soffice:
        env['PATH']=str(soffice.parent)+os.pathsep+env.get('PATH','')
        env['BID_SOFFICE']=str(soffice)
    return env


def local_font_config(runner, output):
    """Discover existing OS fonts; write config/cache only inside this demo."""
    from xml.etree.ElementTree import Element,SubElement,tostring
    config=Element('fontconfig');SubElement(config,'include',ignore_missing='yes').text='/etc/fonts/fonts.conf'
    for path in [Path('/System/Library/Fonts'),Path('/System/Library/Fonts/Supplemental'),Path('/Library/Fonts'),
                 Path('/usr/share/fonts'),Path('/usr/local/share/fonts'),Path.home()/'.local/share/fonts',Path.home()/'.fonts']:
        if path.is_dir():SubElement(config,'dir').text=str(path)
    cache=output/'cache/fontconfig';cache.mkdir(parents=True,exist_ok=True);SubElement(config,'cachedir').text=str(cache)
    for family,preferred in [('宋体',['Songti SC','Noto Serif CJK SC','SimSun']),('SimSun',['Songti SC','Noto Serif CJK SC']),
                             ('黑体',['Heiti SC','Noto Sans CJK SC']),('SimHei',['Heiti SC','Noto Sans CJK SC']),
                             *([('Noto Sans CJK SC',['Heiti SC']),('Noto Serif CJK SC',['Songti SC'])]if sys.platform=='darwin'else [])]:
        alias=SubElement(config,'alias');SubElement(alias,'family').text=family;prefer=SubElement(alias,'prefer')
        for name in preferred:SubElement(prefer,'family').text=name
    path=runner/'config/fonts.local.conf';path.write_bytes(b'<?xml version="1.0"?>\n'+tostring(config,encoding='utf-8'))
    return path


def cli(runner, env, log_dir, label, args, allow_failure=False):
    command=[sys.executable,str(runner/'tools/run_generation.py'),*map(str,args)]
    result=subprocess.run(command,cwd=runner,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (log_dir/(label+'.log')).write_text(result.stdout,encoding='utf-8')
    summaries=[]
    for line in result.stdout.splitlines():
        try:obj=json.loads(line)
        except ValueError:continue
        if isinstance(obj,dict):summaries.append(obj)
    if result.returncode and not allow_failure:
        raise RuntimeError(f'{label}失败（退出{result.returncode}），见{log_dir/(label+".log")}\n'+result.stdout[-1600:])
    print(f'{label}: exit={result.returncode}',flush=True)
    return {'command':['python','tools/run_generation.py',*map(str,args)],'exit_code':result.returncode,
            'summary':summaries[-1]if summaries else None,'log':str(log_dir/(label+'.log'))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,help='含tools/schema/standards的发布目录；默认取脚本所在仓库')
    parser.add_argument('--output',type=Path,default=Path('full_pipeline_demo_out'),help='新的演示输出目录；不会覆盖已有目录')
    parser.add_argument('--with-pdf','--pdf',dest='with_pdf',action='store_true',help='通过真实构建器导出PDF；需要soffice和Poppler')
    parser.add_argument('--soffice',type=Path,help='可选的soffice可执行文件；仅加入子进程PATH')
    parser.add_argument('--poppler-bin',type=Path,help='可选的Poppler命令目录；仅加入子进程PATH')
    parser.add_argument('--accept-reference',type=Path,help='可选独立参照，仅PDF生成后调用accept；草稿预期不能通过99分验收')
    args=parser.parse_args()
    if sys.version_info<(3,12):raise RuntimeError('本发布锁定依赖需要Python3.12或更高版本')
    repo=(args.repo or default_repo()).resolve();output=args.output.resolve()
    for mod in ['docx','pymupdf','numpy','PIL','jsonschema']:
        try:importlib.import_module(mod)
        except ImportError as e:raise RuntimeError('缺少依赖 '+mod+'；请先在虚拟环境安装发布包 requirements.txt')from e
    if args.accept_reference and not args.with_pdf:raise ValueError('--accept-reference必须与--with-pdf同时使用')
    reference=args.accept_reference.resolve()if args.accept_reference else None
    if reference and not reference.is_file():raise FileNotFoundError(reference)
    if any(output.is_relative_to(repo/name)for name in ['tools','schema','standards','config','work','output','tests','.git']):
        raise ValueError('请把演示输出放在原仓库tools/config/work/output等受保护目录之外')
    if output.exists():raise FileExistsError('保留已有目录，请另选--output：'+str(output))
    if not(repo/'tools/run_generation.py').is_file():raise ValueError('--repo不是完整发布目录')
    output.mkdir(parents=True);runner=output/'isolated_runner';logs=output/'logs';logs.mkdir()
    for sub in ['tools','schema','standards']:
        shutil.copytree(repo/sub,runner/sub,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    recognition,paths=fixtures(runner,reference)
    env=private_environment(output,args.soffice.resolve()if args.soffice else None,args.poppler_bin.resolve()if args.poppler_bin else None)
    if args.with_pdf:
        missing=[name for name in ['pdftotext','pdfinfo']if not shutil.which(name,path=env.get('PATH',''))]
        if missing:raise RuntimeError('PDF模式缺少Poppler命令 '+', '.join(missing)+'；请安装并加入PATH，或指定--poppler-bin')
    font_config=local_font_config(runner,output)
    env['FONTCONFIG_FILE']=str(font_config)
    steps=[cli(runner,env,logs,'01_prepare',['prepare','--recognition',recognition]),
           cli(runner,env,logs,'02_judge_and_freeze',['judge']),cli(runner,env,logs,'03_explicit_freeze',['model'])]
    build_args=['build','--output',runner/'output/book','--draft']
    if not args.with_pdf:build_args.append('--docx-only')
    steps.append(cli(runner,env,logs,'04_build',build_args));steps.append(cli(runner,env,logs,'05_readiness',['status']))
    if reference:
        comparison=cli(runner,env,logs,'06_optional_independent_accept',['accept','--output',runner/'output/book'],allow_failure=True)
        if not isinstance(comparison['summary'],dict)or 'accepted'not in comparison['summary']:
            raise RuntimeError('独立比较未能完成；见06_optional_independent_accept.log')
        steps.append(comparison)
    model=json.loads((runner/'work/bid_model.json').read_text());effective=[c['effective']for c in model['clauses']]
    if len(effective)!=3 or any(j['verdict']!='无偏离'for j in effective):
        raise RuntimeError('合成三条参数的实际结论不符合预期，请检查判定日志')
    if not all(j.get('evidence')and j.get('offered_text')for j in effective):
        raise RuntimeError('实际冻结响应缺少正文或原件证据')
    if not all(j.get('machine_positive_authorization')for j in effective):
        raise RuntimeError('实际冻结响应缺少本地机器正向授权')
    if not steps[-1 if not reference else -2]['summary'].get('ready'):raise RuntimeError('合成数据就绪检查未通过，见readiness日志')
    book=runner/'output/book';manifest={'notice':NOTICE,'scope':'synthetic_integration_demo_not_a_formal_bid_or_evaluation_score',
        'all_generation_materials_synthetic':True,'user_reference_only_for_optional_accept':str(reference)if reference else None,'OCR_or_API_called':False,'always_builds_draft':True,'original_repo_config_work_output_modified':False,
        'python':sys.version.split()[0],'steps':steps,'devices':1,'technical_parameters':3,'verdict_counts':dict(Counter(j['verdict']for j in effective)),
        'docx':str(book/'bid_from_template.docx'),'pdf':str(book/'bid_from_template.pdf')if args.with_pdf else None,
        'input_signature':model['provenance']['input_fingerprint'],
        'artifacts':{p.name:{'bytes':p.stat().st_size,'sha256':digest(p)}for p in[book/'bid_from_template.docx',book/'bid_model.json',*([book/'bid_from_template.pdf']if args.with_pdf else [])]}}
    save(output/'demo_report.json',manifest)
    print(json.dumps({'status':'synthetic_demo_completed','notice':NOTICE,'report':str(output/'demo_report.json'),'docx':manifest['docx'],'pdf':manifest['pdf']},ensure_ascii=False))


if __name__=='__main__':
    try:main()
    except(Exception)as exc:
        print('演示错误：'+str(exc),file=sys.stderr);raise SystemExit(1)
