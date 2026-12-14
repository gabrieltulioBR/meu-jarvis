import io
import os
import tempfile
import threading
import time
import unittest
import wave
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from PIL import Image

from core.commands import direto
from core.kokoro_tts import gerar_kokoro_wav, resetar_estado_kokoro
from core.overlay import (
    AC_SRC_ALPHA,
    CLICK_THROUGH_FLAGS,
    GWL_EXSTYLE,
    JarvisOverlay,
    ULW_ALPHA,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
    aplicar_click_through,
    controle_visual,
    imagem_rgba_para_bgra_premult,
    overlay,
    renderizar_quadro_argb,
)
from core.pc_agent import (
    enviar_whatsapp_inteligente,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
    similaridade_contato,
)
from core.speech import HELLO, PREVIEW, Sintese, limpar, quebrar_frases
from core.tools import (
    TOOLS_SCHEMA,
    _abrir_via_startapps,
    _buscar_web_ddg,
    _gerar_pdf_fpdf,
    _ler_arquivo_markitdown,
    controlar_mouse,
    digitar_texto,
    enviar_whatsapp,
    executar_git_gh,
    pressionar_atalho,
)
from core.voice import VoiceEngine, WAKE, detectar_barge_in, juntar_letras_soletradas
from main import Cerebro, JarvisAPI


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
        # Fluxo contínuo para respostas curtas/médias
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

    def test_modos_kokoro_e_api_bridge(self):
        with patch("main.kokoro_instalado", return_value=True):
            api = JarvisAPI()
            modos = api._modos()
            self.assertIn("kokoro_m", modos)
            self.assertIn("kokoro_f", modos)
            for metodo in (
                "definir_modo",
                "minimizar",
                "configuracao",
                "configurar",
                "testar_voz",
                "parar",
                "alternar_microfone",
                "enviar_comando",
                "fechar",
            ):
                self.assertTrue(callable(getattr(api, metodo, None)), metodo)

    def test_tools_schema_novas_ferramentas(self):
        nomes = {t["function"]["name"] for t in TOOLS_SCHEMA}
        esperadas = {
            "inspecionar_janela_ativa",
            "interagir_elemento_ui",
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

    def test_overlay_argb_click_through_e_lifecycle(self):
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

        # Renderização RGBA 32-bit anti-aliased com canal alfa real
        img = renderizar_quadro_argb(640, 360, 0.5, 320, 180, rotulo="JARVIS")
        self.assertEqual((img.mode, img.size), ("RGBA", (640, 360)))
        alfa = list(img.getchannel("A").getdata())
        self.assertTrue(any(0 < a < 255 for a in alfa))  # Anti-aliasing/blur suave
        self.assertEqual(img.getpixel((200, 100))[3], 0)  # Interior 100% transparente

        # Conversão BGRA pré-multiplicada exata
        px_img = Image.new("RGBA", (1, 1), (200, 100, 50, 128))
        bgra = imagem_rgba_para_bgra_premult(px_img)
        self.assertEqual(len(bgra), 4)
        self.assertEqual(list(bgra), [25, 50, 100, 128])

        ov = JarvisOverlay()
        self.assertFalse(ov.ativo)
        ov.ativar("JARVIS", alvo=(300, 400))
        self.assertTrue(ov.ativo)
        ov.atualizar_alvo(500, 200, "JARVIS • Clicando")
        ov.desativar()
        self.assertFalse(ov.ativo)

        try:
            with controle_visual("JARVIS • Erro"):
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
            GetForegroundControl=lambda: janela_fake,
        )
        with patch.dict("sys.modules", {"uiautomation": fake_auto}), \
             patch("core.pc_agent.capturar_screenshot_b64", return_value="BASE64FAKE"):
            dados = inspecionar_janela_ativa(incluir_screenshot=True)

        self.assertEqual(dados["janela"], "WhatsApp")
        self.assertEqual(dados["total_elementos"], 3)
        self.assertEqual(dados["screenshot_b64"], "BASE64FAKE")
        by_name = {e["nome"]: e for e in dados["elementos"]}
        self.assertEqual((by_name["Enviar"]["x"], by_name["Enviar"]["y"]), (850, 520))
        txt = formatar_inspecao_texto(dados)
        self.assertIn("[ButtonControl] 'Enviar' -> (850, 520)", txt)

        with patch("core.pc_agent.inspecionar_janela_ativa", return_value=dados), \
             patch("core.pc_agent._hash_tela", side_effect=["hash_antes", "hash_depois"]), \
             patch("pyautogui.moveTo") as mock_move, \
             patch("pyautogui.click") as mock_click, \
             patch("core.pc_agent.time.sleep"):
            res = interagir_elemento_ui("Enviar", acao="clicar")
        self.assertEqual(mock_move.call_args.args[:2], (850, 520))
        self.assertEqual(mock_move.call_args.kwargs.get("duration"), 0.35)
        mock_click.assert_called_once_with(850, 520)
        self.assertIn("Tela atualizada", res)

    def test_whatsapp_correspondencia_fonetica_hallan_vs_alan(self):
        self.assertGreaterEqual(similaridade_contato("Hallan Anderson", "Alan Anderson"), 0.72)
        self.assertGreaterEqual(similaridade_contato("Hallan Anderson • 13:45", "Alan Anderson"), 0.72)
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
        with patch("core.pc_agent._focar_ou_abrir_whatsapp", return_value=True), \
             patch("core.pc_agent.inspecionar_janela_ativa", side_effect=[insp_inicial, insp_busca, insp_chat]), \
             patch("pyperclip.copy") as mock_copy, \
             patch("pyautogui.moveTo") as mock_move, \
             patch("pyautogui.click") as mock_click, \
             patch("pyautogui.hotkey") as mock_hotkey, \
             patch("pyautogui.press") as mock_press, \
             patch("core.pc_agent.time.sleep"):
            res = enviar_whatsapp("Alan Anderson", "Fala Hallan, tudo certo?")

        self.assertIn("conversa confirmada", res)
        mock_copy.assert_any_call("Alan Anderson")
        mock_copy.assert_any_call("Fala Hallan, tudo certo?")
        mock_click.assert_any_call(190, 210)
        mock_click.assert_any_call(650, 740)
        mock_hotkey.assert_any_call("ctrl", "v")
        mock_press.assert_called_with("enter")
        self.assertTrue(all(c.kwargs.get("duration") == 0.35 for c in mock_move.call_args_list))

        # Trava de segurança quando não há nenhum resultado
        vazio = {"janela": "WhatsApp", "retangulo": [0, 0, 1200, 800], "elementos": []}
        with patch("core.pc_agent._focar_ou_abrir_whatsapp", return_value=True), \
             patch("core.pc_agent.inspecionar_janela_ativa", return_value=vazio), \
             patch("pyperclip.copy"), \
             patch("pyautogui.hotkey"), \
             patch("pyautogui.press") as mock_press_err, \
             patch("core.pc_agent.time.sleep"):
            res_err = enviar_whatsapp_inteligente("Contato Inexistente", "Oi", timeout_busca=0.05)
        self.assertIn("Nenhuma mensagem foi enviada", res_err)
        mock_press_err.assert_not_called()

    def test_digitar_texto(self):
        with patch("pyperclip.copy") as mock_copy, \
             patch("pyautogui.hotkey") as mock_hotkey, \
             patch("pyautogui.press") as mock_press, \
             patch("core.tools.time.sleep"):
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
        with patch("core.tools.shutil.which", return_value="git.exe"), \
             patch("core.tools.subprocess.run", return_value=fake_res) as mock_run:
            out = executar_git_gh("git status")
            self.assertEqual(out, "On branch main")
            self.assertFalse(mock_run.call_args.kwargs.get("shell", True))
            self.assertEqual(mock_run.call_args.args[0], ["git.exe", "status"])

    def test_criar_pdf_abnt_e_linhas_longas(self):
        conteudo = (
            "# 1 INTRODUÇÃO\n\n"
            "Este trabalho demonstra a formatação acadêmica conforme a norma ABNT NBR 14724, "
            "incluindo margens de 3 cm na esquerda e topo e 2 cm na direita e base.\n\n"
            "PalavraGiganteSemEspacos_" + ("A" * 160) + "\n\n"
            "- Item um de exemplo\n"
            "- Item dois com acentuação: çãõéíóú\n\n"
            "# 2 CONCLUSÃO\n\n"
            + ("Parágrafo desenvolvido para validar múltiplas páginas no documento ABNT. " * 45)
        )
        with tempfile.TemporaryDirectory() as tmp:
            caminho_abnt = os.path.join(tmp, "trabalho_abnt.pdf")
            _gerar_pdf_fpdf("Trabalho Acadêmico ABNT", conteudo, caminho_abnt, abnt=True)
            dados = Path(caminho_abnt).read_bytes()
            self.assertTrue(dados.startswith(b"%PDF-"))
            self.assertGreater(len(dados), 2000)

            caminho_simples = os.path.join(tmp, "simples.pdf")
            _gerar_pdf_fpdf("Relatório Simples", conteudo, caminho_simples, abnt=False)
            self.assertTrue(Path(caminho_simples).read_bytes().startswith(b"%PDF-"))

    def test_ler_arquivo_path_import(self):
        msg = _ler_arquivo_markitdown("arquivo_inexistente_teste_jarvis_12345.pdf")
        self.assertIn("Arquivo não encontrado", msg)

    def test_startapps_sanitizacao_e_shell_false(self):
        fake_res = NS(stdout='{"Name": "Calc", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"}')
        with patch("core.tools.subprocess.run", return_value=fake_res) as mock_run, \
             patch("core.tools.subprocess.Popen") as mock_popen:
            out = _abrir_via_startapps("Calc'; rm -rf /; $(whoami)")
            self.assertIn("Calc", out)
            env_passed = mock_run.call_args.kwargs["env"]
            self.assertNotIn("'", env_passed["JARVIS_APP_SEARCH"])
            self.assertNotIn("$", env_passed["JARVIS_APP_SEARCH"])
            self.assertNotIn(";", env_passed["JARVIS_APP_SEARCH"])
            self.assertFalse(mock_popen.call_args.kwargs.get("shell", True))
            self.assertIsInstance(mock_popen.call_args.args[0], list)

    def test_barge_in_e_cancelamento_de_turno(self):
        # Eco da caixa de som abaixo de nivel_saida * 1.7 é ignorado
        self.assertFalse(detectar_barge_in(rms=1400, limiar_base=300, nivel_saida_rms=1000))
        # Voz humana forte acima do limiar dispara barge-in
        self.assertTrue(detectar_barge_in(rms=2100, limiar_base=300, nivel_saida_rms=1000))
        self.assertFalse(detectar_barge_in(rms=600, limiar_base=300, nivel_saida_rms=0))
        self.assertTrue(detectar_barge_in(rms=900, limiar_base=300, nivel_saida_rms=0))

        inicio = threading.Event()
        termina = threading.Event()
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)

        with patch("core.voice.sd.stop") as mock_stop:
            t1, evt1 = voz.novo_turno()
            self.assertTrue(voz.turno_ativo(t1))
            t2 = voz.interromper_turno()
            self.assertGreater(t2, t1)
            self.assertTrue(evt1.is_set())
            self.assertFalse(voz.turno_ativo(t1))
            self.assertTrue(voz.turno_ativo(t2))
            self.assertGreaterEqual(mock_stop.call_count, 2)

        # Cerebro descarta imediatamente se cancel_evt já estiver sinalizado
        brain = Cerebro()
        self.assertEqual(brain.responder("Teste cancelado", Mock(), cancel_evt=evt1), ("", "Cancelado"))

        def lento(frase, modo, cancel, avisar):
            inicio.set()
            cancel.wait(2)
            termina.set()
            return b"antigo"

        voz.sintese.gerar = lento
        with patch("core.voice.tocar") as tocar, patch("core.voice.sd.stop"):
            voz.falar("teste")
            self.assertTrue(inicio.wait(2))
            voz.interromper_turno()
            self.assertTrue(termina.wait(2))
            with voz.audio_lock:
                tocar.assert_not_called()
            self.assertFalse(voz.falando)

    def test_limpa_aviso_ao_entrar_em_falando(self):
        api = JarvisAPI()
        api._js = Mock()
        api._estado("falando")
        api._js.assert_any_call("aviso", "")
        api._js.assert_any_call("estado", "falando")

    def test_modo_autonomo_e_recusa(self):
        api = JarvisAPI()
        api._window = Mock()
        api._window.create_confirmation_dialog.return_value = False
        self.assertTrue(api._modo_autonomo)
        with patch("main.executar_ferramenta", return_value="OK") as tool:
            self.assertEqual(api._ferramenta("executar_powershell", {"comando": "Get-Date"}), "OK")
            tool.assert_called_once()
            api._window.create_confirmation_dialog.assert_not_called()

        api._modo_autonomo = False
        with patch("main.executar_ferramenta") as tool:
            self.assertEqual(
                api._ferramenta("executar_powershell", {"comando": "Get-Date"}),
                "Operação cancelada.",
            )
            api._ferramenta("gerenciar_sistema_arquivos", {"operacao": "apagar", "local": "desktop"})
            tool.assert_not_called()

    @patch("main.prompt", return_value="teste")
    def test_cerebro_loop_multietapas_e_visao(self, _):
        brain = Cerebro()
        c = Mock()
        brain.cliente = Mock(return_value=c)
        tc1 = NS(id="1", function=NS(name="inspecionar_janela_ativa", arguments='{"incluir_screenshot": true}'))
        tc2 = NS(id="2", function=NS(name="interagir_elemento_ui", arguments='{"nome_ou_tipo": "Enviar", "acao": "clicar"}'))
        c.chat.completions.create.side_effect = [
            NS(choices=[NS(message=NS(content="", tool_calls=[tc1]))]),
            NS(choices=[NS(message=NS(content="", tool_calls=[tc2]))]),
            NS(choices=[NS(message=NS(content="Cliquei em Enviar e confirmei a atualização.", tool_calls=None))]),
        ]

        def fake_exec(nome, args):
            if nome == "inspecionar_janela_ativa":
                return {"texto": "Janela ativa: 'App'\n1. [ButtonControl] 'Enviar' -> (100, 200)", "screenshot_b64": "IMG_B64"}
            return "Ação 'clicar' executada em [ButtonControl] 'Enviar' em (100, 200). Tela atualizada."

        resposta, origem = brain.responder("Veja a tela e clique em Enviar", fake_exec)
        self.assertEqual(origem, "Groq")
        self.assertIn("Enviar", resposta)
        self.assertEqual(c.chat.completions.create.call_count, 3)
        chamada_passo2 = c.chat.completions.create.call_args_list[1].kwargs
        self.assertEqual(chamada_passo2["model"], "meta-llama/llama-4-scout-17b-16e-instruct")
        tem_img = any(
            isinstance(m.get("content"), list)
            and any(p.get("type") == "image_url" for p in m["content"])
            for m in chamada_passo2["messages"]
        )
        self.assertTrue(tem_img)

    @patch("main.prompt", return_value="teste")
    def test_cerebro_documento_4096_tokens(self, _):
        brain = Cerebro()
        c = Mock()
        c.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="Pronto.", tool_calls=None))])
        brain.cliente = Mock(return_value=c)
        brain.responder("Crie um trabalho em PDF nas normas ABNT de 3 páginas", Mock())
        kwargs = c.chat.completions.create.call_args.kwargs
        self.assertEqual(kwargs["max_tokens"], 4096)
        self.assertIn("ABNT", kwargs["messages"][0]["content"])

    @patch("main.prompt", return_value="teste")
    def test_repeticao(self, _):
        brain = Cerebro()
        c = Mock()
        brain.cliente = Mock(return_value=c)
        tool = Mock(return_value="Salvei.")
        tc = NS(id="1", function=NS(name="gerenciar_memoria", arguments='{"acao":"salvar","conteudo":"teste"}'))
        c.chat.completions.create.side_effect = [
            NS(choices=[NS(message=NS(content="", tool_calls=[tc]))]),
            TimeoutError(),
        ]
        self.assertEqual(brain.responder("Salve teste", tool), ("Salvei.", "PC"))
        tool.assert_called_once()
        brain.cliente.assert_called_once()
        self.assertEqual(brain.historico, [])

    @patch("main.prompt", return_value="teste")
    def test_fallback(self, _):
        brain = Cerebro()
        c = Mock()
        c.chat.completions.create.return_value = NS(choices=[NS(message=NS(content="Oi", tool_calls=None))])
        brain.cliente = Mock(side_effect=[None, None, None, c])
        self.assertEqual(brain.responder("Uma pergunta", Mock()), ("Oi", "Ollama"))
        self.assertNotIn("tools", c.chat.completions.create.call_args.kwargs)
        self.assertEqual(c.chat.completions.create.call_args.kwargs["messages"][0]["role"], "system")
