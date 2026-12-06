"""Reusable blank entity/identity/performance structure, filled by explicit inputs.

Only form labels and merge geometry were distilled from the reference document.
This module never opens a reference answer or a source document at runtime.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Callable

PENDING = "【待确认】"

# Data-field names are stable so a future recognition result can fill the same
# structure after review. No values from the historical reference are embedded.
BASIC_FIELDS = (
    "registered_address", "postal_code", "contact_name", "contact_phone", "fax", "website",
    "organization_type", "legal_representative.name", "legal_representative.technical_title",
    "legal_representative.phone", "technical_lead.name", "technical_lead.technical_title",
    "technical_lead.phone", "established_date", "employee_count", "qualification_level",
    "business_license_number", "registered_capital", "bank_name", "bank_account",
    "staff_counts.project_managers", "staff_counts.senior_titles", "staff_counts.intermediate_titles",
    "staff_counts.junior_titles", "staff_counts.technicians", "business_scope", "remarks",
)
IDENTITY_FIELDS = ("registered_address", "legal_representative.name", "legal_representative.gender",
                   "legal_representative.position", "legal_representative.id_number")
PERFORMANCE_FIELDS = ("project_name", "invoice_number", "invoice_amount", "invoice_total",
                      "contract_amount", "contract_date", "client_name")
PERFORMANCE_HEADERS = ("序号", "项目名称", "发票号", "发票金额（元）", "发票汇总金额（元）",
                       "合同金额（元）", "合同签订时间", "用户单位")
OPTIONAL_BLANK_FIELDS = {
    "postal_code", "fax", "website", "legal_representative.technical_title", "legal_representative.phone",
    "technical_lead.name", "technical_lead.technical_title", "technical_lead.phone", "employee_count",
    "staff_counts.project_managers", "staff_counts.senior_titles", "staff_counts.intermediate_titles",
    "staff_counts.junior_titles", "staff_counts.technicians", "remarks",
}


def _profile(project: dict) -> dict:
    value = project.get("entity_profile") or {}
    if not isinstance(value, dict):
        raise ValueError("project.entity_profile必须是对象")
    # This is the explicitly configured project representation mode, rather
    # than a fact inferred from the mere presence of a legal-ID attachment.
    # Preserve every explicit remarks value, including pending/rejected input.
    if "remarks" not in value and value.get("representative_mode") == "legal":
        return {**value, "remarks": "法定代表人本人参加投标。"}
    return value


def _lookup(record: dict, dotted: str):
    value = record
    for key in dotted.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _value(value, *, allow_confirmed_blank: bool = False) -> str:
    if isinstance(value, dict):
        # Structured recognition fields must have passed their own review.
        if (value.get("needs_review") is True
                or value.get("verification_status") in {"unverified", "needs_review", "rejected"}
                or isinstance(value.get("confidence"), (int, float)) and value["confidence"] < 0.8):
            return PENDING
        if allow_confirmed_blank and value.get("verification_status") == "human_verified":
            if value.get("approved_not_applicable") is True:
                return "不适用"
            if value.get("confirmed_blank") is True and value.get("value") == "":
                return ""
        value = value.get("value")
    if value is None or isinstance(value, (dict, list, tuple, bool)):
        return PENDING
    text = str(value).strip()
    return text if text and text not in {"【待填】", "未提供", PENDING} else PENDING


def _field(record: dict, name: str) -> str:
    return _value(_lookup(record, name), allow_confirmed_blank=name in OPTIONAL_BLANK_FIELDS)


def _date_text(project: dict, bid_date=None) -> str:
    value = bid_date if bid_date is not None else project.get("bid_date")
    if isinstance(value, dict):
        value = value.get("cn") or value.get("iso")
    if not value:
        return PENDING
    text = str(value).strip()
    try:
        parsed = date.fromisoformat(text)
        return f"{parsed.year}年{parsed.month}月{parsed.day}日"
    except ValueError:
        matched = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
        if matched:
            try:
                date(*map(int, matched.groups()))
                return text
            except ValueError:
                pass
        return PENDING


def _signature_name(project: dict) -> tuple[str, str]:
    entity = _profile(project)
    mode = entity.get("representative_mode")
    if mode == "authorized":
        return "委托代理人", _field(entity, "authorized_representative.name")
    if mode == "legal":
        return "法定代表人", _field(entity, "legal_representative.name")
    configured = _field(entity, "signatory_name")
    if configured != PENDING:
        return "法定代表人或委托代理人", configured
    # A known legal representative may sign, without asserting who attends.
    return "法定代表人或委托代理人", _field(entity, "legal_representative.name")


def signatory_details(project: dict) -> tuple[str,str]:
    """Use the same reviewed person and chosen role in every form."""
    return _signature_name(project)


def signature_paragraphs(project: dict, bid_date=None, *, bidder_label='投标人名称') -> list[str]:
    """Append to the letter, qualification/star and warranty commitments."""
    label, signer = _signature_name(project)
    blank = str(project.get('signature_placeholder') or '')
    if bidder_label not in {'投标人名称','投标人'}:raise ValueError('签章投标人标签不合法')
    return [f"{bidder_label}：{_value(project.get('bidder_name'))}（盖单位公章）",
            f"{label}：{signer}（签字或盖章）{blank}", f"日期：{_date_text(project, bid_date)}"]


def identity_paragraphs(project: dict, bid_date=None) -> list[str]:
    """Return body only; the caller owns chapter 4 and the proof title."""
    entity = _profile(project)
    bidder = _value(project.get("bidder_name"))
    from form_content import form_paragraphs
    notes=form_paragraphs(project,'identity_notes') or ['后附法定代表人身份证（正、反面）复印件（复印件应加盖投标人单位公章）。']
    return [f"单位名称：{bidder}", f"地址：{_field(entity, 'registered_address')}",
            f"姓名：{_field(entity, 'legal_representative.name')}　性别：{_field(entity, 'legal_representative.gender')}　职务：{_field(entity, 'legal_representative.position')}",
            f"身份证号码：{_field(entity, 'legal_representative.id_number')}",
            f"系{bidder}的法定代表人。", "特此证明。", *signature_paragraphs(project, bid_date),
            *notes]


def _status(section: str, record: dict, fields: tuple[str, ...], prefix: str = "entity_profile") -> dict:
    missing = [f"{prefix}.{field}" for field in fields if _field(record, field) == PENDING]
    sources = record.get("sources", [])
    return {"section": section, "status": "pending_review" if missing else "configured",
            "missing_fields": missing, "configured_fields": len(fields) - len(missing),
            "total_fields": len(fields), "sources": sources if isinstance(sources, list) else [],
            "reference_answer_used": False}


def _center_table(table) -> None:
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    seen = set()
    for row in table.rows:
        for cell in row.cells:
            if cell._tc in seen:
                continue
            seen.add(cell._tc)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for paragraph in cell.paragraphs:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _merge_row(table, row: int, start: int, end: int) -> None:
    if end > start:
        _clean_merged_cell(table.cell(row, start).merge(table.cell(row, end)))


def _clean_merged_cell(cell) -> None:
    """Drop empty paragraphs created when merging the generated blank cells.

    Keep real text, inline drawings, fields and intentional line/tab breaks.
    A wholly blank merged cell retains one paragraph as required by Word.
    """
    from docx.oxml.ns import qn
    content_tags = {qn("w:" + name) for name in (
        "drawing", "pict", "object", "fldChar", "instrText", "br", "cr", "tab")}
    paragraphs = list(cell.paragraphs)
    removable = [paragraph for paragraph in paragraphs if not paragraph.text.strip()
                 and not any(element.tag in content_tags for element in paragraph._p.iter())]
    # A non-empty run may contain non-text content; do not replace or rewrite it.
    keep_one = len(removable) == len(paragraphs)
    for paragraph in removable[1:] if keep_one else removable:
        element = paragraph._p
        element.getparent().remove(element)


def add_basic_sections(doc, project: dict, add_table: Callable, add_body: Callable) -> dict:
    """Add the 13-row basic form and its separate scope/remarks form."""
    entity = _profile(project)
    value = lambda name: _field(entity, name)
    headers = ["投标人名称", _value(project.get("bidder_name")), "", "", "", "", "", ""]
    rows = [
        ["注册地址", value("registered_address"), "", "", "邮政编码", value("postal_code"), "", ""],
        ["联系人", value("contact_name"), "", "电话", "", value("contact_phone"), "", ""],
        ["传真", value("fax"), "", "网址", "", value("website"), "", ""],
        ["组织结构", value("organization_type"), "", "", "", "", "", ""],
        ["法定代表人", value("legal_representative.name"), "技术职称", value("legal_representative.technical_title"), "", "电话", "", value("legal_representative.phone")],
        ["技术负责人", value("technical_lead.name"), "技术职称", value("technical_lead.technical_title"), "", "电话", "", value("technical_lead.phone")],
        ["成立时间", value("established_date"), "员工总人数：" + value("employee_count"), "", "", "", "", ""],
        ["企业资质等级", value("qualification_level"), "其中", "项目经理", "", "", value("staff_counts.project_managers"), ""],
        ["营业执照号", value("business_license_number"), "", "高级职称人员", "", "", value("staff_counts.senior_titles"), ""],
        ["注册资金", value("registered_capital"), "", "中级职称人员", "", "", value("staff_counts.intermediate_titles"), ""],
        ["开户银行", value("bank_name"), "", "初级职称人员", "", "", value("staff_counts.junior_titles"), ""],
        ["账号", value("bank_account"), "", "技工", "", "", value("staff_counts.technicians"), ""],
    ]
    table = add_table(doc, headers, rows)
    for row, start, end in [(0, 1, 7), (1, 1, 3), (1, 5, 7),
                            (2, 1, 2), (2, 3, 4), (2, 5, 7), (3, 1, 2), (3, 3, 4), (3, 5, 7),
                            (4, 1, 7), (5, 3, 4), (5, 5, 6), (6, 3, 4), (6, 5, 6), (7, 2, 7)]:
        _merge_row(table, row, start, end)
    for row in range(8, 13):
        _merge_row(table, row, 3, 5)
        _merge_row(table, row, 6, 7)
    _clean_merged_cell(table.cell(8, 2).merge(table.cell(12, 2)))
    _center_table(table)
    scope = add_table(doc, ["经营范围", value("business_scope")], [["备注", value("remarks")]])
    _center_table(scope)
    status = _status("3.1", entity, BASIC_FIELDS)
    status["tables"] = [{"rows": 13, "columns": 8}, {"rows": 2, "columns": 2}]
    if status["missing_fields"]:
        add_body(doc, "表中待确认项应根据本项目投标人证照及确认资料补齐。")
    return status


def _money(value) -> str:
    text = _value(value)
    if text == PENDING:
        return text
    try:
        number = Decimal(text.replace(",", ""))
        return f"{number:,.2f}" if number.is_finite() else PENDING
    except InvalidOperation:
        return PENDING


def _performances(project: dict) -> list[dict]:
    rows = project.get("performances") or []
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("project.performances必须是对象数组")
    return rows


def _performance_values(record: dict) -> tuple[list[str], list[str]]:
    values = {name: _field(record, name) for name in PERFORMANCE_FIELDS}
    name = record.get("project_name")
    if (isinstance(name, dict)
            and name.get("name_kind") == "source_contract_title_with_equipment_summary"
            and values["project_name"] != PENDING):
        original_title = _value(name.get("original_contract_title"))
        if original_title == PENDING:
            values["project_name"] = PENDING
        else:
            from performance_descriptions import compose_contract_equipment_summary
            composed = compose_contract_equipment_summary(original_title, name.get("source_descriptor"))
            if composed != values["project_name"]:
                raise ValueError("业绩设备摘要与保留的原合同标题及来源字段不一致")
    for field in ("invoice_amount", "invoice_total", "contract_amount"):
        values[field] = _money(record.get(field))
    invoices = record.get("invoices")
    if isinstance(invoices, list) and invoices:
        if any(not isinstance(invoice, dict) for invoice in invoices):
            raise ValueError("performances.invoices必须是对象数组")
        values["invoice_number"] = "\n".join(_value(invoice.get("number")) for invoice in invoices)
        amounts = [_money(invoice.get("amount")) for invoice in invoices]
        values["invoice_amount"] = "\n".join(amounts)
        if PENDING not in amounts:
            computed = sum(Decimal(amount.replace(",", "")) for amount in amounts)
            configured_total = _money(record.get("invoice_total"))
            values["invoice_total"] = (PENDING if configured_total != PENDING
                and Decimal(configured_total.replace(",", "")) != computed else f"{computed:,.2f}")
    missing = [field for field, value in values.items() if PENDING in value]
    return [values[field] for field in PERFORMANCE_FIELDS], missing


def finish_performance_table_typography(table) -> None:
    """Keep the wide financial form readable without orphaning its notes.

    Called again after the document's general table polish, which otherwise
    overwrites every table's font size. Only the complete performance header
    identifies this form; other tables retain their own typography.
    """
    if tuple(cell.text for cell in table.rows[0].cells) != PERFORMANCE_HEADERS:
        return
    from docx.shared import Pt
    from docx.enum.text import WD_LINE_SPACING
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                paragraph.paragraph_format.line_spacing = Pt(16)
                for run in paragraph.runs:
                    run.font.size = Pt(12)


def add_performance_section(doc, project: dict, add_table: Callable, add_body: Callable) -> dict:
    """Add the eight-column performance form; do not invent past contracts."""
    performances = _performances(project)
    display_rows, missing, sources = [], [], []
    for number, record in enumerate(performances, 1):
        values, row_missing = _performance_values(record)
        display_rows.append([str(number), *values])
        missing.extend(f"performances[{number - 1}].{field}" for field in row_missing)
        if isinstance(record.get("sources"), list):
            sources.extend(record["sources"])
    if not performances:
        display_rows = [[str(number), *([PENDING] * 7)] for number in range(1, 6)]
        missing.append("performances")
    table = add_table(doc, list(PERFORMANCE_HEADERS), display_rows)
    # Descriptions need more room than sequence numbers and monetary columns.
    # Fit the current section instead of letting Word distribute eight equal
    # columns and strand the correspondence note on an otherwise empty page.
    from docx.shared import Emu
    from docx.oxml.ns import qn
    section = doc.sections[-1]
    available = int(section.page_width - section.left_margin - section.right_margin)
    weights = (0.03, 0.28, 0.12, 0.105, 0.105, 0.105, 0.10, 0.155)
    widths = [int(available * weight) for weight in weights]
    widths[-1] += available - sum(widths)
    table.autofit = False
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = Emu(width)
    for column, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        column.set(qn("w:w"), str(round(width / 635)))
    _center_table(table)
    finish_performance_table_typography(table)
    add_body(doc, "本表后附“第四章评标标准及办法”规定的合同及发票材料。")
    add_body(doc, "合同与发票应对应到同一业绩。")
    return {"section": "5.1", "status": "pending_review" if missing else "configured",
            "missing_fields": missing, "configured_performances": len(performances),
            "display_rows": len(display_rows), "columns": 8, "sources": sources,
            "reference_answer_used": False}


def entity_content_status(project: dict, bid_date=None) -> dict:
    """Value-free metadata describing missing form, identity and signature inputs."""
    entity = _profile(project)
    basic = _status("3.1", entity, BASIC_FIELDS)
    identity = _status("4", entity, IDENTITY_FIELDS)
    _, sign_name = _signature_name(project)
    signatures = {"status": "configured", "missing_fields": []}
    if _value(project.get("bidder_name")) == PENDING:
        signatures["missing_fields"].append("bidder_name")
    if sign_name == PENDING:
        signatures["missing_fields"].append("entity_profile.signatory_name")
    if _date_text(project, bid_date) == PENDING:
        signatures["missing_fields"].append("bid_date")
    if signatures["missing_fields"]:
        signatures["status"] = "pending_review"
    performances = _performances(project)
    performance_missing = [f"performances[{i}].{field}" for i, rec in enumerate(performances)
                           for field in _performance_values(rec)[1]]
    if not performances:
        performance_missing.append("performances")
    performance = {"section": "5.1", "status": "pending_review" if performance_missing else "configured",
                   "missing_fields": performance_missing, "configured_performances": len(performances)}
    sections = [basic, identity, performance, signatures]
    missing = list(dict.fromkeys(field for section in sections for field in section["missing_fields"]))
    ready = not missing
    return {"status": "configured" if ready else "pending_review", "ready": ready,
            "ready_for_generation": ready, "missing_count": len(missing),
            "basic": basic, "identity": identity, "performances": performance, "signatures": signatures,
            "missing_fields": missing,
            "reference_answer_used": False}
