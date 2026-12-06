"""项目确认数据到正文的唯一映射；不读取对照成品，也不填入示例事实。"""
from __future__ import annotations

from pathlib import Path
import hashlib
import json
import re
import unicodedata
from repo_paths import load_project, load_paths, validate_project

ROOT = Path(__file__).resolve().parents[1]
QUOTE_HEADERS = ["序号", "货物名称", "型号", "品牌（或生产厂家）", "招标文件要求的设备（技术）参数", "投标设备（技术）参数", "偏离情况", "计量单位", "数量", "投标单价（元）", "小计（元）", "证明材料页码范围"]


def project_data() -> dict:
    project = load_project(ROOT)
    errors = validate_project(project)
    if errors:
        raise ValueError("项目配置无效：" + "；".join(errors))
    return project


def quote_placeholder(project: dict | None = None) -> str:
    """缺报价时保留招标格式空栏；不把最高限价当成投标价。"""
    return str((project or project_data()).get("quote_placeholder", "____"))


def offered_parameter(judgement: dict | None) -> str:
    """只使用本次显式投标参数或可判定证据，不用招标要求反填投标承诺。"""
    judgement = judgement or {}
    if 'offered_components' in judgement:
        from technical_response import display_offer
        return display_offer(judgement)
    offered = judgement.get("offered_text")
    if isinstance(offered, str) and offered.strip():
        return offered.strip()
    if judgement.get("verdict") not in ("无偏离", "响应", "正偏离", "负偏离"):
        return "【待确认】"
    for evidence in judgement.get("evidence") or []:
        if not isinstance(evidence, dict):
            continue
        snippet = evidence.get("snippet")
        if evidence.get("file") and evidence.get("page") and isinstance(snippet, str) and snippet.strip():
            cleaned = clean_offered_snippet(snippet, judgement)
            if cleaned:
                return cleaned
    return "【待确认】"


def clean_offered_snippet(snippet: str, judgement: dict) -> str:
    """裁出参数条本身，移除来源页署名落款；源文仍完整保存在证据JSON中。"""
    text = re.split(r"公司名称\s*[（(]\s*(?:公章|盖章)|(?:^|\s)日期\s*[:：]|(?:^|\s)(?:签字|签署人|盖章)\s*[:：]", snippet, maxsplit=1)[0].strip()
    if not text:
        return ""
    # 若本条要求完整出现在证据里，取证据对应原始字串，不能从req_text反填。
    chars, positions = [], []
    for i, char in enumerate(text):
        if not char.isspace():
            chars.append(char); positions.append(i)
    compact = ''.join(chars)
    required = ''.join(str(judgement.get('req_text') or '').split()).rstrip('；;。')
    at = compact.find(required) if required else -1
    if at >= 0:
        return text[positions[at]:positions[at+len(required)-1]+1].strip()
    clause = str(judgement.get('param_n') or '').lstrip('★').strip()
    if re.fullmatch(r"\d+(?:\.\d+)*", clause):
        marker = re.compile(r"(?:^|\s)★?\s*" + re.escape(clause) + r"(?:[、．.](?!\d)\s*|\s+)")
        match = marker.search(text)
        if match:
            target = text[match.end():]
            parts = clause.split('.')
            parts[-1] = str(int(parts[-1])+1)
            following = '.'.join(parts)
            end = re.search(r"\s+★?\s*" + re.escape(following) + r"(?:[、．.](?!\d)\s*|\s+)", target)
            return (target[:end.start()] if end else target).strip()
    return text


def load_quote_row_splits(project=None):
    """可选排版计划；不改变语义条款与判定。"""
    import json
    project = project or load_project(ROOT)
    spec = project.get("quote_row_splits")
    if isinstance(spec, (list, dict)):
        data = spec
    else:
        path = Path(spec) if spec else ROOT / "work" / "quote_row_splits.json"
        if not path.is_absolute():
            path = ROOT / path
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    records = data.get("splits", []) if isinstance(data, dict) else data
    if not isinstance(records, list) or any(not isinstance(record,dict) for record in records):
        raise ValueError("quote_row_splits须包含splits对象列表")
    return records


def load_quote_group_styles(devices, project=None):
    """Explicit build/audit input; synthetic quote_data calls never load it."""
    from quote_group_styles import load_group_styles
    project = project or load_project(ROOT)
    configured = project.get("quote_group_styles")
    if configured is not None and not isinstance(configured, str):
        raise ValueError("quote_group_styles须为本机JSON计划路径")
    path = Path(configured) if configured else ROOT / "work" / "quote_group_styles.json"
    if not path.is_absolute():
        path = ROOT / path
    if not path.is_file() and configured is None:
        return None
    return load_group_styles(path, devices, Path(load_paths(ROOT)["package_root"]))


def _split_source_path(file):
    path = Path(file)
    if path.is_absolute():
        return path
    candidate = Path(load_paths(ROOT).get("package_root", ROOT)) / path
    return candidate if candidate.is_file() else ROOT / path


def _split_parts(seq, parameter, plans, consumed):
    import hashlib
    text = (parameter or {}).get("text") or "【待确认】"
    hits = [(i,record) for i,record in enumerate(plans) if int(record.get("device_seq",-1)) == seq and record.get("req_text") == text]
    if not hits:
        return [text], None
    if len(hits) != 1:
        raise ValueError(f"设备{seq}同条款有多份排版切分计划")
    i,record = hits[0]
    parts = record.get("parts") or record.get("segments")
    if not isinstance(parts,list) or len(parts)<2 or any(not isinstance(part,str) or not part for part in parts) or ''.join(parts) != text:
        raise ValueError(f"设备{seq}排版切分必须完整且逐字覆盖原条款")
    sources = (parameter or {}).get("sources") or []
    bound = any(source.get("file") == record.get("source_file") and source.get("page") == record.get("source_page")
                and source.get("source_sha256") == record.get("source_sha256") for source in sources)
    if not bound or not record.get("source_sha256"):
        raise ValueError(f"设备{seq}排版切分的源文件、页码或SHA与当前参数不匹配")
    path = _split_source_path(record["source_file"])
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != record["source_sha256"]:
        raise ValueError(f"设备{seq}排版切分源文件内容已变化")
    consumed.add(i)
    return parts, record


def _offered_split_part(judgement, part):
    """仅当本分段能独立定位到当前证据时填写；否则待确认。"""
    judgement = judgement or {}
    if 'offered_components' in judgement:
        from technical_response import display_offer
        return display_offer(judgement, part)
    if judgement.get("verdict") not in ("响应","无偏离","正偏离","负偏离"):
        return "【待确认】"
    snippets = ([judgement['offered_text']] if judgement.get('offered_text') else []) + [e.get('snippet') or '' for e in judgement.get('evidence') or []]
    required = ''.join(part.split()).rstrip('；;。')
    for snippet in snippets:
        characters, positions = [], []
        for position,character in enumerate(snippet):
            if not character.isspace():
                characters.append(character);positions.append(position)
        start = ''.join(characters).find(required) if required else -1
        if start >= 0:
            return snippet[positions[start]:positions[start+len(required)-1]+1].strip()
    return "【待确认】"


def requirement_prefix(parameter: dict, part_index: int = 0, group_styles=None) -> str:
    """Render source hierarchy while keeping the original body independently reversible."""
    if part_index:
        return ''
    number = str(parameter.get('n') or '').strip()
    groups = parameter.get('group_path') or []
    inherited_star = any(group.get('star') for group in groups)
    explicit_star = parameter.get('child_explicit_star', parameter.get('star'))
    marker = '★' if explicit_star or parameter.get('star') and not inherited_star else ''
    unnumbered_config = next((group for group in reversed(groups)
                             if group.get('group_kind') == 'configuration' and not group.get('number_raw')), None)
    def child_number():
        if parameter.get('child_explicit_number') is False:
            return ''
        if parameter.get('child_number_raw'):
            return str(parameter['child_number_raw']).rstrip()
        return number
    if unnumbered_config:
        # Accepted project form abbreviates unnumbered configuration groups.
        # The full official label and physical page remain in group_path.
        mode = group_styles.mode_for(unnumbered_config) if group_styles is not None else None
        mode = mode or 'repeat_short'
        if mode == 'repeat_short' or mode == 'first_full_then_short' and not unnumbered_config.get('first_child'):
            return marker + '配置' + number + ' '
        parent = str(unnumbered_config.get('raw_text') or '').strip() if unnumbered_config.get('first_child') else ''
        child = marker + child_number()
        return (parent + child + ' ') if parent or child else ''
    number = child_number()
    parents = []
    for group in groups:
        mode = group_styles.mode_for(group) if group_styles is not None else None
        if mode == 'separate_heading':
            continue
        if not group.get('first_child'):
            continue
        raw = str(group.get('raw_text') or '').strip()
        if raw:
            parents.append(raw)
    child = marker + number
    return (''.join(parents) + child + ' ') if parents or child else ''


def _native_configuration_display_binding(parameter,judgement,offered):
    """Validate frozen display metadata only; never rejudge a source or verdict."""
    proof=judgement.get('verified_source_claim');replay=judgement.get('source_claim_replay')
    if (not isinstance(proof,dict) or proof.get('protocol')!='source_table_configuration_v1'
            or not isinstance(replay,dict) or replay.get('protocol')!='local_source_claim_replay_v1'):
        return None
    digest=lambda text:hashlib.sha256(text.encode()).hexdigest()
    key=lambda text:re.sub(r'\s+','',unicodedata.normalize('NFKC',str(text or ''))).rstrip(';。.')
    proof_sha=digest(json.dumps(proof,ensure_ascii=False,sort_keys=True,separators=(',',':')))
    checks={'native_configuration_grid','same_model_double_page','dimensionless_inventory_count','complete_inventory_AND_graph'}
    if (not checks.issubset(set(replay.get('checks') or []))
            or replay.get('proof_sha256')!=proof_sha or replay.get('body_sha256')!=digest(offered)
            or replay.get('requirement_sha256')!=digest(parameter.get('text',''))
            or proof.get('requirement_key')!=key(parameter.get('text',''))
            or proof.get('claimed_body')!=offered or proof.get('raw_quote')!=judgement.get('offered_source_text')
            or proof.get('count_dimension')!='dimensionless_discrete_item_count'
            or proof.get('source_classifier') is not None):
        return None
    try:
        native=proof['native_table'];graph=proof['inventory_AND_graph']
        if (native['quantity_column_index']!=2 or native['source_classifier_column'] is not None
                or [key(c['text']) for c in native['rows'][0]['cells']]!=['订货号','品名和描述','数量']
                or not graph):return None
        if len(graph)==1:
            public_count=re.fullmatch(r'.+?([1-9][0-9]*)(台|个)',key(offered))
            if (not public_count or public_count[1]!=graph[0]['source_count_raw']
                    or public_count[2]!=graph[0]['public_classifier']):return None
        start,end=proof['source_span']
        if end-start!=len(proof['raw_quote']):return None
        for atom in graph:
            count=atom['source_count'];raw=atom['source_count_raw'];requested=atom['requested_atom']
            if (type(count) is not int or count<=0 or raw!=str(count) or requested['count']!=raw
                    or atom['source_classifier'] is not None or atom['public_classifier'] not in {'台','个'}
                    or atom['public_classifier']!=requested['classifier']
                    or atom['native_row']['cells'][2]['text']!=raw
                    or key(atom['native_row']['cells'][1]['text'])!=key(atom['source_name_raw'])):return None
            binding=atom['source_row_binding'];a,b=binding['span']
            if not start<=a<b<=end or proof['raw_quote'][a-start:b-start]!=binding['raw_quote']:return None
            if atom['source_attributes']['kind']=='cuvette':
                if key(atom['source_name_raw']+raw+atom['public_classifier']) not in key(offered):return None
            elif key(offered)!=key(parameter.get('text','')):return None
        model=proof['model_binding']['source_model']
        if not (model==proof['model_binding']['page1_model']['value']
                ==proof['model_binding']['page2_title']['value']
                ==native['native_model']['value']==native['native_title']['value']):return None
    except (KeyError,TypeError,ValueError):return None
    if not any(e.get('verified_source_claim')==proof and e.get('snippet')==proof['raw_quote']
            and e.get('source_span')==proof['source_span'] and all(e.get(k)==proof.get(k)
                for k in ('file','page','kind','source_file','source_path','source_sha256'))
            for e in judgement.get('evidence',[])):
        return None
    return {'source_table_proof_sha256':proof_sha,
        'basis':'same_frozen_official_configuration_prefix_for_native_count_rows'}


def _configuration_response_prefix(parameter, judgement, offered, prefix, part_index):
    """配置数量行的官方组标题仅作展示装饰；不改变冻结正文或结论。"""
    if (not parameter or part_index or not prefix or parameter.get('needs_review') is not False
            or judgement.get('source_conflict') or judgement.get('needs_project_confirmation')
            or judgement.get('verdict') not in ('无偏离','响应','正偏离','负偏离')):
        return '',None
    sources={(s.get('file'),s.get('source_sha256')) for s in parameter.get('sources',[])
             if s.get('file') and s.get('source_sha256') and isinstance(s.get('page'),int) and s['page']>0}
    groups=[group for group in parameter.get('group_path',[]) if group.get('group_kind')=='configuration'
            and group.get('needs_review') is False and any((s.get('file'),s.get('source_sha256')) in sources
                and isinstance(s.get('page'),int) and s['page']>0 for s in group.get('sources',[]))]
    if not groups:
        return '',None
    table_binding=_native_configuration_display_binding(parameter,judgement,offered)
    if table_binding:
        return prefix,{**table_binding,'group_ids':[g.get('group_id') for g in groups],
            'official_sources':[s for g in groups for s in g.get('sources',[])]}
    from technical_response import quantity_item
    required,displayed=quantity_item(parameter.get('text','')),quantity_item(offered)
    if not required or not displayed or required['name']!=displayed['name']:
        return '',None
    for evidence in judgement.get('evidence',[]):
        proof=evidence.get('verified_configuration_item')
        if not isinstance(proof,dict):
            continue
        try:
            start,end=proof['item_span'];context_start,context_end=proof['context_span']
            valid=(all(proof.get(key)==evidence.get(key) for key in ('file','page','source_sha256','source_path'))
                and proof['raw_item']==evidence.get('snippet') and quantity_item(proof['raw_item'])==displayed==proof['quantity']
                and 0<=context_start<=start<end<=context_end
                and proof['context_text'][start-context_start:end-context_start]==proof['raw_item']
                and proof['context_text'].startswith(proof['header_text']))
        except (KeyError,TypeError,ValueError):
            valid=False
        if valid:
            return prefix,{'group_ids':[group.get('group_id') for group in groups],
                           'official_sources':[source for group in groups for source in group.get('sources',[])],
                           'basis':'same_frozen_official_configuration_prefix_as_requirement_column'}
    return '',None


def _complete_declaration_response_prefix(parameter, judgement, offered, prefix, part_index):
    """Decorate a locally frozen complete body with an actual official group label."""
    if (not parameter or part_index or not prefix or parameter.get('needs_review') is not False
            or judgement.get('source_conflict') or judgement.get('needs_project_confirmation')
            or judgement.get('verdict') not in ('无偏离','响应','正偏离','负偏离')):
        return '',None
    binding=judgement.get('source_display_binding')
    digest=lambda text:hashlib.sha256(text.encode('utf-8')).hexdigest()
    if (not isinstance(binding,dict) or binding.get('protocol')!='complete_source_declaration_for_display_v1'
            or binding.get('body')!=offered or binding.get('body_sha256')!=digest(offered)
            or binding.get('requirement_sha256')!=digest(parameter.get('text',''))):
        return '',None
    official={(s.get('file'),s.get('source_sha256')) for s in parameter.get('sources',[])
              if s.get('file') and s.get('source_sha256') and type(s.get('page')) is int and s['page']>0}
    compact=lambda text:re.sub(r'\s+','',str(text or ''))
    groups=[g for g in parameter.get('group_path',[]) if g.get('needs_review') is False
            and any((s.get('file'),s.get('source_sha256')) in official and type(s.get('page')) is int
                    and s['page']>0 for s in g.get('sources',[]))
            and ((g.get('first_child') is True and compact(g.get('raw_text'))
                  and compact(g['raw_text']) in compact(prefix))
                 or (g.get('group_kind')=='configuration' and not g.get('number_raw')
                     and prefix.lstrip('★').startswith('配置')))]
    if not groups:
        return '',None
    try:
        start,end=binding['source_span']
        body_start,body_end=binding['source_body_span']
        parent=binding['parent_context'];following=binding['following_boundary']
        next_start,next_end=following['span']
        if (type(start) is not int or type(end) is not int or not 0<=start<end
                or end-start!=len(binding['raw_quote'])
                or type(body_start) is not int or type(body_end) is not int
                or not start<=body_start<body_end<=end
                or binding['raw_quote'][body_start-start:body_end-start]!=binding['source_body_raw']
                or parent['span']!=[0,start] or len(parent['text'])!=start
                or digest(parent['text'])!=parent['text_sha256']
                or type(next_start) is not int or type(next_end) is not int
                or not end<=next_start<=next_end or next_end-next_start!=len(following['text'])
                or compact(judgement.get('offered_source_text')) not in compact(binding['raw_quote'])):
            return '',None
    except (KeyError,TypeError,ValueError):
        return '',None
    if not any(all(e.get(key)==binding.get(key) for key in
                   ('file','source_file','source_path','source_sha256','page','kind'))
               and compact(e.get('snippet')).rstrip(';；。.')==compact(judgement.get('offered_source_text')).rstrip(';；。.')
               for e in judgement.get('evidence',[])):
        return '',None
    return prefix,{'group_ids':[g.get('group_id') for g in groups],
                   'official_sources':[s for g in groups for s in g.get('sources',[])],
                   'source_display_binding_sha256':digest(json.dumps(
                       binding,ensure_ascii=False,sort_keys=True,separators=(',',':'))),
                   'basis':'same_frozen_official_group_prefix_for_complete_source_bound_body'}


def quote_data(devices, judgement_index, brand_model, ceilings, project, row_splits=None, *, return_mapping=False, group_styles=None, require_frozen_segments=False):
    """展开展示行；每行保留原语义判定与字符span，不增加新语义参数。"""
    rows, groups, mapping, consumed = [], [], [], set()
    plans = row_splits or []
    if group_styles is not None:
        group_styles.begin()
    for device in devices:
        seq = int(device["seq"])
        ceiling = ceilings.get(seq, {})
        bm = brand_model.get(seq, brand_model.get(str(seq), {}))
        first = 1 + len(rows)
        for row_no, param in enumerate(device.get("params") or [None], 1):
            judgement = judgement_index.get((seq, row_no)) or {}
            parts, split = _split_parts(seq,param,plans,consumed)
            span_start = 0
            for part_index, part in enumerate(parts):
                display_verdict = judgement.get('verdict') or '待确认'
                if len(parts)>1 and ('display_segments' in judgement or require_frozen_segments):
                    from display_responses import display_segment
                    segment=display_segment(judgement,part,[span_start,span_start+len(part)])
                    offered,display_verdict=segment['offered_text'],segment['verdict']
                else:
                    offered = offered_parameter(judgement) if len(parts)==1 else _offered_split_part(judgement,part)
                # Keep the source ordinal and mandatory marker visible. They
                # are presentation metadata, outside the reversible body span.
                prefix = ''
                if param and part_index == 0:
                    prefix = requirement_prefix(param, part_index, group_styles=group_styles)
                display_requirement = prefix + part
                source_offered=offered
                offered_prefix,offered_prefix_binding=_configuration_response_prefix(param,judgement,offered,prefix,part_index)
                if not offered_prefix:
                    offered_prefix,offered_prefix_binding=_complete_declaration_response_prefix(param,judgement,offered,prefix,part_index)
                offered=offered_prefix+source_offered
                rows.append((seq, device["name"], bm.get("model", "【待确认】"), bm.get("brand", "【待确认】"), display_requirement,
                             offered, display_verdict, ceiling.get("unit", "台"), ceiling.get("qty", 1),
                             quote_placeholder(project), quote_placeholder(project), "【待填】"))
                mapping.append({"display_row":len(rows),"device_seq":seq,"source_parameter_index":row_no,
                                "source_judgement_id":judgement.get("id"),"span":[span_start,span_start+len(part)],
                                "source_req_text":(param or {}).get("text") or "【待确认】","display_req_text":part,
                                "display_prefix":prefix,"rendered_req_text":display_requirement,
                                "semantic_verdict":judgement.get("verdict") or "待确认","display_verdict":display_verdict,"offered_text":offered,
                                "source_offered_text":source_offered,"offered_prefix":offered_prefix,
                                "offered_prefix_binding":offered_prefix_binding,
                                "layout_split":split is not None,"source_binding":{key:split[key] for key in ("source_file","source_sha256","source_page")} if split else None,
                                "separate_group_headings": [group.get('raw_text') for group in (param or {}).get('group_path',[])
                                    if part_index == 0 and group.get('first_child') and group_styles is not None
                                    and group_styles.mode_for(group) == 'separate_heading']})
                span_start += len(part)
        groups.append((seq, first, len(rows)))
    if len(consumed) != len(plans):
        raise ValueError("排版切分计划存在未匹配的设备或完整原文条款")
    if group_styles is not None:
        group_styles.finish()
    return (rows, groups, mapping) if return_mapping else (rows, groups)


def append_quote_total(table, project):
    """按招标格式合并合计行；未报价时仅保留空栏。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    row = table.add_row()
    label = row.cells[0].merge(row.cells[8])
    amount = row.cells[9].merge(row.cells[11])
    label.text = "合计（元）"
    amount.text = quote_placeholder(project)
    for cell in (label,amount):
        for paragraph in cell.paragraphs:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return row


def apply_section_profile(section, profile, role):
    """创建内容前即应用本机页面几何，使表宽和图片适配最终版心。"""
    if not profile:
        return
    from docx.shared import Twips
    from docx.enum.section import WD_ORIENT
    records = [record for record in profile.get('sections',[]) if record.get('role') == role]
    if len(records) != 1:
        raise ValueError(f'layout_profile缺少唯一页面角色：{role}')
    record = records[0]
    for attribute in ('page_width','page_height','top_margin','bottom_margin','left_margin','right_margin','header_distance','footer_distance'):
        value = record.get(attribute+'_twips')
        if isinstance(value,bool) or not isinstance(value,int) or value<0:
            raise ValueError(f'layout_profile.{role}.{attribute}_twips须为非负整数twips')
        setattr(section,attribute,Twips(value))
    section.orientation = WD_ORIENT.LANDSCAPE if section.page_width > section.page_height else WD_ORIENT.PORTRAIT


def clear_cover_section_breaks(doc):
    """封面和目录同一纵向节；清除模板遗留分节，分页由调用方显式添加。"""
    from docx.oxml.ns import qn
    for paragraph in list(doc.paragraphs):
        properties=paragraph._p.pPr
        had_boundary=False
        if properties is not None and properties.sectPr is not None:
            had_boundary=True
            properties.remove(properties.sectPr)
        for br in paragraph._p.findall('.//'+qn('w:br')):
            if br.get(qn('w:type')) == 'page':
                had_boundary=True
                br.getparent().remove(br)
        if had_boundary and not paragraph.text.strip() and not paragraph._p.findall('.//'+qn('w:drawing')):
            # 只移除旧边界形成的空段，保留封面本来用于留白的普通空段。
            if not paragraph._p.findall('.//'+qn('w:fldChar')):
                paragraph._p.getparent().remove(paragraph._p)


def select_evidence_pages(equipment, page_counts, judgements, configured, source_root):
    """单张彩页只作为待验候选；所有确认函、其他证明及被引用页始终保留。"""
    import hashlib
    selections = configured.get("selections") or []
    if not isinstance(selections, list):
        raise ValueError("evidence_selection.selections须为列表")
    selected, resolved, omitted, pending, conflicts = {}, [], [], [], []
    used_config = set()
    source_root = Path(source_root).resolve()

    def source_name(path):
        path = Path(path).resolve()
        try:
            return path.relative_to(source_root).as_posix()
        except ValueError:
            return str(path)

    def matches(name, path):
        if name and Path(str(name)).is_absolute() and Path(str(name)).resolve() == Path(path).resolve():
            return True
        return str(name) in (source_name(path), str(Path(path).resolve()), Path(path).name)

    for seq, files in sorted(equipment.items()):
        seq = int(seq)
        brochures = sorted(Path(p) for p in files.get("brochure", []))
        for kind, paths in files.items():
            for path in paths:
                path = Path(path)
                selected[path] = set() if kind == "brochure" else set(range(1, page_counts[path] + 1))
        configured_for_device = [(i, r) for i, r in enumerate(selections) if int(r.get("device_seq", -1)) == seq]
        confirmed = True
        reasons = {}
        if configured_for_device:
            for i, record in configured_for_device:
                candidates = [p for p in brochures if matches(record.get("source_file"), p)]
                if len(candidates) != 1:
                    raise ValueError(f"设备{seq}彩页选择的source_file不存在或不唯一")
                path = candidates[0]
                page = record.get("page")
                if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= page_counts[path]:
                    raise ValueError(f"设备{seq}彩页选择的物理页码越界")
                if record.get("source_sha256") and hashlib.sha256(path.read_bytes()).hexdigest() != record["source_sha256"]:
                    raise ValueError(f"设备{seq}彩页选择源文件SHA已变化")
                selected[path].add(page)
                reasons[(path,page)] = "configured_brochure"
                confirmed = confirmed and record.get("status") == "confirmed"
                used_config.add(i)
        elif brochures:
            selected[brochures[0]].add(1)
            reasons[(brochures[0],1)] = "default_first_page_pending_photo_review"
            confirmed = False

        # 确认函、参数页不得裁掉；引用到的彩页也不因“只选一张”而删除。
        extra_proof = []
        allpaths = [Path(p) for paths in files.values() for p in paths]
        for judgement in judgements:
            if int(judgement["device_seq"]) != seq:
                continue
            for evidence in judgement.get("evidence") or []:
                source = evidence.get("source_path") or evidence.get("source_file") or evidence.get("file")
                candidates = [p for p in allpaths if matches(source, p)]
                if len(candidates) != 1:
                    raise ValueError(f"设备{seq}引用证据来源未出现在附件清单或不唯一")
                path = candidates[0]
                page = evidence.get("page")
                if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= page_counts[path]:
                    raise ValueError(f"设备{seq}引用证据物理页码越界")
                if page not in selected[path]:
                    selected[path].add(page)
                    reasons[(path,page)] = "required_cited_proof_page"
                    if path in brochures:
                        extra_proof.append({"source_file": source_name(path), "page": page})
        brochure_pages = sum(len(selected[p]) for p in brochures)
        if extra_proof and brochure_pages > 1:
            conflicts.append({"device_seq":seq,"reason":"单张设备彩页目标与必留引用证明页并存","proof_pages_added":extra_proof})
            confirmed = confirmed and configured.get("proof_preservation_confirmed") is True
        if brochures and not confirmed:
            pending.append(seq)
        for kind, paths in files.items():
            for path in paths:
                path = Path(path)
                sha = hashlib.sha256(path.read_bytes()).hexdigest()
                keep = sorted(selected[path])
                resolved.append({"device_seq":seq,"source_file":source_name(path),"source_sha256":sha,"kind":kind,
                                 "source_pages":page_counts[path],"selected_pages":keep,
                                 "page_basis":"physical_page","status":"pending_selection" if seq in pending and kind == "brochure" else "retained",
                                 "page_reasons":{str(p):reasons.get((path,p),"all_confirmation_and_other_proof_pages_retained") for p in keep}})
                excluded = sorted(set(range(1,page_counts[path]+1))-selected[path])
                if excluded:
                    omitted.append({"device_seq":seq,"source_file":source_name(path),"pages":excluded,
                                    "reason":"未选作单张设备彩页；原文件保留，是否包含必要证明仍须核验"})
    if len(used_config) != len(selections):
        raise ValueError("彩页选择配置存在无法对应本次设备的条目")
    report = {"schema_version":"1.0","status":"pending_selection" if pending else "confirmed", "selections":selections,
              "pending_devices":pending,"conflicts":conflicts,"resolved":resolved,"omitted_brochure_pages":omitted,
              "proof_preservation_confirmed":configured.get("proof_preservation_confirmed") is True,
              "policy":"确认函和其他证明全页保留；彩页默认每设备一张待人工核验；当前逐参数引用页强制保留，不依文本多少认定页面无参数"}
    return {path:sorted(pages) for path,pages in selected.items()}, report


def letter(project: dict, bid_date: str) -> list[str]:
    if project.get('letter_style') == 'official_form':
        from entity_sections import signatory_details
        role,signer=signatory_details(project)
        terms={str(row[0]):str(row[1]).rstrip('。') for row in project.get('commercial_items',[]) if isinstance(row,(list,tuple)) and len(row)==3}
        approved={str(row[0]) for row in project.get('commercial_items',[]) if isinstance(row,(list,tuple)) and len(row)==3 and row[2]=='无偏离'}
        def commitment(name):
            return '完全响应招标文件要求' if project.get('business_content_confirmed') is True and name in approved else '【待确认】'
        return [f"致：{project['addressee']}",
            f"根据贵方{project['project_name']}、{project['project_code']}招标文件，签字代表{signer}（{role}）代表投标人{project['bidder_name']}提交包{project['package_no']}投标文件。据此函，签字代表宣布同意如下：",
            '1.我方将按招标文件的规定履行合同责任和义务，本项目投标报价总价（含税）为人民币：（大写）____________________，（小写）____________元。',
            '2.我方已详细阅读了全部招标文件，包括有关资料文件及补充通知（如有）。我们完全理解并同意放弃对这方面有不明及误解的权利。',
            f"3.交货期：{project['delivery'].rstrip('。')}。",
            f"4.交货地点：{project.get('delivery_location','【待确认】').rstrip('。')}。",
            f"5.质保期：{project['warranty'].rstrip('。')}。",
            f"6.质量标准：{terms.get('质量标准','【待确认】')}。",
            *[f'{number}.{name}：{commitment(name)}。' for number,name in enumerate(('投标有效期','投标保证金','付款方式','履约保证金'),7)],
            '11.如果在规定的投标截止期后，我方在投标有效期内撤回投标，其投标保证金将被贵方没收。',
            '12.我方同意提供按照贵方可能要求的与其投标有关的一切数据或资料，完全理解贵方对评标资料的保密且不解释任何未中标原因。']
    validity = project.get("bid_validity", "按招标文件规定执行")
    return [
        f"致：{project['addressee']}",
        f"我方已仔细研究{project['project_name']}（包{project['package_no']}，项目编号：{project['project_code']}）招标文件的全部内容，包括澄清、修改及有关附件，并据此提交本投标文件。",
        f"一、投标有效期：{validity}。在规定有效期内，本投标文件对我方具有约束力。",
        "二、投标报价以人民币计价，为一次性固定含税报价；各项报价不得超过招标文件公布的相应最高限价。具体报价见分项报价表。",
        "三、如我方中标，将按照招标文件、本投标文件及合同约定组织供货、安装、调试、培训和售后服务，履行质量与交付责任。",
        "四、投标保证金及资格、商务、技术证明材料按招标文件要求提交，相关材料见对应章节。",
        "五、与本投标文件一并提交的证明材料如为复印件，其内容与原件一致，我方承担相应责任。",
        f"六、交货期：{project['delivery']}。",
        f"七、质保期：{project['warranty']}。",
        f"投标人：{project['bidder_name']}",
        f"日期：{bid_date}",
    ]


def warranty(project: dict) -> list[str]:
    configured=project.get('warranty_commitment_paragraphs')
    if configured is not None:
        if not isinstance(configured,list) or not configured or any(not isinstance(p,str) or not p.strip() for p in configured):
            raise ValueError('warranty_commitment_paragraphs须为非空段落列表')
        if project.get('business_content_confirmed') is not True:
            return ['【待确认】质保承诺内容尚未确认']
        return [p.format(warranty=project['warranty']) for p in configured]
    return [f"我方承诺：本项目所供设备及随机软件的质保期为{project['warranty']}。质保服务范围、责任及费用承担按招标文件和合同约定执行；维修响应、现场服务及质保期满后的支持见6.3售后服务方案。"]


def commercial_items(project: dict) -> list[tuple[str, str, str]]:
    configured = project.get("commercial_items")
    if configured is not None:
        rows = []
        for row in configured:
            if not isinstance(row, (list, tuple)) or len(row) != 3:
                raise ValueError("commercial_items 每行必须为[事项,招标要求,投标响应]")
            row = [str(x) for x in row]
            terminal='。' if row[1].rstrip().endswith('。') else ''
            # 交期与质保始终由同一项目字段控制；确认配置换项目后不得保留旧值。
            if "交货期" in row[0] or "交付期" in row[0]:
                row[1] = project['delivery'].rstrip('。')+terminal if terminal else project['delivery']
            if "质保期" in row[0]:
                row[1] = project['warranty'].rstrip('。')+terminal if terminal else project['warranty']
            rows.append(tuple(row))
        return rows
    return [
        ("投标有效期", str(project.get("bid_validity", "按招标文件规定执行")), "无偏离"),
        ("投标报价", "固定人民币含税报价，不得超过最高限价", "报价见分项报价表"),
        ("交货期", project['delivery'], project['delivery']),
        ("质保期", project['warranty'], project['warranty']),
        ("交货地点", str(project.get("delivery_location", "招标人指定地点")), "无偏离"),
    ]


def plan_sections(kind: str, project: dict | None = None) -> list[tuple[str, list[str]]]:
    """计划正文来自项目确认参数，不将旧项目的天数、服务时限传播到新项目。"""
    project = project or project_data()
    rows = (project.get("plans") or {}).get(kind)
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"项目尚未配置 plans.{kind}，请提供确认后的实施、售后或培训参数")
    out = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("title"):
            raise ValueError(f"plans.{kind} 条目须包含title与body")
        body = row.get("body")
        paragraphs = [body] if isinstance(body, str) else body
        if not isinstance(paragraphs, list) or not paragraphs or any(not isinstance(x, str) or not x.strip() for x in paragraphs):
            raise ValueError(f"plans.{kind} 正文须为非空字符串或字符串列表")
        out.append((row['title'], list(paragraphs)))
    return out
