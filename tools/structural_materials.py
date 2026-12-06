"""STAGED explicit native object/material AND, no numeric-keyword inference.

Only four consecutive, individually labelled source declarations in a locally
verified physical PDF page are accepted. Original native lines/coordinates and
the full rest of the page are retained. No certificate-registry check, model
approval, fan/configuration assertion or material inference is issued.
"""
from pathlib import Path
import hashlib
import json
import re
from source_claims import _page_receipt, _IDENTITY, _BLOCK
from source_field_projection import _unsafe_scope
from explicit_document_scope import explicit_document_scope_limits

_TOKEN = object(); _KEY = '_verified_structural_materials_receipt'; _RAW = '_structural_materials_original_page_text'
_PROTOCOL = 'typed_structure_materials_AND_v1'
_ROLES = ('source_column', 'offered_column', '_verified_offered_column_receipt')
_MODEL = re.compile(r'(?m)^\s*(?:\d+[、.．]\s*)?(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)')
_HEAD = re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:(?:以下(?:各项|参数|数据|性能|功能)?|本页(?:参数|数据|性能|功能)?)(?:均为|均|为|仅为)?\s*)?(?:典型|示例|样例)(?:数据|值|参数|性能|功能)?\s*[:：]|(?:样品条件|载荷条件|测试条件|测量条件|环境条件|适用条件)\s*[:：]')
_LABELS = ('工作室', '外壳', '保温层', '加热器')
_SOURCE = re.compile(r'(?m)^构成[：:]工作室[：:](?P<work>[^\r\n]+)\n'
    r'外壳[：:](?P<shell>[^\r\n]+)\n保温层[：:](?P<insulation>[^\r\n]+)\n'
    r'加热器[：:](?P<heater>[^\r\n]+)\n'
    r'(?P<close>额定功率[：:][ \t]*\d+(?:\.\d+)?[ \t]*(?:kW|kw|W)[。；;]?)\s*(?=\n|$)')


class LocalStructuralMaterialsReceipt(str):
    __slots__ = ()
    def __new__(cls, value, token=None):
        if token is not _TOKEN:
            raise TypeError('Fresh explicit native source binding is required')
        return str.__new__(cls, value)
    def metadata(self): return json.loads(self)
    def __deepcopy__(self, memo): return self


def _json(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
def _sha(x): return hashlib.sha256(x.encode()).hexdigest()
def _key(x): return re.sub(r'\s+', '', x.translate(str.maketrans({'：': ':', '，': ',', '；': ';', '（': '(', '）': ')'}))).rstrip('。;')
def _part(raw, a, b, role): return {'role': role, 'span': [a, b], 'raw_text': raw[a:b]}
def _req(r): return r.get('text', r.get('req_text', '')) if isinstance(r, dict) else r


def _request(text):
    if not isinstance(text, str): return None
    match = re.fullmatch(r'材质:(?P<work>[^,;:]+工作室),外壳:(?P<shell>[^;:]+);保温层:(?P<insulation>[^;:]+);加热器:(?P<heater>[^;:]+)', _key(text))
    return {key: match[key] for key in ('work', 'shell', 'insulation', 'heater')} if match else None


def _authority(page):
    if (not isinstance(page, dict) or page.get('kind') not in {'other', 'confirm'}
            or page.get('_projection_source_page') or any(k in page for k in _ROLES)
            or any('偏离' in str(page.get(k, '')) for k in ('file', 'source_file', 'source_path'))): return None
    return _page_receipt(page)


def _object_restriction(raw):
    # Scope is tied to the four material objects. In particular, an unrelated
    # fan-speed exception is never removed or treated as a material denial.
    for clause in re.split(r'[\r\n。；;,，]', raw):
        if any(label in clause for label in _LABELS) and (_BLOCK.search(clause)
                or re.search(r'可选|选配|仅供参考|仅作(?:功能)?演示', clause)):
            return True
    return False


def _native(page, expected_lines):
    import pymupdf
    with pymupdf.open(page['source_path']) as pdf:
        physical = pdf[page['page'] - 1]
        text = physical.get_text()
        if _key(text) != _key(page['text']): return None
        lines = []
        for block in physical.get_text('dict')['blocks']:
            for line in block.get('lines', []):
                value = ''.join(span['text'] for span in line['spans'])
                if value.strip(): lines.append({'text': value, 'bbox_pt': list(line['bbox']), 'direction': list(line['dir'])})
        bound = []
        for wanted in expected_lines:
            hits = [line for line in lines if _key(line['text']) == _key(wanted)]
            if len(hits) != 1 or hits[0]['direction'] != [1.0, 0.0]: return None
            bound.append(hits[0])
        for left, right in zip(bound, bound[1:]):
            if not 0 < right['bbox_pt'][1] - left['bbox_pt'][1] <= 36: return None
        return {'basis': 'explicit_same_native_line_colon_assignments_not_implicit_table_columns',
                'native_page_text_sha256': _sha(text), 'page_rect_pt': list(physical.rect),
                'four_object_lines_and_independent_next_field': bound,
                'native_reader_version': pymupdf.VersionBind}


def structural_material_candidates(requirement, page, *, all_pages=None):
    req = _req(requirement); requested = _request(req)
    if requested is None or not _authority(page) or type(page['page']) is not int or page['page'] != 1: return []
    if isinstance(requirement, dict) and (requirement.get('needs_review') is True or requirement.get('device_seq') is not None
            and (type(requirement['device_seq']) is not int or requirement['device_seq'] != page['device_seq'])): return []
    raw = page['text']; models = list(_MODEL.finditer(raw))
    if len(models) != 1 or explicit_document_scope_limits(raw) or _object_restriction(raw): return []
    peers = list(all_pages) if all_pages is not None else [page]
    for other in [page, *peers]:
        if other.get('device_seq') != page['device_seq'] or not _authority(other): continue
        if any(_key(m[1]) != _key(models[0][1]) for m in _MODEL.finditer(other['text'])): return []
        if (all(other.get(k) == page.get(k) for k in ('source_file', 'source_path', 'source_sha256'))
                and (explicit_document_scope_limits(other['text']) or _object_restriction(other['text']))): return []
    forms = list(_SOURCE.finditer(raw))
    if len(forms) != 1: return []
    source = forms[0]; a = source.start(); b = source.start('close') - 1
    quote = raw[a:b]; parent = raw[:a]
    if (models[0].end() > a or _unsafe_scope(parent) or _HEAD.search(parent) or _unsafe_scope(quote)
            or any(_key(source[key]) != requested[key] for key in requested)): return []
    # Every object value is preserved literally, including CE and all source
    # applicability words. Source extras/conditions are never trimmed to fit.
    lines = quote.splitlines() + [source['close']]
    native = _native(page, lines)
    if native is None: return []
    graph = []
    for key, label in zip(('work', 'shell', 'insulation', 'heater'), _LABELS):
        graph.append({'object': label, 'source_value_raw': source[key], 'requested_value_key': requested[key],
                      'value_source_part': _part(raw, *source.span(key), 'complete_object_material_and_qualifiers')})
    proof = {'protocol': _PROTOCOL, **{k: page.get(k) for k in _IDENTITY},
             'requirement_key': _key(req), 'claimed_body': req, 'raw_quote': quote,
             'source_span': [a, b], 'source_span_basis': 'physical_source_page_text', 'page_text_sha256': _sha(raw),
             'object_material_AND_graph': graph, 'all_four_objects_and_source_conditions_explicit': True,
             'no_material_or_CE_scope_inference': True, 'CE_scope_only_the_explicit_insulation_source_statement': True,
             'no_certificate_registry_or_current_validity_claim': True,
             'native_source_binding': native,
             'source_model_context': {'span': list(models[0].span()), 'raw_quote': models[0][0], 'not_a_project_model_approval': True},
             'parent_context': {'span': [0, a], 'text': parent, 'text_sha256': _sha(parent)},
             'following_boundary': {'span': list(source.span('close')), 'text': source['close']},
             'complete_following_source_preserved': {'span': [b, len(raw)], 'text': raw[b:], 'text_sha256': _sha(raw[b:])},
             'no_scope_or_fan_or_optional_text_masked': True, 'authority_receipt': _authority(page)}
    return [{**page, 'text': req, _RAW: raw, 'context_score': 110, 'literal_clause_match': True,
             _KEY: LocalStructuralMaterialsReceipt(_json(proof), _TOKEN)}]


def structural_material_receipt(candidate):
    if not isinstance(candidate, dict) or not isinstance(candidate.get(_KEY), LocalStructuralMaterialsReceipt): return None
    try:
        proof = candidate[_KEY].metadata(); page = {**candidate, 'text': candidate[_RAW]}
        if (not _authority(page) or candidate.get('text') != proof['claimed_body']
                or _json({k: candidate.get(k) for k in _IDENTITY}) != _json({k: proof.get(k) for k in _IDENTITY})
                or _sha(page['text']) != proof['page_text_sha256']
                or page['text'][slice(*proof['source_span'])] != proof['raw_quote']): return None
        return proof
    except (KeyError, TypeError, ValueError, OSError, RuntimeError): return None


def replay_structural_materials(requirement, pages, proof, body):
    if not isinstance(proof, dict) or proof.get('protocol') != _PROTOCOL or proof.get('claimed_body') != body: return False
    try:
        return sum(_json(structural_material_receipt(c)) == _json(proof) for page in pages
                   for c in structural_material_candidates(requirement, page, all_pages=pages)) == 1
    except (KeyError, TypeError, ValueError, OSError, RuntimeError): return False
