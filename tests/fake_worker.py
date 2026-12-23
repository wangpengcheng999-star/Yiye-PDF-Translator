from pathlib import Path
import os,sys,time,subprocess,json
def emit(kind, **kw):
    print("DESK "+json.dumps(dict(kind=kind,**kw)),flush=True)
mode=Path('mode.txt').read_text(encoding='utf-8-sig').strip()
idx=Path(sys.argv[1]).name[:2]
with open("runs.txt","a") as f:
    f.write(idx+"\n")
if mode=='network' and idx=='03':
    emit('online_error',message="在线服务暂时不可用。请稍后重试，或更换通道。")
    sys.exit(1)
if mode=='error' and idx=='02':
    emit('error',message="无法读取该 PDF，请检查文件是否完整。")
    sys.exit(1)
if mode=='all' or mode=='network' or mode=='error' or mode=='holdfirst' and idx!='02' or mode=='middle' and idx!='03' or mode=='six' and idx!='07':
    emit('done',files=[str(Path(name+'_'+idx+'.pdf').resolve()) for name in ['result','double']],message='论文排版  ·  本机 · Google TranslateGemma 4B  ·  识别 126 条图文')
    sys.exit()
child=subprocess.Popen([sys.executable,'-I','-c','import time;time.sleep(18)'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
Path('child.txt').write_text(str(child.pid))
emit('progress',value=26,message='分析段落与公式')
if mode=='retry':
    emit('retry',message='在线限流（429）  ·  60 秒后第 1/5 次重试')
time.sleep(18)
