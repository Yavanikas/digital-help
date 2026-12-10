using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using System.Windows.Forms;
using Point = System.Drawing.Point;

namespace WayloWindows
{
    public class GuideStep
    {
        public string Instruction;
        public string TargetLabel;
        public string[] UiNames;
        public string[] AutoIds;
        public bool SearchTaskbar;
        public bool RequireRightClick;
        public double FallbackX;
        public double FallbackY;
    }

    public class OverlayForm : Form
    {
        private int _dotX = -100;
        private int _dotY = -100;
        private string _label = "";
        private int _stepNum = 1;
        private bool _active = false;
        private float _pulsePhase = 0f;
        private System.Windows.Forms.Timer _animTimer;

        private const int WS_EX_TRANSPARENT = 0x20;
        private const int WS_EX_LAYERED = 0x80000;
        private const int WS_EX_TOOLWINDOW = 0x80;
        private const int WS_EX_NOACTIVATE = 0x08000000;

        public OverlayForm()
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            StartPosition = FormStartPosition.Manual;
            Bounds = Screen.PrimaryScreen.Bounds;
            BackColor = Color.Magenta;
            TransparencyKey = Color.Magenta;
            DoubleBuffered = true;

            _animTimer = new System.Windows.Forms.Timer();
            _animTimer.Interval = 40;
            _animTimer.Tick += delegate
            {
                if (_active)
                {
                    _pulsePhase += 0.16f;
                    if (_pulsePhase > 6.283f) _pulsePhase = 0f;
                    Invalidate();
                }
            };
            _animTimer.Start();
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
                return cp;
            }
        }

        protected override bool ShowWithoutActivation
        {
            get { return true; }
        }

        public void SetTarget(int x, int y, int stepNum, string label)
        {
            _dotX = x;
            _dotY = y;
            _stepNum = stepNum;
            _label = label ?? "";
            _active = true;
            if (!Visible) Show();
            TopMost = true;
            Invalidate();
        }

        public void HideDot()
        {
            _active = false;
            Invalidate();
        }

        public bool IsActive { get { return _active; } }
        public int DotX { get { return _dotX; } }
        public int DotY { get { return _dotY; } }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (!_active) return;

            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.None;

            float pulse = (float)(Math.Sin(_pulsePhase) * 0.5 + 0.5);
            int ringRadius = 18 + (int)(pulse * 14);

            // Outer pulsing ring
            using (Pen ringPen = new Pen(Color.FromArgb(232, 52, 26), 3))
            {
                g.DrawEllipse(ringPen, _dotX - ringRadius, _dotY - ringRadius, ringRadius * 2, ringRadius * 2);
            }

            // White halo for contrast on dark taskbars/wallpapers
            using (SolidBrush whiteBrush = new SolidBrush(Color.White))
            {
                g.FillEllipse(whiteBrush, _dotX - 15, _dotY - 15, 30, 30);
            }

            // Core Waylo Red Dot
            using (SolidBrush redBrush = new SolidBrush(Color.FromArgb(232, 52, 26)))
            {
                g.FillEllipse(redBrush, _dotX - 12, _dotY - 12, 24, 24);
            }

            // Step number inside dot
            using (Font numFont = new Font("Segoe UI", 9f, System.Drawing.FontStyle.Bold))
            using (SolidBrush whiteText = new SolidBrush(Color.White))
            {
                StringFormat sf = new StringFormat();
                sf.Alignment = StringAlignment.Center;
                sf.LineAlignment = StringAlignment.Center;
                g.DrawString(_stepNum.ToString(), numFont, whiteText, new RectangleF(_dotX - 12, _dotY - 12, 24, 24), sf);
            }

            // Tooltip pill
            if (!string.IsNullOrEmpty(_label))
            {
                using (Font font = new Font("Segoe UI", 9.5f, System.Drawing.FontStyle.Bold))
                {
                    string pillText = "Step " + _stepNum + ": " + _label;
                    SizeF textSize = g.MeasureString(pillText, font);
                    int pw = (int)textSize.Width + 20;
                    int ph = (int)textSize.Height + 10;

                    int px = Math.Max(10, Math.Min(Width - pw - 10, _dotX - pw / 2));
                    int py = _dotY > Height - 110 ? _dotY - ph - 26 : _dotY + 26;

                    using (SolidBrush bg = new SolidBrush(Color.FromArgb(18, 18, 18)))
                    using (Pen border = new Pen(Color.FromArgb(232, 52, 26), 2))
                    using (SolidBrush fg = new SolidBrush(Color.White))
                    {
                        g.FillRectangle(bg, px, py, pw, ph);
                        g.DrawRectangle(border, px, py, pw, ph);
                        g.DrawString(pillText, font, fg, px + 10, py + 5);
                    }
                }
            }
        }
    }

    public class ControlBarForm : Form
    {
        [DllImport("user32.dll")]
        private static extern short GetAsyncKeyState(int vKey);

        [DllImport("user32.dll")]
        private static extern IntPtr GetForegroundWindow();

        private OverlayForm _overlay;
        private TextBox _queryBox;
        private Button _micBtn;
        private Button _goBtn;
        private Button _nextBtn;
        private Button _stopBtn;
        private CheckBox _visionCheck;
        private Label _statusLabel;

        private SpeechSynthesizer _synth;
        private SpeechRecognitionEngine _recognizer;
        private bool _listening = false;

        private List<GuideStep> _steps = new List<GuideStep>();
        private int _currentStep = 0;
        private string _currentTask = "";
        private string _apiKey = "";
        private string _language = "en";
        private string _backendUrl = "http://127.0.0.1:5000";
        private List<string> _visionHistory = new List<string>();
        private bool _visionRunning = false;
        private bool _visionBusy = false;

        private System.Windows.Forms.Timer _trackerTimer;
        private System.Windows.Forms.Timer _uiaRefreshTimer;
        private bool _wasLeftDown = false;
        private bool _wasRightDown = false;
        private DateTime _lastAdvanceAt = DateTime.MinValue;

        private HttpListener _listener;

        public ControlBarForm(OverlayForm overlay)
        {
            _overlay = overlay;
            _synth = new SpeechSynthesizer();
            _synth.SetOutputToDefaultAudioDevice();

            Text = "Waylo Windows Guide";
            FormBorderStyle = FormBorderStyle.None;
            TopMost = true;
            StartPosition = FormStartPosition.Manual;
            Width = 740;
            Height = 96;
            Left = (Screen.PrimaryScreen.WorkingArea.Width - Width) / 2;
            Top = 12;
            BackColor = Color.FromArgb(18, 18, 22);
            ForeColor = Color.White;

            BuildUI();
            StartBridgeServer();

            _trackerTimer = new System.Windows.Forms.Timer();
            _trackerTimer.Interval = 45;
            _trackerTimer.Tick += OnTrackMouseAndProgress;
            _trackerTimer.Start();

            _uiaRefreshTimer = new System.Windows.Forms.Timer();
            _uiaRefreshTimer.Interval = 450;
            _uiaRefreshTimer.Tick += OnRefreshTargetPosition;
            _uiaRefreshTimer.Start();
        }

        private void BuildUI()
        {
            Panel borderPanel = new Panel();
            borderPanel.Dock = DockStyle.Fill;
            borderPanel.Padding = new Padding(12, 8, 12, 8);
            borderPanel.BackColor = Color.FromArgb(18, 18, 22);
            Controls.Add(borderPanel);

            Label brand = new Label();
            brand.Text = "● WAYLO";
            brand.Font = new Font("Segoe UI", 9.5f, System.Drawing.FontStyle.Bold);
            brand.ForeColor = Color.FromArgb(232, 52, 26);
            brand.SetBounds(12, 11, 76, 24);
            borderPanel.Controls.Add(brand);

            _queryBox = new TextBox();
            _queryBox.Font = new Font("Segoe UI", 10f);
            _queryBox.BackColor = Color.FromArgb(36, 36, 42);
            _queryBox.ForeColor = Color.White;
            _queryBox.BorderStyle = BorderStyle.FixedSingle;
            _queryBox.Text = "Turn on my settings";
            _queryBox.SetBounds(92, 9, 300, 26);
            _queryBox.KeyDown += delegate(object s, KeyEventArgs e)
            {
                if (e.KeyCode == Keys.Enter)
                {
                    e.SuppressKeyPress = true;
                    StartTask(_queryBox.Text);
                }
            };
            borderPanel.Controls.Add(_queryBox);

            _micBtn = new Button();
            _micBtn.Text = "🎤 Speak";
            _micBtn.FlatStyle = FlatStyle.Flat;
            _micBtn.FlatAppearance.BorderSize = 0;
            _micBtn.BackColor = Color.FromArgb(44, 44, 52);
            _micBtn.ForeColor = Color.White;
            _micBtn.Font = new Font("Segoe UI", 8.5f, System.Drawing.FontStyle.Bold);
            _micBtn.SetBounds(398, 9, 72, 26);
            _micBtn.Click += delegate { ToggleSpeechInput(); };
            borderPanel.Controls.Add(_micBtn);

            _goBtn = new Button();
            _goBtn.Text = "Guide Me";
            _goBtn.FlatStyle = FlatStyle.Flat;
            _goBtn.FlatAppearance.BorderSize = 0;
            _goBtn.BackColor = Color.FromArgb(232, 52, 26);
            _goBtn.ForeColor = Color.White;
            _goBtn.Font = new Font("Segoe UI", 8.5f, System.Drawing.FontStyle.Bold);
            _goBtn.SetBounds(476, 9, 78, 26);
            _goBtn.Click += delegate { StartTask(_queryBox.Text); };
            borderPanel.Controls.Add(_goBtn);

            _nextBtn = new Button();
            _nextBtn.Text = "Next →";
            _nextBtn.FlatStyle = FlatStyle.Flat;
            _nextBtn.FlatAppearance.BorderSize = 0;
            _nextBtn.BackColor = Color.FromArgb(44, 44, 52);
            _nextBtn.ForeColor = Color.White;
            _nextBtn.Font = new Font("Segoe UI", 8.5f, System.Drawing.FontStyle.Bold);
            _nextBtn.SetBounds(560, 9, 64, 26);
            _nextBtn.Click += delegate { AdvanceStep(); };
            borderPanel.Controls.Add(_nextBtn);

            _stopBtn = new Button();
            _stopBtn.Text = "Hide";
            _stopBtn.FlatStyle = FlatStyle.Flat;
            _stopBtn.FlatAppearance.BorderSize = 0;
            _stopBtn.BackColor = Color.FromArgb(44, 44, 52);
            _stopBtn.ForeColor = Color.LightGray;
            _stopBtn.Font = new Font("Segoe UI", 8.5f);
            _stopBtn.SetBounds(630, 9, 52, 26);
            _stopBtn.Click += delegate { StopGuidance(); };
            borderPanel.Controls.Add(_stopBtn);

            Button closeBtn = new Button();
            closeBtn.Text = "✕";
            closeBtn.FlatStyle = FlatStyle.Flat;
            closeBtn.FlatAppearance.BorderSize = 0;
            closeBtn.BackColor = Color.Transparent;
            closeBtn.ForeColor = Color.Gray;
            closeBtn.Font = new Font("Segoe UI", 9f, System.Drawing.FontStyle.Bold);
            closeBtn.SetBounds(688, 9, 34, 26);
            closeBtn.Click += delegate { Application.Exit(); };
            borderPanel.Controls.Add(closeBtn);

            _visionCheck = new CheckBox();
            _visionCheck.Text = "Live AI Vision";
            _visionCheck.ForeColor = Color.LightGray;
            _visionCheck.Font = new Font("Segoe UI", 8.5f);
            _visionCheck.SetBounds(12, 46, 108, 22);
            borderPanel.Controls.Add(_visionCheck);

            _statusLabel = new Label();
            _statusLabel.Text = "Ready — type/speak a task, or click Guide Me on Windows from http://127.0.0.1:5000/waylo";
            _statusLabel.ForeColor = Color.FromArgb(220, 220, 226);
            _statusLabel.Font = new Font("Segoe UI", 9f);
            _statusLabel.SetBounds(124, 47, 596, 38);
            borderPanel.Controls.Add(_statusLabel);
        }

        private void Speak(string text)
        {
            if (string.IsNullOrEmpty(text)) return;
            try
            {
                _synth.SpeakAsyncCancelAll();
                _synth.SpeakAsync(text);
            }
            catch { }
        }

        private void ToggleSpeechInput()
        {
            if (_listening)
            {
                try { if (_recognizer != null) _recognizer.RecognizeAsyncStop(); } catch { }
                _listening = false;
                _micBtn.Text = "🎤 Speak";
                _micBtn.BackColor = Color.FromArgb(44, 44, 52);
                return;
            }

            try
            {
                if (_recognizer == null)
                {
                    _recognizer = new SpeechRecognitionEngine();
                    _recognizer.SetInputToDefaultAudioDevice();
                    Choices commonTasks = new Choices(new string[] {
                        "turn on my settings", "open settings", "turn on dark mode",
                        "connect to wifi", "open file explorer", "create a new folder",
                        "open task manager", "check for windows updates", "take a screenshot"
                    });
                    _recognizer.LoadGrammar(new Grammar(new GrammarBuilder(commonTasks)));
                    _recognizer.LoadGrammar(new DictationGrammar());
                    _recognizer.SpeechRecognized += delegate(object s, SpeechRecognizedEventArgs e)
                    {
                        string spoken = e.Result.Text;
                        BeginInvoke((Action)delegate
                        {
                            _queryBox.Text = spoken;
                            _listening = false;
                            _micBtn.Text = "🎤 Speak";
                            _micBtn.BackColor = Color.FromArgb(44, 44, 52);
                            StartTask(spoken);
                        });
                    };
                    _recognizer.RecognizeCompleted += delegate
                    {
                        BeginInvoke((Action)delegate
                        {
                            _listening = false;
                            _micBtn.Text = "🎤 Speak";
                            _micBtn.BackColor = Color.FromArgb(44, 44, 52);
                        });
                    };
                }

                _listening = true;
                _micBtn.Text = "Listening…";
                _micBtn.BackColor = Color.FromArgb(232, 52, 26);
                _recognizer.RecognizeAsync(RecognizeMode.Single);
            }
            catch
            {
                _listening = false;
                _micBtn.Text = "🎤 Speak";
                _statusLabel.Text = "Microphone speech engine unavailable; please type your task.";
            }
        }

        public void StartTask(string task)
        {
            if (string.IsNullOrWhiteSpace(task)) return;
            _currentTask = task.Trim();
            _queryBox.Text = _currentTask;
            _visionHistory.Clear();
            _visionRunning = false;

            if (_visionCheck.Checked)
            {
                _visionRunning = true;
                _steps.Clear();
                RunLiveVisionStep();
                return;
            }

            _steps = BuildWindowsSteps(_currentTask);
            if (_steps.Count == 0)
            {
                _visionRunning = true;
                RunLiveVisionStep();
                return;
            }

            _currentStep = 0;
            ShowCurrentStep();
        }

        private void StopGuidance()
        {
            _visionRunning = false;
            _steps.Clear();
            _overlay.HideDot();
            _statusLabel.Text = "Red dot hidden. Enter or speak a Windows task anytime.";
        }

        private void ShowCurrentStep()
        {
            if (_currentStep >= _steps.Count)
            {
                _overlay.HideDot();
                string doneMsg = "Task complete! " + _currentTask + " is finished.";
                _statusLabel.Text = "✓ " + doneMsg;
                Speak(doneMsg);
                return;
            }

            GuideStep step = _steps[_currentStep];
            _statusLabel.Text = "Step " + (_currentStep + 1) + "/" + _steps.Count + ": " + step.Instruction;
            Point pt = LocateStepPoint(step);
            _overlay.SetTarget(pt.X, pt.Y, _currentStep + 1, step.TargetLabel);
            Speak(step.Instruction);
        }

        private void AdvanceStep()
        {
            if ((DateTime.Now - _lastAdvanceAt).TotalMilliseconds < 400) return;
            _lastAdvanceAt = DateTime.Now;

            if (_visionRunning)
            {
                // Wait briefly for Windows animation then analyze live screen
                System.Windows.Forms.Timer delay = new System.Windows.Forms.Timer();
                delay.Interval = 450;
                delay.Tick += delegate
                {
                    delay.Stop();
                    delay.Dispose();
                    RunLiveVisionStep();
                };
                delay.Start();
                return;
            }

            if (_steps.Count == 0) return;
            _currentStep++;

            // Delay briefly so Start Menu / Settings window finishes opening before UIA locates the next element
            System.Windows.Forms.Timer animDelay = new System.Windows.Forms.Timer();
            animDelay.Interval = 420;
            animDelay.Tick += delegate
            {
                animDelay.Stop();
                animDelay.Dispose();
                ShowCurrentStep();
            };
            animDelay.Start();
        }

        private void OnTrackMouseAndProgress(object sender, EventArgs e)
        {
            bool leftDown = (GetAsyncKeyState(0x01) & 0x8000) != 0;
            bool rightDown = (GetAsyncKeyState(0x02) & 0x8000) != 0;

            bool leftClicked = _wasLeftDown && !leftDown;
            bool rightClicked = _wasRightDown && !rightDown;
            _wasLeftDown = leftDown;
            _wasRightDown = rightDown;

            if (!_overlay.IsActive) return;

            Point cursor = Cursor.Position;
            // Ignore clicks inside our floating control bar itself
            if (Bounds.Contains(cursor)) return;

            if (leftClicked || rightClicked)
            {
                bool needsRight = !_visionRunning && _currentStep < _steps.Count && _steps[_currentStep].RequireRightClick;
                if (needsRight && !rightClicked) return;

                double dx = cursor.X - _overlay.DotX;
                double dy = cursor.Y - _overlay.DotY;
                double dist = Math.Sqrt(dx * dx + dy * dy);

                if (dist <= 130)
                {
                    AdvanceStep();
                }
            }
        }

        private void OnRefreshTargetPosition(object sender, EventArgs e)
        {
            if (!_overlay.IsActive || _visionRunning || _currentStep >= _steps.Count) return;
            GuideStep step = _steps[_currentStep];
            Point pt = LocateStepPoint(step);
            if (Math.Abs(pt.X - _overlay.DotX) > 4 || Math.Abs(pt.Y - _overlay.DotY) > 4)
            {
                _overlay.SetTarget(pt.X, pt.Y, _currentStep + 1, step.TargetLabel);
            }
        }

        private Point LocateStepPoint(GuideStep step)
        {
            Rectangle screen = Screen.PrimaryScreen.Bounds;

            try
            {
                AutomationElement root = AutomationElement.RootElement;

                if (step.SearchTaskbar)
                {
                    AutomationElement tray = root.FindFirst(
                        TreeScope.Children,
                        new PropertyCondition(AutomationElement.ClassNameProperty, "Shell_TrayWnd")
                    );
                    if (tray != null)
                    {
                        Point? p = FindInScope(tray, TreeScope.Descendants, step.AutoIds, step.UiNames);
                        if (p.HasValue) return p.Value;
                    }
                }

                // Check foreground window first (Settings, Start Menu, File Explorer, Edge, etc.)
                IntPtr fg = GetForegroundWindow();
                if (fg != IntPtr.Zero && fg != Handle)
                {
                    AutomationElement fgEl = AutomationElement.FromHandle(fg);
                    if (fgEl != null)
                    {
                        Point? p = FindInScope(fgEl, TreeScope.Descendants, step.AutoIds, step.UiNames);
                        if (p.HasValue) return p.Value;
                    }
                }

                // Check top-level Windows like Start Menu / SearchHost / ApplicationFrameWindow
                AutomationElementCollection topWindows = root.FindAll(TreeScope.Children, Condition.TrueCondition);
                foreach (AutomationElement win in topWindows)
                {
                    try
                    {
                        string cls = win.Current.ClassName ?? "";
                        string name = win.Current.Name ?? "";
                        if (cls.Contains("Windows.UI.Core.CoreWindow") ||
                            cls.Contains("ApplicationFrameWindow") ||
                            cls.Contains("CabinetWClass") ||
                            cls.Contains("TaskManagerWindow") ||
                            name.Contains("Start") ||
                            name.Contains("Settings") ||
                            name.Contains("Search"))
                        {
                            Point? p = FindInScope(win, TreeScope.Descendants, step.AutoIds, step.UiNames);
                            if (p.HasValue) return p.Value;
                        }
                    }
                    catch { }
                }
            }
            catch { }

            int fx = (int)(step.FallbackX * screen.Width);
            int fy = (int)(step.FallbackY * screen.Height);
            return new Point(fx, fy);
        }

        private Point? FindInScope(AutomationElement scope, TreeScope treeScope, string[] autoIds, string[] names)
        {
            if (autoIds != null)
            {
                for (int i = 0; i < autoIds.Length; i++)
                {
                    if (string.IsNullOrEmpty(autoIds[i])) continue;
                    AutomationElement el = scope.FindFirst(
                        treeScope,
                        new PropertyCondition(AutomationElement.AutomationIdProperty, autoIds[i])
                    );
                    Point? center = RectCenter(el);
                    if (center.HasValue) return center.Value;
                }
            }

            if (names != null)
            {
                for (int i = 0; i < names.Length; i++)
                {
                    if (string.IsNullOrEmpty(names[i])) continue;
                    AutomationElement el = scope.FindFirst(
                        treeScope,
                        new PropertyCondition(AutomationElement.NameProperty, names[i])
                    );
                    Point? center = RectCenter(el);
                    if (center.HasValue) return center.Value;
                }
            }
            return null;
        }

        private Point? RectCenter(AutomationElement el)
        {
            if (el == null) return null;
            try
            {
                System.Windows.Rect r = el.Current.BoundingRectangle;
                if (r.IsEmpty || r.Width <= 1 || r.Height <= 1) return null;
                int cx = (int)(r.Left + r.Width / 2.0);
                int cy = (int)(r.Top + r.Height / 2.0);
                if (cx <= 0 || cy <= 0) return null;
                return new Point(cx, cy);
            }
            catch { return null; }
        }

        private void RunLiveVisionStep()
        {
            if (_visionBusy) return;
            _visionBusy = true;
            _statusLabel.Text = "Analyzing your Windows screen live…";

            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    Rectangle bounds = Screen.PrimaryScreen.Bounds;
                    string base64Img;
                    using (Bitmap full = new Bitmap(bounds.Width, bounds.Height))
                    {
                        using (Graphics g = Graphics.FromImage(full))
                        {
                            g.CopyFromScreen(bounds.Location, Point.Empty, bounds.Size);
                        }
                        int targetW = Math.Min(1280, bounds.Width);
                        int targetH = (int)(bounds.Height * ((double)targetW / bounds.Width));
                        using (Bitmap scaled = new Bitmap(full, targetW, targetH))
                        using (MemoryStream ms = new MemoryStream())
                        {
                            scaled.Save(ms, ImageFormat.Jpeg);
                            base64Img = Convert.ToBase64String(ms.ToArray());
                        }
                    }

                    JavaScriptSerializer ser = new JavaScriptSerializer();
                    ser.MaxJsonLength = 10 * 1024 * 1024;
                    Dictionary<string, object> payload = new Dictionary<string, object>();
                    payload["task"] = _currentTask;
                    payload["imageBase64"] = base64Img;
                    payload["mimeType"] = "image/jpeg";
                    payload["language"] = _language;
                    payload["lang"] = _language;
                    payload["history"] = _visionHistory.ToArray();
                    payload["apiKey"] = _apiKey;

                    HttpWebRequest req = (HttpWebRequest)WebRequest.Create(_backendUrl + "/api/waylo/vision");
                    req.Method = "POST";
                    req.ContentType = "application/json";
                    req.Timeout = 20000;
                    byte[] bytes = Encoding.UTF8.GetBytes(ser.Serialize(payload));
                    using (Stream rs = req.GetRequestStream())
                    {
                        rs.Write(bytes, 0, bytes.Length);
                    }

                    string respText;
                    using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                    using (StreamReader sr = new StreamReader(resp.GetResponseStream()))
                    {
                        respText = sr.ReadToEnd();
                    }

                    Dictionary<string, object> root = ser.Deserialize<Dictionary<string, object>>(respText);
                    Dictionary<string, object> res = root["result"] as Dictionary<string, object>;
                    if (res != null)
                    {
                        string instr = Convert.ToString(res["instruction"]);
                        string lbl = Convert.ToString(res["targetLabel"]);
                        double xPct = Convert.ToDouble(res["x"]);
                        double yPct = Convert.ToDouble(res["y"]);
                        bool isDone = res.ContainsKey("isComplete") && Convert.ToBoolean(res["isComplete"]);

                        BeginInvoke((Action)delegate
                        {
                            if (isDone)
                            {
                                _visionRunning = false;
                                _overlay.HideDot();
                                _statusLabel.Text = "✓ " + instr;
                                Speak(instr);
                            }
                            else
                            {
                                _visionHistory.Add(instr);
                                int px = (int)((xPct / 100.0) * bounds.Width);
                                int py = (int)((yPct / 100.0) * bounds.Height);
                                _overlay.SetTarget(px, py, _visionHistory.Count, lbl);
                                _statusLabel.Text = instr;
                                Speak(instr);
                            }
                        });
                    }
                }
                catch (Exception ex)
                {
                    BeginInvoke((Action)delegate
                    {
                        _statusLabel.Text = "Vision check failed (" + ex.Message + "). Ensure 127.0.0.1:5000 is running.";
                    });
                }
                finally
                {
                    _visionBusy = false;
                }
            });
        }

        private List<GuideStep> BuildWindowsSteps(string task)
        {
            string q = task.ToLowerInvariant();
            List<GuideStep> list = new List<GuideStep>();

            GuideStep startBtn = new GuideStep
            {
                Instruction = "Click the Start button on your Windows taskbar.",
                TargetLabel = "Start",
                AutoIds = new string[] { "StartButton" },
                UiNames = new string[] { "Start" },
                SearchTaskbar = true,
                FallbackX = 0.34,
                FallbackY = 0.975
            };

            if (q.Contains("dark") || q.Contains("theme") || q.Contains("personaliz"))
            {
                list.Add(startBtn);
                list.Add(new GuideStep
                {
                    Instruction = "Click Settings in the Start Menu.",
                    TargetLabel = "Settings",
                    UiNames = new string[] { "Settings" },
                    FallbackX = 0.42,
                    FallbackY = 0.45
                });
                list.Add(new GuideStep
                {
                    Instruction = "Click Personalization in the Settings sidebar.",
                    TargetLabel = "Personalization",
                    UiNames = new string[] { "Personalization" },
                    FallbackX = 0.14,
                    FallbackY = 0.44
                });
                list.Add(new GuideStep
                {
                    Instruction = "Click Colors, then choose Dark mode.",
                    TargetLabel = "Colors",
                    UiNames = new string[] { "Colors", "Dark" },
                    FallbackX = 0.50,
                    FallbackY = 0.48
                });
                return list;
            }

            if (q.Contains("wifi") || q.Contains("wi-fi") || q.Contains("internet") || q.Contains("network"))
            {
                list.Add(new GuideStep
                {
                    Instruction = "Click the Network / Wi-Fi / Volume area on the bottom-right taskbar.",
                    TargetLabel = "Quick Settings",
                    AutoIds = new string[] { "ControlCenterButton", "SystemTrayIcon" },
                    UiNames = new string[] { "Control Center", "Quick Settings" },
                    SearchTaskbar = true,
                    FallbackX = 0.91,
                    FallbackY = 0.975
                });
                list.Add(new GuideStep
                {
                    Instruction = "Click the Wi-Fi button or arrow to view networks.",
                    TargetLabel = "Wi-Fi",
                    UiNames = new string[] { "Wi-Fi", "Manage Wi-Fi connections" },
                    FallbackX = 0.84,
                    FallbackY = 0.65
                });
                list.Add(new GuideStep
                {
                    Instruction = "Select your Wi-Fi network and click Connect.",
                    TargetLabel = "Connect",
                    UiNames = new string[] { "Connect" },
                    FallbackX = 0.88,
                    FallbackY = 0.78
                });
                return list;
            }

            if (q.Contains("update"))
            {
                list.Add(startBtn);
                list.Add(new GuideStep
                {
                    Instruction = "Click Settings in the Start Menu.",
                    TargetLabel = "Settings",
                    UiNames = new string[] { "Settings" },
                    FallbackX = 0.42,
                    FallbackY = 0.45
                });
                list.Add(new GuideStep
                {
                    Instruction = "Click Windows Update on the left sidebar.",
                    TargetLabel = "Windows Update",
                    UiNames = new string[] { "Windows Update" },
                    FallbackX = 0.14,
                    FallbackY = 0.68
                });
                list.Add(new GuideStep
                {
                    Instruction = "Click Check for updates.",
                    TargetLabel = "Check for updates",
                    UiNames = new string[] { "Check for updates" },
                    FallbackX = 0.78,
                    FallbackY = 0.25
                });
                return list;
            }

            if (q.Contains("setting"))
            {
                list.Add(startBtn);
                list.Add(new GuideStep
                {
                    Instruction = "Click Settings in the Start Menu.",
                    TargetLabel = "Settings",
                    UiNames = new string[] { "Settings" },
                    FallbackX = 0.42,
                    FallbackY = 0.45
                });
                list.Add(new GuideStep
                {
                    Instruction = "Settings is open — click System or any category on the left.",
                    TargetLabel = "System",
                    UiNames = new string[] { "System" },
                    FallbackX = 0.14,
                    FallbackY = 0.28
                });
                return list;
            }

            if (q.Contains("folder"))
            {
                list.Add(new GuideStep
                {
                    Instruction = "Right-click on an empty area of your Windows Desktop.",
                    TargetLabel = "Right-click Desktop",
                    RequireRightClick = true,
                    FallbackX = 0.50,
                    FallbackY = 0.45
                });
                list.Add(new GuideStep
                {
                    Instruction = "Click New in the Desktop context menu.",
                    TargetLabel = "New",
                    UiNames = new string[] { "New" },
                    FallbackX = 0.55,
                    FallbackY = 0.62
                });
                list.Add(new GuideStep
                {
                    Instruction = "Click Folder to create your new folder.",
                    TargetLabel = "Folder",
                    UiNames = new string[] { "Folder" },
                    FallbackX = 0.68,
                    FallbackY = 0.62
                });
                return list;
            }

            if (q.Contains("explorer") || q.Contains("file"))
            {
                list.Add(new GuideStep
                {
                    Instruction = "Click the File Explorer folder icon on your taskbar.",
                    TargetLabel = "File Explorer",
                    UiNames = new string[] { "File Explorer" },
                    SearchTaskbar = true,
                    FallbackX = 0.46,
                    FallbackY = 0.975
                });
                return list;
            }

            // Default: Start button -> Search box
            list.Add(startBtn);
            list.Add(new GuideStep
            {
                Instruction = "Type \"" + _currentTask + "\" into Windows Search and press Enter.",
                TargetLabel = "Search box",
                AutoIds = new string[] { "SearchTextBox", "TextBox" },
                UiNames = new string[] { "Type here to search", "Search for apps, settings, and documents" },
                FallbackX = 0.50,
                FallbackY = 0.28
            });
            return list;
        }

        private void StartBridgeServer()
        {
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    _listener = new HttpListener();
                    _listener.Prefixes.Add("http://127.0.0.1:8765/");
                    _listener.Prefixes.Add("http://localhost:8765/");
                    _listener.Start();

                    while (_listener.IsListening)
                    {
                        HttpListenerContext ctx = _listener.GetContext();
                        HttpListenerRequest req = ctx.Request;
                        HttpListenerResponse resp = ctx.Response;

                        resp.AddHeader("Access-Control-Allow-Origin", "*");
                        resp.AddHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
                        resp.AddHeader("Access-Control-Allow-Headers", "Content-Type");

                        if (req.HttpMethod == "OPTIONS")
                        {
                            resp.StatusCode = 204;
                            resp.Close();
                            continue;
                        }

                        string path = req.Url.AbsolutePath;
                        string outJson = "{\"ok\":true}";

                        if (path == "/health")
                        {
                            outJson = "{\"ok\":true,\"app\":\"waylo-windows-overlay\"}";
                        }
                        else if (path == "/start" && req.HttpMethod == "POST")
                        {
                            string body;
                            using (StreamReader sr = new StreamReader(req.InputStream, Encoding.UTF8))
                            {
                                body = sr.ReadToEnd();
                            }
                            JavaScriptSerializer ser = new JavaScriptSerializer();
                            Dictionary<string, object> data = ser.Deserialize<Dictionary<string, object>>(body);
                            string t = data != null && data.ContainsKey("task") ? Convert.ToString(data["task"]) : "";
                            string k = data != null && data.ContainsKey("apiKey") ? Convert.ToString(data["apiKey"]) : "";
                            string lg = data != null && data.ContainsKey("language") ? Convert.ToString(data["language"]) : "en";
                            bool useVision = data != null && data.ContainsKey("useVision") && Convert.ToBoolean(data["useVision"]);
                            object[] rawSteps = data != null && data.ContainsKey("steps") ? data["steps"] as object[] : null;
                            if (rawSteps == null && data != null && data.ContainsKey("steps") && data["steps"] is System.Collections.ArrayList)
                            {
                                rawSteps = ((System.Collections.ArrayList)data["steps"]).ToArray();
                            }

                            List<GuideStep> incoming = new List<GuideStep>();
                            if (rawSteps != null)
                            {
                                for (int i = 0; i < rawSteps.Length; i++)
                                {
                                    Dictionary<string, object> sd = rawSteps[i] as Dictionary<string, object>;
                                    if (sd == null) continue;
                                    List<string> uiNames = new List<string>();
                                    if (sd.ContainsKey("uiElementNames") && sd["uiElementNames"] is System.Collections.ArrayList)
                                    {
                                        foreach (object uo in (System.Collections.ArrayList)sd["uiElementNames"])
                                        {
                                            uiNames.Add(Convert.ToString(uo));
                                        }
                                    }
                                    string btnEn = sd.ContainsKey("buttonEnglish") ? Convert.ToString(sd["buttonEnglish"]) : "";
                                    string btnBi = sd.ContainsKey("bilingualButton") ? Convert.ToString(sd["bilingualButton"]) : btnEn;
                                    if (uiNames.Count == 0 && !string.IsNullOrEmpty(btnEn)) uiNames.Add(btnEn);

                                    double fx = sd.ContainsKey("x") ? Convert.ToDouble(sd["x"]) / 100.0 : 0.5;
                                    double fy = sd.ContainsKey("y") ? Convert.ToDouble(sd["y"]) / 100.0 : 0.5;

                                    incoming.Add(new GuideStep
                                    {
                                        Instruction = sd.ContainsKey("instruction") ? Convert.ToString(sd["instruction"]) : "Click here",
                                        TargetLabel = btnBi,
                                        AutoIds = uiNames.ToArray(),
                                        UiNames = uiNames.ToArray(),
                                        SearchTaskbar = uiNames.Contains("Start") || uiNames.Contains("StartButton") || uiNames.Contains("Google Chrome") || uiNames.Contains("WhatsApp") || uiNames.Contains("ControlCenterButton"),
                                        FallbackX = fx,
                                        FallbackY = fy
                                    });
                                }
                            }

                            BeginInvoke((Action)delegate
                            {
                                if (!string.IsNullOrEmpty(k)) _apiKey = k;
                                if (!string.IsNullOrEmpty(lg)) _language = lg;
                                _visionCheck.Checked = useVision;
                                if (incoming.Count > 0 && !useVision)
                                {
                                    _currentTask = t;
                                    _queryBox.Text = t;
                                    _visionRunning = false;
                                    _steps = incoming;
                                    _currentStep = 0;
                                    ShowCurrentStep();
                                }
                                else
                                {
                                    StartTask(t);
                                }
                            });
                            outJson = "{\"ok\":true}";
                        }
                        else if (path == "/stop" && req.HttpMethod == "POST")
                        {
                            BeginInvoke((Action)delegate { StopGuidance(); });
                            outJson = "{\"ok\":true}";
                        }

                        byte[] buf = Encoding.UTF8.GetBytes(outJson);
                        resp.ContentType = "application/json";
                        resp.ContentLength64 = buf.Length;
                        resp.OutputStream.Write(buf, 0, buf.Length);
                        resp.Close();
                    }
                }
                catch { }
            });
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            try { if (_listener != null) _listener.Stop(); } catch { }
            try { if (_synth != null) _synth.Dispose(); } catch { }
            base.OnFormClosing(e);
        }
    }

    static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [STAThread]
        static void Main()
        {
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            OverlayForm overlay = new OverlayForm();
            ControlBarForm bar = new ControlBarForm(overlay);
            Application.Run(bar);
        }
    }
}
