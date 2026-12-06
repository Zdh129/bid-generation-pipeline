"""Source-bound layout parts for one closed function-list + capacity grammar.

This adapter issues no semantic approval. The caller must retain and independently
freeze-rejudge the already supported parent. Both layout children are derived from
the parent's freshly reproduced local physical-page normalization proof.
"""
from copy import deepcopy
import hashlib
import json
import re

from supported_normalization import normalization_candidates, normalization_receipt

_PROTOCOL = 'typed_source_display_split_v1'
_SHAPE = 'complete_function_and_capacity_numbered_declaration'
_FUNCTIONS = ('数显限温器', '传感器偏差修正', '温度过冲自整定', '内部参数锁定', '断电参数记忆')
_IDENTITY = ('file', 'page', 'kind', 'source_file', 'source_path', 'source_sha256', 'device_seq')


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _key(value):
    # Whitespace and these field delimiters only; no numeric/unit folding.
    return re.sub(r'\s+', '', value.translate(str.maketrans({'：': ':', '，': ',', '；': ';'})))


def _parent(requirement, judgement, pages):
    req = requirement.get('text', requirement.get('req_text')) if isinstance(requirement, dict) else requirement
    if (not isinstance(req, str) or not isinstance(judgement, dict)
            or judgement.get('req_text') != req
            or judgement.get('verdict') not in {'无偏离', '正偏离', '响应'}
            or any(judgement.get(k) for k in ('source_conflict', 'needs_project_confirmation', 'needs_review'))):
        return None
    if isinstance(requirement, dict) and (requirement.get('needs_review') is True
            or requirement.get('id') != judgement.get('id')
            or type(requirement.get('device_seq')) is not int
            or requirement['device_seq'] != judgement.get('device_seq')):
        return None
    proof = judgement.get('verified_source_claim')
    if (not isinstance(proof, dict) or proof.get('protocol') != 'supported_response_normalization_v1'
            or proof.get('semantic_approval') is not False
            or proof.get('rule') != 'same_literal_boundary_display'
            or not isinstance(proof.get('semantic_graph'), dict)
            or proof.get('semantic_graph', {}).get('field_shape') != _SHAPE
            or proof.get('claimed_body') != judgement.get('offered_text')
            or proof.get('raw_quote') != judgement.get('offered_source_text')):
        return None
    expected = _json(proof)
    hits = [(p, candidate, normalized) for p in pages
            for candidate in normalization_candidates(requirement, p)
            if (normalized := normalization_receipt(candidate)) is not None
            and _json(normalized) == expected]
    if len(hits) != 1:
        return None
    page, candidate, fresh = hits[0]
    mounted = [e for e in judgement.get('evidence', []) if isinstance(e, dict)
               and _json(e.get('verified_source_claim')) == expected
               and e.get('snippet') == fresh['raw_quote']
               and _json(e.get('source_span')) == _json(fresh['source_span'])
               and _json({k: e.get(k) for k in _IDENTITY if k != 'device_seq'})
                   == _json({k: fresh.get(k) for k in _IDENTITY if k != 'device_seq'})]
    if len(mounted) != 1:
        return None
    return req, page, fresh, mounted[0]


def build_typed_split_segments(requirement, judgement, pieces, pages, *, source_binding=None):
    """Return two frozen display rows, or None; never change the parent result."""
    try:
        parent = _parent(requirement, judgement, pages)
        if not parent:
            return None
        req, page, proof, evidence = parent
        if source_binding is not None:
            if (not isinstance(requirement, dict) or not isinstance(source_binding, dict)
                    or set(source_binding) != {'file', 'page', 'source_sha256'}
                    or type(source_binding['page']) is not int or source_binding['page'] < 1
                    or not isinstance(source_binding['file'], str) or not source_binding['file']
                    or not isinstance(source_binding['source_sha256'], str)
                    or not re.fullmatch(r'[0-9a-f]{64}', source_binding['source_sha256'])
                    or not any(_json(source_binding) == _json({k: s.get(k) for k in source_binding})
                               for s in requirement.get('sources', []) if isinstance(s, dict))):
                return None
        if (not isinstance(pieces, list) or len(pieces) != 2
                or any(not isinstance(p, str) or not p for p in pieces) or ''.join(pieces) != req):
            return None
        functional_key = '附加功能:' + ','.join(_FUNCTIONS)
        if _key(pieces[0]) != functional_key:
            return None
        graph = proof['semantic_graph']
        value, unit = graph['source_value_literal'], graph['source_unit_literal']
        if (unit != 'L' or graph['target_value_literal'] != value
                or graph['target_unit_literal'] != unit or graph['target_relation'] != '>='
                or graph['requested_labels'] != ['附加功能', *_FUNCTIONS, '内容积']):
            return None
        if not re.fullmatch(r'内容积:(?:≥|>=|不小于|不少于|不低于|大于等于)' + re.escape(value + unit) + r'[。.;]?', _key(pieces[1])):
            return None
        raw = page['text']
        parts = proof['parts']
        # The reproduced parent's atom span, not a new substring guess, closes
        # the cross-line word 断电参数\n记忆 before the exact label 内容积.
        labels = [p for p in parts if p['role'] == 'same_source_object_or_value_atom'
                  and _key(p['raw_text']) == '内容积']
        if len(labels) != 1:
            return None
        a, b = proof['source_span']; cut = labels[0]['span'][0]
        if not a < cut < b or _key(raw[a:cut]) != functional_key:
            return None
        capacity_key = '内容积:' + value + unit
        if _key(raw[cut:b]).rstrip('。.;') != capacity_key:
            return None
        original_source_parts = [p for p in parts if p['role'] == 'same_source_object_or_value_atom']
        source_atoms = [p for p in original_source_parts if _key(p['raw_text']) in _FUNCTIONS]
        if [_key(p['raw_text']) for p in source_atoms] != list(_FUNCTIONS):
            return None
        binding = {'protocol': _PROTOCOL, 'parent_source_claim_sha256': _sha(_json(proof)),
                   'parent_requirement_sha256': _sha(req), 'parent_judgement_id': judgement['id'],
                   'semantic_approval': False, 'semantic_verdict_unchanged': judgement['verdict'],
                   'source_identity': {k: proof.get(k) for k in _IDENTITY},
                   'page_text_sha256': proof['page_text_sha256'],
                   'complete_parent_raw_quote': proof['raw_quote'], 'complete_parent_source_span': proof['source_span'],
                   'parent_context': deepcopy(proof['parent_context']),
                   'following_boundary': deepcopy(proof['following_boundary']),
                   'source_function_AND': list(_FUNCTIONS), 'function_atom_parts': deepcopy(source_atoms),
                   'capacity_label_is_exactly': '内容积', 'capacity_actual_point_literal': value,
                   'capacity_actual_unit_literal': unit, 'no_parent_or_source_fact_changed': True}
        rows = []
        position = 0
        for index, (piece, span) in enumerate(zip(pieces, ([a, cut], [cut, b]))):
            quote = raw[slice(*span)]
            body = re.sub(r'\s+', '', quote)
            child_evidence = {k: deepcopy(v) for k, v in evidence.items()
                              if k not in {'verified_source_claim', 'source_span', 'snippet'}}
            child_evidence.update(snippet=quote, source_span=span,
                                  source_span_basis='physical_source_page_text')
            rows.append({'source_judgement_id': judgement['id'], 'requirement_segment': piece,
                         'requirement_text': piece, 'span': [position, position + len(piece)],
                         'offered_text': body, 'offered_source_text': quote,
                         'verdict': judgement['verdict'], 'semantic_verdict': judgement['verdict'],
                         'is_full_requirement': False, 'source_conflict': False,
                         'reason': '已支持完整父条款的同源闭合字段展示；保留原实际值和五项功能',
                         'response_format': {'applied': True, 'rule': _PROTOCOL,
                                             'source_whitespace_only_removed': True},
                         'evidence': [child_evidence],
                         'typed_split_binding': {**deepcopy(binding), 'child_index': index,
                                                 'child_source_span': span, 'child_raw_quote': quote}})
            if source_binding is not None:
                rows[-1]['source_binding'] = deepcopy(source_binding)
            position += len(piece)
        return rows
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return None


def replay_typed_split_segments(requirement, judgement, pieces, pages, segments, *, source_binding=None):
    """Freeze gate: reproduce every row/typed span from unchanged local sources."""
    if not isinstance(segments, list):
        return False
    fresh = build_typed_split_segments(requirement, judgement, pieces, pages, source_binding=source_binding)
    try:
        return fresh is not None and _json(fresh) == _json(segments)
    except (TypeError, ValueError):
        return False
