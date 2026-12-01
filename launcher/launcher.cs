using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string pythonw = Path.Combine(root, Path.Combine("runtime", Path.Combine("python", "pythonw.exe")));
        string mainPy = Path.Combine(root, Path.Combine("app", "main.py"));
        string setupPs1 = Path.Combine(root, "setup.ps1");

        if (!File.Exists(mainPy))
        {
            MessageBox.Show(
                "File dell'applicazione non trovati.\n\nEstrai l'intero archivio prima di avviare noScribeLive.exe.",
                "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        if (!File.Exists(pythonw))
        {
            if (!File.Exists(setupPs1))
            {
                MessageBox.Show(
                    "Runtime Python assente e setup.ps1 non trovato.\n\nScarica il pacchetto completo dalla pagina Releases.",
                    "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }

            Process setup;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = "powershell.exe";
                psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + setupPs1 + "\"";
                psi.WorkingDirectory = root;
                psi.UseShellExecute = true;
                setup = Process.Start(psi);
            }
            catch (Exception exc)
            {
                MessageBox.Show(
                    "Impossibile avviare la prima configurazione:\n" + exc.Message,
                    "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }

            setup.WaitForExit();
            if (setup.ExitCode != 0 || !File.Exists(pythonw))
            {
                MessageBox.Show(
                    "Prima configurazione non riuscita (codice " + setup.ExitCode + ").\n\n" +
                    "Controlla la connessione a Internet e riprova; i dettagli sono nella finestra di setup.",
                    "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }

        try
        {
            ProcessStartInfo run = new ProcessStartInfo();
            run.FileName = pythonw;
            run.Arguments = "\"" + mainPy + "\"";
            run.WorkingDirectory = root;
            run.UseShellExecute = false;
            run.CreateNoWindow = true;
            run.EnvironmentVariables["HF_HOME"] = Path.Combine(root, "models");
            run.EnvironmentVariables["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1";
            run.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
            Process.Start(run);
        }
        catch (Exception exc)
        {
            MessageBox.Show(
                "Impossibile avviare l'applicazione:\n" + exc.Message,
                "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        return 0;
    }
}
