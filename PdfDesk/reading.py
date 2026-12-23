import re
import math
from dataclasses import dataclass
import fitz
from translate import CJK, normalize

BULLET=re.compile(r'^\s*([●•▪◦▶◆◇➢►–■✓·\uf0b7\uf0a7\uf076\-]|\d{1,2}[.)])\s*')
def clean(txt):
    return re.sub(r'\s+',' ',txt.replace('\u00ad','').replace('ﬁ','fi').replace('ﬂ','fl')).strip()

def useful(txt):
    return bool(re.search(r'[A-Za-z]{2}',txt) and not re.match(r'^(?:https?://|www\.|[\w.+-]+@)',txt,re.I))

def area(rect):
    return max(0,rect.width)*max(0,rect.height)

@dataclass
class Row:
    rect: fitz.Rect
    text: str
    size: float
    block: int
    bullet: bool=False

def join(a,b):
    if a.endswith('-') and b and b[0].islower() and re.search('[a-z]{3}-$',a):
        if a.split()[-1].lower() not in ['pre-','post-','non-','sub-','cross-','multi-','high-','low-','near-','sun-']:
            a=a[:-1]
        return a+b
    return a+' '+b

def group_rows(lines,scan=False):
    result=[]
    prev=None
    for r in lines:
        if prev:
            gap=r.rect.y0-prev.rect.y1
            delta=r.rect.x0-prev.rect.x0
            h=max(2,prev.rect.height)
            same=abs(r.size-prev.size)<max(1.8,prev.size*.22)
            cont=(same and not r.bullet and -0.38*h<gap<(.62 if scan else .44)*h
                  and abs(delta)<h*1.9 and (not re.search(r'[.!?:]\s*$',prev.text) or r.text[:1].islower())
                  and (prev.block==r.block or r.text[:1].islower() or prev.text.endswith(('-',',','(')))
                  and (len(prev.text)>22 or (len(prev.text)>10 and r.text[:1].islower()))
                  and len(result[-1])<770)
            if cont:
                result[-1]=join(result[-1],r.text)
                prev=r
                continue
        result.append(r.text)
        prev=r
    return [t for t in result if useful(t)]

def native(page):
    rows=[]
    data=page.get_text('dict',flags=fitz.TEXT_PRESERVE_WHITESPACE)
    for i,b in enumerate(data['blocks']):
        for line in b.get('lines',[]):
            text=clean(''.join(s['text'] for s in line['spans']))
            if not text:continue
            rect=fitz.Rect(line['bbox'])
            if not rect.intersects(page.rect):continue
            if text.count('�')>len(text)*.25:continue
            size=max(s['size'] for s in line['spans'])
            rows.append(Row(rect,text,size,i))
    rows.sort(key=lambda r:(round(r.rect.y0/3), r.rect.x0))
    kept=[]
    for r in rows:
        if any(area(r.rect&p.rect)>.56*min(area(r.rect),area(p.rect)) and
               normalize(p.text)==normalize(r.text) for p in kept[-18:]):continue
        kept.append(r)
    parts=[]
    bullets=[]
    for r in kept:
        m=BULLET.match(r.text)
        if m:
            r.text=r.text[m.end():].strip()
            r.bullet=True
            if not r.text:
                bullets.append(r.rect)
                continue
        if not re.search('[A-Za-z]',r.text) and not (parts and re.search(r'[0-9]',r.text) and len(r.text)>6):
            continue
        if re.match(r'^(?:https?://|www\.|[\w.+-]+@)',r.text,re.I):continue
        if any(abs(u.y0+u.y1-r.rect.y0-r.rect.y1)<r.rect.height and 0<=r.rect.x0-u.x0<r.rect.height*2 for u in bullets[-4:]):r.bullet=True
        if parts:
            last=parts[-1]
            dy=abs(last.rect.y1+last.rect.y0-r.rect.y1-r.rect.y0)/2
            dx=r.rect.x0-last.rect.x1
            if dy<.35*max(last.rect.height,r.rect.height) and -3<dx<max(3,last.size*.85) and not r.bullet:
                last.rect |= r.rect
                last.text=join(last.text,r.text)
                continue
        parts.append(r)
    return group_rows(parts),kept

def images(page):
    out=[]
    for info in page.get_image_info():
        r=fitz.Rect(info['bbox']) & page.rect
        if r.width<24 or r.height<12 or area(r)<area(page.rect)*.002:continue
        if area(r)<area(page.rect)*.022 and (r.y1<page.rect.height*.1 or r.y0>page.rect.height*.91):continue
        if not any(area(r & p)>.96*area(r) for p in out): out.append(r)
    return out

class Reader:
    def __init__(self):
        self.ocr=None
        self.cache={}
    def recognize(self,page,regions,known,full=False):
        import numpy as np
        if not self.ocr:
            from rapidocr_onnxruntime import RapidOCR
            self.ocr=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1,det_limit_type='max',
                              det_limit_side_len=1664,max_side_len=2060, text_score=.53)
        # Prefer separate enlarged illustrations. Render the whole page for scans and vector diagrams.
        if full or len(regions)>8 or sum(area(r) for r in regions)>.76*area(page.rect):
            regions=[page.rect]
        rows=[]
        import hashlib
        for j,r in enumerate(regions):
            scale=min(4.0,1970/max(r.width,r.height))
            pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=r,alpha=False,colorspace=fitz.csRGB,annots=False)
            img=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)[:,:,::-1].copy()
            if not full:
                for ln in known:
                    a=ln.rect&r
                    if a.is_empty:continue
                    y=max(0,int(a.y0*scale)-pix.y);x=max(0,int(a.x0*scale)-pix.x)
                    img[y:math.ceil(a.y1*scale)-pix.y,x:math.ceil(a.x1*scale)-pix.x]=255
            key=(img.shape,hashlib.blake2s(img,digest_size=12).digest())
            if key not in self.cache:
                out,_=self.ocr(img)
                self.cache[key]=out or []
            for box,txt,score in self.cache[key]:
                if score<.89 and len(txt)<18 and re.search('[A-Za-z]',txt):
                    xx,yy=zip(*box)
                    crop=img[max(0,int(min(yy))):math.ceil(max(yy)),max(0,int(min(xx))):math.ceil(max(xx))]
                    if min(crop.shape[:2])>5:
                        alt,_=self.ocr(crop,use_det=False,use_cls=False)
                        if alt and alt[0][1]>score+.035:txt,score=alt[0]
                txt=clean(BULLET.sub('',txt)).strip('|~ ')
                if not useful(txt) or float(score)<(.71 if len(txt)<5 else .58):continue
                if CJK.search(txt) and len(re.findall('[a-zA-Z]',txt))<5:continue
                if re.fullmatch(r'(?i)[A-Z]{1,3}\d{2,}',txt):continue
                xs,ys=zip(*box)
                b=fitz.Rect((min(xs)+pix.x)/scale,(min(ys)+pix.y)/scale,(max(xs)+pix.x)/scale,(max(ys)+pix.y)/scale)
                if not full and any(area(b&l.rect)>.35*area(b) for l in known):continue
                if any(normalize(txt)==normalize(l.text) and area(b&l.rect)>.4*area(b) for l in rows):continue
                rows.append(Row(b,txt,b.height,j))
        rows.sort(key=lambda l:(round(l.rect.y0/4),l.rect.x0))
        if not rows:return []
        # Reassemble wrapped short diagram labels in the same column.
        if not full:
            for i,line in enumerate(rows):
                if not line.text:continue
                for l in rows[i+1:i+14]:
                    if not l.text:continue
                    gap=l.rect.y0-line.rect.y1
                    if gap>line.size*.78:break
                    if (-line.size*.18<gap and abs(l.rect.x0-line.rect.x0)<line.size*1.25 and
                        l.text.lower() in ('intensity','name','resolution','frequency','level','value','values','band','bands','image','processing','data','length','method','error')):
                        line.text+=' '+l.text
                        l.text=''
        rows=[r for r in rows if r.text]
        vals=group_rows(rows,scan=True)
        return list(dict.fromkeys(vals)) if not full else vals

def pick_mode(doc,choice):
    if choice!='auto':return choice
    ids=sorted({round(n*(len(doc)-1)/min(10,max(1,len(doc)-1))) for n in range(min(11,len(doc)))})
    wide=scan=0
    for i in ids:
        p=doc[i]
        wide+=p.rect.width>p.rect.height*1.08
        scan+=len(re.findall(r'[a-zA-Z]',p.get_text()))<70 and bool(p.get_image_info())
    return 'slides' if max(wide,scan)>=len(ids)*.5 else 'paper'

