"""Explicit adapters between prepared inputs, pure decisions and the frozen model.

No renderer mutation, historical rule imports, reference-answer access or OCR.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import re
from pathlib import Path


def read_reviews(root: Path, work: Path, project: dict) -> list[dict]:
    spec = project.get('reviewed_decisions', str(work/'reviewed_decisions.json'))
    if isinstance(spec, list):
        rows = spec
    else:
        path = Path(spec)
        path = path if path.is_absolute() else root/path
        if not path.is_file():return []
        data = json.loads(path.read_text(encoding='utf-8'))
        rows = data.get('decisions') if isinstance(data, dict) else data
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError('reviewed_decisions 必须是decisions对象列表')
    return rows


def source_resolver(root: Path, paths: dict):
    attachments = Path(paths.get('attachments_dir', root/'data'))
    def resolve(file: str) -> Path | None:
        path = Path(file)
        if path.is_file():return path
        if (root/path).is_file():return root/path
        package=Path(paths.get('package_root',root/'data'))
        if not path.is_absolute() and (package/path).is_file():return package/path
        matches = list(attachments.rglob(path.name)) if not path.is_absolute() and attachments.is_dir() else []
        return matches[0] if len(matches)==1 and matches[0].is_file() else None
    return resolve


def _complete_declaration_display_binding(parameter: dict, judgement: dict, pages: list[dict]) -> dict | None:
    """为既有完整确定正文绑定原物理行；只供展示，不改变正文或结论。"""
    from source_claims import LocalSourcePageReceipt
    from technical_response import presentation_fact_key, source_only_limitations, _item_prefix
    if (parameter.get('needs_review') is not False or judgement.get('source_conflict')
            or judgement.get('needs_project_confirmation')
            or judgement.get('verdict') not in {'无偏离','响应','正偏离','负偏离'}
            or parameter.get('text') != judgement.get('req_text')
            or parameter.get('device_seq') != judgement.get('device_seq')
            or any(e.get('verified_configuration_item') for e in judgement.get('evidence',[]))):
        return None
    official={(s.get('file'),s.get('source_sha256')) for s in parameter.get('sources',[])
              if s.get('file') and s.get('source_sha256') and type(s.get('page')) is int and s['page']>0}
    groups=[g for g in parameter.get('group_path',[]) if g.get('needs_review') is False
            and (g.get('first_child') is True or g.get('group_kind')=='configuration' and not g.get('number_raw'))
            and any((s.get('file'),s.get('source_sha256')) in official and type(s.get('page')) is int
                    and s['page']>0 for s in g.get('sources',[]))]
    body=judgement.get('offered_text');source_body=judgement.get('offered_source_text')
    if (not groups or not isinstance(body,str) or not isinstance(source_body,str)
            or not source_body or presentation_fact_key(body)!=presentation_fact_key(parameter['text'])
            or presentation_fact_key(source_body)!=presentation_fact_key(body)):
        return None
    digest=lambda text:hashlib.sha256(text.encode('utf-8')).hexdigest()
    identity=('file','source_file','source_path','source_sha256','page','kind','device_seq')
    cited={tuple(e.get(key) for key in identity if key!='device_seq') for e in judgement.get('evidence',[])
           if presentation_fact_key(e.get('snippet') or '')==presentation_fact_key(source_body)}
    matches=[]
    for page in pages:
        receipt=page.get('_local_source_page_receipt')
        if (not isinstance(receipt,LocalSourcePageReceipt) or page.get('_projection_source_page')
                or any(key in page for key in ('source_column','offered_column','_verified_offered_column_receipt'))
                or tuple(page.get(key) for key in identity if key!='device_seq') not in cited):
            continue
        try:
            local=receipt.metadata();path=Path(page['source_path'])
            if (local.get('protocol')!='local_source_page_v1'
                    or any(local.get(key)!=page.get(key) for key in identity)
                    or local['page_text_sha256']!=digest(page['text'])
                    or page.get('verification_status')!=local.get('verification_status')
                    or page.get('needs_review') is not False
                    or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=page['source_sha256']):
                continue
        except (KeyError,TypeError,ValueError,OSError):
            continue
        lines=list(re.finditer(r'[^\n]*(?:\n|$)',page['text']))
        for index,physical in enumerate(lines):
            line=physical[0].rstrip('\r\n');ordinal=_item_prefix(line)
            value_start=ordinal.end() if ordinal else 0
            value=line[value_start:]
            if presentation_fact_key(value)!=presentation_fact_key(body):
                continue
            limits,context=source_only_limitations(parameter['text'],
                {**page,'text':value,'_source_scope_text':page['text']})
            if limits:
                continue
            following=next((item for item in lines[index+1:] if item[0].strip()),None)
            if following:
                next_value=following[0].strip()
                hierarchical_label=re.match(r'^★?\s*\d+(?:\.\d+)+\s+'
                    r'(?=[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9 /_-]{0,30}\s*[:：])',next_value)
                independent=(_item_prefix(next_value) or hierarchical_label or re.match(
                    r'^[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9 /_-]{1,30}\s*[:：]',next_value))
                condition=re.match(r'^(?:测试条件|测量条件|环境条件|适用条件|供货范围|仅|只|限于|在)',next_value)
                if not independent or condition:
                    continue  # 分号/句号本身不能剪掉后续未知条件。
            start=physical.start();end=start+len(line)
            parent=page['text'][:start]
            boundary={'span':[following.start(),following.end()],'text':following[0]} if following else {
                'span':[len(page['text']),len(page['text'])],'text':''}
            matches.append({'protocol':'complete_source_declaration_for_display_v1',
                **{key:page.get(key) for key in identity},'page_text_sha256':local['page_text_sha256'],
                'source_span':[start,end],'raw_quote':line,
                'source_body_span':[start+value_start,end],'source_body_raw':value,
                'parent_context':{'span':[0,start],'text':parent,'text_sha256':digest(parent)},
                'following_boundary':boundary,'body':body,'body_sha256':digest(body),
                'requirement_sha256':digest(parameter['text']),
                'source_fact_key_sha256':digest(presentation_fact_key(value)),
                'checks':['local_source_receipt_and_current_original_sha256','complete_physical_declaration',
                          'parent_and_following_boundary_preserved','same_complete_existing_body',
                          'no_added_values_conditions_or_semantic_verdict']})
    return matches[0] if len(matches)==1 else None


def freeze_model(root: Path, work: Path, paths: dict, project: dict, *, input_fingerprint: str) -> dict:
    from bid_model import assemble_model, validate_model
    from machine_positive_gate import MachinePositiveSession,sanitize_external_control_fields
    from judge_deviations import load_corpus,judge_one,parse_explicit_deviations
    raw=json.loads((work/'deviation_judgements.json').read_text(encoding='utf-8'))
    # Only current local inputs can authorize machine positives. Input JSON
    # control/trace flags are proposals, never an authority or a capability.
    if not isinstance(raw,dict) or not isinstance(raw.get('judgements'),list):
        raise ValueError('判定输入须包含judgements对象列表')
    raw['judgements']=[sanitize_external_control_fields(row) if isinstance(row,dict) else row
                       for row in raw['judgements']]
    requirements=json.loads((work/'requirements.json').read_text(encoding='utf-8'))
    corpus=load_corpus(work/'att_corpus',source_fact_packs=project.get('source_fact_packs'),
                       inventory_source_fact_packs=project.get('inventory_source_fact_packs'))
    params=requirements['tech_params']
    explicit={seq:parse_explicit_deviations(pages) for seq,pages in corpus.items()}
    peer_map={p['device_seq']:[q['text'] for q in params if q.get('device_seq')==p['device_seq']]
           for p in params}
    def local_judge(parameter,display_flags):
        seq=parameter['device_seq'];pages=corpus.get(seq,[])
        return judge_one(parameter,pages,explicit.get(seq,[]),peer_requirements=peer_map[seq],**display_flags)
    resolve=source_resolver(root,paths)
    original_cache={}
    def validate_current_evidence(row):
        evidence=row.get('evidence')
        if not isinstance(evidence,list) or not evidence:
            raise ValueError('正向冻结须有当前本地来源证据')
        for e in evidence + (row.get('offered_components') or []):
            if not isinstance(e,dict) or type(e.get('page')) is not int or e['page']<1:
                raise ValueError('正向证据物理页必须为正整数')
            digest=e.get('source_sha256');location=e.get('source_path') or e.get('source_file') or e.get('file')
            if not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest) or not isinstance(location,str):
                raise ValueError('正向证据须绑定原文件及当前SHA256')
            source=resolve(location)
            if source is None or not source.is_file():raise ValueError('正向证据原文件缺失或不唯一')
            source=source.resolve();stat=source.stat();key=(str(source),digest,stat.st_size,stat.st_mtime_ns)
            if key not in original_cache:
                if hashlib.sha256(source.read_bytes()).hexdigest()!=digest:
                    raise ValueError('正向证据原文件SHA256已变化')
                suffix=source.suffix.lower()
                if suffix=='.pdf':
                    import fitz
                    with fitz.open(source) as doc:count=len(doc)
                elif suffix in {'.png','.jpg','.jpeg','.tif','.tiff','.bmp','.webp'}:
                    from PIL import Image
                    with Image.open(source) as image:count=getattr(image,'n_frames',1)
                elif suffix in {'.txt','.md'}:count=1
                else:raise ValueError('正向证据缺少本地可核实的物理页类型')
                original_cache[key]=count
            if e['page']>original_cache[key]:raise ValueError('正向证据物理页超出原文件范围')
    session=MachinePositiveSession(params,raw['judgements'],fresh_judge=local_judge,
        validate_evidence=validate_current_evidence,policy=project.get('deviation_policy'))
    # API/JSON字段只能提出候选。新投影在冻结边界从本地已核原页重新计算，
    # 不继承调用方传入的approved/auto_passed或重放标志。
    claim_rows = [row for row in raw['judgements'] if row.get('verified_source_claim')
                  or any(e.get('verified_source_claim') for e in
                         (row.get('evidence') or []) + (row.get('offered_components') or []))]
    for row in raw['judgements']:
        row.pop('source_claim_replay', None)
        row.pop('source_display_binding', None)
    if claim_rows:
        from judge_deviations import load_corpus
        from source_claims import replay_field_claim
        from source_features import replay_feature_claim
        from source_field_projection import replay_field_projection
        from source_statements import replay_statement_claim
        from named_properties import replay_named_property
        from supported_normalization import replay_normalization,replay_supported_normalization
        from source_table_configuration import replay_table_configuration
        from source_native_package_property import replay_native_package_property
        from source_multi_declarations import replay_multi_declaration
        from sensitivity_scalar import replay_sensitivity_scalar
        from complete_statement_scalar import replay_complete_statement
        from structural_materials import replay_structural_materials
        from source_fact_matching import replay_source_fact_match
        from inventory_fact_matching import replay_inventory_match
        from bound_supported_display import replay_bound_supported_display
        from bound_complete_frame_display import replay_bound_complete_display
        from technical_response import format_source_response
        by_id = {row['id']:row for row in requirements['tech_params']}
        def replay_claim(requirement,pages,proof,body):
            return (replay_field_claim(requirement,pages,proof,body)
                    or replay_feature_claim(requirement,pages,proof,body)
                    or replay_field_projection(requirement,pages,proof,body)
                    or replay_statement_claim(requirement,pages,proof,body)
                    or replay_named_property(requirement,pages,proof,body)
                    or replay_normalization(requirement,pages,proof,body)
                    or replay_table_configuration(requirement,pages,proof,body)
                    or replay_native_package_property(requirement,pages,proof,body)
                    or replay_multi_declaration(requirement,pages,proof,body)
                    or replay_sensitivity_scalar(requirement,pages,proof,body)
                    or replay_complete_statement(requirement,pages,proof,body)
                    or replay_structural_materials(requirement,pages,proof,body)
                    or replay_source_fact_match(requirement,pages,proof,body)
                    or replay_inventory_match(requirement,pages,proof,body)
                    or replay_bound_complete_display(parameter,pages,proof,body,peer_requirements=[p["text"] for p in by_id.values() if p.get("device_seq")==parameter["device_seq"]])
                    or replay_bound_supported_display(parameter,pages,proof,body,peer_requirements=[p["text"] for p in by_id.values() if p.get("device_seq")==parameter["device_seq"]]))
        for row in claim_rows:
            parameter = by_id.get(row.get('id'))
            if (not parameter or parameter.get('device_seq') != row.get('device_seq')
                    or parameter.get('text') != row.get('req_text')):
                raise ValueError('SourceClaim冻结失败：条款或设备身份不一致')
            requirement = parameter['text']
            pages = corpus.get(parameter['device_seq'], [])
            records = [(e,False) for e in row.get('evidence') or []]
            records += [(e,True) for e in row.get('offered_components') or []]
            for evidence,is_component in records:
                proof = evidence.get('verified_source_claim')
                projection=(proof.get('verified_offered_projection') or proof.get('authority_receipt')) if (
                    proof and proof.get('source_span_basis')=='verified_offered_column_text') else None
                if proof and (not replay_claim(requirement,pages,proof,proof.get('claimed_body'))
                        or evidence.get('snippet') != proof.get('raw_quote')
                        or is_component and evidence.get('text') != proof.get('raw_quote')
                        or evidence.get('source_span') != proof.get('source_span')
                        or evidence.get('source_span_basis') != proof.get('source_span_basis','physical_source_page_text')
                        or projection and (evidence.get('verified_offered_projection')!=projection
                            or evidence.get('offered_column') is not True or evidence.get('source_column')!='offered'
                            or evidence.get('source_bbox')!=projection['body_bbox']
                            or evidence.get('source_header_bbox')!=projection['header_bbox']
                            or evidence.get('source_header_text')!=projection['header_text']
                            or evidence.get('source_bbox_unit')!='pt'
                            or evidence.get('source_bbox_basis')!='verified_offered_column_body')
                        or any(evidence.get(key) != proof.get(key) for key in
                               ('file','page','source_file','source_path','source_sha256'))
                        or not any(page.get('kind') == evidence.get('kind') and all(
                            page.get(key) == proof.get(key) for key in
                            ('file','page','source_file','source_path','source_sha256','device_seq'))
                            for page in pages)):
                    raise ValueError('SourceClaim冻结失败：证据原页/字段范围重放不一致')
            proof = row.get('verified_source_claim')
            if (any((e.get('verified_source_claim') or {}).get('protocol')=='bound_supported_display_projection_v1'
                    for e,is_component in records) and (not proof or proof.get('protocol')!='bound_supported_display_projection_v1')):
                raise ValueError('SourceClaim冻结失败：属性展示须保留完整原判定包装凭证')
            if (row.get('verdict') in {'无偏离','正偏离','响应'}
                    and any((e.get('verified_source_claim') or {}).get('protocol')=='source_table_configuration_v1'
                            for e,is_component in records)
                    and (not proof or proof.get('protocol')!='source_table_configuration_v1')):
                raise ValueError('SourceClaim冻结失败：原表数量凭证须完整绑定当前确定正文')
            if (any((e.get('verified_source_claim') or {}).get('protocol')=='source_native_package_property_v1'
                    for e,is_component in records)
                    and (not proof or proof.get('protocol')!='source_native_package_property_v1')):
                raise ValueError('SourceClaim冻结失败：原表产品属性凭证须完整绑定当前正文')
            required_semantic_protocols={(e.get('verified_source_claim') or {}).get('protocol')
                for e,is_component in records} & {'source_multi_declaration_v1','typed_sensitivity_same_load_v1','complete_statement_same_literal_scalar_v1','typed_structure_materials_AND_v1','reviewed_source_fact_match_v1','bound_complete_frame_display_v1','reviewed_inventory_membership_v1'}
            if (required_semantic_protocols and (not proof or proof.get('protocol') not in
                    required_semantic_protocols | {'supported_response_normalization_v1'})):
                raise ValueError('SourceClaim冻结失败：完整源属性语义凭证须绑定正文或已本地重放的规范展示')
            if (any((e.get('verified_source_claim') or {}).get('protocol')=='supported_response_normalization_v1'
                    for e,is_component in records)
                    and (not proof or proof.get('protocol')!='supported_response_normalization_v1')):
                raise ValueError('SourceClaim冻结失败：规范展示凭证必须完整挂载在当前正文')
            if proof:
                body = proof.get('claimed_body')
                if (not replay_claim(requirement,pages,proof,body)
                        or (body if proof.get('protocol')=='bound_complete_frame_display_v1'else format_source_response(requirement,body)[0]) != row.get('offered_text')
                        or proof.get('raw_quote') != row.get('offered_source_text')
                        or sum(e.get('verified_source_claim') == proof for e in row.get('evidence') or []) != 1
                        or row.get('source_conflict') or row.get('needs_project_confirmation')
                        or row.get('verdict') not in {'无偏离','正偏离','负偏离','响应'}):
                    raise ValueError('SourceClaim冻结失败：完整原值/限定/响应正文重放不一致')
                if proof.get('protocol') in {'source_field_projection_v1','source_statement_v1','named_source_property_v1','supported_response_normalization_v1','source_table_configuration_v1','source_native_package_property_v1','source_multi_declaration_v1','typed_sensitivity_same_load_v1','complete_statement_same_literal_scalar_v1','typed_structure_materials_AND_v1','bound_supported_display_projection_v1','reviewed_source_fact_match_v1','bound_complete_frame_display_v1','reviewed_inventory_membership_v1'}:
                    from judge_deviations import judge_one,parse_explicit_deviations
                    peers=[p['text'] for p in by_id.values() if p.get('device_seq')==parameter['device_seq']]
                    semantic=judge_one(parameter,pages,parse_explicit_deviations(pages),
                        peer_requirements=peers,allow_field_display=False,allow_response_normalization=False,allow_supported_display=False,allow_complete_bound_display=False)
                    if (parameter.get('needs_review') is True or semantic['verdict'] in {'待确认','无证据待确认'}
                            or semantic['verdict']!=row.get('verdict') or semantic.get('source_conflict')
                            or not any(all(e.get(key)==proof.get(key) for key in
                                ('file','page','source_sha256','kind','source_file','source_path'))
                                for e in semantic.get('evidence',[]))
                            or proof.get('protocol')=='supported_response_normalization_v1'
                                and not replay_supported_normalization(parameter,pages,proof,body,semantic)):
                        raise ValueError('SourceClaim冻结失败：字段投影不能代替原有确定语义判定')
                digest = lambda value: hashlib.sha256(value.encode('utf-8')).hexdigest()
                row['source_claim_replay'] = {
                    'protocol':'local_source_claim_replay_v1',
                    'proof_sha256':digest(json.dumps(proof,ensure_ascii=False,sort_keys=True,separators=(',',':'))),
                    'body_sha256':digest(row['offered_text']),
                    'requirement_sha256':digest(requirement),
                    'checks':['local_original_sha256','verified_physical_page','exact_complete_field_span',
                              'parent_scope_and_conditions','unchanged_values','same_requirement_and_device']}
                if proof.get('protocol')=='source_table_configuration_v1':
                    row['source_claim_replay']['checks'] += ['native_configuration_grid','same_model_double_page',
                        'dimensionless_inventory_count','complete_inventory_AND_graph']
                if proof.get('protocol')=='source_native_package_property_v1':
                    row['source_claim_replay']['checks'] += ['native_package_property_grid','same_model_double_page',
                        'complete_built_in_property_AND_graph','separate_package_quantity_metadata']
                if proof.get('protocol')=='source_multi_declaration_v1':
                    row['source_claim_replay']['checks'] += ['same_model_declaration_AND','all_requested_named_atoms',
                        'local_optional_member_roles','exact_positive_peer_scope_disambiguation']
                if proof.get('protocol')=='complete_statement_same_literal_scalar_v1':
                    row['source_claim_replay']['checks'] += ['complete_literal_AND_frame',
                        'one_same_actual_point_to_nonstrict_bound','no_value_unit_or_condition_replacement']
                if proof.get('protocol')=='typed_sensitivity_same_load_v1':
                    row['source_claim_replay']['checks'] += ['same_explicit_nominal_load','literal_mg_value_unchanged',
                        'point_entails_same_nonstrict_upper_bound']
            # This capability exists only after every present proof and the
            # complete bound body/semantic result above have replayed locally.
            session.certify_replayed_result(row,validated_public_body=row['offered_text'] if proof else None)
    result=session.evaluate(project=project,reviews=read_reviews(root,work,project),source_resolver=resolve)
    session.authorize_evaluated_result(result)
    # 该收据只绑定已经确定的完整正文，供纯展示组标题使用。外来同名字段上方已丢弃。
    from judge_deviations import load_corpus
    requirements=json.loads((work/'requirements.json').read_text(encoding='utf-8'))
    by_id={row['id']:row for row in requirements['tech_params']}
    for row in result['judgements']:
        identity=row.get('id')
        if not isinstance(identity,str) or identity not in by_id:
            raise ValueError('展示来源绑定失败：未知招标条款ID')
        # This new semantic route cannot become an ordinary API row by deleting
        # every proof field. Detect its authority from local sources afresh.
        from complete_statement_scalar import complete_statement_candidates
        pages=corpus.get(row['device_seq'],[])
        if (row.get('verdict') in {'无偏离','正偏离','响应'}
                and any(complete_statement_candidates(by_id[identity],page,all_pages=pages) for page in pages)
                and (row.get('verified_source_claim') or {}).get('protocol') not in {
                    'complete_statement_same_literal_scalar_v1','supported_response_normalization_v1','bound_complete_frame_display_v1'}):
            raise ValueError('SourceClaim冻结失败：完整源语句同点比较须保留可重放的语义凭证')
        from bound_complete_frame_display import unwrapped_complete_bound_response_matches
        if not unwrapped_complete_bound_response_matches(by_id[identity],pages,row,
                peer_requirements=[p['text']for p in by_id.values()if p.get('device_seq')==row['device_seq']],
                positive_as_no_deviation=(project.get('deviation_policy')or{}).get('positive_as_no_deviation')is True):
            raise ValueError('SourceClaim冻结失败：完整边界展示请求无外层凭证时须保持本地原判定及真实点正文')
        from source_fact_matching import source_fact_match_candidates,source_fact_request_present
        if (row.get('verdict') in {'无偏离','正偏离','负偏离','响应'}
                and source_fact_request_present(by_id[identity],pages)):
            from judge_deviations import judge_one,parse_explicit_deviations
            local=judge_one(by_id[identity],pages,parse_explicit_deviations(pages),
                peer_requirements=[p['text']for p in by_id.values()if p.get('device_seq')==row['device_seq']],
                allow_field_display=False,allow_response_normalization=False,allow_supported_display=False,allow_complete_bound_display=False)
            expected=local['verdict']
            if expected=='正偏离'and (project.get('deviation_policy')or{}).get('positive_as_no_deviation')is True:expected='无偏离'
            if (row.get('verdict')!=expected or row.get('source_conflict')!=local.get('source_conflict')
                    or row.get('needs_project_confirmation')!=local.get('needs_project_confirmation')):
                raise ValueError('SourceClaim冻结失败：来源事实类型请求必须保留本地完整来源冲突/否定判定')
        if (row.get('verdict') in {'无偏离','正偏离','负偏离','响应'}
                and any(source_fact_match_candidates(by_id[identity],page,all_pages=pages) for page in pages)
                and (row.get('verified_source_claim') or {}).get('protocol') not in {
                    'reviewed_source_fact_match_v1','supported_response_normalization_v1'}):
            raise ValueError('SourceClaim冻结失败：已审来源事实比较须保留完整本地语义凭证')
        from inventory_fact_matching import inventory_request_present,inventory_match_candidates
        if row.get('verdict') in {'无偏离','正偏离','负偏离','响应'} and inventory_request_present(by_id[identity],pages):
            from judge_deviations import judge_one,parse_explicit_deviations
            local=judge_one(by_id[identity],pages,parse_explicit_deviations(pages),
                peer_requirements=[p['text']for p in by_id.values()if p.get('device_seq')==row['device_seq']],
                allow_field_display=False,allow_response_normalization=False,allow_supported_display=False,allow_complete_bound_display=False)
            expected=local['verdict']
            if expected=='正偏离'and (project.get('deviation_policy')or{}).get('positive_as_no_deviation')is True:expected='无偏离'
            if row.get('verdict')!=expected or row.get('source_conflict')!=local.get('source_conflict') or row.get('needs_project_confirmation')!=local.get('needs_project_confirmation'):
                raise ValueError('SourceClaim冻结失败：配置来源类型请求须保持本地全来源冲突/供货角色判定')
        if (row.get('verdict') in {'无偏离','正偏离','负偏离','响应'}
                and any(inventory_match_candidates(by_id[identity],page,all_pages=pages)for page in pages)
                and (row.get('verified_source_claim')or{}).get('protocol') not in {'reviewed_inventory_membership_v1','supported_response_normalization_v1'}):
            raise ValueError('SourceClaim冻结失败：已审配置成员须保留可重放原成员/全配置组凭证')
        from structural_materials import structural_material_candidates
        if (row.get('verdict') in {'无偏离','正偏离','响应'}
                and any(structural_material_candidates(by_id[identity],page,all_pages=pages) for page in pages)
                and (row.get('verified_source_claim') or {}).get('protocol') not in {
                    'typed_structure_materials_AND_v1','supported_response_normalization_v1'}):
            raise ValueError('SourceClaim冻结失败：四物件材质语义须保留本地原表凭证')
        from bound_supported_display import unwrapped_supported_property_response_matches
        if ((row.get('verified_source_claim') or {}).get('protocol')!='bound_supported_display_projection_v1'
                and not unwrapped_supported_property_response_matches(by_id[identity],pages,row,
                    peer_requirements=[p['text'] for p in by_id.values() if p.get('device_seq')==row['device_seq']],
                    positive_as_no_deviation=(project.get('deviation_policy') or {}).get('positive_as_no_deviation') is True)):
            raise ValueError('SourceClaim冻结失败：无包装凭证时只能保留本地原判定正文及结论')
        proof=_complete_declaration_display_binding(by_id[identity],row,pages)
        if proof:
            row['source_display_binding']=proof
    spec=project.get('quote_row_splits',str(work/'quote_row_splits.json'))
    if isinstance(spec,(list,dict)):plan=spec
    else:
        path=Path(spec);path=path if path.is_absolute() else root/path
        plan=json.loads(path.read_text()) if path.is_file() else []
    plans=plan.get('splits',[]) if isinstance(plan,dict) else plan
    if plans or any(any('typed_split_binding' in segment for segment in row.get('display_segments',[])
                        if isinstance(segment,dict)) for row in result['judgements']):
        from display_responses import freeze_segments
        requirements=json.loads((work/'requirements.json').read_text())
        result=freeze_segments(result,requirements,plans,project=project,resolve_source=source_resolver(root,paths),source_pages=corpus)
    model=assemble_model(work,project,result,input_fingerprint=input_fingerprint)
    validate_model(model)
    return model


def read_model(work: Path, fingerprint: str) -> dict:
    from bid_model import load_model
    path=work/'bid_model.json'
    if not path.is_file():raise ValueError('缺少冻结投标模型，请先运行model或judge')
    return load_model(path,expected_fingerprint=fingerprint)


def cite_evidence(judgement: dict | None) -> str:
    # Formatting is explicit and stateless. Preserve historical citation text.
    if not judgement:return '—'
    evidence=judgement.get('evidence') or []
    if not evidence:text=(judgement.get('reason') or '')[:80]
    else:
        first=evidence[0];name=Path(first.get('file') or '').name;page=first.get('page') or ''
        snippet=' '.join((first.get('snippet') or '').split())[:60]
        text=f'{name} 第{page}页：「{snippet}」' if name else (judgement.get('reason') or '')[:80]
    if judgement.get('r7_rule') in ('项目人工复核','复核匹配失败'):
        text=f"〔{judgement['r7_rule']}〕{judgement['r7_note']}；{text}"
    return text


def device_summary(judgements: list[dict]) -> dict[int,str]:
    by=defaultdict(Counter)
    for row in judgements:
        label='待确认' if row['verdict'] in ('待确认','无证据待确认') else row['verdict']
        by[row['device_seq']][label]+=1
    return {seq:'；'.join(f'{key}{counts[key]}项' for key in ('负偏离','待确认','正偏离') if counts[key]) or '无偏离'
            for seq,counts in by.items()}


STAR_COMMITMENT='商务要求及技术★条款响应以本投标文件逐条响应和对应证明材料为准。'
CREDIT_SITES=('国家企业信用信息公示系统','信用中国','中国执行信息公开网')


def qualification_content(project: dict) -> tuple[list[tuple[str,str]],list[dict]]:
    rows=[];logs=[];marker='（待公司确认属实）'
    for row in project.get('qualification_commitments') or []:
        if isinstance(row,str):text,pending=row+marker,True
        elif isinstance(row,dict) and row.get('text'):
            pending=row.get('confirmed') is not True;text=row['text']+(marker if pending else '')
        else:raise ValueError('qualification_commitments 每条须为文本或含text/confirmed的对象')
        status='待公司确认' if pending else '项目已确认'
        rows.append((text,status));logs.append({'item':str(len(rows)),'class':status,'text':text})
    if not rows:
        text='投标人资格承诺按招标文件规定格式逐条签署确认。'+marker
        rows=[(text,'待公司确认')];logs=[{'item':'1','class':'待公司确认','text':text}]
    return rows,logs


def star_content(project: dict) -> tuple[str,dict]:
    text=project.get('star_commitment') or STAR_COMMITMENT
    return text,{'item':'3.4','class':'项目确认文本' if project.get('star_commitment') else '逐条响应为准','text':text}
