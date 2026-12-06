"""Claim construction over local inventory capabilities; source-only approval
does not approve project supply. Values/public groups come only from source.
"""
from copy import deepcopy
import hashlib, json, re
from source_claims import _page_receipt
from inventory_source_facts import reviewed_inventory_groups
from inventory_request_types import parse_inventory_request, compare_inventory, parse_source_item

PROTOCOL = 'reviewed_inventory_membership_v1'
KEY = '_verified_inventory_match_receipt'
_TOKEN = object()
_ID = ('source_file', 'source_path', 'source_sha256', 'file', 'device_seq', 'page', 'kind')
def _json(v): return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
def _sha(v): return hashlib.sha256(v.encode()).hexdigest()
def _request(req): return req.get('text', req.get('req_text')) if isinstance(req, dict) else req

def _optional_object_lines(text, labels):
    """Explicit same-object optionality only; unrelated Bluetooth stays local."""
    active = False
    for line in text.splitlines():
        raw = line.strip()
        heading = re.fullmatch(r'(?:\d+(?:\.\d+)*\s*[、.．]?\s*)?(可选配置|选配配置|选配件|选配附件|另购附件|可选附件|基本配置|标准配置|耗材)[:：]', raw)
        if heading:
            active = heading[1] in {'可选配置', '选配配置', '选配件', '选配附件', '另购附件', '可选附件'}
            continue
        for label in labels:
            if active and label in raw: return True
            for clause in re.split(r'[;；。]', raw):
                # Comma-separated explicit independent items keep their own
                # role. A trailing standalone qualifier may bind the previous
                # same-object declaration, but cannot borrow a preceding item.
                pieces = re.split(r'[，,]', clause)
                for i, part in enumerate(pieces):
                    if label not in part: continue
                    if re.search(r'选配|另购|不作为供货|不在供货范围|仅限|仅用于|仅适用|仅当|只有|限于|在[^。；;]{1,40}条件下', part): return True
                    if i+1 < len(pieces) and re.fullmatch(r'\s*(?:仅供|仅为|需要|需|可)?(?:选配|另购)\s*', pieces[i+1]): return True
                    if i+1 < len(pieces) and re.match(r'^\s*(?:仅(?:供|为|限|用于|适用(?:于)?|当|在)|只有|限于|在[^，,。；;]{1,40}条件下)', pieces[i+1]):
                        return True
    return False

class LocalInventoryMatchReceipt(str):
    def __new__(cls, value, token=None):
        if token is not _TOKEN: raise TypeError('A current reviewed source inventory and typed comparison are required')
        return str.__new__(cls, value)
    def metadata(self): return json.loads(self)
    def __deepcopy__(self, memo): return self

def _scope_limits(metadata, page, pages, request):
    from explicit_document_scope import explicit_document_scope_limits
    from technical_response import negated_claim_context, _excluded_statement_parent
    group = metadata['group']; labels = [x['object'] for x in request['items']]
    for original in pages:
        same_document = all(original.get(k) == page.get(k) for k in _ID if k != 'page')
        authorized = _page_receipt(original) or (same_document and original.get('text') == page.get('text'))
        if not authorized or original.get('device_seq') != page.get('device_seq'): continue
        if _optional_object_lines(original['text'], labels): return True
        if same_document:
            for q in explicit_document_scope_limits(original['text']):
                if original['page'] == page['page'] or q.get('scope_target') != 'current_physical_page': return True
            if original['page'] <= page['page']:
                prefix = original['text'][:group['span'][0]] if original['page'] == page['page'] else original['text']
                for line in prefix.splitlines():
                    value = line.strip()
                    # An independent optional-feature bullet does not reset or
                    # inherit an ancestor heading. Optional/required headings
                    # remain active through a later basic/standard subheading.
                    if (value.endswith((':', '：')) or re.search(r'以下|下列|本节|本页|本型号|本产品', value)) and (
                            _excluded_statement_parent(value) or re.search(r'选配|另购|示例|样例|仅供参考|招标要求|招标参数|要求值|仅供比较|仅限|仅用于|仅适用|仅当|只有|限于|在[^。；;]{1,40}条件下', value)):
                        return True
        for line in original['text'].splitlines():
            for label in labels:
                if label in line and negated_claim_context(label, line): return True
            # A second complete printed same-object/group count may withdraw
            # the statement; disparate material groups never become a total.
            other = parse_source_item(re.sub(r'^\s*★?\d+[、.．]\s*', '', line).strip())
            if other is None or other.get('count') is None: continue
            for item in group['items']:
                g = item['graph']
                if (item.get('fact_id') and g.get('object') in labels
                        and all(g.get(k) == other.get(k) for k in ('object', 'material', 'specification'))
                        and g.get('count') is not None and g['count'] != other['count']): return True
    return False

_DISPLAY = 'source_member_internal_linebreaks_to_space_v1'
_LEGACY_DISPLAY = 'source_item_raw_v1'

def _member_display(parts, style):
    texts, edits = [], []
    for index, item in enumerate(parts):
        raw = item['raw_quote']
        if style == _LEGACY_DISPLAY:
            texts.append(raw); continue
        def replace(match):
            if match.start() == 0 or match.end() == len(raw): return match[0]
            edits.append({'part_index': index,
                          'source_span': [item['span'][0]+match.start(), item['span'][0]+match.end()],
                          'source_raw': match[0], 'public_replacement': ' '})
            return ' '
        texts.append(re.sub(r'[\r\n]+', replace, raw))
    return '；'.join(texts), edits

def inventory_match_candidates(requirement, page, *, all_pages=None, display_style=_DISPLAY):
    if type(display_style) is not str or display_style not in {_DISPLAY, _LEGACY_DISPLAY}: return []
    requested = parse_inventory_request(_request(requirement))
    if requested is None or not isinstance(all_pages, (list, tuple)): return []
    if isinstance(requirement, dict) and (requirement.get('needs_review') is True
            or 'device_seq' in requirement and (type(requirement['device_seq']) is not int or requirement['device_seq'] != page.get('device_seq'))):
        return []
    if any(k in page for k in ('_projection_source_page', 'source_column', 'offered_column', '_verified_offered_column_receipt')): return []
    result = []
    for cap in reviewed_inventory_groups(page, all_pages=all_pages):
        meta = cap.metadata(); group = meta['group']
        approved = [x['graph'] for x in group['items'] if x.get('fact_id')]
        compared = compare_inventory(requested, approved)
        if compared is None or _scope_limits(meta, page, all_pages, requested): continue
        objects = {item['object'] for item in requested['items']}
        # A focused public display still retains each complete source item.
        # Coexisting material groups of the same object are never discarded.
        # The complete parent remains a distinct continuous source citation;
        # public parts are explicitly a potentially non-contiguous projection.
        parts = [deepcopy(item) for item in group['items'] if item['graph']['object'] in objects]
        body, edits = _member_display(parts, display_style)
        proof = {'protocol': PROTOCOL, **{k: page.get(k) for k in _ID},
                 'source_span': deepcopy(group['span']),
                 'source_span_basis': ('reviewed_raster_page_transcription_text' if group['authority_family'] == 'reviewed_raster'
                                       else 'physical_source_page_text'),
                 'source_authority_family': group['authority_family'],
                 'raster_page1_is_single_image_convention_not_native_PDF': group['authority_family'] == 'reviewed_raster',
                 'raw_quote': group['raw_quote'], 'claimed_body': body, 'page_text_sha256': _sha(page['text']),
                 'public_member_parts': parts, 'public_parts_joiner': '；',
                 'public_body_is_contiguous_source_quote': len(parts) == 1 and not edits,
                 'parent_context': {'span': [0, group['span'][0]], 'raw_text': group['parent_text']},
                 'following_boundary': {'span': [group['span'][1], len(page['text'])], 'raw_text': group['following_text']},
                 'local_inventory_group': meta, 'request_graph': requested, 'comparison': compared,
                 'all_original_members_and_material_groups_retained': True,
                 'source_only_review_not_semantic_or_supply_approval': True}
        if edits:
            proof['public_display_rule'] = {'version': _DISPLAY, 'changes': edits,
                                           'all_non_linebreak_source_characters_unchanged': True}
        result.append({**page, 'text': body, 'literal_clause_match': True, 'context_score': 126,
                       '_source_scope_text': page['text'], '_inventory_original_page_text': page['text'],
                       '_inventory_all_pages': tuple(all_pages), KEY: LocalInventoryMatchReceipt(_json(proof), _TOKEN)})
    return result

def inventory_match_receipt(candidate):
    if not isinstance(candidate, dict): return None
    receipt = candidate.get(KEY)
    if type(receipt) is not LocalInventoryMatchReceipt: return None
    try:
        p = receipt.metadata(); page = {**candidate, 'text': candidate['_inventory_original_page_text']}
        if candidate.get('text') != p['claimed_body'] or any(candidate.get(k) != p.get(k) for k in _ID): return None
        if _sha(page['text']) != p['page_text_sha256']: return None
        valid = reviewed_inventory_groups(page, all_pages=candidate['_inventory_all_pages'])
        if not any(_json(cap.metadata()) == _json(p['local_inventory_group']) for cap in valid): return None
        if _scope_limits(p['local_inventory_group'], page, candidate['_inventory_all_pages'], p['request_graph']): return None
        return p
    except (KeyError, TypeError, ValueError, OSError): return None

def replay_inventory_match(requirement, pages, proof, body):
    if not isinstance(proof, dict) or proof.get('protocol') != PROTOCOL or proof.get('claimed_body') != body: return False
    try:
        display = proof.get('public_display_rule')
        if display is None: style = _LEGACY_DISPLAY
        elif isinstance(display, dict) and display.get('version') == _DISPLAY: style = _DISPLAY
        else: return False
        return sum(_json(inventory_match_receipt(c)) == _json(proof)
                   for page in pages for c in inventory_match_candidates(requirement, page, all_pages=pages, display_style=style)) == 1
    except (KeyError, TypeError, ValueError, OSError): return False

def inventory_request_present(requirement, pages):
    """Scope for mandatory fresh local rejudge, never a positive capability."""
    request = parse_inventory_request(_request(requirement))
    if request is None: return False
    objects = {x['object'] for x in request['items']}
    return any(item.get('fact_id') and item['graph']['object'] in objects
               for page in pages for cap in reviewed_inventory_groups(page, all_pages=pages)
               for item in cap.metadata()['group']['items'])
