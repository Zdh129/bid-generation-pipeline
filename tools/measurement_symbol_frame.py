"""Pure diagnostic for one closed length field with a printed phi prefix.

This does not issue a source capability, response or verdict. A caller would
still need the complete original declaration, identity and scope replay. Phi
is retained as a printed annotation; no radius/diameter conversion is made.
"""
import re

_PUNCT = str.maketrans({'：': ':', '（': '(', '）': ')'})
_FRAME = re.compile(
    r'(?P<label>(?:板|振荡|震荡|振动|摇板)?振幅|[\u4e00-\u9fff]{0,8}直径):'
    r'(?P<marker>[ΦФφф])(?P<value>\d+(?:\.\d+)?)'
    r'(?P<unit>μm|µm|mm|cm|m)(?P<qualifiers>(?:\([^()]+\))*)')


def parse_frame(text):
    if not isinstance(text, str):
        return None
    key = re.sub(r'\s+', '', text.translate(_PUNCT)).rstrip('。;；')
    match = _FRAME.fullmatch(key)
    return match.groupdict() if match else None


def compare_frames(request, source):
    a, b = parse_frame(request), parse_frame(source)
    if a is None or b is None:
        return None
    if any(a[k] != b[k] for k in ('label', 'value', 'unit', 'qualifiers')):
        return None
    return {
        'diagnostic_only': True, 'authority_issued': False,
        'rule': 'same_complete_length_field_with_printed_phi_annotation',
        'source_frame': b, 'request_frame': a,
        'source_literal_value_unit_and_conditions_untouched': True,
        'radius_or_diameter_conversion_performed': False,
        'response_or_verdict_issued': False,
    }
