"""Geometria do Jarvis no Windows. Todas as medidas lógicas seguem a barra original."""
import ctypes
from ctypes import wintypes
import time

TAMANHOS = {"barra": (520, 54), "orbe": (520, 460), "mini": (165, 44)}
TOPO = 42
INICIO_HUD = 60
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def excluir_da_captura(hwnd):
    """Mantida para compatibilidade e testes. NÃO é chamada nas janelas do J.A.R.V.I.S.:
    WDA_EXCLUDEFROMCAPTURE foi removido para que HUD/Studio apareçam normalmente em
    prints e gravações de tela (fim da regressão de captura de tela)."""
    if not hwnd:
        return False
    try:
        u32 = ctypes.windll.user32
        try:
            u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            u32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        except Exception:
            pass
        return bool(u32.SetWindowDisplayAffinity(int(hwnd), WDA_EXCLUDEFROMCAPTURE))
    except Exception:
        return False


class JanelaFlutuante:
    def __init__(self, janela):
        self.janela = janela
        self.form = None
        self.modo = "barra"
        self.altura = 0
        self.opacidade_alvo = 0.88
        self.timer = None
        self.trans_timer = None
        self._trans_cfg = None
        self._entrar_com_animacao = False
        janela.events.before_show += self._preparar

    def _preparar(self):
        # O pywebview só inicializa o CLR e o formulário ao abrir a janela.
        from System.Drawing import Point, Size
        from System.Windows.Forms import Screen, Timer, SystemInformation

        self.form = self.janela.native
        self.timer = Timer()
        self.timer.Interval = 15
        self.timer.Tick += self._passo
        self.trans_timer = Timer()
        self.trans_timer.Interval = 15
        self.trans_timer.Tick += self._passo_transicao
        self.form.FormClosed += self._encerrar
        self.form.DpiChanged += self._dpi
        self.opacidade_alvo = 1.0 if SystemInformation.HighContrast else 0.88
        hwnd_hud = self.form.Handle.ToInt64()
        # DESATIVADO: janelas do Jarvis devem ficar visíveis em prints/gravações de tela.
        # excluir_da_captura(hwnd_hud)  # WDA_EXCLUDEFROMCAPTURE removido por regressão de captura de tela
        try:
            from System.Drawing import Icon
            from core.icon_gen import aplicar_icone_janela, gerar_icone_jarvis

            ico = gerar_icone_jarvis()
            self.form.Icon = Icon(str(ico))
            aplicar_icone_janela(hwnd_hud, ico)
        except Exception as exc:
            from core.logger import log_erro

            log_erro("hud", "Falha ao aplicar ícone no HUD flutuante", exc)
        area = Screen.PrimaryScreen.WorkingArea
        largo, alto = self._tamanho("barra")
        self.form.ClientSize = Size(largo, alto)
        x_alvo = area.Left + max(0, (area.Width - largo) // 2)
        y_alvo = max(area.Top, self._px(TOPO))
        if self._entrar_com_animacao:
            self._entrar_com_animacao = False
            y_ini = max(area.Top, y_alvo - self._px(24))
            self.form.Opacity = 0.0
            self.form.Location = Point(x_alvo, y_ini)
            self._recortar()
            self._iniciar_transicao(y_ini, y_alvo, 0.0, self.opacidade_alvo, 0.24, ocultar_no_fim=False)
        else:
            self.form.Opacity = self.opacidade_alvo
            self.form.Location = Point(x_alvo, y_alvo)
            self._recortar()

    def _encerrar(self, *_):
        if self.timer is not None:
            self.timer.Stop()
            self.timer.Dispose()
        if self.trans_timer is not None:
            self.trans_timer.Stop()
            self.trans_timer.Dispose()

    def _iniciar_transicao(self, y0, y1, op0, op1, duracao, ocultar_no_fim=False, y_restaurar=None):
        self._trans_cfg = {
            "y0": int(y0),
            "y1": int(y1),
            "op0": float(op0),
            "op1": float(op1),
            "inicio": time.monotonic(),
            "duracao": max(0.05, float(duracao)),
            "ocultar": bool(ocultar_no_fim),
            "y_restaurar": int(y_restaurar if y_restaurar is not None else y1),
        }
        self.trans_timer.Stop()
        self.trans_timer.Start()

    def _passo_transicao(self, *_):
        cfg = self._trans_cfg
        if not cfg or self.form is None:
            if self.trans_timer is not None:
                self.trans_timer.Stop()
            return
        t = min(1.0, (time.monotonic() - cfg["inicio"]) / cfg["duracao"])
        # Curva cubic ease-out suave estilo macOS / Claude / ChatGPT companion
        e = 1.0 - (1.0 - t) ** 3
        self.form.Top = round(cfg["y0"] + (cfg["y1"] - cfg["y0"]) * e)
        self.form.Opacity = max(0.0, min(1.0, cfg["op0"] + (cfg["op1"] - cfg["op0"]) * e))
        if t >= 1.0:
            self.trans_timer.Stop()
            self._trans_cfg = None
            if cfg["ocultar"]:
                self.form.Hide()
                self.form.Top = cfg["y_restaurar"]
                self.form.Opacity = self.opacidade_alvo

    def _dpi(self, *_):
        from System import Action
        self.form.BeginInvoke(Action(lambda: self._definir(self.modo, False)))

    def _px(self, medida):
        # WinForms pode reportar DeviceDpi=96 mesmo com o WebView a 125%.
        try:
            u32 = ctypes.windll.user32
            try:
                u32.GetDpiForWindow.argtypes = [wintypes.HWND]
                u32.GetDpiForWindow.restype = wintypes.UINT
            except Exception:
                pass
            dpi = u32.GetDpiForWindow(self.form.Handle.ToInt64()) or 96
        except Exception:
            dpi = 96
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

    def _form_pronto(self):
        return bool(self.form is not None and not getattr(self.form, "IsDisposed", False) and getattr(self.form, "IsHandleCreated", True))

    def definir(self, modo, animar=True):
        if modo not in TAMANHOS:
            return
        if self.timer is None or not self._form_pronto():
            self.janela.resize(*TAMANHOS[modo])
            return
        from System import Action
        self.form.Invoke(Action(lambda: self._definir(modo, animar)))

    def entrar_animado(self):
        """Exibe a barra flutuante no topo com transição suave (slide-down + fade-in)."""
        if not self._form_pronto() or self.trans_timer is None:
            self._entrar_com_animacao = True
            try:
                self.janela.show()
            except Exception:
                pass
            return
        from System import Action
        from System.Windows.Forms import Screen

        def _exec():
            if not self._form_pronto():
                return
            if self.form.Visible and self.form.Opacity >= self.opacidade_alvo - 0.05 and self._trans_cfg is None:
                return
            area = Screen.FromControl(self.form).WorkingArea
            y_alvo = max(area.Top, self._px(TOPO))
            y_ini = max(area.Top, y_alvo - self._px(24))
            self.form.Top = y_ini
            self.form.Opacity = 0.0
            self.form.Show()
            self._recortar()
            self._iniciar_transicao(y_ini, y_alvo, 0.0, self.opacidade_alvo, 0.24, ocultar_no_fim=False)

        self.form.Invoke(Action(_exec))

    def sair_animado(self):
        """Oculta a barra flutuante suavemente (slide-up + fade-out) ao restaurar o Chat principal."""
        if not self._form_pronto() or self.trans_timer is None:
            try:
                self.janela.hide()
            except Exception:
                pass
            return
        from System import Action
        from System.Windows.Forms import Screen

        def _exec():
            if not self._form_pronto() or not self.form.Visible:
                return
            area = Screen.FromControl(self.form).WorkingArea
            y_atual = self.form.Top
            y_alvo = max(area.Top, y_atual - self._px(16))
            y_rest = max(area.Top, self._px(TOPO))
            self._iniciar_transicao(
                y_atual, y_alvo, self.form.Opacity, 0.0, 0.16, ocultar_no_fim=True, y_restaurar=y_rest
            )

        self.form.Invoke(Action(_exec))
