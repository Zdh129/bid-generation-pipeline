"""Compare a vessel's exact nominal volume against a requested selection band.

A nominal 230 L vessel can meet a 230–300 L selection band. This says nothing
about covering a temperature/measurement range, and never rewrites source data.
"""
from decimal import Decimal
import re
import unicodedata

_LABEL = r'(?:容积|内容积|内腔容积|核心容量)'
_NUMBER = r'\d+(?:\.\d+)?'
_UNIT = r'(?:m3|mL|ml|L|l)'
_BAND = re.compile(rf'^{_LABEL}:?(?P<low>{_NUMBER})(?P<low_unit>{_UNIT})?'
                   rf'[~～—–-](?P<high>{_NUMBER})(?P<unit>{_UNIT})$')
_VALUE = re.compile(rf'^{_LABEL}:?(?P<value>{_NUMBER})(?P<unit>{_UNIT})$')
_LITRES = {'L': Decimal(1), 'l': Decimal(1), 'mL': Decimal('.001'),
           'ml': Decimal('.001'), 'm3': Decimal(1000)}


def _text(value):
    value = unicodedata.normalize('NFKC', value or '').strip()
    value = re.sub(r'^\s*[★☆]\s*', '', value)
    value = re.sub(r'^\d+\s*[、.](?!\d)\s*', '', value)
    return re.sub(r'\s+', '', value).rstrip(';。.')


def compare_nominal_capacity(requirement, offered):
    """Return a verdict only for two complete, explicitly labelled records."""
    if not isinstance(requirement, str) or not isinstance(offered, str):
        return None, ''
    band, actual = _BAND.fullmatch(_text(requirement)), _VALUE.fullmatch(_text(offered))
    if band is None or actual is None:
        return None, ''
    low = Decimal(band['low']) * _LITRES[band['low_unit'] or band['unit']]
    high = Decimal(band['high']) * _LITRES[band['unit']]
    value = Decimal(actual['value']) * _LITRES[actual['unit']]
    if not 0 < low <= high or value <= 0:
        return None, ''
    note = f'标称容积选型区间{low}–{high}L，来源确切容积{value}L；实际来源值保持不变'
    return ('无偏离' if low <= value <= high else '负偏离'), note
