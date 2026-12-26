using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

class DesktopSetup {
    const string Build = "BUILD_ID";
    const string Registration = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\TestOS";
    const string Manifest = ".testos-package";
    const string Manager = "TestOS-Manage.exe";
    static readonly string[] Required = {
        "TestOS.exe",@"runtime\python.exe",@"runtime\python312.dll",
        @"modules\testos_cli\project_suite.py"
    };
    static readonly string Self = Assembly.GetExecutingAssembly().Location;
    static string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","TestOS");
    static string menu = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
    static bool verify = false;
    const string Connector = "TestOS-MCP.exe";
    static bool OwnConnector(string file) {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("connector"))
            return File.Exists(file) && HashFile(file)==Hash(stream);
    }
    static void PutConnector() {
        string file = Child(root,Connector);
        if (OwnConnector(file)) return;
        string stamp = Child(root,Connector+".sha256");
        if (File.Exists(file) && (!File.Exists(stamp) || File.ReadAllText(stamp)!=HashFile(file)))
            throw new IOException("连接器已变更，保留原文件，停止更新。");
        string tmp = Child(root,Path.GetRandomFileName());
        try {
            using (var input=Assembly.GetExecutingAssembly().GetManifestResourceStream("connector"))
            using (var output=new FileStream(tmp,FileMode.CreateNew)) input.CopyTo(output);
            Atomic(tmp,file);
            File.WriteAllText(tmp,HashFile(file));
            Atomic(tmp,stamp);
        } finally { File.Delete(tmp); }
    }

    static string Hash(Stream stream) {
        using (var sha = new SHA256Cng())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","");
    }
    static string HashFile(string path) {
        using (var input = File.OpenRead(path)) return Hash(input);
    }
    static bool Same(string a, string b) {
        return String.Equals(a,b,StringComparison.OrdinalIgnoreCase);
    }
    static bool VersionName(string name) {
        return Regex.IsMatch(name, @"^TestOS-Local-[0-9]+\z");
    }
    static void NoLink(string path) {
        if ((File.Exists(path) || Directory.Exists(path)) &&
            (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("检测到链接，已停止操作。");
    }
    // Each recorded path is relative to a specific release. Never walk into other trees.
    static string Child(string dir, string relative) {
        NoLink(dir);
        foreach (string part in relative.Replace('/','\\').Split('\\')) {
            if (String.IsNullOrWhiteSpace(part) || part.EndsWith(".") || part.EndsWith(" ") ||
                part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
                throw new InvalidDataException("版本文件路径无效。");
            dir = Path.Combine(dir,part);
            NoLink(dir);
        }
        return dir;
    }
    static string Link(string title) { return Child(menu, title+".lnk"); }
    static string Target(string file) {
        if (!File.Exists(file)) return "";
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        return shell.CreateShortcut(file).TargetPath;
    }
    static string VersionOf(string file) {
        if (String.IsNullOrEmpty(file) || !Path.IsPathRooted(file)) return "";
        string parent = Path.GetDirectoryName(file);
        if (String.IsNullOrEmpty(parent)) return "";
        string name = Path.GetFileName(parent);
        return VersionName(name) && Same(file,Path.Combine(root,name,"TestOS.exe")) ? name : "";
    }
    static void Atomic(string temp, string file) {
        if (File.Exists(file)) File.Replace(temp,file,null);
        else File.Move(temp,file);
    }
    static void Shortcut(string file, string exe, string args) {
        string temp = Child(menu, "TestOS-"+Guid.NewGuid().ToString("N")+".lnk");
        try {
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic link = shell.CreateShortcut(temp);
            link.TargetPath = exe;
            link.Arguments = args;
            link.WorkingDirectory = Path.GetDirectoryName(exe);
            link.Save();
            if (!Same(Target(temp),exe)) throw new IOException("快捷方式校验失败。");
            Atomic(temp,file);
        } finally { File.Delete(temp); }
    }
    static void CheckLinks() {
        foreach (string title in new[]{"TestOS","TestOS Previous"}) {
            string path = Link(title);
            if (File.Exists(path) && VersionOf(Target(path))=="")
                throw new IOException("同名开始菜单项属于其他程序，未覆盖。");
        }
        string review = Link("TestOS Review");
        if (File.Exists(review)) {
            string target = Target(review);
            if (String.IsNullOrEmpty(target) || !Path.IsPathRooted(target) ||
                !Same(Path.GetFileName(target),"TestOS-Review.cmd") ||
                VersionOf(Path.Combine(Path.GetDirectoryName(target),"TestOS.exe"))=="")
                throw new IOException("开始菜单中的审核入口属于其他程序，未覆盖。");
        }
        string rollback = Link("TestOS Rollback");
        if (File.Exists(rollback) && !Same(Target(rollback),Child(root,Manager)))
            throw new IOException("回退快捷方式冲突，未覆盖。");
    }

    static Dictionary<string,string> Inventory(string dir) {
        var files = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach (string row in File.ReadAllLines(Child(dir,Manifest))) {
            if (!Regex.IsMatch(row,@"^[A-F0-9]{64} .+")) throw new InvalidDataException(Manifest);
            string relative = row.Substring(65);
            Child(dir,relative);
            files.Add(relative,row.Substring(0,64));
        }
        foreach (string name in Required)
            if (!files.ContainsKey(name)) throw new InvalidDataException(name);
        // Old installations keep their original layout for rollback and removal.
        string prefix = files.ContainsKey(@"resources\bridge.py") ? @"resources\" : "";
        foreach (string item in new[]{"bridge.py","local_models.py","cloud.py","testos_cli.agent_hook.py","node-catalog.json"})
            if (!files.ContainsKey(prefix+item)) throw new InvalidDataException(item);
        return files;
    }
    static void CheckVersion(string dir) {
        foreach (var file in Inventory(dir)) {
            string path = Child(dir,file.Key);
            if (!File.Exists(path) || HashFile(path) != file.Value)
                throw new IOException("安装文件缺失或已变更，未切换版本。\n"+file.Key);
        }
    }
    static void Register(string exe) {
        if (verify) return;
        using (var key = Registry.CurrentUser.CreateSubKey(Registration)) {
            key.SetValue("DisplayName","TestOS");
            string version = Child(Path.GetDirectoryName(exe),"version.txt");
            key.SetValue("DisplayVersion", File.Exists(version) ? File.ReadAllText(version).Trim() : VersionOf(exe).Substring("TestOS-Local-".Length));
            key.SetValue("InstallLocation",root);
            key.SetValue("DisplayIcon",exe);
            key.SetValue("UninstallString","\""+Child(root,Manager)+"\" --uninstall");
            key.SetValue("NoModify",1,RegistryValueKind.DWord);
            key.SetValue("NoRepair",1,RegistryValueKind.DWord);
        }
    }
    static void Activate(string exe) {
        CheckLinks();
        if (!File.Exists(exe) || VersionOf(exe)=="") throw new IOException("版本不可用。");
        string current = Link("TestOS"), previous = Link("TestOS Previous");
        string prior = Target(current);
        if (File.Exists(prior) && !Same(prior,exe)) {
            Shortcut(previous,prior,"");
            Shortcut(Link("TestOS Rollback"),Child(root,Manager),"--rollback");
        }
        string review = Child(Path.GetDirectoryName(exe),"TestOS-Review.cmd");
        if (File.Exists(review)) Shortcut(Link("TestOS Review"),review,"");
        else if (File.Exists(Link("TestOS Review"))) File.Delete(Link("TestOS Review"));
        Shortcut(current,exe,"");
        Register(exe);
    }
    static void Rollback() {
        CheckLinks();
        string previous = Target(Link("TestOS Previous"));
        if (!File.Exists(previous) || Same(previous,Target(Link("TestOS"))))
            throw new IOException("没有可恢复的上一版本。");
        string dir = Child(root,VersionOf(previous));
        CheckVersion(dir);
        Activate(previous);
    }
    static void EnsureClosed() {
        foreach (var process in Process.GetProcessesByName("TestOS")) {
            using (process) {
                try {
                    if (VersionOf(process.MainModule.FileName)!="")
                        throw new IOException("请先关闭已安装的 TestOS，再重试。");
                } catch (InvalidOperationException) { }
                catch (System.ComponentModel.Win32Exception) { }
            }
        }
    }
    // Delete only byte-identical installed files. Preserve edited examples, user files,
    // versions without ownership records and all settings outside Programs\TestOS.
    static bool Uninstall() {
        NoLink(root);
        EnsureClosed();
        CheckLinks();
        var owned = new Dictionary<string,Dictionary<string,string>>();
        foreach (string dir in Directory.GetDirectories(root,"TestOS-Local-*")) {
            if (!VersionName(Path.GetFileName(dir))) continue;
            NoLink(dir);
            if (File.Exists(Child(dir,Manifest))) owned.Add(dir,Inventory(dir));
        }
        foreach (var item in owned) {
            var folders = new HashSet<string>();
            foreach (var file in item.Value) {
                string path = Child(item.Key,file.Key);
                if (File.Exists(path) && HashFile(path)==file.Value) File.Delete(path);
                string folder = Path.GetDirectoryName(path);
                while (!Same(folder,item.Key)) {
                    folders.Add(folder);
                    folder = Path.GetDirectoryName(folder);
                }
            }
            foreach (string folder in folders.OrderByDescending(f=>f.Length))
                if (Directory.Exists(folder) && !Directory.EnumerateFileSystemEntries(folder).Any())
                    Directory.Delete(folder);
            File.Delete(Child(item.Key,Manifest));
            if (!Directory.EnumerateFileSystemEntries(item.Key).Any()) Directory.Delete(item.Key);
        }
        foreach (string name in new[]{"TestOS","TestOS Previous","TestOS Rollback","TestOS Review"}) File.Delete(Link(name));
        string connector = Child(root,Connector);
        if (OwnConnector(connector)) {
            string stamp = Child(root,Connector+".sha256");
            if (File.Exists(stamp) && File.ReadAllText(stamp)==HashFile(connector)) File.Delete(stamp);
            File.Delete(connector);
        }
        File.Delete(Child(root,Manager));
        if (!verify) Registry.CurrentUser.DeleteSubKey(Registration,false);
        if (Directory.EnumerateFileSystemEntries(root).Any()) return true;
        Directory.Delete(root);
        return false;
    }

#if !MANAGER
    static string Install(string build, string priorZip=null) {
        NoLink(root);
        NoLink(menu);
        Directory.CreateDirectory(root);
        Directory.CreateDirectory(menu);
        CheckLinks();
        string version = Child(root,build);
        string exe = Child(version,"TestOS.exe");
        string manager = Child(root,Manager);
        string stage = Child(root,Path.GetRandomFileName());
        Directory.CreateDirectory(stage);
        try {
            var files = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            using (Stream data = priorZip!=null ? File.OpenRead(priorZip) : Assembly.GetExecutingAssembly().GetManifestResourceStream("package"))
            using (var zip = new ZipArchive(data,ZipArchiveMode.Read)) {
                foreach (var entry in zip.Entries) {
                    if (entry.Name.Length==0) continue;
                    string relative = entry.FullName.Replace('/','\\');
                    if (priorZip==null && new[]{"example","mutation-example","project-example"}.Contains(relative.Split('\\')[0],StringComparer.OrdinalIgnoreCase))
                        throw new InvalidDataException("Unexpected developer fixture");
                    string dest = Child(stage,relative);
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    entry.ExtractToFile(dest);
                    files.Add(relative,HashFile(dest));
                }
            }
            File.WriteAllLines(Child(stage,Manifest),files.Select(pair=>pair.Value+" "+pair.Key));
            CheckVersion(stage);
            if (Directory.Exists(version)) {
                CheckVersion(version);
                if (!Same(HashFile(Child(stage,Manifest)),HashFile(Child(version,Manifest))))
                    throw new IOException("版本编号相同但内容不同，已停止安装。");
            } else {
                Directory.Move(stage,version);
            }
            if (priorZip==null) PutConnector();
            string tmp = Child(root,"manager-"+Guid.NewGuid().ToString("N")+".tmp");
            try {
                using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("manager"))
                using (var output = File.Create(tmp)) input.CopyTo(output);
                Atomic(tmp,manager);
            } finally { File.Delete(tmp); }
            Activate(exe);
            return exe;
        } finally {
            // Only a freshly created, private extraction scratch directory.
            if (Directory.Exists(stage)) Directory.Delete(stage,true);
        }
    }
    static int Verify(string priorZip=null) {
        verify = true;
        string scratch = Path.Combine(Path.GetTempPath(),"tos-"+Path.GetRandomFileName());
        root = Path.Combine(scratch,"versions");
        menu = Path.Combine(scratch,"menu");
        try {
            string prior = Install("TestOS-Local-0",priorZip);
            string priorHash = HashFile(prior);
            string latest = Install(Build);
            foreach (string sample in new[] {"example", "mutation-example", "project-example"}) {
                if (Directory.Exists(Child(Path.GetDirectoryName(latest), sample))) return 11;
            }
            Install(Build);
            if (!Same(Target(Link("TestOS Previous")),prior) || !Same(Target(Link("TestOS")),latest)) return 2;
            Rollback();
            if (!Same(Target(Link("TestOS")),prior) || !Same(Target(Link("TestOS Previous")),latest)) return 3;
            Rollback();
            if (!Same(Target(Link("TestOS")),latest)) return 4;
            if (!Same(Target(Link("TestOS Review")),Child(Path.GetDirectoryName(latest),"TestOS-Review.cmd"))) return 10;
            if (!OwnConnector(Child(root,Connector)) || HashFile(prior)!=priorHash ||
                !File.Exists(Child(Path.GetDirectoryName(latest),"version.txt"))) return 9;
            string edited = Path.Combine(Path.GetDirectoryName(prior),"version.txt");
            File.AppendAllText(edited,"# test marker");
            try { Rollback(); return 5; } catch(IOException) { }
            if (!Same(Target(Link("TestOS")),latest)) return 6;
            string note = Child(root,"notes.txt");
            File.WriteAllText(note,"preserve");
            if (!Uninstall() || File.Exists(Link("TestOS Review")) || File.Exists(prior) || File.Exists(latest) || !File.Exists(edited) ||
                File.ReadAllText(note)!="preserve" || Directory.EnumerateFiles(menu).Any()) return 7;
            return 0;
        } finally {
            if (Directory.Exists(scratch)) Directory.Delete(scratch,true);
        }
    }
#endif
    static bool Confirm(string message) {
        return MessageBox.Show(message,"TestOS",MessageBoxButtons.OKCancel,MessageBoxIcon.Question,
            MessageBoxDefaultButton.Button2)==DialogResult.OK;
    }
    [STAThread]
    static int Main(string[] args) {
        // Respect extended paths on supported .NET Framework builds. Keep staging
        // paths short also for older ZIP and shortcut APIs.
        AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
        AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
        try {
#if MANAGER
            if (args.Length!=1 && !(args.Length==2 && args[0]=="--rollback")) return 8;
            if (args[0]=="--uninstall" && Same(Self,Path.Combine(root,Manager))) {
                // Windows locks the running binary. Run a small temporary copy so the
                // installed manager can also be removed. Confirmation happens in the copy.
                string copy = Path.Combine(Path.GetTempPath(),"TestOS-Remove-"+Guid.NewGuid().ToString("N")+".exe");
                File.Copy(Self,copy);
                Process.Start(new ProcessStartInfo(copy,"--uninstall") {UseShellExecute=false});
                return 0;
            }
#else
            if (args.Length==1 && args[0]=="--verify") return Verify();
            if (args.Length==2 && args[0]=="--verify-upgrade") return Verify(args[1]);
#endif
            bool restart = args.Length==2 && (args[0]=="--upgrade" || args[0]=="--rollback");
            if (restart) {
                int pid = Int32.Parse(args[1]);
                try {
                    using (var parent=Process.GetProcessById(pid)) {
                        if (VersionOf(parent.MainModule.FileName)=="" || !parent.WaitForExit(30000))
                            throw new IOException("请退出 TestOS 后重试。");
                    }
                } catch (ArgumentException) { }
            }
            using (var mutex = new Mutex(false,@"Local\TestOS-setup")) {
                if (!mutex.WaitOne(0)) throw new IOException("已有安装或维护任务正在运行。");
                try {
#if MANAGER
                    if (args[0]=="--rollback") {
                        if (!restart && !Confirm("将上一版本设为默认版本？\n仅切换程序，个人配置和报告不会回滚。")) return 0;
                        EnsureClosed();
                        Rollback();
                        if (restart) { Process.Start(Target(Link("TestOS"))); return 0; }
                        MessageBox.Show("已切换默认版本。通过开始菜单打开 TestOS。","TestOS");
                    } else if (args[0]=="--uninstall") {
                        if (!Confirm("卸载 TestOS 的已管理版本？\n个人设置、项目、历史报告和修改过的文件将保留。\n"+root)) return 0;
                        bool remaining = Uninstall();
                        MessageBox.Show("已卸载 TestOS，保留个人数据。"+(remaining?"\n另有变更文件或旧版本保留在 "+root:""),"TestOS");
                    } else return 8;
#else
                    if (args.Length!=0 && !restart) return 8;
                    if (!restart && !Confirm("为当前用户安装或更新 TestOS？\n"+root+"\n保留旧版本和个人设置。需要 Microsoft Edge WebView2。")) return 0;
                    EnsureClosed();
                    string active = Install(Build);
                    if (restart) { Process.Start(active); return 0; }
                    MessageBox.Show("安装完成。请从开始菜单打开 TestOS。"+
                        (File.Exists(Link("TestOS Rollback"))?"\nTestOS Previous 打开上一版，TestOS Rollback 切换默认版本。":""),"TestOS");
#endif
                    return 0;
                } finally { mutex.ReleaseMutex(); }
            }
        } catch(Exception e) {
            if (!verify) MessageBox.Show(e.Message,"TestOS · 操作未完成");
            else Console.Error.WriteLine(e);
            return 1;
        }
    }
}
