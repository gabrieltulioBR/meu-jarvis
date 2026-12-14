import io
import threading
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from core.speech import HELLO, PREVIEW, Sintese, limpar
from core.commands import direto
from core.tools import _abrir_via_startapps, _ler_arquivo_markitdown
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

    def test_wake(self):
        self.assertTrue(WAKE.match("Ei, Járvis. Está aí?"))
        self.assertFalse(WAKE.match("Ok Google"))
        self.assertFalse(WAKE.match("O filme do Jarvis"))

    def test_limpeza(self):
        self.assertEqual(limpar("**Ação** 55% https://exemplo.com 🛠"), "Ação 55 por cento")
        self.assertIn("horas", limpar("São 14:05."))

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

    def test_cancelar(self):
        inicio = threading.Event()
        termina = threading.Event()
        voz = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)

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

    def test_recusa(self):
        api = JarvisAPI()
        api._window = Mock()
        api._window.create_confirmation_dialog.return_value = False
        with patch("main.executar_ferramenta") as tool:
            self.assertEqual(
                api._ferramenta("executar_powershell", {"comando": "Get-Date"}),
                "Operação cancelada.",
            )
            api._ferramenta("gerenciar_sistema_arquivos", {"operacao": "apagar", "local": "desktop"})
            tool.assert_not_called()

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
