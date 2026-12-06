"""Read explicit entity labels from verified pages; never infer from V8.

Unknown/conflicting fields stay missing. This is a local text consumer, not OCR.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import re

LABELS = {
    "单位名称": "bidder_name", "地址": "registered_address", "姓名": "legal_representative.name",
    "性别": "legal_representative.gender", "职务": "legal_representative.position",
    "身份证号码": "legal_representative.id_number",
}
MARKER = re.compile(r"^[ \t]*(" + "|".join(map(re.escape, LABELS)) + r")\s*[:：]\s*", re.M)
PERFORMANCE_ROW = re.compile(
    r"(?m)^\s*(?P<seq>\d+)\s*\n(?P<type>[^\n]+)\n"
    r"(?P<client>(?:[^\n]+\n){1,3}?)(?P<date>\d{4}\s*年\s*\d{1,2}\s*月)\s*\n"
    r"(?P<contract>\d[\d,]*\.\d{2})\s*\n(?P<invoice>\d[\d,]*\.\d{2})\s*\n"
    r"(?P<issue>\d{4}-\d{1,2}-\d{1,2})\s*$")


def compact(value):
    return re.sub(r"\s+", "", value)


def extract_profile(inventory: list[dict], bidder_name: str, package_root: Path) -> dict:
    candidates = {}
    performance_sets = []
    for rec in inventory:
        if rec.get("role") != "bidder_attachment":
            continue
        for page in rec.get("pages", []):
            if (page.get("needs_review") is not False or
                    page.get("verification_status") not in {"auto_passed", "human_verified"}):
                continue
            text = page.get("text", "")
            def add_candidate(field,value,quote):
                source={'file':rec['source_file'],'source_path':rec['path'],
                    'source_sha256':rec['source_sha256'],'page':page['page'],
                    'how':page.get('source'),'labelled_text':quote}
                choice=candidates.setdefault(field,{}).setdefault(compact(value),{'value':value,'sources':[]})
                if source not in choice['sources']:choice['sources'].append(source)
            if re.search(r'(?m)^\s*营业执照\s*$',text):
                owners=re.findall(r'(?m)^[ \t]*名称\s*[:：]\s*([^\n]+)',text)
                if owners and {compact(owner) for owner in owners}=={compact(bidder_name)}:
                    for label,field in [('类型','organization_type'),('注册资本','registered_capital'),
                                        ('经营范围','business_scope'),('统一社会信用代码','business_license_number')]:
                        for match in re.finditer(r'(?m)^[ \t]*'+label+r'\s*[:：]\s*([^\n]+)',text):
                            value=match[1].strip()
                            if field=='business_license_number' and not re.fullmatch(r'[0-9A-Z]{18}',compact(value)):continue
                            add_candidate(field,value,match[0])
                    for match in re.finditer(r'(?m)^[ \t]*成立日期\s*[:：]\s*(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日',text):
                        try:year,month,day=(int(match[i]) for i in (1,2,3));date(year,month,day)
                        except ValueError:continue
                        add_candidate('established_date',f'{year}年{month}月{day}日',match[0])
            # Bind the legal identifier to the certificate's explicit subject,
            # rather than borrowing a code from any party on the same page.
            for certificate in re.finditer(r'兹证明\s*\n\s*([^\n]+)\n\s*统一社会信用代码\s*[:：]\s*([0-9A-Z]{18})(?![0-9A-Z])',text):
                if compact(certificate[1])==compact(bidder_name):
                    add_candidate('business_license_number',certificate[2],certificate[0])
            # Only a payer-owned account is eligible. A receipt's treasury,
            # payee account and numeric bank routing code are separate fields.
            payer_matches=list(re.finditer(r'(?m)^[ \t]*付款人全称\s*[:：]\s*([^\n]+)',text))
            for i,payer in enumerate(payer_matches):
                if compact(payer[1])!=compact(bidder_name):continue
                end=payer_matches[i+1].start() if i+1<len(payer_matches) else len(text)
                tail=text[payer.end():end]
                for account in re.finditer(r'(?m)^[ \t]*付款人账号\s*[:：][ \t]*([0-9]{8,30})(?![0-9])',tail):
                    add_candidate('bank_account',account[1],text[payer.start():payer.end()+account.end()])
            if all(label in compact(text) for label in ("业绩一览表", "合同金额", "发票金额", "开票时间")):
                owner = re.search(r"(?:单位名称|投标人名称|供货方|销售方)\s*[:：]\s*([^\n]+)", text)
                if owner and compact(owner.group(1)) != compact(bidder_name):
                    continue
                rows = list(PERFORMANCE_ROW.finditer(text))
                expected = re.search(r"(\d+)\s*份类似业绩一览表", text)
                # Only consume a complete, explicitly numbered summary. Do not
                # turn project type into a project name or totals into invoices.
                if (rows and expected and len(rows) == int(expected.group(1))
                        and [int(r['seq']) for r in rows] == list(range(1, len(rows)+1))):
                    records = []
                    for row in rows:
                        source = {"file": rec["source_file"], "source_path": rec["path"],
                                  "source_sha256": rec["source_sha256"], "page": page["page"],
                                  "how": page.get("source"), "labelled_text": row.group(0).strip()}
                        def field(value):
                            return {"value": value, "sources": [source],
                                    "verification_status": "auto_passed", "needs_review": False}
                        records.append({"client_name": field(compact(row['client'])),
                            "contract_date": field(compact(row['date'])),
                            "contract_amount": field(row['contract'].replace(',', '')),
                            "invoice_total": field(row['invoice'].replace(',', '')),
                            "sources": [source]})
                    performance_sets.append(records)
            if "法定代表人身份证明" not in compact(text):
                continue
            matches = list(MARKER.finditer(text))
            values = {}
            for i, match in enumerate(matches):
                tail = text[match.end():matches[i+1].start() if i+1 < len(matches) else len(text)]
                tail = re.split(r"(?:^|\n)\s*(?:系\s*(?:\n|$)|特此证明|投标人名称|日期|附[：:])", tail, maxsplit=1)[0]
                value = re.sub(r"\s*\n\s*", "", tail).strip()
                if value:
                    values[LABELS[match.group(1)]] = (value, match.group(0) + value)
            if compact(values.get("bidder_name", ("",))[0]) != compact(bidder_name):
                continue
            for field, (value, quote) in values.items():
                if field == "bidder_name":
                    continue
                if field == "legal_representative.id_number" and not re.fullmatch(r"\d{17}[0-9Xx]|\d{15}", compact(value)):
                    continue
                if field == "legal_representative.gender" and value not in {"男", "女"}:
                    continue
                source = {"file": rec["source_file"], "source_path": rec["path"],
                          "source_sha256": rec["source_sha256"], "page": page["page"],
                          "how": page.get("source"), "labelled_text": quote}
                candidates.setdefault(field, {}).setdefault(compact(value), {"value": value, "sources": []})["sources"].append(source)
    profile, conflicts = {}, []
    for field, choices in candidates.items():
        if len(choices) != 1:
            conflicts.append({"field": field, "candidates": list(choices.values())})
            continue
        value = next(iter(choices.values()))
        value.update(verification_status="auto_passed", needs_review=False)
        current = profile
        keys = field.split(".")
        for key in keys[:-1]:
            current = current.setdefault(key, {})
        current[keys[-1]] = value
    performances = performance_sets[0] if len(performance_sets) == 1 else []
    if len(performance_sets) > 1:
        conflicts.append({"field": "performances", "reason": "多个业绩总览表，需确认采用范围"})
    return {"schema_version": 1, "bidder_name": bidder_name, "package_root": str(package_root),
            "entity_profile": profile, "performances": performances,
            "conflicts": conflicts, "reference_answer_used": False}


def merge_profile(project: dict, profile_path: Path, package_root: Path) -> dict:
    """Revalidate source hashes before adding prepared fields; explicit inputs win."""
    if not profile_path.is_file():
        return project
    data = json.loads(profile_path.read_text(encoding="utf-8"))
    if compact(data.get("bidder_name", "")) != compact(project.get("bidder_name", "")):
        raise ValueError("已准备的主体字段不属于当前投标人，请重新prepare")
    if Path(data.get("package_root", "")).resolve() != package_root.resolve():
        raise ValueError("已准备的主体字段不属于当前资料包，请重新prepare")
    profile = data.get("entity_profile", {})
    def validate(node):
        if not isinstance(node, dict):
            raise ValueError("主体来源字段必须是对象")
        if "value" in node:
            if not node.get("sources"):
                raise ValueError("主体来源字段缺少证据")
            for source in node["sources"]:
                path = (package_root / source["file"]).resolve()
                if (not path.is_relative_to(package_root.resolve()) or not path.is_file() or
                    hashlib.sha256(path.read_bytes()).hexdigest() != source.get("source_sha256")):
                    raise ValueError("主体来源已变化或无效，请重新prepare")
            return
        for value in node.values():
            validate(value)
    validate(profile)
    for record in data.get('performances', []):
        for key, value in record.items():
            if key != 'sources':
                validate(value)
    def merge(base, explicit):
        if not isinstance(base, dict) or not isinstance(explicit, dict) or "value" in base:
            return deepcopy(explicit)
        out = deepcopy(base)
        for key, value in explicit.items():
            out[key] = merge(out[key], value) if key in out else deepcopy(value)
        return out
    result = deepcopy(project)
    result["entity_profile"] = merge(profile, project.get("entity_profile") or {})
    if 'performances' not in project and data.get('performances'):
        result['performances'] = deepcopy(data['performances'])
    return result
