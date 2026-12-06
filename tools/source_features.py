"""Three explicit source-property grammars with local physical-page replay.

These rules project a named property, never numeric thresholds or supply scope.
"""
from __future__ import annotations
import hashlib
import json
import re
import unicodedata
from source_claims import _page_receipt, _local_source_valid, _BLOCK, _ROLE

_TOKEN=object()
_IDENTITY=('file','source_file','source_path','source_sha256','device_seq','page','kind')


class LocalSourceFeatureReceipt(str):
    def __new__(cls,value,token=None):
        if token is not _TOKEN:
            raise TypeError('Feature receipts require a local verified source property')
        return str.__new__(cls,value)

    def metadata(self):
        return json.loads(self)

    def __deepcopy__(self,memo):
        return self


def _key(text):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(text))).rstrip(';。.')


def _ordinal(line):
    match=re.match(r'^\s*★?\s*\d+(?:\.\d+)*(?:[、.．](?![\d.．])|\s+(?=[\u4e00-\u9fffA-Za-z]))\s*',line)
    return match.end() if match else 0


def feature_claim_candidates(requirement,page,*,all_pages=None):
    req=requirement.get('text','') if isinstance(requirement,dict) else requirement
    target=_key(req)
    if target not in {'具有一键自动校准功能','自动设定波长','显示屏为触控屏'}:
        return []
    local=_page_receipt(page)
    if (local is None or page.get('kind')!='confirm' or page.get('_projection_source_page')
            or any(key in page for key in ('source_column','offered_column','_verified_offered_column_receipt'))
            or isinstance(requirement,dict) and requirement.get('device_seq') not in (None,page['device_seq'])):
        return []
    # Multiple declarations of this property require conflict reconciliation;
    # a positive statement must not hide a manual/negated declaration elsewhere.
    label=(r'基线校准(?=\s*[:：\n])' if target.startswith('具有') else
           r'波长设定(?=\s*[:：\n])' if target=='自动设定波长' else r'触摸屏|触控屏')
    declarations=0;seen=set()
    for other in all_pages if all_pages is not None else [page]:
        identity=tuple(other.get(key) for key in _IDENTITY)
        if (identity in seen or other.get('device_seq')!=page['device_seq'] or other.get('kind')!='confirm'
                or _page_receipt(other) is None
                or any(key in other for key in ('source_column','offered_column','_verified_offered_column_receipt'))):
            continue
        seen.add(identity);declarations+=len(re.findall(label,other['text']))
    if declarations!=1:
        return []
    raw=page['text'];lines=[m for m in re.finditer(r'[^\n]+',raw) if m[0].strip()];claims=[]
    for index,physical in enumerate(lines):
        line=physical[0];value=line[_ordinal(line):].strip();stop=physical.end();rule=None
        if target=='具有一键自动校准功能':
            if _key(value) in {'基线校准:一键自动校准','基线校准一键自动校准'} and ':' in unicodedata.normalize('NFKC',value):
                rule='baseline_one_key_calibration'
            elif _key(value)=='基线校准' and index+1<len(lines) and _key(lines[index+1][0])=='一键自动校准':
                stop=lines[index+1].end();rule='baseline_one_key_calibration'
        elif target=='自动设定波长' and _key(value)=='波长设定:自动设定':
            rule='wavelength_setting_automatic'
        elif target=='显示屏为触控屏' and re.fullmatch(
                r'(?:仪器)?(?:采用)?(?:大尺寸)?(?:彩页|彩色)?触摸屏操作[。；;]?',re.sub(r'\s+','',value)):
            rule='instrument_touchscreen_operation'
        if not rule:
            continue
        quote=raw[physical.start():stop];parent=raw[:physical.start()]
        # An unrelated optional-accessory paragraph does not qualify a later
        # independent property. Reuse the source field/parent scope guard.
        from technical_response import source_only_limitations
        scoped={key:value for key,value in page.items() if key not in
                {'_verified_source_claim_receipt','_verified_source_feature_receipt'}}
        limits,context=source_only_limitations(req,{**scoped,'text':quote,'_source_scope_text':raw})
        previous=lines[index-1][0].strip() if index else ''
        bare_exclusion=(bool(re.fullmatch(r'[\u4e00-\u9fff]{1,12}',previous)) and _BLOCK.search(previous))
        if _BLOCK.search(quote) or _ROLE.search(parent+quote) or limits or bare_exclusion:
            continue
        following=next((m for m in lines if m.start()>stop),None)
        if following:
            next_line=following[0].strip()
            # Known table-field labels close a bare two-line label/value record.
            table_label=next_line in {'光源','CIE照明','视角','光程','数据接口','数据存储','输入电压'}
            independent=bool(_ordinal(next_line) or re.match(r'^[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9 /_-]{1,30}\s*[:：]',next_line))
            if not (table_label or independent) or _BLOCK.search(next_line) and not re.match(r'^(?:可增加配置|可选配置)\s*[:：]',next_line):
                continue
        digest=lambda text:hashlib.sha256(text.encode()).hexdigest()
        proof={'protocol':'explicit_source_feature_v1','rule':rule,
               **{key:page.get(key) for key in _IDENTITY},
               'page_text_sha256':local['page_text_sha256'],'source_span':[physical.start(),stop],
               'raw_quote':quote,'claimed_body':str(req),'requirement_key':target,
               'parent_context':{'span':[0,physical.start()],'text':parent,'text_sha256':digest(parent)},
               'following_boundary':({'span':list(following.span()),'text':following[0]} if following else
                                     {'span':[len(raw),len(raw)],'text':''}),
               'property':{'object':('baseline_calibration' if rule.startswith('baseline') else
                                    'wavelength_setting' if rule.startswith('wavelength') else 'instrument_display'),
                           'value':('one_key_automatic' if rule.startswith('baseline') else
                                   'automatic' if rule.startswith('wavelength') else 'touch_input')},
               'checks':['complete_explicit_property_grammar','current_instrument_confirmation',
                         'full_raw_declaration_and_parent_scope','no_numeric_or_supply_inference']}
        claims.append({**page,'text':str(req),'context_score':100,'literal_clause_match':True,
            '_verified_source_feature_receipt':LocalSourceFeatureReceipt(
                json.dumps(proof,ensure_ascii=False,sort_keys=True,separators=(',',':')),_TOKEN)})
    return claims if len(claims)==1 else []


def source_feature_receipt(candidate):
    receipt=candidate.get('_verified_source_feature_receipt')
    if not isinstance(receipt,LocalSourceFeatureReceipt):
        return None
    try:
        proof=receipt.metadata()
        if (proof.get('protocol')!='explicit_source_feature_v1' or proof.get('claimed_body')!=candidate.get('text')
                or any(proof.get(key)!=candidate.get(key) for key in _IDENTITY)
                or not _local_source_valid(candidate)):
            return None
        return proof
    except (KeyError,ValueError,TypeError,OSError):
        return None


def replay_feature_claim(requirement,pages,proof,body):
    if not isinstance(proof,dict) or proof.get('protocol')!='explicit_source_feature_v1' or body!=proof.get('claimed_body'):
        return False
    return sum(source_feature_receipt(candidate)==proof for page in pages
               for candidate in feature_claim_candidates(requirement,page,all_pages=pages))==1
