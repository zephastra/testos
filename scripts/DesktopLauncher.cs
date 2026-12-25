using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Text.RegularExpressions;

// Keep the stdio channel attached. Only the approved local link protocol is exposed.
class DesktopLauncher {
    [STAThread]
    static int Main(string[] args) {
        try {
            if (args.Length!=2 || !Path.IsPathRooted(args[0]) || args[0].Contains("\"")
                || !Regex.IsMatch(args[1], @"^[0-9a-f]{64}\z")) return 2;
            string root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            string link = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs),"TestOS.lnk");
            if (!File.Exists(link)) return 3;
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            string target = shell.CreateShortcut(link).TargetPath;
            string build = Path.GetFileName(Path.GetDirectoryName(target));
            if (!Regex.IsMatch(build, @"^TestOS-Local-[0-9]+\z") ||
                !String.Equals(Path.Combine(root,build,"TestOS.exe"),target,StringComparison.OrdinalIgnoreCase)) return 3;
            string program = root;
            foreach (string part in new[]{build,"runtime","python.exe"}) {
                program = Path.Combine(program,part);
                if ((File.GetAttributes(program) & FileAttributes.ReparsePoint)!=0) return 3;
            }
            string project = Path.GetFullPath(args[0]).TrimEnd('\\');
            var start = new ProcessStartInfo(program,
                "-I -B -m testos_cli.main agent-link-serve \""+project+"\" "+args[1]);
            start.UseShellExecute=false;
            using (var child=Process.Start(start)) {
                child.WaitForExit();
                return child.ExitCode;
            }
        } catch (Exception) {
            Console.Error.WriteLine("TestOS connection unavailable. Check the Start menu installation.");
            return 1;
        }
    }
}
