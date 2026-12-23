using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using Microsoft.Win32;

class Desk {
    static readonly string root=AppDomain.CurrentDomain.BaseDirectory;
    static readonly string prefs=Path.Combine(root,"preferences.json");
    static readonly string python=Path.GetFullPath(Path.Combine(root,@"..\server\zotero-pdf2zh-next-venv\Scripts\python.exe"));
    Window win;
    Button main,second,terms,next,channel,addFiles,clearAll;
    Border zone,queue;
    ItemsControl queueList;
    ScrollViewer queueScroll;
    TextBlock queueTitle,queueCount,queueSize,totalProgress;
    StackPanel options;
    RadioButton auto,paper,slides;
    CheckBox ocr,offline;
    TextBlock privacy,foot;
    readonly ObservableCollection<PendingFile> rows=new ObservableCollection<PendingFile>();
    List<string> Output {get{return rows.SelectMany(r=>r.Results).ToList();}}
    PendingFile current;
    bool busy=false,stop=false,finished=false,ready=false;
    bool direct=false,onlineError=false;
    string apiKey="",protectedKey="";
    Process active;
    IntPtr job;
    T Get<T>(string n) where T:class {return (T)win.FindName(n);}
    public class Opt {
        public string mode{get;set;}
        public bool offline{get;set;}
        public bool ocr{get;set;}
        public bool personal{get;set;}
        public string encryptedKey{get;set;}
    }
    public enum Phase {Queued, Running, Waiting, Removing, Stopping, Done, Failed, Stopped, Skipped}
    public class PendingFile : INotifyPropertyChanged {
        public string FilePath {get;set;}
        public string Name {get{return Path.GetFileName(FilePath);}}
        public string RemoveLabel {get{return "移除 "+Name;}}
        public long Bytes {get;set;}
        public List<string> Results=new List<string>();
        public string Stage="",Note="",Retry="",Error="",Summary="";
        public int Progress {get;set;}
        public Phase State {get;private set;}
        public bool Active {get{return State==Phase.Running||State==Phase.Waiting;}}
        public bool CanRemove {get{return State!=Phase.Removing&&State!=Phase.Stopping;}}
        public bool Warning {get{return State==Phase.Waiting||State==Phase.Failed;}}
        public string Hint {get{return Active?"停止并移除这一份，保留原文件和已保存的译文":"只移除这一份记录，保留原文件和已保存的译文";}}
        public string ValueText {get{return Active?Progress+"%":HumanSize(Bytes);}}
        public string OpenLabel {get{return Results.Count>1?"查看译文 ("+Results.Count+")":"查看译文";}}
        public string Status {get{
            switch(State){
                case Phase.Running: return String.IsNullOrEmpty(Note)?Stage:Stage+"  ·  "+Note;
                case Phase.Waiting: return Retry;
                case Phase.Removing: return "正在移除…";
                case Phase.Stopping: return "正在停止…";
                case Phase.Done: return "已完成"+(String.IsNullOrEmpty(Summary)?"":"  ·  "+Summary);
                case Phase.Failed: return "翻译失败  ·  "+Error;
                case Phase.Stopped: return "已停止";
                case Phase.Skipped: return "未开始";
                default:return "";
            }
        }}
        public string Description {get{
            return Results.Count>0?Status+"\n保存位置  ·  "+Path.GetDirectoryName(Results[0]):Status;
        }}
        public Visibility StatusVisible {get{return State==Phase.Queued?Visibility.Collapsed:Visibility.Visible;}}
        public Visibility ViewVisible {get{return State==Phase.Done?Visibility.Visible:Visibility.Collapsed;}}
        public Visibility ValueVisible {get{return State==Phase.Done?Visibility.Collapsed:Visibility.Visible;}}
        public event PropertyChangedEventHandler PropertyChanged;
        public void Update(Phase phase){
            State=phase;
            if(PropertyChanged!=null)PropertyChanged(this,new PropertyChangedEventArgs(""));
        }
        public void Prepare(){
            Results.Clear();Progress=0;Note=Retry=Summary="";
            Stage="正在启动翻译引擎…";
            Error="翻译进程未正常完成，请检查 PDF2ZH 环境或重试。";
            Update(Phase.Queued);
        }
    }
    static string HumanSize(long bytes){
        if(bytes<0)return "不可用";
        if(bytes<1048576)return String.Format("{0:0.#} KB",bytes/1024.0);
        return String.Format("{0:0.##} MB",bytes/1048576.0);
    }
    public class Event {public string kind{get;set;} public string message{get;set;} public int value{get;set;} public string[] files{get;set;}}
    Opt Settings(){return new Opt {mode=paper.IsChecked==true?"paper":slides.IsChecked==true?"slides":"auto",offline=offline.IsChecked==true,ocr=ocr.IsChecked==true,personal=direct,encryptedKey=protectedKey};}
    static string ProtectKey(string s){
        byte[] raw=Encoding.UTF8.GetBytes(s);
        try{return Convert.ToBase64String(ProtectedData.Protect(raw,null,DataProtectionScope.CurrentUser));}
        finally{Array.Clear(raw,0,raw.Length);}
    }
    static string ReadKey(string s){
        byte[] raw=ProtectedData.Unprotect(Convert.FromBase64String(s),null,DataProtectionScope.CurrentUser);
        try{return Encoding.UTF8.GetString(raw);}
        finally{Array.Clear(raw,0,raw.Length);}
    }
    void ChooseChannel(){
        if(busy)return;
        Window dlg;
        using(var stream=typeof(Desk).Assembly.GetManifestResourceStream("Channel.xaml"))dlg=(Window)XamlReader.Load(stream);
        dlg.Owner=win;dlg.Resources=win.Resources;
        var shared=(RadioButton)dlg.FindName("Shared");
        var personal=(RadioButton)dlg.FindName("Personal");
        var fields=(StackPanel)dlg.FindName("Credentials");
        var secret=(PasswordBox)dlg.FindName("Secret");
        var remember=(CheckBox)dlg.FindName("Remember");
        var hint=(TextBlock)dlg.FindName("KeyHint");
        var warning=(TextBlock)dlg.FindName("Validation");
        var accept=(Button)dlg.FindName("Accept");
        hint.Text=String.IsNullOrEmpty(apiKey)?"只在这里输入密钥，不用发送到聊天。默认仅本次使用。":"已有密钥。留空沿用，输入可替换。取消记住并保存可清除已存密钥。";
        remember.IsChecked=protectedKey.Length>0;
        Action refresh=delegate{
            fields.Visibility=personal.IsChecked==true?Visibility.Visible:Visibility.Collapsed;
            warning.Visibility=Visibility.Collapsed;
        };
        secret.PasswordChanged+=delegate{warning.Visibility=Visibility.Collapsed;};
        shared.Checked+=delegate{refresh();};
        personal.Checked+=delegate{refresh();};
        if(direct)personal.IsChecked=true;
        refresh();
        ((Button)dlg.FindName("GetKey")).Click+=delegate{
            try{Process.Start(new ProcessStartInfo("https://cloud.siliconflow.cn/account/ak"){UseShellExecute=true});}
            catch{warning.Text="请访问 https://cloud.siliconflow.cn/account/ak";warning.Visibility=Visibility.Visible;}
        };
        accept.Click+=delegate{
            bool usePersonal=personal.IsChecked==true;
            if(usePersonal){
                string value=secret.Password.Trim();
                if(value.Length==0)value=apiKey;
                if(value.Length<12||value.Any(c=>c<33||c>126)){
                    warning.Text="请输入有效的个人 API Key，密钥中不能有空格。";
                    warning.Visibility=Visibility.Visible;secret.Focus();return;
                }
                try{protectedKey=remember.IsChecked==true?ProtectKey(value):"";}
                catch(CryptographicException){
                    warning.Text="Windows 无法加密密钥，取消记住后可以仅本次使用。";
                    warning.Visibility=Visibility.Visible;return;
                }
                apiKey=value;
            }
            direct=usePersonal;
            dlg.DialogResult=true;
        };
        if(dlg.ShowDialog()==true)Changed();
        secret.Clear();
    }
    void Changed(){
        if(!ready)return;
        Opt o=Settings();
        channel.IsEnabled=!o.offline;
        channel.Content=o.offline?"当前仅本机":o.personal?"通道 · 个人直连  ▾":"通道 · 共享  ▾";
        privacy.Text=o.offline?"Google TranslateGemma 4B 在本机翻译，图片文字也在本机识别。无需联网或密钥。":
            (o.personal?"文字直发硅基流动 Qwen2.5-7B。":"提取的文字发送至 PDF2ZH 免费共享服务。")+"限流时自动等待重试，不切换到本机。";
        // A session-only credential is never serialized. Do not persist its routing choice either.
        o.personal=o.personal&&protectedKey.Length>0;
        try {File.WriteAllText(prefs,new JavaScriptSerializer().Serialize(o));}
        catch{foot.Text="设置保存失败，本次窗口内仍然有效。";}
    }
    Desk(string[] args) {
        using(var s=typeof(Desk).Assembly.GetManifestResourceStream("Main.xaml"))win=(Window)XamlReader.Load(s);
        win.MaxHeight=SystemParameters.WorkArea.Height;
        main=Get<Button>("Main");second=Get<Button>("Second");terms=Get<Button>("Terms");
        next=Get<Button>("Next");
        addFiles=Get<Button>("AddFiles");clearAll=Get<Button>("ClearAll");
        clearAll.Click+=delegate{if(!busy){Reset();zone.Focus();}};
        channel=Get<Button>("Channel");
        channel.Click+=delegate{ChooseChannel();};
        zone=Get<Border>("DropBox");
        queue=Get<Border>("QueueBox");queueList=Get<ItemsControl>("QueueList");queueScroll=Get<ScrollViewer>("QueueScroll");
        queueCount=Get<TextBlock>("QueueCount");queueSize=Get<TextBlock>("QueueSize");
        queueTitle=Get<TextBlock>("QueueTitle");totalProgress=Get<TextBlock>("TotalProgress");
        addFiles.Click+=delegate{if(!busy&&!finished)Pick();};
        queueList.ItemsSource=rows;
        queueList.AddHandler(Button.ClickEvent,new RoutedEventHandler(RowAction));
        options=Get<StackPanel>("Options");auto=Get<RadioButton>("Auto");paper=Get<RadioButton>("Paper");slides=Get<RadioButton>("Slides");
        ocr=Get<CheckBox>("Ocr");offline=Get<CheckBox>("Offline");
        privacy=Get<TextBlock>("Privacy");foot=Get<TextBlock>("Foot");
        if(File.Exists(prefs))try{
            var o=new JavaScriptSerializer().Deserialize<Opt>(File.ReadAllText(prefs));
            direct=o.personal;
            protectedKey=o.encryptedKey??"";
            if(protectedKey.Length>0)try{apiKey=ReadKey(protectedKey);}catch{apiKey="";}
            ocr.IsChecked=o.ocr;offline.IsChecked=o.offline;
            if(o.mode=="paper")paper.IsChecked=true;
            if(o.mode=="slides")slides.IsChecked=true;
        }catch{}
        foreach(var c in new System.Windows.Controls.Primitives.ToggleButton[]{ocr,offline,auto,paper,slides}){
            c.Checked+=delegate{Changed();};c.Unchecked+=delegate{Changed();};
        }
        ready=true;Changed();
        main.Click+=delegate{
            if(busy){Cancel();return;}
            if(finished&&Output.Count>0){OpenResults(Output,main);return;}
            if(rows.Count==0&&(!Pick()||rows.Count>1))return;
            Run();
        };
        second.Click+=delegate{
            if(finished&&Output.Count>0)ShowPath(Path.GetDirectoryName(Output[0]));
            else Reset();
        };
        next.Click+=delegate{
            if(finished&&!busy&&Pick())main.Focus();
        };
        zone.MouseLeftButtonUp+=delegate{if(!busy)Pick();};
        zone.KeyDown+=delegate(object s,KeyEventArgs e){if(zone.IsKeyboardFocused&&!busy&&(e.Key==Key.Enter||e.Key==Key.Space)){e.Handled=true;Pick();}};
        win.PreviewDragOver+=delegate(object sender,DragEventArgs e){
            bool accept=!busy&&e.Data.GetDataPresent(DataFormats.FileDrop);
            e.Effects=accept?DragDropEffects.Copy:DragDropEffects.None;
            if(accept){zone.Background=Brush("#E2F7EF");queue.Background=Brush("#E2F7EF");}
            e.Handled=true;
        };
        win.DragLeave+=delegate{zone.Background=Brushes.White;queue.Background=Brushes.Transparent;};
        win.Drop+=delegate(object sender,DragEventArgs e){
            zone.Background=Brushes.White;queue.Background=Brushes.Transparent;
            if(!busy&&e.Data.GetDataPresent(DataFormats.FileDrop))Load((string[])e.Data.GetData(DataFormats.FileDrop));
        };
        terms.Click+=delegate{
            try {Process.Start(new ProcessStartInfo("notepad.exe",Quote(Path.Combine(root,"术语表.tsv"))){UseShellExecute=false});}
            catch {MessageBox.Show(win,"无法打开术语表，请在程序目录查看术语表.tsv。","译页");}
        };
        win.Closing+=delegate(object s,System.ComponentModel.CancelEventArgs e){
            if(busy){
                if(MessageBox.Show(win,"有文件正在翻译，确定停止并退出吗？","译页",MessageBoxButton.YesNo,MessageBoxImage.Question)!=MessageBoxResult.Yes){e.Cancel=true;return;}
                Cancel();e.Cancel=true;closeAfter=true;
            }
        };
        win.ContentRendered+=delegate{
            if(started)return;started=true;
            if(args.Length>1&&args[0]=="--queue"){
                Load(args.Skip(1).ToArray());
                return;
            }
            if(args.Length>0&&args[0]=="--show-results"){
                ShowSaved(args.Skip(1).ToArray());
                return;
            }
            if(args.Length>0&&Load(args)&&args.Length==1)Run();
        };
    }
    bool started=false,closeAfter=false;
    static SolidColorBrush Brush(string s){return (SolidColorBrush)new BrushConverter().ConvertFromString(s);}
    void Reset(){
        if(busy)return;
        rows.Clear();finished=stop=onlineError=false;
        zone.Visibility=Visibility.Visible;
        queue.Visibility=second.Visibility=next.Visibility=Visibility.Collapsed;
        main.Content="选择 PDF 并翻译";main.Background=Brush("#096F63");
        foot.Text="拖到桌面图标时，单份直接翻译，多份先确认列表";
    }
    bool Pick(){
        var d=new OpenFileDialog{Title=finished?"选择下一份 PDF":"选择要翻译的 PDF",DefaultExt=".pdf",Filter="PDF 文档 (*.pdf)|*.pdf",Multiselect=true,CheckFileExists=true};
        if(finished&&rows.Count>0){
            string folder=Path.GetDirectoryName(rows[0].FilePath);
            if(Directory.Exists(folder))d.InitialDirectory=folder;
        }
        // Load clears the previous result only after it accepts a new selection.
        return d.ShowDialog(win)==true&&Load(d.FileNames);
    }
    bool Load(string[] paths){
        if(busy)return false;
        var files=paths.Where(f=>f.EndsWith(".pdf",StringComparison.OrdinalIgnoreCase)&&File.Exists(f))
            .Select(f=>Path.GetFullPath(f)).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
        if(files.Length==0){MessageBox.Show(win,"请拖入或选择 PDF 文件。","译页");return false;}
        if(finished)Reset();
        int oldCount=rows.Count;
        var known=new HashSet<string>(rows.Select(r=>r.FilePath),StringComparer.OrdinalIgnoreCase);
        foreach(string path in files){
            if(!known.Add(path))continue;
            long bytes=-1;
            try{bytes=new FileInfo(path).Length;}catch(IOException){}catch(UnauthorizedAccessException){}
            rows.Add(new PendingFile{FilePath=path,Bytes=bytes});
        }
        RefreshQueue();
        if(rows.Count-oldCount<files.Length)foot.Text="已忽略重复文件。移除只影响列表，原文件会保留。";
        if(rows.Count>oldCount&&oldCount>0)queueScroll.ScrollToBottom();
        else if(oldCount==0)queueScroll.ScrollToTop();
        return true;
    }
    void RefreshProgress(){
        if(current==null||rows.Count==0)return;
        queueTitle.Text=stop?"正在停止":current.State==Phase.Waiting?"等待重试":"翻译中";
        queueCount.Text=(rows.IndexOf(current)+1)+" / "+rows.Count+" 份 PDF";
        int percent=(int)rows.Average(r=>r.State==Phase.Done||r.State==Phase.Failed?100:r.Progress);
        totalProgress.Text="总进度  "+percent+"%";
    }
    void RefreshQueue(){
        if(rows.Count==0){Reset();zone.Focus();return;}
        queue.Visibility=Visibility.Visible;
        zone.Visibility=Visibility.Collapsed;
        second.Visibility=busy?Visibility.Collapsed:Visibility.Visible;
        next.Visibility=finished?Visibility.Visible:Visibility.Collapsed;
        addFiles.Visibility=busy||finished?Visibility.Collapsed:Visibility.Visible;
        clearAll.Visibility=finished?Visibility.Visible:Visibility.Collapsed;
        totalProgress.Visibility=busy?Visibility.Visible:Visibility.Collapsed;
        queueSize.Text="·  "+HumanSize(rows.Sum(v=>Math.Max(0,v.Bytes)));
        if(busy){RefreshProgress();return;}
        queueCount.Text=rows.Count+" 份 PDF";
        queueTitle.Text="待翻译";
        queueTitle.Foreground=Brush("#172D40");
        if(!finished){
            main.Content="开始翻译  ·  "+rows.Count+" 份";
            second.Content="清空列表";
            foot.Text="可以继续拖入 PDF。移除只影响列表，原文件会保留。";
            return;
        }
        int done=rows.Count(r=>r.State==Phase.Done);
        int outputs=Output.Count;
        bool complete=done==rows.Count;
        queueTitle.Text=complete?"翻译完成":stop?"已停止":onlineError?"在线翻译未完成":done>0?"部分完成":"未能完成翻译";
        queueTitle.Foreground=Brush(complete?"#087062":"#91571F");
        if(!complete)queueCount.Text="已完成 "+done+" / "+rows.Count+" 份";
        main.Content=outputs>1?"查看译文  ("+outputs+")":outputs==1?"打开译文":"重新翻译";
        second.Content=outputs>0?"打开文件夹":"清空列表";
        clearAll.Visibility=outputs>0?Visibility.Visible:Visibility.Collapsed;
        foot.Text=onlineError&&!complete?"可稍后重试，或点击「通道」更换服务。":"移除只清除列表记录。点「下一个」可选择新的 PDF。";
    }
    void RowAction(object sender,RoutedEventArgs e){
        var btn=e.OriginalSource as Button;
        var row=btn==null?null:btn.DataContext as PendingFile;
        if(row==null||!rows.Contains(row))return;
        e.Handled=true;
        if(btn.Name=="ViewFile"){
            if(row.State==Phase.Done)OpenResults(row.Results,btn);
            return;
        }
        if(btn.Name!="RemoveFile"||!row.CanRemove)return;
        if(row==current){
            // Release the running worker before starting the next PDF. The batch stays live.
            row.Update(Phase.Removing);
            TerminateWorker();
            return;
        }
        rows.Remove(row);
        RefreshQueue();
    }
    // Reopen saved PDFs after updating the app without translating the source again.
    void ShowSaved(string[] files){
        if(files.Length<2||!files.All(f=>f.EndsWith(".pdf",StringComparison.OrdinalIgnoreCase)&&File.Exists(f)))return;
        if(!Load(new[]{files[0]}))return;
        var row=rows[0];
        row.Results.AddRange(files.Skip(1).Select(f=>Path.GetFullPath(f)));
        row.Summary="已保存 "+row.Results.Count+" 份译文";
        row.Update(Phase.Done);
        finished=true;
        RefreshQueue();
    }
    void OpenResults(List<string> output,Button anchor){
        if(output.Count==1){ShowPath(output[0]);return;}
        var menu=new ContextMenu {PlacementTarget=anchor,Placement=System.Windows.Controls.Primitives.PlacementMode.Top};
        foreach(string p in output){
            string path=p;
            var item=new MenuItem {Header=new TextBlock{Text=Path.GetFileName(path),MaxWidth=600,TextTrimming=TextTrimming.CharacterEllipsis},ToolTip=path,Padding=new Thickness(8)};
            item.Click+=delegate{ShowPath(path);};
            menu.Items.Add(item);
        }
        menu.IsOpen=true;
    }
    void ShowPath(string path){
        try{if(!Directory.Exists(path)&&!File.Exists(path))throw new IOException();
            Process.Start(new ProcessStartInfo(path){UseShellExecute=true});}
        catch{MessageBox.Show(win,"无法打开，请检查路径。\n"+path,"译页");}
    }
    static string Quote(string p){return "\""+p+"\"";}
    // The venv launcher starts a second process. Assign it to a job so cancellation also stops that child.
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode)]static extern IntPtr CreateJobObject(IntPtr attrs,string name);
    [DllImport("kernel32.dll")]static extern bool AssignProcessToJobObject(IntPtr job,IntPtr process);
    [DllImport("kernel32.dll")]static extern bool TerminateJobObject(IntPtr job,uint code);
    [DllImport("kernel32.dll")]static extern bool CloseHandle(IntPtr handle);
    void Cancel(){
        if(!busy||stop)return;
        stop=true;main.IsEnabled=false;
        if(current!=null&&current.State!=Phase.Removing)current.Update(Phase.Stopping);
        RefreshProgress();
        TerminateWorker();
    }
    void TerminateWorker(){
        try{if(job!=IntPtr.Zero&&TerminateJobObject(job,1))return;
            if(active!=null&&!active.HasExited)Process.Start(new ProcessStartInfo("taskkill.exe","/PID "+active.Id+" /T /F"){UseShellExecute=false,CreateNoWindow=true});
        }catch{}
    }
    void Receive(string line,PendingFile row){
        if(stop||row!=current||row.State==Phase.Removing||line==null||!line.StartsWith("DESK "))return;
        Event ev;
        try{ev=new JavaScriptSerializer().Deserialize<Event>(line.Substring(5));}catch{return;}
        if(ev==null)return;
        switch(ev.kind){
            case "progress":
                row.Stage=ev.message;
                row.Progress=Math.Max(row.Progress,Math.Min(100,ev.value));
                break;
            case "retry": row.Retry=ev.message;break;
            case "note": row.Note=ev.message;break;
            case "online_error": row.Error=ev.message;onlineError=true;return;
            case "error": row.Error=ev.message;return;
            case "done":
                if(ev.files!=null&&ev.files.Length>0&&ev.files.All(File.Exists)){
                    row.Summary=ev.message;row.Results.AddRange(ev.files);row.Error="";
                }
                return;
            default:return;
        }
        row.Update(String.IsNullOrEmpty(row.Retry)?Phase.Running:Phase.Waiting);
        RefreshProgress();
    }
    async Task Work(PendingFile row,Opt opt){
        string f=row.FilePath;
        string tmp=Path.Combine(Path.GetTempPath(),"PdfDesk-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(tmp);
        bool personal=opt.personal&&!opt.offline;
        string flags=" --mode "+opt.mode+(opt.ocr?"":" --no-ocr")+(opt.offline?" --offline":personal?" --channel personal":"");
        var info=new ProcessStartInfo(python,"-I -X utf8 -u "+Quote(Path.Combine(root,"worker.py"))+" "+Quote(f)+flags+" --temp "+Quote(tmp)){
            WorkingDirectory=root,CreateNoWindow=true,UseShellExecute=false,RedirectStandardOutput=true,RedirectStandardError=true,RedirectStandardInput=personal,StandardOutputEncoding=Encoding.UTF8
        };
        info.EnvironmentVariables["OMP_NUM_THREADS"]="3";
        info.EnvironmentVariables["OPENBLAS_NUM_THREADS"]="2";
        info.EnvironmentVariables["TEMP"]=tmp;
        info.EnvironmentVariables["TMP"]=tmp;
        using(var p=new Process{StartInfo=info}){
            try{
                active=p;job=CreateJobObject(IntPtr.Zero,null);
                p.Start();
                if(job!=IntPtr.Zero&&!AssignProcessToJobObject(job,p.Handle)){CloseHandle(job);job=IntPtr.Zero;}
                p.ErrorDataReceived+=delegate{};p.BeginErrorReadLine();
                if(personal){
                    // A private pipe keeps the API key out of the process command line.
                    using(var input=p.StandardInput){input.WriteLine(apiKey);}
                }
                string line;
                while((line=await p.StandardOutput.ReadLineAsync())!=null)Receive(line,row);
                await Task.Run(()=>p.WaitForExit());
            }finally{
                if(job!=IntPtr.Zero){CloseHandle(job);job=IntPtr.Zero;}active=null;
                try{Directory.Delete(tmp,true);}catch{}
            }
        }
    }
    async void Run(){
        if(busy||rows.Count==0)return;
        if(offline.IsChecked!=true&&direct&&String.IsNullOrEmpty(apiKey)){
            ChooseChannel();
            if(direct&&String.IsNullOrEmpty(apiKey))return;
        }
        var opt=Settings();
        stop=finished=onlineError=false;busy=true;
        options.IsEnabled=false;
        main.Content="停止翻译";main.Background=Brush("#456079");
        queueTitle.Foreground=Brush("#087062");
        foot.Text="点「移除」只停止对应文件，底部「停止翻译」会停止整批。";
        foreach(var row in rows)row.Prepare();
        queueScroll.ScrollToTop();
        // Keep stable identities even when earlier or later rows are removed during an await.
        foreach(var row in rows.ToArray()){
            if(stop)break;
            if(!rows.Contains(row))continue;
            current=row;
            row.Update(Phase.Running);
            RefreshQueue();
            var item=queueList.ItemContainerGenerator.ContainerFromItem(row) as FrameworkElement;
            if(item!=null)item.BringIntoView();
            try{
                if(!File.Exists(python))row.Error="未找到翻译环境，请在项目目录运行 setup.cmd。";
                else await Work(row,opt);
            }catch(Exception ex){row.Error="无法启动翻译进程。"+ex.Message;}
            current=null;
            if(row.State==Phase.Removing){
                rows.Remove(row);
                onlineError=false;
                continue;
            }
            if(row.Results.Count>0){row.Progress=100;row.Update(Phase.Done);}
            else row.Update(stop?Phase.Stopped:Phase.Failed);
            if(onlineError)break;
        }
        foreach(var row in rows.Where(r=>r.State==Phase.Queued))row.Update(Phase.Skipped);
        busy=false;finished=true;main.IsEnabled=true;
        if(closeAfter){win.Close();return;}
        options.IsEnabled=true;main.Background=Brush("#096F63");
        RefreshQueue();
    }
    [STAThread] public static void Main(string[] args){
        try{
            var app=new Application();
            var d=new Desk(args);
            app.Run(d.win);
        }catch(Exception ex){MessageBox.Show("译页无法启动。\n"+ex.GetBaseException().Message,"译页");}
    }
}
