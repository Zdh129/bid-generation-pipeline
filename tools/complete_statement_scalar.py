"""STAGED: one literal point-to-bound entailment in a complete source frame.

All requested text, AND members, objects, qualifiers, values and unit case must
already be present in one closed local statement. Only a single nonstrict
relation is inserted by the request. The public body remains the actual source
point. No keyword score, threshold substitution, model choice or unit conversion
is performed. This first checkpoint accepts original confirmation pages only;
tables and offered-column projections are deliberately outside its authority.
"""
from __future__ import annotations
import hashlib
import json
import re
from decimal import Decimal

from source_claims import _page_receipt, _IDENTITY
from source_field_projection import _unsafe_scope
from explicit_document_scope import explicit_document_scope_limits
from affirmative_closing import classify_affirmative_closing

_TOKEN = object()
_RECEIPT = '_verified_complete_statement_scalar_receipt'
_RAW = '_complete_statement_original_page_text'
_PROTOCOL = 'complete_statement_same_literal_scalar_v1'
_ROLES = ('source_column', 'offered_column', '_verified_offered_column_receipt')
_SERIAL = re.compile(r'^\s*★?\s*(?P<n>\d+)(?:、|[.．](?![\d.．]))\s*')
_MODEL = re.compile(r'(?m)^[ \t]*(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)')
_OP = re.compile(r'>=|<=|≥|≤|不小于|不少于|不低于|不大于|不超过|不高于|大于等于|小于等于')
_UNITS = ('%RH', 'r/min', 'rpm', 'MHz', 'kHz', 'Hz', 'μg', 'µg', 'mg', 'kg', 'g',
          'μm', 'µm', 'mm', 'cm', 'nm', 'm', 'mL', 'ml', 'L', 'kW', 'kw', 'W',
          'mV', 'V', 'mA', 'A', '°C', '℃', 'min', 's', 'S', 'h', '%', '英寸',
          '段', '个', '路', '种', '组', '次', '套')
_SCALAR = re.compile(r'(?P<value>\d+(?:\.\d+)?)(?P<unit>' + '|'.join(map(re.escape, sorted(_UNITS, key=len, reverse=True))) + r')')
_FORBIDDEN_LABEL = re.compile(r'型号|订货|编号|代码|版本|序列|批号|图号|证书|日期|地址|电话|范围|量程|区间')
_PARENT = re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:(?:以下(?:各项|参数|数据|性能|功能)?|本页(?:参数|数据|性能|功能)?)(?:均为|均|为|仅为)?\s*)?(?:典型|示例|样例)(?:数据|值|参数|性能|功能)?\s*[:：]|(?:样品条件|载荷条件|测试条件|测量条件|环境条件|适用条件)\s*[:：]')


class LocalCompleteStatementScalarReceipt(str):
    __slots__ = ()
    def __new__(cls, value, token=None):
        if token is not _TOKEN:
            raise TypeError('Local source replay is required')
        return str.__new__(cls, value)
    def metadata(self):
        return json.loads(self)
    def __deepcopy__(self, memo):
        return self


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _key(text):
    # No punctuation, decimal, case, compatibility-unit or delimiter folding.
    return re.sub(r'\s+', '', text)


def _part(raw, a, b, role):
    return {'role': role, 'span': [a, b], 'raw_text': raw[a:b]}


def _frame(source, requirement):
    """Pure comparison only: this alone is NOT a local-source authority."""
    actual, requested = _key(source), _key(requirement)
    operators = list(_OP.finditer(requested))
    if len(operators) != 1 or _OP.search(actual):
        return None
    operator = operators[0]
    if requested[:operator.start()] + requested[operator.end():] != actual:
        return None
    point = _SCALAR.match(actual, operator.start())
    if not point:
        return None
    a, b = point.span()
    if (a and actual[a - 1] in '0123456789.+-±~～—–－/×*eE'
            or b < len(actual) and (re.match(r'[A-Za-z0-9.]', actual[b])
                                   or actual[b] in '+-~～—–－/×*')):
        return None
    if b < len(actual) and actual[b] not in ',，;；。()（）':
        return None
    # A full multi-property statement is required. Single scalar fields stay
    # with their own existing typed protocols, not this new adapter.
    if not re.search(r'[,，;；]', actual):
        return None
    clause_start = max(actual.rfind(c, 0, a) for c in ',，;；') + 1
    following_delimiters = [actual.find(c, b) for c in ',，;；。' if actual.find(c, b) >= 0]
    clause_end = min(following_delimiters) if following_delimiters else len(actual)
    if re.search(r'或|任选|[~～—–－]|\d(?:到|至)\d', actual[clause_start:clause_end]):
        return None
    prefix = actual[clause_start:a]
    if _FORBIDDEN_LABEL.search(prefix):
        return None
    if re.fullmatch(r'[^\d:：]{2,70}(?:段数|数量|通道数|接口数|程序数|次数)', prefix):
        if point['unit'] not in {'段', '个', '路', '种', '组', '次', '套'} or not re.fullmatch(r'[1-9]\d*', point['value']):
            return None
        binding = {'role': 'explicit_named_discrete_count', 'source_label_literal': prefix}
    elif (point['unit'] == '%' and re.fullmatch(r'[\u4e00-\u9fff]{1,30}(?:率|比例|效果)', prefix)):
        if not Decimal('0') <= Decimal(point['value']) <= Decimal('100'):
            return None
        binding = {'role': 'explicit_named_percentage_property', 'source_label_literal': prefix,
                   'unit_literal': '%', 'valid_percentage_domain': ['0', '100'],
                   'no_fraction_to_percent_conversion': True,
                   'capability_maximum_or_may_reach_not_a_minimum_guarantee': True}
    elif re.fullmatch(r'[^:：]{2,80}[:：]', prefix) and re.search(r'[\u4e00-\u9fff]', prefix):
        # A colon glued to the tail of a comma-separated function list is not
        # an independently closed field label (e.g. 断电参数记忆内容积).
        if clause_start == 0 or actual[clause_start - 1] not in ';；':
            return None
        if not re.search(r'[\u4e00-\u9fff）)]\s*[:：]$', prefix):
            return None
        binding = {'role': 'explicit_named_scalar_field', 'source_label_literal': prefix[:-1]}
    else:
        return None
    if _unsafe_scope(source):
        return None
    if re.findall(r'\d+(?:\.\d+)?', actual) != re.findall(r'\d+(?:\.\d+)?', requested):
        return None
    target = '>=' if operator[0] in {'>=', '≥', '不小于', '不少于', '不低于', '大于等于'} else '<='
    return {'type': 'complete_same_frame_single_point_entailment',
            'source_relation': '=', 'source_value_literal': point['value'],
            'source_unit_literal': point['unit'], 'target_relation': target,
            'target_value_literal': point['value'], 'target_unit_literal': point['unit'],
            'scalar_binding': binding, 'source_point_compact_span': [a, b],
            'request_only_added_relation_compact_span': list(operator.span()),
            'request_relation_literal': operator[0], 'complete_source_frame_key': actual,
            'complete_requested_frame_after_relation_removal': actual,
            'all_original_numeric_literals': re.findall(r'\d+(?:\.\d+)?', actual),
            'unit_case_and_all_AND_members_objects_qualifiers_unchanged': True,
            'public_body_keeps_original_point_not_request_bound': True,
            'bound_scope': 'same_declared_typical_metric' if '典型' in actual else 'same_complete_declared_actual_property',
            'no_general_or_worst_case_guarantee': True,
            'directional_entailment_not_full_logical_equivalence': True,
            'no_unit_conversion_rounding_or_better_value_threshold_replacement': True}


def _statements(raw):
    lines = [m for m in re.finditer(r'[^\r\n]+', raw) if m[0].strip()]
    for i, line in enumerate(lines):
        prefix = _SERIAL.match(line[0])
        if not prefix:
            continue
        j = i + 1
        while j < len(lines) and not _SERIAL.match(lines[j][0]):
            j += 1
        if j == len(lines):
            continue
        following = lines[j]
        next_prefix = _SERIAL.match(following[0])
        next_body = following[0][next_prefix.end():]
        # A same-level affirmative declaration can be headed by a labelled
        # field or an explicit subject+predicate (e.g. 摇床内胆为...). A bare
        # unknown continuation/condition is not a closing field.
        if int(next_prefix['n']) != int(prefix['n']) + 1:
            continue
        standard_close = (re.match(r'[\u4e00-\u9fff]{2,18}(?:[:：]|为|采用|具有|配备|具备)', next_body)
                and not re.search(r'^(?:备注|说明|条件|以上|前述|仅|适用|供货范围|'
                             r'(?:测试|测量|环境|工作|使用|载荷|样品)(?:条件|范围))', _key(next_body)))
        extra_close = None
        if not standard_close:
            k = j + 1
            while k < len(lines) and not _SERIAL.match(lines[k][0]): k += 1
            # The complete next statement must itself have a real following
            # same-level numbered boundary. A first physical line is not the
            # entire next item and cannot hide a wrapped condition.
            if k == len(lines) or int(_SERIAL.match(lines[k][0])['n']) != int(next_prefix['n']) + 1:
                continue
            close_a, close_b = following.start() + next_prefix.end(), lines[k - 1].end()
            grammar = classify_affirmative_closing(raw[close_a:close_b])
            if grammar is None: continue
            extra_close = {'body_span': [close_a, close_b], 'grammar': grammar,
                           'next_item_boundary': {'span': list(lines[k].span()), 'text': lines[k][0]}}
        a, b = line.start() + prefix.end(), lines[j - 1].end()
        form = {'start': a, 'end': b, 'quote': raw[a:b], 'declaration_start': line.start(),
               'following_boundary': {'span': list(following.span()), 'text': following[0]}}
        if extra_close is not None:
            form['following_boundary'] = {'span': [following.start(), close_b],
                'text': raw[following.start():close_b], 'independent_closing_grammar': extra_close}
        yield form


def _authority(page):
    if (not isinstance(page, dict) or page.get('kind') != 'confirm' or page.get('_projection_source_page')
            or any(k in page for k in _ROLES)
            or any('偏离' in str(page.get(k, '')) for k in ('file', 'source_file', 'source_path'))):
        return None
    return _page_receipt(page)


def complete_statement_candidates(requirement, page, *, all_pages=None):
    req = requirement.get('text', requirement.get('req_text')) if isinstance(requirement, dict) else requirement
    if not isinstance(req, str) or not req.strip() or not _authority(page) or type(page['page']) is not int or page['page'] != 1:
        return []
    if isinstance(requirement, dict) and (requirement.get('needs_review') is True
            or requirement.get('device_seq') is not None and (type(requirement['device_seq']) is not int or requirement['device_seq'] != page['device_seq'])):
        return []
    raw = page['text']; models = list(_MODEL.finditer(raw))
    if len(models) != 1:
        return []
    # The current verified page is authoritative even when an optional peer
    # list is empty; caller-provided list shape cannot erase its restrictions.
    if explicit_document_scope_limits(raw) or _unsafe_scope(raw):
        return []
    pages = list(all_pages) if all_pages is not None else [page]
    for other in pages:
        if other.get('device_seq') != page['device_seq'] or not _authority(other):
            continue
        if any(_key(m[1]) != _key(models[0][1]) for m in _MODEL.finditer(other['text'])):
            return []
        if (all(other.get(k) == page.get(k) for k in ('source_file', 'source_path', 'source_sha256'))
                and (explicit_document_scope_limits(other['text']) or _unsafe_scope(other['text']))):
            return []
    claims = []
    for statement in _statements(raw):
        graph = _frame(statement['quote'], req)
        if graph is None or models[0].end() > statement['declaration_start']:
            continue
        if ('independent_closing_grammar' in statement['following_boundary']
                and graph['scalar_binding']['role'] != 'explicit_named_percentage_property'):
            continue
        parent = raw[:statement['declaration_start']]
        if _unsafe_scope(parent) or _PARENT.search(parent):
            continue
        positions = [i for i in range(statement['start'], statement['end']) if not raw[i].isspace()]
        x, y = graph['source_point_compact_span']
        scalar = _part(raw, positions[x], positions[y - 1] + 1, 'exact_original_named_scalar_point')
        proof = {'protocol': _PROTOCOL, **{k: page.get(k) for k in _IDENTITY},
                 'requirement_key': _key(req), 'page_text_sha256': _sha(raw),
                 'raw_quote': statement['quote'], 'claimed_body': statement['quote'],
                 'source_span': [statement['start'], statement['end']],
                 'source_span_basis': 'physical_source_page_text',
                 'parts': [_part(raw, statement['start'], statement['end'], 'complete_original_AND_statement'), scalar],
                 'parent_context': {'span': [0, statement['declaration_start']], 'text': parent, 'text_sha256': _sha(parent)},
                 'following_boundary': statement['following_boundary'],
                 'source_model_context': {'span': list(models[0].span()), 'raw_quote': models[0][0],
                                          'not_a_project_model_approval': True},
                 'semantic_graph': graph, 'authority_receipt': _authority(page),
                 'source_facts_and_all_qualifiers_preserved': True}
        claims.append({**page, 'text': proof['claimed_body'], _RAW: raw, 'context_score': 110,
                       'literal_clause_match': True, _RECEIPT: LocalCompleteStatementScalarReceipt(_json(proof), _TOKEN)})
    return claims if len(claims) == 1 else []


def complete_statement_receipt(candidate):
    if not isinstance(candidate, dict) or not isinstance(candidate.get(_RECEIPT), LocalCompleteStatementScalarReceipt):
        return None
    try:
        proof = candidate[_RECEIPT].metadata()
        page = {**candidate, 'text': candidate[_RAW]}
        if (not _authority(page) or candidate.get('text') != proof['claimed_body']
                or _json({k: candidate.get(k) for k in _IDENTITY}) != _json({k: proof.get(k) for k in _IDENTITY})
                or _sha(page['text']) != proof['page_text_sha256']
                or page['text'][slice(*proof['source_span'])] != proof['raw_quote']):
            return None
        return proof
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return None


def replay_complete_statement(requirement, pages, proof, body):
    if not isinstance(proof, dict) or proof.get('protocol') != _PROTOCOL or proof.get('claimed_body') != body:
        return False
    try:
        expected = _json(proof)
        return sum(_json(complete_statement_receipt(c)) == expected for page in pages
                   for c in complete_statement_candidates(requirement, page, all_pages=pages)) == 1
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return False
