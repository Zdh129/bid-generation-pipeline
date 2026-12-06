"""Lossless display normalization of already supported, cited source facts.

No semantic approval is issued here. The integration must independently rejudge
the original semantic result before freezing a display proof. Plain provider
flags or serialized receipt strings cannot issue a local source candidate.
"""
from __future__ import annotations
from copy import deepcopy
import json
import re
import unicodedata

from source_claims import (_page_receipt,_local_source_valid,_IDENTITY,_digest,_ROLE,_BLOCK)
from source_field_projection import (field_projection_candidates,field_projection_receipt,
                                     _unsafe_scope)
from source_statements import (statement_claim_candidates,statement_claim_receipt,_MODAL)

_TOKEN=object()
_KEY='_verified_supported_normalization_receipt'
_RAW='_supported_normalization_original_page_text'
_PROTOCOL='supported_response_normalization_v1'
_CITED=('file','page','kind','source_file','source_path','source_sha256')
_ROLES=('source_column','offered_column','_verified_offered_column_receipt')
_SERIAL=re.compile(r'^\s*★?\s*\d+(?:\.\d+)*\s*[、.．](?![\d.．])\s*')
_SIGNATURE=re.compile(r'^\s*[\u4e00-\u9fffA-Za-z（）()]{2,80}(?:有限公司|公司)\s*$')
_QUANTITY=re.compile(r'\d+\s*(?:套|件|个|组|只|根|台|副|块|本|张)')
_N=r'[-+]?\d+(?:\.\d+)?'


class LocalSupportedNormalizationReceipt(str):
    __slots__=()
    def __new__(cls,value,token=None):
        if token is not _TOKEN:raise TypeError('Local source replay is required')
        return str.__new__(cls,value)
    def metadata(self):return json.loads(self)
    def __deepcopy__(self,memo):return self


def _json(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def _key(value):return re.sub(r'\s+','',unicodedata.normalize('NFKC',value)).rstrip(';。.')
def _request(requirement):
    return requirement.get('text',requirement.get('req_text','')) if isinstance(requirement,dict) else requirement
def _part(text,a,b,role):return {'role':role,'span':[a,b],'raw_text':text[a:b]}
def _role(page):return page.get('_projection_source_page') or any(k in page for k in _ROLES)
def _lines(text):return [m for m in re.finditer(r'[^\r\n]+',text) if m[0].strip()]
def _unsafe(text):
    return (_unsafe_scope(text) or re.search(r'典型(?:数据|值|参数|性能)',text)
        or re.search(r'(?:^|\n)\s*(?:样品条件|测试条件|测量条件|环境条件|适用条件)\s*[:：]',text))


def _confirmed(requirement,result):
    return (isinstance(result,dict) and result.get('verdict') in {'无偏离','正偏离'}
        and not result.get('source_conflict') and not result.get('needs_project_confirmation')
        and not result.get('needs_review')
        and not (isinstance(requirement,dict) and requirement.get('needs_review') is True))


def _interval(value):
    match=re.fullmatch(rf'(?P<lower>{_N})(?:°C)?(?P<separator>[~～—–－-])(?P<upper>{_N})°C',_key(value))
    return ({'lower':match['lower'],'upper':match['upper'],'dimension':'degree_C'} if match else None)


def _nested(value,root,children):
    if root=='温度波动度':atom=r'±\d+(?:\.\d+)?°C'
    else:atom=rf'(?:RT\+)?{_N}[~～—–－-]{_N}°C'
    match=re.fullmatch(root+':'+children[0]+r':(?P<a>'+atom+r');?'+children[1]+r':(?P<b>'+atom+r')',_key(value))
    if not match:return None
    return {'root':root,'ordered_children':[{'label':label,'raw_value_key':match[name]}
                for label,name in zip(children,('a','b'))]}


def _base_forms(req,page):
    result=[]
    for candidate in statement_claim_candidates(req,page):
        base=statement_claim_receipt(candidate)
        if not base or base.get('rule')!='closed_ability_modal_same_object_predicate':continue
        source,target=_key(base['claimed_body']),_key(req)
        if (source!=target and _MODAL.search(source) and _MODAL.search(target)
                and _MODAL.sub('␝',source)==_MODAL.sub('␝',target)):
            result.append({'rule':'closed_ability_modal_typography','claimed_body':req,
                'source_body_before_normalization':base['claimed_body'],'source_span':base['source_span'],
                'raw_quote':base['raw_quote'],'parent_context':base['parent_context'],
                'following_boundary':base['following_boundary'],'base_source_claim':base,
                'parts':[_part(page['text'],*base['source_span'],'complete_source_declaration')],
                'semantic_graph':{'type':'complete_same_object_predicate',
                    'source_modal_atoms':_MODAL.findall(source),'target_modal_atoms':_MODAL.findall(target),
                    'unchanged_complete_predicate_key':_MODAL.sub('␝',source)}})
    for candidate in field_projection_candidates(req,page):
        base=field_projection_receipt(candidate)
        if not base:continue
        source=base['claimed_body'];graph=None
        if base.get('field_label')=='控温范围':
            required=re.fullmatch(r'控温范围:(.+)',_key(req))
            actual=re.fullmatch(r'控温范围:(.+)',_key(source))
            left,right=(_interval(actual[1]),_interval(required[1])) if required and actual else (None,None)
            if left and left==right:
                graph={'type':'closed_Celsius_interval','source_interval':left,'requested_interval':right,
                    'all_endpoint_spellings_identical':True,'source_unit_broadcast_preserved':True}
        elif base.get('field_label')=='使用温度范围':
            left=_nested(source,'使用温度范围',('培养','干燥'))
            right=_nested(req,'使用温度范围',('培养','干燥'))
            if left and left==right:graph={'type':'complete_mode_field','source_graph':left,'target_graph':right}
        if graph:
            result.append({'rule':'complete_typed_field_typography','claimed_body':req,
                'source_body_before_normalization':source,'source_span':base['source_span'],
                'raw_quote':base['raw_quote'],'parent_context':base['parent_context'],
                'following_boundary':base['following_boundary'],'base_source_claim':base,
                'parts':base['parts'],'semantic_graph':graph})
    return result


def _native_forms(req,page):
    """Two native whole-field shapes; no cross-page or guessed continuations."""
    if page.get('kind')!='confirm':return []
    raw=page['text'];lines=_lines(raw);found=[]
    target=_nested(req,'温度波动度',('高温','低温'))
    for index,line in enumerate(lines):
        prefix=_SERIAL.match(line[0])
        if not prefix:continue
        declaration=line[0][prefix.end():]
        fixture=re.match(r'(?P<header>夹具名称及数量|名称及数量)\s*[:：]\s*(?P<value>.+)',declaration)
        wave=target and re.match(r'^温度波动度\s*[:：]',declaration)
        if not fixture and not wave:continue
        following=None;end=line.end();last=index
        for later_index in range(index+1,len(lines)):
            later=lines[later_index]
            if _SERIAL.match(later[0]) or _SIGNATURE.fullmatch(later[0]):
                following=later;break
            end=later.end();last=later_index
        # A following unnumbered qualifier, decimal value or field is retained
        # in this exact value; it cannot be mistaken for a closing boundary.
        start=line.start()+prefix.end();source=raw[start:end].strip()
        if _unsafe(raw[:end]):continue
        if fixture:
            if last==index:continue  # This checkpoint adds multiline fixtures only.
            value_start=start+fixture.start('value');value=raw[value_start:end].strip().rstrip(';；。.').rstrip()
            if not _QUANTITY.search(value) or _key(value)!=_key(req):continue
            body=req;graph={'type':'complete_multiline_fixture_value','header_as_metadata':fixture['header'],
                'entire_value_key':_key(value),'all_models_quantities_units_and_uses_retained':True}
            parts=[_part(raw,start,start+len(fixture['header']),'field_header'),
                   _part(raw,value_start,value_start+len(value),'complete_fixture_value')]
            rule='complete_multiline_fixture_header_metadata'
        else:
            graph=_nested(source,'温度波动度',('高温','低温'))
            if graph is None or graph!=target:continue
            # A physical model line is scope evidence, not a new assertion that
            # this is the project's approved model.
            models=list(re.finditer(r'(?m)^\s*(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)',raw[:start]))
            if len(models)!=1 or _unsafe(models[0][1]):continue
            parts=[_part(raw,models[0].start(),models[0].end(),'source_model_declaration'),
                   _part(raw,start,end,'complete_high_low_field')]
            body=req;graph={'type':'complete_nested_temperature_field','source_graph':graph,'target_graph':target,
                          'source_model_context_not_project_identity':True}
            rule='complete_high_low_temperature_field_typography'
        boundary=({'span':list(following.span()),'text':following[0]} if following else
                  {'span':[len(raw),len(raw)],'text':'','kind':'physical_page_text_end'})
        found.append({'rule':rule,'claimed_body':body,'source_body_before_normalization':source,
            'source_span':[line.start(),end],'raw_quote':raw[line.start():end],
            'parent_context':{'span':[0,line.start()],'text':raw[:line.start()],
                              'text_sha256':_digest(raw[:line.start()])},
            'following_boundary':boundary,'parts':parts,'semantic_graph':graph})
    return found


# R16 staged: point facts retained separately; public same-bound display only.
_BOUND_SERIAL=re.compile(r'^\s*★?\s*(?P<n>\d+(?:\.\d+)*)\s*(?:、|[.．](?![\d.．]))\s*')
_BOUND_PARENT=re.compile(r'(?:^|\n)\s*(?:★?\d+(?:\.\d+)*[、.．]\s*)?(?:(?:(?:以下(?:各项|参数|数据|性能|功能)?|本页(?:参数|数据|性能|功能)?)(?:均为|均|为|仅为)?\s*)?(?:典型|样例|示例)(?:数据|值|参数|性能|功能)?|样品条件|测试条件|测量条件|环境条件|适用条件|载荷条件)\s*[:：]')
_BOUND_OPERATOR=r'(?:不小于|不少于|不低于|大于等于|不大于|不超过|不高于|小于等于|≥|>=|≤|<=)'
_BOUND_UNIT=r'[A-Za-z℃%µμΩ]+(?:/[A-Za-z]+)?'
_BOUND_SCALAR=re.compile(r'(?P<label>[^:\n]{1,100}):(?P<value>\d+(?:\.\d+)?)(?P<unit>'+_BOUND_UNIT+r')(?P<qualifiers>(?:\([^()]*\))*)')
_BOUND_REQ=re.compile(r'(?P<label>[^:\n]{1,100}):(?P<operator>'+_BOUND_OPERATOR+r')(?P<value>\d+(?:\.\d+)?)(?P<unit>'+_BOUND_UNIT+r')(?P<qualifiers>(?:\([^()]*\))*)')
_BOUND_PUNCT=str.maketrans({'：':':','，':',','；':';','（':'(','）':')'})
_BOUND_WORK=r'工作条件:电源电压(?P<voltage>\d+(?:\.\d+)?-\d+(?:\.\d+)?V),频率(?P<frequency>\d+(?:\.\d+)?-\d+(?:\.\d+)?Hz),功率消耗'
_BOUND_FEATURES='附加功能:数显限温器,传感器偏差修正,温度过冲自整定,内部参数锁定,断电参数记忆内容积:'


def _boundary_key(value):
    # Deliberately no NFKC/case folding/unit conversion here.
    return re.sub(r'\s+','',value.translate(_BOUND_PUNCT)).rstrip('。.;')


def _boundary_atom(raw,start,end,literal,role):
    positions=[i for i in range(start,end) if not raw[i].isspace()]
    compact=''.join(raw[i].translate(_BOUND_PUNCT) for i in positions)
    hits=list(re.finditer(re.escape(_boundary_key(literal)),compact))
    if len(hits)!=1:return None
    hit=hits[0];a,b=positions[hit.start()],positions[hit.end()-1]+1
    return _part(raw,a,b,role)


def _boundary_statements(raw):
    lines=_lines(raw);forms=[]
    for i,line in enumerate(lines):
        serial=_BOUND_SERIAL.match(line[0]);star=re.match(r'^\s*★\s*',line[0])
        if serial is None and star is None:continue
        prefix=serial or star;start=line.start()+prefix.end();j=i+1;end=line.end()
        while j<len(lines):
            value=lines[j][0]
            if _BOUND_SERIAL.match(value) or re.match(r'^\s*★\s*[^:：]+[:：]',value) or _SIGNATURE.fullmatch(value):break
            if re.match(r'^\s*[一二三四五六七八九十]+[、.．]',value):break
            end=lines[j].end();j+=1
        source=raw[start:end].strip();start=raw.index(source,start,end);end=start+len(source)
        following=({'span':list(lines[j].span()),'text':lines[j][0]} if j<len(lines) else
                   {'span':[len(raw),len(raw)],'text':'','kind':'physical_page_text_end'})
        forms.append({'start':start,'end':end,'source':source,'declaration_start':line.start(),
                      'number':serial['n'] if serial else None,'following_boundary':following})
    return forms


def _boundary_graph(source,req):
    left,right=_boundary_key(source),_boundary_key(req);kind=None;source_labels=[]
    a,b=_BOUND_SCALAR.fullmatch(left),_BOUND_REQ.fullmatch(right)
    if a and b:
        if any(a[k]!=b[k] for k in ['label','value','unit','qualifiers']):return None
        if a['label'] in {'值','数据','参数','典型值','典型数据','示例值','样例值'}:return None
        label=a['label'];kind='closed_same_label_scalar';source_labels=[label]
    else:
        a=re.fullmatch(_BOUND_WORK+r'(?P<value>\d+(?:\.\d+)?)W',left)
        b=re.fullmatch(_BOUND_WORK+r'(?P<operator>'+_BOUND_OPERATOR+r')(?P<value>\d+(?:\.\d+)?)W',right)
        if a and b:
            if any(a[k]!=b[k] for k in ['voltage','frequency','value']):return None
            label='功率消耗';kind='complete_work_conditions_and_power';source_labels=['工作条件','电源电压','频率','功率消耗']
        else:
            a=re.fullmatch(re.escape(_BOUND_FEATURES)+r'(?P<value>\d+(?:\.\d+)?)L',left)
            b=re.fullmatch(re.escape(_BOUND_FEATURES)+r'(?P<operator>'+_BOUND_OPERATOR+r')(?P<value>\d+(?:\.\d+)?)L',right)
            if not (a and b) or a['value']!=b['value']:return None
            label='内容积';kind='complete_function_and_capacity_numbered_declaration'
            source_labels=['附加功能','数显限温器','传感器偏差修正','温度过冲自整定','内部参数锁定','断电参数记忆','内容积']
    operator=b['operator'];unit=(a['unit'] if kind=='closed_same_label_scalar' else 'W' if kind=='complete_work_conditions_and_power' else 'L')
    direction='>=' if operator in {'不小于','不少于','不低于','大于等于','≥','>='} else '<='
    typical='典型' in left
    if typical!=('典型' in right):return None
    # Every lexical number (including samples/range endpoints) is identical.
    if re.findall(r'\d+(?:\.\d+)?',left)!=re.findall(r'\d+(?:\.\d+)?',right):return None
    masked=left
    if typical:masked=masked.replace('典型值','典型').replace('典型','')
    if _unsafe(masked):return None
    return {'type':'same_literal_point_to_nonstrict_boundary','field_shape':kind,'same_object_label':label,
            'source_relation':'=','source_value_literal':a['value'],'source_unit_literal':unit,
            'target_relation':direction,'target_value_literal':b['value'],'target_unit_literal':unit,
            'bound_scope':'same_declared_typical_metric' if typical else 'same_declared_actual_property',
            'no_general_or_worst_case_guarantee':True if typical else False,
            'all_original_numeric_literals':re.findall(r'\d+(?:\.\d+)?',left),
            'all_original_qualifiers_and_unit_case_retained':True,'source_exact_value_retained_in_raw_and_graph':True,
            'directional_entailment_not_full_logical_equivalence':True,'unchanged_complete_source_template':left,
            'requested_labels':source_labels}


def _boundary_parent_unsafe(parent):
    return _unsafe(parent) or _BOUND_PARENT.search(parent)


def _boundary_text_forms(req,page):
    if page.get('kind')!='confirm':return []
    raw=page['text'];found=[]
    # More than one model on a physical page is outside this small projection.
    if len(re.findall(r'(?m)^\s*(?:设备|投标)?型号\s*[:：]',raw))>1:return []
    for stmt in _boundary_statements(raw):
        graph=_boundary_graph(stmt['source'],req)
        if not graph or _boundary_parent_unsafe(raw[:stmt['declaration_start']]):continue
        if graph['field_shape']=='complete_function_and_capacity_numbered_declaration':
            next_prefix=_BOUND_SERIAL.match(stmt['following_boundary']['text'])
            if (not stmt['number'] or not stmt['number'].isdigit() or not next_prefix
                    or not next_prefix['n'].isdigit() or int(next_prefix['n'])!=int(stmt['number'])+1):continue
        parts=[_part(raw,stmt['start'],stmt['end'],'complete_original_actual_field')]
        missing=False
        for literal in graph['requested_labels']+[graph['source_value_literal']+graph['source_unit_literal']]:
            atom=_boundary_atom(raw,stmt['start'],stmt['end'],literal,'same_source_object_or_value_atom')
            if atom is None:missing=True;break
            parts.append(atom)
        if missing:continue
        found.append({'rule':'same_literal_boundary_display','claimed_body':req,
            'source_body_before_normalization':stmt['source'],'source_span':[stmt['start'],stmt['end']],
            'raw_quote':stmt['source'],'complete_declaration_span':[stmt['declaration_start'],stmt['end']],
            'parent_context':{'span':[0,stmt['declaration_start']],'text':raw[:stmt['declaration_start']],
                              'text_sha256':_digest(raw[:stmt['declaration_start']])},
            'following_boundary':stmt['following_boundary'],'parts':parts,'semantic_graph':graph,
            'physical_field_binding':{'basis':'complete_numbered_or_star_field_in_locally_verified_physical_page_text',
                                      'not_a_native_cell_coordinate_claim':True,'all_wrapped_source_characters_retained':True}})
    return found


def _boundary_native_table_forms(req,page):
    """One-model, real ruled PDF row: text alone cannot assert a cell binding."""
    if page.get('kind') not in {'brochure','other'}:return []
    wanted=_BOUND_REQ.fullmatch(_boundary_key(req))
    if not wanted or wanted['qualifiers'] or '典型' in wanted['label']:return []
    # Only one explicit capacity row class in this initial table checkpoint.
    if wanted['label']!='内容积' or wanted['unit']!='L':return []
    import pymupdf
    raw=page['text'];lines=_lines(raw);model=[]
    for i,line in enumerate(lines[:-1]):
        if _boundary_key(line[0])=='型号' and re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*',lines[i+1][0].strip()):
            model.append((line,lines[i+1]))
    if len(model)!=1:return []
    try:
        with pymupdf.open(page['source_path']) as pdf:
            native_page=pdf[page['page']-1]
            if re.sub(r'\s+','',native_page.get_text())!=re.sub(r'\s+','',raw):return []
            native=[]
            for block in native_page.get_text('dict')['blocks']:
                for line in block.get('lines',[]):
                    text=''.join(s['text'] for s in line['spans'])
                    if text.strip():native.append({'text':text,'bbox':list(line['bbox'])})
            edges=[]
            for drawing in native_page.get_drawings():
                for item in drawing['items']:
                    if item[0]=='l':edges.append((item[1].x,item[1].y,item[2].x,item[2].y))
                    elif item[0]=='re':
                        rect=item[1];edges.extend([(rect.x0,rect.y0,rect.x1,rect.y0),(rect.x0,rect.y1,rect.x1,rect.y1),(rect.x0,rect.y0,rect.x0,rect.y1),(rect.x1,rect.y0,rect.x1,rect.y1)])
    except (KeyError,TypeError,ValueError,OSError,RuntimeError):return []
    def native_one(text):
        matches=[r for r in native if _boundary_key(r['text'])==_boundary_key(text)]
        return matches[0] if len(matches)==1 else None
    def same_row(a,b):return a and b and abs((a['bbox'][1]+a['bbox'][3])-(b['bbox'][1]+b['bbox'][3]))<0.1
    header_label,header_value=native_one('型号'),native_one(model[0][1][0])
    if not same_row(header_label,header_value):return []
    header_values=[r for r in native if r['bbox'][0]>header_label['bbox'][2] and same_row(header_label,r)]
    if len(header_values)!=1 or header_values[0] is not header_value:return []
    result=[]
    for i,line in enumerate(lines[:-2]):
        if _boundary_key(line[0])!=wanted['label']:continue
        value=lines[i+1];following=lines[i+2]
        if _boundary_key(value[0])!=wanted['value']+wanted['unit']:continue
        if _boundary_parent_unsafe(raw[:line.start()]):continue
        label_native,value_native,next_native=native_one(line[0]),native_one(value[0]),native_one(following[0])
        if (not same_row(label_native,value_native) or not next_native
                or value_native['bbox'][0]<=label_native['bbox'][2]
                or next_native['bbox'][1]<=label_native['bbox'][3]):continue
        row_values=[r for r in native if r['bbox'][0]>label_native['bbox'][2] and same_row(label_native,r)]
        if len(row_values)!=1 or row_values[0] is not value_native:continue
        labelbox,valuebox=label_native['bbox'],value_native['bbox']
        horizontal=[e[1] for e in edges if abs(e[1]-e[3])<0.01 and min(e[0],e[2])<=labelbox[0] and max(e[0],e[2])>=valuebox[2]]
        above=[y for y in horizontal if y<=min(labelbox[1],valuebox[1])]
        below=[y for y in horizontal if y>=max(labelbox[3],valuebox[3])]
        if not above or not below:continue
        top,bottom=max(above),min(below)
        if bottom-top>3*max(labelbox[3]-labelbox[1],valuebox[3]-valuebox[1]):continue
        splits=[e[0] for e in edges if abs(e[0]-e[2])<0.01 and labelbox[2]<e[0]<valuebox[0] and min(e[1],e[3])<=top+0.1 and max(e[1],e[3])>=bottom-0.1]
        splits=[x for x in splits if header_label['bbox'][2]<x<header_value['bbox'][0]]
        if len(set(round(x,2) for x in splits))!=1:continue
        source=raw[line.start():value.end()];synthetic_labelled=line[0].strip()+':'+value[0].strip()
        graph=_boundary_graph(synthetic_labelled,req)
        if graph is None:continue
        graph.update(field_shape='native_single_model_capacity_cell',source_template_without_inserted_field_delimiter=_boundary_key(source))
        parts=[_part(raw,line.start(),line.end(),'native_table_field_label'),_part(raw,value.start(),value.end(),'native_table_actual_value'),
               _part(raw,model[0][0].start(),model[0][1].end(),'source_table_model_not_project_model_confirmation')]
        result.append({'rule':'same_literal_boundary_display','claimed_body':req,'source_body_before_normalization':source,
            'source_span':[line.start(),value.end()],'raw_quote':source,
            'parent_context':{'span':[0,line.start()],'text':raw[:line.start()],'text_sha256':_digest(raw[:line.start()])},
            'following_boundary':{'span':list(following.span()),'text':following[0]},'parts':parts,'semantic_graph':graph,
            'physical_field_binding':{'basis':'fresh_native_PDF_single_model_ruled_cell','source_table_model':_boundary_key(model[0][1][0]),
                'model_header_label_bbox_pt':header_label['bbox'],'model_header_value_bbox_pt':header_value['bbox'],
                'label_bbox_pt':labelbox,'value_bbox_pt':valuebox,'following_label_bbox_pt':next_native['bbox'],
                'row_bounds_y_pt':[top,bottom],'column_split_x_pt':splits[0],'native_page_compact_text_exact':True,
                'not_a_project_model_approval':True}})
    return result


def _same_boundary_forms(req,page):
    # This bounded initial grammar requires the document's first physicalpage;
    # an unseen priorpage cannot carry an optional/sample parent into this one.
    if type(page.get('page')) is not int or page['page']!=1:return []
    # This initial whole-page grammar has no trusted offered-column branch.
    # A deviation table cannot borrow authority merely from a matching number.
    if any('偏离' in str(page.get(k,'')) for k in ('file','source_file','source_path')):return []
    return _boundary_text_forms(req,page)+_boundary_native_table_forms(req,page)


def _boundary_form_safe(form):
    graph=form['semantic_graph']
    return (form['rule']=='same_literal_boundary_display'
            and graph['source_value_literal']==graph['target_value_literal']
            and graph['source_unit_literal']==graph['target_unit_literal']
            and graph['source_relation']=='=' and graph['target_relation'] in {'>=','<='}
            and not _boundary_parent_unsafe(form['parent_context']['text']))


def normalization_candidates(requirement,page):
    req=_request(requirement)
    if not isinstance(req,str) or not req.strip() or not isinstance(page,dict) or _role(page):return []
    receipt=_page_receipt(page)
    if receipt is None:return []
    if isinstance(requirement,dict) and requirement.get('device_seq') is not None:
        if type(requirement['device_seq']) is not int or requirement['device_seq']!=page['device_seq']:return []
    forms=_base_forms(req,page)+_native_forms(req,page)+_same_boundary_forms(req,page)
    forms=[f for f in forms if (_boundary_form_safe(f) if f.get('rule')=='same_literal_boundary_display' else not _unsafe(f['parent_context']['text']+f['raw_quote']))]
    if len(forms)!=1:return []
    form=forms[0]
    # The official requirement stays verbatim in its own column. A duplicated
    # terminal Chinese full stop is typography in the derived response only;
    # keep its exact before/after forms in the replayed proof. Never collapse
    # ASCII dots, decimal punctuation, internal text or source quotations.
    clean_body=re.sub(r'。{2,}$','。',form['claimed_body'])
    if clean_body!=form['claimed_body']:
        form['response_punctuation_projection']={
            'rule':'collapse_terminal_duplicate_Chinese_full_stop',
            'before':form['claimed_body'],'after':clean_body,
            'official_requirement_and_source_raw_unchanged':True}
        form['claimed_body']=clean_body
    proof={'protocol':_PROTOCOL,**{k:page.get(k) for k in _IDENTITY},
        'requirement_key':_key(req),'semantic_approval':False,'source_span_basis':'physical_source_page_text',
        'page_text_sha256':receipt['page_text_sha256'],'native_whole_physical_page_only':True,
        'all_source_facts_preserved_in_raw_and_graph':True,**form}
    candidate={**page,'text':proof['claimed_body'],_RAW:page['text'],
        _KEY:LocalSupportedNormalizationReceipt(_json(proof),_TOKEN)}
    return [candidate]


def normalization_receipt(candidate):
    if not isinstance(candidate,dict) or _role(candidate):return None
    receipt=candidate.get(_KEY)
    if not isinstance(receipt,LocalSupportedNormalizationReceipt):return None
    try:
        proof=receipt.metadata();raw=candidate[_RAW]
        page={**candidate,'text':raw};local=_page_receipt(page)
        if (not local or proof.get('protocol')!=_PROTOCOL or proof.get('semantic_approval') is not False
                or candidate.get('text')!=proof.get('claimed_body')
                or local['page_text_sha256']!=proof.get('page_text_sha256')
                or any(candidate.get(k)!=proof.get(k) for k in _IDENTITY)
                or raw[slice(*proof['source_span'])]!=proof['raw_quote']):return None
        return proof
    except (KeyError,TypeError,ValueError,OSError,RuntimeError):return None


def replay_normalization(requirement,pages,proof,body):
    if (not isinstance(proof,dict) or proof.get('protocol')!=_PROTOCOL or body!=proof.get('claimed_body')):
        return False
    try:expected=_json(proof)
    except (TypeError,ValueError):return False
    # JSON type matters: True/1, False/0 and a span0/False are different proof
    # values even though Python dictionary equality treats them as equal.
    return sum(_json(normalization_receipt(c))==expected for p in pages
               for c in normalization_candidates(requirement,p))==1


def _member(proof,semantic_result):
    if not isinstance(proof,dict) or not isinstance(semantic_result,dict):return False
    for e in semantic_result.get('evidence',[]):
        if any(e.get(k)!=proof.get(k) for k in _CITED):continue
        snippet=_key(e.get('snippet') or '')
        if snippet and any(_key(proof[k]) in snippet for k in ('raw_quote','source_body_before_normalization')):
            return True
    return False


def normalize_supported_result(requirement,pages,semantic_result):
    """Display-only prototype: caller must freeze-rejudge the old semantics."""
    if not _confirmed(requirement,semantic_result):return semantic_result
    candidates=[c for p in pages for c in normalization_candidates(requirement,p)]
    candidates=[c for c in candidates if (p:=normalization_receipt(c)) and _member(p,semantic_result)]
    if len(candidates)!=1:return semantic_result
    candidate=candidates[0];proof=normalization_receipt(candidate)
    if candidate['text']==semantic_result.get('offered_text'):return semantic_result
    result=deepcopy(semantic_result)
    record={**{k:candidate.get(k) for k in _CITED},'source':candidate.get('source'),
            'snippet':proof['raw_quote'],'verified_source_claim':proof,
            'source_span':proof['source_span'],'source_span_basis':'physical_source_page_text','score':110}
    result.update(offered_text=proof['claimed_body'],offered_source_text=proof['raw_quote'],
        verified_source_claim=proof,evidence=[record]+result.get('evidence',[]),
        offered_components=[{**record,'text':record['snippet']}]+result.get('offered_components',[]),
        response_format={'applied':True,'rule':_PROTOCOL,'semantic_verdict_unchanged':result['verdict'],
                         'previous_body_sha256':_digest(semantic_result.get('offered_text') or '')})
    return result


def replay_supported_normalization(requirement,pages,proof,body,original_semantic_result):
    """Additional freeze gate after an independent original semantic rejudge."""
    return (_confirmed(requirement,original_semantic_result)
            and _member(proof,original_semantic_result)
            and replay_normalization(requirement,pages,proof,body))
