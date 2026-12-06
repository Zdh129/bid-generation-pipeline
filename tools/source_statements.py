"""Closed whole-statement and interface-property proofs from verified sources.

List boundaries are replaced at matching positions, never erased. Short
declarations need a local page or a correctly verified offered-column receipt.
"""
from __future__ import annotations
import hashlib
import json
import re
import unicodedata
from source_claims import LocalSourcePageReceipt,_page_receipt,_local_source_valid,_ROLE

_TOKEN=object()
_IDENTITY=('file','source_file','source_path','source_sha256','device_seq','page','kind')
_KEY='_verified_source_statement_receipt'
_MODAL=re.compile(r'能(?:够)?(?=(?:同时|自动|直接|有效)?(?:产生|实现|显示|测定|测量|控制|输出|存储|记录|连接|提供|检测))')
_PORTS=re.compile(r'^具有(?P<members>(?:USB|LAN)(?:[.、,](?:USB|LAN))+)通讯接口(?P<open>等)?(?P<purpose>[,，]方便数据传输)?$')


class LocalSourceStatementReceipt(str):
    def __new__(cls,value,token=None):
        if token is not _TOKEN:raise TypeError('Statement receipts require local source verification')
        return str.__new__(cls,value)
    def metadata(self):return json.loads(self)
    def __deepcopy__(self,memo):return self


def _key(text):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',text)).rstrip(';。.')


def _enum_key(text):
    value=_key(text);result=[];positions=[]
    for index,char in enumerate(value):
        left=value[index-1] if index else '';right=value[index+1] if index+1<len(value) else ''
        cjk=bool(re.match(r'[\u4e00-\u9fff]',left))
        closed_group=left==')' and '(' in value[:index]
        if char in {'.','。','、'} and (cjk or closed_group) and re.match(r'[\u4e00-\u9fff]',right):
            result.append('␞');positions.append(index)
        else:result.append(char)
    return ''.join(result),positions


def _ports(text):
    match=_PORTS.fullmatch(_key(text))
    return ({'members':re.split(r'[.、,]',match['members']),'open':bool(match['open']),
             'purpose':bool(match['purpose'])} if match else None)


def _authority(page):
    from technical_response import is_verified_offered_column
    if is_verified_offered_column(page) and _local_source_valid(page):
        return 'verified_offered_column_text',page['_verified_offered_column_receipt'].metadata()
    if (page.get('kind')!='confirm' or '偏离' in str(page.get('file')) or page.get('_projection_source_page')
            or any(key in page for key in ('source_column','offered_column','_verified_offered_column_receipt'))):
        return None
    proof=_page_receipt(page)
    return ('physical_source_page_text',proof) if proof else None


def statement_claim_candidates(requirement,page):
    from technical_response import _item_prefix,source_only_limitations,quantity_item
    req=requirement.get('text','') if isinstance(requirement,dict) else requirement
    if not isinstance(req,str) or not req.strip():return []
    authority=_authority(page)
    if authority is None or isinstance(requirement,dict) and requirement.get('device_seq') not in (None,page.get('device_seq')):
        return []
    basis,local=authority;raw=page['text'];lines=[m for m in re.finditer(r'[^\n]+',raw) if m[0].strip()]
    request_key=_key(req);req_enum,req_positions=_enum_key(req);required_ports=_ports(req);claims=[]
    for index,physical in enumerate(lines):
        ordinal=_item_prefix(physical[0]);source=physical[0][ordinal.end():] if ordinal else physical[0]
        source=source.strip();source_key=_key(source);rule=None;body=None;equivalence={}
        source_enum,source_positions=_enum_key(source)
        if (ordinal and len(req_positions)>=2 and len(source_positions)>=2 and req_enum==source_enum
                and request_key!=source_key):
            rule='aligned_complete_CJK_enumeration';body=req
            equivalence={'aligned_separator_positions':req_positions,'all_nonseparator_characters_unchanged':True}
        elif (1<=len(request_key)<=7 and re.search(r'[\u4e00-\u9fff]',request_key)
                and quantity_item(req) is None and source_key==request_key
                and (ordinal and len(request_key)>=4 or basis=='verified_offered_column_text')):
            rule='whole_signed_short_statement';body=req
        elif (ordinal and request_key!=source_key and _MODAL.search(request_key) and _MODAL.search(source_key)
                and _MODAL.sub('␝',request_key)==_MODAL.sub('␝',source_key)):
            rule='closed_ability_modal_same_object_predicate';body=source
        else:
            actual_ports=_ports(source)
            if (ordinal and required_ports and actual_ports and required_ports['members']==actual_ports['members']
                    and (not required_ports['purpose'] or actual_ports['purpose'])):
                rule='explicit_interface_members_capability_only';body=source if required_ports['open'] else req
                equivalence={'required_interface_members':required_ports['members'],
                             'actual_interface_members':actual_ports['members'],
                             'source_purpose_preserved_in_raw_quote':actual_ports['purpose'],
                             'no_standard_supply_or_price_inference':True}
        if not rule:continue
        if _ROLE.search(raw[:physical.end()]):continue
        following=lines[index+1] if index+1<len(lines) else None
        if following:
            value=following[0].strip()
            independent=(_item_prefix(value) or re.match(r'^[一二三四五六七八九十]+[、.]',value)
                or re.match(r'^[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9 /_-]{1,30}\s*[:：]',value))
            if not independent or re.match(r'^(?:测试条件|测量条件|环境条件|适用条件|供货范围|仅|只|限于|在)',value):continue
        scoped={key:value for key,value in page.items() if key not in
                {'_verified_source_claim_receipt','_verified_source_feature_receipt',_KEY}}
        limits,context=source_only_limitations(req,{**scoped,'text':physical[0],'_source_scope_text':raw})
        if limits:continue
        parent=raw[:physical.start()];digest=lambda text:hashlib.sha256(text.encode()).hexdigest()
        proof={'protocol':'source_statement_v1','rule':rule,**{key:page.get(key) for key in _IDENTITY},
            'source_span':list(physical.span()),'source_span_basis':basis,'raw_quote':physical[0],
            'claimed_body':body,'requirement_key':request_key,'page_text_sha256':digest(raw),
            'parent_context':{'span':[0,physical.start()],'text':parent,'text_sha256':digest(parent)},
            'following_boundary':({'span':list(following.span()),'text':following[0]} if following else
                {'span':[len(raw),len(raw)],'text':''}),'typed_equivalence':equivalence,
            'checks':['whole_declaration_only','same_device_and_current_original_sha',
                      'preserved_words_numbers_units_models_and_qualifiers','parent_and_following_boundary'],
            **({'verified_offered_projection':local,'physical_page_text_sha256':local['verified_page_text_sha256']}
               if basis=='verified_offered_column_text' else {})}
        claims.append({**page,'text':body,'context_score':110,'literal_clause_match':True,
            _KEY:LocalSourceStatementReceipt(json.dumps(proof,ensure_ascii=False,sort_keys=True,separators=(',',':')),_TOKEN)})
    return claims if len(claims)==1 else []


def statement_claim_receipt(candidate):
    receipt=candidate.get(_KEY)
    if not isinstance(receipt,LocalSourceStatementReceipt):return None
    try:
        proof=receipt.metadata()
        if (proof.get('protocol')!='source_statement_v1' or candidate.get('text')!=proof.get('claimed_body')
                or any(candidate.get(key)!=proof.get(key) for key in _IDENTITY) or not _local_source_valid(candidate)):
            return None
        if proof['source_span_basis']=='verified_offered_column_text':
            from technical_response import VerifiedOfferedColumnReceipt,is_verified_offered_column
            column=candidate.get('_verified_offered_column_receipt')
            if (not isinstance(column,VerifiedOfferedColumnReceipt) or column.metadata()!=proof['verified_offered_projection']
                    or not is_verified_offered_column({**candidate,'text':column.metadata()['text']})):
                return None
        else:
            local=candidate.get('_local_source_page_receipt')
            if (not isinstance(local,LocalSourcePageReceipt)
                    or local.metadata()['page_text_sha256']!=proof['page_text_sha256']
                    or any(local.metadata().get(key)!=proof.get(key) for key in _IDENTITY)):return None
        return proof
    except (KeyError,TypeError,ValueError,OSError,RuntimeError):return None


def replay_statement_claim(requirement,pages,proof,body):
    if not isinstance(proof,dict) or proof.get('protocol')!='source_statement_v1' or body!=proof.get('claimed_body'):
        return False
    return sum(statement_claim_receipt(candidate)==proof for page in pages
               for candidate in statement_claim_candidates(requirement,page))==1
