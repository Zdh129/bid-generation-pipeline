"""Pure, narrow syntax for an independent affirmative next declaration.

This is a closure classifier, never evidence/approval for the next item's facts.
No device vocabulary, model, numeric value, reference answer or mask is used.
"""
import re
from source_claims import _BLOCK, _ROLE

_FORBIDDEN = re.compile(r'条件|若|如果|当|在|仅|只有|除非|测试|试验|样品|样本|环境|'
    r'前述|上述|以上|本条|该条|此条|这项|此项|满足|选配|可选|另购|演示|示例|样例|典型|型号|'
    r'才|之后|以后|后(?!置)|时(?:可|方|能)|一旦|便可|便能|即可|方可|合适|符合|完成|达到|适用|无')
_NUMBER = re.compile(r'[\d零〇一二三四五六七八九十百千万亿两壹贰叁肆伍陆柒捌玖拾佰仟]')
_LEADING = re.compile(r'(?P<verb>配备|具有|采用)(?P<object>[\u4e00-\u9fffA-Za-z、]{2,50})')
_ADDITIONAL = re.compile(r'(?P<verb>配备|具有|采用|具备|拥有|提供)(?P<object>[\u4e00-\u9fffA-Za-z、]{2,50})')
_SUBJECT_ACTION = re.compile(r'(?P<subject>[\u4e00-\u9fffA-Za-z、]{2,30})(?P<modal>可以|能够|可|能)(?P<action>[\u4e00-\u9fff]{1,24})')
_DEICTIC_TOKEN = re.compile(r'(?:该|其|这|此|相应|对应|相关|同类|同样|所述|所需|所列)')


def classify_affirmative_closing(text):
    if not isinstance(text, str) or not text.strip(): return None
    compact = re.sub(r'\s+', '', text).rstrip('。；;')
    if _FORBIDDEN.search(compact) or _NUMBER.search(compact) or _BLOCK.search(compact) or _ROLE.search(compact): return None
    clauses = []
    matches = list(re.finditer(r'[^，,；;]+', text))
    for index, match in enumerate(matches):
        original = match[0].strip(); value = re.sub(r'\s+', '', original).rstrip('。')
        parsed = (_LEADING if index == 0 else _ADDITIONAL).fullmatch(value)
        role = 'leading_affirmative_verb_object' if index == 0 else 'additional_affirmative_verb_object'
        if parsed is None and index:
            parsed = _SUBJECT_ACTION.fullmatch(value); role = 'explicit_subject_modal_action'
        if parsed is None: return None
        # An unresolved "that/its/these/corresponding" object or subject is
        # not a self-contained new declaration, even after an affirmative verb.
        # Reject it rather than dropping the reference and signing the rest.
        if any(_DEICTIC_TOKEN.search(part) for key, part in parsed.groupdict().items()
               if key in {'object', 'subject'} and part is not None): return None
        clauses.append({'role': role, 'relative_span': list(match.span()), 'raw_clause': match[0],
                        'literal_parts': parsed.groupdict()})
    if not clauses: return None
    return {'grammar': 'independent_nonnumeric_affirmative_verb_object_AND_v1',
            'complete_original_text': text, 'clauses_AND': clauses,
            'no_numeric_conditions_negation_scope_or_backreference': True,
            'no_fact_or_supply_approval_issued': True}
