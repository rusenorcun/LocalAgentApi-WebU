// LocalAgent kapatma bildirimi: Windows 11 koyu tema iletisim kutusu gorunumu.
// - DWM: koyu baslik cubugu, yuvarlatilmis koseler, akrilik (hafif seffaf) arka plan.
//   Arka plan desteklenmiyorsa (Windows 10 / eski 11) opak koyu zemin + hafif saydamlik.
// - Icerik tamamen GDI+ ile cizilir (seffaf zeminde metin/dugme alfasi dogru kalsin diye).
// - Birincil dugme sistem vurgu rengini (koyu tema tonu) kullanir; alt bant ContentDialog gibi.
// guc_bildirim.ps1 tarafindan Add-Type ile derlenir (C# 5 / .NET Framework uyumlu).
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;

public class GucPencere : Form
{
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);
    [DllImport("dwmapi.dll")] static extern int DwmExtendFrameIntoClientArea(IntPtr hwnd, ref MARGINS m);
    [DllImport("user32.dll")] static extern uint GetDpiForSystem();
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [StructLayout(LayoutKind.Sequential)] struct MARGINS { public int Left, Right, Top, Bottom; }

    const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;
    const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;
    const int DWMWA_SYSTEMBACKDROP_TYPE = 38;      // 2 = Mica, 3 = Acrylic
    const int W = 440, H = 270, FOOTER = 80, PAD = 24;

    public static void DpiAyarla()
    {
        try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { }   // PER_MONITOR_AWARE_V2
    }

    public event EventHandler Iptal;
    public event EventHandler Kapansin;
    public string Baslik = "Bilgisayar kapanacak";
    public string Mesaj = "Bu bilgisayar uzaktan (Wake-on-LAN) açılmıştı ve 30 dakikadır yapay zekâ isteği gelmedi. Kullanmaya devam ediyorsanız kapatmayı iptal edin.";

    float s = 1f;
    bool cam;                                       // akrilik arka plan etkin mi
    Color vurgu;
    DateTime bitis = DateTime.MaxValue;
    int gosterilen = -1;
    Rectangle rIptal, rTamam;
    int ustte, basili;                              // 0 yok, 1 iptal, 2 kapansin
    Font fIkon, fBaslik, fMetin, fSayac, fDugme;
    Timer saat;

    public GucPencere()
    {
        try { s = GetDpiForSystem() / 96f; } catch { s = 1f; }
        Text = "LocalAgent";
        FormBorderStyle = FormBorderStyle.FixedSingle;
        ControlBox = false; MaximizeBox = false; MinimizeBox = false; ShowIcon = false;
        StartPosition = FormStartPosition.CenterScreen;
        TopMost = true; ShowInTaskbar = true; KeyPreview = true;
        AutoScaleMode = AutoScaleMode.None;
        BackColor = Color.Black;
        ClientSize = new Size(P(W), P(H));
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);

        string ikonFont = YukluMu("Segoe Fluent Icons") ? "Segoe Fluent Icons" : "Segoe MDL2 Assets";
        string metinFont = YukluMu("Segoe UI Variable Text") ? "Segoe UI Variable Text" : "Segoe UI";
        string baslikFont = YukluMu("Segoe UI Variable Display") ? "Segoe UI Variable Display" : "Segoe UI";
        fIkon = new Font(ikonFont, 20f * s, GraphicsUnit.Pixel);
        fBaslik = new Font(baslikFont, 20f * s, FontStyle.Bold, GraphicsUnit.Pixel);
        fMetin = new Font(metinFont, 14f * s, GraphicsUnit.Pixel);
        fSayac = new Font(baslikFont, 28f * s, FontStyle.Bold, GraphicsUnit.Pixel);
        fDugme = new Font(metinFont, 14f * s, GraphicsUnit.Pixel);
        vurgu = VurguRengi();

        int bw = (P(W) - P(PAD) * 2 - P(8)) / 2, by = P(H - FOOTER) + P(22), bh = P(36);
        rIptal = new Rectangle(P(PAD), by, bw, bh);
        rTamam = new Rectangle(P(PAD) + bw + P(8), by, bw, bh);

        saat = new Timer();
        saat.Interval = 250;
        saat.Tick += delegate { int k = Kalan(); if (k != gosterilen) { gosterilen = k; Invalidate(); } };
        saat.Start();
    }

    int P(float v) { return (int)Math.Round(v * s); }

    static bool YukluMu(string ad)
    {
        using (Font f = new Font(ad, 10f)) { return string.Equals(f.Name, ad, StringComparison.OrdinalIgnoreCase); }
    }

    static Color VurguRengi()
    {
        // Koyu temada Windows dugmeleri vurgunun acik tonunu (AccentPalette "Light 2") kullanir.
        try
        {
            using (RegistryKey k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"))
            {
                byte[] p = k == null ? null : k.GetValue("AccentPalette") as byte[];
                if (p != null && p.Length >= 8) return Color.FromArgb(p[4], p[5], p[6]);
            }
        }
        catch { }
        return Color.FromArgb(0x60, 0xCD, 0xFF);
    }

    public void KalanAyarla(int saniye)
    {
        DateTime yeni = DateTime.Now.AddSeconds(saniye);
        if (Math.Abs((yeni - bitis).TotalSeconds) > 1.5 || bitis == DateTime.MaxValue) bitis = yeni;
        Invalidate();
    }

    int Kalan()
    {
        if (bitis == DateTime.MaxValue) return 0;
        return Math.Max(0, (int)Math.Ceiling((bitis - DateTime.Now).TotalSeconds));
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        int bir = 1, yuvarlak = 2, akrilik = 3;
        DwmSetWindowAttribute(Handle, DWMWA_USE_IMMERSIVE_DARK_MODE, ref bir, 4);
        DwmSetWindowAttribute(Handle, DWMWA_WINDOW_CORNER_PREFERENCE, ref yuvarlak, 4);
        cam = DwmSetWindowAttribute(Handle, DWMWA_SYSTEMBACKDROP_TYPE, ref akrilik, 4) == 0;
        if (cam)
        {
            MARGINS m = new MARGINS { Left = -1, Right = -1, Top = -1, Bottom = -1 };
            cam = DwmExtendFrameIntoClientArea(Handle, ref m) == 0;
        }
        if (!cam) Opacity = 0.96;
    }

    protected override void OnPaintBackground(PaintEventArgs e) { }

    static GraphicsPath Yuvarlak(Rectangle r, int yc)
    {
        GraphicsPath g = new GraphicsPath();
        int d = yc * 2;
        g.AddArc(r.X, r.Y, d, d, 180, 90);
        g.AddArc(r.Right - d, r.Y, d, d, 270, 90);
        g.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        g.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
        g.CloseFigure();
        return g;
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;   // ClearType alfayi bozar
        g.CompositingQuality = CompositingQuality.HighQuality;

        // Zemin: akrilik ustunde hafif koyu ton (opak modda Windows koyu yuzey rengi).
        int fy = P(H - FOOTER);
        if (cam)
        {
            g.Clear(Color.Transparent);
            using (SolidBrush b = new SolidBrush(Color.FromArgb(150, 32, 32, 32))) g.FillRectangle(b, 0, 0, ClientSize.Width, fy);
            using (SolidBrush b = new SolidBrush(Color.FromArgb(200, 24, 24, 24))) g.FillRectangle(b, 0, fy, ClientSize.Width, ClientSize.Height - fy);
        }
        else
        {
            g.Clear(Color.FromArgb(43, 43, 43));
            using (SolidBrush b = new SolidBrush(Color.FromArgb(32, 32, 32))) g.FillRectangle(b, 0, fy, ClientSize.Width, ClientSize.Height - fy);
        }
        using (Pen p = new Pen(Color.FromArgb(28, 255, 255, 255), 1)) g.DrawLine(p, 0, fy, ClientSize.Width, fy);

        // Ikon (guc dugmesi) + baslik
        using (SolidBrush b = new SolidBrush(vurgu)) g.DrawString("", fIkon, b, P(PAD) - P(2), P(PAD) + P(2));
        using (SolidBrush b = new SolidBrush(Color.White)) g.DrawString(Baslik, fBaslik, b, P(PAD + 32), P(PAD - 2));

        // Mesaj
        RectangleF rm = new RectangleF(P(PAD), P(PAD + 42), P(W - PAD * 2), P(66));
        using (SolidBrush b = new SolidBrush(Color.FromArgb(220, 255, 255, 255))) g.DrawString(Mesaj, fMetin, b, rm);

        // Geri sayim
        int k = Kalan();
        string sayi = string.Format("{0}:{1:00}", k / 60, k % 60);
        using (SolidBrush b = new SolidBrush(Color.White)) g.DrawString(sayi, fSayac, b, P(PAD) - P(2), P(PAD + 116));
        SizeF sz = g.MeasureString(sayi, fSayac);
        using (SolidBrush b = new SolidBrush(Color.FromArgb(160, 255, 255, 255)))
            g.DrawString("içinde kapanacak", fMetin, b, P(PAD) + sz.Width, P(PAD + 130));

        // Dugmeler
        Dugme(g, rIptal, "Kapatmayı iptal et", true, ustte == 1, basili == 1);
        Dugme(g, rTamam, "Kapansın", false, ustte == 2, basili == 2);
    }

    void Dugme(Graphics g, Rectangle r, string yazi, bool birincil, bool hover, bool bas)
    {
        Color zemin, kenar, renk;
        if (birincil)
        {
            int a = bas ? 200 : hover ? 230 : 255;
            zemin = Color.FromArgb(a, vurgu);
            kenar = Color.FromArgb(40, 255, 255, 255);
            renk = Color.FromArgb(bas ? 160 : 255, 0, 0, 0);
        }
        else
        {
            zemin = Color.FromArgb(bas ? 8 : hover ? 24 : 15, 255, 255, 255);
            kenar = Color.FromArgb(24, 255, 255, 255);
            renk = Color.FromArgb(bas ? 170 : 255, 255, 255, 255);
        }
        using (GraphicsPath p = Yuvarlak(r, P(4)))
        {
            using (SolidBrush b = new SolidBrush(zemin)) g.FillPath(b, p);
            using (Pen k = new Pen(kenar, 1)) g.DrawPath(k, p);
        }
        using (StringFormat sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
        using (SolidBrush b = new SolidBrush(renk))
            g.DrawString(yazi, fDugme, b, r, sf);
    }

    int Hangi(Point p) { return rIptal.Contains(p) ? 1 : rTamam.Contains(p) ? 2 : 0; }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        base.OnMouseMove(e);
        int h = Hangi(e.Location);
        if (h != ustte) { ustte = h; Invalidate(); }
    }

    protected override void OnMouseLeave(EventArgs e)
    {
        base.OnMouseLeave(e);
        if (ustte != 0) { ustte = 0; Invalidate(); }
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        base.OnMouseDown(e);
        if (e.Button == MouseButtons.Left) { basili = Hangi(e.Location); Invalidate(); }
    }

    protected override void OnMouseUp(MouseEventArgs e)
    {
        base.OnMouseUp(e);
        int b = basili;
        basili = 0;
        Invalidate();
        if (b != 0 && b == Hangi(e.Location)) Tetikle(b);
    }

    protected override void OnKeyDown(KeyEventArgs e)
    {
        base.OnKeyDown(e);
        if (e.KeyCode == Keys.Enter) Tetikle(1);
        else if (e.KeyCode == Keys.Escape) Tetikle(2);
    }

    void Tetikle(int hangi)
    {
        EventHandler h = hangi == 1 ? Iptal : Kapansin;
        if (h != null) h(this, EventArgs.Empty);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            if (saat != null) saat.Dispose();
            foreach (Font f in new[] { fIkon, fBaslik, fMetin, fSayac, fDugme }) if (f != null) f.Dispose();
        }
        base.Dispose(disposing);
    }
}
