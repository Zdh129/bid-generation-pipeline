"""Negative-only retrieval for an explicit closed configuration object.

Counts are never inferred: dropping a requested count here only lets a literal
same-object denial withdraw support. These records never enter positive numeric,
quantity or feature comparison. Full original lines and identity remain.
"""
import re,unicodedata
from source_claims import _page_receipt
from technical_response import quantity_item,negated_claim_context,NEGATING_PREDICATE

_MODEL=re.compile(r'(?m)^\s*(?:设备|投标|产品)?型号\s*[:：]\s*([^\r\n]+)')
_OTHER=re.compile(r'(?:其他|其它|另一|对照|参考|对比)(?:型号|设备|产品)')
_REQUIRED=re.compile(r'招标要求|采购要求|需求参数|招标参数|要求值|仅供比较')


def _at_models(page,start=None):
 matches=list(_MODEL.finditer(page['text']))
 if start is not None:
  previous=[m for m in matches if m.start()<=start]
  return {previous[-1][1].strip()}if previous else set()
 return {m[1].strip()for m in matches}


def _positive_models(candidate,page):
 raw=candidate.get('text')
 if not isinstance(raw,str):return set()
 occurrences=list(re.finditer(re.escape(raw),page['text']))
 if len(occurrences)==1:return _at_models(page,occurrences[0].start())
 values=_at_models(page)
 return values if len(values)==1 else set()


def _excluded_role(page,start,line):
 if _OTHER.search(line)or _REQUIRED.search(line):return True
 role=False
 for before in page['text'][:start].splitlines():
  if re.match(r'^\s*(?:(?:其他|其它|另一|对照|参考|对比)(?:型号|设备|产品)|招标要求|采购要求|需求参数|招标参数|要求值|仅供比较)\s*[:：]',before):role=True
  elif re.match(r'^\s*(?:投标参数|本机配置|供货配置|本机参数)\s*[:：]',before):role=False
 return role


def closed_quantity_object(requirement):
 if not isinstance(requirement,str):return None
 text=unicodedata.normalize('NFKC',requirement).strip().rstrip('。；;.')
 # A closed pack subdivision remains in source/public data. It is not needed
 # to identify the literal object of a no-supply statement.
 text=re.sub(r'\(\s*[1-9]\d*\s*组\s*\)$','',text)
 item=quantity_item(text)
 return item['name'] if item else None


def negative_object_candidates(requirement,pages,positive_candidates):
 name=closed_quantity_object(requirement)
 if not name:return []
 positive_ids={(c.get('source_path'),c.get('source_sha256'),c.get('page'))for c in positive_candidates}
 positive_pages=[p for p in pages if (p.get('source_path'),p.get('source_sha256'),p.get('page'))in positive_ids]
 models=set().union(*(_positive_models(c,p)for c in positive_candidates for p in positive_pages
  if c.get('source_path')==p.get('source_path')and c.get('page')==p.get('page')))if positive_pages else set()
 result=[]
 for page in pages:
  if (_page_receipt(page)is None or any(k in page for k in ('source_column','offered_column','_verified_offered_column_receipt'))):continue
  for line in re.finditer(r'[^\r\n]+',page['text']):
   denied=False
   for clause in re.finditer(r'[^;；。]+',line[0]):
    start=line.start()+clause.start()
    if _excluded_role(page,start,clause[0]):continue
    own=_at_models(page,start)
    if own and models and own.isdisjoint(models):continue
    if (re.search(re.escape(name)+r'(?=$|[\s：:，,；;。.(（\d]|'+NEGATING_PREDICATE+')',clause[0])
        and negated_claim_context(name,clause[0])):denied=True;break
   if denied:
    result.append({**page,'text':line[0],'context_score':110,'negative_only_same_object':True,
     'matched_keys':[name],'source_span':list(line.span()),'_source_scope_text':page['text']})
 return result
