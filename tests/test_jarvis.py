import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import wave
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from PIL import Image

from core.commands import direto
from core.hud import WDA_EXCLUDEFROMCAPTURE, excluir_da_captura
from core.kokoro_tts import gerar_kokoro_wav, resetar_estado_kokoro
from core.overlay import (
    AC_SRC_ALPHA,
    CLICK_THROUGH_FLAGS,
    GWL_EXSTYLE,
    JarvisOverlay,
    OCR_HAND,
    OCR_NORMAL,
    SPI_SETCURSORS,
    ULW_ALPHA,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
    aplicar_click_through,
    aplicar_cursor_jarvis,
    controle_visual,
    desenhar_cursor_jarvis_rgba,
    imagem_rgba_para_bgra_premult,
    overlay,
    renderizar_quadro_argb,
    restaurar_cursor_windows,
)
from core.remote_bridge import RemoteBridgeServer, acesso_remoto_ativo, validar_token_bearer
from core.speech import HELLO, PREVIEW, Sintese, limpar, quebrar_frases
from core.tools import (
    TOOLS_SCHEMA,
    _abrir_via_startapps,
    _buscar_web_ddg,
    _gerar_pdf_fpdf,
    _ler_arquivo_markitdown,
    anotar_set_of_mark,
    clicar_elemento_id,
    controlar_mouse,
    controlar_navegador,
    definir_mapa_som,
    digitar_texto,
    enviar_whatsapp,
    enviar_whatsapp_inteligente,
    executar_ferramenta_estruturada,
    executar_git_gh,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
    listar_catalogo_ferramentas,
    obter_janela_real_usuario,
    obter_print_tela,
    pressionar_atalho,
    similaridade_contato,
)
from core.vision_auth import (
    cadastrar_rosto_dono,
    face_auth_ativo,
    rosto_cadastrado,
    verificar_rosto_dono,
)
from core.voice import (
    VoiceEngine,
    WAKE,
    detectar_barge_in,
    estimar_trecho_falado,
    gerar_bip_escuta,
    juntar_letras_soletradas,
)
from main import Cerebro, JarvisAPI, elevar_para_admin


class _FakeRect:
    def __init__(self, left, top, right, bottom):
        self.left, self.top, self.right, self.bottom = left, top, right, bottom


class _FakeCtrl:
    def __init__(self, tipo, nome, rect, children=None, auto_id="", classe="", offscreen=False):
        self.ControlTypeName = tipo
        self.Name = nome
        self.BoundingRectangle = rect
        self._children = children or []
        self.AutomationId = auto_id
        self.ClassName = classe
        self.IsOffscreen = offscreen

    def GetChildren(self):
        return self._children


class Teste(unittest.TestCase):
    def setUp(self):
        self._env_patch = patch.dict(os.environ, {"JARVIS_NO_OVERLAY": "1"})
        self._env_patch.start()

    def tearDown(self):
        self._env_patch.stop()

    def test_estrutura_modular_tools_e_contrato_estruturado(self):
        self.assertTrue(Path("core/tools/__init__.py").is_file())
        self.assertTrue(Path("core/tools/vision_uia.py").is_file())
        self.assertTrue(Path("core/tools/desktop.py").is_file())
        self.assertTrue(Path("core/tools/documents.py").is_file())
        self.assertTrue(Path("core/tools/web_system.py").is_file())
        self.assertFalse(Path("core/tools.py").exists())

        cat_vision = listar_catalogo_ferramentas("vision")
        self.assertIn("inspecionar_janela_ativa", cat_vision)
        self.assertIn("clicar_elemento_id", cat_vision)
        self.assertIn("obter_print_tela", cat_vision)

        res_ok = executar_ferramenta_estruturada("status_pc", {})
        self.assertEqual(set(res_ok.keys()), {"ok", "resumo", "dados", "proximo_passo"})
        self.assertTrue(res_ok["ok"])
        self.assertIn("CPU", res_ok["resumo"])

        res_err = executar_ferramenta_estruturada("ferramenta_inexistente", {})
        self.assertFalse(res_err["ok"])
        self.assertTrue(res_err["proximo_passo"])

    def test_hud_wda_exclude_from_capture(self):
        self.assertEqual(WDA_EXCLUDEFROMCAPTURE, 0x00000011)
        fake_u32 = Mock()
        fake_u32.SetWindowDisplayAffinity.return_value = 1
        with patch("core.hud.ctypes.windll", NS(user32=fake_u32)):
            self.assertTrue(excluir_da_captura(98765))
        fake_u32.SetWindowDisplayAffinity.assert_called_once_with(98765, 0x00000011)

    def test_z_order_exclui_pid_do_jarvis(self):
        meu_pid = os.getpid()
        janelas = {
            100: (meu_pid, "J.A.R.V.I.S.", (420, 42, 940, 502), 200),
            200: (9999, "WhatsApp", (0, 0, 1280, 800), 0),
        }

        class FakeU32:
            def GetTopWindow(self, _):
                return 100

            def IsWindowVisible(self, hwnd):
                return hwnd in janelas

            def IsIconic(self, _):
                return False

            def GetWindowThreadProcessId(self, hwnd, pid_ptr):
                pid_ptr._obj.value = janelas[hwnd][0]
                return 1

            def GetWindowTextLengthW(self, hwnd):
                return len(janelas[hwnd][1])

            def GetWindowTextW(self, hwnd, buf, n):
                buf.value = janelas[hwnd][1]
                return len(janelas[hwnd][1])

            def GetWindowRect(self, hwnd, rect_ptr):
                l, t, r, b = janelas[hwnd][2]
                rect_ptr._obj.left, rect_ptr._obj.top = l, t
                rect_ptr._obj.right, rect_ptr._obj.bottom = r, b
                return 1

            def GetWindow(self, hwnd, _):
                return janelas[hwnd][3]

        with patch("core.tools.vision_uia.ctypes.windll", NS(user32=FakeU32())), \
             patch("core.tools.vision_uia._nome_processo", return_value="WhatsApp.exe"):
            info = obter_janela_real_usuario(pid_ignorar=meu_pid)

        self.assertEqual(info["hwnd"], 200)
        self.assertEqual(info["pid"], 9999)
        self.assertEqual(info["titulo"], "WhatsApp")
        self.assertEqual(info["processo"], "WhatsApp.exe")

    def test_set_of_mark_e_clicar_elemento_id(self):
        img = Image.new("RGB", (600, 400), (20, 25, 35))
        elementos = [
            {"tipo": "ButtonControl", "nome": "Enviar", "automation_id": "SendBtn", "x": 500, "y": 350, "bbox": [460, 330, 540, 370]},
            {"tipo": "EditControl", "nome": "Mensagem", "automation_id": "MsgBox", "x": 240, "y": 350, "bbox": [100, 330, 380, 370]},
        ]
        anotada, mapa = anotar_set_of_mark(img, elementos, offset_x=0, offset_y=0)
        self.assertEqual(anotada.size, (600, 400))
        self.assertEqual(set(mapa.keys()), {1, 2})
        self.assertEqual((mapa[1]["nome"], mapa[1]["x"], mapa[1]["y"]), ("Enviar", 500, 350))
        # Garante que as caixas Set-of-Mark foram desenhadas (imagem difere da original)
        self.assertNotEqual(anotada.tobytes(), img.tobytes())

        definir_mapa_som(mapa, {"janela": "WhatsApp", "retangulo": [0, 0, 600, 400]})
        with patch("core.tools.vision_uia._hash_tela", side_effect=["h1", "h2"]), \
             patch("pyautogui.moveTo") as mock_move, \
             patch("pyautogui.click") as mock_click, \
             patch("core.tools.vision_uia.time.sleep"):
            res = clicar_elemento_id(1, acao="clicar")
        self.assertEqual(mock_move.call_args.args[:2], (500, 350))
        mock_click.assert_called_once_with(500, 350)
        self.assertIn("Tela atualizada", res)

    def test_obter_print_tela_e_controlar_navegador_cdp(self):
        with patch("core.tools.vision_uia._capturar_imagem", return_value=Image.new("RGB", (320, 180), (15, 20, 30))):
            p = obter_print_tela(salvar_arquivo=False, anotar_elementos=False)
        self.assertTrue(p["screenshot_b64"])
        self.assertIn("memória", p["texto"])

        abas_fake = [{"type": "page", "title": "GitHub", "url": "https://github.com", "webSocketDebuggerUrl": ""}]
        with patch("core.tools.desktop._consultar_abas_cdp", return_value=abas_fake):
            out = controlar_navegador(acao="listar_abas")
        self.assertIn("GitHub", out)
        self.assertIn("https://github.com", out)

    def test_remote_bridge_auth_e_endpoints(self):
        self.assertFalse(acesso_remoto_ativo())
        self.assertTrue(validar_token_bearer("Bearer segredo123", "segredo123"))
        self.assertFalse(validar_token_bearer("Bearer errado", "segredo123"))
        self.assertFalse(validar_token_bearer("Basic segredo123", "segredo123"))

        bridge = RemoteBridgeServer(
            executar_comando_cb=lambda cmd: (f"Executado: {cmd}", "PC"),
            obter_estado_cb=lambda: "idle",
            host="127.0.0.1",
            port=0,
            token="tok_teste_999",
        )
        porta = bridge.iniciar()
        base = f"http://127.0.0.1:{porta}"
        try:
            # 1) Sem token -> 401
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/status", timeout=3)
            self.assertEqual(ctx.exception.code, 401)

            headers = {"Authorization": "Bearer tok_teste_999"}
            amb_fake = {"janela": "VS Code", "processo": "Code.exe", "resumo": "Janela real em foco: 'VS Code'."}

            # 2) GET /status autenticado
            with patch("core.remote_bridge.resumo_ambiente_leve", return_value=amb_fake):
                req = urllib.request.Request(f"{base}/status", headers=headers)
                with urllib.request.urlopen(req, timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    st = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(st["ok"])
            self.assertEqual(st["janela_ativa"], "VS Code")

            # 3) GET /screenshot JPEG bruto
            with patch("core.remote_bridge._capturar_imagem", return_value=Image.new("RGB", (120, 80), (40, 80, 120))):
                req = urllib.request.Request(f"{base}/screenshot", headers=headers)
                with urllib.request.urlopen(req, timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Content-Type"), "image/jpeg")
                    raw = resp.read()
            self.assertTrue(raw.startswith(b"\xff\xd8"))

            # 4) GET /screenshot?som=true JSON com mapa Set-of-Mark
            insp_fake = {"janela": "WhatsApp", "processo": "WhatsApp.exe", "screenshot_b64": "B64SOM", "mapa_som": {1: {"nome": "Enviar", "x": 10, "y": 20}}, "total_elementos": 1}
            with patch("core.remote_bridge.inspecionar_janela_ativa", return_value=insp_fake):
                req = urllib.request.Request(f"{base}/screenshot?som=true", headers=headers)
                with urllib.request.urlopen(req, timeout=3) as resp:
                    som_res = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(som_res["ok"])
            self.assertEqual(som_res["total_elementos"], 1)

            # 5) POST /comando
            with patch("core.remote_bridge.resumo_ambiente_leve", return_value=amb_fake):
                body = json.dumps({"comando": "Status do PC"}).encode("utf-8")
                req = urllib.request.Request(
                    f"{base}/comando",
                    data=body,
                    headers={**headers, "Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    cmd_res = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(cmd_res["ok"])
            self.assertEqual(cmd_res["resposta"], "Executado: Status do PC")
        finally:
            bridge.parar()

    def test_local(self):
        executar = Mock(return_value="ok")
        self.assertEqual(direto("Jarvis!", executar), HELLO)
        self.assertIn(":", direto("Járvis, que horas são?", executar))
        self.assertIsNone(direto("Não abra o navegador", executar))
        self.assertIsNone(direto("Abra o navegador e pesquise Python", executar))
        executar.assert_not_called()
        self.assertEqual(direto("Abra o VS Code", executar), "ok")
        executar.assert_called_once_with("abrir_app", {"alvo": "VS Code"})
        direto("Pesquise no YouTube música boa", executar)
        executar.assert_called_with("abrir_app", {"tipo": "youtube", "alvo": "música boa"})
        direto("Próxima música!", executar)
        executar.assert_called_with("controlar_midia", {"acao": "next"})
        direto("Abrir teclado virtual", executar)
        executar.assert_called_with("abrir_teclado_virtual", {})

    def test_wake(self):
        self.assertTrue(WAKE.match("Ei, Járvis. Está aí?"))
        self.assertFalse(WAKE.match("Ok Google"))
        self.assertFalse(WAKE.match("O filme do Jarvis"))

    def test_juntar_letras_soletradas(self):
        self.assertEqual(juntar_letras_soletradas("H A L L A N"), "Hallan")
        self.assertEqual(
            juntar_letras_soletradas("Mande mensagem para H A L L A N Anderson"),
            "Mande mensagem para Hallan Anderson",
        )
        self.assertEqual(juntar_letras_soletradas("normas A B N T"), "normas ABNT")
        self.assertEqual(juntar_letras_soletradas("o carro e a casa"), "o carro e a casa")

    def test_limpeza_e_quebra_frases(self):
        self.assertEqual(limpar("**Ação** 55% https://exemplo.com 🛠"), "Ação 55 por cento")
        self.assertIn("horas", limpar("São 14:05."))
        self.assertIn("a bê êne tê", limpar("Normas ABNT"))
        frases = quebrar_frases("Primeira frase curta. Segunda frase! Terceira pergunta?", limite=120)
        self.assertEqual(frases, ["Primeira frase curta.", "Segunda frase!", "Terceira pergunta?"])
        unico = quebrar_frases("Primeira frase. Segunda frase.", limite=220, permitir_bloco_unico=True)
        self.assertEqual(unico, ["Primeira frase. Segunda frase."])

    def test_clipes(self):
        with patch("core.speech._edge", side_effect=AssertionError):
            for modo in ("rapida", "rvc"):
                for frase in (PREVIEW, HELLO, "Desligando.", "Ok, senhor."):
                    wav = Sintese().gerar(frase, modo, threading.Event(), self.fail)
                    with wave.open(io.BytesIO(wav)) as f:
                        self.assertEqual((f.getnchannels(), f.getsampwidth()), (1, 2))
                        self.assertGreater(f.getnframes(), 10000)

    def test_rvc_hibrido_fallback_offline_sem_aviso(self):
        def fake_offline(texto, dest):
            with wave.open(str(dest), "wb") as f:
                f.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                f.writeframes(b"\x00\x00" * 4800)
            return "piper"

        def fake_rvc(origem, saida, cancel):
            with wave.open(str(saida), "wb") as f:
                f.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                f.writeframes(b"\x01\x00" * 9600)
            return True

        def fake_ffmpeg(*args, **kwargs):
            out_path = Path(args[-1])
            with wave.open(str(out_path), "wb") as f:
                f.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                f.writeframes(b"\x02\x00" * 4800)

        aviso = Mock()
        sintese = Sintese()
        sintese.rvc.converter = Mock(side_effect=fake_rvc)
        with patch("core.speech._edge", side_effect=TimeoutError("sem rede")), \
             patch("core.speech._gerar_base_offline", side_effect=fake_offline) as mock_off, \
             patch("core.speech._run", side_effect=fake_ffmpeg):
            wav = sintese.gerar("Teste de voz offline com timbre oficial.", "rvc", threading.Event(), aviso)

        self.assertIsNotNone(wav)
        mock_off.assert_called_once()
        sintese.rvc.converter.assert_called_once()
        aviso.assert_not_called()

    def test_kokoro_offline_e_preview(self):
        def fake_kokoro(texto, destino, genero):
            with wave.open(destino, "wb") as f:
                f.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                f.writeframes(b"\x00\x00" * 4800)
            return True

        with patch("core.speech._edge", side_effect=AssertionError), \
             patch("core.speech.gerar_kokoro_wav", side_effect=fake_kokoro) as mock_kokoro:
            wav = Sintese().gerar(PREVIEW, "kokoro_f", threading.Event(), self.fail)
            mock_kokoro.assert_called_once()
            self.assertEqual(mock_kokoro.call_args.args[2], "F")
            with wave.open(io.BytesIO(wav)) as f:
                self.assertEqual((f.getnchannels(), f.getsampwidth(), f.getframerate()), (1, 2, 24000))

    def test_kokoro_desativa_apos_falha_sessao(self):
        resetar_estado_kokoro()
        with patch("core.kokoro_tts.kokoro_runtime_disponivel", return_value=False):
            self.assertFalse(gerar_kokoro_wav("Teste", "out.wav", "M"))
            self.assertFalse(gerar_kokoro_wav("Teste 2", "out2.wav", "M"))
        resetar_estado_kokoro()

    def test_modos_padrao_rvc_e_api_bridge(self):
        with patch("main.kokoro_instalado", return_value=True), \
             patch("main.rvc_disponivel", return_value=True):
            api = JarvisAPI()
            modos = api._modos()
            self.assertIn("rvc", modos)
            self.assertIn("kokoro_m", modos)
            self.assertIn("kokoro_f", modos)
            self.assertEqual(api._voice.modo, "rvc")
            self.assertFalse(api.configuracao()["acesso_remoto"])

    def test_tools_schema_completo(self):
        nomes = {t["function"]["name"] for t in TOOLS_SCHEMA}
        esperadas = {
            "inspecionar_janela_ativa",
            "clicar_elemento_id",
            "interagir_elemento_ui",
            "obter_print_tela",
            "controlar_navegador",
            "digitar_texto",
            "pressionar_atalho",
            "controlar_mouse",
            "focar_janela",
            "abrir_teclado_virtual",
            "enviar_whatsapp",
            "executar_git_gh",
            "criar_pdf",
            "pesquisar_web",
        }
        self.assertTrue(esperadas.issubset(nomes))

    def test_overlay_argb_e_cursor_sistema_win32(self):
        self.assertEqual(ULW_ALPHA, 0x00000002)
        self.assertEqual(AC_SRC_ALPHA, 0x01)
        fake_user32 = Mock()
        fake_user32.GetWindowLongW.return_value = 0x00000100
        with patch("core.overlay.ctypes.windll", NS(user32=fake_user32)):
            novo = aplicar_click_through(12345)
        esperado = (
            0x00000100
            | WS_EX_LAYERED
            | WS_EX_TRANSPARENT
            | WS_EX_TOPMOST
            | WS_EX_TOOLWINDOW
            | WS_EX_NOACTIVATE
        )
        self.assertEqual(novo, esperado)
        self.assertEqual(novo & CLICK_THROUGH_FLAGS, CLICK_THROUGH_FLAGS)
        fake_user32.SetWindowLongW.assert_called_once_with(12345, GWL_EXSTYLE, esperado)

        img = renderizar_quadro_argb(640, 360, 0.5)
        self.assertEqual((img.mode, img.size), ("RGBA", (640, 360)))
        alfa = list(img.getchannel("A").get_flattened_data())
        self.assertTrue(any(0 < a < 255 for a in alfa))
        self.assertEqual(img.getpixel((320, 180))[3], 0)

        cur_img = desenhar_cursor_jarvis_rgba(32)
        self.assertEqual((cur_img.mode, cur_img.size), ("RGBA", (32, 32)))
        mock_u32 = Mock()
        mock_u32.SetSystemCursor.return_value = 1
        mock_u32.SystemParametersInfoW.return_value = 1
        with patch("core.overlay._configurar_win32", return_value=(mock_u32, Mock(), Mock())), \
             patch("core.overlay.criar_hcursor_rgba", side_effect=[101, 102]):
            self.assertTrue(aplicar_cursor_jarvis())
            self.assertTrue(restaurar_cursor_windows())
        mock_u32.SetSystemCursor.assert_any_call(101, OCR_NORMAL)
        mock_u32.SetSystemCursor.assert_any_call(102, OCR_HAND)
        mock_u32.SystemParametersInfoW.assert_called_once_with(SPI_SETCURSORS, 0, None, 0)

        px_img = Image.new("RGBA", (1, 1), (200, 100, 50, 128))
        self.assertEqual(list(imagem_rgba_para_bgra_premult(px_img)), [25, 50, 100, 128])

        try:
            with controle_visual("JARVIS"):
                self.assertTrue(overlay.ativo)
                raise RuntimeError("falha simulada")
        except RuntimeError:
            pass
        self.assertFalse(overlay.ativo)

    def test_inspecao_uia_e_interacao(self):
        btn_enviar = _FakeCtrl("ButtonControl", "Enviar", _FakeRect(800, 500, 900, 540))
        edt_busca = _FakeCtrl("EditControl", "Pesquisar", _FakeRect(100, 80, 340, 120))
        item_hallan = _FakeCtrl("ListItemControl", "Hallan Anderson", _FakeRect(80, 160, 340, 220))
        janela_fake = _FakeCtrl(
            "WindowControl",
            "WhatsApp",
            _FakeRect(0, 0, 1200, 800),
            children=[edt_busca, item_hallan, btn_enviar],
            classe="ApplicationFrameWindow",
        )
        fake_auto = NS(
            UIAutomationInitializerInThread=lambda debug=False: nullcontext(),
            ControlFromHandle=lambda h: janela_fake,
            GetForegroundControl=lambda: janela_fake,
        )
        info_z = {"hwnd": 200, "pid": 9999, "processo": "WhatsApp.exe", "titulo": "WhatsApp", "retangulo": [0, 0, 1200, 800]}
        with patch("core.tools.vision_uia.obter_janela_real_usuario", return_value=info_z), \
             patch.dict("sys.modules", {"uiautomation": fake_auto}), \
             patch("core.tools.vision_uia._capturar_imagem", return_value=Image.new("RGB", (320, 200), (10, 20, 30))):
            dados = inspecionar_janela_ativa(incluir_screenshot=True, set_of_mark=True)

        self.assertEqual(dados["janela"], "WhatsApp")
        self.assertEqual(dados["total_elementos"], 3)
        self.assertEqual(len(dados["mapa_som"]), 3)
        self.assertTrue(dados.get("screenshot_b64"))
        txt = formatar_inspecao_texto(dados)
        self.assertIn("ButtonControl 'Enviar' -> (850, 520)", txt)

        with patch("core.tools.vision_uia.inspecionar_janela_ativa", return_value=dados), \
             patch("core.tools.vision_uia._hash_tela", side_effect=["hash_antes", "hash_depois"]), \
             patch("pyautogui.moveTo") as mock_move, \
             patch("pyautogui.click") as mock_click, \
             patch("core.tools.vision_uia.time.sleep"):
            res = interagir_elemento_ui("Enviar", acao="clicar")
        self.assertEqual(mock_move.call_args.args[:2], (850, 520))
        mock_click.assert_called_once_with(850, 520)
        self.assertIn("Tela atualizada", res)

    def test_whatsapp_som_e_correspondencia_fonetica(self):
        self.assertGreaterEqual(similaridade_contato("Hallan Anderson", "Alan Anderson"), 0.72)
        self.assertLess(similaridade_contato("Maria Silva", "Alan Anderson"), 0.72)

        insp_inicial = {
            "janela": "WhatsApp",
            "retangulo": [0, 0, 1200, 800],
            "elementos": [
                {"tipo": "EditControl", "nome": "Pesquisar ou começar nova conversa", "automation_id": "SearchBox", "x": 180, "y": 95},
            ],
        }
        insp_busca = {
            "janela": "WhatsApp",
            "retangulo": [0, 0, 1200, 800],
            "elementos": [
                {"tipo": "TextControl", "nome": "Conversas", "automation_id": "", "x": 120, "y": 140},
                {"tipo": "GroupControl", "nome": "Hallan Anderson • Online", "automation_id": "", "x": 190, "y": 210},
            ],
        }
        insp_chat = {
            "janela": "WhatsApp",
            "retangulo": [0, 0, 1200, 800],
            "elementos": [
                {"tipo": "TextControl", "nome": "Hallan Anderson", "automation_id": "HeaderTitle", "x": 520, "y": 60},
                {"tipo": "EditControl", "nome": "Digite uma mensagem", "automation_id": "InputBar", "x": 650, "y": 740},
            ],
        }
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=True), \
             patch("core.tools.desktop.inspecionar_janela_ativa", side_effect=[insp_inicial, insp_busca, insp_chat]), \
             patch("pyperclip.copy") as mock_copy, \
             patch("pyautogui.moveTo") as mock_move, \
             patch("pyautogui.click") as mock_click, \
             patch("pyautogui.hotkey"), \
             patch("pyautogui.press") as mock_press, \
             patch("core.tools.desktop.time.sleep"):
            res = enviar_whatsapp("Alan Anderson", "Fala Hallan, tudo certo?")

        self.assertIn("conversa confirmada", res)
        mock_copy.assert_any_call("Alan Anderson")
        mock_copy.assert_any_call("Fala Hallan, tudo certo?")
        mock_click.assert_any_call(190, 210)
        mock_click.assert_any_call(650, 740)
        mock_press.assert_called_with("enter")
        self.assertTrue(all(c.kwargs.get("duration") == 0.35 for c in mock_move.call_args_list))

        vazio = {"janela": "WhatsApp", "retangulo": [0, 0, 1200, 800], "elementos": []}
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=True), \
             patch("core.tools.desktop.inspecionar_janela_ativa", return_value=vazio), \
             patch("pyperclip.copy"), \
             patch("pyautogui.hotkey"), \
             patch("pyautogui.press") as mock_press_err, \
             patch("core.tools.desktop.time.sleep"):
            res_err = enviar_whatsapp_inteligente("Contato Inexistente", "Oi", timeout_busca=0.05)
        self.assertIn("Nenhuma mensagem foi enviada", res_err)
        mock_press_err.assert_not_called()

    def test_digitar_texto(self):
        with patch("pyperclip.copy") as mock_copy, \
             patch("pyautogui.hotkey") as mock_hotkey, \
             patch("pyautogui.press") as mock_press, \
             patch("core.tools.desktop.time.sleep"):
            res = digitar_texto("Olá, ação e coração!", pressionar_enter=True)
            mock_copy.assert_called_once_with("Olá, ação e coração!")
            mock_hotkey.assert_called_once_with("ctrl", "v")
            mock_press.assert_called_once_with("enter")
            self.assertIn("enviado", res)

    def test_pressionar_atalho_e_mouse(self):
        with patch("pyautogui.hotkey") as mock_hotkey, \
             patch("pyautogui.press") as mock_press, \
             patch("pyautogui.scroll") as mock_scroll:
            pressionar_atalho(["control", "f"])
            mock_hotkey.assert_called_once_with("ctrl", "f")
            pressionar_atalho(["enter"])
            mock_press.assert_called_once_with("enter")
            controlar_mouse("rolar", scroll=-240)
            mock_scroll.assert_called_once_with(-240, x=None, y=None)

    def test_pesquisar_web_ddgs_extract(self):
        fake_ddg = Mock()
        fake_ddg.text.return_value = [
            {"title": "Python 3.15", "body": "Novidades do Python", "href": "https://exemplo.org/py"}
        ]
        fake_ddg.extract.return_value = {"content": "Texto extraído em markdown limpo."}
        with patch("ddgs.DDGS", return_value=fake_ddg):
            out = _buscar_web_ddg("Python 3.15", extrair_conteudo=True)
        self.assertIn("Python 3.15", out)
        self.assertIn("Texto extraído em markdown limpo.", out)
        fake_ddg.extract.assert_called_once_with("https://exemplo.org/py", fmt="text_markdown")

    def test_executar_git_gh_seguranca(self):
        self.assertIn("Apenas comandos", executar_git_gh("rm -rf /"))
        fake_res = NS(stdout="On branch main", stderr="")
        with patch("core.tools.web_system.shutil.which", return_value="git.exe"), \
             patch("core.tools.web_system.subprocess.run", return_value=fake_res) as mock_run:
            out = executar_git_gh("git status")
            self.assertEqual(out, "On branch main")
            self.assertFalse(mock_run.call_args.kwargs.get("shell", True))
            self.assertEqual(mock_run.call_args.args[0], ["git.exe", "status"])

    def test_criar_pdf_abnt_e_linhas_longas(self):
        conteudo = (
            "# 1 INTRODUÇÃO\n\n"
            "Este trabalho demonstra a formatação acadêmica conforme a norma ABNT NBR 14724.\n\n"
            "PalavraGiganteSemEspacos_" + ("A" * 160) + "\n\n"
            "- Item um de exemplo\n\n"
            "# 2 CONCLUSÃO\n\n"
            + ("Parágrafo desenvolvido para validar múltiplas páginas no documento ABNT. " * 45)
        )
        with tempfile.TemporaryDirectory() as tmp:
            caminho_abnt = os.path.join(tmp, "trabalho_abnt.pdf")
            _gerar_pdf_fpdf("Trabalho Acadêmico ABNT", conteudo, caminho_abnt, abnt=True)
            dados = Path(caminho_abnt).read_bytes()
            self.assertTrue(dados.startswith(b"%PDF-"))
            self.assertGreater(len(dados), 2000)

    def test_ler_arquivo_path_import(self):
        msg = _ler_arquivo_markitdown("arquivo_inexistente_teste_jarvis_12345.pdf")
        self.assertIn("Arquivo não encontrado", msg)

    def test_startapps_sanitizacao_e_shell_false(self):
        fake_res = NS(stdout='{"Name": "Calc", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"}')
        with patch("core.tools.desktop.subprocess.run", return_value=fake_res) as mock_run, \
             patch("core.tools.desktop.subprocess.Popen") as mock_popen:
            out = _abrir_via_startapps("Calc'; rm -rf /; $(whoami)")
            self.assertIn("Calc", out)
            env_passed = mock_run.call_args.kwargs["env"]
            self.assertNotIn("'", env_passed["JARVIS_APP_SEARCH"])
            self.assertNotIn("$", env_passed["JARVIS_APP_SEARCH"])
            self.assertNotIn(";", env_passed["JARVIS_APP_SEARCH"])
            self.assertFalse(mock_popen.call_args.kwargs.get("shell", True))

    def test_barge_in_bip_e_continuidade_pos_interrupcao(self):
        self.assertFalse(detectar_barge_in(rms=1400, limiar_base=300, nivel_saida_rms=1000))
        self.assertTrue(detectar_barge_in(rms=2100, limiar_base=300, nivel_saida_rms=1000))
        bip = gerar_bip_escuta(sr=24000, duracao_s=0.05, volume=0.08)
        self.assertEqual(len(bip), 1200)
        self.assertEqual(estimar_trecho_falado("Olá senhor tudo pronto para começar", 0.5), "Olá senhor tudo")

        api = JarvisAPI()
        api._voice.modo = "mudo"
        api._js = Mock()
        api._voice._frases_concluidas = ["A temperatura hoje em São Paulo"]
        api._voice._frase_em_curso = "está em vinte e cinco graus"
        api._voice._progresso_em_curso = 0.5
        with patch("core.voice.tocar_bip_escuta") as mock_bip, patch("core.voice.sd.stop"):
            api._voice.interromper_turno(tocar_bip=True)
        mock_bip.assert_called_once()
        api._ia.responder = Mock(return_value=("Certo, mudei de assunto.", "Groq"))
        api.enviar_comando("Esquece o clima, abre a calculadora")
        self.assertTrue(
            any("[Interrompido pelo usuário após dizer:" in m.get("content", "") for m in api._ia.historico)
        )

    def test_cerebro_ambiente_automatico_e_inspecao_contextual(self):
        brain = Cerebro()
        c = Mock()
        c.chat.completions.create.return_value = NS(
            choices=[NS(message=NS(content="Vi Hallan Anderson na tela e enviei.", tool_calls=None))]
        )
        brain.cliente = Mock(return_value=c)
        chamadas_tool = []

        def fake_exec(nome, args):
            chamadas_tool.append((nome, args))
            return {
                "texto": "Janela real: 'WhatsApp'\n[1] ListItemControl 'Hallan Anderson' -> (180, 210)",
                "screenshot_b64": "CTX_IMG_B64",
            }

        amb = {"janela": "WhatsApp", "processo": "WhatsApp.exe", "resumo": "Janela real em foco: 'WhatsApp' (WhatsApp.exe)."}
        with patch("main.prompt", return_value="teste"), \
             patch("main.resumo_ambiente_leve", return_value=amb):
            resp, origem = brain.responder("manda pra ele um oi", fake_exec)

        self.assertEqual(origem, "Groq")
        self.assertIn("Hallan Anderson", resp)
        self.assertEqual(chamadas_tool[0], ("inspecionar_janela_ativa", {"incluir_screenshot": True, "set_of_mark": True}))
        kwargs = c.chat.completions.create.call_args.kwargs
        self.assertIn("[AMBIENTE ATUAL]", kwargs["messages"][0]["content"])
        self.assertEqual(kwargs["model"], "meta-llama/llama-4-scout-17b-16e-instruct")

    def test_elevacao_uac_admin(self):
        fake_shell32 = Mock()
        fake_shell32.ShellExecuteW.return_value = 42
        with patch("main.ctypes.windll", NS(shell32=fake_shell32)):
            self.assertTrue(elevar_para_admin("main.py"))
        self.assertEqual(fake_shell32.ShellExecuteW.call_args.args[1], "runas")

    def test_vision_auth_zero_ram_e_cadastro(self):
        self.assertFalse(face_auth_ativo())
        res = verificar_rosto_dono()
        self.assertTrue(res["autorizado"])
        self.assertFalse(res["ativo"])
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "foto.jpg"
            Image.new("RGB", (80, 80), (50, 90, 140)).save(src, format="JPEG")
            dest = Path(tmp) / "owner_face.jpg"
            cad = cadastrar_rosto_dono(origem_imagem=str(src), destino=str(dest))
            self.assertTrue(cad["ok"])
            self.assertTrue(rosto_cadastrado(dest))

    def test_modo_autonomo_e_recusa(self):
        api = JarvisAPI()
        api._window = Mock()
        api._window.create_confirmation_dialog.return_value = False
        self.assertTrue(api._modo_autonomo)
        with patch("main.executar_ferramenta", return_value="OK") as tool:
            self.assertEqual(api._ferramenta("executar_powershell", {"comando": "Get-Date"}), "OK")
            tool.assert_called_once()
        api._modo_autonomo = False
        with patch("main.executar_ferramenta") as tool:
            self.assertEqual(api._ferramenta("executar_powershell", {"comando": "Get-Date"}), "Operação cancelada.")
            tool.assert_not_called()

    @patch("main.prompt", return_value="teste")
    def test_cerebro_documento_4096_tokens(self, _):
        brain = Cerebro()
        c = Mock()
        c.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="Pronto.", tool_calls=None))])
        brain.cliente = Mock(return_value=c)
        with patch("main.resumo_ambiente_leve", return_value={"resumo": "Janela real em foco: 'Desktop'."}):
            brain.responder("Crie um trabalho em PDF nas normas ABNT de 3 páginas", Mock())
        kwargs = c.chat.completions.create.call_args.kwargs
        self.assertEqual(kwargs["max_tokens"], 4096)
        self.assertIn("ABNT", kwargs["messages"][0]["content"])

    @patch("main.prompt", return_value="teste")
    def test_repeticao_e_fallback(self, _):
        brain = Cerebro()
        c = Mock()
        brain.cliente = Mock(return_value=c)
        tool = Mock(return_value="Salvei.")
        tc = NS(id="1", function=NS(name="gerenciar_memoria", arguments='{"acao":"salvar","conteudo":"teste"}'))
        c.chat.completions.create.side_effect = [
            NS(choices=[NS(message=NS(content="", tool_calls=[tc]))]),
            TimeoutError(),
        ]
        with patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            self.assertEqual(brain.responder("Salve teste", tool), ("Salvei.", "PC"))

        brain2 = Cerebro()
        c2 = Mock()
        c2.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="Oi", tool_calls=None))])
        brain2.cliente = Mock(side_effect=[None, None, None, c2])
        with patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            self.assertEqual(brain2.responder("Uma pergunta", Mock()), ("Oi", "Ollama"))
        self.assertNotIn("tools", c2.chat.completions.create.call_args.kwargs)
