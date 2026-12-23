using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

class Flow {
    const BindingFlags bf=BindingFlags.NonPublic|BindingFlags.Instance;
    static object d;
    static Type t;
    static Window win;
    static string path;
    static void Must(bool ok,string s){if(!ok)throw new Exception(s);}
    static T Field<T>(string s){return (T)t.GetField(s,bf).GetValue(d);}
    static void Wait(Func<bool> test,string name){
        var limit=Stopwatch.StartNew();
        while(!test()){
            if(limit.Elapsed.TotalSeconds>10)throw new Exception("timeout "+name);
            Dispatcher.CurrentDispatcher.Invoke(DispatcherPriority.Background,new Action(delegate{}));
            Thread.Sleep(12);
        }
    }
    static ItemsControl list;
    static T Prop<T>(int i,string key){var r=list.Items[i];return (T)r.GetType().GetProperty(key).GetValue(r,null);}
    static string State(int i){return Prop<object>(i,"State").ToString();}
    static Button Find(DependencyObject root,string name){
        if(root==null)return null;
        if(root is Button&&((Button)root).Name==name)return (Button)root;
        for(int j=0;j<VisualTreeHelper.GetChildrenCount(root);j++){
            var b=Find(VisualTreeHelper.GetChild(root,j),name);
            if(b!=null)return b;
        }
        return null;
    }
    static Button Btn(int i,string name="RemoveFile"){
        var b=Find(list.ItemContainerGenerator.ContainerFromIndex(i),name);
        Must(b!=null,"missing "+name+" "+i);
        return b;
    }
    static Point Pos(int i){return Btn(i).TranslatePoint(new Point(0,0), (FrameworkElement)win.Content);}
    static void Layout(){
        var e=(FrameworkElement)win.Content;
        e.Measure(new Size(802,705));
        e.Arrange(new Rect(0,0,802,705));
        e.UpdateLayout();
    }
    static void Snapshot(string file){
        var element=(FrameworkElement)win.Content;
        element.Measure(new Size(802,705));
        element.Arrange(new Rect(0,0,802,705));
        element.UpdateLayout();
        var bmp=new RenderTargetBitmap(802,705,96,96,PixelFormats.Pbgra32);
        var bg=new DrawingVisual();
        using(var g=bg.RenderOpen()){g.DrawRectangle(win.Background,null,new Rect(0,0,802,705));}
        bmp.Render(bg);bmp.Render(element);
        var enc=new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using(var f=File.Create(Path.Combine(path,file+".png")))enc.Save(f);
    }
    static void Click(Button b){Must(b.IsEnabled&&b.Visibility==Visibility.Visible,"disabled button "+b.Name);b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent,b));}
    static bool Running(int pid){try{using(var p=Process.GetProcessById(pid))return !p.HasExited;}catch(ArgumentException){return false;}}
    [STAThread]public static int Main(string[] args){
        try{
        var ap=new Application();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
        path=AppDomain.CurrentDomain.BaseDirectory;
        t=Assembly.LoadFrom(Path.Combine(path,"PdfDesk.exe")).GetType("Desk",true);
        d=Activator.CreateInstance(t,bf,null,new object[]{new string[0]},null);
        t.GetField("python",BindingFlags.NonPublic|BindingFlags.Static).SetValue(null,args[0]);
        win=Field<Window>("win");
        var main=Field<Button>("main");var next=Field<Button>("next");var clear=Field<Button>("clearAll");var title=Field<TextBlock>("queueTitle");
        var offline=Field<CheckBox>("offline");offline.IsChecked=true;
        list=Field<ItemsControl>("queueList");
        var files=Directory.GetFiles(path,"0*.pdf");Array.Sort(files);
        Must(files.Length==6,"fixtures");
        var f1=files[0];var f2=files[1];var f3=files[2];var f4=files[3];
        var batch=new[]{f1,f2,f3};
        var runs=Path.Combine(path,"runs.txt");
        Action<string,string[]> load=delegate(string mode,string[] ff){
            File.WriteAllText(Path.Combine(path,"mode.txt"),mode);
            File.WriteAllText(runs,"");
            t.GetMethod("Load",bf).Invoke(d,new object[]{ff});
            Layout();
        };
        Action start=delegate{
            Click(main);
            Must(Field<bool>("busy")&&next.Visibility==Visibility.Collapsed,"running controls");
            Layout();
        };
        Action idle=delegate{
            Wait(()=>!Field<bool>("busy"),"idle");
            Layout();
            Must(Field<Process>("active")==null&&Field<IntPtr>("job")==IntPtr.Zero,"worker closed");
        };
        Action initial=delegate{
            Must(!Field<bool>("busy")&&!Field<bool>("finished")&&Field<Border>("zone").Visibility==Visibility.Visible,"initial");
            Must(Field<StackPanel>("options").IsEnabled&&main.IsEnabled&&offline.IsChecked==true,"restored");
            Must(list.Items.Count==0&&Field<Border>("queue").Visibility==Visibility.Collapsed,"queue cleared");
            Must(next.Visibility==Visibility.Collapsed&&Field<Button>("second").Visibility==Visibility.Collapsed,"controls hidden");
            Must(File.Exists(f1)&&File.Exists(f2)&&File.Exists(Path.Combine(path,"result_02.pdf")),"files untouched");
        };
        Func<int,int> progress=delegate(int i){
            Wait(()=>Prop<int>(i,"Progress")==26,"running row "+i);
            int child=int.Parse(File.ReadAllText(Path.Combine(path,"child.txt")));
            Must(Running(child),"child not started");
            Layout();return child;
        };
        initial();
        load("all",new[]{f1,f2,f3,f4});var fourX=Pos(3);start();idle();
        Must(Pos(3)==fourX,"four rows stable");
        Click(clear);initial();
        load("middle",new[]{f1,f2,f3,f4,f4});
        Must(list.Items.Count==4,"dedupe");Click(Btn(3));Layout();
        Must(list.Items.Count==3,"pending removal");
        Snapshot("pending");
        var first=Btn(0);var second=Btn(1);var third=Btn(2);
        Point p0=Pos(0),p1=Pos(1),p2=Pos(2);
        Action same=delegate{
            Must(first==Btn(0)&&second==Btn(1)&&third==Btn(2),"same buttons");
            Must(p0==Pos(0)&&p1==Pos(1)&&p2==Pos(2),"position change "+p0+"/"+Pos(0)+" "+p1+"/"+Pos(1)+" "+p2+"/"+Pos(2));
        };
        start();int pid=progress(1);
        Must(State(0)=="Done"&&State(1)=="Running"&&State(2)=="Queued","mixed states");
        Must(Btn(0,"ViewFile").Visibility==Visibility.Visible,"open earlier translation");
        Snapshot("progress");same();
        Console.WriteLine("PASS running positions "+p0+" "+p1+" "+p2);
        Click(Btn(0));Layout();Must(list.Items.Count==2&&State(0)=="Running"&&Running(pid),"remove completed while translating");
        Click(Btn(0));idle();Wait(()=>!Running(pid),"child cancel");
        Must(list.Items.Count==1&&State(0)=="Done"&&Prop<string>(0,"FilePath")==f3&&next.Visibility==Visibility.Visible,"continued third");
        Must(main.Content.ToString().Contains("(2)"),"results after removing complete");
        Click(Btn(0));initial();
        Console.WriteLine("PASS remove previous and active, keep next");
        load("holdfirst",new[]{f1,f2,f3,f4});start();pid=progress(0);
        Snapshot("four");
        Click(Btn(1));Layout();Must(list.Items.Count==3&&Running(pid)&&State(0)=="Running","remove queued");
        Click(Btn(0));idle();Wait(()=>!Running(pid),"child cancel");
        Must(String.Join(",",File.ReadAllLines(runs))=="02,04,05","skipped a queued row");
        Must(list.Items.Count==2&&State(0)=="Done"&&State(1)=="Done","completed later rows");
        Click(clear);initial();
        Console.WriteLine("PASS skip queued only, continue after active");
        load("all",batch);first=Btn(0);second=Btn(1);third=Btn(2);start();idle();
        Snapshot("done");same();
        Must(title.Text=="翻译完成"&&main.Content.ToString().Contains("(6)")&&next.Visibility==Visibility.Visible,"completed batch");
        Click(Btn(1));Layout();
        Must(main.Content.ToString().Contains("(4)")&&list.Items.Count==2,"prune output");
        Click(Btn(0));Layout();Click(Btn(0));initial();
        Console.WriteLine("PASS done positions, results, final reset");
        foreach(var mode in new[]{"normal","retry","stop","instant"}){
            load(mode,new[]{f1});start();pid=0;
            if(mode!="instant"){
                pid=progress(0);
                if(mode=="retry"){Wait(()=>State(0)=="Waiting","waiting");Snapshot("waiting");}
                if(mode=="normal")Snapshot("single");
            }
            Click(mode=="stop"?main:Btn(0));
            idle();
            if(pid!=0)Wait(()=>!Running(pid),mode+" child stop");
            if(mode=="stop"){
                Must(title.Text=="已停止"&&next.Visibility==Visibility.Visible,"standard stop");
                Click(Btn(0));
            }
            initial();
            Console.WriteLine("PASS "+mode);
        }
        load("middle",batch);start();pid=progress(1);Click(main);idle();
        Must(State(0)=="Done"&&State(1)=="Stopped"&&State(2)=="Skipped","batch stop");
        Must(Btn(0,"ViewFile").Visibility==Visibility.Visible,"preserve earlier translations");Click(clear);initial();
        load("network",batch);start();idle();
        Must(State(0)=="Done"&&State(1)=="Failed"&&State(2)=="Skipped","network");
        Snapshot("failed");Click(clear);initial();
        load("error",batch);start();idle();
        Must(State(0)=="Failed"&&State(1)=="Done"&&State(2)=="Done","local error");
        Click(Btn(0));Layout();Must(title.Text=="翻译完成","recompute after deleting failed");Click(clear);initial();
        Console.WriteLine("PASS stop all, connection failure, invalid PDF");
        load("error",new[]{f1});start();idle();
        Must(State(0)=="Failed"&&main.Content.ToString()=="重新翻译","single retry button");
        File.WriteAllText(Path.Combine(path,"mode.txt"),"all");
        start();idle();
        Must(State(0)=="Done","retry works");
        Click(Btn(0));initial();
        Console.WriteLine("PASS retry after failure");
        load("six",files);start();pid=progress(5);
        Snapshot("scroll");
        Click(Btn(5));idle();Click(clear);initial();
        t.GetMethod("ShowSaved",bf).Invoke(d,new object[]{new[]{f2,Path.Combine(path,"result_03.pdf")}});
        Layout();Must(State(0)=="Done"&&next.Visibility==Visibility.Visible,"restore");
        Click(Btn(0));initial();Snapshot("home");
        Console.WriteLine("PASS long list, restore saved, reset");
        return 0;
        }catch(Exception ex){Console.WriteLine(ex.ToString());return 1;}
    }
}
