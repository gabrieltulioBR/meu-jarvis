import json
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from core.tools import limpar_texto_interno
from core.tools.desktop import normalizar_alvo_app

FERRAMENTAS_ESPERADAS = {
    "jarvis_falar",
    "jarvis_abrir_app",
    "jarvis_fechar_app",
    "jarvis_enviar_whatsapp",
    "jarvis_print_tela",
    "jarvis_memoria",
}


class TesteNormalizarAlvoApp(unittest.TestCase):
    def test_meu_whatsapp(self):
        self.assertEqual(normalizar_alvo_app("meu WhatsApp").lower(), "whatsapp")

    def test_prefixos_encadeados(self):
        self.assertEqual(normalizar_alvo_app("o aplicativo Spotify"), "Spotify")
        self.assertEqual(normalizar_alvo_app("  minha   calculadora "), "calculadora")

    def test_nao_corta_nome_que_comeca_igual(self):
        self.assertEqual(normalizar_alvo_app("Opera"), "Opera")
        self.assertEqual(normalizar_alvo_app("appcleaner"), "appcleaner")

    def test_so_prefixo_permanece(self):
        self.assertEqual(normalizar_alvo_app("meu"), "meu")


class TesteLimparTextoInterno(unittest.TestCase):
    def test_remove_instrucao_interna(self):
        cru = (
            "FALHOU (ok=false) — a ação 'abrir_app' NÃO foi concluída. "
            "Diga isso ao usuário, não afirme sucesso. Detalhe: Não encontrei 'x'."
        )
        limpo = limpar_texto_interno(cru)
        self.assertNotIn("FALHOU", limpo)
        self.assertNotIn("não afirme sucesso", limpo)
        self.assertIn("Não encontrei 'x'.", limpo)

    def test_sem_detalhe(self):
        cru = "FALHOU (ok=false) — a ação 'abrir_app' NÃO foi concluída. Diga isso ao usuário, não afirme sucesso."
        self.assertEqual(limpar_texto_interno(cru), "Não consegui concluir essa ação.")

    def test_texto_normal_intacto(self):
        self.assertEqual(limpar_texto_interno("Tudo certo."), "Tudo certo.")


class TesteServidorMCP(unittest.TestCase):
    def _sessao(self, mensagens):
        entrada = "".join(json.dumps(m) + "\n" for m in mensagens)
        proc = subprocess.run(
            [sys.executable, str(RAIZ / "mcp_jarvis_server.py")],
            input=entrada,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        return [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]

    def test_initialize_e_tools_list(self):
        resp = self._sessao(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            ]
        )
        self.assertEqual([r["id"] for r in resp], [1, 2])
        self.assertEqual(resp[0]["result"]["serverInfo"]["name"], "meu-jarvis")
        nomes = {t["name"] for t in resp[1]["result"]["tools"]}
        self.assertEqual(nomes, FERRAMENTAS_ESPERADAS)

    def test_whatsapp_sem_mensagem_e_bloqueado_antes_de_agir(self):
        resp = self._sessao(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "jarvis_enviar_whatsapp", "arguments": {"contato": "Ana", "mensagem": ""}},
                }
            ]
        )
        self.assertTrue(resp[0]["result"]["isError"])

    def test_saida_da_memoria_e_sanitizada(self):
        import mcp_jarvis_server as srv

        srv._FUNCOES["jarvis_memoria"] = lambda a: (True, "cpf 123.456.789-09 chave gsk_abcdefghij1234")
        res = srv.chamar_tool("jarvis_memoria", {"acao": "buscar", "texto": "x"})
        texto = res["content"][0]["text"]
        self.assertNotIn("123.456.789-09", texto)
        self.assertNotIn("gsk_abcdefghij1234", texto)

    def test_metodo_desconhecido(self):
        resp = self._sessao([{"jsonrpc": "2.0", "id": 7, "method": "nao/existe"}])
        self.assertEqual(resp[0]["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
