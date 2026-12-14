import io
import os
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from core.commands import direto
from core.kokoro_tts import gerar_kokoro_wav, resetar_estado_kokoro
from core.speech import HELLO, PREVIEW, Sintese, limpar, quebrar_frases
from core.tools import (
    TOOLS_SCHEMA,
    _abrir_via_startapps,
    _gerar_pdf_fpdf,
    _ler_arquivo_markitdown,
    controlar_mouse,
    digitar_texto,
    enviar_whatsapp,
    executar_git_gh,
    pressionar_atalho,
)
from core.voice import VoiceEngine, WAKE
from main import Cerebro, JarvisAPI


class Teste(unittest.TestCase):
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

    def test_limpeza_e_quebra_frases(self):
        self.assertEqual(limpar("**Ação** 55% https://exemplo.com 🛠"), "Ação 55 por cento")
        self.assertIn("horas", limpar("São 14:05."))
        self.assertIn("a bê êne tê", limpar("Normas ABNT"))
        frases = quebrar_frases("Primeira frase curta. Segunda frase! Terceira pergunta?", limite=120)
        self.assertEqual(frases, ["Primeira frase curta.", "Segunda frase!", "Terceira pergunta?"])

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
            # Segunda chamada retorna False imediatamente sem tentar novamente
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
            "digitar_texto",
            "pressionar_atalho",
            "controlar_mouse",
            "focar_janela",
            "abrir_teclado_virtual",
            "enviar_whatsapp",
            "executar_git_gh",
            "criar_pdf",
        }
        self.assertTrue(esperadas.issubset(nomes))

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

    def test_enviar_whatsapp(self):
        with patch("core.tools.focar_janela", return_value="Janela 'WhatsApp' focada.") as mock_foco, \
             patch("pyperclip.copy") as mock_copy, \
             patch("pyautogui.hotkey") as mock_hotkey, \
             patch("pyautogui.press") as mock_press, \
             patch("core.tools.time.sleep"):
            res = enviar_whatsapp("Alan Santos", "Olá Alan, tudo certo?")
            mock_foco.assert_called_once_with("WhatsApp")
            mock_hotkey.assert_any_call("ctrl", "f")
            mock_hotkey.assert_any_call("ctrl", "v")
            mock_copy.assert_any_call("Alan Santos")
            mock_copy.assert_any_call("Olá Alan, tudo certo?")
            mock_press.assert_any_call("enter")
            self.assertIn("Alan Santos", res)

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

    def test_anti_eco_e_cancelar(self):
        inicio = threading.Event()
        termina = threading.Event()
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)

        voz._definir_estado("falando")
        self.assertTrue(voz._bloqueado_anti_eco())
        voz._definir_estado("ouvindo")
        voz.retomar = time.monotonic() + 0.25
        self.assertTrue(voz._bloqueado_anti_eco())
        voz.retomar = time.monotonic() - 0.1
        self.assertFalse(voz._bloqueado_anti_eco())

        def lento(frase, modo, cancel, avisar):
            inicio.set()
            cancel.wait(2)
            termina.set()
            return b"antigo"

        voz.sintese.gerar = lento
        with patch("core.voice.tocar") as tocar:
            voz.falar("teste")
            self.assertTrue(inicio.wait(2))
            voz.parar_audio()
            self.assertTrue(termina.wait(2))
            with voz.audio_lock:
                tocar.assert_not_called()
            self.assertFalse(voz.falando)

    def test_modo_autonomo_e_recusa(self):
        api = JarvisAPI()
        api._window = Mock()
        api._window.create_confirmation_dialog.return_value = False
        # No modo autônomo (padrão de preferencias.json), executa direto sem diálogo
        self.assertTrue(api._modo_autonomo)
        with patch("main.executar_ferramenta", return_value="OK") as tool:
            self.assertEqual(api._ferramenta("executar_powershell", {"comando": "Get-Date"}), "OK")
            tool.assert_called_once()
            api._window.create_confirmation_dialog.assert_not_called()

        # Quando modo_autonomo está desligado, exige confirmação
        api._modo_autonomo = False
        with patch("main.executar_ferramenta") as tool:
            self.assertEqual(
                api._ferramenta("executar_powershell", {"comando": "Get-Date"}),
                "Operação cancelada.",
            )
            api._ferramenta("gerenciar_sistema_arquivos", {"operacao": "apagar", "local": "desktop"})
            tool.assert_not_called()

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
