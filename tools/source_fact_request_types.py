"""Pure request/metric rules for the local fact experiment; not an approval API.

No source authority, candidates, verdicts or output responses are issued here.
An adapter may use a numeric outcome only with a separately reviewed local fact
receipt and an independent source-scope replay.
"""
from decimal import Decimal,InvalidOperation
import re

_N=r'[-+]?\d+(?:\.\d+)?'
_INTERVAL=re.compile(rf'(?P<lo>{_N})(?P<u1>℃|°C|%RH|%)?\s*(?P<sep>[-~～—–－])\s*(?P<hi>{_N})(?P<u2>℃|°C|%RH)')
_SDREQ=re.compile(rf'重复性[（(](?P<sd>sd|SD)[）)][（(](?P<mass>{_N})(?P<massunit>g)(?P<sample>样品|水样|去离子水样|蒸馏水样)?[）)][:：](?P<op>≤|<=|不大于|不超过)(?P<value>{_N})%[。;；]?')
_SDSOURCE=re.compile(rf'重复性[（(](?P<sd>sd|SD)[）)](?P<mass>{_N})(?P<massunit>g)(?P<sample>样品|水样|去离子水样|蒸馏水样)[:：](?P<op>≤|<=)?(?P<value>{_N})%[。;；]?')


def _compact(text):return re.sub(r'\s+','',text)if isinstance(text,str)else None

def parse_requirement(text):
 raw=_compact(text)
 if raw is None:return None
 from measurement_symbol_frame import parse_frame
 length=parse_frame(text)
 if length is not None:
  return {'kind':'closed_length_phi_annotation',**length,
   'printed_marker_role':'annotation_in_same_complete_field_not_Unicode_identity_or_conversion'}
 sd=_SDREQ.fullmatch(raw)
 if sd and Decimal(sd['mass'])>0 and Decimal(sd['value'])>=0:
  return {'kind':'sample_bound_repeatability_sd','sample_mass_literal':sd['mass'],'sample_mass_unit_literal':'g',
   'sample_material_word':sd['sample'],'metric_modifier_raw':sd['sd'],'upper_literal':sd['value'],'unit_literal':'%','operator_literal':sd['op']}
 label=re.fullmatch(r'(温度范围|干燥温度范围|控湿范围|湿度控制范围|工作环境温度|工作环境[:：]温度)(至少覆盖)?[:：](.+?)[。;；]?',raw)
 if not label:return None
 m=_INTERVAL.fullmatch(label[3])
 if not m or Decimal(m['lo'])>Decimal(m['hi']):return None
 role=('humidity_control_range'if label[1]in {'控湿范围','湿度控制范围'}else
       'working_environment_temperature_range'if label[1]in {'工作环境温度','工作环境:温度','工作环境：温度'}else'drying_temperature_range')
 units={m['u1'],m['u2']}-{None}
 if role=='humidity_control_range':
  if m['u2']!='%RH'or not units<= {'%','%RH'}:return None
 elif not units<= {'℃','°C'}:return None
 return {'kind':role,'request_label_literal':label[1],'lower_literal':m['lo'],'upper_literal':m['hi'],
  'endpoint_unit_literals':[m['u1'],m['u2']],'source_independent_rule':'measurement_interval_coverage_not_capacity_selection'}


def parse_sd_source_declaration(text):
 raw=_compact(text);m=_SDSOURCE.fullmatch(raw or '')
 if not m or Decimal(m['mass'])<=0 or Decimal(m['value'])<0:return None
 return {'kind':'sample_bound_repeatability_sd','sample_mass_literal':m['mass'],'sample_mass_unit_literal':'g',
  'sample_material_word':m['sample'],'metric_modifier_raw':m['sd'],'value_literal':m['value'],'unit_literal':'%',
  'printed_relation_literal':m['op'],'nominal_declared_metric_no_worst_case_inferred':True}


def compare_typed_values(request,source):
 """Diagnostic math only. The dict itself cannot authorize a bid decision."""
 if not isinstance(request,dict)or not isinstance(source,dict)or request.get('kind')!=source.get('kind'):return None
 try:
  if request['kind']=='sample_bound_repeatability_sd':
   if any(type(obj.get(k))is not str or not re.fullmatch(_N,obj[k])for obj,keys in [(request,['sample_mass_literal','upper_literal']),(source,['sample_mass_literal','value_literal'])]for k in keys):return None
   if source.get('sample_mass_unit_literal')!='g'or request.get('sample_mass_unit_literal')!='g':return None
   if Decimal(request['sample_mass_literal'])!=Decimal(source['sample_mass_literal']):return None
   generic=lambda x:x in {None,'样品'}
   a,b=request.get('sample_material_word'),source.get('sample_material_word')
   if not(generic(a)and generic(b))and a!=b:return None
   if source.get('unit_literal')!='%'or request.get('unit_literal')!='%':return None
   within=Decimal(source['value_literal'])<=Decimal(request['upper_literal'])
   rule='same_sample_mass_and_material_declared_sd_upper_bound'
  elif request['kind']in {'drying_temperature_range','humidity_control_range','working_environment_temperature_range'}:
   if any(type(obj.get(k))is not str or not re.fullmatch(_N,obj[k])for obj in [request,source]for k in ['lower_literal','upper_literal']):return None
   expected_unit='relative_humidity_percent'if request['kind']=='humidity_control_range'else'temperature_Celsius'
   if source.get('unit_dimension')!=expected_unit:return None
   within=Decimal(source['lower_literal'])<=Decimal(request['lower_literal'])and Decimal(source['upper_literal'])>=Decimal(request['upper_literal'])
   rule='closed_working_environment_temperature_coverage_with_source_conditions'if request['kind']=='working_environment_temperature_range'else'closed_measurement_range_coverage'
  elif request['kind']=='closed_length_phi_annotation':
   from measurement_symbol_frame import parse_frame
   fields=('label','marker','value','unit','qualifiers')
   if any(type(obj.get(k))is not str for obj in [request,source]for k in fields):return None
   if any(request[k]!=source[k]for k in ('label','value','unit','qualifiers')):return None
   # Both complete frames are independently parsed; the marker remains a
   # printed annotation, not a stripped prefix on ordinary numeric matching.
   for obj in (request,source):
    parsed=parse_frame(obj['label']+':'+obj['marker']+obj['value']+obj['unit']+obj['qualifiers'])
    if parsed!={k:obj[k]for k in fields}:return None
   if source.get('source_text_authority')!='reviewed_scanned_PDF_transcription_not_native_Unicode':return None
   within=True;rule='same_complete_length_field_with_printed_phi_annotation'
  else:return None
  return {'diagnostic_only':True,'authority_issued':False,'within_requested_bounds':within,'typed_rule':rule,
   'source_values_untouched':True,'no_response_or_verdict_issued':True}
 except(KeyError,InvalidOperation,TypeError,ValueError):return None
