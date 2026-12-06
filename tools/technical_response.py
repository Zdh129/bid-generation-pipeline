"""从实际证明文本抽取同条款投标参数；不读取对照答案，不执行OCR。"""
from __future__ import annotations

import re
import hashlib
import json
import unicodedata
from decimal import Decimal
from source_claims import field_claim_candidates, source_claim_receipt as _field_claim_receipt, _page_receipt as _local_page_receipt
from explicit_document_scope import explicit_document_scope_limits
from source_features import feature_claim_candidates, source_feature_receipt
from source_field_projection import field_projection_receipt
from source_statements import statement_claim_candidates,statement_claim_receipt
from named_properties import named_property_candidates,named_property_receipt
from mass_measurement_ranges import _parse as parse_mass_measurement_range
from source_table_configuration import table_configuration_candidates,table_configuration_receipt
from source_native_package_property import native_package_property_candidates,native_package_property_receipt
from source_multi_declarations import multi_declaration_candidates,multi_declaration_receipt
from sensitivity_scalar import sensitivity_scalar_candidates,sensitivity_scalar_receipt
from complete_statement_scalar import complete_statement_candidates,complete_statement_receipt
from structural_materials import structural_material_candidates,structural_material_receipt
from source_fact_matching import source_fact_match_candidates,source_fact_match_receipt
from inventory_fact_matching import inventory_match_candidates,inventory_match_receipt

PENDING = "【待确认】"
VERIFIED = {"auto_passed", "human_verified", "verified", "approved"}
NEGATING_PREDICATE = r'(?:不(?!(?:低于|高于|超过|小于|大于|少于|多于|锈))|未|没|无法)'


def source_claim_receipt(candidate: dict) -> dict | None:
    return (_field_claim_receipt(candidate) or source_feature_receipt(candidate)
            or field_projection_receipt(candidate) or statement_claim_receipt(candidate)
            or named_property_receipt(candidate) or table_configuration_receipt(candidate)
            or native_package_property_receipt(candidate) or multi_declaration_receipt(candidate)
            or sensitivity_scalar_receipt(candidate) or complete_statement_receipt(candidate) or structural_material_receipt(candidate) or source_fact_match_receipt(candidate) or inventory_match_receipt(candidate))


def bind_document_scope_candidates(candidates, pages):
    """Loader-issued whole source pages only; external scope flags are discarded."""
    originals=[p for p in pages if isinstance(p,dict) and _local_page_receipt(p)]
    result=[]
    for value in candidates:
        candidate={k:v for k,v in value.items() if k!='_verified_document_scope_pages'}
        related=[p for p in originals if p.get('file')==candidate.get('file')
            and p.get('source_sha256')==candidate.get('source_sha256')
            and all(candidate.get(k) is None or candidate.get(k)==p.get(k)
                    for k in ('source_file','source_path','device_seq'))]
        if any(p.get('page')==candidate.get('page') for p in related):
            candidate['_verified_document_scope_pages']=tuple(related)
        result.append(candidate)
    return result


def _local_document_scope_pages(candidate):
    pages=candidate.get('_verified_document_scope_pages')
    if not isinstance(pages,(list,tuple)):return []
    return [p for p in pages if isinstance(p,dict) and _local_page_receipt(p)
        and p.get('file')==candidate.get('file') and p.get('source_sha256')==candidate.get('source_sha256')
        and all(candidate.get(k) is None or candidate.get(k)==p.get(k)
                for k in ('source_file','source_path','device_seq'))]


class VerifiedConfigurationReceipt(str):
    """由完整正向配置清单构造的运行时凭证，不能从普通JSON标志继承。"""
    def metadata(self) -> dict:
        return json.loads(self)


class VerifiedPageChainReceipt(str):
    """同设备、同SHA、相邻物理页的显式连续性，普通JSON不能签发。"""
    def metadata(self) -> dict:
        return json.loads(self)


def _configuration_heading():
    return re.compile(r'^\s*(?:(?:[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[、.]?)\s*)?'
                      r'(?:(?:仪器|主要|标准|基本))?(?:基本配置|配置清单|配置要求|配置)\s*[:：]?\s*$')


def _page_part(page, start, end):
    return {**{key:page.get(key) for key in ('file','source_file','source_sha256','source_path','page')},
            'text':page['text'][start:end],'span':[start,end],
            'page_text_sha256':hashlib.sha256(page['text'].encode()).hexdigest()}


def _excluded_statement_parent(context: str) -> bool:
    """父标题/以下范围的选配或不供货限定不可在跨页切句时丢掉。"""
    excluded=re.compile(r'可选|选配|另购|'+NEGATING_PREDICATE)
    for line in context.splitlines():
        value=line.strip()
        if illustrative_parent_scope(value):
            return True
        heading=value.endswith(('：',':')) or bool(re.match(r'^[一二三四五六七八九十]+[、.]',value))
        inherited=bool(re.search(r'以下|下列|本页|本节|本章|本部分|本组',value))
        absent=(re.search(r'无(?:该|此|任何|以下|下列|上述|本页|本节)',value)
                or re.search(r'无\s*[：:;；。]?$',value))
        if (excluded.search(value) or absent) and (heading or inherited):
            return True
    return False


def link_adjacent_source_pages(pages: list[dict], device_seq: int) -> list[dict]:
    """只签发明确层级编号续项或LCD等未闭合显示屏术语，不猜测普通跨页语义。"""
    result=[dict(page) for page in pages];by_file={}
    for page in result:
        page.setdefault('device_seq',device_seq)
        if (page.get('_projection_source_page') or page.get('offered_column')
                or page.get('device_seq')!=device_seq
                or page.get('verification_status') not in VERIFIED or page.get('needs_review') is not False
                or page.get('kind') not in {'confirm','brochure'} or '偏离' in str(page.get('file',''))):continue
        identity=tuple(page.get(key) for key in ('file','source_file','source_sha256','source_path','kind'))
        if not all(identity) or not re.fullmatch(r'[a-f0-9]{64}',identity[2]):continue
        by_file.setdefault(identity,[]).append(page)
    def serial(line):
        match=re.match(r'^\s*★?\s*(\d+(?:\.\d+)*)(?:[、.．](?!\d)|[ \t]+)',line)
        return tuple(map(int,match[1].split('.'))) if match else None
    for group in by_file.values():
        numbers=[page.get('page') for page in group]
        if any(not isinstance(n,int) or isinstance(n,bool) or n<1 for n in numbers) or len(numbers)!=len(set(numbers)):continue
        ordered=sorted(group,key=lambda page:page['page'])
        for previous,current in zip(ordered,ordered[1:]):
            if current['page']!=previous['page']+1:continue
            left=[m for m in re.finditer(r'[^\n]+',previous['text']) if m[0].strip()]
            right=[m for m in re.finditer(r'[^\n]+',current['text']) if m[0].strip()]
            if not left or not right:continue
            common={'device_seq':device_seq,'identity':{key:current.get(key) for key in
                ('file','source_file','source_sha256','source_path','kind')},
                'previous_page':previous['page'],'current_page':current['page'],
                'previous_text':previous['text'],'current_text_sha256':hashlib.sha256(current['text'].encode()).hexdigest()}
            active=None
            for index,line in enumerate(left):
                value=line[0].strip()
                if _configuration_heading().fullmatch(value):active=index
                elif active is not None and (re.match(r'^[一二三四五六七八九十]+[、.]',value)
                     or re.search(r'可选配置|选配清单|公司名称|签字|盖章|^日期|有限公司',value)):
                    active=None
            if active is not None:
                heading=left[active];tail=previous['text'][heading.start():]
                first=serial(right[0][0]);last=serial(left[-1][0])
                terminal_heading=active==len(left)-1 and first==(1,)
                numbered=(last and len(last)>1 and first and first[:-1]==last[:-1] and first[-1]==last[-1]+1)
                parent_prefix=serial(heading[0])
                if numbered and parent_prefix and first[:-1]!=parent_prefix: numbered=False
                if ((terminal_heading or numbered)
                        and not any(illustrative_parent_scope(line) for line in previous['text'].splitlines())
                        and not re.search(r'可选|选配|另购|不提供|未提供|不含|不配|没有',tail)):
                    proof={**common,'kind':'configuration_continuation','rule':'terminal_header_then_item1' if terminal_heading else 'consecutive_hierarchical_items',
                           'header_span':[heading.start(),heading.end()],
                           'parts':[_page_part(previous,heading.start(),len(previous['text'])),_page_part(current,0,len(current['text']))]}
                    current['_inherited_configuration_receipt']=VerifiedPageChainReceipt(json.dumps(proof,ensure_ascii=False,sort_keys=True))
            # 显式术语在页边界被断开；没有句末分隔、没有新编号，也没有任选/否定范围。
            ending=left[-1][0].strip();beginning=right[0][0].strip()
            if (re.search(r'(?:LCD|LED|TFT|OLED)$',ending) and re.match(r'^(?:显示屏|屏幕)',beginning)
                    and not re.search(r'可选|选配|另购|不提供|未提供|不含|不配|没有',ending+beginning)):
                start=next((line.start() for line in reversed(left) if serial(line[0])),None)
                stop=right[0].end()
                if (start is not None and beginning.endswith(('。','；',';'))
                        and not _excluded_statement_parent(previous['text'][:start])):
                    parts=[_page_part(previous,start,len(previous['text'])),_page_part(current,right[0].start(),stop)]
                    text='\n'.join(part['text'] for part in parts)
                    parent=previous['text'][:start]
                    proof={**common,'kind':'statement_continuation','parts':parts,'text':text,
                           'text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                           'inherited_context':{'page':previous['page'],'span':[0,start],'text':parent,
                               'text_sha256':hashlib.sha256(parent.encode()).hexdigest()}}
                    result.append({**previous,'text':text,'_page_chain_source_text':text,
                        '_verified_page_chain_receipt':VerifiedPageChainReceipt(json.dumps(proof,ensure_ascii=False,sort_keys=True))})
    return result


def page_chain_receipt(candidate):
    receipt=candidate.get('_verified_page_chain_receipt')
    if not isinstance(receipt,VerifiedPageChainReceipt):return None
    try:
        proof=receipt.metadata();text=candidate['_page_chain_source_text']
        parent=proof['inherited_context']
        same=all(candidate.get(key)==proof['identity'][key] for key in ('file','source_file','source_sha256','source_path','kind'))
        joined='\n'.join(part['text'] for part in proof['parts'])
        if (same and proof['kind']=='statement_continuation' and text==joined==proof['text']
            and candidate['page']==proof['previous_page'] and proof['current_page']==proof['previous_page']+1
            and parent['page']==proof['previous_page'] and parent['span']==[0,proof['parts'][0]['span'][0]]
            and parent['text']==proof['previous_text'][:parent['span'][1]]
            and hashlib.sha256(parent['text'].encode()).hexdigest()==parent['text_sha256']
            and not _excluded_statement_parent(parent['text'])
            and hashlib.sha256(text.encode()).hexdigest()==proof['text_sha256']
            and normalized(candidate['text']) in normalized(text)):return proof
    except (KeyError,TypeError,ValueError):pass
    return None


def quantity_item(text: str) -> dict | None:
    """仅识别闭合配置数量项；名字、量词与数量分别比较。"""
    text = unicodedata.normalize('NFKC', text or '').strip().rstrip(';；。.')
    prefix = _item_prefix(text)
    if prefix:
        text = text[prefix.end():]
    else:
        hierarchy=re.match(r'^\s*\d+(?:\.\d+)+[ \t]+(?=[\u4e00-\u9fff])',text)
        if hierarchy:text=text[hierarchy.end():]
    name = r'[\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9 /+()_-]{1,40}?'
    amount, unit = r'(?:\d+|一)', r'(?:台|套|个|根|只|支|份|张|条|瓶|包|片|块|件|本)'
    for pattern in (rf'(?P<name>{name})\s*(?P<count>{amount})\s*(?P<unit>{unit})',
                    rf'(?P<count>{amount})\s*(?P<unit>{unit})\s*(?P<name>{name})'):
        match = re.fullmatch(pattern, text)
        if match:
            return {'name':re.sub(r'\s+', '', match['name']),
                    'count':1 if match['count']=='一' else int(match['count']),
                    'unit':match['unit']}
    return None


def configuration_receipt(candidate: dict) -> dict | None:
    receipt = candidate.get('_configuration_quantity_receipt')
    if not isinstance(receipt, VerifiedConfigurationReceipt):
        return None
    try:
        proof = receipt.metadata()
        text = candidate['_configuration_source_text']
        return proof if (all(candidate.get(key)==proof[key] for key in ('file','page','source_sha256','source_path'))
            and candidate['text']==proof['raw_item']
            and hashlib.sha256(text.encode()).hexdigest()==proof['page_text_sha256']
            and text[slice(*proof['item_span'])]==proof['raw_item']
            and text[slice(*proof['header_span'])]==proof['header_text']
            and text[slice(*proof['context_span'])]==proof['context_text']
            and quantity_item(proof['raw_item'])==proof['quantity']) else None
    except (KeyError, TypeError, ValueError):
        return None


def _configuration_candidates(requirement: str, page: dict) -> list[dict]:
    required = quantity_item(requirement)
    if not required or required['count'] < 1:
        return []
    raw = str(page.get('text') or '')
    inherited=None;offset=0
    receipt=page.get('_inherited_configuration_receipt')
    if isinstance(receipt,VerifiedPageChainReceipt):
        try:
            candidate=receipt.metadata()
            if (candidate['kind']=='configuration_continuation' and candidate['current_page']==page['page']
                and candidate['previous_page']+1==page['page']
                and not any(illustrative_parent_scope(line) for line in candidate['previous_text'].splitlines())
                and all(page.get(key)==candidate['identity'][key] for key in ('file','source_file','source_sha256','source_path','kind'))
                and hashlib.sha256(raw.encode()).hexdigest()==candidate['current_text_sha256']):
                inherited=candidate;offset=len(candidate['previous_text'])+1;raw=candidate['previous_text']+'\n'+raw
        except (KeyError,TypeError,ValueError):pass
    heading = _configuration_heading()
    next_heading = re.compile(r'^\s*(?:[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)+\s+).*(?:[:：]|配置)\s*$')
    forbidden = re.compile(r'可选|选配|另购|推荐|不(?!(?:低于|高于|超过|少于|锈))|未|没有|无法|无(?:此|该|需)?配置')
    inherited_scope = re.compile(r'可选配置|选配附件|可选附件|'
        r'(?:以下|下列|本页|本节)[^\n。;；]{0,40}(?:可选|选配|另购|不提供|未提供|不含|不配)|'
        r'配置[^\n。;；]{0,20}(?:不提供|未提供|不含|不配)')
    lines = list(re.finditer(r'[^\n]*(?:\n|$)',raw))
    sections, current = [], None
    for line in lines:
        value = line[0].strip()
        if not value:
            continue
        if heading.fullmatch(value):
            if current:
                sections.append((*current,line.start()))
            current = (line.start(),line.end(),value)
        elif current and (next_heading.match(value) or re.match(r'^\s*[一二三四五六七八九十]+[、.]',value)
                          or re.search(r'可选配置|选配清单',value)):
            sections.append((*current,line.start()));current=None
    if current:
        sections.append((*current,len(raw)))
    result=[]
    for hstart,body_start,header,end in sections:
        # 保留整个叶配置上下文；跨行否定不能因把数量项单独截出而消失。
        context=raw[hstart:end]
        if forbidden.search(context) or inherited_scope.search(raw[:hstart]):
            continue
        body=raw[body_start:end]
        for item_match in re.finditer(r'[^、,，;；。\n]+',body):
            item=item_match[0].strip()
            if not item:
                continue
            quantity=quantity_item(item)
            if not quantity or quantity['name']!=required['name']:
                continue
            start=body_start+item_match.start()+len(item_match[0])-len(item_match[0].lstrip())
            if inherited and start<offset:continue  # 上页项目仍归上页，不在当前页伪造重复来源。
            proof={**{key:page.get(key) for key in ('file','page','source_sha256','source_path')},
                   'raw_item':item,'item_span':[start,start+len(item)],'quantity':quantity,
                   'header_text':raw[hstart:body_start],'header_span':[hstart,body_start],
                   'context_text':context,'context_span':[hstart,end],
                   'page_text_sha256':hashlib.sha256(raw.encode()).hexdigest()}
            if inherited:
                proof.update(context_span_basis='verified_adjacent_page_chain',item_source_span=[start-offset,start-offset+len(item)],
                    header_page=inherited['previous_page'],item_page=page['page'],verified_page_chain=inherited)
            result.append({**page,'text':item,'matched_keys':[required['name']],
                'context_score':100,'literal_clause_match':True,'_configuration_source_text':raw,
                '_configuration_quantity_receipt':VerifiedConfigurationReceipt(json.dumps(proof,ensure_ascii=False,sort_keys=True))})
    return result


class VerifiedOfferedColumnReceipt(str):
    """load_corpus核验后创建的不可变运行时凭证；普通JSON字符串不能放行列角色。"""
    def metadata(self) -> dict:
        return json.loads(self)


def is_verified_offered_column(page: dict) -> bool:
    receipt = page.get('_verified_offered_column_receipt')
    if not isinstance(receipt,VerifiedOfferedColumnReceipt):
        return False
    try:
        data = receipt.metadata()
        return (page.get('offered_column') is True and page.get('source_column') == 'offered'
                and page.get('file') == data['file'] and page.get('page') == data['page']
                and page.get('source_sha256') == data['source_sha256']
                and page.get('source_path') == data['source_path'] and page.get('text') == data['text']
                and hashlib.sha256(page['text'].encode('utf-8')).hexdigest() == data['text_sha256']
                and list(page.get('source_bbox') or []) == data['body_bbox'])
    except (KeyError,TypeError,ValueError):
        return False
FAMILIES = (
    ("真空度", "最大真空度", "极限真空度", "真空压力"),
    ("电源要求", "电源", "输入电源"),
    ("环境温度", "工作环境温度"),
    ("相对湿度", "环境湿度"),
    ("数据储存", "数据存储", "存储容量"),
    ("方法储存", "方法存储", "测定方法储存", "测定方法存储"),
    ("结果储存", "结果存储"),
    ("波长准确度", "波长精度"),
    ("波长重复性", "波长重现性"),
    ("测量范围", "测定范围"),
)
METRICS = ("最大称量值", "最大称量", "可读性", "重复性", "线性误差", "波长准确度", "波长重现性", "波长重复性",
           "流量", "压力", "露点", "容积", "容量", "温度", "湿度", "分辨率", "精度", "电源", "电压", "排污阀", "干燥机",
           "真空度", "真空压力", "转速", "尺寸", "功率", "测量范围", "数据储存", "数据存储", "压缩机")


def measurement_subject(text: str) -> str | None:
    """明确电化学测量对象；不是泛化的近义词或全文语义判断。"""
    if re.search(r'(?<![A-Za-z])pH(?![A-Za-z])',text,re.I):
        return 'ph'
    if re.match(r'^\s*(?:精度|分辨率|测量范围)?\s*[:：]?\s*mV\s*[:：±\d-]',text):
        return 'mv'
    if re.search(r'^(?:测量范围|分辨率|精度)?\s*[:：]?\s*电导率',text):
        return 'conductivity'
    if re.match(r'^\s*(?:温度|TDS|盐度|电阻率|盐度/电阻率)\s*[:：]',text):
        return 'other_measurement'
    return None


def precision_qualifiers(text: str) -> set[tuple[str,str,str]]:
    """相对/绝对只限定明确精度或误差字段；‘相对湿度’不是这个限定语法。"""
    qualifiers=set()
    for clause in re.split(r'[;；。\n]',text):
        for match in re.finditer(r'(相对|绝对)\s*(pH|电位|电压|温度|流量|波长|光度|测量)?\s*(精度|误差|准确度)',clause):
            subject=match[2] or measurement_subject(clause) or ''
            qualifiers.add((match[1],subject.lower(),match[3]))
    return qualifiers


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"^\s*★?\s*\d+(?:\.\d+)*\s*[、.．]\s*", "", text)
    return re.sub(r"\s+", "", text).lower().rstrip(";；。.")


def statement_key(text: str) -> str:
    """完整声明比较只忽略表格分隔排版，不删数值、单位、关系或限定词。"""
    text = normalized(text).replace("+/-", "±")
    return re.sub(r"[:：,，、;；。]", "", text)


def complete_statement_in(requirement: str, offered: str) -> bool:
    # 表格可以调换完整字段的顺序，但每个独立声明都必须全文出现；
    # 不用关键词比例替代缺失的条件，也不移除不等号和数值。
    # 仅在明确字段边界拆分，值内部的比例、列表分隔与单位大小写均保留。
    required_item, actual_item = quantity_item(requirement), quantity_item(offered)
    if required_item and actual_item:
        return required_item == actual_item and required_item['count'] > 0
    clauses = [part for part in presentation_fact_key(requirement).split('␟') if part]
    actual = presentation_fact_key(offered)
    for clause in clauses:
        matches = list(re.finditer(re.escape(clause), actual))
        if not any(not _negated_outside_match(actual, match.start(), match.end()) for match in matches):
            return False
    return bool(clauses)


def _negated_outside_match(text: str, start: int, end: int) -> bool:
    """只查命中事实以外的同字段谓词，不把要求自身的‘不锈钢/无腐蚀’当否定。"""
    left = max((text.rfind(boundary, 0, start) for boundary in ('␟', ';', '。', '\n', ',')), default=-1) + 1
    stops = [position for boundary in ('␟', ';', '。', '\n', ',')
             if (position := text.find(boundary, end)) >= 0]
    right = min(stops) if stops else len(text)
    before, after = text[left:start], text[end:right]
    # 不低于等是边界关系，不是缺失谓词；不锈是材料名的一部分。
    # 其余不/未/没按否定算符保守拦截，而非枚举支持/采用/配备等动词。
    predicate = NEGATING_PREDICATE
    if re.search(predicate, before) or re.search(predicate, after):
        return True
    # ‘无’紧邻目标或作为该字段的独立结论，才是缺失声明。
    # 不从“无油/无腐蚀”等实际技术条件推出缺失。
    return bool(re.search(r'无(?:该|此|任何)?$', before) or re.match(r'^[:：,，、]*(?:为)?无(?:[。;；]|$)', after))


def negated_claim_context(requirement: str, offered: str) -> bool:
    """判断源同字段是否否定本条事实；仅用于阻断自动正向，不推定真实负偏。"""
    actual = presentation_fact_key(offered)
    clauses = [part for part in presentation_fact_key(requirement).split('␟') if part]
    full_matches = [match for clause in clauses for match in re.finditer(re.escape(clause), actual)]
    if full_matches:
        return any(_negated_outside_match(actual, match.start(), match.end()) for match in full_matches)
    # 数值不同仍需防‘未提供流量：200ml/min’被数值通道当作承诺。
    return any(_negated_outside_match(actual, match.start(), match.end())
               for key in query_keys(requirement)
               for match in re.finditer(re.escape(presentation_fact_key(key)), actual))


def illustrative_parent_scope(line: str) -> bool:
    """Only an explicit example heading/scope, not prose about example data."""
    value=unicodedata.normalize('NFKC',line).strip()
    value=re.sub(r'^[★☆]\s*','',value)
    value=re.sub(r'^(?:[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[、.])\s*','',value)
    return bool(re.match(r'^(?:(?:以下|下列|本页|本节|本章|本部分|本组)'
        r'(?:所列|所示|全部|所有)?(?:参数|数据|功能|配置|性能|信息|结果)?'
        r'(?:均|仅|只)?(?:为|是|属于|作为|的)?)?'
        r'(?:示例|样例)(?:参数|数据|功能|配置|性能|信息|结果)?\s*(?=[:：,，;；。]|$)',value))


def source_only_limitations(requirement: str, candidate: dict) -> tuple[list[str], str]:
    """源字段的参考/选配/适用限定不能经旧数值或全文命中路径丢失。

    范围只到命中字段及其父标题；后一个独立配置标题不反向限定前项。
    本函数只阻断自动承诺，不能据此推断实际负偏离。
    """
    raw = str(candidate.get('_source_scope_text') or candidate.get('text') or '')
    value = str(candidate.get('text') or '')
    compact = lambda text: re.sub(r'\s+', '', unicodedata.normalize('NFKC', text))
    chars, positions = [], []
    for index, char in enumerate(raw):
        for normalized_char in unicodedata.normalize('NFKC', char):
            if not normalized_char.isspace():
                chars.append(normalized_char); positions.append(index)
    haystack = ''.join(chars)
    needle = compact(value)
    found = haystack.find(needle) if needle else -1
    if found < 0:
        # 切句可能去掉编号；仅用候选中确有的最长对象名定位原字段。
        for key in sorted(query_keys(requirement), key=len, reverse=True):
            if key in value and (found := haystack.find(compact(key))) >= 0:
                break
    proof=source_claim_receipt(candidate)
    start = (proof['source_span'][0] if proof else
             positions[found] if found >= 0 and found < len(positions) else 0)
    line_start = raw.rfind('\n', 0, start) + 1
    remaining = raw[line_start:]
    # 下一独立物理字段/编号不属于本字段的后置条件。
    end = len(remaining)
    for match in re.finditer(r'\n([^\n]+)', remaining):
        line = match[1].strip()
        condition_line = bool(re.match(r'^(?:测试条件|测量条件|环境条件|适用条件|供货范围)\s*[:：]', line))
        if not condition_line and (_item_prefix(line) or re.match(r'^[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9 /_-]{1,30}\s*[:：]', line)):
            end = match.start(); break
    field = remaining[:end]
    active = []
    for line in raw[:line_start].splitlines():
        stripped = line.strip()
        heading = stripped.endswith(('：', ':')) or bool(re.match(r'^[一二三四五六七八九十]+[、.]', stripped))
        scoped = bool(re.search(r'以下|下列|本页|本节|本章|本部分|本组', stripped))
        title=re.sub(r'^(?:[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[、.．])\s*','',stripped).rstrip(':：').strip()
        required_role=title in {'招标要求','采购要求','需求参数','招标参数','要求值','仅供比较'}
        typical_parent=bool(re.search(r'典型(?:数据|值|参数|性能)',stripped))
        illustrative_parent=illustrative_parent_scope(stripped)
        if (heading or scoped or illustrative_parent) and (_excluded_statement_parent(stripped)
                or re.search(r'仅供参考|不作为供货|非供货|其他型号|其它型号', stripped)
                or required_role or typical_parent or illustrative_parent):
            active.append(stripped)
        # 单独出现“技术参数”等子标题不证明上级排除范围已结束。
    scope = '\n'.join(active + [field])
    req = compact(requirement)
    limitations = []
    own_document_scope=explicit_document_scope_limits(raw)
    for qualification in own_document_scope:
        limitations.append('本物理页明确来源范围：'+qualification['raw_quote'])
    # Later verified pages can withdraw a promise, but never supply a missing
    # positive atom. No caller boolean or JSON context can invent these pages.
    current_page=candidate.get('page')
    for original in _local_document_scope_pages(candidate):
        other_page=original.get('page')
        if type(current_page) is not int or type(other_page) is not int or other_page<current_page:continue
        if other_page==current_page:
            for qualification in explicit_document_scope_limits(original['text']):
                limitations.append('本物理页完整原文明确来源范围：'+qualification['raw_quote'])
            continue
        for qualification in explicit_document_scope_limits(original['text']):
            if qualification['scope_target']=='current_physical_page':continue
            limitations.append('同原件第'+str(other_page)+'页明确来源范围：'+qualification['raw_quote'])
        for original_line in original['text'].splitlines():
            if (re.search(r'不提供|未提供|不支持|不具备|不配备|不配置|不含有|不包含|没有',original_line)
                    and negated_claim_context(requirement,original_line)):
                limitations.append('同原件第'+str(other_page)+'页同对象明确否定：'+original_line)
    marker = re.compile(r'仅供参考|不作为供货(?:承诺)?|非供货|不在供货范围|可选|选配|需另购|另购|其他型号|其它型号|典型(?:值)?')
    for match in marker.finditer(scope):
        if compact(match[0]) not in req:
            limitations.append(match[0])
    # 仅作用于明确的适用条件，保留要求本身已有的相同限定。
    for match in re.finditer(r'(?:仅适用于|只适用于|仅用于|只用于|仅限|限于|仅在)[^\n;；。]*|在[^\n;；。]{1,60}条件下', scope):
        condition = compact(match[0]).rstrip(')）')
        if condition not in req:
            limitations.append(match[0])
    for parent in active:
        if illustrative_parent_scope(parent):
            limitations.append('上级明确为示例或样例范围')
        if _excluded_statement_parent(parent) and compact(parent).rstrip(':：') not in req:
            limitations.append(parent)
        if re.search(r'^(?:(?:[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[、.．])\s*)?'
                     r'(?:招标要求|采购要求|需求参数|招标参数|要求值|仅供比较)\s*[:：]?$',parent):
            limitations.append('上级明确为要求栏角色')
    # 同字段逗号后的‘未提供’仍是否定结论，逗号不能让旧全文路径绕过。
    polarity_field=field
    if proof and proof.get('protocol')=='named_source_property_v1':
        # A verified behaviour trigger can contain a negative state of another
        # object. Preserve all text; mask only its exact retained span for this
        # denial check. Parent scope and applicability checks stay unchanged.
        for condition in proof.get('condition_source_spans',[]):
            try:
                a,b=condition['span'];quote=condition['raw_quote']
                if (condition['atom'] in proof['all_source_conditions_retained']
                        and proof['source_span'][0]<=a<b<=proof['source_span'][1]
                        and raw[a:b]==quote and line_start<=a<b<=line_start+len(field)):
                    x,y=a-line_start,b-line_start
                    polarity_field=polarity_field[:x]+' '*(y-x)+polarity_field[y:]
            except (KeyError,TypeError,ValueError):
                pass
    polarity_scope='\n'.join(active+[polarity_field])
    if negated_claim_context(requirement, polarity_scope.replace('，', '').replace(',', '')):
        limitations.append('同字段否定谓词')
    context = raw if own_document_scope else raw[:line_start + end] if active else field
    return list(dict.fromkeys(limitations)), context


def _literal_source_clause(text: str, start: int, end: int) -> str:
    """保留命中所在原条款的前后文，不能从事实名起裁掉否定谓词。"""
    left = max((text.rfind(boundary, 0, start) for boundary in (';', '；', '。', '\n')), default=-1) + 1
    stops = [position for boundary in (';', '；', '。', '\n')
             if (position := text.find(boundary, end)) >= 0]
    right = min(stops) if stops else len(text)
    # 扫描换行可落在谓词与对象之间，保留紧前一行的谓词上下文。
    numbered_item = bool(re.fullmatch(r'\s*★?\s*\d+(?:\.\d+)*\s*[、.．]?\s*',text[left:start]))
    if not numbered_item and left and text[left - 1] == '\n':
        previous_start = text.rfind('\n', 0, left - 1) + 1
        previous = text[previous_start:left - 1].strip()
        if previous and re.search(r'(?:不(?!低于|高于|超过|小于|大于|少于|多于|锈)|未|没|无法)', previous) and not re.search(r'[;；。:：]', previous):
            left = previous_start
    # 只剥位于完整命中事实之前的独立层级编号/★，保留实际性能数字。
    # 例如“4.2 TDS：...”与“★检出限：...”；不是从任意数字起裁切。
    before = text[left:start]
    if re.fullmatch(r'\s*★?\s*(?:\d+(?:\.\d+)*\s*[、.．]?\s*)?', before):
        left = start
    value = text[left:right].strip()
    prefix = _item_prefix(value)
    return value[prefix.end():] if prefix else value


def presentation_fact_key(text: str) -> str:
    """排版转换用的严格事实键；保留大小写、数字分隔、比例及关系符号。"""
    text = unicodedata.normalize('NFKC',text or '').strip().replace('+/-','±').replace('≧','≥').replace('≦','≤')
    text = text.translate(str.maketrans({'、':',','，':',','；':';','：':':'}))
    # 只识别起始或明确分隔后的字段名冒号；字段之间保留结构标记。
    # A:B、USB;LAN 等值内部关系不能删除后认成 AB、USBLAN。
    fields = re.compile(r'(^|[;。\n])\s*([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9()（）/ ._-]{1,40})\s*:')
    text = fields.sub(lambda match: ('␟' if match.group(1) else '') + match.group(2),text)
    text = re.sub(r'\s+', '', text)
    # 与既有空白规则顺序一致，避免“. 自动停止”与“.自动停止”得到不同事实键。
    # 数字小数、拉丁缩写/接口及型号不在此汉字邻接语法中。
    text = re.sub(r'(?<=[\u4e00-\u9fff])[.、](?=[\u4e00-\u9fff])', ',', text)
    return text.rstrip(';。.')


def _physical_interval_key(text: str) -> tuple[str, list[dict]]:
    """完整物理范围只统一端点间的分隔字形，保留端点/符号/单位大小写。"""
    key=presentation_fact_key(text)
    ranges=[]
    pattern=re.compile(r'(?<![A-Za-z0-9_.])(?P<lower>[-+]?\d+(?:\.\d+)?)'
                       r'(?P<separator>[~～—–-])(?P<upper>[-+]?\d+(?:\.\d+)?)'
                       r'(?P<unit>Vac|VDC|NTU|%RH|%|°C|K|V|Hz|mW|MW|mPa|MPa|kPa|ml/min)(?![A-Za-z0-9_])')
    def replace(match):
        if Decimal(match['lower'])>Decimal(match['upper']):
            return match[0]
        ranges.append({'span':list(match.span()),'lower':match['lower'],'upper':match['upper'],
                       'unit':match['unit'],'separator':match['separator']})
        return match['lower']+'↔'+match['upper']+match['unit']
    return pattern.sub(replace,key),ranges


def format_source_response(requirement: str, offered: str) -> tuple[str, dict]:
    """只有完整事实一致时采用本条要求的排版；不把要求值填成实际值。"""
    source = offered or ''
    target = requirement or ''
    source_key, target_key = presentation_fact_key(source), presentation_fact_key(target)
    equivalence={}
    source_item,target_item=quantity_item(source),quantity_item(target)
    if source_item and source_item==target_item and source_item['count']>0:
        source_key=target_key=json.dumps(source_item,ensure_ascii=False,sort_keys=True)
        equivalence={'quantity':source_item}
    elif source_key != target_key:
        source_interval,source_ranges=_physical_interval_key(source)
        target_interval,target_ranges=_physical_interval_key(target)
        if source_ranges and target_ranges and source_interval==target_interval:
            source_key,target_key=source_interval,target_interval
            equivalence={'physical_intervals':{'source':source_ranges,'formatted':target_ranges}}
    if (not source_key or source_key != target_key
            or not equivalence and not complete_statement_in(target,source)):
        return source, {'applied':False,'reason':'完整事实或限定不同，保留实际来源句'}
    original_target=target
    target=re.sub(r'。{2,}$','。',target)
    metadata = {'applied':source != target,'rule':'complete_verified_statement_typography',
                'source_text_sha256':hashlib.sha256(source.encode('utf-8')).hexdigest(),
                'formatted_text_sha256':hashlib.sha256(target.encode('utf-8')).hexdigest(),
                'source_fact_key_sha256':hashlib.sha256(source_key.encode('utf-8')).hexdigest(),
                'formatted_fact_key_sha256':hashlib.sha256(target_key.encode('utf-8')).hexdigest(),
                'note':'仅按本条招标字段排版；来源句、证据、数值单位、关系与条件独立保留'}
    if equivalence:
        metadata['typed_equivalence']=equivalence
    if original_target!=target:
        metadata['response_punctuation_projection']={
            'rule':'collapse_terminal_duplicate_Chinese_full_stop',
            'before':original_target,'after':target,
            'official_requirement_and_source_raw_unchanged':True}
    return target, metadata


def sample_conditions(text: str) -> set[float]:
    """明确写出的样品质量是测试条件，不是可拿另一条件替代的性能值。"""
    masses = set()
    patterns = [r"样品(?:量|质量|重量)?\s*(?:为|[:：])?\s*(\d+(?:\.\d+)?)\s*(mg|kg|g)",
                r"(\d+(?:\.\d+)?)\s*(mg|kg|g)\s*样品"]
    if '重复性' in text or '重现性' in text:
        patterns.append(r"[（(]\s*(\d+(?:\.\d+)?)\s*(mg|kg|g)\s*[）)]")
    for pattern in patterns:
        for match in re.finditer(pattern, unicodedata.normalize('NFKC',text), re.I):
            scale = {'mg':0.001,'g':1,'kg':1000}[match.group(2).lower()]
            masses.add(float(match.group(1))*scale)
    return masses


def query_keys(requirement: str) -> list[str]:
    keys = []
    for match in re.finditer(r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z ]{1,22})\s*[:：]", requirement):
        key = match.group(1).strip()
        keys.append(key)
    keys.extend(metric for metric in METRICS if metric in requirement)
    for family in FAMILIES:
        if any(key in requirement for key in family):
            keys.extend(family)
    if "环境温度" in requirement or "工作温度" in requirement:
        keys = [key for key in keys if key != "温度"]
    if "相对湿度" in requirement or "环境湿度" in requirement:
        keys = [key for key in keys if key != "湿度"]
    if "最高压力" in requirement or "最大压力" in requirement:
        keys = [key for key in keys if key != "压力"]
    return list(dict.fromkeys(key for key in keys if len(key) >= 2))


def trim_signature(text: str) -> str:
    lines = text.splitlines()
    kept = []
    for line in lines:
        if re.search(r"公司名称\s*[（(]|^\s*(?:签字|签章|日期)\s*[:：]|^\s*.*(?:有限责任公司|股份有限公司|有限公司)\s*$", line):
            break
        kept.append(line)
    return "\n".join(kept).strip()


def _serial_line(line: str) -> bool:
    return bool(re.fullmatch(r"\s*★?\s*\d+(?:\.\d+)*\s*[、.．]?\s*", line))


def _item_prefix(line: str):
    return re.match(r"^\s*★?\s*(?:\d+(?:\.\d+)*\s*[、.．](?![\d.．])\s*|"
                    r"\d+(?:\.\d+)+\s+(?=[\u4e00-\u9fff]{2,12}[:：]))", line)


def _new_metric(line: str, requirement: str, keys: list[str]) -> bool:
    value = line.strip()
    if any(key in value for key in keys):
        return False
    if normalized(value) and normalized(value) in normalized(requirement):
        return False
    # 名称与数据分行的规格表，下一纯名称就是另一字段；带数字新字段同样停止。
    if re.fullmatch(r"[\u4e00-\u9fffA-Za-z/（）() ]{2,18}", value):
        return True
    match = re.match(r"([\u4e00-\u9fff]{2,12})\s*[:：]?\s*(?=[±≤≥<>＜＞\d])", value)
    return bool(match and match.group(1) not in requirement)


def _closed_numeric_field(text: str) -> bool:
    return bool(re.fullmatch(r'\s*[^\n:：]+(?:[:：]|\n)\s*[≤≥≦≧<>＜＞±]?\s*[-+]?\d+(?:\.\d+)?\s*'
                             r'(?:[A-Za-zµμΩ%％/°℃³]+|通道\s*/\s*[sS])\s*[;；。]?\s*',text))


def candidate_clauses(requirement: str, pages: list[dict], *, peer_requirements: list[str] | None = None,
                      include_named_properties: bool = False) -> list[dict]:
    """保留原始字串和页来源，按字段/条款边界截取，禁止从招标列抄投标列。"""
    keys = query_keys(requirement)
    if isinstance(requirement,str) and parse_mass_measurement_range(requirement) is not None:
        keys=list(dict.fromkeys(keys+['量程','称量范围','测量范围']))
    required_samples = sample_conditions(requirement)
    requested_subject = measurement_subject(requirement) if any(word in requirement for word in ('精度','分辨率','测量范围')) else None
    if (re.search(r'(?<![A-Za-z])pH(?![A-Za-z])',requirement,re.I)
            and re.search(r'(?<![A-Za-z])mV(?![A-Za-z])',requirement)):
        requested_subject=None  # 同一官方条款明确包含多个对象时不能只留下第一个对象。
    independent_claims = {presentation_fact_key(text) for text in peer_requirements or []
                          if presentation_fact_key(text) != presentation_fact_key(requirement)}
    candidates = [{**c,'matched_keys':keys} for c in (table_configuration_candidates(requirement,pages)
                  + native_package_property_candidates(requirement,pages))]
    for page in pages:
        page = {key:value for key,value in page.items()
                if key not in {'_configuration_quantity_receipt','_configuration_source_text',
                               '_verified_source_claim_receipt','_verified_source_feature_receipt',
                               '_verified_source_field_projection_receipt','_verified_source_statement_receipt',
                               '_verified_named_property_receipt','_verified_source_table_configuration_receipt',
                               '_verified_native_package_property_receipt','_verified_multi_declaration_receipt',
                               '_verified_sensitivity_scalar_receipt','_verified_complete_statement_scalar_receipt','_verified_structural_materials_receipt','_verified_reviewed_fact_match_receipt','_verified_inventory_match_receipt','verified_source_claim'}}
        if page.get("verification_status") in {"unverified", "needs_review", "rejected"} or page.get("needs_review"):
            continue
        column_verified = is_verified_offered_column(page)
        if '_verified_page_chain_receipt' in page and not page_chain_receipt(page):
            continue
        if (page.get('_projection_source_page') or '_verified_offered_column_receipt' in page
            or 'offered_column' in page or 'source_column' in page) and not column_verified:
            continue
        if "偏离" in str(page.get("file") or "") and not column_verified:
            continue  # 偏离表只能通过显式双列对位解析，不能把要求列当投标值。
        raw_text = str(page.get("text") or "")
        page['_source_scope_text'] = raw_text  # 由当前输入原页重建，忽略调用方同名上下文。
        if '活塞' in requirement and '压缩机' in requirement:
            # 泛型多机型彩页/选配说明不是当前投标机的确定配置声明。
            if page.get('kind')!='confirm' or re.search(r'其他型号|其它型号|另一个型号|可选|选配|另购',raw_text):
                continue
        candidates.extend(_configuration_candidates(requirement,page))
        candidates.extend({**claim,'matched_keys':keys} for claim in field_claim_candidates(requirement,page))
        candidates.extend({**claim,'matched_keys':keys} for claim in feature_claim_candidates(requirement,page,all_pages=pages))
        candidates.extend({**claim,'matched_keys':keys} for claim in statement_claim_candidates(requirement,page))
        candidates.extend({**claim,'matched_keys':keys} for claim in multi_declaration_candidates(requirement,page,all_pages=pages))
        candidates.extend({**claim,'matched_keys':keys} for claim in sensitivity_scalar_candidates(requirement,page,all_pages=pages))
        candidates.extend({**claim,'matched_keys':keys} for claim in complete_statement_candidates(requirement,page,all_pages=pages))
        candidates.extend({**claim,'matched_keys':keys} for claim in structural_material_candidates(requirement,page,all_pages=pages))
        candidates.extend({**claim,'matched_keys':keys} for claim in source_fact_match_candidates(requirement,page,all_pages=pages))
        candidates.extend({**claim,'matched_keys':keys} for claim in inventory_match_candidates(requirement,page,all_pages=pages))
        if include_named_properties:
            candidates.extend({**claim,'matched_keys':keys} for claim in named_property_candidates(requirement,page,all_pages=pages))
        if re.search(r'(?<=[\u4e00-\u9fff])[.、](?=[\u4e00-\u9fff])', requirement):
            for source_line in raw_text.splitlines():
                prefix=_item_prefix(source_line)
                literal=source_line[prefix.end():] if prefix else source_line
                if presentation_fact_key(requirement)==presentation_fact_key(literal) and complete_statement_in(requirement,literal):
                    candidates.append({**page,'text':literal.strip(),'matched_keys':keys,
                        'context_score':len(keys)+10,'literal_clause_match':True})
        needle = normalized(requirement)
        chars,positions = [],[]
        for position,character in enumerate(raw_text):
            for normalized_character in unicodedata.normalize('NFKC',character).lower():
                if not normalized_character.isspace():
                    chars.append(normalized_character);positions.append(position)
        start = ''.join(chars).find(needle) if len(needle)>=8 else -1
        if start>=0:
            literal_start = positions[start]
            literal = _literal_source_clause(raw_text, literal_start, positions[start+len(needle)-1]+1)
            candidates.append({**page,'text':literal,'matched_keys':keys,'context_score':len(keys)+10,'literal_clause_match':True})
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
        for i,line in enumerate(lines):
            hits = [key for key in keys if key in line]
            if not hits:
                continue
            source_subject=measurement_subject(line)
            if requested_subject and source_subject and requested_subject!=source_subject:
                continue
            if requested_subject:
                optional_scope=False
                for context_line in lines[:i+1]:
                    if re.search(r'可选|选配|另购',context_line) and (context_line.endswith(('：',':')) or context_line==line):
                        optional_scope=True
                    elif re.fullmatch(r'(?:[一二三四五六七八九十]+[、.]\s*)?(?:技术参数|性能指标)\s*[:：]?',context_line):
                        optional_scope=False
                if optional_scope:continue
            samples = sample_conditions(line)
            if required_samples and samples and required_samples.isdisjoint(samples):
                continue
            prefix = _item_prefix(line)
            if prefix:
                line = line[prefix.end():]
            first_hit = min(line.find(key) for key in hits)
            prior_boundaries = list(re.finditer(r"[;；。]", line[:first_hit]))
            if prior_boundaries:
                line = line[prior_boundaries[-1].end():].strip()
            for boundary in re.finditer(r"[;；。]", line):
                if _new_metric(line[boundary.end():], requirement, keys):
                    line = line[:boundary.start()].strip()
                    break
            hits = [key for key in keys if key in line]
            if not hits:
                continue
            selected = [line]
            has_value = not any(normalized(line) == normalized(key) for key in keys)
            for next_line in lines[i+1:i+10]:
                if requested_subject and (next_subject:=measurement_subject(next_line)) and next_subject!=requested_subject:
                    break
                condition_line = bool(re.match(r'^(?:[（(]|在|当|样品|测试条件|测量条件|环境|仅|只适用|限于)',next_line))
                if (not condition_line and _closed_numeric_field(requirement) and _closed_numeric_field('\n'.join(selected))
                    and presentation_fact_key(next_line.lstrip('★☆').strip()) in independent_claims):
                    break  # 已闭合单指标之后的另一条独立官方要求，不属于本字段条件。
                next_samples = sample_conditions(next_line)
                if required_samples and next_samples and required_samples.isdisjoint(next_samples):
                    break
                if _serial_line(next_line) or _item_prefix(next_line):
                    break
                if re.search(r"公司名称\s*[（(]|^日期\s*[:：]|(?:有限公司|有限责任公司)\s*$", next_line):
                    break
                current_label = re.match(r'^([\u4e00-\u9fffA-Za-z]+)\s*[:：]',line)
                next_label = re.match(r'^([\u4e00-\u9fffA-Za-z]+)\s*[:：]',next_line)
                if not condition_line and has_value and current_label and next_label and any(
                    current_label.group(1) in family and next_label.group(1) in family for family in FAMILIES):
                    break  # 同一物理字段的另一声明独立比较，不能合并后掩盖来源矛盾。
                if not condition_line and has_value and _new_metric(next_line, requirement, keys):
                    break
                selected.append(next_line)
                has_value = has_value or not any(normalized(next_line) == normalized(key) for key in keys)
            text = trim_signature("\n".join(selected))
            if not text:
                continue
            # 仅剥明确的条款编号前缀，不从关键词处硬切掉“100%无油”、
            # “变压吸附式”或“内置5L”等实际投标值。
            positions = [text.find(key) for key in hits if text.find(key) >= 0]
            if positions:
                prefix = text[:min(positions)]
                boundaries = list(re.finditer(r"(?:^|[）)；;。])\s*★?\s*\d+\s*[、.．)]?\s+", prefix))
                if boundaries:
                    text = text[boundaries[-1].end():]
            score = sum(1 for key in keys if key in text)
            candidates.append({**page, "text":text,"matched_keys":hits,"context_score":score})
    unique = {}
    for candidate in candidates:
        key = (candidate.get("file"), candidate.get("page"), normalized(candidate["text"]))
        if key not in unique or candidate['context_score']>unique[key]['context_score']:
            unique[key] = candidate
    values = list(unique.values())
    projected = [candidate for candidate in values if source_claim_receipt(candidate)]
    # 已本地闭合的原字段可代替包含它和下一独立字段的旧窗口；其它页/其它声明仍保留。
    values = [candidate for candidate in values if source_claim_receipt(candidate) or not any(
        candidate.get('file') == claim.get('file') and candidate.get('page') == claim.get('page')
        and candidate.get('source_sha256') == claim.get('source_sha256')
        and normalized(source_claim_receipt(claim)['raw_quote']) in normalized(candidate['text'])
        for claim in projected)]
    values = [candidate for candidate in values if not any(
        other is not candidate and other.get('file')==candidate.get('file') and other.get('page')==candidate.get('page')
        and normalized(candidate['text'])!=normalized(other['text'])
        and normalized(candidate['text']) in normalized(other['text'])
        and other.get('literal_clause_match')
        and other['context_score']>=candidate['context_score'] for other in values)]
    needs_number = bool(re.search(r"\d", requirement))
    return sorted(values, key=lambda c:(0 if c.get("kind")=="confirm" else 1,
                  -int(needs_number and bool(re.search(r"\d",c['text']))), -c["context_score"],len(c["text"])))


def display_offer(judgement: dict | None, requirement_segment: str | None = None, span=None) -> str:
    """供报价展示调用；负偏离也显示实际投标值，分段缺证据仍待确认。"""
    judgement = judgement or {}
    segment = requirement_segment if requirement_segment is not None else judgement.get("req_text")
    if not segment:
        return PENDING
    if requirement_segment is None or normalized(segment) == normalized(judgement.get("req_text")):
        offered = judgement.get("offered_text")
        return offered.strip() if isinstance(offered,str) and offered.strip() else PENDING
    pages = []
    for component in judgement.get("offered_components") or []:
        pages.append({**component, "text":component.get("text") or component.get("snippet") or ""})
    if not pages:
        pages = [{**e,"text":e.get("snippet") or ""} for e in judgement.get("evidence") or []]
    candidates = candidate_clauses(segment,pages)
    return candidates[0]["text"] if candidates else PENDING
