"""Read-only source/cache/DOCX/PDF evidence provenance validation.

This proves provenance and page references, not semantic equivalence to V8.
No generator import, OCR, external service, file execution or image mutation.
"""
from __future__ import annotations
from collections import defaultdict
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from docx import Document
from docx.oxml.ns import qn
from PIL import Image


def _sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def _digest(data):return hashlib.sha256(data).hexdigest()
def _norm(text):return re.sub(r"\s+","",text or "")
def _json(path):return json.loads(Path(path).read_text())


def _local_name(root,name):
    if not isinstance(name,str) or not name or Path(name).name!=name or re.search(r"[/\\:]",name):
        raise ValueError("缓存文件名必须是本地单个文件名")
    matches=[p.resolve() for p in root.rglob(name) if p.is_file()]
    if len(matches)!=1 or not matches[0].is_relative_to(root.resolve()):
        raise ValueError("缓存文件缺失、不唯一或跨根")
    return matches[0]


def _images_and_captions(doc):
    images=[];pending=[]
    for p in doc.element.body.findall(qn('w:p')):
        text=''.join(t.text or '' for t in p.iter(qn('w:t')))
        nodes=p.findall('.//'+qn('a:blip'))
        if nodes:
            if pending:raise ValueError("前图尚无图题，不能唯一关联")
            if len(nodes)!=1:raise ValueError("一个段落多图不能唯一关联图题")
            rid=nodes[0].get(qn('r:embed'));rel=doc.part.rels.get(rid)
            if rel is None or rel.is_external:raise ValueError("图片关系缺失或远程引用")
            blob=rel.target_part.blob
            with Image.open(io.BytesIO(blob)) as im:im.load();size=im.size
            images.append({'index':len(images),'asset_sha256':_digest(blob),'size':size,'caption':None})
            pending=[images[-1]]
        elif text.strip() and pending:
            if not re.match(r'^图\s*\d+',text):raise ValueError("图像之后没有直接可定位图题")
            pending[0]['caption']=text;pending=[]
    if pending:raise ValueError("末图缺少图题")
    all_refs=len(doc.element.body.findall('.//'+qn('a:blip')))
    if all_refs!=len(images) or any(n.tag.endswith('}imagedata') for n in doc.element.body.iter()):
        raise ValueError("存在表内/浮动/VML图，当前机器链不支持，不能静默跳过")
    if len({_norm(i['caption']) for i in images})!=len(images):raise ValueError("实际DOCX图题不唯一")
    return images


def _save_bytes(image,fmt,**kwargs):
    out=io.BytesIO();image.save(out,fmt,**kwargs);return out.getvalue()


@contextmanager
def _independent_native_pdf(source):
    """Convert a read-only original copy with local LO in an isolated profile.

    The source DOCX is data, never imported/executed. Neither the generator's
    native-PDF cache nor an adjacent same-name PDF is consulted.
    """
    from run_generation import runtime_environment
    env,soffice=runtime_environment()
    if not soffice.is_file():
        raise RuntimeError('原生证据独立转换缺少本地 LibreOffice')
    fontconfig=Path(env.get('FONTCONFIG_FILE') or Path(__file__).resolve().parents[1]/'config/fonts.local.conf')
    with tempfile.TemporaryDirectory(prefix='evidence-native-') as directory:
        temporary=Path(directory);incoming=temporary/'input';out=temporary/'pdf';incoming.mkdir();out.mkdir()
        source_copy=incoming/Path(source).name;shutil.copyfile(source,source_copy)
        if fontconfig.is_file():
            fonts=ET.parse(fontconfig);fontroot=fonts.getroot()
            for node in list(fontroot.findall('cachedir')):fontroot.remove(node)
            ET.SubElement(fontroot,'cachedir').text=str(temporary/'fontcache')
            isolated_config=temporary/'fonts.conf';fonts.write(isolated_config,encoding='utf-8',xml_declaration=True)
            env['FONTCONFIG_FILE']=str(isolated_config)
        result=subprocess.run([str(soffice),'-env:UserInstallation='+str((temporary/'profile').as_uri()),'--headless','--nologo','--nodefault','--nofirststartwizard','--nolockcheck','--convert-to','pdf','--outdir',str(out),str(source_copy)],env=env,cwd=temporary,capture_output=True,text=True,timeout=120)
        converted=out/(source_copy.stem+'.pdf')
        if result.returncode or not converted.is_file() or converted.stat().st_size<100:
            raise RuntimeError('LibreOffice独立原件转换失败：'+(result.stderr or result.stdout)[-500:])
        yield converted


def _reproduce_cache(source,page,raw,record,work_dir):
    """Independently derive raw cache bytes from the real original/verified asset."""
    if record.get('applied'):
        raise NotImplementedError("旧自动纠偏缓存缺少可独立复现的变换证明")
    if record.get('asset_kind') == 'source_illustration':
        from source_illustrations import reproduce_illustration_cache
        return reproduce_illustration_cache(source, page, record)
    if source.suffix.lower()=='.docx':
        if record.get('page_asset_applied'):
            raise NotImplementedError('原生DOCX的外部修正页需要额外转换页基准绑定')
        with _independent_native_pdf(source) as converted:
            return _reproduce_cache(converted,page,raw,record,work_dir)
    asset=None
    if record.get('page_asset_applied'):
        if work_dir is None:raise ValueError("修正页缺少可核验交接目录")
        from page_asset_bridge import load_page_asset
        asset=load_page_asset(work_dir,source,page)
        if asset is None or _sha(asset)!=record.get('asset_sha256'):raise ValueError("修正页交接缺失或SHA不符")
    if source.suffix.lower()=='.pdf':
        import pymupdf
        pdf=pymupdf.open(source)
        try:
            if page>pdf.page_count:raise ValueError("源PDF页码越界")
            match=re.search(r'_d(\d+)_p(\d+)\.jpg$',raw.name)
            if not match or int(match.group(2))!=page:raise ValueError("原始缓存物理页码不匹配")
            dpi=int(match.group(1))
            if dpi<36 or dpi>600:raise ValueError("缓存渲染DPI不合法")
            if asset:
                with Image.open(asset) as im:image=im.convert('RGB')
            else:
                pix=pdf[page-1].get_pixmap(matrix=pymupdf.Matrix(dpi/72,dpi/72),alpha=False)
                image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
            return _save_bytes(image,'JPEG',quality=82,optimize=True),pdf.page_count
        finally:pdf.close()
    if page!=1:raise ValueError("原图只能引用第1页")
    with Image.open(asset or source) as im:
        im.load();image=im.convert('RGB')
    if raw.suffix.lower() in ('.jpg','.jpeg'):return _save_bytes(image,'JPEG',quality=80),1
    fmt=Image.registered_extensions().get(raw.suffix.lower())
    if not fmt:raise ValueError("不支持的原图缓存格式")
    return _save_bytes(image,fmt),1


def _reproduce_embed(raw,fit,embedding,actual_embed=None):
    with Image.open(raw) as im:im.load();image=im.convert('RGB')
    dpi=embedding.get('dpi');quality=embedding.get('jpeg_q')
    if not isinstance(dpi,int) or not isinstance(quality,int) or quality<1 or quality>100:raise ValueError("缺少有效嵌图编码配置")
    width=fit.get('final_w_cm')
    if not isinstance(width,(int,float)) or width<=0:raise ValueError("缺少实际嵌图宽度")
    tw=round(width/2.54*dpi) if dpi>0 else min(image.width,int(width/2.54*300)-2)
    if tw<1:raise ValueError("嵌图尺寸非法")
    if actual_embed is not None:
        # Legacy cache keys omitted display width. A smaller historical cache
        # remains provably derived if the *whole* independently reproduced JPEG
        # is identical at its actual dimensions. This proves provenance only;
        # effective DPI/legibility remains a separate layout requirement.
        with Image.open(actual_embed) as encoded:
            observed=encoded.size
        if observed[0]>min(tw,image.width) or observed[1]!=round(image.height*observed[0]/image.width):
            raise ValueError('实际嵌图尺寸超界或非等比，无法独立复现')
        tw=observed[0]
    if image.width>tw:image=image.resize((tw,round(image.height*tw/image.width)),Image.LANCZOS)
    return _save_bytes(image,'JPEG',quality=quality,optimize=True)


def _ranges(text):
    text=_norm(text)
    m=re.fullmatch(r'(?:第)?(\d+)(?:[—–−-](\d+))?(?:页)?',text)
    if not m:raise ValueError("证明页码不是可核验的单页或连续范围")
    lo=int(m.group(1));hi=int(m.group(2) or lo)
    if lo<1 or hi<lo:raise ValueError("证明页码范围非法")
    return list(range(lo,hi+1))


def _device_proofs(doc):
    quote={};index={}
    for table in doc.element.body.findall(qn('w:tbl')):
        rows=[];previous={}
        for tr in table.findall(qn('w:tr')):
            row=[];col=0
            for tc in tr.findall(qn('w:tc')):
                text=''.join(t.text or '' for t in tc.iter(qn('w:t')))
                props=tc.find(qn('w:tcPr'));span=props.find(qn('w:gridSpan')) if props is not None else None;merge=props.find(qn('w:vMerge')) if props is not None else None
                width=int(span.get(qn('w:val'))) if span is not None else 1
                if merge is not None and merge.get(qn('w:val'),'continue')=='continue':
                    if col not in previous:raise ValueError('孤立合并单元格')
                    text=previous[col]
                row.extend([text]*width)
                for n in range(width):previous[col+n]=text
                col+=width
            rows.append(row)
        if not rows:continue
        header=[_norm(c) for c in rows[0]]
        if len(header)==12 and '证明材料' in header[11] and '偏离' in header[6]:
            for cells in rows[1:]:
                if not re.fullmatch(r'\d+',_norm(cells[0])):continue
                seq=int(_norm(cells[0]));value=_ranges(cells[11])
                if seq in quote and quote[seq]!=value:raise ValueError("同一设备报价表证明范围冲突")
                quote[seq]=value
        elif len(header)==4 and '证明材料' in header[3]:
            for row in rows[1:]:
                if not re.fullmatch(r'\d+',_norm(row[0])):raise ValueError("设备证明索引序号非法")
                seq=int(_norm(row[0]))
                if seq in index:raise ValueError("设备证明索引重复")
                index[seq]=_ranges(row[3])
    return quote,index


def validate_evidence_chain(candidate_docx, *, pdf_path=None, artifact_dir=None,
                            inventory=None, cache_dir=None, work_dir=None):
    """Return per-image trace and per-device proof outcomes, with all failures.

    Inputs are data only. Source identity uses the build's inventory snapshot,
    never the latest unrelated prepare. Legacy builds lacking artifact hashes
    can establish source→DOCX trace but retain PDF proof as pending.
    """
    candidate=Path(candidate_docx).resolve();artifact=Path(artifact_dir or candidate.parent).resolve()
    pdf_path=Path(pdf_path or candidate.with_suffix('.pdf')).resolve()
    work=Path(work_dir).resolve() if work_dir else None
    cache=Path(cache_dir).resolve() if cache_dir else work/'att_cache_r10' if work else None
    meta=_json(artifact/'build_meta.json');caps=_json(artifact/'caption_audit.json');fits=_json(artifact/'picture_fit.json')
    inventory=inventory if inventory is not None else meta.get('recognition_gate',{}).get('recognition',{}).get('documents',[])
    if not inventory or cache is None or not cache.is_dir():raise ValueError("缺少构建库存快照或真实缓存目录")
    before={'docx_sha256':_sha(candidate),'pdf_sha256':_sha(pdf_path)}
    artifact_binding=all(meta.get('artifacts',{}).get(name,{}).get('sha256')==before[key] for name,key in ((candidate.name,'docx_sha256'),(pdf_path.name,'pdf_sha256')))
    doc=Document(candidate);images=_images_and_captions(doc)
    if len(caps.get('rows',[]))!=len(images) or len(fits)!=len(images):raise ValueError("实际DOCX、图题日志、嵌图日志数量不能对应")
    from pdf_safe import open_pdf
    pdf=open_pdf(pdf_path)
    texts=[_norm(p.get_text('text')) for p in pdf]
    pdf_images=pdf._images
    if len(pdf_images)!=len(images):
        pdf.close();raise ValueError("PDF实际图片引用与DOCX数量不等，不能按顺序放行")
    by_name=defaultdict(list)
    for source in inventory:
        if source.get('path'):by_name[Path(source['path']).name].append(source)
    rows=[];observed_sources={};all_inputs={};device_pages=defaultdict(set)
    try:
        for i,(image,cap,fit,pdf_image) in enumerate(zip(images,caps['rows'],fits,pdf_images)):
            row={'image_index':i,'asset_sha256':image['asset_sha256'],'caption':image['caption'],'status':'invalid','errors':[]}
            try:
                if _norm(cap.get('caption'))!=_norm(image['caption']) or _norm(fit.get('caption'))!=_norm(image['caption']):raise ValueError("日志图题与实际DOCX发生身份错配")
                hits=[p+1 for p,text in enumerate(texts) if _norm(image['caption']) in text]
                if len(hits)!=1 or hits[0]!=pdf_image['page']:raise ValueError("最终PDF图题不唯一、缺失或与图片跨页")
                if (pdf_image['wpx'],pdf_image['hpx'])!=image['size']:raise ValueError("PDF实际图片内在尺寸与DOCX不对应")
                raw=_local_name(cache,fit.get('img'));embed=_local_name(cache,fit.get('embed_img'))
                record=_json(raw.with_suffix('.deskew.json'));page=cap.get('src_page')
                native_conversion=Path(str(cap.get('src',''))).suffix.lower()=='.docx' and Path(str(record.get('src',''))).name==Path(str(cap.get('src',''))).with_suffix('.pdf').name
                if not isinstance(page,int) or isinstance(page,bool) or page<1 or record.get('src_page')!=page or (record.get('src')!=cap.get('src') and not native_conversion):raise ValueError("源物理页与缓存侧记录不一致")
                candidates=by_name[cap.get('src')]
                match=re.fullmatch(r'6\.1\.(\d+)',str(cap.get('section','')))
                seq=int(match.group(1)) if match else None
                if seq is not None:candidates=[s for s in candidates if s.get('seq')==seq and s.get('role')=='device_attachment']
                else:candidates=[s for s in candidates if s.get('role')=='bidder_attachment']
                if len(candidates)!=1:raise ValueError("来源库存文件缺失或名称/设备归属不唯一")
                source=candidates[0];path=Path(source['path']).resolve()
                if not path.is_file() or not re.fullmatch('[0-9a-f]{64}',str(source.get('source_sha256',''))) or _sha(path)!=source['source_sha256']:raise ValueError("实际原件SHA与构建库存不匹配")
                row.update(source_file=source.get('source_file'),source_path=str(path),source_sha256=source['source_sha256'],source_page=page)
                if record.get('asset_kind') == 'source_illustration':
                    row.update(asset_kind='source_illustration', source_region=record.get('source_region'))
                expected,count=_reproduce_cache(path,page,raw,record,work)
                native_basis=path.suffix.lower()=='.docx'
                if source.get('page_count')!=count and not (native_basis and source.get('page_count') is None):raise ValueError("库存页数与实际原件不一致")
                if _digest(expected)!=_sha(raw):raise ValueError("真实原件页面不能独立复现该原始缓存，不能仅信任日志")
                if _digest(_reproduce_embed(raw,fit,meta.get('embed',{}),embed))!=_sha(embed):raise ValueError("嵌图缓存不能由实际原始缓存及编码配置复现")
                if _sha(embed)!=image['asset_sha256']:raise ValueError("DOCX实际嵌图已被替换或不对应嵌图缓存SHA")
                row.update(status='verified',source_file=source.get('source_file'),source_path=str(path),source_sha256=source['source_sha256'],source_page=page,source_page_count=count,inventory_page_count=source.get('page_count'),page_basis='independent_native_docx_pdf_conversion' if native_basis else 'original_pdf_physical_page' if path.suffix.lower()=='.pdf' else 'original_image_page',raw_cache=str(raw),raw_cache_sha256=_sha(raw),embed_cache=str(embed),embed_cache_sha256=_sha(embed),pdf_page=hits[0],device=seq)
                observed_sources[str(path)]=source['source_sha256']
                all_inputs.update({str(raw):_sha(raw),str(embed):_sha(embed)})
                if seq is not None:device_pages[seq].add(hits[0])
            except NotImplementedError as exc:row.update(status='pending',errors=[str(exc)])
            except Exception as exc:row['errors'].append(f'{type(exc).__name__}: {exc}')
            rows.append(row)
        quote,index=_device_proofs(doc);proofs=[]
        for device in sorted(set(quote)|set(index)|set(device_pages)):
            pages=sorted(device_pages.get(device,set()));expected=list(range(min(pages),max(pages)+1)) if pages else []
            reasons=[]
            if not expected or quote.get(device)!=expected or index.get(device)!=expected:reasons.append('报价表/证明索引范围未精确指向该设备全部实际图题图片页')
            relevant=[r for r in rows if re.fullmatch(r'图\s*\d+\s+6\.1\.'+str(device)+r'-.+',r['caption'] or '')]
            if not relevant or any(r['status']!='verified' for r in relevant):reasons.append('设备存在未闭合来源图像')
            if not artifact_binding:reasons.append('旧产物缺少绑定当前DOCX/PDF的构建SHA，不能证明最终PDF对应本次DOCX')
            proofs.append({'device':device,'status':'verified' if not reasons else 'pending','actual_pdf_pages':pages,'quote_pages':quote.get(device),'index_pages':index.get(device),'errors':reasons})
        if before!={'docx_sha256':_sha(candidate),'pdf_sha256':_sha(pdf_path)} or any(_sha(p)!=h for p,h in {**observed_sources,**all_inputs}.items()):raise ValueError("验收期间原件、缓存或产物发生变化")
        return {'schema_version':'1.0','source':{'docx':str(candidate),'pdf':str(pdf_path),**before},'artifact_binding_verified':artifact_binding,'image_count':len(images),'verified_images':sum(r['status']=='verified' for r in rows),'images':rows,'devices':proofs,'trace_complete':bool(rows) and all(r['status']=='verified' for r in rows),'proof_complete':bool(proofs) and all(p['status']=='verified' for p in proofs),'limitations':['此链只证明来源、嵌图及页码关联，不证明与V8附件内容语义等价。','最终PDF图片会被LO有损重编码；内容身份采用构建产物SHA、图片次序/内在尺寸及唯一实际图题页闭合，不用模糊缩略图相似度。']}
    finally:pdf.close()
