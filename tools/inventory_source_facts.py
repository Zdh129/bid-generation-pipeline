"""Local reviewed inventory authority; PDF and raster capabilities are disjoint.

Only a server-local, SHA-pinned pack and its separate source review can issue
these capabilities. Neither source approval nor membership approves a bid.
"""
from copy import deepcopy
from pathlib import Path
import hashlib, io, json, re
from source_claims import _page_receipt
from inventory_request_types import compact, parse_source_item

_TOKEN = object()
_KEY = '_local_reviewed_inventory_groups'
_ID = ('source_file', 'source_path', 'source_sha256', 'file', 'device_seq', 'page', 'kind')
_FORBIDDEN = {'req_text', 'requirement_id', 'request_id', 'claimed_body', 'offered_text', 'verdict', 'score', 'expected', 'target_value'}

def _json(v): return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
def _sha(v): return hashlib.sha256(v.encode()).hexdigest()
def _file_sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def _read(p): return json.loads(Path(p).read_text())
def _strict_identity_equal(a, b):
    return all(_json(a.get(k)) == _json(b.get(k)) for k in _ID)
def _strict_page_identity(page):
    return (isinstance(page, dict) and all(type(page.get(k)) is int and page[k] > 0 for k in ('device_seq', 'page'))
            and all(type(page.get(k)) is str and page[k] for k in _ID if k not in {'device_seq', 'page'}))
def _path(root, name):
    if type(name) is not str or not name or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', name):
        raise ValueError('A local inventory path is required')
    p = Path(name)
    return p if p.is_absolute() else Path(root)/p

class _InventoryReceipt(str):
    def __new__(cls, value, token=None):
        if token is not _TOKEN: raise TypeError('A configured locally reviewed inventory source is required')
        return str.__new__(cls, value)
    def metadata(self): return json.loads(self)
    def __deepcopy__(self, memo): return self

class LocalReviewedPDFInventoryReceipt(_InventoryReceipt): pass
class LocalReviewedRasterSourceReceipt(_InventoryReceipt): pass

def _no_answers(value):
    if isinstance(value, dict):
        if set(value) & _FORBIDDEN: raise ValueError('Inventory source facts cannot contain bid answers')
        for child in value.values(): _no_answers(child)
    elif isinstance(value, list):
        for child in value: _no_answers(child)

def _part(part, text, *, span_key='span', raw_key='raw_quote', hashed=True):
    if not isinstance(part, dict): raise ValueError('Source part is missing')
    span = part.get(span_key)
    if (not isinstance(span, list) or len(span) != 2 or any(type(n) is not int for n in span)
            or not 0 <= span[0] <= span[1] <= len(text) or text[slice(*span)] != part.get(raw_key)):
        raise ValueError('Inventory source span detached')
    if hashed and part.get('text_sha256') != _sha(part[raw_key]):
        raise ValueError('Inventory part hash changed')
    return span

def _current_page(source, pages, seq, page_number, *, raster=False):
    identity = {'source_file': source['source_file'], 'source_path': source.get('source_path', source.get('path')),
                'source_sha256': source['source_sha256'], 'file': source['file'], 'kind': source['kind'],
                'device_seq': seq, 'page': page_number}
    if type(seq) is not int or seq < 1 or type(page_number) is not int or page_number < 1:
        raise ValueError('Source device and physical page require strict integers')
    found = [p for p in pages if _strict_page_identity(p) and _strict_identity_equal(p, identity)]
    if len(found) != 1: raise ValueError('Exact inventory source identity is missing/ambiguous')
    p = found[0]
    if any(k in p for k in ('_projection_source_page', 'source_column', 'offered_column', '_verified_offered_column_receipt')):
        raise ValueError('A whole source page is required')
    if p.get('verification_status') not in {'auto_passed', 'human_verified', 'verified', 'approved'} or p.get('needs_review') is not False:
        raise ValueError('Source page is not locally verified')
    if _file_sha(identity['source_path']) != identity['source_sha256']:
        raise ValueError('Original inventory source bytes changed')
    if not raster and not _page_receipt(p): raise ValueError('Current PDF page authority required')
    if raster and _page_receipt(p): raise ValueError('Raster must not borrow PDF authority')
    return p

def _model(text):
    labels = re.findall(r'(?m)^\s*投标型号\s*[:：]\s*([^\s，,;；]+)\s*$', text)
    if len(labels) != 1: raise ValueError('One complete explicit offered-model label is required')
    return labels[0]

def _native_pdf(data, review, pages):
    import pymupdf
    source = data['source_identity']; seq = source.get('seq')
    contexts = data.get('source_document_contexts')
    if not isinstance(contexts, list) or not contexts: raise ValueError('Complete PDF contexts required')
    related = []
    with pymupdf.open(source['path']) as document:
        if len(contexts) != len(document) or {c['physical_page'] for c in contexts} != set(range(1, len(document)+1)):
            raise ValueError('Missing PDF physical context')
        for context in contexts:
            n = context['physical_page']; page = _current_page(source, pages, seq, n)
            if context.get('complete_text') != page['text'] or context.get('text_sha256') != _sha(page['text']):
                raise ValueError('Inventory context text changed')
            native = document[n-1].get_text()
            if compact(native) != compact(page['text']): raise ValueError('Native PDF and reviewed text differ')
            refs = [x for x in review['source_documents'] if x.get('page') == n]
            if len(refs) != 1 or any(refs[0].get(k) != v for k, v in {
                    'source_sha256': source['source_sha256'], 'page_text_sha256': _sha(page['text']),
                    'native_text_sha256': _sha(native)}.items()):
                raise ValueError('Review does not bind the current native PDF page')
            related.append(page)
    model = _model('\n'.join(p['text'] for p in related))
    # One closed numbered basic section. Same-level optional and consumable
    # siblings are retained in full and cannot become part of basic membership.
    groups = []
    for page in related:
        text = page['text']
        for header in re.finditer(r'(?m)^(?P<number>\d+\.\d+)\s+基本配置[:：]\s*\n', text):
            next_header = re.search(r'(?m)^\d+\.\d+\s+[^\n]+[:：]', text[header.end():])
            if not next_header: raise ValueError('Basic configuration requires an explicit sibling closure')
            end = header.end()+next_header.start(); end = len(text[:end].rstrip('\r\n'))
            parts = re.split(r'[，、]', text[header.end():end])
            items = []
            for literal in parts:
                a = text.index(literal, header.end(), end); graph = parse_source_item(literal)
                if graph is None: raise ValueError('Incomplete or ambiguous basic item grammar')
                items.append({'span': [a, a+len(literal)], 'raw_quote': literal, 'graph': graph})
            groups.append({'page': page, 'span': [header.start(), end], 'raw_quote': text[header.start():end],
                           'header_raw': text[header.start():header.end()], 'items': items,
                           'parent_text': text[:header.start()], 'following_text': text[end:],
                           'contexts': related, 'model': model, 'authority_family': 'native_pdf'})
    if len(groups) != 1: raise ValueError('One unique basic configuration section required')
    group = groups[0]; facts = data['facts']
    if len(facts) != len(group['items']): raise ValueError('Every basic member must be reviewed')
    by_span = {tuple(x['source_field']['span']): x for x in facts}
    for item in group['items']:
        fact = by_span.get(tuple(item['span']))
        if not fact: raise ValueError('Basic member omitted from fact review')
        if fact.get('source_identity') != {**source, 'physical_page': group['page']['page']}:
            raise ValueError('Basic member source identity changed')
        _part(fact['source_field'], group['page']['text'])
        _part(fact['complete_parent_configuration'], group['page']['text'])
        _part(fact['following_optional_and_consumable_context'], group['page']['text'])
        if fact['complete_parent_configuration']['span'] != group['span'] or fact['configuration_scope_literal'] != '基本配置':
            raise ValueError('Basic parent/sibling boundary detached')
        if fact['following_optional_and_consumable_context']['span'] != [group['span'][1]+1, len(group['page']['text'])]:
            raise ValueError('Complete optional/consumable sibling context required')
        expected_id = f"source:{source['source_sha256']}:p{group['page']['page']}:{item['span'][0]}-{item['span'][1]}:basic_configuration_member"
        if fact['fact_id'] != expected_id or fact['source_field']['raw_quote'] != item['raw_quote']:
            raise ValueError('Physical member identity changed')
        # Raw source values are reparsed; opaque source-only atom dicts cannot
        # provide a quantity omitted in the original printed declaration.
        atoms = fact['atoms']; graph = item['graph']
        if graph.get('model') is not None and graph['model'] != model:
            raise ValueError('Inventory host model differs from complete source model')
        if atoms.get('count_literal') != graph['count'] or atoms.get('object_literal') != graph.get('source_object_literal', graph['object']):
            raise ValueError('Reviewed member object/count changed')
        for atom, field in [('model_literal', 'model'), ('source_product_literal', 'product'),
                            ('container_condition_literal', 'container'), ('reference_value_literal', 'reference_value'),
                            ('reference_unit_literal', 'reference_unit'), ('classifier_literal', 'classifier')]:
            if atoms.get(atom) != graph.get(field): raise ValueError('Independent original inventory attribute changed')
        item['fact_id'] = fact['fact_id']
    return group, []

def _raster_preview(original, item):
    from PIL import Image
    box = item.get('source_region_px')
    if (not isinstance(box, list) or len(box) != 4 or any(type(x) is not int for x in box)
            or not 0 <= box[0] < box[2] <= original.width or not 0 <= box[1] < box[3] <= original.height):
        raise ValueError('Raster inventory ROI must be a native integer rectangle')
    path = Path(item['path'])
    if _file_sha(path) != item['sha256']: raise ValueError('Reviewed inspection crop changed')
    with Image.open(path) as actual:
        actual.load(); expected = original.crop(box).convert('RGB')
        if (actual.mode != 'RGB' or list(actual.size) != item.get('size_px') or actual.size != expected.size
                or actual.tobytes() != expected.tobytes() or hashlib.sha256(actual.tobytes()).hexdigest() != item['pixel_sha256']):
            raise ValueError('Original raster crop does not exactly replay')

def _raster(data, review, pages):
    from PIL import Image
    source = data['source']; page = _current_page(source, pages, source.get('device_seq'), 1, raster=True)
    if source.get('page') != 1 or type(source['page']) is not int or source.get('physical_page_basis') != 'original_single_raster_image':
        raise ValueError('Single raster convention required')
    if page['text'] != source.get('full_reviewed_page_text') or _sha(page['text']) != source.get('page_text_sha256'):
        raise ValueError('Raster reviewed transcription changed')
    refs = review.get('source_documents', [])
    if len(refs) != 1 or any(refs[0].get(k) != source[k] for k in ('source_sha256', 'source_file', 'page', 'page_text_sha256')):
        raise ValueError('Raster source review identity changed')
    src = Path(source['source_path']); raw = src.read_bytes()
    if src.suffix.lower() not in {'.jpg', '.jpeg'} or not raw.startswith(b'\xff\xd8\xff'):
        raise ValueError('Reviewed JPEG raster required; no PDF authority conversion')
    section = data['facts'][0]['parent_configuration_section']; text = page['text']
    _part(section, text, span_key='source_span', hashed=False)
    _part(section['header'], text, span_key='source_span', hashed=False)
    a, b = section['source_span']
    if section['header']['raw_quote'] != '标准配置' or section['header']['source_span'][0] != a:
        raise ValueError('Closed standard configuration header required')
    if section['following_context']['span'] != [b, len(text)] or section['following_context']['text'] != text[b:]:
        raise ValueError('Complete following raster context required')
    if section['following_context'].get('text_sha256') != _sha(text[b:]):
        raise ValueError('Following raster context hash changed')
    model_part = source['source_model_statement']; _part(model_part, text, span_key='source_span', hashed=False)
    _part(source['source_manufacturer_statement'], text, span_key='source_span', hashed=False)
    model = model_part['raw_quote']
    if model_part['source_span'][0] != 0 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', model):
        raise ValueError('Full unique leading raster model required')
    dependencies = []
    previews = data['source_review']['inspection_previews']
    size = source.get('source_size_px')
    if not isinstance(size, list) or len(size) != 2 or any(type(n) is not int or n <= 0 for n in size):
        raise ValueError('Raster source size requires strict positive integers')
    with Image.open(io.BytesIO(raw)) as original:
        original.load()
        if (original.format != 'JPEG' or original.mode != source.get('source_mode')
                or list(original.size) != source.get('source_size_px') or getattr(original, 'n_frames', 1) != 1
                or type(source.get('exif_orientation')) is not int or original.getexif().get(274, 1) != source['exif_orientation']):
            raise ValueError('Raster mode/size/orientation changed')
        if len(previews) != len(data['facts'])+1: raise ValueError('Complete section and each item ROI required')
        for preview in previews:
            _raster_preview(original, preview); dependencies.append(Path(preview['path']))
    if section['inspection_preview'] != previews[0]: raise ValueError('Whole standard section ROI omitted')
    ordered = section['all_original_items_in_transcription_order']; items = []
    if text[a:b] != '标准配置\n'+'\n'.join(x['raw_quote'] for x in ordered):
        raise ValueError('All original standard siblings must remain in reading order')
    for x in ordered:
        _part(x, text, span_key='source_span', hashed=False)
        graph = parse_source_item(x['raw_quote'])
        if graph is None: raise ValueError('Unsupported original standard item grammar')
        items.append({'span': x['source_span'], 'raw_quote': x['raw_quote'], 'graph': graph})
    facts = data['facts']; seen = set()
    for fact in facts:
        _part(fact, text, span_key='source_span', hashed=False)
        if fact.get('source_identity') != {**{k: page[k] for k in _ID}, 'page_text_sha256': _sha(text)}:
            raise ValueError('Raster fact/source device/page identity detached')
        if fact['parent_configuration_section'] != section or fact['distinct_optional_feature_scope'] != data['distinct_optional_feature_preserved']:
            raise ValueError('Whole raster parent/optional context changed')
        _part(fact['distinct_optional_feature_scope'], text, span_key='source_span', hashed=False)
        if fact['raster_item_inspection'] not in previews[1:]: raise ValueError('Reviewed item ROI missing')
        matches = [m for m in items if m['span'] == fact['source_span'] and m['raw_quote'] == fact['raw_quote']]
        if len(matches) != 1: raise ValueError('Standard member changed')
        member = matches[0]; graph = member['graph']; semantics = fact['source_semantics']
        expected = {'object_literal': graph['object'], 'material_literal': graph['material'],
                    'specification_literal': graph['specification'], 'quantity_literal': graph['count'],
                    'quantity_classifier_literal': graph['classifier']}
        if any(semantics.get(k) != v for k, v in expected.items()): raise ValueError('Material/specification/group count changed')
        roles = [('specification_literal', graph['specification']), ('material', graph['material']),
                 ('object', graph['object']), ('quantity_literal', graph['count']),
                 ('quantity_classifier', graph['classifier'])]
        atoms = fact.get('atoms'); expected_atoms = []; cursor = member['span'][0]
        for role, literal in roles:
            expected_atoms.append({'role': role, 'literal': literal, 'source_span': [cursor, cursor+len(literal)]})
            cursor += len(literal)
        if atoms != expected_atoms or cursor != member['span'][1]: raise ValueError('Raster literal atom roles/spans changed')
        expected_id = f"source:{source['source_sha256']}:p1:{member['span'][0]}-{member['span'][1]}:standard_configuration_{graph['material']}_cuvette_group"
        if fact['fact_id'] != expected_id or tuple(member['span']) in seen: raise ValueError('Raster fact identity duplicate/detached')
        seen.add(tuple(member['span'])); member['fact_id'] = fact['fact_id']
    return {'page': page, 'span': [a, b], 'raw_quote': text[a:b], 'header_raw': '标准配置', 'items': items,
            'parent_text': text[:a], 'following_text': text[b:], 'contexts': [page], 'model': model,
            'authority_family': 'reviewed_raster', 'raster_optional_sibling': data['distinct_optional_feature_preserved']}, dependencies

def inventory_dependency_paths(packs, root):
    if packs is None: return []
    if not isinstance(packs, list): raise ValueError('Explicit local inventory pack list required')
    result = []
    for spec in packs:
        if not isinstance(spec, dict) or set(spec) != {'facts_path', 'facts_sha256', 'review_path', 'review_sha256'}:
            raise ValueError('Invalid local inventory config')
        fp, rp = _path(root, spec['facts_path']), _path(root, spec['review_path'])
        result += [fp, rp]
        data = _read(fp)
        if data.get('schema') == 'source_only_raster_configuration_fact_candidates_v1':
            result.append(_path(root, data['source']['source_path']))
            result += [Path(x['path']) for x in data['source_review']['inspection_previews']]
        elif data.get('schema') == 'source_only_native_basic_configuration_candidates_v1':
            result.append(_path(root, data['source_identity']['path']))
    return list(dict.fromkeys(result))

def attach_inventory_source_facts(root, pages_by_device, approved_packs=None):
    result = {seq: [{k: v for k, v in p.items() if k != _KEY} for p in pages] for seq, pages in pages_by_device.items()}
    inventory_dependency_paths(approved_packs, root)
    seen = set()
    for spec in approved_packs or []:
        fp, rp = _path(root, spec['facts_path']), _path(root, spec['review_path'])
        if _file_sha(fp) != spec['facts_sha256'] or _file_sha(rp) != spec['review_sha256']:
            raise ValueError('Local inventory fact/review bytes changed')
        data, review = _read(fp), _read(rp); _no_answers(data)
        if (review.get('schema') != 'independent_source_configuration_fact_review_v1' or review.get('status') != 'source_only_passed'
                or review.get('facts_sha256') != spec['facts_sha256'] or review.get('semantic_approval') is not False):
            raise ValueError('Independent source-only review required')
        ids = [x['fact_id'] for x in data['facts']]
        if len(set(ids)) != len(ids) or set(ids) & seen or set(ids) != set(review.get('reviewed_fact_ids', [])):
            raise ValueError('Missing or duplicate inventory fact IDs across packs')
        seen.update(ids)
        schema = data.get('schema')
        if schema == 'source_only_native_basic_configuration_candidates_v1':
            group, dependencies = _native_pdf(data, review, result.get(data['source_identity']['seq'], [])); cls = LocalReviewedPDFInventoryReceipt
        elif schema == 'source_only_raster_configuration_fact_candidates_v1':
            group, dependencies = _raster(data, review, result.get(data['source']['device_seq'], [])); cls = LocalReviewedRasterSourceReceipt
        else: raise ValueError('Unsupported inventory fact schema')
        page = group.pop('page'); contexts = group.pop('contexts')
        metadata = {'protocol': 'local_reviewed_inventory_group_v1', **{k: page.get(k) for k in _ID},
                    'page_text_sha256': _sha(page['text']), 'group': group,
                    'verification_status': page['verification_status'], 'needs_review': False,
                    'context_page_text_sha256': {str(p['page']): _sha(p['text']) for p in contexts},
                    'approved_pack': {**spec, 'facts_path': str(fp), 'review_path': str(rp)},
                    'dependency_sha256': {str(p): _file_sha(p) for p in dependencies},
                    'source_fact_only_no_semantic_or_supply_approval': True}
        page.setdefault(_KEY, []).append(cls(_json(metadata), _TOKEN))
    return result

def reviewed_inventory_groups(page, *, all_pages=None):
    result = []
    if not isinstance(page, dict) or not isinstance(all_pages, (list, tuple)): return result
    if any(k in page for k in ('_projection_source_page', 'source_column', 'offered_column', '_verified_offered_column_receipt')):
        return result
    for cap in page.get(_KEY, []):
        if type(cap) not in {LocalReviewedPDFInventoryReceipt, LocalReviewedRasterSourceReceipt}: continue
        try:
            m = cap.metadata(); spec = m['approved_pack']
            if not _strict_page_identity(page) or not _strict_identity_equal(page, m) or _sha(page['text']) != m['page_text_sha256']: continue
            if _file_sha(page['source_path']) != page['source_sha256']: continue
            if _file_sha(spec['facts_path']) != spec['facts_sha256'] or _file_sha(spec['review_path']) != spec['review_sha256']: continue
            if any(_file_sha(p) != expected for p, expected in m['dependency_sha256'].items()): continue
            related = [p for p in all_pages if all(p.get(k) == page.get(k) for k in _ID if k != 'page')]
            if len(related) != len(m['context_page_text_sha256']): continue
            if any(not _strict_page_identity(p) for p in related): continue
            if {str(p['page']): _sha(p['text']) for p in related} != m['context_page_text_sha256']: continue
            if type(cap) is LocalReviewedPDFInventoryReceipt and any(not _page_receipt(p) for p in related): continue
            if page.get('needs_review') is not False or page.get('verification_status') != m['verification_status']: continue
            result.append(cap)
        except (KeyError, TypeError, ValueError, OSError): continue
    return result
