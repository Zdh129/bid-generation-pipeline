"""限价表本机转换和金额校验，不把报价空位替换为限价。"""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile


def validate_ceiling_csv(path: Path, expected_total: float | None = None) -> dict:
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    if len(rows) < 3 or len(rows[1]) < 7:
        raise ValueError("限价CSV缺少两行表头或必要的7列")
    header=[''.join(value.split()) for value in rows[1]]
    if not ('数量' in header[4] and '单价' in header[5] and any(x in header[6] for x in ('合价','小计','合计'))):
        raise ValueError("限价CSV列顺序不符：第5/6/7列必须是数量、单价、合价")
    items = []
    seen = set()
    for row in rows[2:]:
        if not row or not row[0].strip().isdigit():
            continue
        if len(row) < 7:
            raise ValueError("限价表数据行列数不足")
        if row[1].strip() in {"合计", "总计"}:
            continue
        seq = int(row[0]); name = row[1].strip()
        if seq in seen or seq < 1 or not name:
            raise ValueError(f"限价表设备编号重复/非法或名称缺失：{seq}")
        seen.add(seq)
        try:
            qty, unit, total = [Decimal(row[i].replace(',', '').strip()) for i in (4, 5, 6)]
        except InvalidOperation as exc:
            raise ValueError(f"设备{seq}限价金额或数量无效") from exc
        if not all(v.is_finite() and v > 0 for v in (qty, unit, total)) or abs(qty * unit - total) > Decimal('0.01'):
            raise ValueError(f"设备{seq}数量×单价与限价合价不一致")
        items.append({'seq':seq,'name':name,'qty':str(qty),'ceiling_unit':str(unit),'ceiling_total':str(total)})
    if not items or seen != set(range(1, len(items) + 1)):
        raise ValueError("限价表设备编号必须从1起连续")
    total = sum((Decimal(x['ceiling_total']) for x in items), Decimal(0))
    if expected_total is not None and abs(total - Decimal(str(expected_total))) > Decimal('0.01'):
        raise ValueError(f"限价表合计{total}与项目配置{expected_total}不一致")
    return {'items':items,'count':len(items),'total':str(total),'csv_sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest()}


def prepare_ceiling(paths: dict, project: dict, destination: Path, soffice: Path) -> dict:
    configured = paths.get('ceiling_csv') or paths.get('ceiling_file')
    if configured:
        source = Path(configured)
    else:
        candidates = [p for p in Path(paths['tender_dir']).iterdir() if p.suffix.lower() in {'.xls','.xlsx','.csv'} and '限价' in p.name]
        if len(candidates) != 1:
            raise ValueError("请通过ceiling_file配置唯一的最高限价表")
        source = candidates[0]
    if not source.is_file():
        raise FileNotFoundError(f"最高限价输入不存在：{source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix='ceiling-', dir=destination.parent) as td:
        temp = Path(td)
        if source.suffix.lower() == '.csv':
            converted = source
        else:
            if not soffice.is_file():
                raise FileNotFoundError("未找到bundled LibreOffice，或可通过ceiling_csv配置已有CSV")
            profile = temp/'profile'
            command = [str(soffice), f'-env:UserInstallation={profile.as_uri()}', '--headless', '--nologo', '--nofirststartwizard', '--convert-to', 'csv:Text - txt - csv (StarCalc):44,34,76,1', '--outdir', str(temp), str(source)]
            result = subprocess.run(command, capture_output=True, text=True, timeout=120)
            converted = temp/(source.stem+'.csv')
            if result.returncode or not converted.is_file():
                raise RuntimeError(f"限价表转换失败：退出{result.returncode}；{result.stderr[-400:]}")
        validation = validate_ceiling_csv(converted, project['package_ceiling'])
        staged = temp/'validated.csv'
        shutil.copy2(converted, staged)
        staged.replace(destination)
    if hashlib.sha256(source.read_bytes()).hexdigest() != source_hash:
        raise RuntimeError("原始限价表哈希发生变化")
    return {**validation,'source':str(source),'source_sha256':source_hash,'output':str(destination)}
