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
from core.connectivity import MonitorConectividade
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
from core.speech import HELLO, PREVIEW, Sintese, limpar, quebrar_frases, validar_wav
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
    localizar_janela_app,
    obter_janela_real_usuario,
    obter_print_tela,
    pressionar_atalho,
    separar_contato_e_mensagem,
    similaridade_contato,
)
from core.vision_auth import (
    cadastrar_rosto_dono,
    face_auth_ativo,
    rosto_cadastrado,
    verificar_rosto_dono,
)
from core.voice import (
    PROMPT_STT_BILINGUE,
    VoiceEngine,
    WAKE,
    detectar_barge_in,
    estimar_trecho_falado,
    gerar_bip_escuta,
    juntar_letras_soletradas,
)
from main import Cerebro, JarvisAPI, elevar_para_admin, sanitizar_segredos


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


def _wav_valido(frames=4800, sr=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setparams((1, 2, sr, 0, "NONE", "not compressed"))
        f.writeframes(b"\x01\x00" * frames)
    return buf.getvalue()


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

    def test_z_order_filtra_jarvis_yasbbar_toolwindow_e_barra_fina(self):
        meu_pid = os.getpid()
        # hwnd: (pid, titulo, classe, processo, ex_style, rect, next_hwnd)
        janelas = {
            100: (meu_pid, "J.A.R.V.I.S.", "WindowsForms", "pythonw.exe", 0, (420, 42, 940, 502), 110),
            110: (2222, "YasbBar", "Qt672QWindowToolSaveBits", "yasb.exe", 0, (0, 0, 1920, 38), 120),
            120: (3333, "Barra Topo", "CustomDock", "dock.exe", 0, (0, 0, 1920, 55), 130),
            130: (4444, "Painel Flutuante", "ToolClass", "app.exe", WS_EX_TOOLWINDOW, (50, 50, 400, 400), 200),
            200: (9999, "WhatsApp", "ApplicationFrameWindow", "WhatsApp.exe", 0, (0, 0, 1280, 800), 0),
        }

        class FakeU32:
            def GetSystemMetrics(self, _):
                return 1080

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

            def GetClassNameW(self, hwnd, buf, n):
                buf.value = janelas[hwnd][2]
                return len(janelas[hwnd][2])

            def GetWindowLongW(self, hwnd, _):
                return janelas[hwnd][4]

            def GetWindowRect(self, hwnd, rect_ptr):
                l, t, r, b = janelas[hwnd][5]
                rect_ptr._obj.left, rect_ptr._obj.top = l, t
                rect_ptr._obj.right, rect_ptr._obj.bottom = r, b
                return 1

            def GetWindow(self, hwnd, _):
                return janelas[hwnd][6]

            def EnumWindows(self, cb, _):
                for h in janelas:
                    if not cb(h, 0):
                        break
                return 1

        mapa_proc = {v[0]: v[3] for v in janelas.values()}
        with patch("core.tools.vision_uia.ctypes.windll", NS(user32=FakeU32())), \
             patch("core.tools.vision_uia._nome_processo", side_effect=lambda p: mapa_proc.get(int(p), "")):
            info = obter_janela_real_usuario(pid_ignorar=meu_pid)
            direta = localizar_janela_app("WhatsApp", pid_ignorar=meu_pid)

        self.assertEqual(info["hwnd"], 200)
        self.assertEqual(info["titulo"], "WhatsApp")
        self.assertEqual(info["processo"], "WhatsApp.exe")
        self.assertEqual(direta["hwnd"], 200)

    def test_conectividade_hibrida_e_stt_bilingue(self):
        mudancas = []
        mon = MonitorConectividade(intervalo=60.0)
        mon.registrar_callback(mudancas.append)
        with patch("core.connectivity._sondar_internet", return_value=True):
            self.assertTrue(mon.esta_online(forcar=True))
            self.assertEqual(mon.status(), "online")
        mon.reportar_falha_rede()
        self.assertFalse(mon.esta_online())
        self.assertEqual(mon.status(), "offline")
        self.assertEqual(mudancas, ["offline"])
        mon.reportar_sucesso_rede()
        self.assertEqual(mudancas, ["offline", "online"])

        # Online -> Groq whisper-large-v3 SEM language='pt' + prompt bilíngue
        fake_groq = Mock()
        fake_groq.audio.transcriptions.create.return_value = NS(text="Abre Stranger Things no Firefox")
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, fake_groq)
        with patch("core.voice.esta_online", return_value=True), \
             patch("core.voice.reportar_sucesso_rede"):
            txt = voz.transcrever(b"\x00\x00" * 1600)
        self.assertEqual(txt, "Abre Stranger Things no Firefox")
        kwargs = fake_groq.audio.transcriptions.create.call_args.kwargs
        self.assertEqual(kwargs["model"], "whisper-large-v3")
        self.assertNotIn("language", kwargs)
        self.assertEqual(kwargs["prompt"], PROMPT_STT_BILINGUE)

        # Offline -> alterna automaticamente para motor local sem chamar Groq
        fake_groq.reset_mock()
        with patch("core.voice.esta_online", return_value=False), \
             patch.object(voz, "_transcrever_offline", return_value="status do pc") as mock_off:
            txt_off = voz.transcrever(b"\x00\x00" * 1600)
        self.assertEqual(txt_off, "status do pc")
        fake_groq.audio.transcriptions.create.assert_not_called()
        mock_off.assert_called_once()

    def test_validacao_wav_e_fallback_voz_sem_silenciar(self):
        self.assertFalse(validar_wav(b""))
        self.assertFalse(validar_wav(b"RIFF" + b"\x00" * 200))
        self.assertFalse(validar_wav(b"NOT_A_WAV" * 300))
        self.assertTrue(validar_wav(_wav_valido()))

        # Se RVC falhar na conversão, toca a base tratada sem nunca ficar mudo
        def fake_offline(texto, dest, genero="M", cancel=None):
            Path(dest).write_bytes(_wav_valido())
            return "sapi"

        sintese = Sintese()
        sintese.rvc.converter = Mock(return_value=False)
        with patch("core.speech.esta_online", return_value=False), \
             patch("core.speech._gerar_base_offline", side_effect=fake_offline), \
             patch.object(sintese, "_tratar_com_ffmpeg", return_value=_wav_valido()):
            wav = sintese.gerar("Teste sem silêncio no fallback RVC.", "rvc", threading.Event(), Mock())
        self.assertTrue(validar_wav(wav))
        self.assertTrue(sintese.ultimo_motor)

    def test_separar_contato_e_mensagem_whatsapp(self):
        self.assertEqual(separar_contato_e_mensagem("MANMISOI", ""), ("Manmis", "Oi"))
        self.assertEqual(separar_contato_e_mensagem("Manmis oi tudo bem", ""), ("Manmis", "oi tudo bem"))
        self.assertEqual(separar_contato_e_mensagem("Hallan Anderson", "Fala!"), ("Hallan Anderson", "Fala!"))

    def test_controlar_navegador_firefox(self):
        info_ff = {"hwnd": 555, "pid": 7777, "processo": "firefox.exe", "titulo": "Mozilla Firefox", "retangulo": [0, 0, 1280, 720]}
        with patch("core.tools.desktop._executar_marionette", return_value=None), \
             patch("core.tools.desktop._focar_ou_abrir_firefox", return_value=info_ff), \
             patch("pyperclip.copy") as mock_copy, \
             patch("pyautogui.hotkey") as mock_hotkey, \
             patch("pyautogui.press") as mock_press, \
             patch("core.tools.desktop.time.sleep"):
            r_url = controlar_navegador("abrir_url", alvo="github.com")
            self.assertIn("Mozilla Firefox", r_url)
            mock_hotkey.assert_any_call("ctrl", "l")
            mock_copy.assert_any_call("https://github.com")
            mock_press.assert_any_call("enter")

            r_find = controlar_navegador("pesquisar_pagina", alvo="Stranger Things")
            self.assertIn("Firefox", r_find)
            mock_hotkey.assert_any_call("ctrl", "f")

            r_tab = controlar_navegador("proxima_aba")
            self.assertIn("próxima aba", r_tab)
            mock_hotkey.assert_any_call("ctrl", "tab")

        insp_ff = {"janela": "Mozilla Firefox", "processo": "firefox.exe", "elementos": [], "total_elementos": 0}
        with patch("core.tools.desktop._executar_marionette", return_value=None), \
             patch("core.tools.desktop._focar_ou_abrir_firefox", return_value=info_ff), \
             patch("core.tools.desktop.inspecionar_janela_ativa", return_value=insp_ff) as mock_insp:
            res_ler = controlar_navegador("ler_pagina")
        self.assertIsInstance(res_ler, dict)
        self.assertEqual(mock_insp.call_args.kwargs.get("app_alvo"), "Firefox")
        self.assertTrue(mock_insp.call_args.kwargs.get("use_dom"))

    def test_set_of_mark_e_clicar_elemento_id(self):
        img = Image.new("RGB", (600, 400), (20, 25, 35))
        elementos = [
            {"tipo": "ButtonControl", "nome": "Enviar", "automation_id": "SendBtn", "x": 500, "y": 350, "bbox": [460, 330, 540, 370]},
            {"tipo": "EditControl", "nome": "Mensagem", "automation_id": "MsgBox", "x": 240, "y": 350, "bbox": [100, 330, 380, 370]},
        ]
        anotada, mapa = anotar_set_of_mark(img, elementos, offset_x=0, offset_y=0)
        self.assertEqual(set(mapa.keys()), {1, 2})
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

    def test_remote_bridge_painel_auth_mouse_teclado_e_comando(self):
        self.assertFalse(acesso_remoto_ativo())
        self.assertTrue(validar_token_bearer("Bearer segredo123", "segredo123"))
        self.assertFalse(validar_token_bearer("Bearer errado", "segredo123"))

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
            # 1) Painel HTML responsivo acessível
            with urllib.request.urlopen(f"{base}/painel", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
            self.assertIn("J.A.R.V.I.S.", html)
            self.assertIn("/screenshot", html)

            # 2) Endpoints protegidos sem token -> 401
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/status", timeout=3)
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            headers = {"Authorization": "Bearer tok_teste_999", "Content-Type": "application/json"}
            amb_fake = {"janela": "Mozilla Firefox", "processo": "firefox.exe", "resumo": "Janela real em foco: 'Mozilla Firefox'."}

            # 3) GET /status autenticado
            with patch("core.remote_bridge.resumo_ambiente_leve", return_value=amb_fake):
                with urllib.request.urlopen(urllib.request.Request(f"{base}/status", headers=headers), timeout=3) as resp:
                    st = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(st["ok"])
            self.assertEqual(st["janela_ativa"], "Mozilla Firefox")

            # 4) GET /screenshot JPEG
            with patch("core.remote_bridge._capturar_imagem", return_value=Image.new("RGB", (120, 80), (40, 80, 120))):
                with urllib.request.urlopen(urllib.request.Request(f"{base}/screenshot", headers=headers), timeout=3) as resp:
                    raw = resp.read()
            self.assertTrue(raw.startswith(b"\xff\xd8"))

            # 5) POST /mouse (coordenadas normalizadas rx/ry do celular)
            with patch("core.remote_bridge._dimensoes_tela", return_value=(1000, 500)), \
                 patch("core.remote_bridge.controlar_mouse", return_value="Clique executado.") as mock_mouse:
                req = urllib.request.Request(
                    f"{base}/mouse",
                    data=json.dumps({"acao": "clicar", "rx": 0.5, "ry": 0.25}).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    mres = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(mres["ok"])
            mock_mouse.assert_called_once_with("clicar", x=500, y=125, cliques=1, scroll=0)

            # 6) POST /teclado
            with patch("core.remote_bridge.digitar_texto", return_value="Texto digitado.") as mock_dig:
                req = urllib.request.Request(
                    f"{base}/teclado",
                    data=json.dumps({"texto": "Olá remoto", "pressionar_enter": True}).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    kres = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(kres["ok"])
            mock_dig.assert_called_once_with("Olá remoto", True)

            # 7) POST /comando
            with patch("core.remote_bridge.resumo_ambiente_leve", return_value=amb_fake):
                req = urllib.request.Request(
                    f"{base}/comando",
                    data=json.dumps({"comando": "Status do PC"}).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    cres = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(cres["ok"])
            self.assertEqual(cres["resposta"], "Executado: Status do PC")
        finally:
            bridge.parar()

    def test_local_wake_e_soletrado(self):
        executar = Mock(return_value="ok")
        self.assertEqual(direto("Jarvis!", executar), HELLO)
        self.assertIn(":", direto("Járvis, que horas são?", executar))
        self.assertEqual(direto("Abra o VS Code", executar), "ok")
        self.assertTrue(WAKE.match("Ei, Járvis. Está aí?"))
        self.assertFalse(WAKE.match("Ok Google"))
        self.assertEqual(juntar_letras_soletradas("H A L L A N"), "Hallan")
        self.assertEqual(juntar_letras_soletradas("normas A B N T"), "normas ABNT")
        self.assertEqual(juntar_letras_soletradas("o carro e a casa"), "o carro e a casa")

    def test_clipes_e_rvc_hibrido(self):
        with patch("core.speech._edge", side_effect=AssertionError):
            for modo in ("rapida", "rvc"):
                for frase in (PREVIEW, HELLO, "Desligando.", "Ok, senhor."):
                    wav = Sintese().gerar(frase, modo, threading.Event(), self.fail)
                    self.assertTrue(validar_wav(wav))

        def fake_offline(texto, dest, genero="M", cancel=None):
            Path(dest).write_bytes(_wav_valido())
            return "kokoro"

        def fake_rvc(origem, saida, cancel):
            Path(saida).write_bytes(_wav_valido(frames=9600, sr=48000))
            return True

        def fake_ffmpeg(*args, **kwargs):
            Path(args[-1]).write_bytes(_wav_valido())

        aviso = Mock()
        sintese = Sintese()
        sintese.rvc.converter = Mock(side_effect=fake_rvc)
        with patch("core.speech.esta_online", return_value=True), \
             patch("core.speech._edge", side_effect=TimeoutError("sem rede")), \
             patch("core.speech.reportar_falha_rede"), \
             patch("core.speech._gerar_base_offline", side_effect=fake_offline) as mock_off, \
             patch("core.speech._run", side_effect=fake_ffmpeg):
            wav = sintese.gerar("Teste de voz offline com timbre oficial.", "rvc", threading.Event(), aviso)
        self.assertTrue(validar_wav(wav))
        mock_off.assert_called_once()
        aviso.assert_not_called()

    def test_overlay_argb_e_cursor_sistema_win32(self):
        fake_user32 = Mock()
        fake_user32.GetWindowLongW.return_value = 0x00000100
        with patch("core.overlay.ctypes.windll", NS(user32=fake_user32)):
            novo = aplicar_click_through(12345)
        self.assertEqual(novo & CLICK_THROUGH_FLAGS, CLICK_THROUGH_FLAGS)

        img = renderizar_quadro_argb(640, 360, 0.5)
        self.assertEqual((img.mode, img.size), ("RGBA", (640, 360)))
        self.assertEqual(img.getpixel((320, 180))[3], 0)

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

    def test_whatsapp_fonetico_e_abnt_pdf(self):
        self.assertGreaterEqual(similaridade_contato("Hallan Anderson", "Alan Anderson"), 0.72)
        self.assertLess(similaridade_contato("Maria Silva", "Alan Anderson"), 0.72)

        conteudo = "# 1 INTRODUÇÃO\n\nTexto ABNT.\n\n" + ("A" * 160)
        with tempfile.TemporaryDirectory() as tmp:
            caminho = os.path.join(tmp, "abnt.pdf")
            _gerar_pdf_fpdf("Trabalho ABNT", conteudo, caminho, abnt=True)
            self.assertTrue(Path(caminho).read_bytes().startswith(b"%PDF-"))

    def test_barge_in_continuidade_e_cerebro_offline(self):
        self.assertFalse(detectar_barge_in(rms=1400, limiar_base=300, nivel_saida_rms=1000))
        self.assertTrue(detectar_barge_in(rms=2100, limiar_base=300, nivel_saida_rms=1000))
        self.assertEqual(len(gerar_bip_escuta(sr=24000, duracao_s=0.05, volume=0.08)), 1200)
        self.assertEqual(estimar_trecho_falado("Olá senhor tudo pronto para começar", 0.5), "Olá senhor tudo")

        api = JarvisAPI()
        api._voice.modo = "mudo"
        api._js = Mock()
        api._voice._frases_concluidas = ["A temperatura hoje"]
        with patch("core.voice.tocar_bip_escuta") as mock_bip:
            api._voice.interromper_turno(tocar_bip=True)
        mock_bip.assert_called_once()
        api._ia.responder = Mock(return_value=("Certo.", "Groq"))
        api.enviar_comando("Muda de assunto")
        self.assertTrue(any("[Interrompido pelo usuário após dizer:" in m.get("content", "") for m in api._ia.historico))

        # Modo offline: Cerebro pula provedores cloud e vai direto ao Ollama
        brain = Cerebro()
        c_ollama = Mock()
        c_ollama.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="Resposta local.", tool_calls=None))])
        brain.cliente = Mock(return_value=c_ollama)
        with patch("main.prompt", return_value="teste"), \
             patch("main.esta_online", return_value=False), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            resp, origem = brain.responder("Uma pergunta qualquer", Mock())
        self.assertEqual((resp, origem), ("Resposta local.", "Ollama"))
        brain.cliente.assert_called_once_with("Ollama")

    def test_cerebro_ambiente_automatico_e_uac_e_vision_auth(self):
        brain = Cerebro()
        c = Mock()
        c.chat.completions.create.return_value = NS(
            choices=[NS(message=NS(content="Vi Hallan Anderson na tela.", tool_calls=None))]
        )
        brain.cliente = Mock(return_value=c)
        chamadas = []

        def fake_exec(nome, args):
            chamadas.append((nome, args))
            return {"texto": "Janela real: 'WhatsApp'", "screenshot_b64": "B64"}

        with patch("main.prompt", return_value="teste"), \
             patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": "Janela real em foco: 'WhatsApp'."}):
            resp, origem = brain.responder("manda pra ele no whatsapp", fake_exec)
        self.assertEqual(origem, "Gemini")
        self.assertEqual(chamadas[0][1].get("app_alvo"), "WhatsApp")

        fake_shell32 = Mock()
        fake_shell32.ShellExecuteW.return_value = 42
        with patch("main.ctypes.windll", NS(shell32=fake_shell32)):
            self.assertTrue(elevar_para_admin("main.py"))

        self.assertFalse(face_auth_ativo())
        self.assertTrue(verificar_rosto_dono()["autorizado"])

    def test_ai_worker_lazy_load_auto_unload_e_integracao(self):
        from core.ai_worker import AIWorkerClient, worker_disponivel
        from core.ai_worker_server import AIWorkerServer
        from core.tools.vision_uia import extrair_texto_ocr
        from PIL import ImageDraw

        self.assertTrue(worker_disponivel())

        # 1) Testa lazy-load + auto-unload (del model + gc.collect) em servidor isolado
        srv = AIWorkerServer(idle_timeout=0.35)
        try:
            r_ping = srv.processar({"jsonrpc": "2.0", "id": 1, "method": "ping"})
            self.assertEqual(r_ping["result"]["modelos_carregados"], [])
            srv._modelos["ocr"] = object()
            srv._tocar_uso("ocr")
            time.sleep(0.65)
            r_ping2 = srv.processar({"jsonrpc": "2.0", "id": 2, "method": "ping"})
            self.assertEqual(r_ping2["result"]["modelos_carregados"], [])
        finally:
            srv.parar()

        # 2) Testa integração offline do VoiceEngine e reforço OCR em vision_uia
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)
        with patch("core.ai_worker.transcrever_offline_worker", return_value="abre o firefox") as mock_stt:
            self.assertEqual(voz._transcrever_offline(b"\x00\x00" * 800), "abre o firefox")
        mock_stt.assert_called_once()

        fake_ocr = [{"tipo": "OCRText", "nome": "Enviar", "automation_id": "", "x": 120, "y": 80, "bbox": [100, 70, 140, 90]}]
        with patch("core.ai_worker.extrair_ocr_worker", return_value=fake_ocr) as mock_ocr:
            itens = extrair_texto_ocr(Image.new("RGB", (200, 100), (255, 255, 255)))
        self.assertEqual(itens, fake_ocr)
        mock_ocr.assert_called_once()

        # 3) Teste real ponta-a-ponta no worker Python 3.12 (.piper): ping + RapidOCR real + unload
        cli = AIWorkerClient(idle_proc_s=30.0)
        try:
            res_ping = cli.chamar("ping", timeout=10.0)
            self.assertTrue(res_ping["ok"])
            self.assertEqual(res_ping["modelos_carregados"], [])

            with tempfile.TemporaryDirectory() as tmp:
                img_path = Path(tmp) / "ocr_teste.png"
                img = Image.new("RGB", (320, 100), (255, 255, 255))
                draw = ImageDraw.Draw(img)
                draw.text((40, 35), "JARVIS 2026", fill=(0, 0, 0))
                img.save(img_path, format="PNG")
                res_ocr = cli.chamar("ocr", {"image_path": str(img_path)}, timeout=20.0)
                self.assertIn("elementos", res_ocr)

            res_un = cli.chamar("unload", {}, timeout=10.0)
            self.assertIn("ocr", res_un["descarregados"])
        finally:
            cli.fechar()

    def test_silero_vad_barge_in_e_worker_vad(self):
        import base64
        from core.ai_worker import AIWorkerClient

        # Silero VAD rejeita ruído não vocal mesmo com RMS alto
        self.assertFalse(detectar_barge_in(rms=2600, limiar_base=300, nivel_saida_rms=900, prob_vad=0.12))
        # Silero VAD confirma voz humana acima do eco
        self.assertTrue(detectar_barge_in(rms=1500, limiar_base=300, nivel_saida_rms=900, prob_vad=0.88))

        # E2E real no worker Python 3.12 (.piper): Silero VAD v6 ONNX + unload
        cli = AIWorkerClient(idle_proc_s=30.0)
        try:
            silencio_b64 = base64.b64encode(b"\x00" * 1600).decode("ascii")
            res_vad = cli.chamar("vad", {"pcm_b64": silencio_b64, "sr": 16000, "reset": True}, timeout=10.0)
            self.assertIn("prob", res_vad)
            self.assertLess(res_vad["prob"], 0.5)
            self.assertFalse(res_vad["fala"])
            res_un = cli.chamar("unload", {"modelo": "vad"}, timeout=10.0)
            self.assertIn("vad", res_un["descarregados"])
        finally:
            cli.fechar()

    def test_rapidocr_mesclado_no_set_of_mark(self):
        fake_janela = _FakeCtrl("WindowControl", "App Canvas", _FakeRect(0, 0, 500, 300), children=[
            _FakeCtrl("ButtonControl", "Fechar", _FakeRect(460, 5, 495, 30)),
        ])
        fake_auto = NS(
            UIAutomationInitializerInThread=lambda debug=False: nullcontext(),
            ControlFromHandle=lambda hwnd: fake_janela,
            GetForegroundControl=lambda: fake_janela,
        )
        ocr_mock = [
            {"tipo": "OCRText", "nome": "Hallan Anderson", "automation_id": "", "x": 140, "y": 120, "bbox": [60, 105, 220, 135]},
            {"tipo": "OCRText", "nome": "Enviar Mensagem", "automation_id": "", "x": 420, "y": 260, "bbox": [360, 245, 480, 275]},
        ]
        info_z = {"hwnd": 777, "pid": 8888, "processo": "canvas.exe", "classe": "Canvas", "titulo": "App Canvas", "retangulo": [0, 0, 500, 300]}
        with patch.dict("sys.modules", {"uiautomation": fake_auto}),              patch("core.tools.vision_uia.obter_janela_real_usuario", return_value=info_z),              patch("core.tools.vision_uia._capturar_imagem", return_value=Image.new("RGB", (500, 300), (20, 25, 35))),              patch("core.tools.vision_uia.extrair_texto_ocr", return_value=ocr_mock) as mock_ocr:
            dados = inspecionar_janela_ativa(incluir_screenshot=True, set_of_mark=True)

        mock_ocr.assert_called_once()
        nomes_som = [v["nome"] for v in dados["mapa_som"].values()]
        self.assertIn("Fechar", nomes_som)
        self.assertIn("Hallan Anderson", nomes_som)
        self.assertIn("Enviar Mensagem", nomes_som)
        self.assertEqual(dados["total_elementos"], 3)
        self.assertIn("screenshot_b64", dados)

    def test_roteador_gemini_backoff_429_e_execucao_especulativa_ufo2(self):
        brain = Cerebro()
        fila_chat = brain._escolher_fila("Oi Jarvis", usar_visao=False, pedido_doc=False)
        fila_visao = brain._escolher_fila("Clica aí", usar_visao=True, pedido_doc=False)
        fila_doc = brain._escolher_fila("Crie um PDF ABNT", usar_visao=False, pedido_doc=True)
        self.assertEqual(fila_chat[0][0], "Groq")
        self.assertEqual(fila_chat[1][0], "Gemini")
        self.assertEqual(fila_visao[0][0], "Gemini")
        self.assertEqual(fila_doc[0][0], "Gemini")

        # HTTP 429 aplica backoff exponencial com jitter e faz failover imediato para o próximo provedor
        class Erro429(Exception):
            status_code = 429

        c_429 = Mock()
        c_429.chat.completions.create.side_effect = Erro429("429 Too Many Requests")
        c_ok = Mock()
        c_ok.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="Respondido pelo Gemini.", tool_calls=None))])

        def fake_cliente(nome):
            return c_429 if nome == "Groq" else (c_ok if nome == "Gemini" else None)

        brain.cliente = Mock(side_effect=fake_cliente)
        with patch("main.prompt", return_value="teste"),              patch("main.esta_online", return_value=True),              patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            resp, origem = brain.responder("Conte uma curiosidade", Mock())
        self.assertEqual((resp, origem), ("Respondido pelo Gemini.", "Gemini"))
        self.assertEqual(brain._falhas_429.get("Groq"), 1)
        self.assertGreater(brain.aguardar.get("Groq", 0), time.monotonic())

        # Execução Especulativa Multi-Ação (UFO²): aborta o restante do lote se um passo intermediário falhar
        brain2 = Cerebro()
        tc1 = NS(id="c1", function=NS(name="focar_janela", arguments=json.dumps({"titulo": "WhatsApp"})))
        tc2 = NS(id="c2", function=NS(name="clicar_elemento_id", arguments=json.dumps({"id": 99})))
        tc3 = NS(id="c3", function=NS(name="digitar_texto", arguments=json.dumps({"texto": "Oi", "pressionar_enter": True})))

        msg_lote = NS(content="", tool_calls=[tc1, tc2, tc3])
        msg_final = NS(content="Parei no passo 2 porque o elemento 99 não existe.", tool_calls=None)
        c_ufo = Mock()
        c_ufo.chat.completions.create.side_effect = [
            NS(choices=[NS(message=msg_lote)]),
            NS(choices=[NS(message=msg_final)]),
        ]
        brain2.cliente = Mock(return_value=c_ufo)
        executadas = []

        def fake_exec_ufo(nome, args):
            executadas.append(nome)
            if nome == "focar_janela":
                return "Janela 'WhatsApp' focada."
            if nome == "clicar_elemento_id":
                return "Elemento [99] não encontrado no mapa Set-of-Mark atual."
            return "Digitado"

        with patch("main.prompt", return_value="teste"),              patch("main.esta_online", return_value=True),              patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            resp2, origem2 = brain2.responder("Manda oi no zap", fake_exec_ufo)
        self.assertEqual(executadas, ["focar_janela", "clicar_elemento_id"])
        self.assertNotIn("digitar_texto", executadas)
        self.assertIn("elemento 99", resp2)
        self.assertEqual(origem2, "Groq")

    def test_memoria_sqlite_fts5_wal_e_fatos_usuario(self):
        import sqlite3
        import core.memory as mem
        from core.tools.web_system import gerenciar_memoria

        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "test_memory.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                mem.init_db()
                conn = sqlite3.connect(db_tmp)
                try:
                    modo = conn.execute("PRAGMA journal_mode").fetchone()[0]
                finally:
                    conn.close()
                self.assertEqual(modo.lower(), "wal")

                r_fato = gerenciar_memoria("salvar_fato", "Amigo próximo no WhatsApp", categoria="contato", chave="Hallan Anderson")
                self.assertIn("Hallan Anderson", r_fato)
                gerenciar_memoria("salvar_fato", "Mãe do Gabriel no WhatsApp", categoria="contato", chave="Manmis")
                gerenciar_memoria("salvar", "Projeto principal fica na pasta meu-jarvis usando Firefox", categoria="projeto")
                mem.registrar_evento("user", "Enviar trabalho ABNT sobre redes neurais para Hallan")

                busca = gerenciar_memoria("buscar", "Firefox meu-jarvis")
                self.assertIn("Firefox", busca)
                busca_evt = gerenciar_memoria("buscar", "redes neurais")
                self.assertIn("ABNT", busca_evt)

                bloco_prompt = mem.resumo_para_prompt(consulta="Hallan Firefox")
                self.assertIn("FATOS PERMANENTES DO USUÁRIO", bloco_prompt)
                self.assertIn("Hallan Anderson", bloco_prompt)
                self.assertIn("Manmis", bloco_prompt)
                self.assertLessEqual(len(bloco_prompt), 760)

    def test_mcp_client_lazy_zero_ram(self):
        import sys
        import core.mcp_client as mcp_cli

        # Remove eventual cache prévio para comprovar 0 MB / import estritamente lazy
        for mod_nome in [m for m in list(sys.modules) if m == "mcp" or m.startswith("mcp.")]:
            sys.modules.pop(mod_nome, None)

        self.assertFalse(mcp_cli.mcp_habilitado())
        self.assertEqual(mcp_cli.listar_servidores_mcp(), [])
        self.assertTrue(mcp_cli.sdk_mcp_disponivel())
        self.assertEqual(mcp_cli.MCPClientManager().descobrir_ferramentas(), {})
        self.assertNotIn("mcp", sys.modules)

        # Testa leitura de configuração stdio e Streamable HTTP em arquivo temporário
        with tempfile.TemporaryDirectory() as tmp:
            pref_tmp = Path(tmp) / "preferencias.json"
            pref_tmp.write_text(
                json.dumps(
                    {
                        "mcp_servers": [
                            {"name": "github", "transport": "stdio", "command": "npx", "args": ["-y", "mcp-github"]},
                            {"name": "docs", "transport": "http", "url": "http://127.0.0.1:8080/mcp", "enabled": False},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            self.assertTrue(mcp_cli.mcp_habilitado(pref_tmp))
            servs = mcp_cli.listar_servidores_mcp(pref_tmp)
            self.assertEqual(len(servs), 2)
            self.assertEqual(servs[0]["transport"], "stdio")
            self.assertEqual(servs[1]["transport"], "http")
            self.assertNotIn("mcp", sys.modules)

    def test_whatsapp_webview2_chrome_aciona_ocr_e_envia_diane_para_dayane(self):
        # Simula exatamente WhatsApp.Root.exe (WebView2): 5 controles de chrome (Minimize/Restore/Close/Sistema/DocumentControl)
        fake_wa = _FakeCtrl("WindowControl", "WhatsApp", _FakeRect(0, 0, 960, 1040), children=[
            _FakeCtrl("ButtonControl", "Minimize", _FakeRect(840, 10, 875, 40)),
            _FakeCtrl("ButtonControl", "Restore", _FakeRect(880, 10, 915, 40)),
            _FakeCtrl("ButtonControl", "Close", _FakeRect(920, 10, 955, 40)),
            _FakeCtrl("MenuItemControl", "Sistema", _FakeRect(5, 10, 35, 40)),
            _FakeCtrl("DocumentControl", "(35) WhatsApp", _FakeRect(0, 45, 960, 1040)),
        ])
        fake_auto = NS(
            UIAutomationInitializerInThread=lambda debug=False: nullcontext(),
            ControlFromHandle=lambda hwnd: fake_wa,
            GetForegroundControl=lambda: fake_wa,
        )
        info_wa = {"hwnd": 901, "pid": 4321, "processo": "WhatsApp.Root.exe", "classe": "ApplicationFrameWindow", "titulo": "WhatsApp", "retangulo": [0, 0, 960, 1040]}
        ocr_lista = [
            {"tipo": "OCRText", "nome": "Conversas", "automation_id": "", "x": 120, "y": 90, "bbox": [60, 75, 180, 105]},
            {"tipo": "OCRText", "nome": "Dayane", "automation_id": "", "x": 170, "y": 290, "bbox": [110, 275, 230, 305]},
            {"tipo": "OCRText", "nome": "Dayane está no grupo", "automation_id": "", "x": 170, "y": 620, "bbox": [110, 605, 290, 635]},
            {"tipo": "OCRText", "nome": "Digite uma mensagem", "automation_id": "", "x": 580, "y": 1005, "bbox": [480, 990, 680, 1020]},
        ]
        ocr_chat_aberto = [
            {"tipo": "OCRText", "nome": "Dayane", "automation_id": "", "x": 520, "y": 95, "bbox": [470, 80, 570, 110]},
            {"tipo": "OCRText", "nome": "Digite uma mensagem", "automation_id": "", "x": 580, "y": 1005, "bbox": [480, 990, 680, 1020]},
        ]

        # 1) Confirma que inspecionar_janela_ativa aciona RapidOCR mesmo com 5 controles chrome e incluir_screenshot=False
        with patch.dict("sys.modules", {"uiautomation": fake_auto}),              patch("core.tools.vision_uia.obter_janela_real_usuario", return_value=info_wa),              patch("core.tools.vision_uia._capturar_imagem", return_value=Image.new("RGB", (960, 1040), (15, 20, 25))),              patch("core.tools.vision_uia.extrair_texto_ocr", return_value=ocr_lista) as mock_ocr:
            insp = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
        mock_ocr.assert_called_once()
        self.assertTrue(any(e["nome"] == "Dayane" and e["tipo"] == "OCRText" for e in insp["elementos"]))

        # 2) Confirma que enviar_whatsapp_inteligente('Diane', 'Oi') encontra 'Dayane' (e não 'Dayane está no grupo'), abre, confirma cabeçalho e envia!
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=True),              patch("core.tools.desktop.inspecionar_janela_ativa", side_effect=[
                 {"janela": "WhatsApp", "retangulo": [0, 0, 960, 1040], "elementos": ocr_lista},
                 {"janela": "WhatsApp", "retangulo": [0, 0, 960, 1040], "elementos": ocr_chat_aberto},
             ]),              patch("core.tools.desktop.verificar_foco_entrada_gui", return_value={"ok": True, "tipo": "DocumentControl", "nome": "", "motivo": ""}),              patch("core.tools.desktop._hash_tela", side_effect=["h_vazio", "h_com_oi"]),              patch("core.tools.desktop.mover_mouse_real") as mock_move,              patch("pyautogui.click") as mock_click,              patch("pyperclip.copy") as mock_copy,              patch("pyautogui.hotkey") as mock_hotkey,              patch("pyautogui.press") as mock_press,              patch("core.tools.desktop.time.sleep"):
            res = enviar_whatsapp_inteligente("Diane", "Oi")

        self.assertIn("Mensagem enviada para 'Dayane'", res)
        mock_click.assert_any_call(170, 290)
        mock_click.assert_any_call(580, 1005)
        mock_copy.assert_called_with("Oi")
        mock_hotkey.assert_any_call("ctrl", "v")
        mock_press.assert_any_call("enter")

    def test_seletor_chaves_env_fallback_preferencias_latencia_e_sanitizacao(self):
        # 1) Sanitização de segredos
        bruto = "Falha com gsk_abc1234567890xyz e AIzaSyD1234567890ABCDEFG e Bearer tokensecreto999"
        limpo = sanitizar_segredos(bruto)
        self.assertNotIn("gsk_", limpo)
        self.assertNotIn("AIza", limpo)
        self.assertNotIn("tokensecreto999", limpo)
        self.assertIn("[REDACTED]", limpo)

        # 2) Prioridade .env -> fallback preferencias.json
        with tempfile.TemporaryDirectory() as tmp:
            pref_p = Path(tmp) / "preferencias.json"
            pref_p.write_text(
                json.dumps({
                    "api_keys": {"gemini": "AIzaPrefFallback1234567890", "groq": "gsk_pref_fallback_0001", "openai": "sk-proj-pref1234567890123456"},
                    "provedores": {"Gemini": {"timeout": 18}},
                }),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_env_override_9999", "GEMINI_API_KEY": ""}, clear=False):
                brain = Cerebro(prefs_path=pref_p)
                _, key_groq, _ = brain._config_provedor("Groq")
                _, key_gem, to_gem = brain._config_provedor("Gemini")
                _, key_oai, _ = brain._config_provedor("OpenAI")
            self.assertEqual(key_groq, "gsk_env_override_9999")
            self.assertEqual(key_gem, "AIzaPrefFallback1234567890")
            self.assertEqual(key_oai, "sk-proj-pref1234567890123456")
            self.assertEqual(to_gem, 18)
            self.assertEqual(brain._modelo_visao("OpenAI"), "gpt-4o-mini")

            # 3) Telemetria EMA promove provedor mais rápido em chat curto, mantendo Gemini em visão/doc
            brain._registrar_sucesso_provedor("Groq", latencia_ms=950.0)
            brain._registrar_sucesso_provedor("Gemini", latencia_ms=320.0)
            self.assertEqual(brain._escolher_fila("Oi", usar_visao=False, pedido_doc=False)[0][0], "Gemini")
            self.assertEqual(brain._escolher_fila("Crie PDF ABNT", usar_visao=False, pedido_doc=True)[0][0], "Gemini")

            # 4) Cooldown diferenciado: 401/403 longo vs timeout curto
            class Err401(Exception):
                status_code = 401

            self.assertGreaterEqual(brain._registrar_erro_provedor("NVIDIA", Err401("401 Unauthorized")), 300.0)
            self.assertEqual(brain._registrar_erro_provedor("OpenRouter", TimeoutError("timeout")), 15.0)

        # 5) Ferramenta determinística em 1 passo (sem 2ª chamada ao LLM) e filtro de dump técnico
        brain_fast = Cerebro()
        tc_foco = NS(id="f1", function=NS(name="focar_janela", arguments=json.dumps({"titulo": "Firefox"})))
        c_fast = Mock()
        c_fast.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="", tool_calls=[tc_foco]))])
        brain_fast.cliente = Mock(return_value=c_fast)
        with patch("main.prompt", return_value="teste"),              patch("main.esta_online", return_value=True),              patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            resp, origem = brain_fast.responder("Foca no Firefox", lambda n, a: "Janela 'Mozilla Firefox' focada.")
        self.assertEqual((resp, origem), ("Janela 'Mozilla Firefox' focada.", "PC"))
        self.assertEqual(c_fast.chat.completions.create.call_count, 1)
        self.assertTrue(brain_fast._eh_saida_tecnica("Janela real: 'WhatsApp' | Controles Set-of-Mark: 5"))

    def test_seguranca_foco_whatsapp_e_ocr_downscale_cache(self):
        from core.tools.desktop import _focar_compositor_e_enviar
        import core.tools.vision_uia as vu

        # 1) Bloqueia envio se coordenada cair na coluna esquerda (barra de busca)
        ok_esq, msg_esq = _focar_compositor_e_enviar(
            {"x": 120, "y": 140}, "Oi", hwnd_wa=500, retangulo=[0, 0, 1000, 800]
        )
        self.assertFalse(ok_esq)
        self.assertIn("fora do campo de mensagem", msg_esq)

        # 2) Bloqueia envio se o WhatsApp perder foco antes de colar/enviar (0 digitação acidental)
        with patch("core.tools.desktop._garantir_janela_whatsapp_em_foco", return_value=False),              patch("pyautogui.hotkey") as mock_hk,              patch("pyautogui.press") as mock_pr:
            ok_foco, msg_foco = _focar_compositor_e_enviar(
                {"x": 650, "y": 760}, "Oi", hwnd_wa=500, retangulo=[0, 0, 1000, 800]
            )
        self.assertFalse(ok_foco)
        self.assertIn("perdeu o foco", msg_foco)
        mock_hk.assert_not_called()
        mock_pr.assert_not_called()

        # 3) elemento_id aborta envio se cabeçalho aberto não bater com o contato pedido
        definir_mapa_som({1: {"id": 1, "nome": "Dayane", "tipo": "OCRText", "x": 150, "y": 260}}, {"janela": "WhatsApp"})
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=901),              patch("core.tools.desktop._garantir_janela_whatsapp_em_foco", return_value=True),              patch("core.tools.desktop.mover_mouse_real"),              patch("pyautogui.click"),              patch("pyautogui.press") as mock_enter,              patch("core.tools.desktop.time.sleep"),              patch("core.tools.desktop.inspecionar_janela_ativa", return_value={
                 "janela": "WhatsApp",
                 "hwnd": 901,
                 "retangulo": [0, 0, 1000, 800],
                 "elementos": [{"tipo": "OCRText", "nome": "Outro Contato", "x": 520, "y": 80}],
             }):
            res_abort = enviar_whatsapp_inteligente(contato="Dayane", mensagem="Oi", elemento_id=1)
        self.assertIn("não enviada por segurança", res_abort)
        mock_enter.assert_not_called()

        # 4) extrair_texto_ocr faz downscale 2048->1024, reescala coordenadas 2x e acerta cache na 2ª chamada
        vu._OCR_CACHE.clear()
        img_grande = Image.new("RGB", (2048, 1024), (30, 40, 50))
        fake_res_1024 = [{"tipo": "OCRText", "nome": "Dayane", "automation_id": "", "x": 150, "y": 200, "bbox": [100, 180, 200, 220]}]
        with patch("core.ai_worker.extrair_ocr_worker", return_value=fake_res_1024) as mock_ocr_w:
            r1 = vu.extrair_texto_ocr(img_grande, offset_x=0, offset_y=0, largura_max=1024)
            r2 = vu.extrair_texto_ocr(img_grande, offset_x=0, offset_y=0, largura_max=1024)
        self.assertEqual(mock_ocr_w.call_count, 1)
        self.assertEqual(r1[0]["x"], 300)
        self.assertEqual(r1[0]["y"], 400)
        self.assertEqual(r1[0]["bbox"], [200, 360, 400, 440])
        self.assertEqual(r2, r1)

    def test_guardrails_ambiguidade_foco_gui_bargein_steering_e_rotas(self):
        from core.tools.desktop import _focar_compositor_e_enviar
        from core.tools.vision_uia import verificar_foco_entrada_gui

        # 1) Ambiguidade de contato no WhatsApp: 2 contatos parecidos -> aborta sem clicar nem enviar
        ocr_ambiguo = [
            {"tipo": "OCRText", "nome": "Ana Silva", "x": 160, "y": 250, "bbox": [100, 235, 220, 265]},
            {"tipo": "OCRText", "nome": "Ana Souza", "x": 160, "y": 320, "bbox": [100, 305, 220, 335]},
        ]
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=901),              patch("core.tools.desktop.inspecionar_janela_ativa", return_value={"janela": "WhatsApp", "hwnd": 901, "retangulo": [0, 0, 1000, 800], "elementos": ocr_ambiguo}),              patch("pyautogui.click") as mock_clk,              patch("pyautogui.press") as mock_ent:
            res_amb = enviar_whatsapp_inteligente("Ana", "Oi")
        self.assertIn("mais de um contato parecido", res_amb)
        self.assertIn("Ana Silva", res_amb)
        self.assertIn("Ana Souza", res_amb)
        mock_clk.assert_not_called()
        mock_ent.assert_not_called()

        # 2) Verificação de foco GUI bloqueia barra de busca e bloqueia envio quando Ctrl+V não altera o campo
        fake_auto_busca = NS(
            UIAutomationInitializerInThread=lambda debug=False: nullcontext(),
            GetFocusedControl=lambda: _FakeCtrl("EditControl", "Pesquisar ou começar nova conversa", _FakeRect(40, 80, 240, 110)),
        )
        with patch.dict("sys.modules", {"uiautomation": fake_auto_busca}):
            st_busca = verificar_foco_entrada_gui(bloquear_busca=True)
        self.assertFalse(st_busca["ok"])
        self.assertIn("barra de busca", st_busca["motivo"])

        with patch("core.tools.desktop._garantir_janela_whatsapp_em_foco", return_value=True),              patch("core.tools.desktop.verificar_foco_entrada_gui", return_value={"ok": True, "motivo": ""}),              patch("core.tools.desktop._hash_tela", side_effect=["mesmo_hash", "mesmo_hash"]),              patch("core.tools.desktop.mover_mouse_real"),              patch("pyautogui.click"),              patch("pyperclip.copy"),              patch("pyautogui.hotkey"),              patch("pyautogui.press") as mock_enter_no_change,              patch("core.tools.desktop.time.sleep"):
            ok_sem_txt, msg_sem_txt = _focar_compositor_e_enviar(
                {"x": 620, "y": 760}, "Oi", hwnd_wa=901, retangulo=[0, 0, 1000, 800]
            )
        self.assertFalse(ok_sem_txt)
        self.assertIn("não apareceu no campo de mensagem", msg_sem_txt)
        mock_enter_no_change.assert_not_called()

        # 3) Controle atômico de turno em VoiceEngine.falar + steering mid-turn em JarvisAPI
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)
        voz.modo = "rapida"
        t1, _ = voz.novo_turno()
        t2, _ = voz.novo_turno()
        cancel_t2 = voz.cancel
        voz.falar("Áudio obsoleto do turno 1", turno_id=t1)
        self.assertIs(voz.cancel, cancel_t2)
        self.assertFalse(voz.falando)

        api = JarvisAPI()
        api._voice.modo = "mudo"
        api._js = Mock()
        api._processando = 1
        api._comando_em_curso = "pesquise sobre foguetes"
        api._ia.responder = Mock(return_value=("Certo, mudando para clima.", "Groq"))
        api.enviar_comando("na verdade vê o clima")
        self.assertTrue(any("enquanto processava" in m.get("content", "") for m in api._ia.historico))

        # 4) resumo_rotas centralizado sem expor segredos
        cfg = api.configuracao()
        self.assertIn("rotas", cfg)
        texto_cfg = json.dumps(cfg)
        self.assertNotIn("gsk_", texto_cfg)
        self.assertNotIn("AIza", texto_cfg)
        self.assertNotIn("nvapi-", texto_cfg)

    def test_whatsapp_1920px_cabecalho_541_117_limpeza_dicas_e_groq_429_sem_falso_offline(self):
        # 1) WhatsApp maximizado 1920x1080: cabeçalho 'Dayane' em (541, 117) deve ser reconhecido na 1ª etapa!
        ocr_1920 = [
            {"tipo": "OCRText", "nome": "Dayane", "x": 541, "y": 117, "bbox": [505, 104, 577, 130]},
            {"tipo": "OCRText", "nome": "Digite uma mensagem", "x": 620, "y": 1030, "bbox": [520, 1015, 720, 1045]},
        ]
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=901),              patch("core.tools.desktop._garantir_janela_whatsapp_em_foco", return_value=True),              patch("core.tools.desktop.verificar_foco_entrada_gui", return_value={"ok": True, "motivo": ""}),              patch("core.tools.desktop._hash_tela", side_effect=["h1", "h2"]),              patch("core.tools.desktop.inspecionar_janela_ativa", return_value={
                 "janela": "WhatsApp", "hwnd": 901, "retangulo": [0, 38, 1920, 1080], "elementos": ocr_1920
             }),              patch("core.tools.desktop.mover_mouse_real"),              patch("pyautogui.click") as mock_click,              patch("pyperclip.copy") as mock_copy,              patch("pyautogui.hotkey") as mock_hk,              patch("pyautogui.press") as mock_pr,              patch("core.tools.desktop.time.sleep"):
            res = enviar_whatsapp_inteligente("Dayane", "Oi")
        self.assertIn("conversa já aberta confirmada", res)
        mock_click.assert_called_once_with(620, 1030)
        mock_copy.assert_called_once_with("Oi")
        mock_hk.assert_any_call("ctrl", "v")
        mock_pr.assert_any_call("enter")

        # 2) Limpeza de dica interna com parênteses aninhados sem afetar texto normal
        dica = "Cliquei em 'Dayane', mas não confirmei. (Chame inspecionar_janela_ativa(set_of_mark=True) para identificar o ID do contato na tela.)"
        self.assertEqual(Cerebro._deduplicar_texto(dica), "Cliquei em 'Dayane', mas não confirmei.")
        self.assertEqual(Cerebro._deduplicar_texto("Leve água (Use protetor solar) hoje."), "Leve água (Use protetor solar) hoje.")

        # 3) Erro 429 no Groq STT faz fallback local SEM marcar o app inteiro como offline
        class Groq429(Exception):
            status_code = 429

        fake_groq = Mock()
        fake_groq.audio.transcriptions.create.side_effect = Groq429("429 Too Many Requests")
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, fake_groq)
        with patch("core.voice.esta_online", return_value=True),              patch("core.voice.reportar_falha_rede") as mock_offline,              patch.object(voz, "_transcrever_offline", return_value="oi jarvis"):
            txt = voz.transcrever(b"\x00\x00" * 800)
        self.assertEqual(txt, "oi jarvis")
        mock_offline.assert_not_called()

    def test_visao_direta_tela_biometria_voz_e_protocolo_facial(self):
        import numpy as np
        from core.ai_worker import AIWorkerClient
        from core.tools import analisar_tela_atual
        from core.vision_auth import executar_protocolo_seguranca
        from core.voice_auth import (
            MENSAGEM_TESTE_OK,
            cadastrar_voz_dono,
            executar_teste_voz,
            extrair_assinatura_voz,
            similaridade_voz,
            verificar_pcm_dono,
            voice_auth_ativo,
        )

        # 1) Visão direta da tela + gatilho natural "veja o que está na minha tela"
        self.assertTrue(Cerebro._precisa_contexto_tela("veja o que está na minha tela"))
        self.assertTrue(Cerebro._precisa_contexto_tela("analise a minha tela"))
        with patch("core.tools.vision_uia._capturar_imagem", return_value=Image.new("RGB", (640, 360), (20, 30, 40))),              patch("core.tools.vision_uia.obter_janela_real_usuario", return_value={"titulo": "VS Code", "processo": "Code.exe"}),              patch("core.tools.vision_uia.extrair_texto_ocr", return_value=[{"tipo": "OCRText", "nome": "main.py", "x": 100, "y": 50, "bbox": [70, 40, 130, 60]}]):
            tela = analisar_tela_atual(foco="tela")
        self.assertIn("VS Code", tela["texto"])
        self.assertIn("main.py", tela["texto"])
        self.assertIn("screenshot_b64", tela)

        # 2) Verificação de voz (MFCC NumPy): cadastro, teste de voz, silêncio e fallback seguro
        self.assertFalse(voice_auth_ativo())
        sr = 16000
        t = np.linspace(0, 1.5, int(sr * 1.5), endpoint=False, dtype=np.float32)
        # Simula voz do dono (formantes em 140Hz + 420Hz + 840Hz) vs voz diferente (300Hz + 1500Hz + 3200Hz)
        voz_dono = (0.35 * np.sin(2 * np.pi * 140 * t) + 0.25 * np.sin(2 * np.pi * 420 * t) + 0.15 * np.sin(2 * np.pi * 840 * t))
        voz_dono_2 = (0.33 * np.sin(2 * np.pi * 142 * t) + 0.24 * np.sin(2 * np.pi * 418 * t) + 0.14 * np.sin(2 * np.pi * 845 * t))
        voz_outro = (0.35 * np.sin(2 * np.pi * 310 * t) + 0.25 * np.sin(2 * np.pi * 1650 * t) + 0.20 * np.sin(2 * np.pi * 3400 * t))
        pcm_dono = (voz_dono * 28000).astype(np.int16).tobytes()
        pcm_dono_2 = (voz_dono_2 * 28000).astype(np.int16).tobytes()
        pcm_outro = (voz_outro * 28000).astype(np.int16).tobytes()

        self.assertFalse(extrair_assinatura_voz(b"\x00\x00" * 8000)["ok"])
        emb1 = extrair_assinatura_voz(pcm_dono)
        emb2 = extrair_assinatura_voz(pcm_dono_2)
        emb3 = extrair_assinatura_voz(pcm_outro)
        self.assertTrue(emb1["ok"] and emb2["ok"] and emb3["ok"])
        self.assertGreater(similaridade_voz(emb1["embedding"], emb2["embedding"]), 0.90)
        self.assertLess(similaridade_voz(emb1["embedding"], emb3["embedding"]), 0.85)

        with tempfile.TemporaryDirectory() as tmp:
            perf_voz = Path(tmp) / "owner_voice.json"
            cad = cadastrar_voz_dono(pcm_bytes=pcm_dono, profile_path=perf_voz)
            self.assertTrue(cad["ok"])
            self.assertEqual(cad["mensagem"], MENSAGEM_TESTE_OK)

            teste_ok = executar_teste_voz(pcm_bytes=pcm_dono_2, profile_path=perf_voz)
            self.assertTrue(teste_ok["ok"])
            self.assertEqual(teste_ok["mensagem"], MENSAGEM_TESTE_OK)

            # Fallback seguro quando áudio é muito curto e modo passivo
            fb = verificar_pcm_dono(b"\x00\x00" * 200, profile_path=perf_voz, forcar=False)
            self.assertTrue(fb["autorizado"])

        # Atalhos diretos em core/commands.py
        ex_mock = Mock(return_value="ok")
        direto("teste de voz", ex_mock)
        ex_mock.assert_any_call("gerenciar_biometria_voz", {"acao": "testar"})
        direto("iniciar protocolo de segurança", ex_mock)
        ex_mock.assert_any_call("protocolo_seguranca_facial", {"acao": "verificar"})

        # 3) Protocolo de segurança facial E2E real no worker Python 3.12 (.piper) com OpenCV 5.1
        with tempfile.TemporaryDirectory() as tmp:
            ref_img = Path(tmp) / "owner_face.jpg"
            probe_igual = Path(tmp) / "probe_ok.jpg"
            probe_diff = Path(tmp) / "probe_diff.jpg"

            # Cria retrato sintético estruturado para validar o pipeline real OpenCV do worker
            base_arr = np.zeros((240, 320, 3), dtype=np.uint8)
            base_arr[40:200, 80:240] = (180, 150, 130)
            base_arr[85:105, 115:145] = (30, 30, 30)
            base_arr[85:105, 175:205] = (30, 30, 30)
            base_arr[145:165, 130:190] = (120, 60, 60)
            Image.fromarray(base_arr, mode="RGB").save(ref_img, format="JPEG")
            Image.fromarray(base_arr, mode="RGB").save(probe_igual, format="JPEG")

            diff_arr = np.full((240, 320, 3), (10, 200, 40), dtype=np.uint8)
            diff_arr[20:220, 20:60] = (240, 20, 220)
            Image.fromarray(diff_arr, mode="RGB").save(probe_diff, format="JPEG")

            status_evts = []
            res_ok = executar_protocolo_seguranca(
                on_status=status_evts.append, ref_path=ref_img, probe_path=probe_igual
            )
            self.assertTrue(res_ok["autorizado"])
            self.assertIn("Identidade confirmada", res_ok["mensagem"])
            self.assertGreaterEqual(len(status_evts), 2)

            res_no = executar_protocolo_seguranca(ref_path=ref_img, probe_path=probe_diff)
            self.assertFalse(res_no["autorizado"])
            self.assertIn("bloqueado", res_no["mensagem"])

    def test_frentes_memoria_episodica_json_repair_produtividade_e_multiframe_facial(self):
        import numpy as np
        import core.memory as mem
        from core.tools.documents import gerenciar_clipboard, nota_rapida
        from core.tools.web_system import agendar_lembrete, diagnosticar_sistema
        from core.vision_auth import executar_protocolo_seguranca

        # 1) Extração automática de fatos + bloqueio estrito de segredos + episódios
        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "frentes_mem.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                fatos_ok = mem.extrair_fatos_automaticos(r"Meu amigo Hallan Anderson me ajudou; minha pasta de trabalho fica em C:\Projetos")
                self.assertGreaterEqual(len(fatos_ok), 2)
                fatos_pref = mem.extrair_fatos_automaticos("Lembre que eu prefiro respostas bem objetivas")
                self.assertEqual(len(fatos_pref), 1)

                # NUNCA salva senhas, tokens ou chaves de API!
                self.assertEqual(mem.extrair_fatos_automaticos("Lembre que minha senha do banco é 998877"), [])
                self.assertEqual(mem.extrair_fatos_automaticos("Meu token é gsk_abc1234567890xyz"), [])

                self.assertTrue(mem.registrar_episodio("Criou PDF ABNT e diagnosticou RAM do PC", topicos="PDF,PC"))
                bloco = mem.resumo_para_prompt(consulta="Hallan projetos")
                self.assertIn("Hallan Anderson", bloco)
                self.assertIn("SESSÕES RECENTES", bloco)

                # Lembrete persistido no SQLite e disparo ao vencer
                r_lemb = agendar_lembrete(acao="criar", texto="Tirar o café", minutos=1)
                self.assertIn("Lembrete agendado", r_lemb)
                self.assertIn("Tirar o café", agendar_lembrete(acao="listar"))
                venc = mem.consumir_lembretes_vencidos(time.time() + 120)
                self.assertEqual(len(venc), 1)
                self.assertEqual(venc[0][1], "Tirar o café")

        # 2) Reparo local de JSON malformado no Cerebro + parada antecipada por ambiguidade
        self.assertEqual(Cerebro._reparar_json_argumentos('```json\n{"titulo": "Firefox",}\n```'), {"titulo": "Firefox"})
        self.assertEqual(Cerebro._reparar_json_argumentos('{"contato": "Dayane", "mensagem": "Oi"'), {"contato": "Dayane", "mensagem": "Oi"})
        self.assertEqual(Cerebro._reparar_json_argumentos("{'acao': 'ler'}"), {"acao": "ler"})
        self.assertTrue(Cerebro._deve_parar_por_confirmacao("Encontrei mais de um contato parecido (Ana Silva, Ana Souza)."))

        # 3) diagnosticar_sistema, clipboard sanitizado e nota_rapida
        diag = diagnosticar_sistema()
        self.assertIn("CPU em", diag)
        self.assertIn("RAM em", diag)
        self.assertIn("worker Python 3.12", diag)

        with patch("pyperclip.paste", return_value="Chave secreta gsk_1234567890abcdef e texto normal"):
            clip = gerenciar_clipboard("ler")
        self.assertNotIn("gsk_1234567890abcdef", clip)
        self.assertIn("[REDACTED]", clip)
        self.assertIn("texto normal", clip)

        with tempfile.TemporaryDirectory() as tmp:
            arq_notas = Path(tmp) / "notas_jarvis.md"
            self.assertIn("Nota rápida salva", nota_rapida("salvar", "Reunião às 15h", titulo="Agenda", caminho_notas=arq_notas))
            self.assertIn("Reunião às 15h", nota_rapida("listar", caminho_notas=arq_notas))

        # 4) Multi-frame face_verify no worker 3.12: rejeita câmera tampada/escura e aceita 3 frames nítidos com variação sutil
        with tempfile.TemporaryDirectory() as tmp:
            ref_img = Path(tmp) / "ref.jpg"
            f1 = Path(tmp) / "f1.jpg"
            f2 = Path(tmp) / "f2.jpg"
            f3 = Path(tmp) / "f3.jpg"
            escuro = Path(tmp) / "escuro.jpg"

            base = np.zeros((240, 320, 3), dtype=np.uint8)
            base[40:200, 80:240] = (180, 150, 130)
            base[85:105, 115:145] = (30, 30, 30)
            base[85:105, 175:205] = (30, 30, 30)
            base[145:165, 130:190] = (120, 60, 60)
            Image.fromarray(base, mode="RGB").save(ref_img, format="JPEG")
            Image.fromarray(base, mode="RGB").save(f1, format="JPEG")
            base2 = np.clip(base.astype(np.int16) + 2, 0, 255).astype(np.uint8)
            base3 = np.clip(base.astype(np.int16) - 2, 0, 255).astype(np.uint8)
            Image.fromarray(base2, mode="RGB").save(f2, format="JPEG")
            Image.fromarray(base3, mode="RGB").save(f3, format="JPEG")
            Image.fromarray(np.full((240, 320, 3), 4, dtype=np.uint8), mode="RGB").save(escuro, format="JPEG")

            res_multi_ok = executar_protocolo_seguranca(ref_path=ref_img, probe_paths=[f1, f2, f3])
            self.assertTrue(res_multi_ok["autorizado"])

            res_escuro = executar_protocolo_seguranca(ref_path=ref_img, probe_paths=[escuro, escuro, escuro])
            self.assertFalse(res_escuro["autorizado"])
            self.assertIn("tampada", res_escuro["mensagem"].lower())

        # 5) Badges na API (worker_status e acao_rapida_biometria)
        api = JarvisAPI()
        cfg = api.configuracao()
        self.assertIn("worker_status", cfg)
        self.assertFalse(api.acao_rapida_biometria("invalida"))







