"""Translation engines for PDF Desk. Use the installed PDF2ZH service and opt-in offline Google TranslateGemma 4B."""
import csv
import functools

import re
import sys

from pathlib import Path
from online import OnlineIssue, OnlineQueue, create_engine

ROOT = Path(__file__).resolve().parent
SERVER = ROOT.parent / 'server'
sys.path.insert(0, str(ROOT / 'ocr_lib'))
CJK = re.compile(r'[\u3400-\u9fff]')
FORMULA = re.compile(r'(\{v\d+\}|</?style[^>]*>|https?://\S+)')
PROTECTED = re.compile(r'\{v\d+\}|</?style[^>]*>')
def normalize(text):
    return re.sub(r'\s+', ' ', text).strip(' .:：•\t').casefold()

def local_only():
    # Even asset download attempts from underlying Python libraries should fail closed.
    def audit(name, data):
        if name == 'socket.connect' and isinstance(data[1], tuple) and data[1][0] not in ('::1', '127.0.0.1'):
            raise PermissionError("local mode")
    sys.addaudithook(audit)

class Translator:
    name='pdfdesk'
    lang_in='en'
    lang_out='zh-CN'
    def __init__(self, offline, notify, *, channel='shared', key=None, on_retry=None):
        self.notify=notify

        self.cloud=self.local=None
        self.offline=offline
        self.channel='本机 · Google TranslateGemma 4B' if offline else '个人直连 · Qwen' if channel=='personal' else '共享通道 · PDF2ZH'
        self.queue=OnlineQueue(on_retry or notify,direct=channel=='personal')
        self.local_count=self.remote_count=0
        glossary = ROOT / '术语表.tsv'
        if not glossary.is_file():
            glossary = ROOT / 'glossary.example.tsv'
        with open(glossary,encoding='utf-8-sig') as f:
            self.terms={normalize(r[0]):r[1].strip() for r in list(csv.reader(f,delimiter='\t'))[1:]
                        if len(r)>=2 and normalize(r[0]) and r[1].strip()}
        self.compact={k.replace(' ',''):v for k,v in self.terms.items()}
        if offline:
            local_only()
            from local_gemma import LocalGemma
            self.local=LocalGemma(self.terms,notify)
        else:
            try:
                self.cloud=create_engine(self.queue,SERVER,key)
                # Verify credentials before sending document text on a personal
                # connection. Leave shared requests for cache misses only.
                if self.queue.direct and not self.cloud.translate('Hello',ignore_cache=True):
                    raise OnlineIssue('在线通道没有返回译文，请稍后重试。')
            except OnlineIssue:
                raise
            except Exception as exc:
                self.queue.check()
                raise OnlineIssue('在线通道初始化失败，请检查网络或通道设置。') from exc

    def exact(self,txt):
        if re.fullmatch(r'\d+(?:\.\d+)?\s*years?',txt,re.I):return re.match(r'[\d.]+',txt)[0]+' 年'
        val=self.terms.get(normalize(txt)) or self.compact.get(normalize(txt).replace(' ',''))
        if val:return val
        m=re.fullmatch(r'(.+?)\s*(\([A-Z0-9-]+\))',txt)
        if m and (v:=self.terms.get(normalize(m[1]))): return v+' '+m[2]
        if len(txt)<150 and ':' in txt:
            label,desc=txt.split(':',1)
            if label and desc.strip() and (v:=self.terms.get(normalize(label))):
                return v+'：'+self.one(desc.strip())
        return None

    @functools.lru_cache(maxsize=10000)
    def one(self,txt):
        if not txt:return ''
        if (val:=self.exact(txt)):return val
        if not re.search(r'[a-zA-Z]{2}',txt) or re.fullmatch(r'(?:[A-Z0-9/-]{2,10}|https?://\S+)',txt):
            return txt
        if not self.offline:
            self.queue.check()
            try:
                result=self.cloud.translate(txt).strip()
                if not result:raise OnlineIssue('在线通道返回了空译文。')
                if PROTECTED.findall(result)!=PROTECTED.findall(txt):
                    result=''.join(x if i%2 else self.one(x.strip()) for i,x in enumerate(FORMULA.split(txt))) if PROTECTED.search(txt) else txt
                self.remote_count+=1
                return result
            except OnlineIssue:raise
            except Exception as exc:
                raise OnlineIssue('在线翻译未完成，请检查所选通道后重试。') from exc
        self.local_count+=1
        return self.local(txt)

    def check(self):
        if self.local is not None:self.local.check()
        self.queue.check()

    def translate(self,text,ignore_cache=False,rate_limit_params=None):
        return self.one(text)

    # BabelDOC's non-LLM translator interface for local paragraph translation.
    def do_llm_translate(self,*args,**kwargs):
        raise NotImplementedError

    def get_formular_placeholder(self,n):
        return '{v'+str(n)+'}',rf'{{\s*v\s*{n}\s*}}'

    def get_rich_text_left_placeholder(self,n):
        return f"<style id='{n}'>",rf"<\s*style\s*id\s*=\s*'{n}'\s*>"

    def get_rich_text_right_placeholder(self,n):
        return '</style>',r'<\s*/\s*style\s*>'


