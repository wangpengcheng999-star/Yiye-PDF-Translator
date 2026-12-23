"""The app must never change translation provider without user action."""
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime

import httpx

MODEL = 'Qwen/Qwen2.5-7B-Instruct'
API = 'https://api.siliconflow.cn/v1/chat/completions'
MAX_RETRIES = 5

class OnlineIssue(RuntimeError):
    """Use only safe, short messages here. Never display API bodies or credentials."""

def retry_after(value):
    if not value:
        return 0
    try:
        if value.strip().isdecimal():
            return int(value.strip())
        return max(0, math.ceil(parsedate_to_datetime(value).timestamp() - time.time()))
    except (TypeError, ValueError, OSError, OverflowError):
        return 0

class OnlineQueue:
    """All threads in a document share one pause and one retry at a time."""
    def __init__(self, report, direct=False, probe=False):
        self.report=report
        self.direct=direct
        self.probe=probe
        self.failure=None
        self.condition=threading.Condition()
        self.paused=False
        self.generation=0
        self.spacing=0.5
        self.next_start=0.0

    def check(self):
        if self.failure:
            raise OnlineIssue(self.failure)

    def fail(self,message):
        with self.condition:
            if not self.failure:
                self.failure=message
            self.condition.notify_all()
            self.check()

    def _once(self,send):
        try:
            r=send()
        except httpx.TransportError:
            return None, '网络连接失败或超时', 0, False
        code=r.status_code
        if 200<=code<300:
            return r,None,0,False
        header=retry_after(r.headers.get('Retry-After'))
        if code==429:
            why='在线限流（429）'
            try:
                data=r.json()
                msg=str(data.get('message',data.get('error',''))).lower()
                if 'rpm' in msg:why='每分钟请求数已达上限（429）'
                if 'tpm' in msg:why='每分钟用量已达上限（429）'
                if 'rpd' in msg or 'tpd' in msg:
                    self.fail('当日在线额度已用完（429），请在额度重置后重试。')
            except OnlineIssue:raise
            except Exception:pass
            return None,('个人直连' if self.direct else 'PDF2ZH 共享通道')+why,header,True
        if code in (408,425) or 500<=code<=599:
            return None,f'在线服务暂时不可用（{code}）',header,False
        if code==401 and self.direct:
            self.fail('个人密钥验证失败（401），请核对硅基流动中国站密钥。')
        if code==403 and self.direct:
            self.fail('个人通道未获授权（403），请检查模型权限及账户认证状态。')
        if code==402:
            self.fail('该请求需要额外额度（402）。已停止，不会切换模型。')
        self.fail(f'在线请求被拒绝（HTTP {code}），请检查所选通道。')

    def _wait(self,seconds,attempt,why):
        deadline=time.monotonic()+seconds
        while True:
            self.check()
            left=math.ceil(deadline-time.monotonic())
            if left<=0:break
            self.report(f'{why}  ·  {left} 秒后第 {attempt}/{MAX_RETRIES} 次重试')
            time.sleep(min(1,max(0,deadline-time.monotonic())))
        self.report(f'正在重试  ·  第 {attempt}/{MAX_RETRIES} 次')

    def request(self,send):
        while True:
            with self.condition:
                while True:
                    self.check()
                    if self.paused:
                        self.condition.wait()
                        continue
                    wait=self.next_start-time.monotonic()
                    if wait<=0:break
                    self.condition.wait(timeout=wait)
                epoch=self.generation
                self.next_start=time.monotonic()+self.spacing
            result,why,hint,quota=self._once(send)
            if result is not None:
                return result
            if self.probe:
                self.fail(why+('，请至少等 '+str(max(60,hint))+' 秒再试。' if quota else '，请稍后重试。'))
            with self.condition:
                self.check()
                # A different thread already started recovery for this group.
                if self.paused or epoch!=self.generation:
                    continue
                self.paused=True
                self.generation+=1
            try:
                limited=False
                for attempt in range(1,MAX_RETRIES+1):
                    if quota:
                        limited=True
                        # Keep the slower pace for the rest of the document.
                        self.spacing=max(self.spacing,1.0 if self.direct else 2.0)
                    delay=max(hint,60 if quota else min(60,10*2**(attempt-1)))
                    self._wait(delay,attempt,why)
                    self.check()
                    result,why,hint,quota=self._once(send)
                    if result is not None:
                        return result
                if not self.direct and (limited or quota):
                    self.fail('PDF2ZH 共享通道触发限流（429），重试后仍不可用。可选择个人直连或仅本机翻译。')
                self.fail(f'{why}，重试 {MAX_RETRIES} 次仍未恢复。请稍后重试或更换在线通道。')
            finally:
                with self.condition:
                    self.paused=False
                    self.next_start=time.monotonic()+self.spacing
                    self.report('')
                    self.condition.notify_all()

def create_engine(queue,server,key):
    from pdf2zh_next.config.model import SettingsModel
    from pdf2zh_next.config.translate_engine_model import SiliconFlowSettings,SiliconFlowFreeSettings
    from pdf2zh_next.translator.rate_limiter.qps_rate_limiter import QPSRateLimiter
    from pdf2zh_next.translator.base_translator import BaseTranslator
    from pdf2zh_next.translator.translator_impl.siliconflowfree import (
        SiliconFlowFreeTranslator, AVAILABLE_SERVER_ENDPOINTS, ServerNotAvailableError)
    import tomllib
    if queue.direct:
        if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
            raise OnlineIssue('个人通道需要有效的硅基流动中国站 API Key。')
        options=SiliconFlowSettings(siliconflow_model=MODEL)
    else:
        conf=tomllib.loads((server/'config/config.toml').read_text(encoding='utf-8-sig'))
        if conf.get('siliconflowfree') is not True:
            raise OnlineIssue('原配置未启用 PDF2ZH 共享通道，请检查设置或选个人直连。')
        options=SiliconFlowFreeSettings(siliconflow_free_enable_json_mode=conf.get('siliconflowfree_detail',{}).get('siliconflow_free_enable_json_mode') is True)
    settings=SettingsModel(translate_engine_settings=options)
    settings.translation.lang_in,settings.translation.lang_out='en','zh-CN'

    class Shared(SiliconFlowFreeTranslator):
        def get_fast_service(self):
            # Health checks alone cannot establish translation quota. Check each
            # official server once, and never fan a translation out to both.
            def check(url):
                start=time.monotonic()
                try:
                    ok=self.check_server_status(url)
                except ServerNotAvailableError:
                    return None
                return (not ok,time.monotonic()-start,url)
            with ThreadPoolExecutor(max_workers=2) as pool:
                servers=sorted(r for r in pool.map(check,AVAILABLE_SERVER_ENDPOINTS) if r)
            if not servers:queue.fail('PDF2ZH 共享服务正在维护，请稍后再试。')
            self.servers=[r[-1] for r in servers]
            self.url=self.servers[0]
            return self.url

        def fetch_setting(self):
            self.client.timeout=httpx.Timeout(5)
            super().fetch_setting()
            limit=min(1,self.pdf2zh_next_recommended_qps)
            self.rate_limiter.set_max_qps(limit)
            queue.spacing=1/limit
            post=self.client.post
            serial=threading.Lock()
            def alternate():
                self.url=self.servers[(self.servers.index(self.url)+1)%len(self.servers)]
            def request(url,**kwargs):
                kwargs['timeout']=httpx.Timeout(20 if queue.probe else 60,connect=8)
                def send():
                    try:
                        response=post(self.url,**kwargs)
                    except (httpx.ConnectError,httpx.ConnectTimeout):
                        # The connection was never established; no text sent yet.
                        if len(self.servers)<2:raise
                        alternate()
                        response=post(self.url,**kwargs)
                    if response.status_code in (502,503,504):
                        alternate()  # Used only after the normal retry delay.
                    return response
                with serial:
                    result=queue.request(send)
                try:content=result.json().get('content')
                except Exception:content=None
                if not isinstance(content,str) or not content.strip():
                    queue.fail('共享通道返回了空译文或无效内容，请稍后再试。')
                return result
            self.client.post=request

    class Direct(BaseTranslator):
        name='pdfdesk_sf_qwen'
        model=MODEL
        def __init__(self):
            super().__init__(settings,QPSRateLimiter(2))
            self.add_cache_impact_parameters('model',MODEL)
            self.client=httpx.Client(timeout=httpx.Timeout(60,connect=10),follow_redirects=False)

        def _chat(self,messages):
            # Fixed provider and model. Do not put credentials in caches or command lines.
            body={'model':MODEL,'messages':messages,'temperature':0,'stream':False}
            def send():
                return self.client.post(API,json=body,headers={'Authorization':'Bearer '+key})
            response=queue.request(send)
            try:
                item=response.json()['choices'][0]
                text=self._remove_cot_content(item['message']['content']).strip()
                if not text or item.get('finish_reason')=='length':raise ValueError()
                return text
            except Exception:
                queue.fail('个人通道没有返回完整译文。请稍后重试。')

        def do_translate(self,text,rate_limit_params=None):
            return self._chat(self.prompt(text))
        def do_llm_translate(self,text,rate_limit_params=None):
            if text is None:return None
            return self._chat([{'role':'user','content':text}])

    return Direct() if queue.direct else Shared(settings,QPSRateLimiter(2))

