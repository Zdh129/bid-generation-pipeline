"""Staged local source-fact loader. No request, answer or verdict is read here.

Only the server's explicit local pack configuration plus an independently
hash-bound source review can issue a runtime fact receipt. Candidate JSON and
provider approval flags are never authority. No actual pack is enabled by this
module or by importing it.
"""
from copy import deepcopy
from pathlib import Path
import hashlib,json,math,re,unicodedata
from source_claims import _page_receipt
from source_fact_request_types import parse_sd_source_declaration

_TOKEN=object();_KEY='_locally_reviewed_source_facts';_PROTOCOL='local_reviewed_source_fact_v1'
_ID=('file','page','kind','source_file','source_path','source_sha256')
_FORBIDDEN={'req_text','requirement_id','request_id','claimed_body','offered_text','verdict','score','max_points','expected','target_value'}
_N=r'[-+]?\d+(?:\.\d+)?'
_DRY=re.compile(rf'干燥温度范围[:：](?P<lo>{_N})(?P<sep>[-~～—–－])(?P<hi>{_N})(?P<unit>℃)[，,]温度调节增量[:：](?P<step>{_N})(?P<stepunit>℃)')
_AMBIENT=re.compile(rf'工作环境[:：]温度(?P<lo>{_N})(?P<sep>[-~～—–－])(?P<hi>{_N})(?P<u>℃)[，,](?P<rh>湿度(?P<rhv>{_N})(?P<rhu>%RH)(?P<rhr>以下))[，,](?P<gas>无腐蚀性气体)')

class LocalReviewedSourceFactReceipt(str):
 def __new__(cls,value,token=None):
  if token is not _TOKEN:raise TypeError('Explicit local pack/review configuration required')
  return str.__new__(cls,value)
 def metadata(self):return json.loads(self)
 def __deepcopy__(self,memo):return self


def _json(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _sha(text):return hashlib.sha256(text.encode()).hexdigest()
def _file_sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def _read(path):return json.loads(Path(path).read_text())
def _compact(text):return re.sub(r'\s+','',text)
def _compat(text):return unicodedata.normalize('NFKC',_compact(text))
def _strict_equal(a,b):return _json(a)==_json(b)
def _path(root,value):
 if not isinstance(value,str)or not value:raise ValueError('Fact config path required')
 p=Path(value);return p if p.is_absolute()else Path(root)/p

def _no_answer_fields(v):
 if isinstance(v,dict):
  if set(v)&_FORBIDDEN:raise ValueError('Source facts cannot contain requirement answers or scores')
  for q in v.values():_no_answer_fields(q)
 elif isinstance(v,list):
  for q in v:_no_answer_fields(q)

def _part(part,text):
 if not isinstance(part,dict):raise ValueError('Source part required')
 span=part.get('span')
 if (not isinstance(span,list)or len(span)!=2 or any(type(i)is not int for i in span)
     or not 0<=span[0]<=span[1]<=len(text)or text[slice(*span)]!=part.get('raw_text')
     or _sha(part['raw_text'])!=part.get('text_sha256')):raise ValueError('Exact source span/hash mismatch')
 return span


def _model(meta,text):
 binding=meta.get('source_model_binding',{})
 if 'literal_source_label'in binding:
  p=binding['literal_source_label'];_part(p,text)
  m=re.fullmatch(r'(?:投标|设备)?型号[:：](.+)',_compact(p['raw_text']))
  if not m:raise ValueError('Explicit source model label required')
  return m[1]
 model=binding.get('literal_source_model');part=binding.get('literal_row_model_part')
 if not isinstance(model,str)or not model or binding.get('single_row_count')!=1 or type(binding.get('single_row_count'))is not int:raise ValueError('Unique source table model required')
 _part(part,text)
 if part['raw_text']!=model:raise ValueError('Source row model mismatch')
 return model


def _native_humidity(fact,page,source_model):
 import pymupdf
 binding=fact.get('native_binding')
 if not isinstance(binding,dict)or binding.get('whole_native_text_equal_to_reviewed_transcription_claimed')is not False:raise ValueError('Separate native header/row binding required')
 with pymupdf.open(page['source_path'])as pdf:
  physical=pdf[page['page']-1];native=physical.get_text();rect=list(physical.rect)
  if _sha(native)!=binding.get('native_page_text_sha256'):raise ValueError('Native text revision changed')
  actual=[]
  for block in physical.get_text('dict')['blocks']:
   for line in block.get('lines',[]):
    value=''.join(s['text']for s in line['spans'])
    if value.strip():actual.append({'text':value,'bbox_pt':list(line['bbox']),'direction':list(line['dir'])})
  wanted=binding.get('native_lines')
  if not isinstance(wanted,list)or len(wanted)!=4:raise ValueError('Two header fragments/model/value native lines required')
  found=[]
  for line in wanted:
   box=line.get('bbox_pt');direction=line.get('direction')
   if (not isinstance(box,list)or len(box)!=4 or any(type(n)not in(int,float)or not math.isfinite(n)for n in box)
       or not(0<=box[0]<box[2]<=rect[2]and 0<=box[1]<box[3]<=rect[3])or direction!=[1.0,0.0]):raise ValueError('Native bbox invalid')
   hits=[a for a in actual if _strict_equal(a,line)]
   if len(hits)!=1:raise ValueError('Native original line is missing/ambiguous')
   found.append(hits[0])
  h1,h2,model,value=found
  if _compat(h1['text']+h2['text'])!='控湿范围%RH'or model['text']!=source_model:raise ValueError('Native header object/model mismatch')
  rowvalue=re.fullmatch(rf'(?P<lo>{_N})[％%](?P<sep>[-~～—–－])(?P<hi>{_N})[％%]',_compact(value['text']))
  if not rowvalue:raise ValueError('Native RH interval required')
  if (not h1['bbox_pt'][1]<h2['bbox_pt'][1]<value['bbox_pt'][1]
      or not min(h1['bbox_pt'][0],h2['bbox_pt'][0])<=(value['bbox_pt'][0]+value['bbox_pt'][2])/2<=max(h1['bbox_pt'][2],h2['bbox_pt'][2])
      or abs((model['bbox_pt'][1]+model['bbox_pt'][3]-value['bbox_pt'][1]-value['bbox_pt'][3])/2)>5):raise ValueError('Native column/row geometry mismatch')
  # Count candidate model tokens only in the actual model column below this
  # header, not in contacts, dimensions or other numerical cells.
  tokens=[a for a in actual if a['bbox_pt'][1]>h2['bbox_pt'][3]
      and abs(a['bbox_pt'][0]-model['bbox_pt'][0])<=3
      and re.fullmatch(r'[A-Za-z]{2,12}[-_]\d{2,6}[A-Za-z]?',a['text'].strip())]
  if len(tokens)!=1 or tokens[0]['text']!=source_model:raise ValueError('More than one native model row')
  return {'lower_literal':rowvalue['lo'],'upper_literal':rowvalue['hi'],'unit_dimension':'relative_humidity_percent',
   'native_header_raw':h1['text']+h2['text'],'native_value_raw':value['text'],'native_page_text_sha256':_sha(native),'native_lines':found}


def _bind_atoms(fact,expected):
 atoms=fact.get('source_atoms')
 if not isinstance(atoms,list)or len(atoms)!=len(expected):raise ValueError('Complete typed original atoms required')
 actual={a.get('role'):(a.get('span'),a.get('raw_text'))for a in atoms}
 if len(actual)!=len(atoms)or actual!=expected:raise ValueError('Original atom role/value/span mismatch')

def _native_ambient(fact,page):
 """Bind the complete printed ambient field, not chamber controls or accuracy."""
 import pymupdf
 binding=fact.get('native_binding')
 if not isinstance(binding,dict)or binding.get('whole_native_text_equal_to_reviewed_transcription_claimed')is not False:raise ValueError('Independent complete native ambient field binding required')
 with pymupdf.open(page['source_path'])as pdf:
  physical=pdf[page['page']-1];native=physical.get_text();rect=list(physical.rect)
  if _sha(native)!=binding.get('native_page_text_sha256'):raise ValueError('Native ambient page revision changed')
  actual=[]
  for block in physical.get_text('dict')['blocks']:
   for line in block.get('lines',[]):
    text=''.join(s['text']for s in line['spans'])
    if text.strip():actual.append({'text':text,'bbox_pt':list(line['bbox']),'direction':list(line['dir'])})
  wanted=binding.get('native_lines')
  if not isinstance(wanted,list)or len(wanted)!=2:raise ValueError('Native ambient heading and entire condition line required')
  for line in wanted:
   box=line.get('bbox_pt')
   if (not isinstance(box,list)or len(box)!=4 or any(type(n)not in(int,float)or not math.isfinite(n)for n in box)
       or not 0<=box[0]<box[2]<=rect[2]or not 0<=box[1]<box[3]<=rect[3]
       or not _strict_equal(line.get('direction'),[1.0,0.0])
       or sum(_strict_equal(a,line)for a in actual)!=1):raise ValueError('Native ambient original line/geometry detached')
  a,b=wanted
  if not a['bbox_pt'][2]<=b['bbox_pt'][0]or abs(a['bbox_pt'][1]-b['bbox_pt'][1])>2:raise ValueError('Ambient native label/value not on one original row')
  normalize=lambda t:_compact(t).translate(str.maketrans({':':'：',',':'，'}))
  field=fact['source_field']['raw_text']
  if not re.fullmatch(r'\d+\.工作环境：',normalize(a['text']))or normalize(b['text'])!=normalize(field).split('：',1)[1]:raise ValueError('Native ambient full field values/conditions changed')
  return {'native_page_text_sha256':_sha(native),'native_lines':deepcopy(wanted)}

def _adapt_closed_length_packet(data,review):
 """Source-only deterministic adapter; the scan never becomes native Unicode."""
 if data.get('schema')!='source_only_closed_length_field_candidate_v1':return data,review
 if (review.get('schema')!='independent_source_field_review_v1'or review.get('status')!='source_only_passed'
     or review.get('semantic_approval')is not False or review.get('native_text_character_authority_claimed')is not False
     or review.get('source_is_scanned_PDF_without_native_text')is not True
     or review.get('printed_Phi_shape_retained_as_reviewed_transcription_not_native_Unicode_claim')is not True):raise ValueError('Separate reviewed scanned source-field authority required')
 source=data['source_identity'];seq=source.get('seq');n=data.get('physical_page');contexts=data.get('complete_original_page_contexts')
 if type(seq)is not int or seq<1 or type(n)is not int or n<1 or not isinstance(contexts,list):raise ValueError('Source length page/device must be strict integers')
 current=[c for c in contexts if type(c.get('physical_page'))is int and c['physical_page']==n]
 if len(current)!=1:raise ValueError('Complete scanned source page context required')
 text=current[0]['text'];field=data['source_field'];identity={k:source[k]for k in ['file','kind','source_file','source_sha256']}
 identity.update(source_path=source['path'],page=n)
 if current[0].get('text_sha256')!=_sha(text)or not _strict_equal(review.get('reviewed_complete_source_field'),field)or not _strict_equal(review.get('literal_source_values'),data.get('source_values_literal')):raise ValueError('Reviewed complete source length field changed')
 if not _strict_equal(review.get('source_documents'),[{'source_file':identity['source_file'],'source_sha256':identity['source_sha256'],'page':n,
     'page_text_sha256':_sha(text),'text_revision':_sha(text),'actual_original_PDF_page_count':len(contexts)}]):raise ValueError('Source length review physical identity/context detached')
 converted={'raw_text':field['raw_quote'],'span':field['span'],'text_sha256':field['text_sha256']};_part(converted,text)
 a,b=field['span'];line_start=text.rfind('\n',0,a)+1;nextline=re.search(r'[^\r\n\s][^\r\n]*',text[b:])
 after=[b+nextline.start(),b+nextline.end()]if nextline else[len(text),len(text)]
 part=lambda x,y:{'span':[x,y],'raw_text':text[x:y],'text_sha256':_sha(text[x:y])}
 labels=list(re.finditer(r'(?m)^(?:投标|设备)?型号[:：][^\r\n]+',text))
 if len(labels)!=1:raise ValueError('Source length field needs its own unique original model label')
 label=labels[0];docid=identity['source_sha256']+':p'+str(n)
 meta={'source_document_id':docid,'source_identity':identity,'inventory_device_seq':seq,
  'page_text_sha256':_sha(text),'page_text_basis':'independently_reviewed_scanned_PDF_transcription_not_native_Unicode',
  'complete_reviewed_page_text':text,'source_model_binding':{'literal_source_label':part(*label.span()),'does_not_confirm_project_model_or_brand_selection':True},
  'other_physical_page_source_contexts':[{'physical_page':c['physical_page'],'text':c['text'],'text_sha256':c['text_sha256']}for c in contexts if c['physical_page']!=n]}
 role='closed_length_field_with_printed_phi_annotation';fid=f"source:{identity['source_sha256']}:p{n}:{a}-{b}:{role}"
 fact={'fact_id':fid,'source_document_id':docid,'source_identity':identity,'page_text_sha256':_sha(text),
  'property_role':role,'source_field':converted,'parent_context':part(0,line_start),'following_context':part(*after),
  'source_values_literal':deepcopy(data['source_values_literal']),'source_atoms':[],
  'source_text_authority':'reviewed_scanned_PDF_transcription_not_native_Unicode'}
 internal={'schema':'draft_local_source_facts_v1','source_documents':[meta],'facts':[fact]}
 internal_review={'schema':'independent_source_fact_review_v1','status':'source_only_passed','facts_sha256':review['facts_sha256'],
  'reviewed_fact_ids':[fid],'source_documents':[{'source_document_id':docid,'source_sha256':identity['source_sha256'],'page':n,'page_text_sha256':_sha(text)}]}
 return internal,internal_review


def _compile(fact,page,source_model):
 raw=fact['source_field']['raw_text'];role=fact.get('property_role');value=fact.get('value',{})
 if role=='working_environment_temperature_closed_range':
  m=_AMBIENT.fullmatch(raw)
  if not m:raise ValueError('Complete ambient temperature/RH/noncorrosive declaration required')
  start=fact['source_field']['span'][0]
  _bind_atoms(fact,{role:([start+m.start(group),start+m.end(group)],m[group])for role,group in [
   ('original_lower_endpoint','lo'),('original_upper_endpoint','hi'),('original_temperature_unit','u'),
   ('other_condition_RH_upper_literal','rhv'),('other_condition_RH_unit','rhu'),('other_condition_RH_relation','rhr'),('noncorrosive_gas_working_condition','gas')]})
  expected={'source_relation':'declared_closed_interval','lower_literal':m['lo'],'upper_literal':m['hi'],'unit_literal':m['u'],'source_separator_literal':m['sep']}
  conditions=[{'kind':'environment_relative_humidity_limit','source_span':[start+m.start('rh'),start+m.end('rh')],
   'raw_text':m['rh'],'limit_literal':m['rhv'],'unit_literal':m['rhu'],'relation_literal':m['rhr']},
   {'kind':'environment_gas_condition','source_span':[start+m.start('gas'),start+m.end('gas')],'raw_text':m['gas']}]
  if (not _strict_equal(value,expected)or not _strict_equal(fact.get('explicit_conditions'),conditions)
      or fact.get('property_label_literal')!='温度'or fact.get('object')!={'parent_literal':'工作环境','child_literal':'温度','binding_basis':'explicit_same_declaration_parent_and_property'}):raise ValueError('Ambient role/endpoints/complete source conditions changed')
  return {'kind':'working_environment_temperature_range','lower_literal':m['lo'],'upper_literal':m['hi'],
   'unit_dimension':'temperature_Celsius','source_unit_raw':m['u'],'source_environment_conditions':conditions,**_native_ambient(fact,page)}
 if role=='closed_length_field_with_printed_phi_annotation':
  from measurement_symbol_frame import parse_frame
  parsed=parse_frame(raw);literal=fact.get('source_values_literal')
  if parsed is None or fact.get('source_text_authority')!='reviewed_scanned_PDF_transcription_not_native_Unicode':raise ValueError('Whole reviewed scanned length frame required')
  expected={'field_label':parsed['label'],'printed_marker':parsed['marker'],'value':parsed['value'],'unit':parsed['unit'],
   'condition':parsed['qualifiers'][1:-1]if re.fullmatch(r'\([^()]+\)',parsed['qualifiers'])else None}
  if not _strict_equal(literal,expected):raise ValueError('Reviewed printed source length value/unit/condition changed')
  import pymupdf
  with pymupdf.open(page['source_path'])as pdf:
   if pdf[page['page']-1].get_text().strip():raise ValueError('Scanned source packet cannot pretend native text authority')
  return {'kind':'closed_length_phi_annotation',**parsed,'source_text_authority':fact['source_text_authority'],
   'printed_marker_role':'annotation_in_same_complete_field_not_Unicode_identity_or_conversion','radius_or_diameter_conversion_performed':False}
 if role in {'drying_temperature_closed_range','temperature_adjustment_increment'}:
  m=_DRY.fullmatch(raw)
  if not m:raise ValueError('Complete drying interval/increment declaration required')
  start=fact['source_field']['span'][0]
  _bind_atoms(fact,{role:([start+m.start(group),start+m.end(group)],m[group])for role,group in [
   ('original_lower_endpoint','lo'),('original_upper_endpoint','hi'),('original_interval_unit','unit'),
   ('independent_adjustment_increment','step'),('original_increment_unit','stepunit')]})
  if role=='drying_temperature_closed_range':
   expected={'source_relation':'declared_closed_interval','lower_literal':m['lo'],'upper_literal':m['hi'],'unit_literal':m['unit'],'source_separator_literal':m['sep']}
   parsed={'kind':'drying_temperature_range','lower_literal':m['lo'],'upper_literal':m['hi'],'unit_dimension':'temperature_Celsius','source_unit_raw':m['unit'],
    'independent_increment_literal':m['step'],'independent_increment_unit_raw':m['stepunit']}
   label='干燥温度范围'
  else:
   expected={'source_relation':'declared_point','value_literal':m['step'],'unit_literal':m['stepunit']}
   parsed={'kind':'independent_temperature_adjustment_increment','value_literal':m['step'],'source_unit_raw':m['stepunit'],'never_temperature_resolution_or_precision':True};label='温度调节增量'
  expected_object='干燥温度'if role=='drying_temperature_closed_range'else'温度调节'
  if fact.get('object',{}).get('source_object_literal')!=expected_object:raise ValueError('Source object role changed')
  if fact.get('property_label_literal')!=label or not _strict_equal(value,expected)or fact.get('explicit_conditions')!=[]:raise ValueError('Range/increment raw values or roles changed')
  return parsed
 if role=='sample_bound_repeatability_sd':
  parsed=parse_sd_source_declaration(raw)
  if not parsed or parsed['printed_relation_literal']is not None:raise ValueError('Explicit declared sample-mass SD field required')
  from source_fact_request_types import _SDSOURCE
  m=_SDSOURCE.fullmatch(raw);start=fact['source_field']['span'][0]
  if not m:raise ValueError('Exact physical SD atoms required')
  _bind_atoms(fact,{role:([start+m.start(group),start+m.end(group)],m[group])for role,group in [
   ('literal_metric_modifier','sd'),('sample_mass_literal','mass'),('sample_mass_unit','massunit'),
   ('declared_metric_value','value')] }|{'declared_metric_unit':([start+m.end('value'),start+m.end('value')+1],'%')})
  expected={'source_relation':'declared_point_without_printed_inequality','value_literal':parsed['value_literal'],'unit_literal':'%','metric_modifier_literal':parsed['metric_modifier_raw']}
  if fact.get('object',{}).get('source_object_literal')!='重复性':raise ValueError('SD source object changed')
  if not _strict_equal(value,expected)or fact.get('property_label_literal')!='重复性（sd）':raise ValueError('SD value/metric mismatch')
  a=fact['source_field']['span'][0];sample=parsed['sample_mass_literal']+'g'+parsed['sample_material_word'];offset=raw.find(sample)
  conditions=[{'kind':'explicit_sample_mass','sample_mass_literal':parsed['sample_mass_literal'],'sample_mass_unit_literal':'g',
   'source_sample_word':parsed['sample_material_word'],'source_span':[a+offset,a+offset+len(sample)],'raw_text':sample}]
  if offset<0 or not _strict_equal(fact.get('explicit_conditions'),conditions):raise ValueError('Sample mass/material condition changed')
  return parsed
 if role=='explicit_header_bound_humidity_control_range':
  lines=raw.splitlines()
  if len(lines)!=2:raise ValueError('One table header and one unique model row required')
  header,row=[line.split('\t')for line in lines]
  if len(header)!=len(row)or header.count('控湿范围%RH')!=1 or row[0]!=source_model:raise ValueError('Table humidity/model field mismatch')
  col=header.index('控湿范围%RH');m=re.fullmatch(rf'(?P<lo>{_N})%(?P<sep>[-~～—–－])(?P<hi>{_N})%',row[col])
  if not m:raise ValueError('Reviewed humidity interval required')
  start=fact['source_field']['span'][0]
  _bind_atoms(fact,{role:([start+offset,start+offset+len(value)],value)for role,value,offset in [
   ('exact_column_header_and_unit',header[col],lines[0].index(header[col])),
   ('same_model_row_interval_cell',row[col],len(lines[0])+1+sum(len(v)+1 for v in row[:col])),
   ('source_row_model_not_project_selection',source_model,len(lines[0])+1)]})
  expected={'source_relation':'declared_closed_interval','lower_literal':m['lo'],'upper_literal':m['hi'],
   'endpoint_unit_literals_in_reviewed_text':['%','%'],'header_unit_literal_in_reviewed_text':'%RH',
   'header_unit_literal_in_native_source':'％RH','source_separator_literal':m['sep']}
  if fact.get('object',{}).get('source_object_literal')!='控湿':raise ValueError('Humidity source object changed')
  if not _strict_equal(value,expected)or fact.get('property_label_literal')!='控湿范围'or fact.get('explicit_conditions')!=[]:raise ValueError('Humidity values/header unit changed')
  native=_native_humidity(fact,page,source_model)
  if any(native[k]!=m[name]for k,name in [('lower_literal','lo'),('upper_literal','hi')]):raise ValueError('Native/reviewed endpoints disagree')
  return {'kind':'humidity_control_range',**native}
 raise ValueError('Unsupported source-fact type')


def _verify_document(meta,pages):
 import pymupdf
 identity=meta['source_identity'];seq=meta.get('inventory_device_seq')
 if type(seq)is not int or seq<1 or type(identity.get('page'))is not int or identity['page']<1:raise ValueError('Source device/page invalid')
 matches=[p for p in pages if p.get('device_seq')==seq and all(p.get(k)==identity.get(k)for k in _ID)]
 if len(matches)!=1 or not _page_receipt(matches[0]):raise ValueError('Current local source receipt required')
 page=matches[0]
 if _sha(page['text'])!=meta.get('page_text_sha256')or page['text']!=meta.get('complete_reviewed_page_text'):raise ValueError('Reviewed page text revision changed')
 related=[p for p in pages if p.get('device_seq')==seq and all(p.get(k)==page.get(k)for k in ['file','kind','source_file','source_path','source_sha256'])and _page_receipt(p)]
 with pymupdf.open(page['source_path'])as doc:count=len(doc)
 contexts=meta.get('other_physical_page_source_contexts',[])
 if len({p['page']for p in related})!=count or set(p['page']for p in related)!=set(range(1,count+1)):raise ValueError('Incomplete verified original document context')
 for ctx in contexts:
  hits=[p for p in related if p['page']==ctx['physical_page']]
  if len(hits)!=1 or hits[0]['text']!=ctx.get('text')or _sha(hits[0]['text'])!=ctx.get('text_sha256'):raise ValueError('Other physical source context changed')
 if {c['physical_page']for c in contexts}!={p['page']for p in related if p['page']!=page['page']}:raise ValueError('Other source pages omitted')
 model=_model(meta,page['text'])
 explicit={m[1]for p in related for m in re.finditer(r'(?:投标|设备|仪器|产品)?型号\s*[:：]\s*([^\s，,;；。]+)',p['text'])}
 if explicit and explicit!={model}:raise ValueError('More than one explicit original document model')
 return page,related,model


def _scope_qualifications(fact,page,related):
 from explicit_document_scope import explicit_document_scope_limits
 from technical_response import _excluded_statement_parent
 flags=[]
 for current in related:
  for q in explicit_document_scope_limits(current['text']):
   if current['page']!=page['page'] and q.get('scope_target')=='current_physical_page':continue
   flags.append({'page':current['page'],'kind':'explicit_document_scope','raw_quote':q['raw_quote'],'span':q['source_span']})
  if current['page']>page['page']:continue
  end=fact['source_field']['span'][0]if current['page']==page['page']else len(current['text'])
  for line in re.finditer(r'[^\r\n]+',current['text'][:end]):
   value=line[0].strip();compact=_compact(value)
   headed=value.endswith(('：',':'))
   scoped=bool(re.search(r'以下|下列|本页|本节|本表|本型号|本产品',value))
   limited=re.search(r'选配|可选(?!择)|另购|仅供参考|典型(?:数据|参数|性能|值)?|示例|样例|(?:测试|测量|样品|环境|工作|使用|载荷|适用)条件|招标参数|要求值|其他型号|其它型号',compact)
   if (limited or _excluded_statement_parent(value))and(headed or scoped):flags.append({'page':current['page'],'kind':'source_parent_qualification','raw_quote':line[0],'span':list(line.span())})
 return flags


def attach_reviewed_source_facts(root,pages_by_device,approved_packs=None):
 """Called with server-local configuration, never with a provider DTO."""
 result={seq:[{k:v for k,v in p.items()if k!=_KEY}for p in pages]for seq,pages in pages_by_device.items()}
 if approved_packs is None:return result
 if not isinstance(approved_packs,list):raise ValueError('Only an explicit local pack list is accepted')
 seen_fact_ids=set()
 for spec in approved_packs:
  if not isinstance(spec,dict)or set(spec)!={'facts_path','facts_sha256','review_path','review_sha256'}:raise ValueError('Invalid local facts configuration')
  fp,rp=_path(root,spec['facts_path']),_path(root,spec['review_path'])
  if _file_sha(fp)!=spec['facts_sha256']or _file_sha(rp)!=spec['review_sha256']:raise ValueError('Fact/review file hash changed')
  data,review=_read(fp),_read(rp);_no_answer_fields(data)
  data,review=_adapt_closed_length_packet(data,review)
  if data.get('schema')!='draft_local_source_facts_v1':raise ValueError('Unsupported local source-fact data schema')
  if (review.get('schema')!='independent_source_fact_review_v1'or review.get('status')!='source_only_passed'
      or review.get('facts_sha256')!=spec['facts_sha256']):raise ValueError('Independent source-only review is not bound to this exact fact pack')
  facts=data.get('facts');docs=data.get('source_documents')
  if not isinstance(facts,list)or not isinstance(docs,list)or len({f['fact_id']for f in facts})!=len(facts):raise ValueError('Fact records must be unique')
  if set(review.get('reviewed_fact_ids',[]))!={f['fact_id']for f in facts}:raise ValueError('Review does not cover these exact fact IDs')
  incoming={f['fact_id']for f in facts}
  if seen_fact_ids&incoming:raise ValueError('Duplicate fact IDs across configured packs')
  seen_fact_ids.update(incoming)
  documents={d['source_document_id']:d for d in docs}
  for fact in facts:
   meta=documents.get(fact.get('source_document_id'))
   if not meta:raise ValueError('Fact source document missing')
   evidence=[d for d in review.get('source_documents',[])if d.get('source_document_id')==meta['source_document_id']]
   if len(evidence)!=1 or any(evidence[0].get(k)!=meta.get(k,meta['source_identity'].get(k))for k in ['source_sha256','page','page_text_sha256']):raise ValueError('Review source identity/text not bound')
   pages=result.get(meta['inventory_device_seq'],[]);page,related,model=_verify_document(meta,pages)
   if not _strict_equal(fact.get('source_identity'),meta['source_identity'])or fact.get('page_text_sha256')!=meta['page_text_sha256']:raise ValueError('Fact/page identity detached')
   for part in [fact['source_field'],fact['parent_context'],fact['following_context'],*fact.get('source_atoms',[])]:_part(part,page['text'])
   a,b=fact['source_field']['span'];line_start=page['text'].rfind('\n',0,a)+1;line_end=page['text'].find('\n',b)
   if line_end<0:line_end=len(page['text'])
   prefix=page['text'][line_start:a];suffix=page['text'][b:line_end]
   if not re.fullmatch(r'(?:★?\d+[、.．]\s*)?',prefix)or suffix.strip():raise ValueError('Fact cannot crop a physical declaration/condition')
   if fact['parent_context']['span'][0]!=0 or fact['parent_context']['span'][1]!=line_start:raise ValueError('Complete source parent required')
   nextline=re.search(r'[^\r\n\s][^\r\n]*',page['text'][b:])
   after=fact['following_context']
   if nextline:
    expected=[b+nextline.start(),b+nextline.end()]
    if after['span']!=expected:raise ValueError('Immediate following source field was skipped')
    head=re.sub(r'^★?\d+[、.．]\s*','',after['raw_text'])
    if re.match(r'^(?:(?:测试|测量|环境|工作|使用|适用|载荷|样品)条件|供货范围|仅|只|限于)',head):raise ValueError('Conditional following field is not an independent closure')
   elif after['span']!=[len(page['text'])]*2:raise ValueError('End-of-page closure mismatch')
   parsed=_compile(fact,page,model)
   expected_id=f"source:{page['source_sha256']}:p{page['page']}:{a}-{b}:{fact['property_role']}"
   if fact['fact_id']!=expected_id:raise ValueError('Fact ID is not its own physical source span')
   receipt={'protocol':_PROTOCOL,'fact_id':fact['fact_id'],'fact_data':deepcopy(fact),'parsed_source':parsed,
    'source_model_literal':model,'source_scope_qualifications':_scope_qualifications(fact,page,related),'document_metadata':deepcopy(meta),'approved_pack':{**spec,'facts_path':str(fp),'review_path':str(rp)},
    'same_original_context_page_text_sha256':{str(p['page']):_sha(p['text'])for p in related},
    'source_operating_context_parts':[{'page':p['page'],'span':list(m.span()),'raw_text':m[0],'kind':'original_instrument_operating_context_not_unconditional_claim'}for p in related for m in re.finditer(r'[^\r\n]*工作环境[^\r\n]*',p['text'])],
    'source_fact_only_no_bid_semantic_approval':True}
   page.setdefault(_KEY,[]).append(LocalReviewedSourceFactReceipt(_json(receipt),_TOKEN))
 return result


def reviewed_fact_receipts(page,*,all_pages=None):
 """Return only current server-issued capabilities; ordinary JSON is inert."""
 result=[]
 for receipt in page.get(_KEY,[])if isinstance(page,dict)else []:
  if not isinstance(receipt,LocalReviewedSourceFactReceipt):continue
  try:
   p=receipt.metadata();spec=p['approved_pack'];fact=p['fact_data']
   if not _page_receipt(page)or any(page.get(k)!=fact['source_identity'].get(k)for k in _ID):continue
   if _file_sha(spec['facts_path'])!=spec['facts_sha256']or _file_sha(spec['review_path'])!=spec['review_sha256']:continue
   if _sha(page['text'])!=fact['page_text_sha256']:continue
   if all_pages is None:continue
   _verify_document(p['document_metadata'],list(all_pages))
   result.append(receipt)
  except(KeyError,TypeError,ValueError,OSError):continue
 return result


def source_fact_dependency_paths(approved_packs,root):
 """Actual external fact/review bytes belong in the generation fingerprint."""
 if approved_packs is None:return []
 if not isinstance(approved_packs,list):raise ValueError('Explicit server-local fact-pack list required')
 paths=[]
 for spec in approved_packs:
  if not isinstance(spec,dict)or set(spec)!={'facts_path','facts_sha256','review_path','review_sha256'}:raise ValueError('Invalid local fact-pack configuration')
  paths.extend([_path(root,spec['facts_path']),_path(root,spec['review_path'])])
 return list(dict.fromkeys(paths))
