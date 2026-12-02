using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Windows.Forms;

static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        string root = AppDomain.CurrentDomain.BaseDirectory;
        string pythonw = Path.Combine(root, Path.Combine("runtime", Path.Combine("python", "pythonw.exe")));
        string mainPy = Path.Combine(root, Path.Combine("app", "main.py"));
        string setupPs1 = Path.Combine(root, "setup.ps1");
        string failedMarker = Path.Combine(root, ".setup-failed");

        if (!File.Exists(mainPy))
        {
            MessageBox.Show(
                "File dell'applicazione non trovati.\n\nEstrai l'intero archivio prima di avviare noScribeLive.exe.",
                "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        bool needSetup = !File.Exists(pythonw) || File.Exists(failedMarker);
        if (needSetup)
        {
            if (!File.Exists(setupPs1))
            {
                MessageBox.Show(
                    "Runtime Python assente e setup.ps1 non trovato.\n\nScarica il pacchetto completo dalla pagina Releases.",
                    "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }

            SetupResult result = RunSetup(root, setupPs1);
            if (result == SetupResult.Cancelled)
            {
                MessageBox.Show(
                    "Prima configurazione annullata.\n\nRiavvia noScribeLive.exe quando vuoi completarla.",
                    "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return 1;
            }
            if (result == SetupResult.Failed)
            {
                return 1;
            }
            if (!File.Exists(pythonw))
            {
                try
                {
                    File.WriteAllText(failedMarker,
                        DateTime.Now.ToString("s") + " - runtime Python non trovato dopo il setup", Encoding.UTF8);
                }
                catch { }
                MessageBox.Show(
                    "Il setup è terminato ma il runtime Python non è presente.\n\n" +
                    "Controlla setup.ps1 o scarica di nuovo il pacchetto.",
                    "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
            try { File.Delete(failedMarker); } catch { }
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

    enum SetupResult { Ok, Cancelled, Failed }

    static SetupResult RunSetup(string root, string setupPs1)
    {
        List<PlanItem> plan;
        string planError;
        if (!QueryPlan(root, setupPs1, out plan, out planError))
        {
            MessageBox.Show(
                "Impossibile preparare la prima configurazione:\n" + planError,
                "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return SetupResult.Failed;
        }
        if (plan.Count == 0)
        {
            MessageBox.Show(
                "Nessun componente da scaricare, ma la configurazione non risulta completa.\n" +
                "Controlla setup.ps1 o scarica di nuovo il pacchetto.",
                "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return SetupResult.Failed;
        }

        long total = 0;
        foreach (PlanItem item in plan) { total += item.Bytes; }

        using (ConsentForm consent = new ConsentForm(plan, total))
        {
            if (consent.ShowDialog() != DialogResult.OK) { return SetupResult.Cancelled; }
        }

        using (ProgressForm progress = new ProgressForm(root, setupPs1))
        {
            progress.ShowDialog();
            if (progress.Cancelled) { return SetupResult.Cancelled; }
            if (progress.ExitCode != 0)
            {
                string detail = progress.LastError;
                if (String.IsNullOrEmpty(detail)) { detail = "codice " + progress.ExitCode; }
                try
                {
                    File.WriteAllText(Path.Combine(root, ".setup-failed"),
                        DateTime.Now.ToString("s") + " - " + detail, Encoding.UTF8);
                }
                catch { }
                MessageBox.Show(
                    "Prima configurazione non riuscita.\n\n" + detail + "\n\n" +
                    "Controlla la connessione a Internet e riavvia noScribeLive.exe per riprovare.",
                    "noScribe Live", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return SetupResult.Failed;
            }
        }
        return SetupResult.Ok;
    }

    static bool QueryPlan(string root, string setupPs1, out List<PlanItem> plan, out string error)
    {
        plan = new List<PlanItem>();
        error = "";
        List<PlanItem> collected = plan;
        try
        {
            ProcessStartInfo psi = NewSetupPsi(setupPs1, "-Plan -Gui");
            using (Process proc = new Process())
            {
                proc.StartInfo = psi;
                StringBuilder err = new StringBuilder();
                proc.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data == null) { return; }
                    if (e.Data.StartsWith("@@PLAN|"))
                    {
                        string[] parts = e.Data.Split(new char[] { '|' }, 3);
                        if (parts.Length == 3)
                        {
                            long bytes = 0;
                            long.TryParse(parts[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out bytes);
                            lock (collected) { collected.Add(new PlanItem(parts[1], bytes)); }
                        }
                    }
                    else if (e.Data.StartsWith("@@ERROR|"))
                    {
                        lock (err) { err.AppendLine(e.Data.Substring(8)); }
                    }
                };
                proc.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data != null) { lock (err) { err.AppendLine(e.Data); } }
                };
                proc.Start();
                proc.BeginOutputReadLine();
                proc.BeginErrorReadLine();
                if (!proc.WaitForExit(60000))
                {
                    try { proc.Kill(); } catch { }
                    error = "timeout durante l'analisi dei componenti";
                    return false;
                }
                proc.WaitForExit();
                if (proc.ExitCode != 0)
                {
                    error = err.ToString().Trim();
                    if (error.Length == 0) { error = "setup.ps1 ha restituito il codice " + proc.ExitCode; }
                    return false;
                }
            }
            return true;
        }
        catch (Exception exc)
        {
            error = exc.Message;
            return false;
        }
    }

    public static ProcessStartInfo NewSetupPsi(string setupPs1, string extraArgs)
    {
        ProcessStartInfo psi = new ProcessStartInfo();
        psi.FileName = "powershell.exe";
        psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + setupPs1 + "\" " + extraArgs;
        psi.WorkingDirectory = Path.GetDirectoryName(setupPs1);
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.RedirectStandardOutput = true;
        psi.RedirectStandardError = true;
        psi.StandardOutputEncoding = Encoding.UTF8;
        psi.StandardErrorEncoding = Encoding.UTF8;
        return psi;
    }

    public static string SizeLabel(long bytes)
    {
        if (bytes >= 1073741824L)
        {
            return String.Format(CultureInfo.CurrentCulture, "{0:N1} GB", bytes / 1073741824.0);
        }
        return String.Format(CultureInfo.CurrentCulture, "{0:N0} MB", bytes / 1048576.0);
    }
}

class PlanItem
{
    public readonly string Label;
    public readonly long Bytes;

    public PlanItem(string label, long bytes)
    {
        Label = label;
        Bytes = bytes;
    }
}

class ConsentForm : Form
{
    public ConsentForm(List<PlanItem> items, long total)
    {
        Text = "Prima configurazione - noScribe Live";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterScreen;
        MaximizeBox = false;
        MinimizeBox = false;
        ClientSize = new Size(560, 400);
        Padding = new Padding(14);

        Label title = new Label();
        title.Text = "Prima configurazione di noScribe Live";
        title.Font = new Font(Font.FontFamily, 12F, FontStyle.Bold);
        title.AutoSize = true;
        title.Location = new Point(14, 12);

        Label intro = new Label();
        intro.Text = "Per funzionare, l'app deve scaricare i componenti elencati qui sotto.\n" +
                     "I file restano sul PC: nessun dato viene inviato a servizi esterni.";
        intro.AutoSize = false;
        intro.Location = new Point(14, 44);
        intro.Size = new Size(532, 38);

        ListView list = new ListView();
        list.View = View.Details;
        list.FullRowSelect = true;
        list.GridLines = true;
        list.HeaderStyle = ColumnHeaderStyle.Nonclickable;
        list.Location = new Point(14, 88);
        list.Size = new Size(532, 190);
        list.Columns.Add("Componente", 400);
        list.Columns.Add("Dimensione", 110, HorizontalAlignment.Right);
        foreach (PlanItem item in items)
        {
            ListViewItem row = new ListViewItem(item.Label);
            row.SubItems.Add(Program.SizeLabel(item.Bytes));
            list.Items.Add(row);
        }

        Label totalLabel = new Label();
        totalLabel.Text = "Totale da scaricare: circa " + Program.SizeLabel(total);
        totalLabel.Font = new Font(Font.FontFamily, 9F, FontStyle.Bold);
        totalLabel.AutoSize = true;
        totalLabel.Location = new Point(14, 288);

        Label note = new Label();
        note.Text = "Serve una connessione Internet. Se annulli, il setup verrà riproposto al prossimo avvio.\n" +
                    "La prima volta può richiedere alcuni minuti.";
        note.AutoSize = false;
        note.Location = new Point(14, 312);
        note.Size = new Size(532, 38);
        note.ForeColor = SystemColors.GrayText;

        Button proceed = new Button();
        proceed.Text = "Procedi";
        proceed.DialogResult = DialogResult.OK;
        proceed.Location = new Point(456, 360);
        proceed.Size = new Size(90, 28);
        proceed.Font = new Font(Font.FontFamily, 9F, FontStyle.Bold);

        Button cancel = new Button();
        cancel.Text = "Annulla";
        cancel.DialogResult = DialogResult.Cancel;
        cancel.Location = new Point(360, 360);
        cancel.Size = new Size(90, 28);

        AcceptButton = proceed;
        CancelButton = cancel;

        Controls.Add(title);
        Controls.Add(intro);
        Controls.Add(list);
        Controls.Add(totalLabel);
        Controls.Add(note);
        Controls.Add(cancel);
        Controls.Add(proceed);
    }
}

class ProgressForm : Form
{
    private readonly string root;
    private readonly string setupPs1;
    private Process proc;
    private Timer timer;
    private ProgressBar overallBar;
    private ProgressBar stepBar;
    private Label stepLabel;
    private Label detailLabel;
    private TextBox logBox;
    private Button cancelButton;

    private int stepIndex;
    private int stepTotal = 1;
    private long stepExpected;
    private string stepPath = "";
    private string lastError = "";
    private bool finished;
    private bool cancelRequested;
    private bool doneReceived;

    public int ExitCode;
    public bool Cancelled { get { return cancelRequested; } }
    public string LastError { get { return lastError; } }

    public ProgressForm(string root, string setupPs1)
    {
        this.root = root;
        this.setupPs1 = setupPs1;

        Text = "Configurazione di noScribe Live";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterScreen;
        ControlBox = false;
        ClientSize = new Size(620, 430);
        Padding = new Padding(12);

        Label title = new Label();
        title.Text = "Download e installazione dei componenti";
        title.Font = new Font(Font.FontFamily, 11F, FontStyle.Bold);
        title.AutoSize = true;
        title.Location = new Point(12, 10);

        overallBar = new ProgressBar();
        overallBar.Location = new Point(12, 40);
        overallBar.Size = new Size(596, 20);
        overallBar.Minimum = 0;
        overallBar.Maximum = 1000;

        stepLabel = new Label();
        stepLabel.Text = "Preparazione ...";
        stepLabel.AutoSize = false;
        stepLabel.Location = new Point(12, 70);
        stepLabel.Size = new Size(596, 20);

        stepBar = new ProgressBar();
        stepBar.Location = new Point(12, 94);
        stepBar.Size = new Size(596, 20);
        stepBar.Minimum = 0;
        stepBar.Maximum = 1000;

        detailLabel = new Label();
        detailLabel.Text = "";
        detailLabel.AutoSize = false;
        detailLabel.Location = new Point(12, 120);
        detailLabel.Size = new Size(596, 20);
        detailLabel.ForeColor = SystemColors.GrayText;

        logBox = new TextBox();
        logBox.Multiline = true;
        logBox.ReadOnly = true;
        logBox.ScrollBars = ScrollBars.Vertical;
        logBox.Location = new Point(12, 148);
        logBox.Size = new Size(596, 230);
        logBox.Font = new Font("Consolas", 8F);
        logBox.BackColor = SystemColors.Window;

        cancelButton = new Button();
        cancelButton.Text = "Annulla";
        cancelButton.Location = new Point(518, 390);
        cancelButton.Size = new Size(90, 28);
        cancelButton.Click += new EventHandler(OnCancel);

        Controls.Add(title);
        Controls.Add(overallBar);
        Controls.Add(stepLabel);
        Controls.Add(stepBar);
        Controls.Add(detailLabel);
        Controls.Add(logBox);
        Controls.Add(cancelButton);

        stepBar.Style = ProgressBarStyle.Marquee;
        timer = new Timer();
        timer.Interval = 500;
        timer.Tick += new EventHandler(OnTick);
    }

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        StartProcess();
    }

    private void StartProcess()
    {
        try
        {
            ProcessStartInfo psi = Program.NewSetupPsi(setupPs1, "-Gui");
            proc = new Process();
            proc.StartInfo = psi;
            proc.OutputDataReceived += new DataReceivedEventHandler(OnOutput);
            proc.ErrorDataReceived += new DataReceivedEventHandler(OnError);
            proc.Start();
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
            timer.Start();
        }
        catch (Exception exc)
        {
            lastError = exc.Message;
            ExitCode = 1;
            finished = true;
            Close();
        }
    }

    private void OnOutput(object sender, DataReceivedEventArgs e)
    {
        if (e.Data == null || IsDisposed) { return; }
        if (e.Data.StartsWith("@@DONE")) { doneReceived = true; }
        else if (e.Data.StartsWith("@@ERROR|")) { lastError = e.Data.Substring(8); }
        try { BeginInvoke(new Action<string>(HandleLine), e.Data); }
        catch (InvalidOperationException) { }
    }

    private void OnError(object sender, DataReceivedEventArgs e)
    {
        if (e.Data == null || IsDisposed) { return; }
        try { BeginInvoke(new Action<string>(AppendLog), e.Data); }
        catch (InvalidOperationException) { }
    }

    private void HandleLine(string line)
    {
        if (IsDisposed) { return; }
        if (line.StartsWith("@@COUNT|"))
        {
            int total;
            if (Int32.TryParse(line.Substring(8), out total) && total > 0) { stepTotal = total; }
            return;
        }
        if (line.StartsWith("@@STEP|"))
        {
            string[] parts = line.Split(new char[] { '|' }, 7);
            if (parts.Length == 7)
            {
                Int32.TryParse(parts[1], out stepIndex);
                Int32.TryParse(parts[2], out stepTotal);
                stepPath = parts[4];
                Int64.TryParse(parts[5], NumberStyles.Integer, CultureInfo.InvariantCulture, out stepExpected);
                stepLabel.Text = "Passo " + stepIndex + " di " + stepTotal + ": " + parts[6];
                if (stepExpected > 0)
                {
                    stepBar.Style = ProgressBarStyle.Continuous;
                    stepBar.Value = 0;
                    detailLabel.Text = "0% di " + Program.SizeLabel(stepExpected);
                }
                else
                {
                    stepBar.Style = ProgressBarStyle.Marquee;
                    detailLabel.Text = "";
                }
                UpdateOverall();
            }
            return;
        }
        if (line.StartsWith("@@DONE"))
        {
            doneReceived = true;
            overallBar.Value = 1000;
            stepBar.Style = ProgressBarStyle.Continuous;
            stepBar.Value = 1000;
            stepLabel.Text = "Installazione completata.";
            return;
        }
        if (line.StartsWith("@@ERROR|"))
        {
            lastError = line.Substring(8);
            return;
        }
        AppendLog(line);
    }

    private void AppendLog(string line)
    {
        if (IsDisposed) { return; }
        logBox.AppendText(line + Environment.NewLine);
        if (logBox.Lines.Length > 400)
        {
            string[] lines = logBox.Lines;
            string[] tail = new string[300];
            Array.Copy(lines, lines.Length - 300, tail, 0, 300);
            logBox.Lines = tail;
        }
    }

    private void OnTick(object sender, EventArgs e)
    {
        if (proc == null) { return; }
        if (proc.HasExited)
        {
            timer.Stop();
            try { proc.WaitForExit(); } catch { }
            ExitCode = cancelRequested ? -1 : proc.ExitCode;
            if (!cancelRequested && (ExitCode != 0 || !doneReceived))
            {
                if (ExitCode == 0) { ExitCode = 1; }
                if (String.IsNullOrEmpty(lastError))
                {
                    lastError = doneReceived
                        ? "setup.ps1 ha restituito il codice " + ExitCode
                        : "il setup si è interrotto prima di completare";
                }
            }
            finished = true;
            Close();
            return;
        }
        UpdateStepProgress();
    }

    private void UpdateStepProgress()
    {
        if (stepExpected <= 0 || stepPath.Length == 0)
        {
            UpdateOverall();
            return;
        }
        long size = SizeOf(Path.Combine(root, stepPath));
        int permille = (int)Math.Min(1000L, size * 1000L / stepExpected);
        stepBar.Value = permille;
        detailLabel.Text = Program.SizeLabel(size) + " di " + Program.SizeLabel(stepExpected) +
                           "  (" + (permille / 10) + "%)";
        UpdateOverall();
    }

    private void UpdateOverall()
    {
        if (stepTotal <= 0) { stepTotal = 1; }
        double fraction = 0.0;
        if (stepExpected > 0 && stepBar.Style == ProgressBarStyle.Continuous)
        {
            fraction = stepBar.Value / 1000.0;
        }
        double value = ((stepIndex - 1) + fraction) / stepTotal;
        if (cancelRequested) { return; }
        int permille = (int)Math.Max(0.0, Math.Min(1000.0, value * 1000.0));
        overallBar.Value = permille;
    }

    private void OnCancel(object sender, EventArgs e)
    {
        if (finished) { return; }
        DialogResult answer = MessageBox.Show(
            "Annullare la configurazione?\n\nI file già scaricati restano sul PC; al prossimo avvio si riprende.",
            "noScribe Live", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
        if (answer != DialogResult.Yes) { return; }
        cancelRequested = true;
        cancelButton.Enabled = false;
        stepLabel.Text = "Annullamento ...";
        try { if (proc != null && !proc.HasExited) { proc.Kill(); } } catch { }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (!finished && !cancelRequested)
        {
            e.Cancel = true;
            return;
        }
        timer.Stop();
        base.OnFormClosing(e);
    }

    private static long SizeOf(string path)
    {
        try
        {
            if (File.Exists(path)) { return new FileInfo(path).Length; }
            if (!Directory.Exists(path)) { return 0; }
            long sum = 0;
            foreach (string file in Directory.EnumerateFiles(path, "*", SearchOption.AllDirectories))
            {
                try { sum += new FileInfo(file).Length; } catch { }
            }
            return sum;
        }
        catch { return 0; }
    }
}
