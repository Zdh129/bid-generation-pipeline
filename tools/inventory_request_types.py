"""Pure inventory grammar. Source membership never implies a missing quantity."""
import re

_COUNT = r'[1-9][0-9]*'
_OBJECTS = ('一级验证标准液', '一级标准液', '硅油', '碱性电池', '样品池', '主机', '比色皿')
_CLASSIFIERS = {'比色皿': {'只', '个'}, '样品池': {'只', '个'}, '碱性电池': {'节'}, '主机': {'台'}}

def compact(text):
    return re.sub(r'\s+', '', text) if isinstance(text, str) else ''

def parse_source_item(raw):
    """Read one complete printed item. No unit/quantity/material inference."""
    value = compact(raw)
    m = re.fullmatch(r'(?P<spec>\d+(?:\.\d+)?(?:cm|mm))(?P<material>石英|玻璃)比色皿(?P<n>'+_COUNT+r')(?P<c>只|个)', value)
    if m:
        return {'object': '比色皿', 'material': m['material'], 'specification': m['spec'],
                'count': m['n'], 'classifier': m['c'], 'raw': raw}
    m = re.fullmatch(r'装在密封小瓶中的(?P<product>[A-Za-z][A-Za-z0-9-]*)一级标准液', value)
    if m:
        return {'object': '一级标准液', 'count': None, 'raw': raw,
                'product': m['product'], 'container': '装在密封小瓶中的'}
    m = re.fullmatch(r'(?P<n>\d+(?:\.\d+)?)NTU的一级验证标准液', value)
    if m:
        return {'object': '一级验证标准液', 'count': None, 'raw': raw,
                'reference_value': m['n'], 'reference_unit': 'NTU'}
    if value in {'一级标准液', '一级验证标准液', '硅油', '用户手册'}:
        return {'object': value, 'count': None, 'raw': raw}
    m = re.fullmatch(r'(?P<n>'+_COUNT+r')(?P<c>个|只|节)(?P<object>样品池|碱性电池)', value)
    if m and m['c'] in _CLASSIFIERS[m['object']]:
        return {'object': m['object'], 'count': m['n'], 'classifier': m['c'], 'raw': raw}
    m = re.fullmatch(r'(?P<object>[\u4e00-\u9fff]{2,12})(?P<n>'+_COUNT+r')(?P<c>台|个|只|本|根|套|节)', value)
    if m and (m['object'] not in _CLASSIFIERS or m['c'] in _CLASSIFIERS[m['object']]):
        return {'object': m['object'], 'count': m['n'], 'classifier': m['c'], 'raw': raw}
    m = re.fullmatch(r'(?P<model>[A-Za-z0-9][A-Za-z0-9_-]*)(?P<name>[\u4e00-\u9fff]{2,15})主机', value)
    if m:
        return {'object': '主机', 'count': None, 'model': m['model'], 'raw': raw,
                'source_object_literal': m['name']+'主机'}
    return None

def parse_inventory_request(raw):
    text = compact(raw).rstrip('。;；')
    text = re.sub(r'^(?:(?:配套|配备)(?:的)?|包含|含)', '', text)
    parts = re.split(r'[及和、]', text)
    if not parts or any(not x for x in parts):
        return None
    result = []
    for item in parts:
        m = re.fullmatch(r'(?P<material>石英|玻璃)?(?P<object>'+ '|'.join(_OBJECTS) +r')'
            r'(?:(?P<op>≥|不少于|至少)?(?P<n>'+_COUNT+r')(?P<c>台|个|只|节))?'
            r'(?:[（(]规格[:：](?P<spec>\d+(?:\.\d+)?(?:cm|mm))[）)])?', item)
        if not m or m['material'] and m['object'] != '比色皿':
            return None
        if m['n'] and m['c'] not in _CLASSIFIERS.get(m['object'], set()):
            return None
        result.append({'object': m['object'], 'material': m['material'], 'specification': m['spec'],
                       'count': m['n'], 'classifier': m['c'],
                       'relation': 'membership' if m['n'] is None else 'minimum' if m['op'] else 'exact_group'})
    if len({(x['object'], x['material'], x['specification']) for x in result}) != len(result):
        return None
    return {'kind': 'complete_inventory_request', 'items': result}

def compare_inventory(request, members):
    """Diagnostic only; one source group must cover each explicit request atom."""
    if (not isinstance(request, dict) or request.get('kind') != 'complete_inventory_request'
            or not isinstance(request.get('items'), list) or not request['items']
            or not isinstance(members, list) or not members):
        return None
    for m in members:
        if (not isinstance(m, dict) or type(m.get('object')) is not str or not m['object']
                or m.get('count') is not None and (type(m['count']) is not str or not re.fullmatch(_COUNT, m['count']))):
            return None
        if m.get('count') is not None and m['object'] in _CLASSIFIERS and m.get('classifier') not in _CLASSIFIERS[m['object']]:
            return None
    matches = []
    for item in request['items']:
        if (not isinstance(item, dict) or item.get('object') not in _OBJECTS
                or not {'object', 'material', 'specification', 'count', 'classifier', 'relation'} <= set(item)
                or any(item.get(k) is not None and type(item[k]) is not str for k in ('material', 'specification', 'classifier'))
                or item.get('relation') not in {'membership', 'minimum', 'exact_group'}
                or item.get('relation') == 'membership' and item.get('count') is not None
                or item.get('relation') != 'membership' and (type(item.get('count')) is not str or not re.fullmatch(_COUNT, item['count']))):
            return None
        same = [m for m in members if m.get('object') == item['object']]
        if item['material']:
            same = [m for m in same if m.get('material') == item['material']]
        if item['specification']:
            same = [m for m in same if m.get('specification') == item['specification']]
        if not same:
            return None
        if item['relation'] == 'membership':
            matches.append({'requested': item, 'source_members': same}); continue
        if any(type(m.get('count')) is not str or not re.fullmatch(_COUNT, m['count']) for m in same):
            return None
        if any(m.get('classifier') not in _CLASSIFIERS.get(item['object'], set()) for m in same):
            return None
        if item['relation'] == 'exact_group':
            # Bare generic2 does not prove that coexisting quartz2/glass4 is
            # an exact scalar2. No group selection or summed6 is synthesized.
            if len(same) != 1 or same[0]['count'] != item['count']:
                return None
        elif not any(int(m['count']) >= int(item['count']) for m in same):
            return None
        matches.append({'requested': item, 'source_members': same})
    return {'diagnostic_only': True, 'within_requested_bounds': True,
            'rule': 'complete_declared_inventory_membership_or_explicit_group_count',
            'matches': matches, 'source_members_not_merged_or_recounted': True}
