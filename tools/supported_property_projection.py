"""STAGED display-only projections of three closed, already-supported fields.

No semantic approval, new requested feature, value conversion or reference text
is introduced. Full raw statements, independent siblings/extras, scope and model
identity remain replayable. A caller must rejudge the original parent before
freezing a projected display.
"""
from copy import deepcopy
import hashlib
import json
import re
from source_claims import _page_receipt, _IDENTITY
from source_field_projection import _unsafe_scope
from explicit_document_scope import explicit_document_scope_limits

_TOKEN = object()
_KEY = '_verified_supported_property_projection_receipt'
_RAW = '_supported_property_projection_original_page_text'
_PROTOCOL = 'supported_source_property_projection_v1'
_MODEL = re.compile(r'(?m)^\s*(?:\d+[、.．]\s*)?(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)')
_SERIAL = re.compile(r'^\s*★?\s*(?P<n>\d+)(?:、|[.．](?![\d.．]))\s*')
_ROLES = ('source_column', 'offered_column', '_verified_offered_column_receipt')
_HEADING = re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:(?:以下(?:各项|参数|数据|性能|功能)?|本页(?:参数|数据|性能|功能)?)(?:均为|均|为|仅为)?\s*)?(?:典型|示例|样例)(?:数据|值|参数|性能|功能)?\s*[:：]|(?:样品条件|载荷条件|测试条件|测量条件|环境条件|适用条件)\s*[:：]')
_OVERLOAD = '抗过载保护,可保护称重传感器,防止过载和秤盘意外掉落'
_SHELL = '全金属外壳,防止刺激性化学物质对传感器的影响,耐腐蚀'
_CLEAN = '可以不借助工具轻松拆卸天平所有玻璃风罩,便于清洁天平'


class LocalSupportedPropertyProjectionReceipt(str):
    __slots__ = ()
    def __new__(cls, value, token=None):
        if token is not _TOKEN:
            raise TypeError('Local original-page replay is required')
        return str.__new__(cls, value)
    def metadata(self):
        return json.loads(self)
    def __deepcopy__(self, memo):
        return self


def _json(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _sha(v):
    return hashlib.sha256(v.encode()).hexdigest()


def _key(v):
    return re.sub(r'\s+', '', v.translate(str.maketrans({'：': ':', '，': ',', '（': '(', '）': ')'}))).rstrip('。；;')


def _authority(page):
    if (not isinstance(page, dict) or page.get('kind') != 'confirm' or page.get('_projection_source_page')
            or any(k in page for k in _ROLES)
            or any('偏离' in str(page.get(k, '')) for k in ('file', 'source_file', 'source_path'))):
        return None
    return _page_receipt(page)


def _request(req):
    return req.get('text', req.get('req_text', '')) if isinstance(req, dict) else req


def _forms(raw, req):
    result = []; target = _key(req)
    lines = [m for m in re.finditer(r'[^\r\n]+', raw) if m[0].strip()]
    for i, line in enumerate(lines[:-1]):
        prefix = _SERIAL.match(line[0])
        if not prefix:
            continue
        a = line.start() + prefix.end(); b = line.end(); quote = raw[a:b]
        following = lines[i + 1]; next_prefix = _SERIAL.match(following[0])
        if not next_prefix or int(next_prefix['n']) != int(prefix['n']) + 1:
            continue
        next_body = _key(following[0][next_prefix.end():])
        # These independently closed affirmative graphs are not condition or
        # supply-range headings; no arbitrary next-number reset is accepted.
        if next_body not in {_SHELL, _CLEAN}:
            continue
        graph = None; body = None; extra = None
        if (_key(quote) == _OVERLOAD and target == '抗过载保护,可保护称重传感器,防止过载'):
            graph = {'object': '称重传感器', 'requested_predicate_AND': ['抗过载保护', '可保护称重传感器', '防止过载'],
                     'scope_of_independent_extra': 'second independently affirmative protective effect',
                     'no_sample_load_typical_numeric_or_applicability_condition_removed': True}
            body = req; extra = {'independent_additional_effect': '防止秤盘意外掉落',
                                 'full_original_effect_conjunction': '防止过载和秤盘意外掉落'}
        elif (_key(quote) == _SHELL and target in {'耐腐蚀外壳,防止刺激性化学物质对传感器的影响',
                                                  '全金属外壳,耐腐蚀,防止刺激性化学物质对传感器的影响'}):
            graph = {'object': '外壳', 'source_material': '全金属', 'independently_explicit_property': '耐腐蚀',
                     'protective_function': '防止刺激性化学物质对传感器的影响',
                     'material_does_not_imply_corrosion_resistance': True,
                     'all_source_attributes_in_public': True}
            body = '全金属外壳，耐腐蚀，防止刺激性化学物质对传感器的影响。'
            extra = {'property_order': ['object_and_material', 'explicit_resistance', 'protective_function'],
                     'no_source_attribute_omitted': True}
        if graph:
            result.append({'rule': 'overload_requested_effect' if _key(quote) == _OVERLOAD else 'complete_shell_attribute_order',
                'start': a, 'end': b, 'declaration_start': line.start(), 'quote': quote,
                'body': body, 'graph': graph, 'extra': extra,
                'following_boundary': {'span': list(following.span()), 'text': following[0],
                                       'closed_independent_graph_key': next_body}})
    # One separately labelled xy repeatability metric and its explicitly
    # delimited DeltaE sibling. No values are selected by proximity or size.
    pattern = re.compile(r'(?m)^重现性\s*\n色度\(x,y\)\s*\n\+/-([0-9]+\.[0-9]+)\(去离子水\),[△Δ]E[ \t]*([0-9]+(?:\.[0-9]+)?)\s*\n(?=测量时间\s*\n)')
    wanted = re.fullmatch(r'重现性:色度\(x,y\)\+/-([0-9]+\.[0-9]+)\(去离子水\)', target)
    if wanted:
        for match in pattern.finditer(raw):
            if match[1] != wanted[1]:
                continue
            quote = match[0].rstrip(); a = match.start(); b = a + len(quote)
            after = re.match(r'测量时间\s*\n[^\r\n]+', raw[match.end():])
            if not after:
                continue
            result.append({'rule': 'xy_repeatability_independent_DeltaE_sibling', 'start': a, 'end': b,
                'declaration_start': a, 'quote': quote, 'body': req,
                'graph': {'object': '重现性中的色度(x,y)', 'value_literal': match[1], 'relation_literal': '+/-',
                          'sample_condition': '去离子水', 'sample_condition_retained_in_public': True,
                          'sibling_is_not_xy_error': True, 'no_numeric_or_unit_conversion': True},
                'extra': {'independent_sibling_metric': 'DeltaE', 'value_literal': match[2],
                          'full_sibling_preserved_in_raw': True},
                'following_boundary': {'span': [match.end(), match.end() + after.end()], 'text': after[0]}})
    return result


def property_projection_candidates(requirement, page, *, all_pages=None):
    req = _request(requirement)
    if not isinstance(req, str) or not _authority(page) or type(page['page']) is not int or page['page'] != 1:
        return []
    if isinstance(requirement, dict) and (requirement.get('needs_review') is True or requirement.get('device_seq') is not None
            and (type(requirement['device_seq']) is not int or requirement['device_seq'] != page['device_seq'])):
        return []
    raw = page['text']; models = list(_MODEL.finditer(raw))
    if len(models) != 1 or explicit_document_scope_limits(raw):
        return []
    pages = list(all_pages) if all_pages is not None else [page]
    same_doc = {}
    for other in [page, *pages]:
        if other.get('device_seq') != page['device_seq'] or not _authority(other):
            continue
        if any(_key(m[1]) != _key(models[0][1]) for m in _MODEL.finditer(other['text'])):
            return []
        if all(other.get(k) == page.get(k) for k in ('source_file', 'source_path', 'source_sha256')):
            if explicit_document_scope_limits(other['text']):
                return []
            same_doc[(other['page'], _sha(other['text']))] = other
    if sum(len(list(_MODEL.finditer(p['text']))) for p in same_doc.values()) != 1:
        return []
    target = _key(req)
    marker = ('抗过载保护' if target == '抗过载保护,可保护称重传感器,防止过载'
              else '外壳' if target in {'耐腐蚀外壳,防止刺激性化学物质对传感器的影响',
                                       '全金属外壳,耐腐蚀,防止刺激性化学物质对传感器的影响'}
              else '重现性' if target.startswith('重现性:色度(x,y)') else None)
    if not marker or sum(_key(p['text']).count(marker) for p in same_doc.values()) != 1:
        return []
    claims = []
    for form in _forms(raw, req):
        parent = raw[:form['declaration_start']]
        if models[0].end() > form['declaration_start'] or _unsafe_scope(parent) or _HEADING.search(parent) or _unsafe_scope(form['quote']):
            continue
        proof = {'protocol': _PROTOCOL, **{k: page.get(k) for k in _IDENTITY},
                 'semantic_approval': False, 'requirement_key': _key(req), 'rule': form['rule'],
                 'claimed_body': form['body'], 'raw_quote': form['quote'],
                 'source_span': [form['start'], form['end']], 'source_span_basis': 'physical_source_page_text',
                 'page_text_sha256': _sha(raw), 'property_graph': form['graph'], 'source_extra': form['extra'],
                 'source_model_context': {'span': list(models[0].span()), 'raw_quote': models[0][0], 'not_a_project_model_approval': True},
                 'parent_context': {'span': [0, form['declaration_start']], 'text': parent, 'text_sha256': _sha(parent)},
                 'following_boundary': form['following_boundary'], 'authority_receipt': _authority(page),
                 'all_source_facts_preserved_in_complete_raw': True}
        claims.append({**page, 'text': form['body'], _RAW: raw, 'context_score': 110,
                       'literal_clause_match': True, _KEY: LocalSupportedPropertyProjectionReceipt(_json(proof), _TOKEN)})
    return claims if len(claims) == 1 else []


def property_projection_receipt(candidate):
    if not isinstance(candidate, dict) or not isinstance(candidate.get(_KEY), LocalSupportedPropertyProjectionReceipt):
        return None
    try:
        proof = candidate[_KEY].metadata(); page = {**candidate, 'text': candidate[_RAW]}
        if (not _authority(page) or proof.get('semantic_approval') is not False or candidate['text'] != proof['claimed_body']
                or _json({k: candidate.get(k) for k in _IDENTITY}) != _json({k: proof.get(k) for k in _IDENTITY})
                or _sha(page['text']) != proof['page_text_sha256']
                or page['text'][slice(*proof['source_span'])] != proof['raw_quote']):
            return None
        return proof
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return None


def replay_property_projection(requirement, pages, proof, body):
    if not isinstance(proof, dict) or proof.get('protocol') != _PROTOCOL or proof.get('claimed_body') != body:
        return False
    try:
        return sum(_json(property_projection_receipt(c)) == _json(proof) for page in pages
                   for c in property_projection_candidates(requirement, page, all_pages=pages)) == 1
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return False


def project_supported_result(requirement, pages, semantic_result):
    """Display only; freeze must independently reproduce the old semantics."""
    if (not isinstance(semantic_result, dict) or semantic_result.get('verdict') not in {'无偏离', '正偏离', '响应'}
            or semantic_result.get('req_text') != _request(requirement)
            or isinstance(requirement, dict) and any(requirement.get(k) is not None
                and requirement.get(k) != semantic_result.get(k) for k in ('id', 'device_seq'))
            or any(semantic_result.get(k) for k in ('needs_review', 'needs_project_confirmation', 'source_conflict'))):
        return semantic_result
    candidates = []
    for page in pages:
        for candidate in property_projection_candidates(requirement, page, all_pages=pages):
            proof = property_projection_receipt(candidate)
            if any(isinstance(e, dict)
                   and _json({k: e.get(k) for k in _IDENTITY if k != 'device_seq'})
                       == _json({k: proof.get(k) for k in _IDENTITY if k != 'device_seq'})
                   and _key(proof['raw_quote']) in _key(e.get('snippet', '')) for e in semantic_result.get('evidence', [])):
                candidates.append(candidate)
    if len(candidates) != 1:
        return semantic_result
    candidate = candidates[0]; proof = property_projection_receipt(candidate)
    result = deepcopy(semantic_result)
    result.update(offered_text=proof['claimed_body'], offered_source_text=proof['raw_quote'],
                  verified_property_display=proof,
                  response_format={'applied': True, 'rule': _PROTOCOL, 'semantic_verdict_unchanged': semantic_result['verdict']})
    return result
