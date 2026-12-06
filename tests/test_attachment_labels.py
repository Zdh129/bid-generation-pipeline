from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from bid_r5_fixes import classify_equip_file


def test_parameter_document_is_not_automatically_a_confirmation_letter():
    assert classify_equip_file(Path('/data/包2-35#分光光度计/M-2500 参数.docx'))[0]=='other'
    assert classify_equip_file(Path('/data/包2-35#分光光度计/M-2500 参数确认函.pdf'))[0]=='confirm'
    assert classify_equip_file(Path('/data/包2-22#多参数仪/多参数仪-彩页.pdf'))[0]=='brochure'
