"""STAGED ONLY: finite named-property graphs, exact source receipts and replay.

No reference answers, device IDs or scoring data are imported. Raw declarations,
all extras/quantities and conditions stay in the proof. The public body may focus
on independently affirmative properties, but never invents a missing predicate.
"""
from __future__ import annotations
import hashlib
import json
import re
from decimal import Decimal

from source_claims import _page_receipt, _local_source_valid, _IDENTITY, LocalSourcePageReceipt
from source_field_projection import _unsafe_scope
from explicit_document_scope import explicit_document_scope_limits

_TOKEN=object()
_KEY='_verified_named_property_receipt'
_COLUMN_KEYS=('source_column','offered_column','_verified_offered_column_receipt')
_ORDINAL=re.compile(r'^\s*(?:★\s*)?\d+(?:\.\d+)*(?:、|[.．](?![\d.．])|[ \t]+(?=[\u4e00-\u9fffA-Za-z]))\s*')
_MODEL=re.compile(r'(?m)^[ \t]*(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)')
_LOCAL_RACK_ITEM=re.compile(r'(?:(?:单|双|多)孔|(?:手动|自动)[一二三四五六七八九十\d]+连|薄膜样品|试管|[1-9]\d*(?:\.\d+)?cm比色)架')
_FUNCTION_RULES={'realtime_measurement_curve','moisture_control_chart',
                 'rapid_final_moisture_prediction','language_selection_with_chinese',
                 'catalytic_furnace_removal_and_both_reductions',
                 'touchscreen_size_language_color_and_input',
                 'usb_external_storage_and_experiment_data_transfer'}
_LIMITED_PARENT=re.compile(r'(?:^|\n)\s*(?:(?:\d+|[一二三四五六七八九十]+)[、.．]\s*)?(?:'
    r'(?:以下(?:均为|均|为|仅为)?\s*)?(?:典型|示例|样例)(?:功能|参数|值|数据)?\s*[:：]|'
    r'(?:样品条件|测试条件|测量条件|环境条件|适用条件|样品范围)\s*[:：]|'
    r'(?:当|在)[^\n。；;]{1,40}(?:时|条件下)\s*[:：])')


_FUNCTION_RULES.add('suspended_weighing_pan')
_PAN_PARENT=re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:(?:以下(?:各项|参数|数据|功能|性能)?|本页(?:参数|数据|功能|性能)?)(?:均为|均|为|仅为)?\s*)?(?:典型|示例|样例)(?:值|数据|参数|性能|功能)?\s*[:：]')


class LocalNamedPropertyReceipt(str):
    __slots__=()
    def __new__(cls,value,token=None):
        if token is not _TOKEN:raise TypeError('Named property requires local source replay')
        return str.__new__(cls,value)
    def metadata(self):return json.loads(self)
    def __deepcopy__(self,memo):return self


def _sha(text):return hashlib.sha256(text.encode()).hexdigest()
def _json(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def _key(text):return re.sub(r'\s+','',text).rstrip('。；;')
def _syntax(text):return _key(text).translate(str.maketrans({'：':':','，':',','（':'(','）':')'}))


def _request(req):
    if isinstance(req,dict):req=req.get('text',req.get('req_text',''))
    if not isinstance(req,str):return None
    key=_syntax(req)
    if key=='单模块传感器':return 'single_module_sensor',req
    if key=='秤盘:悬挂式':return 'suspended_weighing_pan',req
    if key=='水平控制系统':return 'level_control_system',req
    if key=='配备USB接口及以太网接口,支持数据导出及网络连接':return 'typed_ports_and_data_operations',req
    if key=='采用封闭的后置式传感器,实现传感器散热和称量稳定,防止样品进入天平内部':return 'sealed_rear_sensor_all_effects',req
    if key=='耐腐蚀外壳,防止刺激性化学物质对传感器的影响':return 'corrosion_housing_and_protection',req
    if key=='实时测定曲线:可图形化显示测量过程':return 'realtime_measurement_curve',req
    if key=='控制图表:可显示样品水分含量的变化趋势':return 'moisture_control_chart',req
    if key=='具有快速预测最终水分结果的功能':return 'rapid_final_moisture_prediction',req
    if key=='具有多种语言选择,包括中文':return 'language_selection_with_chinese',req
    if key=='内置催化裂解炉,可在较低温度下有效去除烃类物质,降低功耗和热输出':
        return 'catalytic_furnace_removal_and_both_reductions',req
    if key=='具USB接口,可导出数据':return 'usb_external_storage_and_experiment_data_transfer',req
    if re.fullmatch(r'不低于\d+(?:\.\d+)?英寸中文彩色智能触摸屏',key):
        return 'touchscreen_size_language_color_and_input',req
    return None


def _column(page):
    from technical_response import is_verified_offered_column
    return is_verified_offered_column(page) and _local_source_valid(page)


def _authority(page,all_pages):
    if not isinstance(page,dict) or page.get('kind')!='confirm':return None
    if _column(page):
        local=page['_verified_offered_column_receipt'].metadata()
        originals=[p for p in all_pages if all(p.get(k)==page.get(k) for k in _IDENTITY)
                   and _page_receipt(p) is not None
                   and _sha(p['text'])==local['verified_page_text_sha256']
                   and p['text'].count(page['text'])==1]
        if len(originals)!=1:return None
        original=originals[0]
        return {'basis':'verified_offered_column_text','local':local,
                'physical_page_text_sha256':_sha(original['text']),
                'physical_text_offset':original['text'].index(page['text'])}
    if (page.get('_projection_source_page') or '偏离' in str(page.get('file',''))
            or any(k in page for k in _COLUMN_KEYS)):return None
    local=_page_receipt(page)
    if not local:return None
    return {'basis':'physical_source_page_text','local':local,
            'physical_page_text_sha256':local['page_text_sha256'],'physical_text_offset':0}


def _statements(text):
    lines=list(re.finditer(r'[^\n]+',text));result=[]
    for i,line in enumerate(lines):
        heading=_ORDINAL.match(line[0])
        if not heading:continue
        stop=line.end();j=i+1
        while j<len(lines) and not _ORDINAL.match(lines[j][0]) and not re.match(r'^\s*(?:[一二三四五六七八九十]+[、.．]|配置\s*[:：])',lines[j][0]):
            stop=lines[j].end();j+=1
        # Never detach a bare postfix condition from a preceding declaration.
        body_start=line.start()+heading.end()
        quote=text[body_start:stop].strip()
        body_start=text.index(quote,body_start,stop) if quote else body_start
        stop=body_start+len(quote)
        following=lines[j] if j<len(lines) else None
        result.append({'start':body_start,'end':stop,'quote':quote,'declaration_start':line.start(),
            'following_boundary':{'span':list(following.span()),'text':following[0]} if following else
                {'span':[len(text),len(text)],'text':''}})
    return result


def _native_peer_statements(page):
    """Read real PDF glyphs; JSON text/indent flags cannot assert peer level."""
    import pymupdf
    raw=page['text'];positions=[i for i,c in enumerate(raw) if not c.isspace()]
    compact=''.join(raw[i] for i in positions);lines=[];native=''
    try:
        with pymupdf.open(page['source_path']) as document:
            if type(page['page']) is not int or not 1<=page['page']<=len(document):return []
            for block in document[page['page']-1].get_text('rawdict')['blocks']:
                for line in block.get('lines',[]):
                    chars=[c for span in line['spans'] for c in span['chars'] if not c['c'].isspace()]
                    if not chars:continue
                    start=len(native);native+=''.join(c['c'] for c in chars)
                    lines.append({'a':start,'b':len(native),'text':''.join(c['c'] for c in chars),
                                  'first_bbox_pt':list(chars[0]['bbox'])})
    except (OSError,ValueError,RuntimeError,KeyError,TypeError):return []
    if native!=compact:return []
    results=[]
    for i,line in enumerate(lines):
        if not line['text'].startswith('•'):continue
        j=i+1
        while j<len(lines) and not lines[j]['text'].startswith('•') and lines[j]['text'] not in {
                '技术指标及基本参数','技术指标','基本参数','标准配置'}:j+=1
        start=positions[line['a']+1];end=positions[lines[j-1]['b']-1]+1
        following_start=positions[lines[j]['a']] if j<len(lines) else len(raw)
        following_end=positions[lines[j]['b']-1]+1 if j<len(lines) else len(raw)
        peer=j<len(lines) and lines[j]['text'].startswith('•')
        results.append({'start':start,'end':end,'quote':raw[start:end],
            'declaration_start':positions[line['a']],
            'following_boundary':{'span':[following_start,following_end],
                'text':raw[following_start:following_end],
                'kind':'native_pdf_peer_bullet' if peer else 'unproven_peer_boundary'},
            'native_peer_geometry':{'bullet_bbox_pt':line['first_bbox_pt'],
                'next_bullet_bbox_pt':lines[j]['first_bbox_pt'] if peer else None,
                'native_and_local_page_compact_text_exact':True}})
    return results


def _rule_statements(rule,page):
    return (_native_peer_statements(page) if rule=='usb_external_storage_and_experiment_data_transfer'
            else _statements(page['text']))


def _peer_optional_parent_scope(page,current):
    """Only a complete concrete rack-list sentence scopes its own objects.

    Native bullets close both the list and the new declaration. Only the
    list's exact optional operator is screened; every ancestor remains live.
    """
    raw=page['text'];prefix=raw[:current['declaration_start']]
    if not re.search(r'(?m)^\s*(?:仪器特点|产品特点)\s*[:：]?\s*$',prefix):return None
    geometry=current['native_peer_geometry'];x=geometry['bullet_bbox_pt'][0]
    if current['following_boundary']['kind']!='native_pdf_peer_bullet':return None
    if abs(x-geometry['next_bullet_bbox_pt'][0])>0.1:return None
    screened=list(prefix);proofs=[]
    for previous in _native_peer_statements(page):
        if previous['end']>current['declaration_start']:continue
        text=_syntax(previous['quote'])
        match=re.fullmatch(r'根据用户的要求可选配(?P<items>[^:：。；;]+)等',text)
        if not match:continue
        items=match['items'].split('、')
        if (len(items)<2 or any(not _LOCAL_RACK_ITEM.fullmatch(item)
                               for item in items) or len(set(items))!=len(items)):continue
        close=previous['following_boundary'];g=previous['native_peer_geometry']
        if (close['kind']!='native_pdf_peer_bullet' or close['span'][0]!=current['declaration_start'] or abs(g['bullet_bbox_pt'][0]-x)>0.1
                or abs(g['next_bullet_bbox_pt'][0]-x)>0.1):continue
        atoms=_atom_spans(raw,previous,items+['可选配'])
        if atoms is None:continue
        operator=atoms[-1];a,b=operator['span'];screened[a:b]=' '*(b-a)
        proofs.append({'kind':'closed_peer_optional_accessory_list',
            'source_span':[previous['start'],previous['end']],'raw_quote':previous['quote'],
            'complete_declaration_span':[previous['declaration_start'],previous['end']],
            'all_original_optional_items':[{**atom,'role':'optional_accessory'} for atom in atoms[:-1]],
            'optional_operator_source_span':operator['span'],'optional_operator_raw_quote':operator['raw_quote'],
            'explicit_list_terminator':'等','following_boundary':close,'native_peer_geometry':g,
            'does_not_reset_parent_scope':True,'does_not_make_accessories_standard_or_supplied':True})
    return ''.join(screened),proofs


def _model_context(page,all_pages):
    same=[p for p in all_pages if p.get('source_file')==page.get('source_file')
          and p.get('source_path')==page.get('source_path') and p.get('source_sha256')==page.get('source_sha256')
          and p.get('device_seq')==page.get('device_seq') and p.get('kind')=='confirm'
          and _page_receipt(p) is not None]
    # Exact duplicates in a caller's list do not create extra model evidence.
    unique={(_sha(p['text']),p['page']):p for p in same};same=list(unique.values())
    models=[]
    for original in same:
        for m in _MODEL.finditer(original['text']):
            models.append({'page':original['page'],'source_span':list(m.span()),'raw_quote':m[0],
                           'page_text_sha256':_sha(original['text'])})
    if len(models)!=1:return None
    inherited=None
    if models[0]['page']!=page['page']:
        if page['page']!=2 or models[0]['page']!=1:return None
        previous=[p for p in same if p['page']==1]
        if len(previous)!=1:return None
        current_numbers=re.findall(r'(?m)^\s*(\d+)[、.．]',page['text'])
        previous_numbers=re.findall(r'(?m)^\s*(\d+)[、.．]',previous[0]['text'])
        if not current_numbers or not previous_numbers or int(current_numbers[0])!=int(previous_numbers[-1])+1:return None
        # A later optional/negative parent heading on page1 continues across
        # the physical break. Number continuity or a page2 technical heading
        # cannot reset it. This narrow checkpoint conservatively screens the
        # entire prior page and retains it for independent replay/audit.
        parent=previous[0]['text']
        if _unsafe_scope(parent):return None
        inherited={'page':1,'span':[0,len(parent)],'text':parent,'text_sha256':_sha(parent),
                   'local_source_page_receipt':_page_receipt(previous[0])}
    return {'source_model_declaration':models[0],'not_project_model_confirmation':True,
            'same_original_document_identity_only':True,
            **({'inherited_parent_scope':inherited} if inherited else {})}


def _graph(rule,quote):
    text=_syntax(quote);body=None;extra={};conditions=[]
    if rule=='single_module_sensor':
        m=re.fullmatch(r'(?:采用|具有|具备)(?:至高性能的)?单模块传感器(?P<parameters>\(量程(?P<range>\d+(?:\.\d+)?)g,(?P<read>\d+(?:\.\d+)?)mg\))?(?P<extra>确保称量结果的准确性,创新的悬挂式秤盘,通过降低热量对称量单元产生的影响)?',text)
        if not m:return None
        graph={'object':'传感器','architecture':'单模块','polarity':'positive'}
        if m['parameters']:
            graph['actual_parameters']={'range_g':m['range'],'unlabelled_mass_value_mg':m['read']}
        body='单模块传感器'+(m['parameters'] or '')
        extra={'whole_source_explanation':m['extra'] or '', 'source_description_high_performance':'至高性能' in text}
        atoms=['单模块传感器']+(['量程'+m['range']+'g',m['read']+'mg'] if m['parameters'] else [])
    elif rule=='suspended_weighing_pan':
        sensor=_graph('single_module_sensor',quote)
        if (sensor is None or not sensor['graph'].get('actual_parameters')
                or not sensor['source_extra'].get('whole_source_explanation')):return None
        # The original complete sensor declaration explicitly names the pan.
        # Its mass/range tokens remain sensor facts, never pan capacity/readability.
        graph={'object':'秤盘','support_structure':'悬挂式',
               'explicit_source_phrase':'创新的悬挂式秤盘',
               'no_pan_mass_capacity_or_readability_inference':True,
               'sensor_parameters_do_not_belong_to_pan':True}
        extra={'complete_original_sensor_graph':sensor['graph'],
               'complete_original_source_extras':sensor['source_extra'],
               'complete_raw_declaration_preserved':True}
        body='秤盘：悬挂式'
        atoms=sensor['atoms']+['创新的悬挂式秤盘','通过降低热量对称量单元产生的影响']
    elif rule=='level_control_system':
        if text!='水平控制系统:当仪器不处于水平状态时,及时提醒操作人员,确保准确的测定结果':return None
        graph={'object':'水平控制系统','condition':'当仪器不处于水平状态时','action':'及时提醒操作人员','purpose':'确保准确的测定结果'}
        conditions=[graph['condition']];body=quote.rstrip('；;。')
        atoms=['水平控制系统',graph['condition'],graph['action'],graph['purpose']]
    elif rule=='sealed_rear_sensor_all_effects':
        m=re.fullmatch(r'采用(?P<extra>高分辨率)?封闭的后置式传感器,便于传感器散热,实现称量稳定,也能防止样品进入天平内部',text)
        if not m:return None
        graph={'object':'传感器','attributes':['封闭','后置式'],
               'effects':[{'predicate':'便于','object':'传感器散热'}, {'predicate':'实现','object':'称量稳定'},
                          {'predicate':'也能防止','object':'样品进入天平内部'}]}
        extra={'resolution_description':m['extra'] or '', 'no_numeric_resolution_inferred':True}
        # Keep the actual predicate strength while dropping only the separately
        # affirmative extra adjective. C must review this staged rule before use.
        body='采用封闭的后置式传感器，便于传感器散热，实现称量稳定，防止样品进入天平内部'
        atoms=['封闭','后置式传感器','便于传感器散热','实现称量稳定','也能防止样品进入天平内部']
    elif rule=='corrosion_housing_and_protection':
        m=re.fullmatch(r'(?P<extra>全金属)?外壳,防止刺激性化学物质对传感器的影响,耐腐蚀',text)
        if not m:return None
        graph={'object':'外壳','property':'耐腐蚀','protected_object':'传感器',
               'hazard':'刺激性化学物质','effect':'防止刺激性化学物质对传感器的影响'}
        extra={'material':m['extra'] or '', 'corrosion_inferred_from_material':False}
        body='耐腐蚀外壳，防止刺激性化学物质对传感器的影响'
        atoms=['外壳','防止刺激性化学物质对传感器的影响','耐腐蚀']
    elif rule=='typed_ports_and_data_operations':
        m=re.fullmatch(r'数据传输接口:(?P<a>[1-9]\d*)个A型USB接口,(?P<b>[1-9]\d*)个B型USB接口,(?P<e>[1-9]\d*)个以太网接口,支持数据导出及网络连接',text)
        if not m:return None
        graph={'object':'数据传输接口','ports':[{'type':'A型USB','count':int(m['a'])}, {'type':'B型USB','count':int(m['b'])}, {'type':'以太网','count':int(m['e'])}],
               'operations':['数据导出','网络连接'],'no_supply_or_price_inference':True}
        body=quote.rstrip('。；;')
        atoms=[m['a']+'个A型USB接口',m['b']+'个B型USB接口',m['e']+'个以太网接口','数据导出','网络连接']
    elif rule=='realtime_measurement_curve':
        if text!='实时测定曲线:通过实时的图形化界面显示测量过程':return None
        graph={'object':'实时测定曲线','mechanism':'实时的图形化界面','predicate':'显示','target':'测量过程'}
        body=quote.rstrip('。；;');atoms=['实时测定曲线','实时的图形化界面','显示测量过程']
    elif rule=='moisture_control_chart':
        if text!='控制图表:显示样品水分含量的变化趋势':return None
        graph={'object':'控制图表','predicate':'显示','target':'样品水分含量','property':'变化趋势'}
        body=quote.rstrip('。；;');atoms=['控制图表','显示样品水分含量的变化趋势']
    elif rule=='rapid_final_moisture_prediction':
        m=re.fullmatch(r'内置快速预测功能,可在(?P<low>\d+(?:\.\d+)?)(?P<sep>-)(?P<high>\d+(?:\.\d+)?)分钟内快速预测出样品的最终水(?P<spelling>[份分])结果',text)
        if not m or not 0<float(m['low'])<=float(m['high']):return None
        source_object='最终水'+m['spelling']+'结果'
        graph={'object':'内置快速预测功能','predicate':'快速预测出','target':'样品的'+source_object,
               'actual_prediction_time_minutes':{'low':m['low'],'high':m['high'],'source_separator':m['sep']},
               'orthographic_binding':{'source':'水'+m['spelling'],'request':'水分',
                 'domain':'final_sample_water_content','exact_complete_frame_only':True}}
        body=quote.rstrip('。；;')
        atoms=['内置快速预测功能','可在'+m['low']+m['sep']+m['high']+'分钟内','快速预测出样品的'+source_object]
    elif rule=='language_selection_with_chinese':
        if text!='具有多种语言选择,其中包括了中文':return None
        graph={'object':'语言选择','cardinality':'多种','explicit_included_member':'中文',
               'no_other_language_or_count_inference':True}
        body=quote.rstrip('。；;');atoms=['具有多种语言选择','其中包括了中文']
    elif rule=='catalytic_furnace_removal_and_both_reductions':
        m=re.fullmatch(r'内置(?P<optimization>经优化的)?催化裂解炉,可在较低温度下有效去除烃类物质,(?P<magnitude>极大地)?降低(?P<aspect>了)?功耗和热输出',text)
        if not m:return None
        graph={'object':'催化裂解炉','installation':'内置',
               'removal':{'predicate':'有效去除','target':'烃类物质','operating_condition':'较低温度下'},
               'reductions':{'predicate':'降低','targets':['功耗','热输出']}}
        extra={'optimization_description':m['optimization'] or '',
               'reduction_magnitude_description':m['magnitude'] or '',
               'reduction_aspect_word':m['aspect'] or '',
               'no_numeric_temperature_power_or_performance_value_inferred':True}
        body='内置催化裂解炉，可在较低温度下有效去除烃类物质，降低功耗和热输出'
        conditions=['较低温度下']
        atoms=['内置','催化裂解炉','较低温度下','有效去除烃类物质','降低'+(m['aspect'] or '')+'功耗和热输出']
    elif rule=='touchscreen_size_language_color_and_input':
        m=re.fullmatch(r'(?P<size>\d+(?:\.\d+)?)英寸中文彩色智能触摸屏',text)
        if not m or Decimal(m['size'])<=0:return None
        graph={'object':'触摸屏','actual_size':{'value':m['size'],'unit':'英寸'},
               'explicit_language':'中文','explicit_color':'彩色','source_description':'智能',
               'input':'触摸','no_LCD_OLED_resolution_or_supply_quantity_inferred':True}
        body=quote.rstrip('。；;');atoms=[m['size']+'英寸','中文','彩色','智能','触摸屏']
    elif rule=='usb_external_storage_and_experiment_data_transfer':
        if text!='具USB接口,支持外接U盘存储及传输实验数据':return None
        graph={'object':'USB接口','explicit_type':'USB','external_receiver':'U盘',
               'support_predicate':'支持','operations':['存储','传输'],'data_object':'实验数据',
               'data_export_entailment':'instrument_experiment_data_to_external_U_disk',
               'no_U_disk_cable_module_accessory_supply_or_price_inferred':True}
        body='具USB接口，可导出数据'
        atoms=['具USB接口','支持外接U盘','存储及传输实验数据']
    else:return None
    return {'graph':graph,'source_extra':extra,'conditions':conditions,'body':body,'atoms':atoms}


def _atom_spans(raw,statement,atoms):
    positions=[i for i in range(statement['start'],statement['end']) if not raw[i].isspace()]
    compact=''.join(raw[i] for i in positions);result=[]
    for atom in atoms:
        hits=list(re.finditer(re.escape(re.sub(r'\s+','',atom)),compact))
        if len(hits)!=1:return None
        hit=hits[0];span=[positions[hit.start()],positions[hit.end()-1]+1]
        result.append({'atom':atom,'span':span,'raw_quote':raw[span[0]:span[1]]})
    return result


def _function_parent_scope(raw,current):
    """Disambiguate one fully closed earlier positive activation definition.

    No headings or negative/optional text are reset. Only the exact original
    trigger span inside the already recognized complete level-system graph is
    screened, with the whole declaration and next boundary retained for replay.
    """
    prefix=raw[:current['declaration_start']]
    screened=list(prefix);proofs=[]
    for previous in _statements(raw):
        close=previous['following_boundary']
        if (previous['end']>current['declaration_start'] or not close['text']
                or close['span'][0]>current['declaration_start']):continue
        graph=_graph('level_control_system',previous['quote'])
        if graph is None:continue
        atoms=_atom_spans(raw,previous,graph['conditions'])
        if atoms is None:continue
        for atom in atoms:
            a,b=atom['span']
            if b>len(prefix):continue
            screened[a:b]=' '*(b-a)
            proofs.append({'kind':'previous_closed_positive_activation_definition',
                'source_span':[previous['start'],previous['end']],'raw_quote':previous['quote'],
                'following_boundary':close,'activation_source_span':atom['span'],
                'activation_raw_quote':atom['raw_quote'],'type':'activation_trigger',
                'does_not_reset_parent_scope':True})
    return ''.join(screened),proofs


def named_property_candidates(requirement,page,*,all_pages=None):
    request=_request(requirement)
    if request is None:return []
    all_pages=list(all_pages) if all_pages is not None else [page]
    authority=_authority(page,all_pages)
    if authority is None:return []
    if isinstance(requirement,dict) and requirement.get('device_seq') is not None:
        if type(requirement['device_seq']) is not int or requirement['device_seq']!=page['device_seq']:return []
    model=_model_context(page,all_pages)
    if model is None:return []
    rule,req=request;raw=page['text'];claims=[]
    if _LIMITED_PARENT.search(model.get('inherited_parent_scope',{}).get('text','')):return []
    # Multiple related declarations require reconciliation even when only one
    # matches the positive grammar. A later negation cannot be ignored.
    marker={'single_module_sensor':r'单模块传感器','suspended_weighing_pan':r'秤盘','level_control_system':r'水平控制系统',
            'sealed_rear_sensor_all_effects':r'后置式传感器',
            'corrosion_housing_and_protection':r'化学物质|耐腐蚀',
            'typed_ports_and_data_operations':r'数据传输接口',
            'realtime_measurement_curve':r'实时测定曲线',
            'moisture_control_chart':r'控制图表',
            'rapid_final_moisture_prediction':r'预测',
            'language_selection_with_chinese':r'语言选择',
            'catalytic_furnace_removal_and_both_reductions':r'催化裂解炉',
            'touchscreen_size_language_color_and_input':r'英寸[^\n。；;]*触摸屏',
            'usb_external_storage_and_experiment_data_transfer':r'USB'}[rule]
    related=[];seen=set()
    for other in all_pages:
        if other.get('device_seq')!=page['device_seq'] or _authority(other,all_pages) is None:continue
        # An explicit document-wide qualification also constrains earlier
        # closed items. A peer field or physical page break cannot reset it.
        if (all(other.get(k)==page.get(k) for k in ('source_file','source_path','source_sha256'))
                and explicit_document_scope_limits(other['text'])):return []
        key=tuple(other.get(k) for k in _IDENTITY)+(_sha(other['text']),)
        if key in seen:continue
        seen.add(key)
        statements=_rule_statements(rule,other)
        related.extend((other,stmt) for stmt in statements if re.search(marker,_key(stmt['quote'])))
        if rule in {'usb_external_storage_and_experiment_data_transfer','suspended_weighing_pan'}:
            # An unbound/last/non-bullet denial is still a related assertion;
            # native parsing must not quietly hide a second USB occurrence.
            bound=sum(len(re.findall(marker,_key(stmt['quote']))) for stmt in statements)
            if len(re.findall(marker,_key(other['text'])))!=bound:
                related.append((other,{'quote':'unbound related declaration'}))
    if len(related)!=1:return []
    for stmt in _rule_statements(rule,page):
        graph=_graph(rule,stmt['quote'])
        if graph is None:continue
        numeric_entailment=None
        if rule=='touchscreen_size_language_color_and_input':
            minimum=re.fullmatch(r'不低于(\d+(?:\.\d+)?)英寸中文彩色智能触摸屏',_syntax(req))
            if minimum is None or Decimal(minimum[1])<=0:continue
            actual=graph['graph']['actual_size']['value']
            if Decimal(actual)<Decimal(minimum[1]):continue
            numeric_entailment={'property':'触摸屏尺寸','source_value':actual,
                'source_unit':'英寸','requirement_lower_bound':minimum[1],
                'operator':'>=','actual_value_and_source_unit_retained_in_public_body':True}
        # These two request grammars ask only whether the named component or
        # system exists. Actual ranges/mass tokens and the system's activation
        # trigger remain in the full source graph, without being misdescribed
        # as requested measurements or an only-if existence restriction.
        if rule in {'single_module_sensor','level_control_system','suspended_weighing_pan'}:
            graph['body']=req
        lexical_projection=None
        if rule in {'realtime_measurement_curve','moisture_control_chart','language_selection_with_chinese'}:
            lexical_projection={'type':'same_complete_nonnumeric_function',
                'source_graph':graph['graph'],'source_body_before_projection':graph['body'],
                'focused_body':req,'complete_requested_atoms_AND_verified':True,
                'raw_words_and_all_source_properties_preserved':True,
                'no_values_units_conditions_objects_or_predicate_strength_changed':True}
            graph['body']=req
        # This exact typed trigger is a retained applicability condition, not
        # a denial that the system exists. All other negative words still fail.
        screened=stmt['quote']
        for condition in graph['conditions']:
            screened=screened.replace(condition,'')
        parent=raw[:stmt['declaration_start']];parent_disambiguations=[]
        if rule=='usb_external_storage_and_experiment_data_transfer':
            peer_scope=_peer_optional_parent_scope(page,stmt)
            if peer_scope is None:continue
            parent,parent_disambiguations=peer_scope
        elif rule in _FUNCTION_RULES:
            parent,parent_disambiguations=_function_parent_scope(raw,stmt)
        # Explicit example/typical/applicability headings constrain components
        # as well as functions; a rule family must not bypass parent scope.
        if _LIMITED_PARENT.search(parent):continue
        if rule=='suspended_weighing_pan':
            inherited=model.get('inherited_parent_scope',{}).get('text','')
            if _PAN_PARENT.search(re.sub(r'[ \t]+','',parent+'\n'+inherited)):continue
        if _unsafe_scope(parent) or _unsafe_scope(screened):continue
        atoms=_atom_spans(raw,stmt,graph['atoms'])
        if atoms is None:continue
        offset=authority['physical_text_offset']
        proof={'protocol':'named_source_property_v1','rule':rule,
            **{k:page.get(k) for k in _IDENTITY},'page_text_sha256':_sha(raw),
            'physical_page_text_sha256':authority['physical_page_text_sha256'],
            'source_span_basis':authority['basis'],'source_span':[stmt['start'],stmt['end']],
            'physical_source_span':[offset+stmt['start'],offset+stmt['end']],
            'raw_quote':stmt['quote'],'complete_declaration_span':[stmt['declaration_start'],stmt['end']],
            'claimed_body':graph['body'],'requirement_key':_key(req),
            'parent_context':{'span':[0,stmt['declaration_start']],'text':raw[:stmt['declaration_start']],
                              'text_sha256':_sha(raw[:stmt['declaration_start']])},
            'parent_scope_disambiguations':parent_disambiguations,
            'following_boundary':stmt['following_boundary'],'source_model_context':model,
            **({'native_peer_geometry':stmt['native_peer_geometry']} if 'native_peer_geometry' in stmt else {}),
            'property_graph':graph['graph'],'source_extra':graph['source_extra'],
            **({'typed_numeric_entailment':numeric_entailment} if numeric_entailment else {}),
            'all_source_conditions_retained':graph['conditions'],'requested_atom_AND_links':atoms,
            'condition_source_spans':[atom for atom in atoms if atom['atom'] in graph['conditions']],
            'condition_semantics':([{'text':condition,'type':'activation_trigger',
                                    'does_not_limit_named_system_existence':True}
                                   for condition in graph['conditions']]
                                  if rule=='level_control_system' else
                                  [{'text':condition,'type':'operating_condition',
                                    'retained_in_public_body':condition in graph['body']}
                                   for condition in graph['conditions']]),
            'public_body_projection':('requested_pan_attribute_only' if rule=='suspended_weighing_pan' else 'named_existence_only' if rule in
                {'single_module_sensor','level_control_system'} else 'complete_requested_property_graph'),
            'public_projection_type':('typed_suspended_pan_attribute' if rule=='suspended_weighing_pan' else 'named_component_exists' if rule in
                {'single_module_sensor','level_control_system'} else
                'complete_nonnumeric_function_lexical_projection' if lexical_projection else
                'complete_requested_property_graph'),
            **({'typed_projection':lexical_projection} if lexical_projection else {}),
            'no_keyword_ratio_or_missing_predicate_inference':True,
            'authority_receipt':authority['local']}
        claims.append({**page,'text':graph['body'],'context_score':110,'literal_clause_match':True,
                        _KEY:LocalNamedPropertyReceipt(_json(proof),_TOKEN)})
    return claims if len(claims)==1 else []


def named_property_receipt(candidate):
    if not isinstance(candidate,dict):return None
    receipt=candidate.get(_KEY)
    if not isinstance(receipt,LocalNamedPropertyReceipt):return None
    try:
        proof=receipt.metadata()
        if (proof.get('protocol')!='named_source_property_v1' or candidate.get('text')!=proof.get('claimed_body')
                or any(candidate.get(k)!=proof.get(k) for k in _IDENTITY) or not _local_source_valid(candidate)):
            return None
        if proof['source_span_basis']=='verified_offered_column_text':
            if not _column({**candidate,'text':proof['authority_receipt']['text']}):return None
            if candidate['_verified_offered_column_receipt'].metadata()!=proof['authority_receipt']:return None
        else:
            if candidate.get('_projection_source_page') or any(k in candidate for k in _COLUMN_KEYS):return None
            local=candidate.get('_local_source_page_receipt')
            if not isinstance(local,LocalSourcePageReceipt) or local.metadata()!=proof['authority_receipt']:return None
        return proof
    except (KeyError,ValueError,TypeError,OSError,RuntimeError):return None


def replay_named_property(requirement,pages,proof,body):
    if not isinstance(proof,dict) or proof.get('protocol')!='named_source_property_v1' or body!=proof.get('claimed_body'):return False
    pages=list(pages)
    if proof.get('rule')=='suspended_weighing_pan':
        try:expected=_json(proof)
        except (TypeError,ValueError):return False
        return sum(_json(named_property_receipt(c))==expected for page in pages
                   for c in named_property_candidates(requirement,page,all_pages=pages))==1
    return sum(named_property_receipt(c)==proof for page in pages
               for c in named_property_candidates(requirement,page,all_pages=pages))==1
