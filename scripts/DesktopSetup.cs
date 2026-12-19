using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

class DesktopSetup {
    static void Shortcut(string file, string exe) {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link = shell.CreateShortcut(file);
        link.TargetPath = exe;
        link.WorkingDirectory = Path.GetDirectoryName(exe);
        link.Save();
        if (shell.CreateShortcut(file).TargetPath != exe)
            throw new IOException("快捷方式校验失败");
    }

    static string Install(string root, string menu, string build) {
        Directory.CreateDirectory(root);
        Directory.CreateDirectory(menu);
        string version = Path.Combine(root, build);
        string exe = Path.Combine(version, "TestOS.exe");
        if (!Directory.Exists(version)) {
            string stage = Path.Combine(root, Guid.NewGuid().ToString("N"));
            using (var data = Assembly.GetExecutingAssembly().GetManifestResourceStream("package"))
            using (var zip = new ZipArchive(data, ZipArchiveMode.Read))
                zip.ExtractToDirectory(stage);
            foreach (var name in new[]{"TestOS.exe","bridge.py","local_models.py",@"runtime\python.exe"})
                if (!File.Exists(Path.Combine(stage, name))) throw new InvalidDataException(name);
            Directory.Move(stage, version);
        }
        if (!File.Exists(exe)) throw new IOException("版本不完整");
        string current = Path.Combine(menu, "TestOS.lnk");
        if (File.Exists(current)) {
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            if (shell.CreateShortcut(current).TargetPath != exe)
                File.Copy(current, Path.Combine(menu, "TestOS Previous.lnk"), true);
        }
        Shortcut(current, exe);
        return exe;
    }

    [STAThread]
    static int Main(string[] args) {
        bool verify = args.Length == 1 && args[0]=="--verify";
        try {
            string build = "BUILD_ID";
            if (verify) {
                string test = Path.Combine(Path.GetTempPath(),"TestOS-validation-"+Guid.NewGuid().ToString("N"));
                string menu = Path.Combine(test,"menu");
                string prior = Install(test,menu,"prior");
                string latest = Install(test,menu,build);
                Install(test,menu,build);
                dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
                if (shell.CreateShortcut(Path.Combine(menu,"TestOS Previous.lnk")).TargetPath != prior ||
                    !File.Exists(prior) || !File.Exists(latest)) return 2;
                return 0;
            }
            string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","TestOS");
            if (MessageBox.Show("为当前用户安装或更新 TestOS？\n"+root+"\n保留旧版本和个人设置，更新开始菜单快捷方式。", "TestOS", MessageBoxButtons.OKCancel)!=DialogResult.OK) return 0;
            Install(root,Environment.GetFolderPath(Environment.SpecialFolder.Programs),build);
            MessageBox.Show("安装完成。请从开始菜单打开 TestOS。升级后可通过 TestOS Previous 运行上一版。", "TestOS");
            return 0;
        } catch(Exception e) {
            if (!verify) MessageBox.Show(e.Message,"TestOS 安装未完成");
            return 1;
        }
    }
}