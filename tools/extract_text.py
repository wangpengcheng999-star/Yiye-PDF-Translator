from pathlib import Path
from io import BytesIO
import struct
import sys, hashlib
src, target = (Path(x) for x in sys.argv[1:])
with src.open('rb') as fp: raw=fp.read(24<<20)
f=BytesIO(raw)
def read(t):
    s=struct.Struct('<'+t)
    return s.unpack(f.read(s.size))[0]
def string():
    return f.read(read('Q'))
def val(k):
    if k==8:return string()
    if k==9:
        typ=read('I')
        num=read('Q')
        return [val(typ) for i in range(num)]
    return read('BbHhIif?xxQqd'[k])
assert f.read(8)==b'GGUF\x03\0\0\0'
n=read('Q')
meta={}
values={}
for i in range(read('Q')):
    start=f.tell()
    key=string().decode()
    values[key]=val(read('I'))
    meta[key]=raw[start:f.tell()]
ts=[]
for i in range(n):
    start=f.tell()
    name=string().decode()
    shape=[read('Q') for j in range(read('I'))]
    typ=read('I')
    off=read('Q')
    ts.append((name,shape,typ,off,raw[start:f.tell()-8]))
data_start=(f.tell()+31)//32*32

def gs(s):
    b=s.encode('utf8')
    return struct.pack('<Q',len(b))+b
def put(key,k,v):
    meta[key]=gs(key)+struct.pack('<I',k)+(gs(v) if k==8 else struct.pack('<'+'BbHhIif?xxQqd'[k],v))
ts2=[]
pos=0
for i,(name,shape,typ,off,rec) in enumerate(ts):
    if name.startswith(('mm.','v.')): continue
    length=ts[i+1][3]-off
    assert length%32==0
    ts2.append((rec+struct.pack('<Q',pos),off,length))
    pos+=length
assert len(ts2)==444
for key in list(meta):
    if key.startswith(('gemma3.vision.','gemma3.mm.')) or key in ['tokenizer.ggml.merges','general.parameter_count']:del meta[key]
put('general.name',8,'TranslateGemma 4B IT')
put('gemma3.attention.layer_norm_rms_epsilon',6,1e-6)
put('gemma3.rope.freq_base',6,1000000.)
put('gemma3.rope.scaling.type',8,'linear')
put('gemma3.rope.scaling.factor',6,8.0)
put('tokenizer.ggml.add_space_prefix',7,False)
put('tokenizer.ggml.unknown_token_id',4,3)
put('tokenizer.ggml.eot_token_id',4,106)
# llama.cpp expects the Gemma text tensors separately from the image projection.
# The original Q4_K_M tensor data and the tokenizer scores are preserved.
assert not target.exists()
with target.with_suffix('.staging').open('wb') as out,src.open('rb') as inp:
    out.write(struct.pack('<4sIQQ',b'GGUF',3,len(ts2),len(meta)))
    for item in meta.values():out.write(item)
    for rec,off,size in ts2:out.write(rec)
    out.write(b'\0'*(-out.tell()%32))
    for rec,off,size in ts2:
        inp.seek(data_start+off)
        while size:
            payload=inp.read(min(4<<20,size))
            assert payload
            out.write(payload)
            size-=len(payload)
target.with_suffix('.staging').rename(target)
