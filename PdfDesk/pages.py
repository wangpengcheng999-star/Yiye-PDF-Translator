"""Bilingual reading layout. The source page is never painted over."""
import fitz
from functools import lru_cache
from pathlib import Path
import re

FONTS=Path.home()/'.cache'/'babeldoc'/'fonts'
INK=(.095,.16,.25)
TEAL=(.0,.405,.36)
FAINT=(.88,.91,.93)
MUTED=(.32,.395,.48)
PAPER=(.962,.972,.982)
@lru_cache(None)
def font(bold):
    path=FONTS/('SourceHanSansCN-Bold.ttf' if bold else 'SourceHanSansCN-Regular.ttf')
    return fitz.Font(fontfile=str(path)) if path.exists() else fitz.Font('china-s')

def put(page,x,y,text,size,color=INK,bold=False):
    tw=fitz.TextWriter(page.rect)
    tw.append((x,y),text,font=font(bold),fontsize=size)
    tw.write_text(page,color=color)

@lru_cache(maxsize=8000)
def width(c,bold):
    return font(bold).text_length(c,fontsize=1)

def wrap(text,w,size,bold=False):
    line=''
    used=0
    for word in re.findall(r'[a-zA-Z0-9][a-zA-Z0-9./%+_-]*|.',text):
        length=sum(width(c,bold) for c in word)*size
        if used+length>w and line:
            if word in '，。、！？；：）】),.': 
                if used+length<w+size*.95:
                    yield line+word
                    line='';used=0
                    continue
            yield line.rstrip()
            line='';used=0
        if length>w:
            for c in word:
                length=width(c,bold)*size
                if used+length>w:
                    yield line;line='';used=0
                line+=c;used+=length
        elif line or word.strip():
            line+=word;used+=length
    if line.strip():yield line.rstrip()

def typeset(items,w,size):
    instructions=[]
    def add(advance,entries):
        instructions.append((advance,entries))
    small=[]
    def commit():
        for i in range(0,len(small),2):
            row=small[i:i+2]
            add(1.64*size,[(j*w/2,txt,.85*size,INK,False) for j,txt in enumerate(row)])
        small.clear()
    for kind,txt in items:
        if kind=='tag' and sum(width(c,False) for c in txt)*size*.85<w*.475:
            small.append(txt)
            continue
        commit()
        if kind=='section':
            add(size*.48,[])
            add(size*1.65,[(0,txt,size*.86,TEAL,True)])
            continue
        h={'title':1.31,'tag':.87,'note':.87}.get(kind,1)*size
        indent=size*1.12 if kind=='body' else 0
        for k,line in enumerate(wrap(txt,w-indent-3,h,kind=='title')):
            cells=[(indent,line,h,MUTED if kind=='note' else INK,kind=='title')]
            if not k and indent:cells.insert(0,(0,'•',h*.96,TEAL,True))
            add(1.53*h,cells)
        add(.48*h if kind!='tag' else .21*h,[])
    commit()
    return instructions

def add_sheet(dest,source,idx,items,number=None,appendix=False):
    p=source[idx]
    ratio=p.rect.width/p.rect.height
    portrait=ratio<1
    w_left=512 if portrait else 646
    w_right=516 if portrait else 480
    W=w_left+w_right+94
    H=max(560,min(890,w_left/ratio+102))
    if portrait:H=max(790,H)
    left=fitz.Rect(28,71,28+w_left,H-30)
    x=left.x1+38
    avail=H-102
    if not items:items=[('note','本页未检测到可翻译的英文，请参阅左侧原页。')]
    for fs in [18,17,16,15,14,13,12,11]:
        instr=typeset(items,w_right,fs)
        if sum(a for a,b in instr)<=avail:break
    group=0
    while instr:
        page=dest.new_page(width=W,height=H)
        page.draw_rect(fitz.Rect(0,0,left.x1+18,H),color=None,fill=PAPER)
        page.draw_rect(fitz.Rect(28,25,32,41),color=None,fill=TEAL)
        put(page,42,38,'原文',12,INK,True)
        put(page,82,38,'/    '+str(number if number is not None else idx+1).zfill(2),11,MUTED)
        name='图中文字' if appendix else '中文译文'
        put(page,x,38,name+('    ·    续 '+str(group+1) if group else ''),13,TEAL,True)
        page.draw_line((x,54),(W-28,54),color=FAINT,width=1)
        s=min(left.width/p.rect.width,left.height/p.rect.height)
        mx=(left.width-p.rect.width*s)/2
        my=(left.height-p.rect.height*s)/2
        frame=fitz.Rect(left.x0+mx,left.y0+my,left.x1-mx,left.y1-my)
        page.draw_rect(frame,fill=(1,1,1),color=FAINT,width=1)
        if p.get_contents():
            try:
                if p.rotation or p.cropbox!=p.mediabox:raise ValueError('nonstandard viewport')
                page.show_pdf_page(frame,source,idx,keep_proportion=True)
            except (ValueError,RuntimeError):
                # Ensure a cropped source cannot leak hidden or off-page contents.
                z=min(4,2200/max(p.rect.width,p.rect.height))
                page.insert_image(frame,pixmap=p.get_pixmap(matrix=fitz.Matrix(z,z),alpha=False))
        y=72
        while instr and y+instr[0][0]<=H-23:
            advance,cells=instr.pop(0)
            for dx,txt,h,col,bold in cells:
                if txt=='•':
                    page.draw_circle((x+h*.31,y+h*.67),h*.107,color=None,fill=col)
                else:put(page,x+dx,y+h,txt,h,col,bold)
            y+=advance
        group+=1

def save(dest,path):
    try:dest.subset_fonts()
    except Exception:pass
    dest.save(path,garbage=4,deflate=True,deflate_fonts=True)
    dest.close()

