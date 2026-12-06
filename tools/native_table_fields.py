"""Read explicit product fields from native confirmation-table cells.

Table detection supplies geometry only. Text comes from the original cell clip,
not the detector's reconstructed strings, which can reorder model punctuation.
No OCR or inferred product/manufacturer association is performed here.
"""
import re
import unicodedata


def _header(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', value or '')).rstrip(':')


HEADERS={
    'goods':{'货物名称','设备名称','产品名称'},
    'brand':{'品牌','设备品牌','产品品牌','品牌(或生产厂家)','生产厂家','制造商'},
    'model':{'型号','设备型号','产品型号','规格型号','投标型号'},
}


def explicit_product_fields(page, *, kind):
    if kind!='confirm':return []
    records=[]
    for table_index,table in enumerate(page.find_tables().tables):
        rows=table.rows
        headers=[]
        for row_index,row in enumerate(rows[:4]):
            labels=[_header(page.get_textbox(c)) if c else '' for c in row.cells]
            columns={field:[i for i,label in enumerate(labels) if label in accepted]
                     for field,accepted in HEADERS.items()}
            if all(len(indices)==1 for indices in columns.values()):
                headers.append((row_index,{field:indices[0] for field,indices in columns.items()}))
        if len(headers)!=1:continue
        header_index,columns=headers[0];products=[];ambiguous=False
        for row_index,row in enumerate(rows[header_index+1:],header_index+1):
            if max(columns.values())>=len(row.cells):ambiguous=True;break
            cells={field:row.cells[col] for field,col in columns.items()}
            values={field:page.get_textbox(box).strip() if box else '' for field,box in cells.items()}
            if not any(values.values()):continue  # Vertically merged continuation.
            if not all(values.values()):ambiguous=True;break
            products.append({'values':values,'cells':cells,'row_index':row_index})
        # A family/catalogue or several independently selected products cannot
        # be reduced to a single bid model by guessing the intended row.
        keys={tuple(_header(p['values'][field]) for field in ('goods','brand','model')) for p in products}
        if ambiguous or len(keys)!=1:continue
        product=products[0];values=product['values']
        if any('待确认' in value or '待填' in value for value in values.values()):continue
        fields={}
        for field in ('brand','model'):
            header_box=rows[header_index].cells[columns[field]]
            fields[field]={'value':values[field],
                'header_text':page.get_textbox(header_box).strip(),
                'header_bbox':list(header_box),'value_bbox':list(product['cells'][field])}
        records.append({'table_index':table_index,'header_row':header_index,
            'product_row':product['row_index'],'goods':values['goods'],'fields':fields,
            'basis':'native_pdf_cell_clip_under_unique_explicit_header'})
    return records
