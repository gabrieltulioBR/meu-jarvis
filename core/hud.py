"""Geometria do Jarvis no Windows. Todas as medidas lógicas seguem a barra original."""
import ctypes
import time

TAMANHOS = {"barra": (520, 54), "orbe": (520, 460), "mini": (165, 44)}
TOPO = 42
INICIO_HUD = 60
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def excluir_da_captura(hwnd):
    """Torna o HUD invisível para capturas de tela (mss/print), mantendo-o visível ao usuário."""
    if not hwnd:
        return False
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(int(hwnd), WDA_EXCLUDEFROMCAPTURE))
    except Exception:
        return False


class JanelaFlutuante:
    def __init__(self, janela):
        self.janela = janela
        self.modo = "barra"
        self.altura = 0
        self.timer = None
        janela.events.before_show += self._preparar

    def _preparar(self):
        # O pywebview só inicializa o CLR e o formulário ao abrir a janela.
        from System.Drawing import Point, Size
        from System.Windows.Forms import Screen, Timer, SystemInformation

        self.form = self.janela.native
        self.timer = Timer()
        self.timer.Interval = 15
        self.timer.Tick += self._passo
        self.form.FormClosed += self._encerrar
        self.form.DpiChanged += self._dpi
        self.form.Opacity = 1.0 if SystemInformation.HighContrast else 0.88
        excluir_da_captura(self.form.Handle.ToInt64())
        area = Screen.PrimaryScreen.WorkingArea
        largo, alto = self._tamanho("barra")
        self.form.ClientSize = Size(largo, alto)
        self.form.Location = Point(area.Left + max(0, (area.Width - largo) // 2),
                                   max(area.Top, self._px(TOPO)))
        self._recortar()

    def _encerrar(self, *_):
        self.timer.Stop()
        self.timer.Dispose()

    def _dpi(self, *_):
        from System import Action
        self.form.BeginInvoke(Action(lambda: self._definir(self.modo, False)))

    def _px(self, medida):
        # WinForms pode reportar DeviceDpi=96 mesmo com o WebView a 125%.
        dpi = ctypes.windll.user32.GetDpiForWindow(self.form.Handle.ToInt32()) or 96
        return round(medida * dpi / 96)

    def _tamanho(self, modo):
        return tuple(self._px(v) for v in TAMANHOS[modo])

    def _recortar(self):
        # A região nativa deixa livres os cantos e os 6 px entre barra e HUD.
        from System.Drawing import Region
        from System.Drawing.Drawing2D import GraphicsPath

        forma = GraphicsPath()

        def arredondar(y, largura, altura, diametro):
            d = min(altura, diametro)
            forma.StartFigure()
            for x, topo, angulo in [(0, y, 180), (largura-d, y, 270),
                                    (largura-d, y+altura-d, 0), (0, y+altura-d, 90)]:
                forma.AddArc(x, topo, d, d, angulo, 90)
            forma.CloseFigure()

        try:
            mini = self.modo == "mini"
            w, h = self._tamanho("mini" if mini else "barra")
            arredondar(0, w, h, h)
            if not mini and self.altura >= 2:
                arredondar(self._px(INICIO_HUD), w, self._px(self.altura), self._px(44))
            self.form.Region = Region(forma)
        finally:
            forma.Dispose()

    def _ajustar(self, modo):
        from System.Drawing import Rectangle
        from System.Windows.Forms import Screen

        area = Screen.FromControl(self.form).WorkingArea
        w, h = self._tamanho(modo)
        x = max(area.Left, min(self.form.Left, area.Right - w))
        y = max(area.Top, min(self.form.Top, area.Bottom - h))
        self.form.Bounds = Rectangle(x, y, w, h)

    def _passo(self, *_):
        t = min(1, (time.monotonic() - self.inicio) / self.duracao)
        self.altura = round(self.fim + (self.origem - self.fim) * (1 - t)**3)
        self._recortar()
        if t >= 1:
            self.timer.Stop()
            if self.modo == "barra":
                self._ajustar("barra")

    def _definir(self, modo, animar):
        self.timer.Stop()
        mini = self.modo == "mini" or modo == "mini"
        self.modo = modo
        self.fim = TAMANHOS["orbe"][1] - INICIO_HUD if modo == "orbe" else 0
        if not animar or mini or self.fim == self.altura:
            self.altura = self.fim
            self._ajustar(modo)
            self._recortar()
            return
        # A barra fica imóvel. Só o recorte se move, sem redimensionar o WebView a cada quadro.
        if modo == "orbe":
            self._ajustar(modo)
        self.origem = self.altura
        self.inicio = time.monotonic()
        self.duracao = .255 if self.fim else .18
        self.timer.Start()

    def definir(self, modo, animar=True):
        if modo not in TAMANHOS:
            return
        if self.timer is None:
            self.janela.resize(*TAMANHOS[modo])
            return
        from System import Action
        self.form.Invoke(Action(lambda: self._definir(modo, animar)))
