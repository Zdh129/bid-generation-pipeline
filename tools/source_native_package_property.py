"""A local native package description proves a complete built-in property set.

Independent from inventory quantity approval: quantity is permanent row metadata,
not an attribute or an implicit current supply promise. Provider JSON cannot issue
this module's runtime receipt. Freeze reopens original bytes and rebuilds it.
"""
from __future__ import annotations
import re
from source_claims import _page_receipt,_IDENTITY,_digest
from source_table_configuration import _native,_unsafe,_role,_model,_title,_json,_key

_TOKEN=object()
_KEY='_verified_native_package_property_receipt'
_RAW='_native_package_property_original_page_text'
_PROTOCOL='source_native_package_property_v1'
_DOC_ID=tuple(k for k in _IDENTITY if k!='page')
_MEMBERS=(('Pt-Co/Hazen/APHA铂钴','Pt-Co/Hazen/APHA','铂钴'),
          ('Gardner加德纳','Gardner','加德纳'),('Iodine碘','Iodine','碘'),
          ('CIE值','CIE值',None),('光谱数据','光谱数据',None))

class LocalSourceNativePackagePropertyReceipt(str):
    __slots__=()
    def __new__(cls,value,token=None):
        if token is not _TOKEN:raise TypeError('Local original native package verification required')
        return str.__new__(cls,value)
    def metadata(self):
        import json
        return json.loads(self)
    def __deepcopy__(self,memo):return self


def _req(requirement):
    return requirement.get('text',requirement.get('req_text','')) if isinstance(requirement,dict) else requirement


def _request(requirement):
    text=_req(requirement)
    if not isinstance(text,str):return None
    m=re.fullmatch(r'内置色标[:：](.+)',_key(text))
    if not m:return None
    atoms=re.split('[,，]',m[1])
    expected=[part[1] for part in _MEMBERS]
    return atoms if len(atoms)==len(expected) and len(set(atoms))==len(atoms) and set(atoms)==set(expected) else None


def _property(description,model):
    if not isinstance(description,str) or not isinstance(model,str):return None
    value=_key(description)
    prefix=model+'全自动色度仪'
    # The full-string grammar prevents a shared model prefix, a different
    # predicate, a missing member, an extra limit or another row from passing.
    if not value.startswith(prefix):return None
    rest=value[len(prefix):]
    pattern=r'[；;]?内置色标[:：]'+r'[,，]'.join(re.escape(m[0]) for m in _MEMBERS)
    if not re.fullmatch(pattern,rest):return None
    return {'kind':'explicit_built_in_named_property_set','object_model':model,
            'object_name':'全自动色度仪','predicate':'内置色标','operator':'AND',
            'members':[{'source_member_raw':raw,'public_name':name,'source_alias_raw':alias}
                       for raw,name,alias in _MEMBERS],
            'public_body':'内置色标：'+'，'.join(name for _,name,_ in _MEMBERS),
            'no_applicability_condition_removed':True,'no_physical_value_transformed':True}


def _vector_grid(pdf_path,native):
    # find_tables may infer a table from aligned text. A property receipt here
    # requires original stroked native borders around every cell, independently
    # of text alignment or provider-supplied rectangles.
    import pymupdf
    segments=[]
    with pymupdf.open(pdf_path) as doc:
        for drawing in doc[1].get_drawings():
            if 's' not in drawing.get('type',''):continue
            for item in drawing['items']:
                if item[0]=='l':
                    segments.append([float(item[1].x),float(item[1].y),float(item[2].x),float(item[2].y)])
                elif item[0]=='re':
                    x0,y0,x1,y1=map(float,item[1])
                    segments.extend([[x0,y0,x1,y0],[x1,y0,x1,y1],[x1,y1,x0,y1],[x0,y1,x0,y0]])
    tolerance=0.6  # PDF border centre-line versus extracted cell edge quantisation, in pt.
    def covered(axis,fixed,start,end):
        intervals=[]
        for x0,y0,x1,y1 in segments:
            if axis=='horizontal' and abs(y0-fixed)<=tolerance and abs(y1-fixed)<=tolerance:
                intervals.append(sorted((x0,x1)))
            if axis=='vertical' and abs(x0-fixed)<=tolerance and abs(x1-fixed)<=tolerance:
                intervals.append(sorted((y0,y1)))
        cursor=start
        for a,b in sorted(intervals):
            if a>cursor+tolerance:break
            if b>=cursor-tolerance:cursor=max(cursor,b)
        return cursor>=end-tolerance
    for row in native['rows']:
        for cell in row['cells']:
            x0,y0,x1,y1=cell['bbox_pt']
            if not (covered('horizontal',y0,x0,x1) and covered('horizontal',y1,x0,x1)
                    and covered('vertical',x0,y0,y1) and covered('vertical',x1,y0,y1)):return None
    return {'source':'original_pdf_stroked_vector_segments','page':2,'coordinate_unit':'pt',
            'all_native_cells_have_four_original_borders':True,'border_quantisation_tolerance_pt':tolerance,
            'segments':segments}


def _binding(text,model,graph,native_row):
    found=[]
    for line in re.finditer(r'[^\r\n]+',text):
        cells=line[0].split('\t')
        if (len(cells)==3 and cells[0]==native_row['cells'][0]['text']
                and cells[2]==native_row['cells'][2]['text']
                and _property(cells[1],model)==graph):
            a=line.start()+len(cells[0])+1;b=line.end()-len(cells[2])-1
            found.append({'source_span':list(line.span()),'raw_quote':line[0],
                          'description_span':[a,b],'description_raw_quote':cells[1],
                          'quantity_span':[b+1,line.end()]})
    return found[0] if len(found)==1 else None


def _build(requirement,p1,p2):
    atoms=_request(requirement)
    if not atoms:return None
    local1,local2=_page_receipt(p1),_page_receipt(p2)
    if not local1 or not local2 or _role(p1) or _role(p2):return None
    if (p1['page']!=1 or p2['page']!=2 or p1['kind']!='confirm'
            or any(p1.get(k)!=p2.get(k) for k in _DOC_ID)
            or _unsafe(p1['text']) or _unsafe(p2['text'])):return None
    if isinstance(requirement,dict) and requirement.get('device_seq') is not None:
        if type(requirement['device_seq']) is not int or requirement['device_seq']!=p2['device_seq']:return None
    model,title=_model(p1['text']),_title(p2['text'])
    if not model or not title or model['value']!=title['value']:return None
    native=_native(p2['source_path'])
    if not native or native['native_model']['value']!=model['value'] or native['leaf_scope_start_row']!=2:return None
    vector_grid=_vector_grid(p2['source_path'],native)
    if not vector_grid:return None
    row=native['rows'][1]
    graph=_property(row['cells'][1]['text'],model['value'])
    if not graph or not re.fullmatch(r'[1-9][0-9]*',row['cells'][2]['text']):return None
    bound=_binding(p2['text'],model['value'],graph,row)
    if not bound:return None
    raw=p2['text'];a,b=bound['source_span'];desc_start,desc_end=bound['description_span']
    prop_start=raw.find('内置色标',desc_start,desc_end)
    if prop_start<0:return None
    after=next((m for m in re.finditer(r'[^\r\n]+',raw) if m.start()>b),None)
    if not after or _key(after[0])!='配置:':return None
    for member in graph['members']:
        token=member['source_member_raw'];matches=list(re.finditer(re.escape(token),raw[prop_start:desc_end]))
        if len(matches)!=1:return None
        start=prop_start+matches[0].start()
        member['physical_source_span']=[start,start+len(token)];member['source_raw_quote']=token
    count=row['cells'][2]['text'];body=graph['public_body']
    proof={'protocol':_PROTOCOL,'rule':'model_bound_native_package_built_in_named_set',
      **{k:p2.get(k) for k in _IDENTITY},'requirement_key':_key(_req(requirement)),
      'candidate_has_no_final_verdict':True,'claimed_body':body,
      'source_span_basis':'physical_source_page_text',**bound,
      'property_span':[prop_start,desc_end],'property_raw_quote':raw[prop_start:desc_end],
      'page_text_sha256':local2['page_text_sha256'],
      'parent_context':{'span':[0,a],'text':raw[:a],'text_sha256':_digest(raw[:a])},
      'following_boundary':{'span':list(after.span()),'text':after[0],
          'role':'component_inventory_header_not_property_value','native_anchor':native['rows'][2]['cells'][0]},
      'model_binding':{'source_model':model['value'],'same_original_file_sha256':True,
          'page1_model':model,'page2_title':title,'page1_full_text':p1['text'],
          'page1_local_receipt':local1,'page2_local_receipt':local2},
      'native_table':native,'native_vector_grid':vector_grid,'package_row':row,'property_graph':graph,
      'package_quantity_metadata':{'source_raw':count,'source_count':int(count),
          'source_classifier':None,'count_dimension':'dimensionless_discrete_package_count',
          'quantity_span':bound['quantity_span'],'quantity_native_cell':row['cells'][2],
          'permanently_retained':True,'public_property_body_does_not_assert_quantity':True},
      'native_and_reviewed_description_graph_equal':True,
      'only_object_property_structural_separator_may_differ':True,
      'source_chinese_aliases_permanently_retained':True,
      'all_required_property_members_bound':True,
      'no_quantity_entailment_or_supply_commitment_from_this_property_rule':True}
    return {**p2,'text':body,_RAW:raw,'_source_scope_text':raw,
       'context_score':125,'literal_clause_match':True,
       _KEY:LocalSourceNativePackagePropertyReceipt(_json(proof),_TOKEN)}


def native_package_property_candidates(requirement,pages):
    if not _request(requirement) or not isinstance(pages,list):return []
    documents={}
    for page in pages:
        if not isinstance(page,dict) or _page_receipt(page) is None or _role(page):continue
        documents.setdefault(tuple(page.get(k) for k in _DOC_ID),[]).append(page)
    result=[]
    for pages_in_file in documents.values():
        if sorted(p['page'] for p in pages_in_file)!=[1,2]:continue
        p1,p2=sorted(pages_in_file,key=lambda p:p['page'])
        candidate=_build(requirement,p1,p2)
        if candidate:result.append(candidate)
    return result if len(result)==1 else []


def native_package_property_receipt(candidate):
    if not isinstance(candidate,dict) or _role(candidate):return None
    receipt=candidate.get(_KEY)
    if not isinstance(receipt,LocalSourceNativePackagePropertyReceipt):return None
    try:
        proof=receipt.metadata();raw=candidate[_RAW];local=_page_receipt({**candidate,'text':raw})
        if (not local or proof.get('protocol')!=_PROTOCOL or candidate.get('text')!=proof.get('claimed_body')
                or any(candidate.get(k)!=proof.get(k) for k in _IDENTITY)
                or local['page_text_sha256']!=proof.get('page_text_sha256')
                or raw[slice(*proof['source_span'])]!=proof['raw_quote']):return None
        return proof
    except (KeyError,TypeError,ValueError,OSError,RuntimeError):return None


def replay_native_package_property(requirement,pages,proof,body):
    if (not isinstance(proof,dict) or proof.get('protocol')!=_PROTOCOL
            or body!=proof.get('claimed_body')):return False
    try:
        frozen=_json(proof)
        return sum(_json(native_package_property_receipt(c))==frozen
                   for c in native_package_property_candidates(requirement,pages))==1
    except (TypeError,ValueError,OSError,RuntimeError):return False
