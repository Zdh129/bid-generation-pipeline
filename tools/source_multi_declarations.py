"""STAGED: finite, locally replayed same-model declaration AND graphs.

No reference text, synonym expansion or cross-device/page assembly. The known
source transcription 检查称量 is not silently rewritten: only original 检重称量
may enter the program graph after a separately verified source import correction.
"""
from __future__ import annotations
import json,re
from decimal import Decimal
from source_claims import _page_receipt,_IDENTITY,_digest
from source_field_projection import _unsafe_scope
from named_properties import _LIMITED_PARENT

_TOKEN=object();_KEY='_verified_multi_declaration_receipt';_RAW='_multi_declaration_original_page_text'
_PROTOCOL='source_multi_declaration_v1'
_ORD=re.compile(r'^\s*(?P<n>[1-9]\d*)[.．、]\s*')
_MODEL=re.compile(r'(?m)^\s*(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)')
_MEMBERS=['基础称量','计件称量','百分比称量','检重称量','统计功能']
_PORTS=['USB-A','USB-C','RS232','以太网']
_SCOPED_LIMITED_PARENT=re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:(?:(?:以下(?:各项|参数|数据|性能|功能)?|本页(?:参数|数据|性能|功能)?)(?:均为|均|为|仅为)?\s*)?(?:典型|示例|样例)(?:数据|值|参数|性能|功能)?|样品条件|载荷条件|测试条件|测量条件|环境条件|适用条件)\s*[:：]')
_RETROACTIVE=re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:以上|前述|本页|本节|本表)[^\n。；;]{0,35}(?:典型|示例|样例|仅供参考|选配|不提供|未提供|仅适用|仅用于)')

class LocalMultiDeclarationReceipt(str):
 def __new__(cls,value,token=None):
  if token is not _TOKEN:raise TypeError('Local complete multi-declaration verification required')
  return str.__new__(cls,value)
 def metadata(self):return json.loads(self)
 def __deepcopy__(self,memo):return self


def _json(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def _key(text):return re.sub(r'\s+','',text).rstrip('。；;')
def _syntax(text):return _key(text).translate(str.maketrans({'：':':','，':','}))
def _req(req):return req.get('text',req.get('req_text','')) if isinstance(req,dict) else req

def _request(req):
 text=_req(req)
 if not isinstance(text,str):return None
 s=_syntax(text)
 # Explicit members delimit the list; dots inside numbers/model names are not
 # treated as generic separators anywhere in this helper.
 separator=r'[.、，,。]'
 programs=separator.join(map(re.escape,_MEMBERS))
 if re.fullmatch('彩色触摸屏,内置8种应用程序,包括'+programs+'等',s):return 'screen_and_builtin_programs'
 if re.fullmatch(r'至少配置4个接口:USB-A[.、,]USB-C[.、,]RS232[.、,]以太网,蓝牙选件,方便(?:链接|连接)外围设备和数据传输',s):
  return 'four_ports_and_data_operations_with_optional_bluetooth'
 return None


def _statements(raw):
 lines=list(re.finditer(r'[^\r\n]+',raw));out=[]
 for i,line in enumerate(lines):
  prefix=_ORD.match(line[0])
  if not prefix:continue
  j=i+1
  while j<len(lines) and not _ORD.match(lines[j][0]) and not re.match(r'^\s*(?:配置\s*[:：]|[一二三四五六七八九十]+[、.．])',lines[j][0]):j+=1
  a=line.start()+prefix.end();b=lines[j-1].end()
  while b>a and raw[b-1].isspace():b-=1
  following=lines[j] if j<len(lines) else None
  out.append({'number':int(prefix['n']),'declaration_span':[line.start(),b],'body_span':[a,b],
      'raw_quote':raw[a:b],'following_boundary':{'span':list(following.span()),'text':following[0]} if following else {'span':[len(raw),len(raw)],'text':''}})
 return out


def _atom(raw,stmt,token):
 # Whitespace-only correspondence keeps original character positions.
 positions=[i for i in range(*stmt['body_span']) if not raw[i].isspace()]
 compact=''.join(raw[i] for i in positions);found=list(re.finditer(re.escape(token),compact))
 if len(found)!=1:return None
 m=found[0];a=positions[m.start()];b=positions[m.end()-1]+1
 return {'atom':token,'span':[a,b],'raw_quote':raw[a:b]}


def _screen_programs(statements):
 results=[]
 for index,a in enumerate(statements[:-1]):
  b=statements[index+1]
  if b['number']!=a['number']+1 or a['following_boundary']['span'][0]!=b['declaration_span'][0]:continue
  m=re.fullmatch(r'(?P<size>\d+(?:\.\d+)?)英寸彩色触摸屏',_syntax(a['raw_quote']))
  if not m or Decimal(m['size'])<=0:continue
  pattern=r'内置8种应用程序,包括'+r'[.、,]'.join(map(re.escape,_MEMBERS))+r'等'
  if not re.fullmatch(pattern,_syntax(b['raw_quote'])):continue
  graph={'operator':'AND','screen':{'size_raw':m['size'],'unit_raw':'英寸','color':'彩色','input':'触摸屏'},
    'programs':{'predicate':'内置','count_raw':'8','count':8,'unit_raw':'种','object':'应用程序',
       'listed_members':list(_MEMBERS),'source_list_nonexhaustive_marker':'等','unlisted_program_names_invented':False}}
  body=m['size']+'英寸彩色触摸屏；内置8种应用程序，包括'+'、'.join(_MEMBERS)+'等。'
  results.append(([a,b],graph,body,[(a,t) for t in (m['size']+'英寸','彩色','触摸屏')]+[(b,t) for t in ['内置8种应用程序',*_MEMBERS,'等']]))
 return results


def _ports(statements):
 results=[]
 for stmt in statements:
  pattern=r'提供4个接口:USB-A[、,]USB-C[、,]RS232[、,]以太网,蓝牙选件,方便连接外围设备和数据传输'
  if not re.fullmatch(pattern,_syntax(stmt['raw_quote'])):continue
  graph={'operator':'AND','ports_count_raw':'4','ports_count':4,'ports':list(_PORTS),
    'Bluetooth':{'role':'optional_member','source_raw':'蓝牙选件','standard_supply_inferred':False},
    'operations':['连接外围设备','数据传输'],'source_predicate':'提供','supply_commitment_inferred':False}
  results.append(([stmt],graph,stmt['raw_quote'].strip().rstrip('。；;'),[(stmt,t) for t in ['提供4个接口',*_PORTS,'蓝牙选件','连接外围设备','数据传输']]))
 return results


def _parent_scope(raw,current,statements):
 a=current['declaration_span'][0];original=raw[:a];screened=list(original);disambiguations=[]
 # Only the immediately previous complete positive tool-free cleaning sentence
 # has this local semantic recipe. No ancestor heading or arbitrary 不 is removed.
 for peer in statements:
  if peer['following_boundary']['span'][0]!=a or peer['declaration_span'][1]>a:continue
  if _syntax(peer['raw_quote'])!='可以不借助工具轻松拆卸天平所有玻璃风罩,便于清洁天平':continue
  atom=_atom(raw,peer,'不借助工具')
  if not atom:return None
  left,right=atom['span'];screened[left:right]=' '*(right-left)
  disambiguations.append({'kind':'closed_positive_tool_free_cleaning_peer','complete_peer':peer,
    'operator_source_span':atom['span'],'operator_raw_quote':atom['raw_quote'],
    'semantic_role':'without_tools_modifier_of_glass_windshield_removal_not_a_denial_of_interfaces',
    'does_not_reset_parent_scope':True,'does_not_apply_to_any_other_not_operator':True})
 scope=''.join(screened)
 if _LIMITED_PARENT.search(scope) or _SCOPED_LIMITED_PARENT.search(scope) or _unsafe_scope(scope):return None
 return {'span':[0,a],'text':original,'text_sha256':_digest(original)},disambiguations


def multi_declaration_candidates(requirement,page,*,all_pages=None):
 rule=_request(requirement)
 if (not rule or not isinstance(page,dict) or page.get('kind')!='confirm'
     or type(page.get('page')) is not int or page['page']!=1):return []
 if (page.get('_projection_source_page') or any('偏离' in str(page.get(k,'')) for k in ('file','source_file','source_path'))
     or any(k in page for k in ('source_column','offered_column','_verified_offered_column_receipt'))):return []
 local=_page_receipt(page)
 if not local:return []
 if isinstance(requirement,dict) and requirement.get('device_seq') is not None:
  if type(requirement['device_seq']) is not int or requirement['device_seq']!=page['device_seq']:return []
 raw=page['text']
 if _RETROACTIVE.search(raw):return []
 # Other already verified physical pages can disprove this same instrument's
 # claim. They never contribute a missing positive atom or a current model.
 doc_keys=tuple(k for k in _IDENTITY if k!='page')
 all_source=list(all_pages) if all_pages is not None else [page]
 related=[];seen=set()
 for other in all_source:
  if (not isinstance(other,dict) or any(other.get(k)!=page.get(k) for k in doc_keys)
      or other.get('_projection_source_page')
      or any(k in other for k in ('source_column','offered_column','_verified_offered_column_receipt'))):continue
  authority=_page_receipt(other)
  if not authority:continue
  identity=(other['page'],authority['page_text_sha256'])
  if identity in seen:continue
  seen.add(identity)
  related.append({'page':other['page'],'text':other['text'],'authority_receipt':authority})
 if not any(p['page']==page['page'] and p['text']==raw for p in related):return []
 relevant=('触摸屏','应用程序') if rule=='screen_and_builtin_programs' else ('接口','USB-A','USB-C','RS232','以太网','蓝牙')
 for original in related:
  if _RETROACTIVE.search(original['text']):return []
  for line in original['text'].splitlines():
   if any(term in line for term in relevant) and _unsafe_scope(line):return []
 models=list(_MODEL.finditer(raw))
 if len(models)!=1:return []
 model=models[0]
 if _unsafe_scope(model[0]):return []
 statements=_statements(raw)
 matches=_screen_programs(statements) if rule=='screen_and_builtin_programs' else _ports(statements)
 results=[]
 for selected,graph,body,atom_requests in matches:
  if model.end()>selected[0]['declaration_span'][0]:continue
  following=selected[-1]['following_boundary']['text'].strip()
  next_number=_ORD.match(following)
  following_value=following[next_number.end():] if next_number else following
  if re.match(r'^(?:样品条件|载荷条件|测试条件|测量条件|环境条件|适用条件|供货范围)\s*[:：]|^(?:仅|只|限于|在)',following_value):continue
  parent=_parent_scope(raw,selected[0],statements)
  if not parent:continue
  context,disambiguations=parent
  atoms=[_atom(raw,stmt,token) for stmt,token in atom_requests]
  if any(atom is None for atom in atoms):continue
  a=selected[0]['declaration_span'][0];b=selected[-1]['declaration_span'][1]
  # Independent fields cannot carry another current model's negative declaration.
  terms=('触摸屏','应用程序') if rule=='screen_and_builtin_programs' else ('接口','USB-A','USB-C','RS232','以太网','蓝牙')
  for peer in statements:
   if peer in selected:continue
   if any(term in peer['raw_quote'] for term in terms) and _unsafe_scope(peer['raw_quote']):break
  else:
   proof={'protocol':_PROTOCOL,'rule':rule,**{k:page.get(k) for k in _IDENTITY},
      'requirement_key':_key(_req(requirement)),'claimed_body':body,'candidate_has_no_final_verdict':True,
      'source_span_basis':'physical_source_page_text','source_span':[a,b],'raw_quote':raw[a:b],
      'page_text_sha256':local['page_text_sha256'],'authority_receipt':local,
      'model_binding':{'span':list(model.span()),'raw_quote':model[0],
        'source_model_raw':model[1],'not_project_identity_confirmation':True},
      'declarations_AND':selected,'property_graph':graph,'all_atomic_source_spans':atoms,
      'all_requested_atoms_bound':True,'all_actual_values_and_optional_roles_retained':True,
      'parent_context':context,'parent_scope_disambiguations':disambiguations,
      'following_boundary':selected[-1]['following_boundary'],
      'no_LCD_HMI_LIMS_or_new_current_supply_inferred':True,
      'first_physical_page_only_no_unseen_ancestor':True,'full_page_retroactive_scope_screened':True,
      'same_original_document_verified_pages_for_conflict_check':related,
      'other_pages_supply_no_positive_atoms':True,'explicit_following_qualifier_not_discarded':True}
   results.append({**page,'text':body,_RAW:raw,'_source_scope_text':raw,
        'context_score':130,'literal_clause_match':True,_KEY:LocalMultiDeclarationReceipt(_json(proof),_TOKEN)})
 return results if len(results)==1 else []


def multi_declaration_receipt(candidate):
 if not isinstance(candidate,dict) or any(k in candidate for k in ('source_column','offered_column','_verified_offered_column_receipt')):return None
 receipt=candidate.get(_KEY)
 if not isinstance(receipt,LocalMultiDeclarationReceipt):return None
 try:
  proof=receipt.metadata();raw=candidate[_RAW];local=_page_receipt({**candidate,'text':raw})
  if (not local or proof.get('protocol')!=_PROTOCOL or candidate.get('text')!=proof.get('claimed_body')
      or any(candidate.get(k)!=proof.get(k) for k in _IDENTITY)
      or local['page_text_sha256']!=proof.get('page_text_sha256')
      or raw[slice(*proof['source_span'])]!=proof['raw_quote']):return None
  return proof
 except (KeyError,TypeError,ValueError,OSError,RuntimeError):return None


def replay_multi_declaration(requirement,pages,proof,body):
 if not isinstance(proof,dict) or proof.get('protocol')!=_PROTOCOL or body!=proof.get('claimed_body'):return False
 try:
  return sum(_json(multi_declaration_receipt(c))==_json(proof) for page in pages
      for c in multi_declaration_candidates(requirement,page,all_pages=pages))==1
 except (TypeError,ValueError,OSError,RuntimeError):return False
