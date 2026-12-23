"""Single-document command line worker. All output is staged until it opens successfully."""
import threading
import argparse, gc, logging, json, os, sys, tempfile, shutil, traceback, re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from concurrent.futures import ThreadPoolExecutor
import fitz
from online import OnlineIssue, OnlineQueue, create_engine
from local_gemma import LocalIssue
from translate import Translator, CJK, ROOT, SERVER
from reading import native, images, pick_mode, Reader, area
from pages import add_sheet, save

class UserIssue(Exception):pass

stdout_lock=threading.Lock()
def emit(kind,**kw):
    with stdout_lock:
        print('DESK '+json.dumps(dict(kind=kind,**kw),ensure_ascii=True),flush=True)
def retry_status(msg):
    emit('retry',message=msg)
def progress(p,msg):
    emit('progress',value=int(p),message=msg)
def note(msg):
    emit('note',message=msg)

def zh_count(path):
    with fitz.open(path) as doc:
        if not doc.is_pdf or not len(doc):raise UserIssue('生成的 PDF 无法读取。')
        return sum(len(CJK.findall(p.get_text())) for p in doc)

def compare(doc,t,ocr,out,appendix=False,labels=None):
    reader=Reader()
    dest=fitz.open()
    count,missed=0,0
    start,span=(72,23) if appendix else (6,88)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for n,p in enumerate(doc):
            val=start+span*n/len(doc)
            page=f'第 {n+1} / {len(doc)} 页'
            regions=images(p) if ocr else []
            if appendix and not regions:continue
            progress(val,'正在读取原文  ·  '+page)
            text,known=native(p)
            # Low text coverage is common on scans, pictures and slides with text converted to outlines.
            pure=not text
            scan=(sum(map(len,text))<55 and any(area(r)>.68*area(p.rect) for r in regions))
            if pure and not appendix:regions=[p.rect]
            tags=[]
            if ocr and (regions or pure):
                progress(val,'本机识别图中文字  ·  '+page)
                try:
                    full=pure and not appendix
                    tags=reader.recognize(p,regions,known,full)
                except Exception as err:
                    missed+=1
                    print('OCR:',type(err).__name__,file=sys.stderr)
            if appendix and not tags:continue
            count+=len(tags)
            items=[]
            if appendix:text=[]
            progress(val+span*.46/len(doc),'翻译与排版  ·  '+page)
            if (pure or scan) and tags and not appendix:
                text+=tags
                tags=[]
                items.append(('section','图片文字识别'))
            for j,(src,dst) in enumerate(zip(text,pool.map(t.one,text))):
                items.append(('title' if j==0 and len(src)<95 else 'body',dst))
            if tags and not appendix:items.append(('section','图中文字'))
            for src,dst in zip(tags,pool.map(t.one,tags)):
                if len(src)>55:items.append(('body',dst))
                else:items.append(('tag',src+'  ·  '+dst if src!=dst else src))
            if not items:missed+=1
            add_sheet(dest,doc,n,items,number=labels[n] if labels else None,appendix=appendix)
    if len(dest):
        progress(96,'嵌入中文字体并保存')
        save(dest,out)
    else:dest.close()
    return count,missed

def paper(source,outdir,t,use_cloud):
    progress(6,'正在加载论文排版引擎')
    from babeldoc.format.pdf.high_level import do_translate, get_translation_stage, ProgressMonitor
    from babeldoc.format.pdf.translation_config import TranslationConfig,WatermarkOutputMode
    from babeldoc.glossary import Glossary, GlossaryEntry
    engine=t.cloud if use_cloud else t
    glossaries=[Glossary('PDF Desk',[GlossaryEntry(k,v,'zh-CN') for k,v in t.terms.items()])] if use_cloud and t.terms else None
    cfg=TranslationConfig(translator=engine,input_file=source,lang_in='en',lang_out='zh-CN',
        doc_layout_model=None,output_dir=outdir,working_dir=outdir/'temp',
        qps=3 if use_cloud else 2,pool_max_workers=4 if use_cloud else 2,
        use_rich_pbar=False,watermark_output_mode=WatermarkOutputMode.NoWatermark,
        auto_extract_glossary=use_cloud,save_auto_extracted_glossary=False,glossaries=glossaries,
        disable_rich_text_translate=not use_cloud,min_text_length=3,primary_font_family='sans-serif',
        report_interval=.35)
    def feedback(**event):
        if event['type'].startswith('progress'):
            stage=event.get('stage','').lower()
            name='分析段落与公式'
            if 'translat' in stage:name='正在翻译正文'
            if 'extract term' in stage:name='提取专业术语'
            if any(i in stage for i in ['font','writ','type','draw','save']):name='保留原版式并排版'
            progress(8+.62*event.get('overall_progress',0),name)
    with ProgressMonitor(get_translation_stage(cfg), progress_change_callback=feedback,report_interval=.35) as pm:
        result=do_translate(pm,cfg)
    t.check()
    if result is None:raise RuntimeError('No layout result')
    mono,dual=Path(result.mono_pdf_path),Path(result.dual_pdf_path)
    if not zh_count(mono):raise RuntimeError('No translated text')
    return mono,dual

def publish(paths,source):
    base=source.parent/'PDF译文'
    try:
        base.mkdir(exist_ok=True)
        with tempfile.TemporaryFile(dir=base):pass
    except OSError:
        base=ROOT/'PDF译文'
        base.mkdir(exist_ok=True)
    stem=source.stem[:max(15,min(135,220-len(str(base))))].rstrip(' .')
    with tempfile.TemporaryDirectory(dir=base,prefix='.writing-') as folder:
        staged=[]
        for f,suffix in paths:
            temp=Path(folder)/(suffix+'.pdf')
            shutil.copyfile(f,temp)
            staged.append((temp,suffix))
        for i in range(1,9999):
            tag=f' ({i})' if i>1 else ''
            targets=[base/(stem+' - '+s+tag+'.pdf') for _,s in staged]
            if any(f.exists() for f in targets):continue
            for (temp,_),target in zip(staged,targets):temp.rename(target)
            return targets
        raise UserIssue('同名译文过多，请更换文件名后再试。')

def probe_channel(args):
    """Exercise actual translation, not just the service health check."""
    direct=args.channel=='personal'
    key=sys.stdin.buffer.readline(4096).decode('utf-8-sig').strip() if direct else None
    queue=OnlineQueue(lambda _:None,direct=direct,probe=True)
    engine=create_engine(queue,SERVER,key)
    try:
        result=engine.translate('The satellite is in orbit around the Earth.',ignore_cache=True)
        if not isinstance(result,str) or not CJK.search(result):
            raise OnlineIssue('已连接，但没有收到中文译文。请稍后再试。')
        emit('probe_ok',message=('个人直连' if direct else 'PDF2ZH 共享通道')+'测试成功，已收到中文译文。')
    finally:
        engine.client.close()

def run(args):
    f=Path(args.file).resolve()
    if not f.is_file() or f.suffix.lower()!='.pdf':raise UserIssue('请选择可读取的 PDF 文件。')
    try:doc=fitz.open(f)
    except Exception:raise UserIssue('无法读取 PDF，请检查文件是否已下载完整。')
    if doc.needs_pass:raise UserIssue('文件受密码保护，请先打开并另存为可读取的 PDF。')
    if not len(doc):raise UserIssue('这个 PDF 没有页面。')
    mode=pick_mode(doc,args.mode)
    ocr=not args.no_ocr
    if not ocr and not any(re.search('[A-Za-z]{2}',p.get_text()) for p in doc):
        raise UserIssue('未找到英文文字层，请打开“识别图片文字”重试。')
    progress(3,'正在加载本机 Google TranslateGemma 4B' if args.offline else '正在连接硅基流动个人通道' if args.channel=='personal' else '正在连接 PDF2ZH 共享通道')
    key=sys.stdin.buffer.readline(4096).decode('utf-8-sig').strip() if not args.offline and args.channel=='personal' else None
    t=Translator(args.offline,note,channel=args.channel,key=key,on_retry=retry_status)
    counts=(0,0)
    names=[]
    # BabelDOC can leave a source PDF open in a reference cycle on Windows.
    # Release it now. The desktop launcher also cleans its own job folder after exit.
    with tempfile.TemporaryDirectory(dir=args.temp,prefix='run-',ignore_cleanup_errors=True) as tmp:
        tmp=Path(tmp)
        if mode=='paper':
            src=tmp/'document.pdf'
            shutil.copyfile(f,src)
            try:
                folder=tmp/('local' if args.offline else 'online')
                folder.mkdir()
                mono,dual=paper(src,folder,t,not args.offline)
                names=[(mono,'中文'),(dual,'双语')]
            except (LocalIssue,OnlineIssue):raise
            except Exception as exc:
                t.check()
                print('Layout:',type(exc).__name__,file=sys.stderr)
                if os.environ.get('PDFDESK_DEBUG'):traceback.print_exc()
            if not names:
                note('原排版翻译未成功，已改用逐页对照')
                mode='slides'
        if mode=='slides':
            progress(5,'课件对照  ·  保留原页，独立排版')
            out=tmp/'reading.pdf'
            counts=compare(doc,t,ocr,out)
            if not zh_count(out) or not has_content(out):
                raise UserIssue('没有识别到可翻译的英文，请检查清晰度，或开启图片识别后重试。')
            names=[(out,'逐页对照')]
        elif ocr:
            out=tmp/'artwork.pdf'
            counts=compare(doc,t,True,out,appendix=True)
            if out.exists() and zh_count(out):names.append((out,'图中文字'))
        t.check()
        doc.close()
        gc.collect()
        progress(98,'正在核对输出文件')
        targets=publish(names,f)
        summary=('逐页对照' if mode=='slides' else '论文排版')+'  ·  '+t.channel
        if counts[0]:summary+=f'  ·  识别 {counts[0]} 条图文'
        if counts[1]:summary+=f'  ·  {counts[1]} 页请核对原图'
    emit('done',message=summary,files=[str(x) for x in targets])

def has_content(path):
    with fitz.open(path) as doc:
        for p in doc:
            txt=p.get_text(clip=fitz.Rect(p.rect.width*.52,62,p.rect.width,p.rect.height))
            txt=txt.replace('本页未检测到可翻译的英文，请参阅左侧原页。','').replace('图中文字','').replace('图片文字识别','')
            if CJK.search(txt):return True
    return False

if __name__=='__main__':
    if os.environ.get('PDFDESK_DEBUG'):
        import faulthandler
        faulthandler.dump_traceback_later(65,repeat=True)
    logging.disable(logging.CRITICAL)
    parser=argparse.ArgumentParser()
    parser.add_argument('file',nargs='?')
    parser.add_argument('--test-channel',action='store_true')
    parser.add_argument('--mode',choices=['auto','slides','paper'],default='auto')
    parser.add_argument('--channel',choices=['shared','personal'],default='shared')
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--no-ocr',action='store_true')
    parser.add_argument('--temp',default=None)
    args=parser.parse_args()
    if args.test_channel and (args.file or args.offline):parser.error('test requires one online channel and no PDF')
    if not args.test_channel and not args.file:parser.error('missing PDF')
    try:
        if args.test_channel:probe_channel(args)
        else:run(args)
    except LocalIssue as e:
        emit('error',message=str(e))
        sys.exit(1)
    except OnlineIssue as e:
        emit('online_error',message=str(e)+('' if args.test_channel else ' 未转为本机翻译。'))
        sys.exit(2)
    except Exception as e:
        if args.test_channel:
            emit('error',message='通道测试未完成，请检查程序环境和网络。')
            sys.exit(1)
        if os.environ.get('PDFDESK_DEBUG'):traceback.print_exc()
        msg=str(e) if isinstance(e,UserIssue) else '无法写入译文，请检查文件夹权限和磁盘空间。' if isinstance(e,PermissionError) else '翻译失败，请检查文件或切换到课件对照模式。'
        emit('error',message=msg+' ['+type(e).__name__+']' if not isinstance(e,UserIssue) else msg)
        sys.exit(1)


