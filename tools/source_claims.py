"""Closed, single-line source fields with local runtime receipts and replay.

Provider JSON flags never create receipts. Values are not inferred, truncated,
joined across lines, synonym-expanded or replaced by required values.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re

_TOKEN = object()
_PAGE_KEY = '_local_source_page_receipt'
_CLAIM_KEY = '_verified_source_claim_receipt'
_IDENTITY = ('source_file', 'source_path', 'source_sha256', 'file', 'device_seq', 'page', 'kind')


class _Receipt(str):
    __slots__ = ()

    def __new__(cls, value, token=None):
        if token is not _TOKEN:
            raise TypeError('Local source receipts are issued by local verification only')
        return str.__new__(cls, value)

    def metadata(self):
        return json.loads(self)

    def __deepcopy__(self, memo):
        return self


class LocalSourcePageReceipt(_Receipt):
    __slots__ = ()


class LocalSourceClaimReceipt(_Receipt):
    __slots__ = ()


def _digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _body(text):
    return text.strip().rstrip(';；。.').rstrip()


def _key(text):
    # Case, numeric symbols, units, internal punctuation and all qualifiers stay.
    return re.sub(r'\s+', '', _body(text))


def _local_source_valid(page):
    if (page.get('verification_status') not in {'auto_passed', 'human_verified', 'verified', 'approved'}
            or page.get('needs_review') is not False
            or type(page.get('device_seq')) is not int or page['device_seq'] < 1
            or type(page.get('page')) is not int or page['page'] < 1
            or page.get('kind') not in {'confirm', 'brochure', 'other'}
            or not isinstance(page.get('text'), str) or not page['text'].strip()
            or not isinstance(page.get('source_file'), str) or not page['source_file']):
        return False
    name = page.get('source_path')
    if not isinstance(name, str) or not name or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', name):
        return False
    path = Path(name)
    if not path.is_file() or path.suffix.lower() != '.pdf':
        return False
    if (not re.fullmatch(r'[a-f0-9]{64}', str(page.get('source_sha256', '')))
            or hashlib.sha256(path.read_bytes()).hexdigest() != page['source_sha256']):
        return False
    import pymupdf
    with pymupdf.open(path) as pdf:
        return page['page'] <= len(pdf)


def attest_source_page(page):
    """Loader-only attestation; invalid pages remain ordinary, untrusted data."""
    if not isinstance(page, dict):
        return {}
    result = dict(page)
    result.pop(_PAGE_KEY, None)
    result.pop(_CLAIM_KEY, None)
    try:
        if not _local_source_valid(result):
            return result
        proof = {'protocol': 'local_source_page_v1',
                 **{key: result.get(key) for key in _IDENTITY},
                 'page_text_sha256': _digest(result['text']),
                 'verification_status': result['verification_status'], 'needs_review': False}
        result[_PAGE_KEY] = LocalSourcePageReceipt(_json(proof), _TOKEN)
    except (ValueError, OSError, RuntimeError):
        pass
    return result


def _page_receipt(page):
    if not isinstance(page, dict):
        return None
    receipt = page.get(_PAGE_KEY)
    if not isinstance(receipt, LocalSourcePageReceipt):
        return None
    try:
        proof = receipt.metadata()
        if (proof.get('protocol') != 'local_source_page_v1'
                or any(page.get(key) != proof.get(key) for key in _IDENTITY)
                or proof.get('page_text_sha256') != _digest(page['text'])
                or proof.get('verification_status') != page.get('verification_status')
                or page.get('needs_review') is not False or not _local_source_valid(page)):
            return None
        return proof
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        return None


_ROLE = re.compile(r'招标要求|采购要求|需求参数|招标参数|要求值|仅供比较|(?:其他|其它|另一|对照|参考|对比)(?:型号|设备|产品)')
_BLOCK = re.compile(r'仅供参考|可选|选配|可增加配置|需(?:要)?另购|仅当|仅用于|仅适用|仅限|限于|只有|除非|在[^\n。；;]{0,30}条件下|不(?!(?:同|锈|低于|高于|超过|少于|多于|小于|大于))|未|无法|不能|没有|(?:以下|本次|以上|均)[^\n。；;]{0,18}无(?:[\s:：。；;]|$)|(?:^|\n)\s*无\s*[:：]?\s*(?:\n|$)')
_ITEM = re.compile(r'^\s*(?:★\s*)?(?:\d+(?:\.\d+)*\s*[、.．]\s*)?')
_GENERIC = re.compile(r'^(夹具名称及数量|名称及数量)\s*[:：]\s*(.+)$')
_ACCESSORIES = re.compile(r'(?:^|\n)\s*(?:附属品|随机附件|标准配置|仪器配置|配置清单)\s*[:：]')
_NEXT_SECTION = re.compile(r'^\s*(?:\d+(?:\.\d+)*\s*[、.．](?![\d.．])|(?:可增加配置|附属品|随机附件|标准配置|技术参数|规格|产品特点|功能特点)\s*[:：])')
_QUANTITY = re.compile(r'\d+\s*(?:套|件|个|组|只|根|台|副|块|本|张)')


def build_field_claim(requirement, page):
    """Project one complete closed field value; no loose substring matching."""
    req = requirement.get('text', requirement.get('req_text', '')) if isinstance(requirement, dict) else requirement
    if not isinstance(req, str) or not req.strip():
        return None
    receipt = _page_receipt(page)
    if (receipt is None or page.get('_projection_source_page')
            or any(key in page for key in ('source_column', 'offered_column', '_verified_offered_column_receipt'))):
        return None
    if isinstance(requirement, dict) and requirement.get('device_seq') is not None:
        if type(requirement['device_seq']) is not int or requirement['device_seq'] != page['device_seq']:
            return None
    text = page['text']
    offset = 0
    matches = []
    lines = text.splitlines(keepends=True)
    for number, physical in enumerate(lines):
        line = physical.rstrip('\r\n')
        prefix = _ITEM.match(line).end()
        declaration = line[prefix:]
        generic = _GENERIC.match(declaration)
        if generic:
            value_start = prefix + generic.start(2)
            value = line[value_start:]
            kind = 'complete_name_and_quantity_value'
        elif (':' in declaration or '：' in declaration) and _ACCESSORIES.search(text[:offset]):
            value_start, value = prefix, declaration
            kind = 'accessory_label_and_quantity'
        else:
            offset += len(physical); continue
        body = _body(value)
        if (not _QUANTITY.search(body) or _key(body) != _key(req)
                or _ROLE.search(text[:offset] + declaration)
                or _BLOCK.search(text[:offset] + declaration)):
            offset += len(physical); continue
        next_index = next((i for i in range(number + 1, len(lines)) if lines[i].strip()), None)
        next_line = lines[next_index].strip() if next_index is not None else ''
        # A new numbered item/explicit section closes the field. Otherwise an
        # unpunctuated continuation or a standalone postfix denial stays bound.
        if next_line and not _NEXT_SECTION.match(next_line):
            offset += len(physical); continue
        start = offset + value_start + (len(value) - len(value.lstrip()))
        end = start + len(body)
        if text[start:end] != body:
            offset += len(physical); continue
        proof = {'protocol': 'closed_field_v1', 'rule': 'closed_field_v1', 'field_kind': kind,
                 **{key: page.get(key) for key in _IDENTITY},
                 'page_text_sha256': receipt['page_text_sha256'],
                 'requirement_key': _key(req), 'source_span': [offset, offset + len(line)],
                 'raw_quote': line, 'value_span': [start, end], 'claimed_body': body,
                 'parent_context_sha256': _digest(text[:offset]),
                 'parent_context': {'span': [0, offset], 'text': text[:offset],
                                    'text_sha256': _digest(text[:offset])}}
        if next_index is not None and _NEXT_SECTION.match(next_line):
            boundary_start = sum(len(part) for part in lines[:next_index])
            boundary_text = lines[next_index].rstrip('\r\n')
            proof['following_boundary'] = {'span': [boundary_start, boundary_start + len(boundary_text)],
                                           'text': boundary_text, 'raw_quote': boundary_text}
        candidate = {**page, 'text': body, 'context_score': 100, 'literal_clause_match': True,
                     _CLAIM_KEY: LocalSourceClaimReceipt(_json(proof), _TOKEN)}
        matches.append(candidate)
        offset += len(physical)
    return matches[0] if len(matches) == 1 else None


def source_claim_receipt(candidate):
    if not isinstance(candidate, dict):
        return None
    receipt = candidate.get(_CLAIM_KEY)
    if not isinstance(receipt, LocalSourceClaimReceipt):
        return None
    try:
        proof = receipt.metadata()
        if (proof.get('protocol') != 'closed_field_v1'
                or candidate.get('text') != proof.get('claimed_body')
                or any(candidate.get(key) != proof.get(key) for key in _IDENTITY)
                or not _local_source_valid(candidate)):
            return None
        return proof
    except (ValueError, TypeError, KeyError):
        return None


def field_claim_candidates(requirement, page):
    candidate = build_field_claim(requirement, page)
    return [candidate] if candidate is not None else []


def replay_field_claim(requirement, pages, proof, body):
    if (not isinstance(proof, dict) or proof.get('protocol') != 'closed_field_v1'
            or not isinstance(proof.get('claimed_body'), str) or not isinstance(body, str)):
        return False
    if _key(body) != _key(proof.get('claimed_body', '')):
        return False
    matches = []
    for page in pages:
        candidate = build_field_claim(requirement, page)
        if candidate is not None and source_claim_receipt(candidate) == proof:
            matches.append(candidate)
    return len(matches) == 1


replay_source_claim = replay_field_claim
