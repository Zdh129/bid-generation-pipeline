"""Model-bound native configuration rows with dimensionless item counts.

The current checkpoint accepts one explicit native 3-column table in a two-page
confirmation. Count header/cells and model are recomputed from original PDF
bytes; provider JSON, OCR strings and caller column-role flags cannot sign it.
"""
from __future__ import annotations
from copy import deepcopy
import json
from pathlib import Path
import re
import unicodedata

from source_claims import (_page_receipt,_IDENTITY,_digest,_BLOCK,_ROLE)

_TOKEN=object()
_KEY='_verified_source_table_configuration_receipt'
_RAW='_table_configuration_original_page_text'
_PROTOCOL='source_table_configuration_v1'
_DOC_ID=tuple(k for k in _IDENTITY if k!='page')
_ROLES=('source_column','offered_column','_verified_offered_column_receipt')
_COUNT=re.compile(r'[1-9][0-9]*')
_UNSAFE=re.compile(r'配置要求|技术要求|招标清单|采购清单|要求栏|典型(?:数据|值|参数|配置)|仅供参考|'
    r'(?:样品条件|测试条件|测量条件|适用条件)\s*[:：]')
_N=r'\d+(?:\.\d+)?'
_HALOGEN_AUTHORITY={
    'rule_id':'official_manufacturer_tungsten_halogen_subcategory_v1',
    'direction':'tungsten_halogen_lamp is_a halogen_lamp',
    'official_sources':[
      'https://www.osram.com.cn/pia/applications/industry/medical/index.jsp',
      'https://wwwcn.osram.com/appsj/pdc/pdf.do?cid=GPS01_265590&lid=ZH&mpid=&vid=MP_APAC_CN_eCat',
      'https://www.ledvance.com/00_Free_To_Use/asset-13115058_MSDS_Halogen_English.pdf'],
    'scope':'lamp category only; no voltage/power/model/lifetime/supply inference',
    'source_specific_name_permanently_retained':True}


class LocalSourceTableConfigurationReceipt(str):
    __slots__=()
    def __new__(cls,value,token=None):
        if token is not _TOKEN:raise TypeError('Local native-table verification required')
        return str.__new__(cls,value)
    def metadata(self):return json.loads(self)
    def __deepcopy__(self,memo):return self


def _json(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def _key(v):return re.sub(r'\s+','',unicodedata.normalize('NFKC',v)).rstrip(';。.')
def _req(requirement):
    return requirement.get('text',requirement.get('req_text','')) if isinstance(requirement,dict) else requirement
def _example_parent(line):
    value=unicodedata.normalize('NFKC',line).strip()
    value=re.sub(r'^[★☆]\s*','',value)
    value=re.sub(r'^(?:[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[、.])\s*','',value)
    return bool(re.match(r'^(?:(?:以下|下列|本页|本节|本章|本部分|本组)'
        r'(?:所列|所示|全部|所有)?(?:参数|数据|功能|配置|性能|信息|结果)?'
        r'(?:均|仅|只)?(?:为|是|属于|作为|的)?)?'
        r'(?:示例|样例)(?:参数|数据|功能|配置|性能|信息|结果)?\s*(?=[:：,，;；。]|$)',value))


def _unsafe(text):
    return (_BLOCK.search(text) or _ROLE.search(text) or _UNSAFE.search(text)
            or any(_example_parent(line) for line in text.splitlines()))
def _role(page):return page.get('_projection_source_page') or any(k in page for k in _ROLES)


def _request(requirement):
    text=_req(requirement)
    if not isinstance(text,str):return None
    key=_key(text)
    m=re.fullmatch(r'主机(?P<count>[1-9][0-9]*)台',key)
    if m:return [{'kind':'main_machine','count':m['count'],'classifier':'台','name':'主机'}]
    m=re.fullmatch(rf'(?P<voltage>{_N}V)(?P<category>卤素灯|卤钨灯)(?P<count>[1-9][0-9]*)个',key)
    if m:return [{'kind':'lamp','count':m['count'],'classifier':'个','voltage':m['voltage'],'category':m['category']}]
    m=re.fullmatch(r'标准滤光片(?P<count>[1-9][0-9]*)个',key)
    if m:return [{'kind':'standard_filter','count':m['count'],'classifier':'个'}]
    m=re.fullmatch(rf'(?P<a>{_N})mm比色皿(?:及|和)(?P<b>{_N})mm比色皿各(?P<count>[1-9][0-9]*)个',key)
    if m and m['a']!=m['b']:
        return [{'kind':'cuvette','count':m['count'],'classifier':'个','length_raw':m[k]+'mm'} for k in ('a','b')]
    return None


def _model(text):
    matches=list(re.finditer(r'(?m)^\s*(?:\d+[、.]\s*)?投标型号\s*[:：]\s*([^\r\n]+)',text))
    if len(matches)!=1:return None
    m=matches[0];value=_key(m[1])
    return {'span':list(m.span()),'raw_quote':m[0],'value':value}


def _title(text):
    matches=list(re.finditer(r'(?m)^\s*(?:\d+[、.]\s*)?([A-Za-z][A-Za-z0-9_./-]+)\s*配置\s*[:：]\s*$',text))
    if len(matches)!=1:return None
    m=matches[0]
    return {'span':list(m.span()),'raw_quote':m[0],'value':_key(m[1])}


def _native(pdf_path):
    import pymupdf
    with pymupdf.open(pdf_path) as doc:
        if len(doc)!=2:return None
        native=[p.get_text() for p in doc]
        if any(not t.strip() or _unsafe(t) for t in native):return None
        model,title=_model(native[0]),_title(native[1])
        if not model or not title or model['value']!=title['value']:return None
        tables=doc[1].find_tables().tables
        if len(tables)!=1:return None
        t=tables[0]
        if t.col_count!=3 or t.row_count<3:return None
        rows=[]
        for index,row in enumerate(t.rows):
            if len(row.cells)!=3 or any(cell is None for cell in row.cells):return None
            cells=[]
            for column,bbox in enumerate(row.cells):
                cells.append({'column_index':column,'bbox_pt':list(bbox),
                    'text':doc[1].get_text(clip=pymupdf.Rect(bbox),sort=False).strip()})
            rows.append({'row_index':index,'cells':cells})
        if [_key(c['text']) for c in rows[0]['cells']]!=['订货号','品名和描述','数量']:return None
        # Distinguish the complete instrument/package row from its component
        # leaf list. The package row must name the same explicitly offered model.
        if not re.match(re.escape(model['value'])+r'(?![A-Za-z0-9_./-])',
                        _key(rows[1]['cells'][1]['text'])):return None
        anchors=[i for i,row in enumerate(rows[2:],2) if _key(row['cells'][0]['text'])=='配置:']
        if len(anchors)!=1:return None
        start=anchors[0]
        if any(_key(row['cells'][0]['text']) for row in rows[start+1:]):return None
        return {'extractor':'pymupdf_native_vector_table','extractor_version':pymupdf.VersionBind,
            'page_size_pt':list(doc[1].rect),'table_bbox_pt':list(t.bbox),
            'native_page_text_sha256':[_digest(s) for s in native],
            'native_model':model,'native_title':title,'rows':rows,
            'leaf_scope_start_row':start,'source_classifier_column':None,
            'source_quantity_column_role':'dimensionless_discrete_item_count','quantity_column_index':2,
            'description_column_index':1,'order_number_column_index':0}


def _source_row_binding(text,name,count):
    matches=[]
    for line in re.finditer(r'[^\r\n]+',text):
        parts=line[0].split('\t')
        if len(parts)==2 and _key(parts[0])==_key(name) and parts[1].strip()==count:
            split=line[0].index('\t')
            matches.append({'span':list(line.span()),'raw_quote':line[0],
                'description_span':[line.start(),line.start()+split],
                'quantity_span':[line.start()+split+1,line.end()]})
    return matches[0] if len(matches)==1 else None


def _describe(name):
    value=_key(name)
    if value=='主机':return {'kind':'main_machine','name':'主机'}
    m=re.fullmatch(rf'(?P<voltage>{_N}V)(?P<category>卤钨灯|卤素灯)',value)
    if m:return {'kind':'lamp','voltage':m['voltage'],'category':m['category']}
    if value in {'标准滤光片','CIE标准滤光片'}:
        return {'kind':'standard_filter','standard_raw':'CIE' if value.startswith('CIE') else None}
    m=re.fullmatch(rf'(?P<spec>W600/OG)/(?P<length>{_N}mm)(?P<condition>常温)比色皿',value)
    if m:return {'kind':'cuvette','specification_raw':m['spec'],'length_raw':m['length'],
                  'source_applicability_raw':m['condition'],'public_applicability_retained':True}
    return None


def _match(atom,description):
    if not description or atom['kind']!=description['kind']:return False
    if atom['kind']=='lamp':
        return (atom['voltage']==description['voltage'] and
            (atom['category']==description['category'] or
             atom['category']=='卤素灯' and description['category']=='卤钨灯'))
    if atom['kind']=='cuvette':return atom['length_raw']==description['length_raw']
    return True


def _build(requirement,p1,p2):
    atoms=_request(requirement)
    if not atoms:return None
    local1,local2=_page_receipt(p1),_page_receipt(p2)
    if not local1 or not local2 or _role(p1) or _role(p2):return None
    if (p1['page']!=1 or p2['page']!=2 or p1['kind']!='confirm'
            or any(p1.get(k)!=p2.get(k) for k in _DOC_ID)
            or _unsafe(p1['text']) or _unsafe(p2['text'])):return None
    if isinstance(requirement,dict) and requirement.get('device_seq') is not None:
        if type(requirement['device_seq']) is not int or requirement['device_seq']!=p2['device_seq']:return None
    model,title=_model(p1['text']),_title(p2['text'])
    if not model or not title or model['value']!=title['value']:return None
    native=_native(p2['source_path'])
    if not native or native['native_model']['value']!=model['value']:return None
    items=[];selected=[]
    for row in native['rows'][native['leaf_scope_start_row']:]:
        name=row['cells'][1]['text'];count=row['cells'][2]['text']
        items.append({'native_row':row,'name_raw':name,'count_raw':count,'description':_describe(name)})
    for atom in atoms:
        matches=[item for item in items if _match(atom,item['description'])]
        if len(matches)!=1:return None
        item=matches[0]
        if not _COUNT.fullmatch(item['count_raw']) or item['count_raw']!=atom['count']:return None
        binding=_source_row_binding(p2['text'],item['name_raw'],item['count_raw'])
        if not binding:return None
        selected.append({'requested_atom':atom,'source_name_raw':item['name_raw'],
            'source_count_raw':item['count_raw'],'source_count':int(item['count_raw']),
            'source_classifier':None,'public_classifier':atom['classifier'],
            'classifier_is_grammar_not_source_quotation':True,'source_attributes':item['description'],
            'source_row_binding':binding,'native_row':item['native_row'],
            **({'term_authority':deepcopy(_HALOGEN_AUTHORITY)} if atom['kind']=='lamp'
                and atom['category']!=item['description']['category'] else {})})
    if len({item['native_row']['row_index'] for item in selected})!=len(selected):return None
    req=_req(requirement)
    if atoms[0]['kind']=='cuvette':
        # Always retain the actual W600/OG and 常温, even if the generic request
        # omits those attributes. No temperature suitability is silently widened.
        body='；'.join(item['source_name_raw']+item['source_count_raw']+item['public_classifier'] for item in selected)
    else:body=req
    a=min(item['source_row_binding']['span'][0] for item in selected)
    b=max(item['source_row_binding']['span'][1] for item in selected)
    after=next((m for m in re.finditer(r'[^\r\n]+',p2['text']) if m.start()>b and m[0].strip()),None)
    proof={'protocol':_PROTOCOL,'rule':'model_bound_native_dimensionless_count_rows',
        **{k:p2.get(k) for k in _IDENTITY},'requirement_key':_key(req),
        'candidate_has_no_final_verdict':True,'all_required_inventory_atoms_bound':True,
        'claimed_body':body,'source_span_basis':'physical_source_page_text','source_span':[a,b],
        'raw_quote':p2['text'][a:b],'page_text_sha256':local2['page_text_sha256'],
        'parent_context':{'span':[0,a],'text':p2['text'][:a],'text_sha256':_digest(p2['text'][:a])},
        'following_boundary':({'span':list(after.span()),'text':after[0]} if after else
            {'span':[len(p2['text']),len(p2['text'])],'text':'','kind':'physical_page_text_end'}),
        'model_binding':{'source_model':model['value'],'same_original_file_sha256':True,
            'page1_model':model,'page2_title':title,'page1_full_text':p1['text'],
            'page1_local_receipt':local1,'page2_local_receipt':local2},
        'native_table':native,'inventory_AND_graph':selected,
        'source_classifier':None,'count_dimension':'dimensionless_discrete_item_count',
        'no_quantity_coercion_from_description_or_work_glyph':True,
        'conditions_and_all_specifications_preserved_in_public_or_raw_graph':True}
    return {**p2,'text':body,_RAW:p2['text'],'_source_scope_text':p2['text'],
        'context_score':120,'literal_clause_match':True,
        _KEY:LocalSourceTableConfigurationReceipt(_json(proof),_TOKEN)}


def table_configuration_candidates(requirement,pages):
    if not _request(requirement) or not isinstance(pages,list):return []
    documents={}
    for page in pages:
        if not isinstance(page,dict) or _page_receipt(page) is None or _role(page):continue
        documents.setdefault(tuple(page.get(k) for k in _DOC_ID),[]).append(page)
    candidates=[]
    for document in documents.values():
        if sorted(page['page'] for page in document)!=[1,2]:continue
        p1,p2=sorted(document,key=lambda p:p['page'])
        c=_build(requirement,p1,p2)
        if c is not None:candidates.append(c)
    return candidates if len(candidates)==1 else []


def table_configuration_receipt(candidate):
    if not isinstance(candidate,dict) or _role(candidate):return None
    receipt=candidate.get(_KEY)
    if not isinstance(receipt,LocalSourceTableConfigurationReceipt):return None
    try:
        proof=receipt.metadata();raw=candidate[_RAW]
        local=_page_receipt({**candidate,'text':raw})
        if (not local or proof.get('protocol')!=_PROTOCOL or candidate.get('text')!=proof.get('claimed_body')
                or any(candidate.get(k)!=proof.get(k) for k in _IDENTITY)
                or local['page_text_sha256']!=proof.get('page_text_sha256')
                or raw[slice(*proof['source_span'])]!=proof['raw_quote']):return None
        return proof
    except (KeyError,TypeError,ValueError,OSError,RuntimeError):return None


def replay_table_configuration(requirement,pages,proof,body):
    if (not isinstance(proof,dict) or proof.get('protocol')!=_PROTOCOL
            or body!=proof.get('claimed_body')):return False
    try:
        frozen=_json(proof)
        return sum(_json(table_configuration_receipt(c))==frozen
                   for c in table_configuration_candidates(requirement,pages))==1
    except (TypeError,ValueError):return False
