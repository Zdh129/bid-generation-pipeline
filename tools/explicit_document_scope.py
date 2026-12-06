"""Pure negative-scope detection for explicit documentwide qualifications.

Only headed/scoped assertions about the listed page/table/preceding content
match. Ordinary examples, a metric's 典型 adjective or the character 不 alone
never match. This function issues no receipt and never approves any fact.
"""
from __future__ import annotations
import re
_PATTERN=re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:备注[:：])?(?P<subject>以上|前述|本页|本节|本表)(?:的)?'
 r'(?:全部|所有|各项)?(?:参数|数据|功能|性能|内容)?(?:全部|所有|各项)?(?:均为|均|为|仅为)?'
 r'(?P<restriction>仅供参考|(?:典型|示例|样例)(?:值|数据|参数|性能|功能)?|选配|不提供|未提供)')


def explicit_document_scope_limits(text):
 if not isinstance(text,str):return []
 # Ignore only horizontal whitespace while preserving an exact original span.
 positions=[i for i,c in enumerate(text) if c not in ' \t']
 compact=''.join(text[i] for i in positions);results=[]
 for match in _PATTERN.finditer(compact):
  a=positions[match.start()];b=positions[match.end()-1]+1
  restriction=match['restriction']
  kind=('reference_only' if restriction=='仅供参考' else 'optional' if restriction=='选配'
        else 'explicit_nonsupply' if restriction in {'不提供','未提供'}
        else 'typical' if restriction.startswith('典型') else 'illustrative')
  results.append({'source_span':[a,b],'raw_quote':text[a:b],'scope_kind':kind,
     'scope_subject_raw':match['subject'],'explicit_restriction_raw':restriction,
     'scope_target':'current_physical_page' if match['subject']=='本页' else 'explicit_listed_or_preceding_scope',
     'does_not_approve_any_fact':True})
 return results
