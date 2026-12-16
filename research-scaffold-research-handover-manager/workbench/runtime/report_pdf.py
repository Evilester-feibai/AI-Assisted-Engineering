"""Portable A4 report using PyMuPDF's built-in CJK font."""
import fitz
import unicodedata

def render(markdown):
    doc=fitz.open()
    ink,accent=(.08,.20,.21),(.02,.40,.36)
    def new_page():
        p=doc.new_page(width=595,height=842)
        p.draw_line((42,53),(553,53),color=accent,width=1)
        p.insert_text((42,42),'科研支架   /   研究审阅记录',fontname='china-s',fontsize=10,color=accent)
        p.insert_text((510,812),str(len(doc)),fontsize=10,color=accent)
        return p
    page=new_page()
    y=80
    for block in markdown.splitlines():
        if not block.strip(): continue
        heading=block.startswith('#')
        size=(16 if block.startswith('# ') else 13) if heading else 10.5
        if heading:
            if y>738: page,y=new_page(),80
            y+=8
        buf=''
        for ch in block.lstrip('# ').replace('\t','    ')+'\n':
            if ch=='\n' or (len(buf)+1)*size>505:
                if y>782: page,y=new_page(),80
                page.insert_text((42,y),buf,fontname='china-s',fontsize=size,color=accent if heading else ink)
                y+=size*1.6
                buf=''
            if not unicodedata.category(ch).startswith('C'):
                buf+=ch
        y+=4
    data=doc.tobytes(garbage=3,deflate=True)
    doc.close()
    return data
