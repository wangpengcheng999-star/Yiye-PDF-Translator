"""Local inference for PdfDesk. No network provider, installer or downloader."""
import atexit
import functools
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / 'GoogleTranslateGemma' / 'translategemma-4b-q4_k_m.gguf'
EXE = MODEL.parent / 'runtime' / 'llama-server.exe'
MODEL_SIZE = 2489216928
SPECIAL = re.compile(r'<(?:start_of_turn|end_of_turn|bos|eos|pad|unk|start_of_image|end_of_image)>')
MARKER = re.compile(r'(\{v\d+\}|</?style[^>]*>|https?://\S+)')
NAV = re.compile(r'\b(?:GNSS|GPS|PNT|LEO|BPSK|BOC|C/A|PRN|pseudorange|multipath|correlators?|discriminator|code phase|code delay|tracking loop|ranging errors?|(?:direct|reflected|compound) signals?|spread spectrum|chipping rate)\b',re.I)
# Only supply terms relevant to the current passage. Standalone labels and
# user overrides come from the app's own TSV glossary.
NAV_TERMS = {
    'correlator spacing':'相关器间距','correlator':'相关器','chip':'码片','chips':'码片',
    'tracking loop':'跟踪环路','ranging error':'测距误差','main peak':'主峰',
    'discriminator':'鉴别器','code phase error':'码相位误差','code phase':'码相位',
    'autocorrelation function':'自相关函数','discriminator output':'鉴别器输出',
    'reflected signal':'反射信号','direct signal':'直达信号',
    'compound signal':'合成信号','propagation delay':'传播时延',
    'positioning accuracy':'定位精度','multipath':'多径','pseudorange':'伪距',
    'side peak':'旁峰','chipping rate':'码片速率','spreading code':'扩频码',
    'ranging accuracy':'测距精度','direct and reflected signals':'直达信号和反射信号',
    'direct signals':'直达信号','reflected signals':'反射信号',
    'propagation delay (chips)':'传播时延（码片）','estimated delay':'估计时延',
}
CHIP_UNIT = re.compile(r'\b(?:delays?|phase|spacing|correlation|autocorrelation|lag|duration|chip rate|chip interval)\b',re.I)
def navigation(text):
    return bool(NAV.search(text) or re.search(r'\branging accuracy\b', text, re.I) or
                (re.search(r'\bchips?\b',text,re.I) and CHIP_UNIT.search(text)))
FIX = re.compile(r'\b(correla-tor|correla-tion|discrimi-nator|discrimina-tor|ampli-tude|auto-correlation|multi-path|pseudo-range)(s?)\b',re.I)

class LocalIssue(RuntimeError):
    pass

def split_text(text, limit=1150):
    """Keep consecutive sentences together while avoiding a cut inside a marker."""
    while len(text)>limit:
        part=text[:limit]
        ends=[m.end() for m in re.finditer(r'(?<=[.!?])\s+(?=[A-Z])',part)]
        if not ends or ends[-1]<limit*.35:
            ends=[m.end() for m in re.finditer(r'[,;:]\s+|\s+',part)]
        cut=ends[-1] if ends and ends[-1]>limit*.25 else limit
        for match in MARKER.finditer(text):
            if match.start()<cut<match.end():
                cut=match.start() or match.end()
                break
        yield text[:cut].strip()
        text=text[cut:].strip()
    if text:yield text

class LocalGemma:
    def __init__(self,terms,notify):
        self.proc=self.client=None
        self.lock=threading.RLock()
        self.error=None
        self.notify=notify
        self.glossary={k:v for k,v in terms.items() if 2<=len(k)<=70 and len(v)<=60}
        def table(items):
            return [(k,v,re.compile(r'(?<![a-z0-9])'+re.escape(k)+r'(?![a-z0-9])',re.I))
                    for k,v in sorted(items.items(), key=lambda kv:-len(kv[0]))]
        self.general=table(self.glossary)
        self.navigation=table({**NAV_TERMS,**self.glossary})
        if not EXE.is_file() or not MODEL.is_file() or MODEL.stat().st_size!=MODEL_SIZE:
            raise LocalIssue('未找到完整的 Google TranslateGemma 4B，请检查译页的模型目录。')
        atexit.register(self.close)
        # Start a private, short-lived worker, never an existing service on a fixed port.
        for cpu in (False,True):
            try:
                self.start(cpu)
                return
            except (OSError,httpx.HTTPError,LocalIssue):
                self.close()
                if not cpu:self.notify('正在改用本机 CPU 加载 TranslateGemma，请稍候。')
        raise LocalIssue('Google 本机模型启动失败。请关闭部分占用内存的应用后重试。')

    def start(self,cpu):
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            port=s.getsockname()[1]
        token=secrets.token_hex(32)
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('LLAMA_','HF_','GGML_'))}
        env['LLAMA_API_KEY']=token
        args=[str(EXE),'-m',str(MODEL),'--host','127.0.0.1','--port',str(port),
              '--offline','--no-webui','--no-slots','--no-mmproj','--no-context-shift',
              '--cache-ram','0','--no-warmup','-c','3072','-np','1','-b','512','-ub','256',
              '-t',str(min(8,os.cpu_count() or 4))]
        if cpu:args+=['--device','none','-ngl','0']
        self.proc=subprocess.Popen(args,env=env,cwd=EXE.parent,stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        self.client=httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,
            follow_redirects=False,headers={'Authorization':'Bearer '+token},timeout=httpx.Timeout(155,connect=3))
        deadline=time.monotonic()+90
        while time.monotonic()<deadline and self.proc.poll() is None:
            try:
                if self.client.get('/health',timeout=1).status_code==200 and self.proc.poll() is None:
                    return
            except httpx.TransportError:pass
            time.sleep(.18)
        raise LocalIssue('TranslateGemma 加载超时。')

    def close(self):
        if self.client is not None:
            self.client.close()
            self.client=None
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except (OSError,subprocess.TimeoutExpired):
                if self.proc.poll() is None:self.proc.kill()
        self.proc=None

    def check(self):
        if self.error:raise LocalIssue(self.error)

    def prompt(self,text):
        nav=navigation(text)
        rules=[]
        occupied=[]
        for k,v,pattern in self.navigation if nav else self.general:
            match=pattern.search(text)
            if match and not any(a<=match.start() and b>=match.end() for a,b in occupied):
                rules.append(k+' = '+v)
                occupied.append(match.span())
                if len(rules)>=12:break
        hint='Use standard terminology from satellite navigation. ' if nav else ''
        if rules:hint+='Use these translations where relevant: '+', '.join(rules)+'. '
        if MARKER.search(text):hint+='Copy all formula placeholders, tags and URLs exactly as written, in their original order. '
        content=('You are a professional English (en) to Chinese (zh-Hans) translator. '
                 +hint+'Return just the translation without commentary or formatting. Translate this English text into Chinese:\n\n\n'+text)
        return '<start_of_turn>user\n'+SPECIAL.sub('',content)+'<end_of_turn>\n<start_of_turn>model\n'

    def infer(self,text):
        if self.proc.poll() is not None:raise LocalIssue('Google 本机模型意外退出。请释放一些内存后重试。')
        response=self.client.post('/completion',json={'prompt':self.prompt(text),'temperature':0,
            'cache_prompt':True,'n_predict':min(1200,max(96,len(text)+64)),
            'stop':['<end_of_turn>','<start_of_turn>'],'repeat_penalty':1.02,'repeat_last_n':48})
        if response.status_code==400:return ''
        response.raise_for_status()
        result=response.json()
        if result.get('truncated') or result.get('stop_type')=='limit' or result.get('stopped_limit'):return ''
        value=result['content'].strip()
        if re.search(r'(.{5,40})\1{4,}',value):return ''
        if '**' not in text:value=re.sub(r'\*\*([^*]+)\*\*',r'\1',value)
        if navigation(text):
            if re.search(r'\bchips?\b',text,re.I) and not re.search(r'\b(?:semiconductor|silicon|integrated circuit|processor|hardware|chipset|transistors?)\b',text,re.I):
                value=value.replace('芯片',self.glossary.get('chip','码片'))
            if re.search(r'\bdirect (?:and reflected )?signals?\b',text,re.I):
                value=value.replace('直接信号',self.glossary.get('direct signal','直达信号'))
        return re.sub(r'\s*\n+\s*',' ',value)

    @functools.lru_cache(maxsize=4096)
    def segment(self,text):
        if text.lower() in NAV_TERMS and text.lower() not in ('chip','chips'):
            return self.glossary.get(text.lower(),NAV_TERMS[text.lower()])
        if not re.search(r'[A-Za-z]{2}',MARKER.sub('',text)) or re.fullmatch(r'[A-Z0-9/-]{2,12}',text):
            return text
        value=self.infer(text)
        if value and MARKER.findall(value)==MARKER.findall(text):
            return value
        if MARKER.search(text):
            # If a marker changed, do not publish a mismatched formula.
            return ''.join(s if i%2 else self.segment(s.strip()) for i,s in enumerate(MARKER.split(text)))
        if len(text)>100:
            return ''.join(self.segment(s) for s in split_text(text,len(text)//2))
        raise LocalIssue('本机模型未返回完整译文。请尝试课件对照模式或更换英文原稿。')

    def __call__(self,text):
        with self.lock:
            self.check()
            try:
                source=FIX.sub(lambda m:m.group(0).replace('-',''),text.replace('\u00ad',''))
                return ''.join(self.segment(s) for s in split_text(source))
            except LocalIssue as exc:
                self.error=str(exc)
            except (httpx.HTTPError,ValueError,KeyError,TypeError,OSError):
                self.error='本机 TranslateGemma 未能完成翻译，请重试。文档未转发至在线服务。'
            self.check()

