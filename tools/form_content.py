"""Read explicitly selected official form paragraphs, never execute their text."""
import hashlib
from pathlib import Path
import re


def form_paragraphs(project, section):
    spec=project.get('form_template')
    if not spec:return []
    path=Path(spec['path']).expanduser()
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=spec.get('source_sha256'):
        raise ValueError('表单模板缺失或SHA变化，须重新核对项目表单绑定')
    indices=(spec.get('sections') or {}).get(section,[])
    if not isinstance(indices,list) or any(not isinstance(i,int) or isinstance(i,bool) or i<0 for i in indices) or len(set(indices))!=len(indices):
        raise ValueError('表单段落索引非法或重复')
    from docx import Document
    paragraphs=Document(path).paragraphs
    if any(i>=len(paragraphs) for i in indices):raise ValueError('表单段落索引越界')
    return [re.sub(r'\s+','',paragraphs[i].text) for i in indices if paragraphs[i].text.strip()]
