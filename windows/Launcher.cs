using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using System.Reflection;

[assembly: AssemblyTitle("課讀")]
[assembly: AssemblyVersion("0.9.2.0")]
internal static class Launcher
{
    [STAThread]
    static int Main(string[] args)
    {
        var path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"runtime");
        bool check = args.Length==1 && args[0]=="--check";
        try
        {
            var proc = new ProcessStartInfo(Path.Combine(path,"pythonw.exe"),
                check ? "-X utf8 -B -m windows_tw --check" : "-X utf8 -B -m windows_tw --panel");
            proc.UseShellExecute=false;
            proc.CreateNoWindow=true;
            proc.WorkingDirectory=path;
            using(var child = Process.Start(proc))
            {
                if(check) child.WaitForExit();
                else if(!child.WaitForExit(900)) return 0;
                if(child.ExitCode==0) return 0;
            }
        }
        catch(Exception) {}
        if(!check) MessageBox.Show("無法啟動。請把 ZIP 完整解壓縮到本機資料夾，再開啟 Kedu.exe。","課讀");
        return 1;
    }
}
