"""Small, closed source-field display projections; never a semantic approval.

Only locally attested original physical pages can issue opaque receipts. The
caller must retain its independently supported verdict. Required values are
never used to construct actual bodies, select model columns or trim conditions.
"""
from __future__ import annotations
import json
import re

from source_claims import (_page_receipt, _local_source_valid, _IDENTITY, _digest,
                           _BLOCK, _ROLE)

_TOKEN = object()
_KEY = '_verified_source_field_projection_receipt'
_ROLES = ('source_column', 'offered_column', '_verified_offered_column_receipt')
_LABELS = ('控温范围', '核心容量', '使用温度范围')
_SCOPE = re.compile(r'招标要求|采购要求|需求参数|仅供参考|仅供比较|(?:其他|其它|另一|对照|参考|对比)(?:型号|设备|产品)|可选|选配|可增加配置|需(?:要)?另购|仅当|仅用于|仅适用|仅限|限于|除非|条件下|未配|不配|未提供|不提供|不作为供货|不作供货|(?:^|[\n。；;])\s*以下[^\n。；;]{0,18}(?:不|未|无)|本(?:页|节)[^\n。；;]{0,18}(?:不作为|不配|未配|无供货)')
_NUMBER = r'[+-]?\d+(?:\.\d+)?'
_RANGE = rf'{_NUMBER}\s*(?:~|～|－|—|–|-)\s*{_NUMBER}\s*℃'
_MODES = re.compile(rf'培养\s*[:：]\s*RT\s*\+\s*{_RANGE}\s*干燥\s*[:：]\s*{_RANGE}\s*')
_INDEPENDENT_METRIC = re.compile(r'(?m)^\s*不均匀度\s*[:：]\s*[≤<]?\s*±?\s*\d+(?:\.\d+)?\s*(?:℃|%RH)\s*$')


def _unsafe_scope(text):
    # The "不" in this complete, independently labelled positive metric is
    # part of the physical quantity's name. Only that exact numeric line is
    # ignored by the negative-scope matcher; trailing conditions/denials stay.
    # Original parent text and all spans remain unchanged in the replay proof.
    scope_text = _INDEPENDENT_METRIC.sub('', text)
    return _SCOPE.search(scope_text) or _ROLE.search(scope_text) or _BLOCK.search(scope_text)


class LocalSourceFieldProjectionReceipt(str):
    __slots__ = ()

    def __new__(cls, value, token=None):
        if token is not _TOKEN:
            raise TypeError('Projection receipt requires local verified source replay')
        return str.__new__(cls, value)

    def metadata(self):
        return json.loads(self)

    def __deepcopy__(self, memo):
        return self


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _key(value):
    return re.sub(r'\s+', '', value.strip().rstrip(';；。'))


def _part(text, start, end, role):
    return {'role': role, 'span': [start, end], 'raw_text': text[start:end]}


def _lines(text):
    offset = 0
    result = []
    for physical in text.splitlines(keepends=True):
        body = physical.rstrip('\r\n')
        result.append((offset, offset + len(body), body))
        offset += len(physical)
    return result


def _reject_role(page):
    return page.get('_projection_source_page') or any(key in page for key in _ROLES)


def _project(text, label):
    """Return source spans plus a lossless value body, for three small forms."""
    lines = _lines(text)
    results = []
    if label == '控温范围':
        # A single-model table with explicit tab boundaries. Multirow or
        # ambiguous headers are refused instead of selecting by target values.
        for i, (start, end, header) in enumerate(lines):
            cells = header.split('\t')
            if (cells != ['型号', '容积', '外形尺寸/内胆尺寸W*D*H（mm）', '控温范围℃', '控湿范围%RH', '备注']
                    or i + 1 >= len(lines)):
                continue
            row_start, row_end, row = lines[i + 1]
            values = row.split('\t')
            if (len(values) != len(cells) or any(not value.strip() for value in values)
                    or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', values[0])
                    or any(line.strip() for _, _, line in lines[i + 2:])
                    or _unsafe_scope(text[:row_end])):
                continue
            if not re.fullmatch(_RANGE, values[3].strip()):
                continue
            header_start = start + len('\t'.join(cells[:3])) + 1
            value_start = row_start + len('\t'.join(values[:3])) + 1
            # Notes are independent columns, retained verbatim in the proof.
            # Only ordinary temperature precision/fluctuation/uniformity facts
            # are admitted in this tiny checkpoint; conditional notes refuse.
            if not re.fullmatch(rf'温度精度\s*[:：]\s*{_NUMBER}℃[；;]波动度≤{_NUMBER}℃[；;]均匀度\s*[:：]\s*±{_NUMBER}℃', values[5]):
                continue
            results.append({'field_kind': 'single_model_temperature_table',
                'source_span': [start, row_end], 'raw_quote': text[start:row_end],
                'claimed_body': label + '：' + values[3].strip(),
                'field_label': label, 'actual_value': values[3].strip(),
                'parts': [_part(text, header_start, header_start + len(cells[3]), 'column_header'),
                    _part(text, header_start, header_start + len(label), 'field_label'),
                    _part(text, header_start + len(label), header_start + len(cells[3]), 'header_unit'),
                    _part(text, row_start, row_end, 'complete_model_row'),
                    _part(text, row_start, row_start + len(values[0]), 'source_table_model'),
                    _part(text, value_start, value_start + len(values[3]), 'actual_value')],
                'column_index': 3, 'source_table_model': values[0],
                'table_model_context_not_project_identity': True,
                'parent_end': start, 'following_boundary': {'span': [len(text), len(text)], 'text': '', 'kind': 'physical_page_text_end'}})
        return results
    for i, (start, end, line) in enumerate(lines):
        pattern = (r'^\s*(?:★\s*)?(?P<body>核心容量\s*[:：]\s*(?P<value>\d+(?:\.\d+)?\s*L))\s*$'
                   if label == '核心容量' else
                   r'^\s*(?:性能\s*[:：]\s*)?(?P<body>使用温度范围\s*[:：]\s*(?P<value>.+?))\s*$')
        match = re.match(pattern, line)
        if not match or _unsafe_scope(text[:end]):
            continue
        if label == '使用温度范围' and not _MODES.fullmatch(match['value']):
            continue
        following = next(((a, b, s) for a, b, s in lines[i+1:] if s.strip()), None)
        closing = (r'^\s*★\s*控温范围\s*[:：]' if label == '核心容量'
                   else r'^\s*温度分辨率\s*[:：]\s*\d+(?:\.\d+)?\s*℃\s*$')
        if following is None or not re.match(closing, following[2]):
            continue
        body_start, body_end = start + match.start('body'), start + match.end('body')
        label_end = body_start + len(label)
        value_start, value_end = start + match.start('value'), start + match.end('value')
        results.append({'field_kind': 'closed_labeled_value',
            'source_span': [body_start, body_end], 'raw_quote': text[body_start:body_end],
            'claimed_body': text[body_start:body_end], 'field_label': label,
            'actual_value': text[value_start:value_end],
            'parts': [_part(text, body_start, label_end, 'field_label'),
                      _part(text, value_start, value_end, 'actual_value')],
            'parent_end': body_start,
            'following_boundary': {'span': [following[0], following[1]], 'text': following[2], 'raw_quote': following[2]}})
    return results


def build_field_projection(requirement, page):
    req = requirement.get('text', requirement.get('req_text', '')) if isinstance(requirement, dict) else requirement
    if not isinstance(req, str):
        return None
    label_match = re.match(r'^\s*(?:★\s*)?(' + '|'.join(_LABELS) + r')\s*[:：]', req)
    receipt = _page_receipt(page)
    if not label_match or receipt is None or _reject_role(page):
        return None
    if isinstance(requirement, dict) and requirement.get('device_seq') is not None:
        if type(requirement['device_seq']) is not int or requirement['device_seq'] != page['device_seq']:
            return None
    text = page['text']
    matches = _project(text, label_match[1])
    if len(matches) != 1:
        return None
    data = matches[0]
    if data['field_kind'] == 'closed_labeled_value':
        model_lines = list(re.finditer(r'(?m)^\s*(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)', text))
        if len(model_lines) != 1 or _unsafe_scope(model_lines[0][1]):
            return None
        model = model_lines[0]
        data['source_model_context'] = _part(text, model.start(), model.end(), 'source_model_declaration')
        data['source_model_context_not_project_identity'] = True
    parent_end = data.pop('parent_end')
    proof = {'protocol': 'source_field_projection_v1', 'rule': 'source_field_projection_v1',
             **{key: page.get(key) for key in _IDENTITY},
             'page_text_sha256': receipt['page_text_sha256'],
             'requirement_key': _key(req), 'semantic_approval': False,
             'parent_context': {'span': [0, parent_end], 'text': text[:parent_end],
                                'text_sha256': _digest(text[:parent_end])}, **data}
    return {**page, 'text': proof['claimed_body'], 'context_score': 110,
            'literal_clause_match': True,
            _KEY: LocalSourceFieldProjectionReceipt(_json(proof), _TOKEN)}


def field_projection_receipt(candidate):
    if not isinstance(candidate, dict) or _reject_role(candidate):
        return None
    receipt = candidate.get(_KEY)
    if not isinstance(receipt, LocalSourceFieldProjectionReceipt):
        return None
    try:
        proof = receipt.metadata()
        if (proof.get('protocol') != 'source_field_projection_v1'
                or candidate.get('text') != proof.get('claimed_body')
                or any(candidate.get(key) != proof.get(key) for key in _IDENTITY)
                or not _local_source_valid(candidate)):
            return None
        return proof
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        return None


def field_projection_candidates(requirement, page):
    candidate = build_field_projection(requirement, page)
    return [candidate] if candidate is not None else []


def replay_field_projection(requirement, pages, proof, body):
    if (not isinstance(proof, dict) or proof.get('protocol') != 'source_field_projection_v1'
            or not isinstance(body, str) or _key(body) != _key(proof.get('claimed_body', ''))):
        return False
    matches = []
    for page in pages:
        candidate = build_field_projection(requirement, page)
        if candidate is not None and field_projection_receipt(candidate) == proof:
            matches.append(candidate)
    return len(matches) == 1
