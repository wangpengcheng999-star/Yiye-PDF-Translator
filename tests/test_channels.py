from pathlib import Path
import sys,time,logging,io,contextlib,json
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PdfDesk'))
logging.disable(logging.CRITICAL)
from online import OnlineIssue,OnlineQueue,create_engine,API
from translate import SERVER
import worker
from types import SimpleNamespace
state=[]
def response(url,code,obj):
    return httpx.Response(code,json=obj,request=httpx.Request('POST',url))
def mock(client,url,*args,**kw):
    if url.endswith('/check'):return response(url,200,{'status':'ok'})
    if url.endswith('/config'):return response(url,200,{'status':'ok','qps':8,'max_pool_size':12})
    state.append(url)
    action=actions.pop(0)
    if action=='timeout':raise httpx.ConnectTimeout('synthetic timeout')
    if action==429:return response(url,429,{'message':'Request RPM limit reached'})
    if action==503:return response(url,503,{})
    if action=='daily':return response(url,429,{'message':'RPD has been exceeded'})
    if action=='invalid':return response(url,200,{'content':'not a translation'})
    return response(url,200,{'content':'测试成功'})
with patch.object(httpx.Client,'post',mock),patch.object(httpx.Client,'get',mock):
    for actions,success,switched,probe in [
        (['timeout',200],True,True,False),([503,200],True,True,False),
        ([429,200],True,False,False),([429],False,False,True),
        (['daily'],False,False,False),(['timeout','timeout'],False,True,True)]:
        state.clear()
        waits=[]
        q=OnlineQueue(lambda s:None,probe=probe)
        q._wait=lambda seconds,attempt,why:waits.append(seconds)
        t=create_engine(q,SERVER,None)
        try:
            assert t.translate('A test message.',ignore_cache=True)=='测试成功'
            assert success
        except OnlineIssue:
            assert not success
        assert all('pdf2zh-next.com/chatproxy' in url for url in state) and not actions
        assert (len(set(state))>1)==switched
        if waits==[60]:assert q.spacing>=2
        if probe:assert not waits
        t.client.close()
        print('pass',state,'wait',waits)
    for actions,expect in [([200],True),(['invalid'],False),([429],False)]:
        out=io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                worker.probe_channel(SimpleNamespace(channel='shared'))
            assert expect and 'probe_ok' in out.getvalue()
        except OnlineIssue:assert not expect
    print('PASS test uses Chinese output and no document')

