"""Coverage of complete mass-measurement ranges with independently typed ends."""
from decimal import Decimal
import re
import unicodedata

_N = r'\d+(?:\.\d+)?'
_U = r'(?:kg|mg|μg|g)'
_RANGE = re.compile(rf'^(?:称量范围|测量范围|量程)(?:至少覆盖)?[:：]?'
                    rf'(?P<low>{_N})(?P<low_unit>{_U})?[~～－—–-]'
                    rf'(?P<high>{_N})(?P<unit>{_U})$')
_GRAMS = {'g': Decimal(1), 'kg': Decimal(1000), 'mg': Decimal('.001'),
          'μg': Decimal('.000001')}


def _parse(text):
    text = unicodedata.normalize('NFKC', text).strip()
    text = re.sub(r'^\s*[★☆]\s*', '', text)
    text = re.sub(r'^\d+\s*[、.](?!\d)\s*', '', text)
    text = re.sub(r'\s+', '', text).rstrip(';。.')
    match = _RANGE.fullmatch(text)
    if match is None:
        return None
    low = Decimal(match['low']) * _GRAMS[match['low_unit'] or match['unit']]
    high = Decimal(match['high']) * _GRAMS[match['unit']]
    return (low, high) if 0 <= low < high else None


def compare_mass_measurement_range(requirement, offered):
    """Compare range coverage, retaining the original source string elsewhere."""
    if not isinstance(requirement, str) or not isinstance(offered, str):
        return None, ''
    requested, actual = _parse(requirement), _parse(offered)
    if requested is None or actual is None:
        return None, ''
    note = (f'质量测量范围端点分别换算：要求{requested[0]}–{requested[1]}g，'
            f'来源{actual[0]}–{actual[1]}g；原始实际值及单位不改写')
    if actual[0] > requested[0] or actual[1] < requested[1]:
        return '负偏离', note + '；未覆盖完整要求范围'
    return ('无偏离' if actual == requested else '正偏离'), note
