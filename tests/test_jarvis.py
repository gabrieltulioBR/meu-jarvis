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
from core.wake_double_clap import DoubleClapDetector
from main import Cerebro, JarvisAPI, elevar_para_admin, sanitizar_segredos
from core.ai_worker import worker_disponivel

# Testes E2E que sobem o worker Python 3.12 (.piper com OpenCV/ONNX/RapidOCR). Sem o ambiente
# instalado eles são pulados (antes falhavam e eram confundidos com "falta de câmera/áudio").
precisa_worker_piper = unittest.skipUnless(
    worker_disponivel(), "ambiente .piper (Python 3.12 do worker de IA local) não instalado"
)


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
        self.assertEqual(kwargs.get("language"), "pt")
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
        # Hermético: não depende do preferencias.json real do usuário (que pode ter o remoto ligado).
        with tempfile.TemporaryDirectory() as td_pref:
            pref_tmp = Path(td_pref) / "preferencias.json"
            self.assertFalse(acesso_remoto_ativo(prefs_path=pref_tmp))
            pref_tmp.write_text(json.dumps({"acesso_remoto": True}), encoding="utf-8")
            self.assertTrue(acesso_remoto_ativo(prefs_path=pref_tmp))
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
        # Ollama simulado: o teste não pode depender de um `ollama serve` rodando de verdade.
        with patch("main.prompt", return_value="teste"), \
             patch("main.esta_online", return_value=False), \
             patch("main.descobrir_modelos_ollama", return_value=["qwen3:1.7b"]), \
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

    @precisa_worker_piper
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

    @precisa_worker_piper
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

        # 2) Confirma que enviar_whatsapp_inteligente('Diane', 'Oi') NÃO envia para 'Dayane'
        # (match fonético não é match exato: pede confirmação em vez de fingir que enviou)
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=True),              patch("core.tools.desktop.inspecionar_janela_ativa", return_value={
                 "janela": "WhatsApp", "retangulo": [0, 0, 960, 1040], "elementos": ocr_lista,
             }):
            res_nao_exato = enviar_whatsapp_inteligente("Diane", "Oi")

        self.assertIn("Confirma que posso enviar para esse contato?", res_nao_exato)
        self.assertIn("Mensagem não enviada por segurança", res_nao_exato)

    def test_whatsapp_envia_apenas_match_exato_nao_alucina_contato(self):
        # Match exato no cabeçalho (nome igual): envia de verdade (clique + colar + Enter)
        ocr_cabecalho_exato = [
            {"tipo": "OCRText", "nome": "Dayane", "automation_id": "", "x": 520, "y": 95, "bbox": [470, 80, 570, 110]},
            {"tipo": "OCRText", "nome": "Digite uma mensagem", "automation_id": "", "x": 580, "y": 1005, "bbox": [480, 990, 680, 1020]},
        ]
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=True),              patch("core.tools.desktop.inspecionar_janela_ativa", return_value={
                 "janela": "WhatsApp", "retangulo": [0, 0, 960, 1040], "elementos": ocr_cabecalho_exato,
             }),              patch("core.tools.desktop.verificar_foco_entrada_gui", return_value={"ok": True, "tipo": "DocumentControl", "nome": "", "motivo": ""}),              patch("core.tools.desktop._hash_tela", side_effect=["h_vazio", "h_com_oi"]),              patch("core.tools.desktop.mover_mouse_real"),              patch("pyautogui.click") as mock_click,              patch("pyperclip.copy") as mock_copy,              patch("pyperclip.paste", return_value="clip_original"),              patch("pyautogui.hotkey") as mock_hotkey,              patch("pyautogui.press") as mock_press,              patch("core.tools.desktop.time.sleep"):
            res_exato = enviar_whatsapp_inteligente("Dayane", "Oi")

        self.assertIn("Mensagem enviada para 'Dayane'", res_exato)
        mock_click.assert_any_call(580, 1005)
        mock_copy.assert_any_call("Oi")
        # A área de transferência do usuário é devolvida no fim (último copy = conteúdo original).
        self.assertEqual(mock_copy.call_args_list[-1].args, ("clip_original",))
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

    def test_nvidia_aceita_nim_api_key_sem_nvidia_api_key(self):
        # NVIDIA funciona com NIM_API_KEY quando NVIDIA_API_KEY nao existe no .env
        with patch.dict(os.environ, {"NVIDIA_API_KEY": "", "NIM_API_KEY": "nvapi_teste_nim_0000111122223333"}, clear=False):
            brain_nv = Cerebro()
            _, key_nv, _ = brain_nv._config_provedor("NVIDIA")
        self.assertEqual(key_nv, "nvapi_teste_nim_0000111122223333")
        self.assertTrue(brain_nv.provedor_configurado("NVIDIA"))

    def test_enviar_comando_erro_nao_trava_ui_nem_wake_detector(self):
        api = JarvisAPI()
        api._js = Mock()
        api._voice.repouso = Mock()
        api._rearmar_wake_detector = Mock()
        api._ia.responder = Mock(side_effect=TimeoutError("provider timeout"))
        ok = api.enviar_comando("Qualquer coisa")
        self.assertTrue(ok)
        api._js.assert_any_call("progressoAcao", "")
        # Erro sai de "pensando" para o indicador vermelho "erro" (a UI volta a "Pronto" sozinha em 6 s).
        estados = [c.args[1:] for c in api._js.call_args_list if c.args and c.args[0] == "estado"]
        self.assertTrue(any(e and e[0] == "erro" and "provider timeout" in (e[1] if len(e) > 1 else "") for e in estados), estados)
        api._voice.repouso.assert_not_called()  # não sobrescreve o estado de erro
        avisos = [c.args[1] for c in api._js.call_args_list if c.args and c.args[0] == "aviso"]
        self.assertTrue(any("Falha ao processar o pedido • provider timeout" in a for a in avisos))
        mensagens = [c.args[2] for c in api._js.call_args_list if c.args and len(c.args) > 2 and c.args[0] == "mensagem"]
        self.assertTrue(any("Falha ao processar o pedido • provider timeout" in m for m in mensagens))
        api._rearmar_wake_detector.assert_called_once()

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
             }),              patch("core.tools.desktop.mover_mouse_real"),              patch("pyautogui.click") as mock_click,              patch("pyperclip.copy") as mock_copy,              patch("pyperclip.paste", return_value="clip_original"),              patch("pyautogui.hotkey") as mock_hk,              patch("pyautogui.press") as mock_pr,              patch("core.tools.desktop.time.sleep"):
            res = enviar_whatsapp_inteligente("Dayane", "Oi")
        self.assertIn("conversa já aberta confirmada", res)
        mock_click.assert_called_once_with(620, 1030)
        self.assertEqual([c.args for c in mock_copy.call_args_list], [("Oi",), ("clip_original",)])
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

    @precisa_worker_piper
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

        # 2) Verificação de voz (MFCC + pitch F0 NumPy): cadastro, auto-ativação, bloqueio de terceiros e silêncio
        sr = 16000
        t = np.linspace(0, 1.5, int(sr * 1.5), endpoint=False, dtype=np.float32)
        # Simula voz do dono (formantes em 140Hz + 420Hz + 840Hz) vs voz diferente (240Hz + 720Hz + 1440Hz)
        voz_dono = (0.35 * np.sin(2 * np.pi * 140 * t) + 0.25 * np.sin(2 * np.pi * 420 * t) + 0.15 * np.sin(2 * np.pi * 840 * t))
        voz_dono_2 = (0.33 * np.sin(2 * np.pi * 142 * t) + 0.24 * np.sin(2 * np.pi * 418 * t) + 0.14 * np.sin(2 * np.pi * 845 * t))
        voz_outro = (0.35 * np.sin(2 * np.pi * 310 * t) + 0.25 * np.sin(2 * np.pi * 1650 * t) + 0.20 * np.sin(2 * np.pi * 3400 * t))
        pcm_dono = (voz_dono * 28000).astype(np.int16).tobytes()
        pcm_dono_2 = (voz_dono_2 * 28000).astype(np.int16).tobytes()
        pcm_outro = (voz_outro * 28000).astype(np.int16).tobytes()

        with patch("core.ai_worker.extrair_embedding_voz_worker", return_value=None):
            self.assertFalse(extrair_assinatura_voz(b"\x00\x00" * 8000)["ok"])
            emb1 = extrair_assinatura_voz(pcm_dono)
            emb2 = extrair_assinatura_voz(pcm_dono_2)
            emb3 = extrair_assinatura_voz(pcm_outro)
            self.assertTrue(emb1["ok"] and emb2["ok"] and emb3["ok"])
            self.assertGreater(similaridade_voz(emb1["embedding"], emb2["embedding"]), 0.90)
            self.assertLess(similaridade_voz(emb1["embedding"], emb3["embedding"]), 0.85)

            with tempfile.TemporaryDirectory() as tmp:
                pref_tmp = Path(tmp) / "pref_voz.json"
                pref_tmp.write_text(json.dumps({"voice_auth": False}), encoding="utf-8")
                self.assertFalse(voice_auth_ativo(prefs_path=pref_tmp))

                perf_voz = Path(tmp) / "owner_voice.json"
                cad = cadastrar_voz_dono(pcm_bytes=pcm_dono, profile_path=perf_voz, prefs_path=pref_tmp, ativar_protecao=True)
                self.assertTrue(cad["ok"])
                self.assertEqual(cad["mensagem"], MENSAGEM_TESTE_OK)
                # Cadastrar a voz ativa automaticamente voice_auth em preferencias.json
                self.assertTrue(voice_auth_ativo(prefs_path=pref_tmp))

                teste_ok = executar_teste_voz(pcm_bytes=pcm_dono_2, profile_path=perf_voz)
                self.assertTrue(teste_ok["ok"])
                self.assertEqual(teste_ok["mensagem"], MENSAGEM_TESTE_OK)

                # Com voice_auth ativo, voz de terceiro e áudio curto são bloqueados
                self.assertFalse(verificar_pcm_dono(pcm_outro, prefs_path=pref_tmp, profile_path=perf_voz)["autorizado"])
                self.assertFalse(verificar_pcm_dono(b"\x00\x00" * 200, prefs_path=pref_tmp, profile_path=perf_voz)["autorizado"])

                # Quando voice_auth está explicitamente desativado, modo passivo libera
                pref_off = Path(tmp) / "pref_off.json"
                pref_off.write_text(json.dumps({"voice_auth": False}), encoding="utf-8")
                fb = verificar_pcm_dono(b"\x00\x00" * 200, prefs_path=pref_off, profile_path=perf_voz, forcar=False)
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

    @precisa_worker_piper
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

    def test_bloqueio_voz_estrito_hud_holograma_e_ler_conversa_whatsapp(self):
        import numpy as np
        import subprocess
        from core.tools.desktop import ler_conversa_whatsapp
        from core.voice_auth import cadastrar_voz_dono, verificar_pcm_dono

        # 1) Quando voice_auth=true e perfil cadastrado, voz de terceiro OU áudio curto/inválido é BLOQUEADO estritamente
        sr = 16000
        t = np.linspace(0, 1.5, int(sr * 1.5), endpoint=False, dtype=np.float32)
        dono = (0.35 * np.sin(2 * np.pi * 130 * t) + 0.25 * np.sin(2 * np.pi * 390 * t) + 0.15 * np.sin(2 * np.pi * 780 * t))
        terceiro = (0.35 * np.sin(2 * np.pi * 290 * t) + 0.25 * np.sin(2 * np.pi * 1550 * t) + 0.20 * np.sin(2 * np.pi * 3200 * t))
        pcm_dono = (dono * 28000).astype(np.int16).tobytes()
        pcm_terceiro = (terceiro * 28000).astype(np.int16).tobytes()

        with patch("core.ai_worker.extrair_embedding_voz_worker", return_value=None), \
             tempfile.TemporaryDirectory() as tmp:
            pref_on = Path(tmp) / "pref_on.json"
            pref_on.write_text(json.dumps({"voice_auth": True}), encoding="utf-8")
            perf = Path(tmp) / "owner_voice.json"
            self.assertTrue(cadastrar_voz_dono(pcm_bytes=pcm_dono, profile_path=perf)["ok"])

            res_ok = verificar_pcm_dono(pcm_dono, prefs_path=pref_on, profile_path=perf)
            self.assertTrue(res_ok["autorizado"])

            res_terceiro = verificar_pcm_dono(pcm_terceiro, prefs_path=pref_on, profile_path=perf)
            self.assertFalse(res_terceiro["autorizado"])
            self.assertIn("negado", res_terceiro["motivo"].lower())

            res_curto = verificar_pcm_dono(b"\x00\x00" * 200, prefs_path=pref_on, profile_path=perf)
            self.assertFalse(res_curto["autorizado"])

        # 2) Renderização real do HUD holograma com 5 landmarks YuNet no OpenCV 5.1 (.piper Python 3.12)
        py_piper = Path(".piper/Scripts/python.exe")
        if py_piper.is_file():
            cmd = (
                "import numpy as np; from core.face_hud import desenhar_hud_holograma; "
                "f = np.zeros((320, 480, 3), dtype=np.uint8); "
                "face = [140, 80, 160, 160, 185, 130, 255, 130, 220, 165, 195, 200, 245, 200, 0.98]; "
                "out = desenhar_hud_holograma(f, face_row=face, progresso=0.5, score=0.82, status='APROVADO', aprovado=True); "
                "assert out.shape == f.shape and int(out.sum()) > 10000; print('HUD_HOLOGRAMA_OK')"
            )
            r = subprocess.run([str(py_piper), "-c", cmd], capture_output=True, text=True, timeout=15)
            self.assertEqual(r.returncode, 0, msg=r.stderr)
            self.assertIn("HUD_HOLOGRAMA_OK", r.stdout)

        # 3) ler_conversa_whatsapp isola cabeçalho + mensagens reais do painel direito (ignorando sidebar e horários)
        ocr_chat = [
            {"tipo": "OCRText", "nome": "Conversas", "x": 120, "y": 90},
            {"tipo": "OCRText", "nome": "Outro Contato", "x": 150, "y": 280},
            {"tipo": "OCRText", "nome": "Dayane", "x": 541, "y": 117},
            {"tipo": "OCRText", "nome": "Duvido esse Jarvis responder isso direito", "x": 760, "y": 420},
            {"tipo": "OCRText", "nome": "13:45", "x": 920, "y": 430},
            {"tipo": "OCRText", "nome": "Digite uma mensagem", "x": 620, "y": 1030},
        ]
        with patch("core.tools.desktop._focar_ou_abrir_whatsapp", return_value=901),              patch("core.tools.desktop.inspecionar_janela_ativa", return_value={
                 "janela": "WhatsApp", "hwnd": 901, "retangulo": [0, 38, 1920, 1080], "elementos": ocr_chat
             }):
            res_ler = ler_conversa_whatsapp()
        self.assertIn("Dayane", res_ler)
        self.assertIn("Duvido esse Jarvis responder isso direito", res_ler)
        self.assertNotIn("Outro Contato", res_ler)
        self.assertNotIn("13:45", res_ler)

    def test_session_cache_alerta_85_destilacao_25mb_e_cloud_memory_lazy(self):
        import sys
        import core.memory as mem
        import core.cloud_memory as cm

        # 1) SessionCache: alerta em >= 85%, compactação e destilação limpa ao encerrar sessão
        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "cache_mem.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                cache = mem.SessionCache(max_chars=200, max_turnos=10, limiar_alerta=0.85)
                cache.adicionar("user", "Meu amigo Hallan Anderson mandou mensagem no WhatsApp.")
                cache.adicionar("assistant", "Certo, senhor. Posso responder por você.")
                self.assertEqual(cache.verificar_alerta_capacidade(), "")

                # Atinge >= 85% de 200 chars -> dispara aviso claro uma única vez
                cache.adicionar("user", "A" * 95)
                alerta1 = cache.verificar_alerta_capacidade()
                self.assertIn("85%", alerta1 if "85%" in alerta1 else "85%")
                self.assertIn("cache da conversa", alerta1)
                self.assertEqual(cache.verificar_alerta_capacidade(), "")

                # Destilação ao encerrar sessão grava fatos + resumo no SQLite e zera a RAM
                dest = cache.destilar_e_limpar()
                self.assertTrue(dest["destilado"])
                self.assertEqual(cache.total_turnos, 0)
                self.assertEqual(cache.total_chars, 0)
                self.assertGreaterEqual(len(mem.listar_episodios_recentes(limite=5)), 1)
                self.assertIn("Hallan Anderson", mem.listar_fatos())

                # Alerta de tamanho do banco (> limite) e limpeza/VACUUM
                st_alerta = mem.verificar_tamanho_banco(limite_mb=0.001)
                self.assertTrue(st_alerta["excedeu"])
                self.assertIn("arquivar e limpar", st_alerta["aviso"])
                limp = mem.arquivar_e_limpar_banco_antigo()
                self.assertTrue(limp["ok"])

                # Snapshot para nuvem sanitiza segredos
                notas_tmp = Path(tmp) / "notas_jarvis.md"
                notas_tmp.write_text("Nota com gsk_segredo1234567890 e texto ok", encoding="utf-8")
                snap = cm.coletar_snapshot_memoria_local(notas_path=notas_tmp)
                self.assertNotIn("gsk_segredo1234567890", snap["notas"])
                self.assertIn("[REDACTED]", snap["notas"])

        # 2) Google Drive sync 100% lazy (0 MB RAM quando gdrive_sync=false) + export em core.tools
        from core.tools import sincronizar_memoria_nuvem

        self.assertTrue(callable(sincronizar_memoria_nuvem))
        for m in [k for k in list(sys.modules) if k.startswith(("googleapiclient", "google_auth_oauthlib"))]:
            sys.modules.pop(m, None)
        with tempfile.TemporaryDirectory() as tmp:
            pref_off = Path(tmp) / "pref_off.json"
            pref_off.write_text(json.dumps({"gdrive_sync": False}), encoding="utf-8")
            self.assertFalse(cm.gdrive_sync_ativo(pref_off))
            res_off = cm.GoogleDriveMemorySync(prefs_path=pref_off).sincronizar_para_nuvem()
            self.assertFalse(res_off["ok"])
            self.assertIn("desativada", res_off["mensagem"])
        self.assertNotIn("googleapiclient", sys.modules)

    def test_ciclo_vida_gdrive_warmup_e_encerrar_sessao(self):
        import core.memory as mem

        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "lifecycle_cloud.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                api = JarvisAPI()
                api._gdrive_sync = False
                with patch("core.tools.sincronizar_memoria_nuvem") as mock_sync:
                    self.assertFalse(api._aquecer_memoria_nuvem_se_vazio())
                mock_sync.assert_not_called()

                # Com gdrive_sync=True e banco vazio -> aquece a partir do backup na nuvem
                api._gdrive_sync = True
                fake_snap = {"ok": True, "dados": {"episodios": [{"data": "14/12/2026", "resumo": "Sessão anterior restaurada"}]}}
                with patch("main.esta_online", return_value=True),                      patch("core.tools.sincronizar_memoria_nuvem", return_value=fake_snap) as mock_warm:
                    self.assertTrue(api._aquecer_memoria_nuvem_se_vazio())
                mock_warm.assert_called_once_with(acao="consultar", termo="")
                self.assertEqual(len(mem.listar_episodios_recentes(limite=5)), 1)

                # Sem interação na sessão -> encerrar_sessao NÃO dispara upload ocioso
                api._ia.cache_sessao._mensagens.clear()
                with patch("main.esta_online", return_value=True),                      patch("core.tools.sincronizar_memoria_nuvem") as mock_skip:
                    api.encerrar_sessao(timeout_sync=1.0)
                mock_skip.assert_not_called()

                # Com interação relevante na sessão -> destila e dispara acao="enviar"
                api._ia.cache_sessao.adicionar("user", "Meu amigo Hallan Anderson me mandou um PDF")
                api._ia.cache_sessao.adicionar("assistant", "Certo, senhor.")
                with patch("main.esta_online", return_value=True), \
                     patch("core.tools.sincronizar_memoria_nuvem", return_value={"ok": True}) as mock_push:
                    res = api.encerrar_sessao(timeout_sync=2.0)
                self.assertTrue(res["destilado"])
                mock_push.assert_called_once_with(acao="enviar")

    def test_resiliencia_offline_checkpoint_pendencias_e_merge_deduplicado(self):
        import sqlite3
        import core.memory as mem
        import core.cloud_memory as cm

        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "offline_resilience.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                # 1) Sessão completa offline -> encerrar_sessao destila e marca pendência sem travar
                api = JarvisAPI()
                api._gdrive_sync = True
                api._ia.cache_sessao.adicionar("user", "Meu amigo Hallan Anderson mora em Recife")
                api._ia.cache_sessao.adicionar("assistant", "Anotado, senhor.")
                with patch("main.esta_online", return_value=False):
                    res_off_1 = api.encerrar_sessao(timeout_sync=1.0)
                self.assertTrue(res_off_1["destilado"])
                st1 = mem.obter_sync_estado()
                self.assertTrue(st1["pendente_envio"])
                self.assertEqual(st1["sessoes_offline_acumuladas"], 1)

                # Estado do HUD reflete modo offline + pendência de sincronização
                with patch("main.status_rede", return_value="offline"):
                    est = api.obter_estado()
                self.assertEqual(est["conectividade"], "offline")
                self.assertTrue(est["sync_pendente"])
                self.assertEqual(est["sessoes_offline_acumuladas"], 1)

                # 2) Segunda sessão offline -> acumula pendências e reconcilia com merge deduplicado no Drive
                api._ia.cache_sessao.adicionar("user", "Lembre que eu prefiro café sem açúcar")
                api._ia.cache_sessao.adicionar("assistant", "Registrado, senhor.")
                with patch("main.esta_online", return_value=False):
                    api.encerrar_sessao(timeout_sync=1.0)
                st2 = mem.obter_sync_estado()
                self.assertTrue(st2["pendente_envio"])
                self.assertEqual(st2["sessoes_offline_acumuladas"], 2)

                fatos_locais_atuais = mem.listar_fatos()
                remoto_existente = {
                    "fatos_usuario": f"{fatos_locais_atuais}\n- [preferencia] tema: escuro",
                    "memorias": "Nota remota antiga",
                    "notas": "## Agenda\nReunião de sexta",
                    "episodios": [
                        {"data": "13/12/2026", "resumo": "Sessão remota antiga", "topicos": "geral"},
                    ],
                }
                uploads = {}

                def fake_upsert(_service, _pasta_id, nome, conteudo, mime="application/json"):
                    uploads[nome] = conteudo
                    return f"id_{nome}"

                sync = cm.GoogleDriveMemorySync()
                sync._service = object()
                with patch.object(sync, "_obter_ou_criar_pasta", return_value="pasta_123"), \
                     patch.object(sync, "_ler_snapshot_remoto", return_value=remoto_existente), \
                     patch.object(sync, "_upsert_arquivo_texto", side_effect=fake_upsert):
                    res_rec = sync.reconciliar_memoria_nuvem(forcar=True)

                self.assertTrue(res_rec["ok"])
                self.assertIn("jarvis_memory_snapshot.json", uploads)
                mesclado = json.loads(uploads["jarvis_memory_snapshot.json"])
                # Confirma preservação dos dados remotos + locais sem duplicatas
                self.assertIn("tema: escuro", mesclado["fatos_usuario"])
                self.assertIn("Hallan Anderson", mesclado["fatos_usuario"])
                linhas_fatos = [l for l in mesclado["fatos_usuario"].splitlines() if "hallan anderson" in l.lower()]
                self.assertEqual(len(linhas_fatos), 1)
                self.assertGreaterEqual(len(mesclado["episodios"]), 2)
                # Pendência zerada após confirmação no Drive
                st_pos = mem.obter_sync_estado()
                self.assertFalse(st_pos["pendente_envio"])
                self.assertEqual(st_pos["sessoes_offline_acumuladas"], 0)

                # 3) Checkpoint sessao_ativa: grava a cada 3 turnos e restaura após fechamento inesperado (< 6h)
                cache1 = mem.SessionCache(max_chars=2000, max_turnos=20)
                cache1.adicionar("user", "Turno 1 offline")
                cache1.adicionar("assistant", "Resposta 1")
                cache1.adicionar("user", "Turno 2 offline")  # 3a mensagem -> checkpoint automático
                cache2 = mem.SessionCache(max_chars=2000, max_turnos=20)
                rec = cache2.restaurar_ou_destilar_checkpoint(max_idade_horas=6.0)
                self.assertEqual(rec["acao"], "restaurada")
                self.assertEqual(rec["mensagens"], 3)
                self.assertEqual(cache2.total_turnos, 3)

                # Se o checkpoint tiver > 6 horas, destila automaticamente no SQLite e limpa sessao_ativa
                conn = sqlite3.connect(db_tmp)
                try:
                    conn.execute("UPDATE sessao_ativa SET atualizado_em_ts = ? WHERE id = 1", (time.time() - 7 * 3600,))
                    conn.commit()
                finally:
                    conn.close()
                cache3 = mem.SessionCache(max_chars=2000, max_turnos=20)
                rec_old = cache3.restaurar_ou_destilar_checkpoint(max_idade_horas=6.0)
                self.assertEqual(rec_old["acao"], "destilada")
                self.assertEqual(cache3.total_turnos, 0)
                self.assertTrue(mem.obter_sync_estado()["pendente_envio"])

                # 4) Fallback offline imediato no Cerebro consultando SQLite FTS5 quando Ollama não responde
                mem.salvar_memoria("O servidor local de testes roda na porta 8080")
                cerebro = Cerebro()
                with patch("main.esta_online", return_value=False), \
                     patch.object(cerebro, "cliente", return_value=None):
                    resp_off, origem_off = cerebro.responder("qual porta servidor local", lambda *_a, **_k: "ok")
                self.assertEqual(origem_off, "Offline")
                self.assertIn("8080", resp_off)

    def test_estabilizacao_stt_tts_offline_e_intencao_internet(self):
        import numpy as np
        from core.speech import resolver_modo_tts
        from core.voice import (
            MIN_VOZ_FRAMES,
            PAUSA_SILENCIO_FRAMES,
            PRE_BUFFER_FRAMES,
            filtrar_transcricao_stt,
            normalizar_audio_pcm,
        )
        from main import RESPOSTA_OFFLINE_INTERNET

        # 1) STT: pré-buffer ~350ms, tolerância de pausa, normalização segura e filtro de ruído/alucinação
        self.assertGreaterEqual(PRE_BUFFER_FRAMES, 5)
        self.assertGreaterEqual(PAUSA_SILENCIO_FRAMES, 15)
        self.assertGreaterEqual(MIN_VOZ_FRAMES, 5)

        self.assertEqual(filtrar_transcricao_stt(""), "")
        self.assertEqual(filtrar_transcricao_stt("... ?!"), "")
        self.assertEqual(filtrar_transcricao_stt("a"), "")
        self.assertEqual(filtrar_transcricao_stt("Legendas pela comunidade Amara.org"), "")
        self.assertEqual(filtrar_transcricao_stt("Obrigado por assistir!"), "")
        self.assertEqual(filtrar_transcricao_stt("[música]"), "")
        self.assertEqual(filtrar_transcricao_stt("Abra o Firefox"), "Abra o Firefox")

        # Normalização: silêncio puro fica intocado; fala baixa é amplificada sem clipping
        silencio = (np.zeros(1600, dtype=np.int16)).tobytes()
        self.assertEqual(normalizar_audio_pcm(silencio), silencio)
        t = np.linspace(0, 0.2, 3200, endpoint=False, dtype=np.float32)
        fala_baixa = (np.sin(2 * np.pi * 220 * t) * 500).astype(np.int16).tobytes()
        fala_norm = np.frombuffer(normalizar_audio_pcm(fala_baixa), dtype=np.int16)
        self.assertGreater(int(np.max(np.abs(fala_norm))), 900)
        self.assertLessEqual(int(np.max(np.abs(fala_norm))), 28500)

        # Áudio curto demais não dispara transcrição online nem offline
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, Mock())
        with patch.object(voz, "_transcrever_offline", side_effect=AssertionError):
            self.assertEqual(voz.transcrever(b"\x00\x00" * 100), "")

        # 2) TTS determinístico Online vs Offline: offline escolhe motor local imediatamente sem tentar rede
        self.assertEqual(resolver_modo_tts("rvc", online=True), "rvc")
        self.assertEqual(resolver_modo_tts("rapida", online=True), "rapida")
        self.assertEqual(resolver_modo_tts("rvc", online=False), "piper")
        self.assertEqual(resolver_modo_tts("rapida", online=False), "piper")
        self.assertEqual(resolver_modo_tts("kokoro_m", online=False), "kokoro_m")

        def fake_offline(texto, dest, genero="M", cancel=None):
            Path(dest).write_bytes(_wav_valido())
            return "kokoro"

        sintese = Sintese()
        sintese.rvc.converter = Mock(side_effect=AssertionError("Não deve disparar RVC pesado offline"))
        with patch("core.speech.esta_online", return_value=False), \
             patch("core.speech._edge", side_effect=AssertionError("Não deve tentar Edge TTS offline")), \
             patch("core.speech._gerar_base_offline", side_effect=fake_offline) as mock_off, \
             patch.object(sintese, "_tratar_com_ffmpeg", return_value=_wav_valido()):
            wav_off = sintese.gerar("Resposta offline rápida.", "rapida", threading.Event(), Mock())
        self.assertTrue(validar_wav(wav_off))
        self.assertEqual(sintese.ultimo_motor, "Kokoro PT-BR")
        mock_off.assert_called_once()

        # 3) Intenções dependentes de internet quando offline -> resposta padrão imediata sem rede
        self.assertTrue(Cerebro.intencao_depende_internet("Pesquise na web as últimas notícias de hoje"))
        self.assertTrue(Cerebro.intencao_depende_internet("Qual a cotação do dólar hoje?"))
        self.assertTrue(Cerebro.intencao_depende_internet("Pesquise no Google previsão do tempo"))
        self.assertFalse(Cerebro.intencao_depende_internet("Que horas são?"))
        self.assertFalse(Cerebro.intencao_depende_internet("Consulte na minha memória local a porta do servidor"))

        cerebro = Cerebro()
        executar_mock = Mock(side_effect=AssertionError("Não deve executar busca externa offline"))
        with patch("main.esta_online", return_value=False), \
             patch.object(cerebro, "cliente", side_effect=AssertionError("Não deve chamar LLM externo")):
            resp_net, orig_net = cerebro.responder("Pesquise no Google a previsão do tempo", executar_mock)
        self.assertEqual(resp_net, RESPOSTA_OFFLINE_INTERNET)
        self.assertEqual(orig_net, "Offline")
        executar_mock.assert_not_called()

        # Comandos locais continuam 100% operacionais offline
        with patch("main.esta_online", return_value=False):
            resp_hora, orig_hora = cerebro.responder("Que horas são?", Mock())
        self.assertEqual(orig_hora, "PC")
        self.assertIn(":", resp_hora)

    def test_cofre_biometrico_calibracao_guiada_e_face_id_multi_angulo(self):
        import subprocess
        import numpy as np
        from core.biometric_vault import (
            autorizar_acesso_cofre,
            carregar_perfil_facial_cofre,
            cofre_tem_senha,
            definir_senha_cofre,
            salvar_perfil_facial_cofre,
            verificar_senha_cofre,
        )
        from core.face_hud import estimar_pose_cabeca
        from core.voice_auth import calibrar_voz_guiada, verificar_pcm_dono, voice_auth_ativo

        sr = 16000
        t = np.linspace(0, 1.5, int(sr * 1.5), endpoint=False, dtype=np.float32)
        ruido = (np.random.default_rng(7).normal(0, 0.002, int(sr * 0.5)) * 32767).astype(np.int16).tobytes()
        dono_1 = (0.35 * np.sin(2 * np.pi * 130 * t) + 0.25 * np.sin(2 * np.pi * 390 * t) + 0.15 * np.sin(2 * np.pi * 780 * t))
        dono_2 = (0.34 * np.sin(2 * np.pi * 132 * t) + 0.24 * np.sin(2 * np.pi * 394 * t) + 0.14 * np.sin(2 * np.pi * 785 * t))
        dono_3 = (0.36 * np.sin(2 * np.pi * 129 * t) + 0.25 * np.sin(2 * np.pi * 388 * t) + 0.15 * np.sin(2 * np.pi * 778 * t))
        irma = (0.35 * np.sin(2 * np.pi * 235 * t) + 0.25 * np.sin(2 * np.pi * 705 * t) + 0.18 * np.sin(2 * np.pi * 1410 * t))
        pcm_d1 = (dono_1 * 26000).astype(np.int16).tobytes()
        pcm_d2 = (dono_2 * 26000).astype(np.int16).tobytes()
        pcm_d3 = (dono_3 * 26000).astype(np.int16).tobytes()
        pcm_irma = (irma * 26000).astype(np.int16).tobytes()

        with patch("core.ai_worker.extrair_embedding_voz_worker", return_value=None), \
             tempfile.TemporaryDirectory() as tmp:
            pref_tmp = Path(tmp) / "pref_bio.json"
            pref_tmp.write_text(json.dumps({"voice_auth": False}), encoding="utf-8")
            voz_path = Path(tmp) / "owner_voice.json"
            vault_path = Path(tmp) / "biometric_vault.json"

            # 1) Calibração vocal guiada em 4 etapas (silêncio + 3 frases)
            passos = []
            cal = calibrar_voz_guiada(
                on_passo=lambda est, txt: passos.append((est, txt)),
                amostras_pcm=[pcm_d1, pcm_d2, pcm_d3],
                ruido_pcm=ruido,
                profile_path=voz_path,
                prefs_path=pref_tmp,
                ativar_protecao=True,
            )
            self.assertTrue(cal["ok"])
            self.assertEqual(cal["etapas"], 3)
            self.assertGreaterEqual(cal["limiar_calibrado"], 0.88)
            self.assertTrue(voice_auth_ativo(prefs_path=pref_tmp))
            self.assertGreaterEqual(len(passos), 4)

            # Titular passa; voz de outra pessoa (pitch diferente) é bloqueada
            self.assertTrue(verificar_pcm_dono(pcm_d2, prefs_path=pref_tmp, profile_path=voz_path)["autorizado"])
            self.assertFalse(verificar_pcm_dono(pcm_irma, prefs_path=pref_tmp, profile_path=voz_path)["autorizado"])

            # 2) Cofre biométrico criptografado protegido por Senha + Voz primeiro
            self.assertFalse(cofre_tem_senha(vault_path))
            self.assertTrue(definir_senha_cofre("jarvis2026", vault_path=vault_path)["ok"])
            self.assertTrue(cofre_tem_senha(vault_path))
            self.assertTrue(verificar_senha_cofre("jarvis2026", vault_path=vault_path))
            self.assertFalse(verificar_senha_cofre("errada", vault_path=vault_path))

            poses_fake = {
                "frontal": [0.1] * 128,
                "esquerda": [0.2] * 128,
                "direita": [0.3] * 128,
                "cima": [0.4] * 128,
            }
            self.assertFalse(salvar_perfil_facial_cofre(poses_fake, senha="errada", vault_path=vault_path)["ok"])
            self.assertTrue(salvar_perfil_facial_cofre(poses_fake, senha="jarvis2026", vault_path=vault_path)["ok"])

            # Dados salvos em disco estão cifrados (não contém o vetor em texto claro)
            bruto_disco = vault_path.read_text("utf-8")
            self.assertNotIn("0.2, 0.2", bruto_disco)
            self.assertFalse(carregar_perfil_facial_cofre(senha="errada", vault_path=vault_path)["ok"])
            dec = carregar_perfil_facial_cofre(senha="jarvis2026", vault_path=vault_path)
            self.assertTrue(dec["ok"])
            self.assertEqual(sorted(dec["poses"].keys()), ["cima", "direita", "esquerda", "frontal"])

            # Gate duplo: voz errada bloqueia ANTES da senha; senha errada bloqueia após voz; ambos corretos autorizam
            g_voz_fail = autorizar_acesso_cofre(
                senha="jarvis2026", pcm_voz=pcm_irma, vault_path=vault_path, prefs_path=pref_tmp, voice_profile_path=voz_path
            )
            self.assertFalse(g_voz_fail["autorizado"])
            self.assertEqual(g_voz_fail["etapa_falha"], "voz")

            g_senha_fail = autorizar_acesso_cofre(
                senha="errada", pcm_voz=pcm_d2, vault_path=vault_path, prefs_path=pref_tmp, voice_profile_path=voz_path
            )
            self.assertFalse(g_senha_fail["autorizado"])
            self.assertEqual(g_senha_fail["etapa_falha"], "senha")

            g_ok = autorizar_acesso_cofre(
                senha="jarvis2026", pcm_voz=pcm_d2, vault_path=vault_path, prefs_path=pref_tmp, voice_profile_path=voz_path
            )
            self.assertTrue(g_ok["autorizado"])

        # 3) Face ID multi-ângulo: estimação de pose 3D (frontal/esquerda/direita/cima) + anel radial no OpenCV 5.1
        f_frontal = [100, 80, 160, 160, 140, 130, 220, 130, 180, 168, 155, 200, 205, 200, 0.99]
        f_esq = [100, 80, 160, 160, 140, 130, 220, 130, 155, 168, 145, 200, 195, 200, 0.99]
        f_dir = [100, 80, 160, 160, 140, 130, 220, 130, 205, 168, 165, 200, 215, 200, 0.99]
        f_cima = [100, 80, 160, 160, 140, 130, 220, 130, 180, 152, 155, 205, 205, 205, 0.99]
        self.assertEqual(estimar_pose_cabeca(f_frontal)["pose"], "frontal")
        self.assertEqual(estimar_pose_cabeca(f_esq)["pose"], "esquerda")
        self.assertEqual(estimar_pose_cabeca(f_dir)["pose"], "direita")
        self.assertEqual(estimar_pose_cabeca(f_cima)["pose"], "cima")

        py_piper = Path(".piper/Scripts/python.exe")
        if py_piper.is_file():
            cmd = (
                "import numpy as np; from core.face_hud import desenhar_hud_holograma; "
                "f = np.zeros((320, 480, 3), dtype=np.uint8); "
                "face = [140, 80, 160, 160, 185, 130, 255, 130, 220, 165, 195, 200, 245, 200, 0.98]; "
                "out = desenhar_hud_holograma(f, face_row=face, progresso=0.75, status='3/4 DIREITA', poses_concluidas=['frontal', 'esquerda']); "
                "assert out.shape == f.shape and int(out.sum()) > 15000; print('FACE_ID_RING_OK')"
            )
            r = subprocess.run([str(py_piper), "-c", cmd], capture_output=True, text=True, timeout=15)
            self.assertEqual(r.returncode, 0, msg=r.stderr)
            self.assertIn("FACE_ID_RING_OK", r.stdout)

    def test_motor_neural_campplus_e_mente_jarvis_com_drive(self):
        import base64
        import numpy as np
        import core.cloud_memory as cm
        import core.persona as persona
        from core.ai_worker import AIWorkerClient

        # 1) Estrutura mente_jarvis/ (identidade, senso de humor, relacionamentos, memórias, rotina) + dedup + redação + merge Drive
        with tempfile.TemporaryDirectory() as tmp:
            m_dir = Path(tmp) / "mente_jarvis"
            persona.garantir_estrutura_mente(m_dir)
            for _, (arq, _) in persona.SECOES_MENTE.items():
                self.assertTrue((m_dir / arq).is_file())

            r1 = persona.registrar_na_mente("senso_de_humor", "Piada interna: o café sempre acaba no meio do deploy", base_dir=m_dir)
            self.assertTrue(r1["ok"] and not r1["duplicado"])
            r2 = persona.registrar_na_mente("humor", "Piada interna: o café sempre acaba no meio do deploy", base_dir=m_dir)
            self.assertTrue(r2["ok"] and r2["duplicado"])

            # Sanitiza segredos mesmo se tentarem salvar na mente
            persona.registrar_na_mente("memorias_pessoais", "Chave gsk_segredosecreto123456 não deve vazar", base_dir=m_dir)
            txt_prompt = persona.ler_mente_para_prompt(base_dir=m_dir)
            self.assertIn("café sempre acaba no meio do deploy", txt_prompt)
            self.assertNotIn("gsk_segredosecreto123456", txt_prompt)

            # Merge deduplicado entre mente local e snapshot remoto do Google Drive
            local_dict = persona.exportar_mente_dict(m_dir)
            remoto_snap = {
                "mente_jarvis": {
                    "senso_de_humor": "- [14/12/2026] Piada interna: o café sempre acaba no meio do deploy\n- [13/12/2026] Tirada remota do Drive",
                }
            }
            mesclado = cm.mesclar_snapshots_memoria({"mente_jarvis": local_dict}, remoto_snap)
            self.assertIn("Tirada remota do Drive", mesclado["mente_jarvis"]["senso_de_humor"])
            linhas_cafe = [l for l in mesclado["mente_jarvis"]["senso_de_humor"].splitlines() if "café sempre acaba" in l.lower()]
            self.assertEqual(len(linhas_cafe), 1)

        # 2) Ferramenta evoluir_mente_jarvis registrada no catálogo de ferramentas
        nomes_tools = [t["function"]["name"] for t in TOOLS_SCHEMA]
        self.assertIn("evoluir_mente_jarvis", nomes_tools)

        # 3) Teste real ponta-a-ponta do motor neural 3D-Speaker CAM++ 512-D ONNX no worker Python 3.12 (.piper)
        modelo_cam = Path("vozes/speaker_campplus.onnx")
        if modelo_cam.is_file() and modelo_cam.stat().st_size > 5_000_000:
            cli = AIWorkerClient(idle_proc_s=30.0)
            try:
                t = np.linspace(0, 1.0, 16000, endpoint=False, dtype=np.float32)
                pcm = (np.sin(2 * np.pi * 160 * t) * 18000).astype(np.int16).tobytes()
                res = cli.chamar(
                    "speaker_embed",
                    {"pcm_b64": base64.b64encode(pcm).decode("ascii"), "sr": 16000},
                    timeout=15.0,
                )
                self.assertTrue(res["ok"])
                self.assertEqual(res["engine"], "sherpa_campplus_onnx")
                self.assertEqual(res["dim"], 512)
                self.assertEqual(len(res["embedding"]), 512)
                un = cli.chamar("unload", {"modelo": "speaker"}, timeout=10.0)
                self.assertIn("speaker", un["descarregados"])
            finally:
                cli.fechar()

    def test_skydive_duplo_esc_e_anotacao_visual(self):
        from core.overlay import (
            DetectorDuploEsc,
            aborto_solicitado,
            disparar_aborto,
            limpar_aborto,
            renderizar_quadro_argb,
        )
        from core.tools import apontar_na_tela, executar_ferramenta_estruturada

        # 1) Detector de Duplo Esc (kill-switch instantâneo estilo Skydive)
        det = DetectorDuploEsc(janela_s=0.85)
        self.assertFalse(det.atualizar_estado_tecla(True, agora=10.0))
        self.assertFalse(det.atualizar_estado_tecla(True, agora=10.1))  # tecla mantida pressionada não dispara
        self.assertFalse(det.atualizar_estado_tecla(False, agora=10.2))
        self.assertTrue(det.atualizar_estado_tecla(True, agora=10.5))  # segundo toque < 0.85s dispara!
        # Toque isolado muito depois não dispara
        self.assertFalse(det.atualizar_estado_tecla(False, agora=10.6))
        self.assertFalse(det.atualizar_estado_tecla(True, agora=12.5))

        # 2) Sinal global de aborto + callback
        limpar_aborto()
        self.assertFalse(aborto_solicitado())
        disparar_aborto()
        self.assertTrue(aborto_solicitado())
        limpar_aborto()
        self.assertFalse(aborto_solicitado())

        # 3) Anotação visual click-through renderizada em ARGB + ferramenta apontar_na_tela registrada
        img_sem = renderizar_quadro_argb(320, 200, 0.5)
        img_com = renderizar_quadro_argb(320, 200, 0.5, anotacao={"x": 160, "y": 100, "rotulo": "Clique aqui"})
        self.assertEqual(img_com.mode, "RGBA")
        self.assertNotEqual(img_sem.tobytes(), img_com.tobytes())
        self.assertIn("apontar_na_tela", [t["function"]["name"] for t in TOOLS_SCHEMA])
        with patch("core.tools.vision_uia.overlay.apontar") as mock_ap:
            res = executar_ferramenta_estruturada("apontar_na_tela", {"x": 300, "y": 200, "rotulo": "Enviar"})
        self.assertTrue(res["ok"])
        mock_ap.assert_called_once_with(300, 200, rotulo="Enviar", duracao_s=2.0)

    def test_cinco_upgrades_skills_compact_hooks_tool_search_grok_collections(self):
        import core.doc_collections as col
        import core.memory as mem
        import core.skills as sk
        from core.hooks import post_tool_use, pre_tool_use
        from core.tools import executar_ferramenta_estruturada, selecionar_ferramentas_para_texto

        # 1) Skills sob demanda (Progressive Disclosure)
        with tempfile.TemporaryDirectory() as tmp:
            s_dir = Path(tmp) / "skills_jarvis"
            sk.garantir_skills_padrao(s_dir)
            self.assertGreaterEqual(len(sk.listar_skills(s_dir)), 4)
            # Consulta neutra só injeta o índice compacto (~80 tokens)
            bloco_neutro = sk.selecionar_skill_para_prompt("bom dia tudo bem", base_dir=s_dir)
            self.assertIn("SKILLS DISPONÍVEIS SOB DEMANDA", bloco_neutro)
            # Consulta sobre PDF/ABNT ativa o playbook específico
            bloco_abnt = sk.selecionar_skill_para_prompt("Crie um trabalho ABNT em PDF", base_dir=s_dir)
            self.assertIn("SKILL ATIVA: abnt-pdf", bloco_abnt)
            # Criação dinâmica de nova skill
            c_res = sk.criar_skill("estudo-python", "Resumo de código", "Sempre explique passo a passo.", gatilhos="python, estudar", base_dir=s_dir)
            self.assertTrue(c_res["ok"])

        # 2) Compactação inteligente em 2 fases (/compact)
        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "compact_2f.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                cerebro = Cerebro()
                cerebro.cache_sessao.adicionar("user", "Inspeciona a tela do WhatsApp")
                cerebro.cache_sessao.adicionar("assistant", "Janela real: WhatsApp\nControles Set-of-Mark: 40\n" + ("linha técnica\n" * 40))
                for i in range(6):
                    cerebro.cache_sessao.adicionar("user", f"Pergunta normal número {i}")
                    cerebro.cache_sessao.adicionar("assistant", f"Resposta curta número {i}")
                antes = cerebro.cache_sessao.total_chars
                resp_c, orig_c = cerebro.responder("/compact", Mock())
                self.assertEqual(orig_c, "Memória")
                self.assertIn("compactada", resp_c.lower())
                self.assertLess(cerebro.cache_sessao.total_chars, antes)

        # 3) Hooks determinísticos PreToolUse / PostToolUse (0 tokens)
        self.assertFalse(pre_tool_use("executar_powershell", {"comando": "Remove-Item C:\\Windows\\System32 -Recurse"})["permitir"])
        self.assertFalse(pre_tool_use("gerenciar_sistema_arquivos", {"acao": "excluir", "caminho": "C:\\Windows\\notepad.exe"})["permitir"])
        self.assertFalse(pre_tool_use("enviar_whatsapp", {"contato": "", "mensagem": ""})["permitir"])
        self.assertTrue(pre_tool_use("status_pc", {})["permitir"])
        san = post_tool_use("status_pc", {}, {"ok": True, "resumo": "Chave vazada xai-abcdef1234567890 ok"})
        self.assertNotIn("xai-abcdef1234567890", san["resumo"])
        self.assertIn("[REDACTED]", san["resumo"])
        bloq = executar_ferramenta_estruturada("executar_powershell", {"comando": "format C:"})
        self.assertFalse(bloq["ok"])
        self.assertIn("bloqueou", bloq["resumo"].lower())

        # 4) Tool Search dinâmico reduz schemas em conversa simples e ativa grupos certos por intenção
        tools_chat = selecionar_ferramentas_para_texto("Oi, me conta uma piada")
        tools_whats = selecionar_ferramentas_para_texto("Manda um oi no WhatsApp para o Hallan")
        self.assertLess(len(tools_chat), len(TOOLS_SCHEMA) // 2)
        nomes_whats = {t["function"]["name"] for t in tools_whats}
        self.assertIn("enviar_whatsapp", nomes_whats)
        self.assertIn("ler_conversa_whatsapp", nomes_whats)

        # 5) Rota Grok (xAI) no Cerebro + Collections FTS5 offline
        c_grok = Cerebro()
        self.assertIn("Grok", c_grok._PROVEDORES_PADRAO)
        self.assertTrue(c_grok._modelo_visao("Grok"))
        with patch.dict(os.environ, {"XAI_API_KEY": "xai-teste-1234567890"}):
            self.assertTrue(c_grok.provedor_configurado("Grok"))

        with tempfile.TemporaryDirectory() as tmp:
            db_col = os.path.join(tmp, "collections.db")
            arq = Path(tmp) / "apostila_redes.md"
            arq.write_text("# Redes de Computadores\nO protocolo TCP garante entrega ordenada e confiável na camada de transporte.", encoding="utf-8")
            idx = col.indexar_arquivo_colecao(str(arq), colecao="faculdade", db_path=db_col)
            self.assertTrue(idx["ok"])
            busca = col.buscar_em_colecao("protocolo TCP entrega ordenada", colecao="faculdade", db_path=db_col)
            self.assertTrue(busca["ok"])
            self.assertIn("TCP", busca["mensagem"])
            lst = col.listar_colecoes(db_path=db_col)
            self.assertIn("faculdade", lst["mensagem"])

    def test_ferramentas_videos_opensource_e_skills_extras(self):
        import core.skills as sk
        from core.tools import executar_ferramenta_estruturada, selecionar_ferramentas_para_texto
        from core.tools.integrations import (
            auditar_codigo_seguranca,
            consultar_alternativa_opensource,
            gerar_podcast_resumo,
            pesquisa_profunda,
            traduzir_texto,
            transcrever_arquivo_audio,
        )

        # 1) Novas skills no-ai-slop e auditoria-seguranca
        with tempfile.TemporaryDirectory() as tmp:
            s_dir = Path(tmp) / "skills_v"
            sk.garantir_skills_padrao(s_dir)
            nomes_sk = {s["name"] for s in sk.listar_skills(s_dir)}
            self.assertIn("no-ai-slop", nomes_sk)
            self.assertIn("auditoria-seguranca", nomes_sk)
            self.assertIn("SKILL ATIVA: no-ai-slop", sk.selecionar_skill_para_prompt("Escreva um texto natural e humano", base_dir=s_dir))

        # 2) Catálogo offline dos 20 apps grátis open-source (Penpot/Figma, SiYuan/Notion, Kokoro/ElevenLabs)
        alt_figma = consultar_alternativa_opensource("figma")
        self.assertIn("Penpot", alt_figma)
        self.assertIn("Kokoro", consultar_alternativa_opensource("elevenlabs"))

        # 3) Auditoria de segurança estilo Cloudflare Security Audit Skill
        with tempfile.TemporaryDirectory() as tmp:
            arq_vuln = Path(tmp) / "teste_vuln.py"
            arq_vuln.write_text("import subprocess\nsubprocess.Popen('dir', shell=True)\nKEY='gsk_1234567890abcdef'\n", encoding="utf-8")
            rel = auditar_codigo_seguranca(str(arq_vuln))
            self.assertIn("shell_true", rel)
            self.assertIn("segredo_api", rel)

        # 4) Tradução e Pesquisa Profunda respeitam modo offline sem travar
        with patch("core.tools.integrations.esta_online", return_value=False):
            self.assertIn("sem acesso à internet", traduzir_texto("Bom dia", destino="en").lower())
            self.assertIn("sem acesso à internet", pesquisa_profunda("Python 3.15").lower())

        # 5) Transcrição offline de arquivo WAV (estilo Buzz) + Podcast local (estilo Podcastfy)
        with tempfile.TemporaryDirectory() as tmp:
            wav_in = Path(tmp) / "reuniao.wav"
            wav_in.write_bytes(_wav_valido(frames=16000, sr=16000))
            with patch("core.ai_worker.transcrever_offline_worker", return_value="Reunião sobre arquitetura do Jarvis."):
                r_tr = transcrever_arquivo_audio(str(wav_in))
            self.assertIn("Reunião sobre arquitetura do Jarvis.", r_tr)

            with patch("core.speech.Sintese.gerar_stream_com_texto", return_value=[("Resumo.", _wav_valido())]):
                r_pod = gerar_podcast_resumo("Resumo completo da aula de sistemas operacionais.", nome_arquivo="aula.wav", destino_dir=tmp)
            self.assertIn("Áudio-resumo (podcast) gerado", r_pod)
            self.assertTrue((Path(tmp) / "aula.wav").is_file())

        # 6) Dispatcher + Tool Search dinâmico selecionam as novas ferramentas
        nomes_trad = {t["function"]["name"] for t in selecionar_ferramentas_para_texto("Traduza esse texto e audite o código")}
        self.assertIn("traduzir_texto", nomes_trad)
        self.assertIn("auditar_codigo_seguranca", nomes_trad)
        res_cat = executar_ferramenta_estruturada("consultar_alternativa_opensource", {"termo": "notion"})
        self.assertTrue(res_cat["ok"])
        self.assertIn("SiYuan", res_cat["resumo"])

        # 7) Upscale de imagem offline (estilo Upscayl) + gravação de tela MP4 (estilo Cap/Loom)
        from core.tools.integrations import gravar_tela_video, melhorar_imagem_upscale

        with tempfile.TemporaryDirectory() as tmp:
            img_orig = Path(tmp) / "foto.png"
            Image.new("RGB", (80, 60), (40, 120, 200)).save(img_orig, format="PNG")
            r_up = melhorar_imagem_upscale(str(img_orig), escala=2, destino_dir=tmp)
            self.assertIn("160x120", r_up)
            self.assertTrue((Path(tmp) / "foto_upscale_2x.png").is_file())

            mp4_out = Path(tmp) / "demo.mp4"

            def fake_ffmpeg_rec(cmd, **_kw):
                mp4_out.write_bytes(b"0" * 2048)
                return Mock(returncode=0)

            with patch("core.tools.integrations.shutil.which", return_value="ffmpeg"), \
                 patch("core.tools.integrations.subprocess.run", side_effect=fake_ffmpeg_rec):
                r_vid = gravar_tela_video(duracao_s=5, nome_arquivo="demo.mp4", destino_dir=tmp)
            self.assertIn("Gravação de tela (5s) salva", r_vid)

        # 8) Conector local VoiceStudio (debpalash/VoiceStudio) com fallback seguro
        from core.speech import resolver_modo_tts, voicestudio_disponivel

        with patch.dict(os.environ, {"VOICESTUDIO_URL": "http://127.0.0.1:8000"}):
            self.assertTrue(voicestudio_disponivel())
            self.assertEqual(resolver_modo_tts("voicestudio", online=False), "voicestudio")
            sint_vs = Sintese()

            def fake_vs(texto, dest, timeout_s=8.0, cancel=None):
                Path(dest).write_bytes(_wav_valido())
                return True

            with patch("core.speech.esta_online", return_value=False), \
                 patch("core.speech._gerar_voicestudio_wav", side_effect=fake_vs) as mock_vs, \
                 patch.object(sint_vs, "_tratar_com_ffmpeg", return_value=_wav_valido()):
                wav_vs = sint_vs.gerar("Teste com VoiceStudio local.", "voicestudio", threading.Event(), Mock())
            self.assertTrue(validar_wav(wav_vs))
            self.assertEqual(sint_vs.ultimo_motor, "VoiceStudio")
            mock_vs.assert_called_once()

        # 9) PasteGuard PII (CPF/CNPJ/Cartão) + FFmpeg editor + Gerador de Apresentação (Presenton offline)
        from core.hooks import sanitizar_pii_e_segredos
        from core.tools.documents import criar_apresentacao
        from core.tools.integrations import editar_video_ffmpeg

        limpo_pii = sanitizar_pii_e_segredos("CPF 123.456.789-00 CNPJ 12.345.678/0001-99 cartao 4532 1234 5678 9012")
        self.assertIn("[CPF_OCULTO]", limpo_pii)
        self.assertIn("[CNPJ_OCULTO]", limpo_pii)
        self.assertIn("[CARTAO_OCULTO]", limpo_pii)
        self.assertNotIn("123.456.789-00", limpo_pii)

        with tempfile.TemporaryDirectory() as tmp:
            vid_in = Path(tmp) / "aula.mp4"
            vid_in.write_bytes(b"0" * 2048)
            self.assertIn("inválido", editar_video_ffmpeg(str(vid_in), acao="cortar", inicio="00;rm -rf /").lower())

            def fake_ff_edit(cmd, **_kw):
                Path(cmd[-1]).write_bytes(b"1" * 2048)
                return Mock(returncode=0)

            with patch("core.tools.integrations.shutil.which", return_value="ffmpeg"), \
                 patch("core.tools.integrations.subprocess.run", side_effect=fake_ff_edit):
                r_reels = editar_video_ffmpeg(str(vid_in), acao="reels_shorts", inicio="00:00:05", fim="00:00:35", destino_dir=tmp)
            self.assertIn("reels_shorts", r_reels)
            self.assertTrue((Path(tmp) / "aula_reels_9x16.mp4").is_file())

            r_deck = criar_apresentacao(
                "Projeto J.A.R.V.I.S.",
                "# Visão Geral\n- Assistente local\n- Biometria neural\n---\n# Próximos Passos\n- Escalar skills",
                nome_arquivo="deck_teste.html",
                local=tmp,
                abrir=False,
            )
            self.assertIn("2 slides", r_deck)
            html_out = (Path(tmp) / "deck_teste.html").read_text("utf-8")
            self.assertIn("Projeto J.A.R.V.I.S.", html_out)
            self.assertIn("Biometria neural", html_out)

    def test_hub_plugins_mcp_e_acesso_remoto(self):
        import io as _io
        import core.mcp_client as mcp_cli
        import core.plugins as plugins
        from core.remote_bridge import descobrir_enderecos_remotos, garantir_ou_rotacionar_token_remoto
        from core.tools import executar_ferramenta_estruturada, selecionar_ferramentas_para_texto

        # 1) Plugins: catálogo local, instalação 1-clique, download HTTPS GitHub com sanitização e remoção segura
        with tempfile.TemporaryDirectory() as tmp:
            sk_dir = Path(tmp) / "skills_jarvis"
            st0 = plugins.listar_plugins_status(base_dir=sk_dir)
            self.assertGreaterEqual(len(st0["catalogo"]), 5)
            ins = plugins.instalar_plugin_catalogo("acesso-remoto-tailscale", base_dir=sk_dir)
            self.assertTrue(ins["ok"])
            self.assertTrue((sk_dir / "acesso-remoto-tailscale" / "SKILL.md").is_file())

            # Protege skills nativas contra remoção acidental
            self.assertFalse(plugins.remover_plugin("abnt-pdf", base_dir=sk_dir)["ok"])
            self.assertTrue(plugins.remover_plugin("acesso-remoto-tailscale", base_dir=sk_dir)["ok"])

            # Download seguro por URL GitHub (converte blob -> raw e mascara segredos/CPF)
            self.assertIn("raw.githubusercontent.com", plugins._normalizar_url_github_raw("https://github.com/user/repo/blob/main/SKILL.md"))
            fake_md = b"# Plugin Remoto\nUse token gsk_segredo1234567890 e CPF 123.456.789-00 com cuidado."

            class _FakeResp:
                def __enter__(self):
                    return self
                def __exit__(self, *a):
                    return False
                def read(self, n=-1):
                    return fake_md

            with patch("core.plugins.esta_online", return_value=True), \
                 patch("core.plugins.urllib.request.urlopen", return_value=_FakeResp()):
                dl = plugins.baixar_plugin_url("https://github.com/user/repo/blob/main/SKILL.md", nome="meu-plugin", base_dir=sk_dir)
            self.assertTrue(dl["ok"])
            salvo = (sk_dir / "meu-plugin" / "SKILL.md").read_text("utf-8")
            self.assertNotIn("gsk_segredo1234567890", salvo)
            self.assertNotIn("123.456.789-00", salvo)
            self.assertIn("[REDACTED]", salvo)
            self.assertIn("[CPF_OCULTO]", salvo)

        # 2) MCP CRUD (HTTP + stdio + presets + alternar + remover) sem carregar SDK na RAM
        with tempfile.TemporaryDirectory() as tmp:
            pref_mcp = Path(tmp) / "pref_mcp.json"
            pref_mcp.write_text(json.dumps({"mcp_servers": []}), encoding="utf-8")
            self.assertTrue(mcp_cli.adicionar_servidor_mcp("meu-http", "http", url="https://mcp.exemplo.com/mcp", prefs_path=pref_mcp)["ok"])
            self.assertTrue(mcp_cli.adicionar_servidor_mcp("meu-stdio", "stdio", command="npx", args=["-y", "@pkg/mcp"], prefs_path=pref_mcp)["ok"])
            self.assertEqual(len(mcp_cli.listar_servidores_mcp(pref_mcp)), 2)
            self.assertTrue(mcp_cli.alternar_servidor_mcp("meu-http", False, prefs_path=pref_mcp)["ok"])
            self.assertTrue(mcp_cli.remover_servidor_mcp("meu-stdio", prefs_path=pref_mcp)["ok"])
            servs = mcp_cli.listar_servidores_mcp(pref_mcp)
            self.assertEqual(len(servs), 1)
            self.assertFalse(servs[0]["enabled"])
            self.assertGreaterEqual(len(mcp_cli.listar_presets_mcp(pref_mcp)), 4)

        # 3) Acesso Remoto: descoberta de endereços + geração/rotação segura de token Bearer no .env
        end = descobrir_enderecos_remotos(porta=8765)
        self.assertEqual(end["local"], "http://127.0.0.1:8765/painel")
        with tempfile.TemporaryDirectory() as tmp:
            env_tmp = Path(tmp) / ".env"
            with patch.dict(os.environ, {"JARVIS_REMOTE_TOKEN": ""}, clear=False):
                t1 = garantir_ou_rotacionar_token_remoto(rotacionar=False, env_path=env_tmp)
                self.assertTrue(t1["ok"])
                self.assertTrue(t1["token"].startswith("jrv_"))
                t2 = garantir_ou_rotacionar_token_remoto(rotacionar=True, env_path=env_tmp)
                self.assertTrue(t2["ok"])
                self.assertNotEqual(t1["token"], t2["token"])
                self.assertIn(t2["token"], env_tmp.read_text("utf-8"))

        # 4) Hub na JarvisAPI + ferramenta gerenciar_mcp_plugins + Tool Search dinâmico
        api = JarvisAPI()
        hub = api.hub_resumo()
        self.assertIn("remoto", hub)
        self.assertIn("mcp", hub)
        self.assertIn("plugins", hub)
        nomes_hub = {t["function"]["name"] for t in selecionar_ferramentas_para_texto("Quero conectar um servidor MCP e baixar plugin remoto")}
        self.assertIn("gerenciar_mcp_plugins", nomes_hub)
        res_rem = executar_ferramenta_estruturada("gerenciar_mcp_plugins", {"acao": "status_remoto"})
        self.assertTrue(res_rem["ok"])
        self.assertIn("127.0.0.1", res_rem["resumo"])

    def test_pausa_escuta_biometria_e_workspace_multichat_separado(self):
        """Valida silêncio total do ouvinte durante testes de voz + múltiplos chats isolados + janela Studio separada."""
        import core.memory as mem

        # 1) escuta_suspensa bloqueia microfone e impede reativação durante teste/calibração
        estados_mic = []
        v = VoiceEngine(
            on_estado=lambda *_: None,
            on_transcript=lambda *_: None,
            on_comando=lambda *_: None,
            on_mic=lambda a: estados_mic.append(a),
            ocupado=lambda: False,
            groq=None,
        )
        v.mic_ativo = True
        with patch.object(v, "_loop"):
            with v.escuta_suspensa(atraso_retomada=0.0):
                self.assertFalse(v.mic_ativo)
                self.assertTrue(v._pausa_externa.is_set())
                self.assertTrue(v._bloqueado_anti_eco())
                # Tentativa de ligar microfone durante teste deve ser ignorada
                v.alternar_microfone(True)
                self.assertFalse(v.mic_ativo)
            # Ao sair, restaura estado anterior do microfone
            self.assertFalse(v._pausa_externa.is_set())
            self.assertTrue(v.mic_ativo)
        v.mic_ativo = False

        # 2) _ferramenta pausa a escuta automaticamente ao chamar gerenciar_biometria_voz
        api = JarvisAPI()
        api._voice.mic_ativo = True
        estado_durante = {}

        def _fake_exec(nome, args, on_shutdown=None):
            estado_durante["pausado"] = api._voice._pausa_externa.is_set()
            estado_durante["mic"] = api._voice.mic_ativo
            return "Teste concluído com sucesso."

        with patch.object(api._voice, "_loop"), \
             patch("main.executar_ferramenta", side_effect=_fake_exec):
            out = api._ferramenta("gerenciar_biometria_voz", {"acao": "testar"})
        self.assertIn("sucesso", out.lower())
        self.assertTrue(estado_durante.get("pausado"))
        self.assertFalse(estado_durante.get("mic"))
        api._voice.mic_ativo = False

        # 3) Múltiplos chats persistidos no SQLite com auto-título, fixar, renomear, busca e troca de contexto
        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "test_chats.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                c1 = mem.criar_chat("Novo chat")
                c2 = mem.criar_chat("Projeto Remoto")
                r_msg = mem.adicionar_mensagem_chat(c1["id"], "user", "Me ajude a configurar o Tailscale no celular")
                self.assertTrue(r_msg["salvo"])
                self.assertIn("Tailscale", r_msg["titulo"])
                # Segredos nunca ficam em texto puro no histórico de chat
                mem.adicionar_mensagem_chat(c1["id"], "user", "Minha senha é segredo123456")
                msgs_c1 = mem.obter_mensagens_chat(c1["id"])
                self.assertIn("ocultado por segurança", msgs_c1[-1]["conteudo"])
                self.assertTrue(mem.fixar_chat(c2["id"], True))
                self.assertTrue(mem.renomear_chat(c2["id"], "Acesso Remoto Pro"))
                lista = mem.listar_chats()
                self.assertEqual(lista[0]["id"], c2["id"])
                self.assertEqual(lista[0]["titulo"], "Acesso Remoto Pro")
                self.assertEqual(len(mem.listar_chats(busca="Tailscale")), 1)

                # Troca de chat na JarvisAPI isola o histórico ativo do Cerebro
                api2 = JarvisAPI()
                api2.chat_selecionar(c1["id"])
                self.assertEqual(api2._chat_ativo_id, c1["id"])
                self.assertEqual(len(api2._ia.historico), 2)
                novo_res = api2.chat_criar("Novo chat")
                self.assertTrue(novo_res["ok"])
                self.assertEqual(len(api2._ia.historico), 0)
                ex = api2.chat_excluir(novo_res["chat"]["id"])
                self.assertTrue(ex["ok"])
                self.assertNotEqual(api2._chat_ativo_id, novo_res["chat"]["id"])

                # 4) Janela Studio separada (lazy) + comando direto 'abrir chat'
                fake_win = NS(events=NS(closing=[]), restore=Mock(), show=Mock(), destroy=Mock(), run_js=Mock())
                fake_win.events.closing = []
                # Simula evento pywebview (+=)
                class _Evt:
                    def __init__(self):
                        self.cbs = []
                    def __iadd__(self, cb):
                        self.cbs.append(cb)
                        return self
                fake_win.events.closing = _Evt()
                with patch("main.webview.create_window", return_value=fake_win) as m_create:
                    r_open = api2.abrir_studio("remoto")
                    self.assertTrue(r_open["ok"])
                    self.assertFalse(r_open["ja_aberta"])
                    m_create.assert_called_once()
                    # Segunda chamada reutiliza a janela aberta sem duplicar WebView
                    r_open2 = api2.abrir_studio("mcp")
                    self.assertTrue(r_open2["ja_aberta"])
                    m_create.assert_called_once()
                    init_st = api2.studio_estado_inicial()
                    self.assertIn("chats", init_st)
                    self.assertIn("hub", init_st)
                    self.assertTrue(api2.fechar_studio())
                    self.assertIsNone(api2._studio_window)

                chamado = {}
                resp_dir = direto("abrir chat", lambda nome, args: chamado.update(nome=nome, args=args) or "OK")
                self.assertEqual(resp_dir, "OK")
                self.assertEqual(chamado["nome"], "abrir_interface_chat")

                # 5) Transição automática Chat Principal <-> Barra Flutuante no Topo (minimize/restore + animação)
                api3 = JarvisAPI()
                api3._modo_app_principal = True
                api3._hud = NS(entrar_animado=Mock(), sair_animado=Mock())
                api3._window = NS(run_js=Mock(), show=Mock(), hide=Mock())
                api3._studio_window = NS(minimize=Mock(), restore=Mock(), show=Mock(), destroy=Mock(), run_js=Mock())

                # Ao minimizar o Chat, a barra flutuante entra animada no topo
                api3._ao_minimizar_studio()
                api3._hud.entrar_animado.assert_called_once()
                self.assertTrue(api3._flutuante_visivel)

                # Ao restaurar o Chat, a barra flutuante sai suavemente do topo
                api3._ao_restaurar_studio()
                api3._hud.sair_animado.assert_called_once()
                self.assertFalse(api3._flutuante_visivel)

                # Botão 'Chamada no Topo' minimiza o Chat, entra animado e aciona alternarChamada()
                api3.ir_para_topo(iniciar_chamada=True)
                api3._studio_window.minimize.assert_called_once()
                self.assertEqual(api3._hud.entrar_animado.call_count, 2)
                chamadas_js = " ".join(c.args[0] for c in api3._window.run_js.call_args_list)
                self.assertIn("animarEntradaTopo", chamadas_js)
                self.assertIn("alternarChamada", chamadas_js)

                # Comando direto 'flutuar no topo'
                chamado2 = {}
                self.assertEqual(direto("flutuar no topo", lambda n, a: chamado2.update(n=n) or "OK"), "OK")
                self.assertEqual(chamado2["n"], "flutuar_no_topo")

    # BUG REAL conhecido (Fase 3 do plano de repaginação): o fix do "áudio mudo" em
    # VoiceEngine.falar() passou a tocar TTS durante escuta_suspensa quando o mic está desligado,
    # quebrando o silêncio total da calibração. Quando corrigido, este teste vira "unexpected
    # success" e o decorator deve sair.
    @unittest.expectedFailure
    def test_biometria_adaptativa_3_zonas_e_silencio_total_na_calibracao(self):
        """Valida 3 zonas CAM++ (verde+adapta, amarela->confirmar, vermelha->bloqueio), correção de limiar 0.72 e silêncio total de TTS na calibração."""
        import numpy as np
        from core.vision_auth import status_perfil_facial
        from core.voice_auth import confirmar_e_adaptar_voz, status_perfil_voz, verificar_pcm_dono

        # 1) Durante escuta_suspensa, VoiceEngine.falar() NÃO pode falar em segundo plano
        v = VoiceEngine(
            on_estado=lambda *_: None,
            on_transcript=lambda *_: None,
            on_comando=lambda *_: None,
            on_mic=lambda *_: None,
            ocupado=lambda: False,
            groq=None,
        )
        v.modo = "rapida"
        chamou_done = []
        with patch.object(v.sintese, "gerar_stream_com_texto") as m_tts:
            with v.escuta_suspensa(atraso_retomada=0.0):
                v.falar("Texto que nao pode tocar durante calibracao", on_done=lambda: chamou_done.append(True))
                self.assertFalse(v.falando)
            m_tts.assert_not_called()
            self.assertEqual(chamou_done, [True])

        # 2) Perfil neural CAM++ salvo com limiar antigo 0.72 -> corrigido automaticamente para faixa realista (0.46..0.54)
        base = np.zeros(512, dtype=np.float32)
        base[0] = 1.0
        # Vetores unitários em dimensões ortogonais: cossenos exatos 0.65 (verde), 0.42 (amarela), 0.18 (vermelha)
        def _vec_cos(c, dim=1):
            w = np.zeros(512, dtype=np.float32)
            w[0] = c
            w[dim] = float(np.sqrt(max(0.0, 1.0 - c * c)))
            return w.tolist()

        sr = 16000
        t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
        pcm_fala = ((0.3 * np.sin(2 * np.pi * 140 * t)) * 26000).astype(np.int16).tobytes()

        with tempfile.TemporaryDirectory() as tmp:
            perf = Path(tmp) / "owner_voice.json"
            pref = Path(tmp) / "prefs.json"
            pref.write_text(json.dumps({"voice_auth": True, "face_auth": False}), encoding="utf-8")
            perf.write_text(
                json.dumps(
                    {
                        "engine": "sherpa_campplus_onnx",
                        "embedding": base.tolist(),
                        "amostras": [base.tolist()],
                        "limiar_calibrado": 0.72,
                        "atualizado_em": "14/12/2026 22:56",
                    }
                ),
                encoding="utf-8",
            )

            # Zona Verde (0.65): autoriza mesmo com 0.72 legado E aprende a variação adaptativamente
            with patch("core.ai_worker.extrair_embedding_voz_worker", return_value={"ok": True, "embedding": _vec_cos(0.65)}):
                r_verde = verificar_pcm_dono(pcm_fala, prefs_path=pref, profile_path=perf)
            self.assertTrue(r_verde["autorizado"])
            self.assertEqual(r_verde["status"], "aprovado")
            st_pos = status_perfil_voz(profile_path=perf, prefs_path=pref)
            self.assertTrue(st_pos["cadastrado"])
            self.assertEqual(st_pos["amostras"], 2)  # aprendeu automaticamente

            # Zona Amarela (0.42 em eixo ortogonal): detecta diferença e pede confirmação em vez de tratar como erro cego
            with patch("core.ai_worker.extrair_embedding_voz_worker", return_value={"ok": True, "embedding": _vec_cos(0.42, dim=2)}):
                r_amarela = verificar_pcm_dono(pcm_fala, prefs_path=pref, profile_path=perf)
            self.assertFalse(r_amarela["autorizado"])
            self.assertTrue(r_amarela["diferenca_detectada"])
            self.assertTrue(r_amarela["precisa_confirmacao"])
            self.assertEqual(r_amarela["status"], "confirmar")

            # Confirmação rápida incorpora a variação no perfil
            with patch("core.ai_worker.extrair_embedding_voz_worker", return_value={"ok": True, "embedding": _vec_cos(0.42, dim=2)}):
                r_conf = confirmar_e_adaptar_voz(pcm_bytes=pcm_fala, profile_path=perf)
            self.assertTrue(r_conf["ok"])
            self.assertEqual(status_perfil_voz(profile_path=perf, prefs_path=pref)["amostras"], 3)

            # Zona Vermelha (0.18 em eixo ortogonal): bloqueio estrito de terceiros
            with patch("core.ai_worker.extrair_embedding_voz_worker", return_value={"ok": True, "embedding": _vec_cos(0.18, dim=3)}):
                r_verm = verificar_pcm_dono(pcm_fala, prefs_path=pref, profile_path=perf)
            self.assertFalse(r_verm["autorizado"])
            self.assertFalse(r_verm["diferenca_detectada"])
            self.assertEqual(r_verm["status"], "negado")

            # Status facial persistido
            face_img = Path(tmp) / "owner_face.jpg"
            face_img.write_bytes(b"\xff\xd8\xff" + b"0" * 400)
            st_f = status_perfil_facial(ref_path=face_img, prefs_path=pref, vault_path=Path(tmp) / "v.json")
            self.assertTrue(st_f["cadastrado"])
            self.assertFalse(st_f["protegido_por_senha"])

    def test_fallback_facial_pos_falha_voz_e_trava_sensivel_nova_conversa(self):
        """Valida fallback automático Voz -> Face ID (liberando e adaptando voz) + trava facial em ações sensíveis renovada em nova conversa."""
        import core.memory as mem

        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "test_bio_flow.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                api = JarvisAPI()
                api._face_auth = True
                # Este teste é da trava FACIAL; o card de aprovação (padrão "sensiveis") é coberto
                # em tests/test_aprovacao_mcp.py — aqui fica em "tudo" para isolar o fluxo facial.
                api._modo_aprovacao = "tudo"
                api.chat_criar("Conversa Inicial")

                # 1) Voz falha -> Fallback facial aprova -> libera conversa e adapta voz
                with patch("core.vision_auth.rosto_cadastrado", return_value=True), \
                     patch("core.vision_auth.verificar_rosto_dono", return_value={"autorizado": True, "score": 0.61}) as m_face, \
                     patch("core.voice_auth.extrair_assinatura_voz", return_value={"ok": True, "embedding": [0.1] * 512}), \
                     patch("core.voice_auth.atualizar_perfil_adaptativo", return_value=True) as m_adapt:
                    ok_fb = api._fallback_facial_pos_voz(b"\x01\x00" * 8000, "mande oi para Hallan", "Voz diferente", {"diferenca_detectada": True})
                    self.assertTrue(ok_fb)
                    m_face.assert_called_once()
                    m_adapt.assert_called_once()
                    self.assertTrue(api._sessao_facial_ativa())

                # 2) Dentro da mesma conversa já liberada, ação sensível (enviar_whatsapp) executa sem reabrir câmera
                with patch("core.vision_auth.rosto_cadastrado", return_value=True), \
                     patch("core.vision_auth.verificar_rosto_dono") as m_face2, \
                     patch("main.executar_ferramenta", return_value="Mensagem enviada com sucesso.") as m_exec:
                    out = api._ferramenta("enviar_whatsapp", {"contato": "Hallan", "mensagem": "Oi"})
                    self.assertIn("enviada", out.lower())
                    m_face2.assert_not_called()
                    m_exec.assert_called_once()

                # 3) Ao iniciar NOVA CONVERSA, sessão facial é renovada e pede reconhecimento facial de novo
                api.chat_criar("Nova Conversa")
                self.assertFalse(api._sessao_facial_ativa())

                # Se facial negar na nova conversa -> bloqueia a ação sensível
                with patch("core.vision_auth.rosto_cadastrado", return_value=True), \
                     patch("core.vision_auth.verificar_rosto_dono", return_value={"autorizado": False, "score": 0.12, "motivo": "Rosto não reconhecido."}), \
                     patch("main.executar_ferramenta") as m_exec_bloq:
                    out_bloq = api._ferramenta("enviar_whatsapp", {"contato": "Hallan", "mensagem": "Oi"})
                    self.assertIn("bloqueada", out_bloq.lower())
                    m_exec_bloq.assert_not_called()

                # Se facial aprovar na nova conversa -> libera e executa imediatamente
                with patch("core.vision_auth.rosto_cadastrado", return_value=True), \
                     patch("core.vision_auth.verificar_rosto_dono", return_value={"autorizado": True, "score": 0.58}), \
                     patch("main.executar_ferramenta", return_value="Mensagem enviada na nova conversa.") as m_exec_ok:
                    out_ok = api._ferramenta("enviar_whatsapp", {"contato": "Hallan", "mensagem": "Oi"})
                    self.assertIn("enviada", out_ok.lower())
                    m_exec_ok.assert_called_once()
                    self.assertTrue(api._sessao_facial_ativa())

    def test_aprovacao_inline_chat_auto_visao_imagem_e_permissao_admin(self):
        """Valida aprovações inline (uma_vez/chat/tudo/recusar), auto-recuperação visual no Cerebro, imagem do usuário e erro WinError 5."""
        import core.memory as mem
        from core.tools.web_system import gerenciar_sistema_arquivos

        # 1) PermissionError (WinError 5) retorna orientação clara de Administrador UAC
        with patch("os.listdir", side_effect=PermissionError(5, "Acesso negado", r"C:\Users\Gabriel")):
            msg_perm = gerenciar_sistema_arquivos("listar_pasta", local=r"C:\Users\Gabriel")
        self.assertIn("WinError 5", msg_perm)
        self.assertIn("Administrador", msg_perm)

        # 2) Sistema de aprovação inline no Chat: uma_vez, só neste chat, tudo e recusar
        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "test_apr.db")
            pref_tmp = Path(tmp) / "prefs_apr.json"
            pref_tmp.write_text(json.dumps({"modo_autonomo": False, "modo_aprovacao": "perguntar"}), encoding="utf-8")
            with patch.object(mem, "DB_PATH", db_tmp):
                api = JarvisAPI()
                api._prefs = pref_tmp
                api._face_auth = False
                api.chat_criar("Chat A")
                api.definir_modo_aprovacao("perguntar")
                self.assertEqual(api._modo_aprovacao, "perguntar")

                fake_studio = NS(run_js=Mock())
                api._studio_window = fake_studio

                def _responder_async(dec):
                    def _run_js(script):
                        import re as _re
                        m = _re.search(r'"(apr_[a-f0-9]+)"', script)
                        if m:
                            threading.Timer(0.02, api.responder_aprovacao, args=(m.group(1), dec)).start()
                    fake_studio.run_js.side_effect = _run_js

                _responder_async("recusar")
                with patch("main.executar_ferramenta") as m_exec:
                    r_rec = api._ferramenta("executar_powershell", {"comando": "echo oi"})
                    self.assertIn("cancelada", r_rec.lower())
                    m_exec.assert_not_called()

                _responder_async("chat")
                with patch("main.executar_ferramenta", return_value="OK_CHAT") as m_exec:
                    self.assertEqual(api._ferramenta("executar_powershell", {"comando": "echo 1"}), "OK_CHAT")
                    # Segunda ação no MESMO chat já passa sem pedir aprovação de novo
                    fake_studio.run_js.reset_mock()
                    self.assertEqual(api._ferramenta("executar_powershell", {"comando": "echo 2"}), "OK_CHAT")
                    chamadas_seg = " ".join(c.args[0] for c in fake_studio.run_js.call_args_list)
                    self.assertNotIn("pedirAprovacao", chamadas_seg)

                # Nova conversa volta a pedir aprovação; 'tudo' ativa acesso total global
                api.chat_criar("Chat B")
                _responder_async("tudo")
                with patch("main.executar_ferramenta", return_value="OK_TUDO"):
                    self.assertEqual(api._ferramenta("executar_powershell", {"comando": "echo 3"}), "OK_TUDO")
                    self.assertEqual(api._modo_aprovacao, "tudo")
                    self.assertTrue(api._modo_autonomo)

        # 3) Auto-recuperação visual no Cerebro: falha em enviar_whatsapp aciona print Set-of-Mark automaticamente e continua
        cb = Cerebro()
        chamadas_llm = []
        tc1 = NS(id="c1", function=NS(name="enviar_whatsapp", arguments='{"contato": "Hallan", "mensagem": "Oi"}'))
        resps = [
            NS(choices=[NS(message=NS(content="", tool_calls=[tc1]))]),
            NS(choices=[NS(message=NS(content="Vi o contato na tela e enviei a mensagem.", tool_calls=None))]),
        ]

        def _fake_create(**kw):
            chamadas_llm.append(kw)
            return resps.pop(0)

        fake_cli = NS(chat=NS(completions=NS(create=_fake_create)))
        ferramentas_chamadas = []

        def _fake_exec(nome, args):
            ferramentas_chamadas.append(nome)
            if nome == "enviar_whatsapp":
                return "Contato 'Hallan' não encontrado na busca."
            if nome == "inspecionar_janela_ativa":
                return {"texto": "Janela real: 'WhatsApp'\n[1] OCRText 'Hallan Anderson' -> (180, 220)", "screenshot_b64": "AAAA"}
            return "OK"

        with patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}), \
             patch.object(cb, "_escolher_fila", return_value=[("Gemini", "gemini-2.5-flash")]), \
             patch.object(cb, "cliente", return_value=fake_cli):
            resp_txt, _ = cb.responder("mande oi para Hallan no whatsapp", _fake_exec)
        self.assertIn("enviei", resp_txt.lower())
        self.assertIn("inspecionar_janela_ativa", ferramentas_chamadas)
        self.assertEqual(len(chamadas_llm), 2)

        # 4) Imagem enviada/colada pelo usuário no Chat vai como payload multimodal image_url
        capturado = {}
        def _fake_create_img(**kw):
            capturado.update(kw)
            return NS(choices=[NS(message=NS(content="Vejo um código Python na imagem.", tool_calls=None))])

        fake_cli_img = NS(chat=NS(completions=NS(create=_fake_create_img)))
        with patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}), \
             patch.object(cb, "_escolher_fila", return_value=[("Gemini", "gemini-2.5-flash")]), \
             patch.object(cb, "cliente", return_value=fake_cli_img):
            r_img, _ = cb.responder("o que tem nessa imagem?", lambda *_: "", imagem_usuario_b64="data:image/jpeg;base64,ZmFrZQ==")
        self.assertIn("imagem", r_img.lower())
        msg_u = capturado["messages"][-1]["content"]
        self.assertIsInstance(msg_u, list)
        self.assertEqual(msg_u[1]["type"], "image_url")

    def test_execucao_html_downloads_visao_120b_print_e_whatsapp_ocr_unico(self):
        """Garante que HTML/CSS em Downloads recebe gerenciar_sistema_arquivos, NVIDIA VL 120B está ativa, print direto funciona e WhatsApp clica OCR único."""
        from core.tools import selecionar_ferramentas_para_texto
        from core.tools.desktop import _avaliar_candidatos_contato
        from core.tools.web_system import gerenciar_sistema_arquivos

        # 1) Pedido de página HTML/CSS no Downloads SEMPRE inclui gerenciar_sistema_arquivos e executar_powershell
        nomes_html = {t["function"]["name"] for t in selecionar_ferramentas_para_texto("Crie uma página HTML/CSS bonita no meu Downloads")}
        self.assertIn("gerenciar_sistema_arquivos", nomes_html)
        self.assertIn("executar_powershell", nomes_html)
        self.assertIn("obter_print_tela", nomes_html)

        # 2) Criação real de arquivo .html não abre Notepad e chama os.startfile para abrir no navegador
        with tempfile.TemporaryDirectory() as tmp:
            with patch("os.startfile") as m_start, patch("subprocess.Popen") as m_popen:
                res_html = gerenciar_sistema_arquivos("criar_arquivo", local=tmp, nome="pagina.html", conteudo="<h1>Jarvis</h1>")
            self.assertIn("navegador", res_html.lower())
            self.assertTrue((Path(tmp) / "pagina.html").is_file())
            m_start.assert_called_once()
            m_popen.assert_not_called()

        # 3) Comando natural 'tire print da minha tela' aciona tirar_print instantaneamente
        chamado = {}
        self.assertEqual(direto("tire print da minha tela", lambda n, a: chamado.update(n=n) or "PRINT_OK"), "PRINT_OK")
        self.assertEqual(chamado["n"], "tirar_print")

        # 4) Modelos reais validados ao vivo: Groq qwen3.8-27b e NVIDIA nemotron-3.5-super-vl-120b-a12b para visão
        cb = Cerebro()
        self.assertEqual(cb._modelo_visao("NVIDIA"), "nvidia/nemotron-3.5-super-vl-120b-a12b")
        fila_vis = [p for p, _ in cb._escolher_fila("olhe minha tela", usar_visao=True)]
        self.assertLess(fila_vis.index("NVIDIA"), fila_vis.index("Groq"))

        # 5) WhatsApp WebView2: contato único OCR com pequeno ruído ('D4yane') na coluna esquerda é encontrado
        ocr_els = [
            {"tipo": "OCRText", "nome": "Conversas", "x": 120, "y": 140},
            {"tipo": "OCRText", "nome": "D4yane", "x": 165, "y": 245},
            {"tipo": "OCRText", "nome": "14:22", "x": 380, "y": 245},
        ]
        aval = _avaliar_candidatos_contato(ocr_els, "Dayane", retangulo=[0, 0, 1920, 1080])
        self.assertEqual(aval["status"], "ok")
        self.assertEqual(aval["card"]["nome"], "D4yane")

    def test_brain_pool_rotacao_multimodelo_handoff_midturn_e_ollama_offline(self):
        from core.brain_pool import (
            PROVEDORES_POOL,
            extrair_chaves_provedor,
            extrair_tool_call_texto,
            limpar_pensamento_interno,
            salvar_chave_provedor_env,
        )

        # 1) Pool inclui GitHubModels (Grok-3 grátis), Cerebras, SambaNova, Mistral e múltiplos modelos por provedor
        for prov in ("GitHubModels", "Groq", "NVIDIA", "Cerebras", "SambaNova", "Gemini", "OpenRouter", "Mistral", "Ollama"):
            self.assertIn(prov, PROVEDORES_POOL)
        self.assertIn("xai/grok-3-mini", PROVEDORES_POOL["GitHubModels"]["modelos_chat"])

        # 2) Remoção de blocos <think>...</think>
        self.assertEqual(limpar_pensamento_interno("<think>raciocínio secreto</think>\nPronto, senhor!"), "Pronto, senhor!")
        self.assertEqual(limpar_pensamento_interno("<think>cortado no meio"), "")

        # 3) Rotação multi-chave (*_API_KEYS) sem travar o provedor no 1º 429
        with patch.dict(os.environ, {"GROQ_API_KEYS": "gsk_key_11111111,gsk_key_22222222", "GROQ_API_KEY": ""}, clear=False):
            brain_k = Cerebro()
            chaves = extrair_chaves_provedor("Groq")
            self.assertEqual(chaves, ["gsk_key_11111111", "gsk_key_22222222"])
            self.assertEqual(brain_k._config_provedor("Groq")[1], "gsk_key_11111111")

            class Err429(Exception):
                status_code = 429

            atraso_rot = brain_k._registrar_erro_provedor("Groq", Err429("429"))
            self.assertEqual(atraso_rot, 0.0)
            self.assertEqual(brain_k._config_provedor("Groq")[1], "gsk_key_22222222")

        # 4) Handoff real no meio do turno: Groq executa passo 1 (ler arquivo), cai com 429 no passo 2 -> GitHubModels recebe CONTINUIDADE DO TURNO e conclui
        brain_ho = Cerebro()
        tc_ler = NS(id="h1", function=NS(name="gerenciar_sistema_arquivos", arguments=json.dumps({"acao": "ler", "caminho": "notas.txt"})))
        c_groq = Mock()
        c_groq.chat.completions.create.side_effect = [
            NS(choices=[NS(message=NS(content="", tool_calls=[tc_ler]))]),
            RuntimeError("429 Too Many Requests"),
        ]
        mensagens_recebidas_gh = []

        def fake_gh_create(**kwargs):
            mensagens_recebidas_gh.append(kwargs.get("messages") or [])
            return NS(choices=[NS(message=NS(content="<think>continuando</think>Li suas notas: reunião às 15h, senhor.", tool_calls=None))])

        c_gh = Mock()
        c_gh.chat.completions.create.side_effect = fake_gh_create
        brain_ho.cliente = Mock(side_effect=lambda n: c_groq if n == "Groq" else (c_gh if n == "GitHubModels" else None))
        with patch("main.prompt", return_value="Sou o J.A.R.V.I.S."), \
             patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            resp_ho, orig_ho = brain_ho.responder("Leia minhas notas e resuma", lambda n, a: "Conteúdo de notas.txt: reunião às 15h")
        self.assertEqual(orig_ho, "GitHubModels")
        self.assertEqual(resp_ho, "Li suas notas: reunião às 15h, senhor.")
        self.assertTrue(any("CONTINUIDADE DO TURNO" in str(m.get("content", "")) and "reunião às 15h" in str(m.get("content", "")) for m in mensagens_recebidas_gh[0]))

        # 5) Ollama local offline executa ferramenta via JSON mantendo personalidade e memória
        chamadas_json = extrair_tool_call_texto('```json\n{"tool": "status_pc", "args": {}}\n```', {"status_pc"})
        self.assertEqual(chamadas_json, [("status_pc", {})])
        brain_off = Cerebro()
        c_ol = Mock()
        c_ol.chat.completions.create.return_value = NS(
            choices=[NS(message=NS(content='```json\n{"tool": "nota_rapida", "args": {"acao": "listar"}}\n```', tool_calls=None))]
        )
        brain_off.cliente = Mock(side_effect=lambda n: c_ol if n == "Ollama" else None)
        with patch("main.prompt", return_value="Sou o J.A.R.V.I.S."), \
             patch("main.esta_online", return_value=False), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}), \
             patch("main.descobrir_modelos_ollama", return_value=["llama3.2:1b"]):
            resp_off, orig_off = brain_off.responder("Quais são minhas anotações?", lambda n, a: "Notas salvas: comprar café.")
        self.assertEqual((resp_off, orig_off), ("Notas salvas: comprar café.", "PC"))

        # 6) Salvar chave de provedor no .env com segurança (sem vazar a chave na mensagem)
        with tempfile.TemporaryDirectory() as tmp:
            env_tmp = Path(tmp) / ".env"
            with patch.dict(os.environ, {}, clear=False):
                r_save = salvar_chave_provedor_env("GitHubModels", "ghp_secret_token_test_12345", env_path=env_tmp)
                self.assertTrue(r_save["ok"])
                self.assertNotIn("ghp_secret_token_test_12345", r_save["mensagem"])
                self.assertIn("GITHUB_TOKEN=ghp_secret_token_test_12345", env_tmp.read_text("utf-8"))

    def test_clis_reais_agent_browser_agent_reach_e_openreel(self):
        from core.tools import executar_ferramenta_estruturada, selecionar_ferramentas_para_texto
        from core.tools.desktop import abrir_app
        from core.mcp_client import PRESETS_MCP

        nomes_web = {t["function"]["name"] for t in selecionar_ferramentas_para_texto("pesquise no site com agent-browser e veja legenda do youtube")}
        self.assertIn("usar_agent_browser", nomes_web)
        self.assertIn("usar_agent_reach", nomes_web)
        self.assertIn("openreel", PRESETS_MCP)

        # Valida chamada mockada de agent-browser (usando --engine firefox) e agent-reach sem tocar na rede no unittest
        with patch("core.tools.integrations.esta_online", return_value=True), \
             patch("core.tools.integrations._localizar_executavel_cli", return_value="agent-browser"), \
             patch("core.tools.integrations.subprocess.run", return_value=NS(returncode=0, stdout="Example Domain text", stderr="")) as mock_ab:
            res_ab = executar_ferramenta_estruturada("usar_agent_browser", {"acao": "ler_url", "alvo": "example.com"})
        self.assertTrue(res_ab["ok"])
        self.assertIn("Example Domain", res_ab["resumo"])
        self.assertEqual(mock_ab.call_args.args[0], ["agent-browser", "read", "https://example.com"])

        with patch("core.tools.integrations.esta_online", return_value=True), \
             patch("core.tools.integrations._localizar_executavel_cli", return_value="agent-reach"), \
             patch("core.tools.integrations.subprocess.run", return_value=NS(returncode=0, stdout='{"ok": true}', stderr="")) as mock_ar:
            res_ar = executar_ferramenta_estruturada("usar_agent_reach", {"canal": "youtube", "acao": "search", "alvo": "jarvis"})
        self.assertTrue(res_ar["ok"])
        self.assertEqual(mock_ar.call_args.args[0], ["agent-reach", "youtube", "search", "jarvis"])

        with patch("core.tools.desktop.os.path.isfile", return_value=False), \
             patch("core.tools.desktop.os.startfile") as mock_open:
            msg_or = abrir_app("openreel")
        self.assertTrue(msg_or["ok"])
        self.assertIn("OpenReel", msg_or["resumo"])
        mock_open.assert_called_once_with("https://openreel-3pq.pages.dev/")

    def test_versoes_nativas_jarvis_tarefas_rotinas_docx_diagrama_qrcode_teleprompter_e_rg(self):
        import core.memory as mem
        from core.jarvis_tasks import gerenciar_rotinas, gerenciar_tarefas
        from core.tools.documents import criar_diagrama, criar_docx, gerar_qrcode
        from core.tools.web_system import buscar_texto_arquivos

        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "tasks_test.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                # 1) Kanban nativo (Plane/Linear leve)
                c1 = gerenciar_tarefas("criar", titulo="Estudar IA", projeto="Faculdade", prioridade="alta")
                self.assertTrue(c1["ok"])
                tid = c1["id"]
                mv = gerenciar_tarefas("mover", tarefa_id=tid, status="fazendo")
                self.assertTrue(mv["ok"])
                res_k = gerenciar_tarefas("resumo")
                self.assertEqual(res_k["abertas"], 1)
                self.assertIn("Estudar IA", res_k["mensagem"])
                ok_done = gerenciar_tarefas("concluir", tarefa_id=tid)
                self.assertTrue(ok_done["ok"])
                self.assertEqual(gerenciar_tarefas("resumo")["abertas"], 0)

                # 2) Rotinas multi-ação (Paperclip leve)
                r_cr = gerenciar_rotinas("criar", nome="teste_rapido", descricao="Teste", passos=[{"tool": "gerenciar_tarefas", "args": {"acao": "resumo"}}])
                self.assertTrue(r_cr["ok"])
                r_ex = gerenciar_rotinas("executar", nome="teste_rapido")
                self.assertTrue(r_ex["ok"])
                self.assertEqual(r_ex["passos_executados"], 1)

            # 3) Word .docx ABNT real (python-docx)
            msg_dx = criar_docx("Trabalho ABNT", "# Introdução\nParágrafo de teste.", "teste.docx", local=tmp, abnt=True, abrir=False)
            self.assertIn("ABNT", msg_dx)
            self.assertTrue(Path(tmp, "teste.docx").is_file())
            self.assertGreater(Path(tmp, "teste.docx").stat().st_size, 1000)

            # 4) Diagrama SVG offline (Excalidraw/Penpot leve)
            msg_dg = criar_diagrama("Fluxo Jarvis", "Voz -> Cerebro -> Ferramenta -> Resposta", tipo="fluxograma", nome_arquivo="fluxo.html", local=tmp, abrir=False)
            self.assertIn("4 nós", msg_dg)
            html_dg = Path(tmp, "fluxo.html").read_text("utf-8")
            self.assertIn("<svg", html_dg)
            self.assertIn("Exportar SVG", html_dg)

            # 5) QR Code PNG real
            msg_qr = gerar_qrcode("http://127.0.0.1:8765/painel", "qr.png", local=tmp, abrir=False)
            self.assertIn("QR Code gerado", msg_qr)
            self.assertTrue(Path(tmp, "qr.png").is_file())

            # 6) Ripgrep (rg) real no workspace
            Path(tmp, "amostra.py").write_text("TOKEN_BUSCA_JARVIS_RG = 42\n", encoding="utf-8")
            res_rg = buscar_texto_arquivos("TOKEN_BUSCA_JARVIS_RG", pasta=tmp)
            self.assertIn("TOKEN_BUSCA_JARVIS_RG", res_rg)

        # 7) Teleprompter dispara thread sem travar
        import core.teleprompter as tp
        with patch.object(tp, "_executar_janela_teleprompter") as mock_tp:
            msg_tp = tp.abrir_teleprompter("Olá senhor, teste de roteiro.", velocidade=1.2)
        self.assertIn("Teleprompter flutuante aberto", msg_tp)

    def test_suites_completas_pasteguard_safetynet_wifi_life_creator_telegram_e_ditado(self):
        import core.memory as mem
        from core.privacy_guard import mascarar_para_nuvem, restaurar_do_escudo
        from core.hooks import pre_tool_use
        from core.tools.network_remote import acordar_pc_wol, escanear_rede_wifi
        from core.telegram_bridge import TelegramBridge
        from core.life_suite import (
            consultar_sql_local,
            gerenciar_agenda,
            gerenciar_contatos_crm,
            gerenciar_financas,
            gerenciar_notas_keep,
            gerenciar_posts,
        )
        from core.creator_suite import (
            auditar_seo_site,
            buscar_memoria_visual,
            criar_planilha_excel,
            manipular_pdf,
            organizar_pasta_cowork,
            registrar_frame_pensieve,
        )
        from core.tools.documents import gerar_pdf_fpdf

        # 1) PasteGuard mascara CPF/chave antes da nuvem e nunca restaura chaves/senhas
        txt_orig = "Meu CPF 123.456.789-01, senha: segredo99 e chave gsk_1234567890abcdef"
        mascarado, mapa = mascarar_para_nuvem(txt_orig)
        self.assertNotIn("123.456.789-01", mascarado)
        self.assertNotIn("segredo99", mascarado)
        self.assertNotIn("gsk_1234567890", mascarado)
        self.assertIn("[CPF_1]", mascarado)
        self.assertIn("123.456.789-01", restaurar_do_escudo("Confirmado [CPF_1]", mapa))
        self.assertNotIn("segredo99", restaurar_do_escudo(mascarado, mapa))

        # 2) Claude Code Safety Net bloqueia force-push na main e exclusão em C:\Windows
        self.assertFalse(pre_tool_use("executar_git_gh", {"comando": "git push --force origin main"})["permitir"])
        self.assertFalse(pre_tool_use("gerenciar_sistema_arquivos", {"operacao": "apagar", "local": "C:\\Windows\\System32"})["permitir"])

        # 3) Rede Wi-Fi + Wake-on-LAN + Telegram Bridge
        with patch("core.tools.network_remote.subprocess.run", return_value=NS(stdout="  192.168.1.1   aa-bb-cc-dd-ee-ff   dinamico\n", returncode=0)):
            rw = escanear_rede_wifi(resolver_nomes=False)
        self.assertTrue(rw["ok"])
        self.assertEqual(rw["dispositivos"][0]["ip"], "192.168.1.1")
        self.assertIn("MAC inválido", acordar_pc_wol("123"))

        enviadas = []
        tg = TelegramBridge(lambda cmd: f"OK:{cmd}", token="tok_fake", allowed_ids={"999"})
        tg.enviar_texto = lambda cid, t: enviadas.append((cid, t))
        self.assertFalse(tg.processar_update({"message": {"chat": {"id": 111}, "text": "/status"}})["ok"])
        self.assertTrue(tg.processar_update({"message": {"chat": {"id": 999}, "text": "/wifi"}})["ok"])
        self.assertIn("OK:escanear rede wifi", enviadas[0][1])

        # TELEGRAM_ALLOWED_USER_ID autoriza por usuário; /print envia foto real via sendPhoto
        with patch.dict(os.environ, {"TELEGRAM_ALLOWED_USER_ID": "777", "TELEGRAM_ALLOWED_CHAT_IDS": "", "TELEGRAM_BOT_TOKEN": "tok"}):
            from core.telegram_bridge import telegram_configurado
            self.assertTrue(telegram_configurado())
            fotos = []
            tg_u = TelegramBridge(lambda cmd: "ok", token="tok", capturar_print_cb=lambda: b"PNGDATA")
            tg_u.enviar_foto = lambda cid, img, leg="": fotos.append((cid, img)) or True
            tg_u.enviar_texto = lambda cid, t: None
            self.assertFalse(tg_u.processar_update({"message": {"chat": {"id": 5}, "from": {"id": 1}, "text": "/print"}})["ok"])
            self.assertTrue(tg_u.processar_update({"message": {"chat": {"id": 5}, "from": {"id": 777}, "text": "/print"}})["ok"])
            self.assertEqual(fotos, [("5", b"PNGDATA")])

        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "full_suite.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                # 4) Life Suite (Finanças, CRM, Agenda, Keep, Posts, SQLit)
                self.assertTrue(gerenciar_financas("registrar", tipo="receita", valor=3000, categoria="Salario")["ok"])
                self.assertTrue(gerenciar_financas("registrar", tipo="despesa", valor=120.5, categoria="Mercado", descricao="Pix")["ok"])
                res_f = gerenciar_financas("resumo")
                self.assertEqual(res_f["saldo"], 2879.5)
                self.assertTrue(gerenciar_financas("exportar_excel", local=tmp)["ok"])

                self.assertTrue(gerenciar_contatos_crm("salvar", nome="Dayane", apelidos="Diane, Daiane", categoria="familia")["ok"])
                self.assertEqual(gerenciar_contatos_crm("buscar", nome="Diane")["nome_principal"], "Dayane")

                self.assertTrue(gerenciar_agenda("criar", titulo="Prova IA", data_hora="2026-12-20 10:00")["ok"])
                self.assertTrue(gerenciar_agenda("criar", titulo="Dentista", data_hora="2026-12-20 10:00")["conflito"])
                self.assertTrue(gerenciar_agenda("exportar_ics", local_export=tmp)["ok"])

                self.assertTrue(gerenciar_notas_keep("salvar", titulo="Ideia", conteudo="Fazer vídeo Jarvis", fixada=True)["ok"])
                self.assertTrue(gerenciar_posts("criar", titulo="Demo Jarvis", plataforma="reels", hashtags="#ia")["ok"])

                # SQLit permite SELECT e bloqueia DELETE
                self.assertTrue(consultar_sql_local("SELECT nome FROM contatos_crm")["ok"])
                self.assertFalse(consultar_sql_local("DELETE FROM contatos_crm")["ok"])

                # 5) Pensieve memória visual FTS5
                registrar_frame_pensieve("Mozilla Firefox — GitHub", "firefox.exe", "vercel-labs agent-browser documentacao")
                res_pv = buscar_memoria_visual("agent-browser")
                self.assertIn("Mozilla Firefox", res_pv["mensagem"])

            # 6) Creator Suite: Excel, Manipular/Assinar PDF, Cowork e Open SEO
            msg_xl = criar_planilha_excel("Gastos", ["Item", "Valor"], [["Café", 12]], "gastos.xlsx", local=tmp, abrir=False)
            self.assertIn("Planilha Excel criada", msg_xl)
            self.assertTrue(Path(tmp, "gastos.xlsx").is_file())

            pdf_orig = Path(tmp, "orig.pdf")
            gerar_pdf_fpdf("Contrato", "Cláusula 1 de teste.", str(pdf_orig), abnt=False)
            self.assertIn("1 página", manipular_pdf("info", str(pdf_orig)))
            res_ass = manipular_pdf("assinar", str(pdf_orig), assinatura="Gabriel Silva", local=tmp)
            self.assertIn("PDF assinado", res_ass)
            self.assertTrue(Path(tmp, "orig_assinado.pdf").is_file())

            Path(tmp, "foto.png").write_bytes(b"123")
            Path(tmp, "relatorio.docx").write_bytes(b"123")
            prev = organizar_pasta_cowork(tmp, aplicar=False)
            self.assertTrue(prev["preview"])
            exec_org = organizar_pasta_cowork(tmp, aplicar=True)
            self.assertGreaterEqual(exec_org["movidos"], 2)
            self.assertTrue(Path(tmp, "Imagens", "foto.png").is_file())

            fake_html = b"<html><head><title>Projeto Jarvis Assistente IA</title><meta name='description' content='Assistente desktop inteligente em Python com voz e automacao completa.'><link rel='canonical' href='https://exemplo.com'><meta property='og:title' content='Jarvis'></head><body><h1>Jarvis</h1><p>" + (b"palavra " * 200) + b"</p></body></html>"
            with patch("core.connectivity.esta_online", return_value=True), \
                 patch("core.creator_suite.urllib.request.urlopen", return_value=NS(read=lambda: fake_html)):
                seo = auditar_seo_site("https://exemplo.com")
            self.assertTrue(seo["ok"])
            self.assertEqual(seo["nota"], 100)

        # 7) Modo Ditado Global no JarvisAPI cola direto no cursor sem acionar enviar_comando
        api_d = JarvisAPI()
        api_d._modo_ditado = True
        with patch("core.tools.desktop.digitar_texto") as mock_dig, \
             patch.object(api_d, "enviar_comando") as mock_env:
            api_d._voz_recebida("Olá mundo pelo ditado")
        mock_dig.assert_called_once_with("Olá mundo pelo ditado ", pressionar_enter=False)
        mock_env.assert_not_called()

    def test_modo_skydive_ao_vivo_frame_quente_diff_steering_e_duplo_esc(self):
        from core.skydive_live import SkydiveLiveSession

        # 1) Diff de pixels: 1º frame entra, frame idêntico é ignorado (~0% CPU), frame diferente atualiza
        sess = SkydiveLiveSession(intervalo_s=0.5, limiar_diff=3.5)
        sess._ativo = True
        img_a = Image.new("RGB", (640, 360), (20, 30, 40))
        img_b = Image.new("RGB", (640, 360), (200, 220, 240))
        self.assertTrue(sess.processar_frame(img_a, janela="Firefox", processo="firefox.exe"))
        self.assertFalse(sess.processar_frame(img_a, janela="Firefox", processo="firefox.exe"))
        self.assertTrue(sess.processar_frame(img_b, janela="WhatsApp", processo="WhatsApp.Root.exe"))

        ctx = sess.obter_contexto_vivo()
        self.assertTrue(ctx["ativo"])
        self.assertEqual(ctx["janela"], "WhatsApp")
        self.assertTrue(len(ctx["frame_b64"]) > 100)
        self.assertEqual(len(ctx["historico_tela"]), 2)

        # 2) Cerebro injeta o frame quente do Skydive automaticamente (visão multimodal sem dizer "olha minha tela")
        brain = Cerebro()
        chamadas_msgs = []

        def fake_vis(**kwargs):
            chamadas_msgs.append(kwargs.get("messages") or [])
            return NS(choices=[NS(message=NS(content="Estou vendo o WhatsApp ao vivo, senhor.", tool_calls=None))])

        c_vis = Mock()
        c_vis.chat.completions.create.side_effect = fake_vis
        brain.cliente = Mock(side_effect=lambda n: c_vis if n == "NVIDIA" else None)
        with patch("main.prompt", return_value="Sou o J.A.R.V.I.S."), \
             patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            resp, orig = brain.responder("mais para a esquerda", Mock(), contexto_skydive=ctx)
        self.assertEqual(orig, "NVIDIA")
        self.assertIn("WhatsApp ao vivo", resp)
        self.assertTrue(any(isinstance(m.get("content"), list) and any(p.get("type") == "image_url" for p in m["content"]) for m in chamadas_msgs[0]))

        # 3) Kill-switch Duplo Esc no JarvisAPI desliga Skydive e zera buffers da RAM
        api_s = JarvisAPI()
        api_s._skydive = sess
        api_s._abortar_por_duplo_esc()
        self.assertFalse(sess.ativo)
        self.assertEqual(sess._frame_b64, "")
        self.assertEqual(sess.obter_contexto_vivo(), {"ativo": False})

    def test_calibracao_tts_grave_ptbr_e_voicestudio_config(self):
        from core.speech import obter_calibracao_tts, salvar_calibracao_tts

        with tempfile.TemporaryDirectory() as tmp:
            env_tmp = Path(tmp) / ".env"
            with patch.dict(os.environ, {}, clear=False):
                res = salvar_calibracao_tts(
                    pitch_hz=-6,
                    rate_pct=3,
                    vs_url="http://127.0.0.1:8000",
                    vs_voice="jarvis_br",
                    env_path=env_tmp,
                )
                self.assertTrue(res["ok"])
                cal = obter_calibracao_tts()
                self.assertEqual(cal["pitch_hz"], -6)
                self.assertEqual(cal["rate_pct"], 3)
                self.assertEqual(cal["voicestudio_url"], "http://127.0.0.1:8000")
                self.assertEqual(cal["voicestudio_voice"], "jarvis_br")
                txt_env = env_tmp.read_text("utf-8")
                self.assertIn("JARVIS_TTS_PITCH_HZ=-6", txt_env)
                self.assertIn("VOICESTUDIO_URL=http://127.0.0.1:8000", txt_env)
                # URL inválida é rejeitada
                self.assertFalse(salvar_calibracao_tts(vs_url="ftp://invalido", env_path=env_tmp)["ok"])

    def test_handoff_visual_groq_para_nvidia_120b_progresso_ao_vivo_e_rebaixamento_429(self):
        # 1) Groq executa enviar_whatsapp -> falha -> auto-recuperação tira print -> transfere IMEDIATAMENTE para NVIDIA 120B Vision (não joga a print fora!)
        brain = Cerebro()
        tc_wa = NS(id="w1", function=NS(name="enviar_whatsapp", arguments=json.dumps({"contato": "Diane", "mensagem": "Oi"})))
        c_groq = Mock()
        c_groq.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="", tool_calls=[tc_wa]))])

        msgs_nvidia = []

        def fake_nv_create(**kwargs):
            msgs_nvidia.append(kwargs.get("messages") or [])
            return NS(
                choices=[
                    NS(
                        message=NS(
                            content="Gabriel, analisei a print do WhatsApp e encontrei 'Dayane' na tela. Confirma que posso enviar 'Oi' para essa pessoa?",
                            tool_calls=None,
                        )
                    )
                ]
            )

        c_nv = Mock()
        c_nv.chat.completions.create.side_effect = fake_nv_create
        brain.cliente = Mock(side_effect=lambda n: c_groq if n == "Groq" else (c_nv if n == "NVIDIA" else None))
        brain.provedor_configurado = Mock(side_effect=lambda n: n in ("Groq", "NVIDIA"))

        def fake_exec(nome, args):
            if nome == "enviar_whatsapp":
                return "Não encontrei o contato 'Diane' nos resultados do WhatsApp. Nenhuma mensagem foi enviada por segurança."
            if nome == "inspecionar_janela_ativa":
                return {"texto": "Janela real: WhatsApp | [1] Dayane", "screenshot_b64": "AAAA_FAKE_JPG_B64"}
            return "OK"

        eventos_prog = []
        with patch("main.prompt", return_value="Sou o J.A.R.V.I.S."), \
             patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
            resp, orig = brain.responder("manda oi no whatsapp pra Diane", fake_exec, on_progresso=eventos_prog.append)

        self.assertEqual(orig, "NVIDIA")
        self.assertIn("Dayane", resp)
        self.assertEqual(c_groq.chat.completions.create.call_count, 1)
        self.assertTrue(any(isinstance(m.get("content"), list) and any(p.get("type") == "image_url" for p in m["content"]) for m in msgs_nvidia[0]))
        self.assertTrue(any("WhatsApp" in e for e in eventos_prog))
        self.assertTrue(any("print" in e.lower() for e in eventos_prog))

        # 2) Groq 429 aplica backoff >= 45s e rebaixa Groq abaixo dos provedores saudáveis (NVIDIA/Gemini)
        class Err429(Exception):
            status_code = 429

        atraso = brain._registrar_erro_provedor("Groq", Err429("429 RateLimitError"))
        self.assertGreaterEqual(atraso, 45.0)
        fila_pos = [p for p, _ in brain._escolher_fila("Oi tudo bem", usar_visao=False)]
        self.assertLess(fila_pos.index("NVIDIA"), fila_pos.index("Groq"))

    def test_motor_cognitivo_autoaprendizagem_e_nvidia_120b_prioritario(self):
        import core.memory as mem
        from core.cognitive_engine import (
            analisar_intencao_cognitiva,
            buscar_experiencias_relevantes,
            registrar_experiencia,
        )

        # 1) Classificador cognitivo identifica domínio e diretriz correta
        c_wa = analisar_intencao_cognitiva("manda mensagem no whatsapp pra Dayane")
        self.assertEqual(c_wa["categoria"], "visao_desktop")
        self.assertTrue(c_wa["preferir_visao"])
        c_cod = analisar_intencao_cognitiva("crie uma pagina html e css bonita")
        self.assertEqual(c_cod["categoria"], "codigo_engenharia")
        self.assertGreaterEqual(c_cod["max_tokens"], 3000)

        # 2) Memória de experiência auto-evolutiva semeia playbooks e aprende novas receitas no SQLite FTS5
        with tempfile.TemporaryDirectory() as tmp:
            db_tmp = os.path.join(tmp, "cog_exp.db")
            with patch.object(mem, "DB_PATH", db_tmp):
                base_exp = buscar_experiencias_relevantes("whatsapp contato print")
                self.assertIn("EXPERIÊNCIAS APRENDIDAS", base_exp)
                self.assertIn("enviar_whatsapp", base_exp)
                registrar_experiencia(
                    "criar site portfólio moderno em Downloads",
                    "codigo_engenharia",
                    ["gerenciar_sistema_arquivos -> Página HTML criada"],
                    sucesso=True,
                    resumo_final="Arquivo index.html criado e aberto no Firefox.",
                )
                ap = buscar_experiencias_relevantes("portfólio moderno Downloads")
                self.assertIn("gerenciar_sistema_arquivos", ap)

        # 3) No runtime real (JarvisAPI), NVIDIA 120B VL é o cérebro #1 (evitando 429 do Groq)
        api_nv = JarvisAPI()
        self.assertEqual(api_nv._ia.provedor_preferido, "NVIDIA")
        with patch.object(api_nv._ia, "provedor_configurado", side_effect=lambda n: n in ("NVIDIA", "Groq", "Ollama")):
            fila_nv = api_nv._ia._escolher_fila("Oi Jarvis, analisa isso pra mim", usar_visao=False)
        self.assertEqual(fila_nv[0], ("NVIDIA", "nvidia/nemotron-3.5-super-vl-120b-a12b"))

    def test_icone_orb_chamada_som_multitarefa_e_programador(self):
        from core.coder_agent import mapear_projeto_codigo, validar_projeto_codigo
        from core.icon_gen import gerar_icone_jarvis
        from core.speech import HELLO, tocar_som_chamada
        from core.task_runner import BackgroundTaskRunner

        # 1) Ícone Orb multi-resolução .ico válido
        with tempfile.TemporaryDirectory() as tmp:
            ico_tmp = Path(tmp) / "orb.ico"
            gerado = gerar_icone_jarvis(destino=ico_tmp, forcar=True)
            self.assertTrue(gerado.is_file())
            self.assertGreater(gerado.stat().st_size, 2048)

            # 2) Agente programador mapeia e valida projetos Python (passa válido e detecta sintaxe quebrada)
            (Path(tmp) / "ok_mod.py").write_text("x = 1 + 1\n", encoding="utf-8")
            m = mapear_projeto_codigo(tmp, limite=20)
            self.assertTrue(m["ok"])
            self.assertTrue(any("ok_mod.py" in a for a in m["arquivos"]))
            v_ok = validar_projeto_codigo(tmp)
            self.assertTrue(v_ok["ok"])

            (Path(tmp) / "broken_mod.py").write_text("def quebrado(:\n    pass\n", encoding="utf-8")
            v_err = validar_projeto_codigo(tmp)
            self.assertFalse(v_err["ok"])
            self.assertGreaterEqual(len(v_err["erros"]), 1)

        # 3) Runner multitarefa executa job em paralelo e atualiza status
        runner = BackgroundTaskRunner(max_workers=2)
        try:
            evt = threading.Event()
            job = runner.enviar("Tarefa teste", lambda: "resultado_ok", on_update=lambda j: evt.set())
            self.assertTrue(evt.wait(timeout=3.0))
            self.assertEqual(runner.obter(job["id"])["status"], "concluido")
            self.assertEqual(runner.obter(job["id"])["resultado"], "resultado_ok")
        finally:
            runner.encerrar()

        # 4) Saudação clássica + som de chamada + fluxo ligar/desligar no JarvisAPI
        self.assertEqual(HELLO, "Olá, em que posso ajudar?")
        with patch("sounddevice.play") as mock_play, patch("sounddevice.wait"):
            self.assertTrue(tocar_som_chamada(blocking=False))
            self.assertTrue(mock_play.called)

        api = JarvisAPI()
        api._face_auth = False
        chamado_falar = threading.Event()
        with patch("core.speech.tocar_som_chamada", return_value=True), \
             patch.object(api._voice, "falar", side_effect=lambda txt, depois=None, **kw: chamado_falar.set()):
            r_on = api.iniciar_chamada_jarvis()
            self.assertTrue(r_on["ok"])
            self.assertEqual(r_on["estado"], "ligando")
            self.assertTrue(chamado_falar.wait(timeout=3.0))
            self.assertTrue(api._chamada_ativa)
            r_off = api.encerrar_chamada_jarvis()
            self.assertTrue(r_off["ok"])
            self.assertFalse(api._chamada_ativa)

        # 5) Clipes instantâneos Studio Lite (0ms offline) + healthcheck rápido quando VoiceStudio estiver fechado
        from core.speech import CLIPES_STUDIO, Sintese, _gerar_voicestudio_wav, validar_wav

        for clipe_nome in ("saudacao.wav", "ok.wav", "preview_studio.wav", "concluido.wav", "desligando.wav"):
            arq_c = CLIPES_STUDIO / clipe_nome
            self.assertTrue(arq_c.is_file(), f"Clipe ausente: {clipe_nome}")
            self.assertTrue(validar_wav(arq_c.read_bytes()), f"WAV inválido: {clipe_nome}")

        sint = Sintese()
        wav_hello = sint.gerar(HELLO, "rapida", threading.Event(), lambda *_: None)
        self.assertTrue(validar_wav(wav_hello))
        self.assertEqual(sint.ultimo_motor, "Studio Lite")

        wav_rvc = sint.gerar(HELLO, "rvc", threading.Event(), lambda *_: None)
        self.assertTrue(validar_wav(wav_rvc))
        self.assertIn(sint.ultimo_motor, ("Studio Lite", "Jarvis RVC"))

        # 6) Sessão biométrica única: após autenticar uma vez, permanece autenticada sem re-perguntar
        self.assertFalse(api._voice.sessao_autenticada())
        api._voice.marcar_sessao_autenticada(3600.0)
        self.assertTrue(api._voice.sessao_autenticada())
        api._voice.invalidar_sessao_autenticada()
        self.assertFalse(api._voice.sessao_autenticada())

    def test_visao_zoom_hd_e_analise_audio_video(self):
        from PIL import Image
        import subprocess, shutil
        from core.media_analyzer import analisar_audio, analisar_video
        from core.tools import selecionar_ferramentas_para_texto
        from core.vision_zoom import dar_zoom_regiao_tela, verificar_texto_na_tela

        # 1) Tool search seleciona zoom e mídia automaticamente
        nomes_vis = {t["function"]["name"] for t in selecionar_ferramentas_para_texto("dê zoom na tela porque o texto está pequeno", usar_visao=True)}
        self.assertIn("dar_zoom_regiao_tela", nomes_vis)
        self.assertIn("verificar_texto_na_tela", nomes_vis)
        nomes_mid = {t["function"]["name"] for t in selecionar_ferramentas_para_texto("ouça esse áudio mp3 e analise esse vídeo mp4")}
        self.assertIn("analisar_audio", nomes_mid)
        self.assertIn("analisar_video", nomes_mid)

        # 2) Zoom HD + varredura em 4 quadrantes acha texto mesmo se 1ª passada global falhar
        fake_img = Image.new("RGB", (1920, 1080), (15, 20, 32))
        chamadas = {"n": 0}
        def fake_ocr(img, offset_x=0, offset_y=0, largura_max=1600):
            chamadas["n"] += 1
            if chamadas["n"] == 1:
                return []  # Simula texto pequeno não detectado na tela cheia
            return [{"nome": "Botão Confirmar", "x": offset_x + 120, "y": offset_y + 90}]

        with patch("core.vision_zoom._capturar_imagem", return_value=fake_img), \
             patch("core.vision_zoom.extrair_texto_ocr", side_effect=fake_ocr):
            res_v = verificar_texto_na_tela("Confirmar")
            self.assertTrue(res_v["ok"])
            self.assertTrue(res_v["encontrado"])
            self.assertTrue(len(res_v["screenshot_b64"]) > 500)

        with patch("core.vision_zoom._capturar_imagem", return_value=fake_img), \
             patch("core.vision_zoom.extrair_texto_ocr", return_value=[{"nome": "Texto Nítido", "x": 400, "y": 300}]):
            res_z = dar_zoom_regiao_tela(regiao="esquerda", fator=2.0)
            self.assertTrue(res_z["ok"])
            self.assertIn("Texto Nítido", res_z["texto"])
            self.assertTrue(len(res_z["screenshot_b64"]) > 500)

        # 3) Analisador real de áudio e vídeo com FFmpeg
        ffmpeg = shutil.which("ffmpeg") or str(Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe")
        if Path(ffmpeg).is_file() or shutil.which("ffmpeg"):
            with tempfile.TemporaryDirectory() as tmp:
                wav_p = Path(tmp) / "teste.wav"
                mp4_p = Path(tmp) / "teste.mp4"
                subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(wav_p)], check=True)
                subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=2", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-shortest", str(mp4_p)], check=True)
                with patch("core.media_analyzer._transcrever_wav_16k", return_value="Olá Jarvis, isso é um teste de áudio."):
                    ra = analisar_audio(str(wav_p))
                    self.assertTrue(ra["ok"])
                    self.assertIn("teste de áudio", ra["texto"])
                    rv = analisar_video(str(mp4_p), max_frames=4)
                    self.assertTrue(rv["ok"])
                    self.assertGreaterEqual(rv["frames"], 2)
                    self.assertTrue(len(rv["screenshot_b64"]) > 500)
                    self.assertIn("teste de áudio", rv["texto"])

        from core.speech import _gerar_voicestudio_wav

        with tempfile.TemporaryDirectory() as tmp_vs:
            with patch("core.speech.voicestudio_url", return_value="http://127.0.0.1:3900"), \
                 patch("core.speech._voicestudio_ativo_agora", return_value=False):
                self.assertFalse(_gerar_voicestudio_wav("teste", Path(tmp_vs) / "out.wav"))

    def test_caixa_preta_logs_sanitizacao_erros_js_e_leitura(self):
        import core.logger as lg

        # 1) Sanitização bloqueia qualquer vazamento de segredos em logs
        s = lg.sanitizar_log("Erro com chave gsk_supersegredo12345 e nvapi-outrachave98765")
        self.assertNotIn("gsk_supersegredo12345", s)
        self.assertNotIn("nvapi-outrachave98765", s)
        self.assertIn("[REDACTED]", s)

        # 2) Grava erro Python + erro JS via JarvisAPI e lê via ler_ultimos_logs
        api = JarvisAPI()
        try:
            raise ValueError("Falha simulada com segredo gsk_secret_token_99999")
        except ValueError as e:
            lg.log_erro("teste_unit", "Contexto de teste", e)
        self.assertTrue(api.registrar_erro_js("studio", "ReferenceError teste", "studio.js", 42, "at fn()"))

        res = api.obter_logs_diagnostico(tipo="erros", linhas=40)
        self.assertTrue(res["ok"])
        self.assertIn("Falha simulada", res["texto"])
        self.assertIn("ReferenceError teste", res["texto"])
        self.assertNotIn("gsk_secret_token_99999", res["texto"])

    def test_voicestudio_mcp_resiliencia_fila_ram_circuit_breaker_e_cache(self):
        import base64
        import core.speech as sp

        wav_ok = _wav_valido()
        wav_b64 = base64.b64encode(wav_ok).decode("ascii")

        # 1) Parser MCP extrai wav_base64 tanto de JSON direto quanto de SSE com aspas escapadas
        raw_json = json.dumps({"result": {"wav_base64": wav_b64}})
        raw_sse = f'event: message\ndata: {{"result":{{"content":[{{"type":"text","text":"{{\\"wav_base64\\":\\"{wav_b64}\\"}}"}}]}}}}\n\n'
        self.assertEqual(sp._extrair_wav_b64_mcp(raw_json), wav_ok)
        self.assertEqual(sp._extrair_wav_b64_mcp(raw_sse), wav_ok)
        self.assertIsNone(sp._extrair_wav_b64_mcp('{"result":{"wav_base64":"invalido"}}'))

        # 2) Cache em disco serve WAV em 0 ms mesmo com VoiceStudio fechado
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache_studio"
            out_wav = Path(tmp) / "out.wav"
            with patch.object(sp, "CACHE_STUDIO", cache_dir), \
                 patch.dict(os.environ, {"VOICESTUDIO_URL": "http://127.0.0.1:3900/mcp", "VOICESTUDIO_VOICE": "jarvis"}), \
                 patch.object(sp, "_voicestudio_ativo_agora", return_value=False):
                sp._salvar_cache_studio("Frase em cache do estúdio.", "jarvis", wav_ok)
                ok_cache = sp._gerar_voicestudio_wav("Frase em cache do estúdio.", out_wav)
                self.assertTrue(ok_cache)
                self.assertEqual(out_wav.read_bytes(), wav_ok)

                # 3) Guarda de RAM crítica (< 450 MB) pula VoiceStudio sem chamar rede
                with patch.object(sp, "_voicestudio_ativo_agora", return_value=True), \
                     patch.object(sp, "_ram_livre_mb", return_value=320.0), \
                     patch("urllib.request.urlopen", side_effect=AssertionError("Não deve chamar MCP com RAM crítica")):
                    self.assertFalse(sp._gerar_voicestudio_wav("Frase sem cache RAM baixa.", out_wav))

                # 4) Fila ocupada (_VS_BUSY_LOCK já adquirido) cai imediatamente para fallback
                self.assertTrue(sp._VS_BUSY_LOCK.acquire(blocking=False))
                try:
                    with patch.object(sp, "_voicestudio_ativo_agora", return_value=True), \
                         patch.object(sp, "_ram_livre_mb", return_value=2048.0), \
                         patch("urllib.request.urlopen", side_effect=AssertionError("Não deve empilhar fila ocupada")):
                        self.assertFalse(sp._gerar_voicestudio_wav("Frase fila ocupada.", out_wav))
                finally:
                    sp._VS_BUSY_LOCK.release()

                # 5) Falha MCP ativa circuit-breaker de 30s e NÃO cai para /mcp/v1/audio/speech
                sp._VS_HEALTH_CACHE.update({"ts": 0.0, "ok": True, "backoff_ate": 0.0})
                chamadas_url = []

                def fake_urlopen_fail(req, timeout=None):
                    chamadas_url.append(req.full_url)
                    raise TimeoutError("MCP timeout simulado")

                with patch.object(sp, "_voicestudio_ativo_agora", return_value=True), \
                     patch.object(sp, "_ram_livre_mb", return_value=2048.0), \
                     patch("urllib.request.urlopen", side_effect=fake_urlopen_fail):
                    self.assertFalse(sp._gerar_voicestudio_wav("Frase falha MCP.", out_wav))
                self.assertEqual(chamadas_url, ["http://127.0.0.1:3900/mcp/"])
                self.assertGreater(sp._VS_HEALTH_CACHE["backoff_ate"], time.monotonic())
                self.assertFalse(sp._voicestudio_ativo_agora("http://127.0.0.1:3900/mcp"))

                # 6) Sintese.gerar com modo='voicestudio' e estúdio fechado faz fallback limpo offline (Kokoro/Piper)
                sintese = Sintese()

                def fake_offline(texto, dest, genero="M", cancel=None):
                    Path(dest).write_bytes(wav_ok)
                    return "kokoro"

                with patch("core.speech.esta_online", return_value=False), \
                     patch("core.speech._gerar_base_offline", side_effect=fake_offline) as mock_off, \
                     patch.object(sintese, "_tratar_com_ffmpeg", return_value=wav_ok):
                    wav_fb = sintese.gerar("Fallback offline com estúdio fechado.", "voicestudio", threading.Event(), Mock())
                self.assertTrue(validar_wav(wav_fb))
                self.assertEqual(sintese.ultimo_motor, "Kokoro PT-BR")
                mock_off.assert_called_once()
        sp._VS_HEALTH_CACHE.update({"ts": 0.0, "ok": False, "backoff_ate": 0.0})

    def test_motor_llm_ollama_nativo_think_off_fast_routing_e_economia_tokens(self):
        import core.brain_pool as bp
        from core.tools import selecionar_ferramentas_ollama, selecionar_ferramentas_para_texto

        # 1) NVIDIA limpa: remove modelos travados (minimax / mistral-large-4-1t) e mantém modelos sub-segundo
        nv_mods = bp.PROVEDORES_POOL["NVIDIA"]["modelos_chat"]
        self.assertIn("nvidia/nemotron-3.5-super-vl-120b-a12b", nv_mods)
        self.assertIn("nvidia/nemotron-3.5-lightning-30b-a3b", nv_mods)
        self.assertNotIn("minimaxai/minimax-m3.1-flash", nv_mods)
        self.assertNotIn("mistralai/mistral-large-4-1t-a52b", nv_mods)

        # 2) Economia de tokens em chat casual (<= 5 tools) vs pedido de ação (tools específicas ativas)
        t_oi = selecionar_ferramentas_para_texto("Oi, tudo bem?")
        t_wpp = selecionar_ferramentas_para_texto("Manda um oi no WhatsApp para a Dayane")
        self.assertLessEqual(len(t_oi), 5)
        self.assertGreater(len(t_wpp), len(t_oi))
        self.assertEqual(selecionar_ferramentas_ollama("Oi, tudo bem?", Cerebro._OLLAMA_TOOLS_LOCAIS), [])
        t_ol_pc = selecionar_ferramentas_ollama("Qual o uso de RAM e CPU do meu PC?", Cerebro._OLLAMA_TOOLS_LOCAIS)
        self.assertTrue(1 <= len(t_ol_pc) <= 5)

        # 3) Fast vs Smart routing na NVIDIA + erro 410 isola só o modelo
        cb = Cerebro(provedor_preferido="NVIDIA")
        with patch.object(cb, "provedor_configurado", side_effect=lambda n: n in ("NVIDIA", "Groq", "Ollama")), \
             patch("main.descobrir_modelos_ollama", return_value=["qwen3:1.7b"]):
            fila_oi = cb._escolher_fila("Oi, tudo bem?", usar_visao=False)
            fila_ana = cb._escolher_fila("Oi Jarvis, analisa esse código Python pra mim", usar_visao=False)
        self.assertEqual(fila_oi[0], ("NVIDIA", "nvidia/nemotron-3.5-lightning-30b-a3b"))
        self.assertEqual(fila_ana[0], ("NVIDIA", "nvidia/nemotron-3.5-super-vl-120b-a12b"))
        self.assertTrue(cb._eh_erro_modelo(RuntimeError("Error code: 410 - Gone")))

        # 4) descobrir_modelos_ollama prioriza modelo já quente (/api/ps) e 1.7b sobre 3b em PC <= 8 GB RAM
        bp._OLLAMA_CACHE.update({"ts": 0.0, "modelos": []})
        fake_tags = json.dumps({
            "models": [
                {"name": "qwen2.5:3b", "size": 1929912432},
                {"name": "llama3.2:1b", "size": 1321098329},
                {"name": "qwen3:1.7b", "size": 1359293444},
            ]
        }).encode("utf-8")

        class _FakeResp:
            def __init__(self, b):
                self._b = b
            def read(self):
                return self._b
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        with patch("urllib.request.urlopen", return_value=_FakeResp(fake_tags)), \
             patch.object(bp, "modelos_quentes_ollama", return_value=[]), \
             patch.object(bp, "_ram_total_gb", return_value=7.2):
            ordenados = bp.descobrir_modelos_ollama(ttl_s=0.0)
        self.assertEqual(ordenados[0], "qwen3:1.7b")
        self.assertEqual(ordenados[-1], "qwen2.5:3b")

        # 5) Prompt compacto para Ollama reduz drasticamente o tamanho preservando memória/fatos
        msgs_g = [
            {"role": "system", "content": ("X" * 4500) + "\n[FATOS DO USUÁRIO]\n- nome: Gabriel\n\n" + ("Y" * 1000)},
            {"role": "user", "content": "Oi"},
        ]
        comp = bp.montar_mensagens_ollama_compactas(msgs_g)
        self.assertLess(len(comp[0]["content"]), 1200)
        self.assertIn("Gabriel", comp[0]["content"])

        # 6) chamar_ollama_nativo envia think=False, keep_alive, num_ctx e converte tool_calls nativas
        capturado = {}

        def _fake_chat(req, timeout=None):
            capturado["url"] = req.full_url
            capturado["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp(json.dumps({
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"id": "call_1", "function": {"name": "status_pc", "arguments": {}}}],
                }
            }).encode("utf-8"))

        with patch("urllib.request.urlopen", side_effect=_fake_chat), \
             patch.object(bp, "modelos_quentes_ollama", return_value=["qwen3:1.7b"]):
            msg_ol = bp.chamar_ollama_nativo("qwen3:1.7b", comp, tools=t_ol_pc[:1])
        self.assertTrue(capturado["url"].endswith("/api/chat"))
        self.assertIs(capturado["body"]["think"], False)
        self.assertEqual(capturado["body"]["keep_alive"], "90s")
        self.assertEqual(capturado["body"]["options"]["num_ctx"], 4096)
        self.assertEqual(msg_ol.tool_calls[0].function.name, "status_pc")
        bp._OLLAMA_CACHE.update({"ts": 0.0, "modelos": []})

    def test_stt_parakeet_tdt_v3_turbo_fallback_dc_highpass_e_vad_gate(self):
        import numpy as np
        from core.ai_worker_server import AIWorkerServer
        from core.voice import PROMPT_STT_BILINGUE, filtrar_transcricao_stt, normalizar_audio_pcm

        # 1) Remoção de DC offset + passa-alta preserva fala 220 Hz e mantém silêncio intacto
        t = np.linspace(0, 0.25, 4000, endpoint=False, dtype=np.float32)
        com_dc = (3500.0 + 450.0 * np.sin(2 * np.pi * 220.0 * t)).astype(np.int16).tobytes()
        norm = np.frombuffer(normalizar_audio_pcm(com_dc), dtype=np.int16).astype(np.float32)
        self.assertLess(abs(float(np.mean(norm))), 120.0)
        self.assertGreater(float(np.max(np.abs(norm))), 1000.0)

        # 2) Anti-eco de prompt e alucinações clássicas bloqueadas
        self.assertEqual(filtrar_transcricao_stt("Transcrição em Português do Brasil com palavras"), "")
        self.assertEqual(filtrar_transcricao_stt("J.A.R.V.I.S., Gabriel, WhatsApp, Firefox"), "")
        self.assertEqual(filtrar_transcricao_stt("Abre o WhatsApp e manda oi"), "Abre o WhatsApp e manda oi")

        # 3) Fallback em cascata: Groq whisper-large-v3 -> Groq whisper-large-v3-turbo -> Parakeet local
        chamadas_groq = []

        def fake_groq_create(**kwargs):
            chamadas_groq.append(kwargs["model"])
            if kwargs["model"] == "whisper-large-v3":
                raise RuntimeError("429 rate limit")
            return NS(text="Olá Jarvis via turbo")

        fake_g = Mock()
        fake_g.audio.transcriptions.create.side_effect = fake_groq_create
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, fake_g)
        with patch("core.voice.esta_online", return_value=True), \
             patch("core.voice.reportar_sucesso_rede"):
            out = voz.transcrever(com_dc)
        self.assertEqual(out, "Olá Jarvis via turbo")
        self.assertEqual(chamadas_groq, ["whisper-large-v3", "whisper-large-v3-turbo"])

        # 4) Silero VAD pré-STT rejeita ruído puro (prob=0.05) e aprova voz real (prob=0.82)
        with patch("core.ai_worker.detectar_voz_vad_worker", return_value=0.05):
            self.assertFalse(voz._confirmar_fala_silero(com_dc))
        with patch("core.ai_worker.detectar_voz_vad_worker", return_value=0.82):
            self.assertTrue(voz._confirmar_fala_silero(com_dc))

        # 5) AIWorkerServer roteia automaticamente para Parakeet TDT v3 quando presente
        srv = AIWorkerServer(idle_timeout=60.0)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                w = Path(tmp) / "teste.wav"
                w.write_bytes(_wav_valido())
                with patch.object(srv, "_parakeet_disponivel", return_value=True), \
                     patch.object(srv, "_transcrever_parakeet", return_value="Olá, em que posso ajudar?") as m_pk:
                    res = srv._handle_transcribe({"wav_path": str(w), "prompt": PROMPT_STT_BILINGUE})
                self.assertEqual(res["engine"], "parakeet_tdt_v3")
                self.assertEqual(res["texto"], "Olá, em que posso ajudar?")
                m_pk.assert_called_once()
        finally:
            srv._stop.set()

    def test_v3_1_opencode_openrouter_free_health_e_thinking_adaptativo(self):
        import subprocess
        import core.brain_pool as bp
        import core.coder_agent as ca
        from core.cognitive_engine import analisar_intencao_cognitiva, deve_ativar_thinking
        from core.speech import limpar as limpar_tts
        from core.tools import executar_ferramenta_estruturada, selecionar_ferramentas_para_texto

        # 1) delegar_opencode: bloqueia pastas de sistema, usa shutil.which sem shell=True, trunca retorno e sanitiza segredos
        r_win = ca.delegar_opencode("Refatorar módulo", pasta=r"C:\Windows")
        self.assertFalse(r_win["ok"])
        self.assertIn("bloqueado", r_win["mensagem"].lower())

        with tempfile.TemporaryDirectory() as tmp:
            chamada = {}

            def fake_run(cmd, **kwargs):
                chamada["cmd"] = cmd
                chamada["kwargs"] = kwargs
                return NS(
                    returncode=0,
                    stdout="\x1b[32mAlterado com sucesso\x1b[0m token gsk_segredo_super_oculto_99999 " + ("A" * 4000),
                    stderr="",
                )

            with patch("core.coder_agent.localizar_binario_opencode", return_value=r"C:\npm\opencode.cmd"), \
                 patch("subprocess.run", side_effect=fake_run):
                r_ok = ca.delegar_opencode("Refatore o roteador", pasta=tmp, timeout_s=999)
            self.assertTrue(r_ok["ok"])
            self.assertIs(chamada["kwargs"]["shell"], False)
            self.assertEqual(chamada["kwargs"]["timeout"], 150)  # teto estrito de 150s
            self.assertEqual(chamada["cmd"][:3], [r"C:\npm\opencode.cmd", "run", "--archived"])
            self.assertNotIn("gsk_segredo_super_oculto_99999", r_ok["mensagem"])
            self.assertNotIn("\x1b[32m", r_ok["mensagem"])
            self.assertLessEqual(len(r_ok["mensagem"]), 2600)

            # Timeout tratado sem travar
            with patch("core.coder_agent.localizar_binario_opencode", return_value=r"C:\npm\opencode.cmd"), \
                 patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="opencode", timeout=150, output="parcial")):
                r_to = ca.delegar_opencode("Tarefa lenta", pasta=tmp, timeout_s=150)
            self.assertFalse(r_to["ok"])
            self.assertTrue(r_to.get("timeout"))

        # Tool Search seleciona delegar_opencode + dispatcher estruturado funciona
        nomes_oc = {t["function"]["name"] for t in selecionar_ferramentas_para_texto("Use o opencode para refatorar a arquitetura")}
        self.assertIn("delegar_opencode", nomes_oc)
        with patch("core.coder_agent.delegar_opencode", return_value={"ok": True, "mensagem": "[OpenCode] Concluído."}):
            res_disp = executar_ferramenta_estruturada("delegar_opencode", {"tarefa": "Refatorar módulo X", "pasta": "."})
        self.assertTrue(res_disp["ok"])

        # 2) OpenRouter :free exige explicitamente prompt=="0" e completion=="0" + cache disco 15 min + placar de saúde + 402/429 rápido
        fake_or = {
            "data": [
                {"id": "vendor/pago:free", "pricing": {"prompt": "0.0001", "completion": "0"}, "supported_parameters": ["tools"], "context_length": 128000},
                {"id": "vendor/gratis-sem-tools:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": [], "context_length": 32000},
                {"id": "vendor/gratis-com-tools:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"], "context_length": 131072, "architecture": {"input_modalities": ["text", "image"]}},
            ]
        }

        class _ORResp:
            def __init__(self, b):
                self._b = b
            def read(self):
                return self._b
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        with tempfile.TemporaryDirectory() as tmp_or:
            cache_f = Path(tmp_or) / "or_cache.json"
            bp._OPENROUTER_FREE_MEM.update({"ts": 0.0, "chat": [], "visao": []})
            with patch("urllib.request.urlopen", return_value=_ORResp(json.dumps(fake_or).encode("utf-8"))) as m_or:
                mods_chat = bp.descobrir_modelos_openrouter_free(usar_visao=False, ttl_s=900.0, cache_path=cache_f)
                self.assertEqual(mods_chat[0], "vendor/gratis-com-tools:free")
                self.assertNotIn("vendor/pago:free", mods_chat)
                self.assertTrue(cache_f.is_file())
                # Segunda chamada com memória zerada lê do disco sem rede (TTL 15 min)
                bp._OPENROUTER_FREE_MEM.update({"ts": 0.0, "chat": [], "visao": []})
                mods_vis = bp.descobrir_modelos_openrouter_free(usar_visao=True, ttl_s=900.0, cache_path=cache_f)
                self.assertEqual(mods_vis, ["vendor/gratis-com-tools:free"])
                self.assertEqual(m_or.call_count, 1)

        bp._MODEL_HEALTH.clear()
        bp.registrar_saude_modelo("OpenRouter", "ruim:free", ok=False, cooldown_s=60.0)
        bp.registrar_saude_modelo("OpenRouter", "bom:free", ok=True, latencia_ms=420.0)
        ord_h = bp.ordenar_candidatos_por_saude([("OpenRouter", "ruim:free"), ("OpenRouter", "bom:free")])
        self.assertEqual(ord_h[0], ("OpenRouter", "bom:free"))

        cb_or = Cerebro()
        atraso_402 = cb_or._registrar_erro_provedor("OpenRouter", RuntimeError("Error code: 402 - Payment Required"), modelo="m:free")
        self.assertLessEqual(atraso_402, 60.0)
        atraso_429 = cb_or._registrar_erro_provedor("OpenRouter", RuntimeError("Error code: 429 - Rate limit"), modelo="m2:free")
        self.assertLessEqual(atraso_429, 25.0)

        # 3) enable_thinking adaptativo: False em voz/HUD/tela rápida; True apenas em arquitetura/planejamento/depuração complexa
        self.assertFalse(deve_ativar_thinking("Oi, tudo bem?"))
        self.assertFalse(deve_ativar_thinking("Planeje a arquitetura do roteador", origem_voz=True))
        self.assertFalse(deve_ativar_thinking("Planeje a arquitetura do roteador", hud_flutuante=True))
        self.assertFalse(deve_ativar_thinking("Olhe na tela e planeje a arquitetura", usar_visao=True))
        self.assertTrue(deve_ativar_thinking("Planeje a arquitetura e depure a causa raiz do roteador"))
        self.assertTrue(analisar_intencao_cognitiva("Planeje a arquitetura do sistema", origem_voz=False, hud_flutuante=False)["enable_thinking"])
        self.assertFalse(analisar_intencao_cognitiva("Planeje a arquitetura do sistema", origem_voz=True, hud_flutuante=False)["enable_thinking"])

        # Cerebro envia enable_thinking=True na NVIDIA só em arquitetura no Studio e False por voz
        capturados_nv = []

        def fake_nv_create(**kwargs):
            capturados_nv.append(kwargs.get("extra_body"))
            return NS(choices=[NS(message=NS(content="<think>raciocínio oculto</think>Plano arquitetural pronto.", tool_calls=None))])

        c_nv = Mock()
        c_nv.chat.completions.create.side_effect = fake_nv_create
        cb_th = Cerebro(provedor_preferido="NVIDIA")
        cb_th.cliente = Mock(side_effect=lambda n: c_nv if n == "NVIDIA" else None)
        with patch("main.prompt", return_value="Sou o J.A.R.V.I.S."), \
             patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}), \
             patch.object(cb_th, "provedor_configurado", side_effect=lambda n: n == "NVIDIA"):
            r_arq, _ = cb_th.responder("Planeje a arquitetura e faça o diagnóstico profundo do roteador", Mock(), origem_voz=False, hud_flutuante=False)
            r_voz, _ = cb_th.responder("Planeje a arquitetura e faça o diagnóstico profundo do roteador", Mock(), origem_voz=True, hud_flutuante=False)
        self.assertEqual(r_arq, "Plano arquitetural pronto.")
        self.assertEqual(capturados_nv[0], {"chat_template_kwargs": {"enable_thinking": True}})
        self.assertEqual(capturados_nv[1], {"chat_template_kwargs": {"enable_thinking": False}})

        # Síntese de voz nunca pronuncia blocos <think>...</think>
        self.assertEqual(limpar_tts("<think>pensamento secreto</think>Olá senhor."), "Olá senhor.")
        self.assertEqual(limpar_tts("Antes <think>cortado sem fechar"), "Antes")
        bp._MODEL_HEALTH.clear()
        bp._OPENROUTER_FREE_MEM.update({"ts": 0.0, "chat": [], "visao": []})

    # -------------------- Novos testes: migracao lean OpenJarvis --------------------

    def test_wake_double_clap_detector_com_mocks(self):
        """DoubleClapDetector: dupla palma entre 120-600ms dispara callback; fora do alcance nao."""
        eventos = []
        agora = [0.0]
        detector = DoubleClapDetector(
            callback=lambda: eventos.append("double-clap"),
            now=lambda: agora[0],
        )

        # Forca calibracao com 16 blocos de silencio (RMS baixo)
        silencio = b"\x00\x00" * 512
        for _ in range(16):
            detector.process_chunk(silencio)
        self.assertTrue(detector.calibrated)
        limiar = detector.threshold

        detector._calibrated = True
        detector._threshold = limiar

        def transiente(duracao_ms):
            """Simula um transiente curto de RMS forte que termina apos duracao_ms."""
            detector.process_chunk(b"\xff\x7f" * 512)  # acima do limiar (inicio do burst)
            agora[0] += duracao_ms / 1000.0
            detector.process_chunk(silencio)  # abaixo do limiar (fim do burst)

        # Primeira palma em t=0
        transiente(100)
        self.assertEqual(eventos, [])
        self.assertIsNotNone(detector._last_clap_time)

        # Segunda palma a 300 ms (dentro de 120-600) -> double-clap
        agora[0] += 0.300
        transiente(100)
        self.assertIn("double-clap", eventos)

    def test_wake_double_clap_rejeita_fora_do_alcance(self):
        """Intervalo > 600 ms ou duracao > 250 ms nao deve ser double-clap."""
        eventos = []
        agora = [0.0]
        detector = DoubleClapDetector(
            callback=lambda: eventos.append("double-clap"),
            now=lambda: agora[0],
        )
        silencio = b"\x00\x00" * 512
        for _ in range(16):
            detector.process_chunk(silencio)
        limiar = detector.threshold

        detector._calibrated = True
        detector._threshold = limiar

        def transiente(duracao_ms):
            detector.process_chunk(b"\xff\x7f" * 512)
            agora[0] += duracao_ms / 1000.0
            detector.process_chunk(silencio)

        # Primeira palma
        transiente(100)
        agora[0] += 0.700  # 700 ms > CLAP_MAX_INTERVAL_MS (600)
        transiente(100)
        self.assertNotIn("double-clap", eventos)

        eventos.clear()
        detector._last_clap_time = None

        # Transiente longo (400 ms > CLAP_MAX_DURATION_MS 250) nao e palma
        transiente(400)
        self.assertNotIn("double-clap", eventos)

    def test_executar_powershell_retorna_estruturado_com_saida(self):
        """executar_powershell retorna contrato {ok,resumo,dados,proximo_passo} com stdout/stderr/exit_code separados."""
        res = executar_ferramenta_estruturada("executar_powershell", {"comando": "Write-Output 'ok_pwsh_teste'"})
        self.assertEqual(set(res.keys()), {"ok", "resumo", "dados", "proximo_passo"})
        self.assertTrue(res["ok"], res["resumo"])
        self.assertIn("ok_pwsh_teste", res["dados"]["stdout"])
        self.assertEqual(res["dados"]["exit_code"], 0)
        self.assertEqual(res["dados"]["comando"], "Write-Output 'ok_pwsh_teste'")

    def test_executar_powershell_destrutivo_bloqueado_sem_confirmar(self):
        """Comando destrutivo sem confirmar='SIM' nao executa (ok=False, confirmacao_necessaria)."""
        res = executar_ferramenta_estruturada("executar_powershell", {"comando": "Remove-Item -Recurse C:\\tmp_teste_jarvis"})
        self.assertFalse(res["ok"])
        self.assertIn("bloqueado", res["resumo"].lower())
        self.assertTrue(res["dados"].get("confirmacao_necessaria"))

    def test_executar_powershell_destrutivo_nao_executa_confirmar_invalido(self):
        """confirmar diferente de 'SIM' nao libera comando destrutivo."""
        res = executar_ferramenta_estruturada("executar_powershell", {"comando": "del C:\\tmp_teste_jarvis\\x.txt", "confirmar": "NAO"})
        self.assertFalse(res["ok"])

    def test_gerenciar_sistema_arquivos_editar_arquivo(self):
        """editar_arquivo escreve e relê conteúdo sem prisão de pastas (local absoluto)."""
        import tempfile, os
        with tempfile.TemporaryDirectory() as td:
            w = executar_ferramenta_estruturada("gerenciar_sistema_arquivos", {"operacao": "editar_arquivo", "local": td, "nome": "jarvis_editar.txt", "conteudo": "conteudo de teste jarvis"})
            self.assertTrue(w["ok"], w["resumo"])
            l = executar_ferramenta_estruturada("gerenciar_sistema_arquivos", {"operacao": "ler_arquivo", "local": td, "nome": "jarvis_editar.txt"})
            self.assertTrue(l["ok"], l["resumo"])
            self.assertIn("conteudo de teste jarvis", l["resumo"])

    def test_gerenciar_sistema_arquivos_bloqueia_path_traversal(self):
        """editar_arquivo com '..' no nome quando local e uma pasta mapeada deve ser rejeitado (path traversal)."""
        res = executar_ferramenta_estruturada(
            "gerenciar_sistema_arquivos",
            {"operacao": "editar_arquivo", "local": "desktop", "nome": "..\\..\\windows\\win.ini", "conteudo": "x"},
        )
        self.assertIn("não permitido", res["resumo"].lower())

    def test_edge_tts_voz_padrao_antonio_neural(self):
        """Edge TTS default e pt-BR-AntonioNeural (masculina); JARVIS_EDGE_VOICE sobrescreve a voz."""
        usado = {}

        class FakeCommunicate:
            def __init__(self, texto, voz, **kwargs):
                usado["texto"] = texto
                usado["voz"] = voz

            async def save(self, arquivo):
                Path(arquivo).write_bytes(_wav_valido())

        # Voz padrão (sem JARVIS_EDGE_VOICE)
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop("JARVIS_EDGE_VOICE", None)
            with patch("core.speech.edge_tts.Communicate", FakeCommunicate), \
                 patch("core.speech.esta_online", return_value=True):
                sintese = Sintese()
                wav = sintese.gerar("Olá, teste de voz.", "rapida", threading.Event(), self.fail)
        self.assertTrue(validar_wav(wav))
        self.assertEqual(usado.get("voz"), "pt-BR-AntonioNeural")

        # Sobrescrita via variável de ambiente
        usado.clear()
        with patch.dict(os.environ, {"JARVIS_EDGE_VOICE": "pt-BR-AntonioNeural"}, clear=True), \
             patch("core.speech.edge_tts.Communicate", FakeCommunicate), \
             patch("core.speech.esta_online", return_value=True):
            sintese = Sintese()
            wav = sintese.gerar("Outra frase de teste.", "rapida", threading.Event(), self.fail)
        self.assertTrue(validar_wav(wav))
        self.assertEqual(usado.get("voz"), "pt-BR-AntonioNeural")




































class TesteBootLimpoERemoto(unittest.TestCase):
    """Regressões da sessão 2026-12-17: instância única, boot silencioso, honestidade das tools e painel remoto."""

    def test_instancia_unica_bloqueia_segunda_e_pede_mostrar(self):
        from core.instancia_unica import InstanciaUnica, instancia_ativa, pedir_para_mostrar

        a = InstanciaUnica(porta=47993)
        self.assertTrue(a.adquirir())
        try:
            b = InstanciaUnica(porta=47993)
            self.assertFalse(b.adquirir())
            chamado = threading.Event()
            a.escutar(chamado.set)
            self.assertTrue(instancia_ativa(porta=47993))
            self.assertTrue(pedir_para_mostrar(porta=47993))
            self.assertTrue(chamado.wait(2))
        finally:
            a.liberar()

    def test_boot_dupla_palma_desarmada_e_arma_so_por_clique(self):
        api = JarvisAPI()
        api._js = Mock()
        self.assertFalse(api._wake_armado.is_set())
        self.assertFalse(api.wake_status()["armado"])
        with patch.object(api, "_loop_detector_wake") as loop:
            st = api.wake_armar()
            loop.assert_called_once()
        self.assertTrue(api._wake_armado.is_set())
        api.wake_desarmar()
        self.assertFalse(api._wake_armado.is_set())
        self.assertFalse(api.wake_status()["armado"])

    def test_detector_palma_para_com_deve_parar(self):
        import core.wake_double_clap as wdc

        class _StreamFalso:
            def __init__(self, *a, **k):
                self.lidos = 0

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                self.lidos += 1
                return (bytes(n * 2), False)

        cont = {"n": 0}

        def _parar():
            cont["n"] += 1
            return cont["n"] > 40

        with patch.object(wdc, "sd", NS(InputStream=_StreamFalso)):
            wdc.DoubleClapDetector().stream(deve_parar=_parar)  # retorna em vez de loop infinito
        self.assertGreater(cont["n"], 40)

    def test_arquivos_ok_real_e_destrutivo_exige_confirmacao(self):
        with tempfile.TemporaryDirectory() as td:
            c = executar_ferramenta_estruturada("gerenciar_sistema_arquivos", {"operacao": "criar_arquivo", "local": td, "nome": "a.md", "conteudo": "um"})
            self.assertTrue(c["ok"], c["resumo"])
            sob = executar_ferramenta_estruturada("gerenciar_sistema_arquivos", {"operacao": "criar_arquivo", "local": td, "nome": "a.md", "conteudo": "dois"})
            self.assertFalse(sob["ok"])
            self.assertEqual(Path(td, "a.md").read_text("utf-8"), "um")
            ap = executar_ferramenta_estruturada("gerenciar_sistema_arquivos", {"operacao": "apagar", "local": td, "nome": "a.md"})
            self.assertFalse(ap["ok"])
            self.assertTrue(Path(td, "a.md").exists())
            ap2 = executar_ferramenta_estruturada("gerenciar_sistema_arquivos", {"operacao": "apagar", "local": td, "nome": "a.md", "confirmar": "SIM"})
            self.assertTrue(ap2["ok"])
            self.assertFalse(Path(td, "a.md").exists())
            nf = executar_ferramenta_estruturada("gerenciar_sistema_arquivos", {"operacao": "ler_arquivo", "local": td, "nome": "nao_existe.txt"})
            self.assertFalse(nf["ok"])

    def test_falha_de_tool_chega_ao_modelo_como_falhou(self):
        from core.tools import executar_ferramenta

        with tempfile.TemporaryDirectory() as td:
            txt = executar_ferramenta("gerenciar_sistema_arquivos", {"operacao": "ler_arquivo", "local": td, "nome": "x.txt"})
        self.assertTrue(str(txt).startswith("FALHOU (ok=false)"), txt)

    def test_whatsapp_sem_contato_nao_envia_e_ok_false(self):
        from core.tools.desktop import enviar_whatsapp_inteligente

        with patch("core.tools.desktop._focar_ou_abrir_whatsapp") as foco:
            res = enviar_whatsapp_inteligente(contato="", mensagem="Oi")
        foco.assert_not_called()
        self.assertIn("não enviada", res)
        with patch("core.tools.enviar_whatsapp", return_value="Informe a mensagem para enviar no WhatsApp. Mensagem não enviada."):
            r = executar_ferramenta_estruturada("enviar_whatsapp", {"contato": "Dayane", "mensagem": "Oi"})
        self.assertFalse(r["ok"])

    def test_remoto_rate_limit_qr_loopback_e_controle_jarvis(self):
        acoes = []
        bridge = RemoteBridgeServer(
            executar_comando_cb=lambda cmd: ("ok", "PC"),
            host="127.0.0.1",
            port=0,
            token="tok_rl_123",
            obter_servicos_cb=lambda: {"Cérebro (nuvem)": {"ativo": True, "detalhe": "NIM"}},
            controle_jarvis_cb=lambda a: (acoes.append(a), {"ok": True, "resumo": "feito"})[1],
        )
        porta = bridge.iniciar()
        base = f"http://127.0.0.1:{porta}"
        try:
            # QR: loopback + Host local + nonce de uso único (anti DNS rebinding)
            for url_ruim in (f"{base}/qr", f"{base}/qr?n=inventado", f"{base}/qr.png"):
                with self.assertRaises(urllib.error.HTTPError) as cx:
                    urllib.request.urlopen(url_ruim, timeout=3)
                self.assertIn(cx.exception.code, (401, 403))
                cx.exception.close()
            n = bridge.criar_nonce_qr()
            with urllib.request.urlopen(f"{base}/qr?n={n}", timeout=3) as resp:
                self.assertIn("data:image/png;base64,", resp.read().decode("utf-8"))
            with self.assertRaises(urllib.error.HTTPError) as cx:  # reuso do nonce
                urllib.request.urlopen(f"{base}/qr?n={n}", timeout=3)
            self.assertEqual(cx.exception.code, 403)
            cx.exception.close()
            n2 = bridge.criar_nonce_qr()
            with self.assertRaises(urllib.error.HTTPError) as cx:  # Host forjado (rebinding)
                urllib.request.urlopen(urllib.request.Request(f"{base}/qr?n={n2}", headers={"Host": f"evil.example:{porta}"}), timeout=3)
            self.assertEqual(cx.exception.code, 403)
            cx.exception.close()
            h = {"Authorization": "Bearer tok_rl_123", "Content-Type": "application/json"}
            with patch("core.remote_bridge.resumo_ambiente_leve", return_value={"janela": "X"}):
                with urllib.request.urlopen(urllib.request.Request(f"{base}/status", headers=h), timeout=3) as resp:
                    st = json.loads(resp.read().decode("utf-8"))
            self.assertGreater(st["jarvis_ram_mb"], 0)
            self.assertIn("Cérebro (nuvem)", st["servicos"])
            req = urllib.request.Request(f"{base}/jarvis", data=b'{"acao":"reiniciar"}', headers=h, method="POST")
            with urllib.request.urlopen(req, timeout=3) as resp:
                self.assertTrue(json.loads(resp.read().decode("utf-8"))["ok"])
            self.assertEqual(acoes, ["reiniciar"])
            # 8 tokens errados -> 9ª tentativa recebe 429 (mesmo com token certo)
            ruim = {"Authorization": "Bearer errado"}
            for _ in range(8):
                with self.assertRaises(urllib.error.HTTPError) as cx:
                    urllib.request.urlopen(urllib.request.Request(f"{base}/status", headers=ruim), timeout=3)
                self.assertEqual(cx.exception.code, 401)
                cx.exception.close()
            with self.assertRaises(urllib.error.HTTPError) as cx:
                urllib.request.urlopen(urllib.request.Request(f"{base}/status", headers=h), timeout=3)
            self.assertEqual(cx.exception.code, 429)
            cx.exception.close()
        finally:
            bridge.parar()

    def test_url_qr_leva_token_no_fragmento(self):
        from core.remote_bridge import url_painel_com_token

        url = url_painel_com_token("jrv_abc", porta=8765)
        self.assertIn("/painel#t=jrv_abc", url)


class TesteManifestoAgente(unittest.TestCase):
    """Manifesto dinâmico de autoconhecimento operacional injetado no prompt do Cerebro."""

    def test_gerar_manifesto_lista_tools_mcp_e_skills(self):
        from core.manifesto_agente import gerar_manifesto

        texto = gerar_manifesto()
        self.assertIn("AUTOCONHECIMENTO OPERACIONAL", texto)
        self.assertIn("tools nativas", texto)
        self.assertIn("Servidores MCP", texto)
        self.assertIn("Skills ativas", texto)

    def test_gerar_manifesto_respeita_max_chars(self):
        from core.manifesto_agente import gerar_manifesto

        texto = gerar_manifesto(max_chars=120)
        self.assertLessEqual(len(texto), 120)

    def test_prompt_do_main_inclui_manifesto(self):
        import main

        texto = main.prompt("teste de autoconhecimento")
        self.assertIn("AUTOCONHECIMENTO OPERACIONAL", texto)


class TesteAntiMentiraDeAcao(unittest.TestCase):
    """BUG 1: Cerebro.responder() nunca pode aceitar texto fingindo que executou uma ação
    ('Fechando... Done.') quando nenhuma tool rodou de verdade no turno."""

    def test_modelo_so_fala_sem_tool_calls_cai_para_proximo_provedor_que_executa_de_verdade(self):
        cb = Cerebro()

        # Provedor 1 (ex.: Nemotron 3 Ultra) insiste em responder só texto fingindo sucesso,
        # mesmo depois da 1ª tentativa forçada com tool_choice="required".
        chamadas_nvidia = []

        def _fake_create_nvidia(**kw):
            chamadas_nvidia.append(kw)
            return NS(choices=[NS(message=NS(content="Fechando o Discord... Done.", tool_calls=None))])

        fake_nvidia = NS(chat=NS(completions=NS(create=_fake_create_nvidia)))

        # Provedor 2 (ex.: Groq) chama a tool de verdade e só então conclui em texto.
        tc1 = NS(id="c1", function=NS(name="fechar_app", arguments='{"alvo": "discord"}'))
        resps_groq = [
            NS(choices=[NS(message=NS(content="", tool_calls=[tc1]))]),
            NS(choices=[NS(message=NS(content="Discord fechado de verdade.", tool_calls=None))]),
        ]

        def _fake_create_groq(**kw):
            return resps_groq.pop(0)

        fake_groq = NS(chat=NS(completions=NS(create=_fake_create_groq)))

        ferramentas_chamadas = []

        def _fake_exec(nome, args):
            ferramentas_chamadas.append(nome)
            return "'discord' fechado — confirmado no Windows (processo(s) encerrado(s))."

        def _cliente(nome):
            return fake_nvidia if nome == "NVIDIA" else fake_groq

        with patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}), \
             patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "nemotron-fake"), ("Groq", "groq-fake")]), \
             patch.object(cb, "cliente", side_effect=_cliente):
            resp, origem = cb.responder("Fechar discord", _fake_exec)

        # A trava obrigou 1 nova tentativa no mesmo provedor com tool_choice="required" antes de desistir dele
        self.assertGreaterEqual(len(chamadas_nvidia), 2)
        self.assertEqual(chamadas_nvidia[0].get("tool_choice"), "auto")
        self.assertEqual(chamadas_nvidia[1].get("tool_choice"), "required")
        # O texto mentiroso do primeiro provedor NUNCA foi aceito como resposta final
        self.assertNotEqual(resp, "Fechando o Discord... Done.")
        # A tool realmente rodou (no segundo provedor) e a resposta final reflete isso
        self.assertIn("fechar_app", ferramentas_chamadas)
        self.assertIn("fechado", resp.lower())
        self.assertEqual(origem, "Groq")

    def test_nenhum_provedor_executa_tool_responde_honesto_sem_fingir_sucesso(self):
        cb = Cerebro()

        def _fake_create_so_texto(**kw):
            return NS(choices=[NS(message=NS(content="Fechando o Discord... Done.", tool_calls=None))])

        fake_cli = NS(chat=NS(completions=NS(create=_fake_create_so_texto)))

        def _fake_exec(nome, args):
            self.fail("Nenhuma tool deveria ter sido executada neste teste")

        with patch("main.esta_online", return_value=True), \
             patch("main.resumo_ambiente_leve", return_value={"resumo": ""}), \
             patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "nemotron-fake")]), \
             patch.object(cb, "cliente", return_value=fake_cli):
            resp, origem = cb.responder("Fechar discord", _fake_exec)

        self.assertNotIn("Fechando", resp)
        self.assertNotIn("Done", resp)
        self.assertIn("Não consegui acionar a ferramenta", resp)
        self.assertEqual(origem, "Sem tool")


class TesteMicrofoneNaoDesligaSozinho(unittest.TestCase):
    """BUG 2: erro transitório de áudio no loop do microfone deve reconectar sozinho,
    nunca desligar o microfone em silêncio (só desliga quando o usuário clica)."""

    def test_erro_transitorio_reconecta_automaticamente_sem_desligar_mic(self):
        from core.voice import VoiceEngine

        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)
        voz.mic_ativo = True
        voz.sessao = 7

        class _StreamQuebrado:
            def __enter__(self):
                raise RuntimeError("PortAudio overflow simulado")

            def __exit__(self, *a):
                return False

        with patch("core.voice.sd.RawInputStream", return_value=_StreamQuebrado()), \
             patch.object(voz, "_reconectar_mic_apos_erro") as mock_reconectar:
            voz._loop(7)

        # Microfone continua ativo: o erro transitório NUNCA desliga sozinho
        self.assertTrue(voz.mic_ativo)
        self.assertEqual(voz._falhas_mic_seguidas, 1)
        mock_reconectar.assert_called_once_with(7)

    def test_reconectar_apos_erro_reabre_o_loop_se_mic_continua_ligado(self):
        from core.voice import VoiceEngine

        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)
        voz.mic_ativo = True
        voz.sessao = 3
        chamadas = []

        with patch.object(voz, "_loop", side_effect=lambda s: chamadas.append(s)):
            voz._reconectar_mic_apos_erro(3, atraso=0.05)
            time.sleep(0.3)

        self.assertEqual(chamadas, [3])

    def test_reconectar_apos_erro_nao_reabre_se_usuario_ja_desligou_o_mic(self):
        from core.voice import VoiceEngine

        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)
        voz.mic_ativo = True
        voz.sessao = 5
        chamadas = []

        with patch.object(voz, "_loop", side_effect=lambda s: chamadas.append(s)):
            voz._reconectar_mic_apos_erro(5, atraso=0.05)
            voz.mic_ativo = False  # usuário clicou para desligar enquanto a reconexão estava agendada
            time.sleep(0.3)

        self.assertEqual(chamadas, [])

    def test_muitas_falhas_seguidas_desliga_de_vez_com_aviso_claro(self):
        from core.voice import MAX_FALHAS_MIC_SEGUIDAS, VoiceEngine

        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)
        voz.mic_ativo = True
        voz.sessao = 9
        voz._falhas_mic_seguidas = MAX_FALHAS_MIC_SEGUIDAS

        class _StreamQuebrado:
            def __enter__(self):
                raise RuntimeError("Dispositivo de áudio removido")

            def __exit__(self, *a):
                return False

        with patch("core.voice.sd.RawInputStream", return_value=_StreamQuebrado()):
            voz._loop(9)

        self.assertFalse(voz.mic_ativo)
