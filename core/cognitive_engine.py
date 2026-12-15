"""Motor Cognitivo & Memória de Experiência Auto-Evolutiva do J.A.R.V.I.S. (0 MB extras em repouso).

Responsável por:
1. Classificar a complexidade/domínio do pedido (visao_desktop, codigo_engenharia, documento_estruturado, pesquisa_analise, conversa).
2. Gerenciar uma base SQLite FTS5 (`experiencias_agente`) onde o J.A.R.V.I.S. registra receitas que funcionaram
   e lições de erros passados, recuperando automaticamente os melhores aprendizados antes de cada turno.
3. Fornecer playbooks cognitivos concisos (Plan -> Observe -> Act -> Verify) para aumentar a precisão real em ações de PC.
"""
from contextlib import contextmanager
from datetime import datetime
import re
import sqlite3

import core.memory as mem

_PLAYBOOKS_INICIAIS = (
    (
        "whatsapp_visual",
        "visao_desktop",
        "enviar mensagem whatsapp contato buscar confirmar print tela",
        "1) Chame enviar_whatsapp(contato, mensagem). 2) Se não confirmar ou houver dúvida de grafia (ex.: Diane vs Dayane), olhe a print Set-of-Mark capturada, diga o nome exato que aparece na tela e pergunte ao Gabriel se confirma. 3) Quando Gabriel confirmar ('sim', 'pode mandar', 'essa pessoa'), envie imediatamente com elemento_id.",
    ),
    (
        "codigo_arquivos",
        "codigo_engenharia",
        "criar pagina html css js python script projeto pasta downloads",
        "1) Crie os arquivos reais diretamente com gerenciar_sistema_arquivos(operacao='criar_arquivo', local='downloads', nome='...', conteudo='...') com código completo e moderno (sem placeholders). 2) Nunca mande o usuário copiar e colar código quando você pode salvar o arquivo agora.",
    ),
    (
        "visao_tela_skydive",
        "visao_desktop",
        "ver tela print clicar botao apontar mostrar janela ativa skydive",
        "1) Informe o que você está vendo na print capturada com precisão. 2) Use clicar_elemento_id(id) para agir no controle [id] exato ou apontar_na_tela(x, y, rotulo) para guiar sem clicar. 3) Confirme se a tela mudou após a ação.",
    ),
    (
        "documentos_abnt",
        "documento_estruturado",
        "criar pdf abnt docx word trabalho redacao apresentacao slides planilha excel",
        "1) Gere conteúdo completo, bem desenvolvido e bem estruturado em seções antes de chamar criar_pdf, criar_docx, criar_apresentacao ou criar_planilha_excel. 2) Confirme o caminho exato salvo.",
    ),
    (
        "pesquisa_navegacao",
        "pesquisa_analise",
        "pesquisar web site link youtube legenda repositorio github seo",
        "1) Use pesquisar_web / pesquisa_profunda para fatos com fontes, usar_agent_browser(acao='ler_url') para ler qualquer site limpo e usar_agent_reach para YouTube/GitHub. 2) Sintetize em português direto sem despejar HTML bruto.",
    ),
    (
        "rede_remoto_sistema",
        "visao_desktop",
        "wifi roteador ip rede lan acesso remoto status pc diagnostico",
        "1) Use escanear_rede_wifi() para listar rede/roteador/IPs reais e diagnosticar_sistema() para CPU/RAM/processos. 2) Nunca invente IPs ou estatísticas.",
    ),
)

_RE_VISAO_DESKTOP = re.compile(
    r"\b(whatsapp|whats|zap|tela|print|clica|clicar|janela|bot[aã]o|aponta|skydive|firefox|navegador|mouse|digita|abrir|foca|conversa|contato|responder|manda(?:r)?\s+(?:mensagem|oi|zap)|envia(?:r)?\s+(?:mensagem|oi|zap))\b",
    re.I,
)
_RE_CODIGO = re.compile(
    r"\b(html|css|javascript|python|c[oó]digo|script|site|p[aá]gina|landing|app|bug|refator|fun[cç][aã]o|api|sql|git|github|pasta|arquivo)\b",
    re.I,
)
_RE_DOCUMENTO = re.compile(
    r"\b(pdf|abnt|docx|word|trabalho|reda[cç][aã]o|tcc|monografia|artigo|relat[oó]rio|slide|apresenta[cç][aã]o|planilha|excel|diagrama)\b",
    re.I,
)
_RE_PESQUISA = re.compile(
    r"\b(pesquis|busc|not[ií]cia|pre[cç]o|d[oó]lar|youtube|legenda|seo|auditar|resum[eo]\s+do\s+site|https?://)\b",
    re.I,
)
_RE_THINKING_PROFUNDO = re.compile(
    r"\b("
    r"arquitetur\w*|planej\w*|plano\s+t[eé]cnico|roadmap|depur\w*|debug\w*|causa\s+raiz|"
    r"refator\w*|trade[\s\-]?off\w*|otimiz\w+\s+algoritm\w*|design\s+de\s+sistema|"
    r"an[aá]lise\s+profunda|racioc[ií]nio\s+profundo|passo\s+a\s+passo\s+t[eé]cnico|"
    r"revis[aã]o\s+arquitetural|diagn[oó]stico\s+profundo"
    r")\b",
    re.I,
)


@contextmanager
def _conn():
    mem.init_db()
    conn = sqlite3.connect(mem.DB_PATH, timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS experiencias_agente (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chave TEXT UNIQUE,
                categoria TEXT NOT NULL,
                gatilhos TEXT NOT NULL,
                licao TEXT NOT NULL,
                sucesso INTEGER DEFAULT 1,
                usos INTEGER DEFAULT 1,
                atualizado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS experiencias_fts USING fts5(
                categoria, gatilhos, licao, content='experiencias_agente', content_rowid='id'
            )
            """
        )
        # Semeia playbooks iniciais apenas se a tabela estiver vazia
        qtd = conn.execute("SELECT COUNT(*) FROM experiencias_agente").fetchone()[0]
        if qtd == 0:
            agora = datetime.now().strftime("%Y-%m-%d %H:%M")
            for chave, cat, gat, lic in _PLAYBOOKS_INICIAIS:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO experiencias_agente (chave, categoria, gatilhos, licao, sucesso, usos, atualizado_em) VALUES (?, ?, ?, ?, 1, 1, ?)",
                    (chave, cat, gat, lic, agora),
                )
                if cur.lastrowid:
                    conn.execute(
                        "INSERT INTO experiencias_fts (rowid, categoria, gatilhos, licao) VALUES (?, ?, ?, ?)",
                        (cur.lastrowid, cat, gat, lic),
                    )
        conn.commit()
        yield conn
    finally:
        conn.close()


def deve_ativar_thinking(
    texto: str,
    usar_visao: bool = False,
    origem_voz: bool = False,
    hud_flutuante: bool = False,
    categoria: str = "",
) -> bool:
    """Padrão NeMo-Agent-Toolkit: mantém thinking=False em voz/HUD/tela rápida e ativa só em arquitetura/planejamento/depuração complexa."""
    if origem_voz or hud_flutuante or usar_visao:
        return False
    if categoria == "visao_desktop":
        return False
    t = str(texto or "").strip()
    if len(t) < 12 or _RE_VISAO_DESKTOP.search(t):
        return False
    return bool(_RE_THINKING_PROFUNDO.search(t))


def analisar_intencao_cognitiva(
    texto: str,
    usar_visao: bool = False,
    origem_voz: bool = False,
    hud_flutuante: bool = False,
) -> dict:
    """Classifica o pedido e devolve a estratégia cognitiva ideal (categoria, prioridade visual, thinking e max_tokens)."""
    t = str(texto or "").strip()
    if usar_visao or _RE_VISAO_DESKTOP.search(t):
        return {
            "categoria": "visao_desktop",
            "exige_raciocinio_forte": True,
            "preferir_visao": True,
            "enable_thinking": False,
            "max_tokens": 1600,
            "diretriz": (
                "[ESTRATÉGIA COGNITIVA — AÇÃO VISUAL NO PC]: "
                "Pense antes de agir (Observar -> Agir -> Verificar). Se uma ação depender da tela ou gerar dúvida, "
                "use a print real, diga claramente ao Gabriel o que viu na imagem e peça confirmação curta quando houver ambiguidade."
            ),
        }
    if _RE_DOCUMENTO.search(t):
        return {
            "categoria": "documento_estruturado",
            "exige_raciocinio_forte": True,
            "preferir_visao": False,
            "enable_thinking": deve_ativar_thinking(t, usar_visao=usar_visao, origem_voz=origem_voz, hud_flutuante=hud_flutuante, categoria="documento_estruturado"),
            "max_tokens": 4096,
            "diretriz": (
                "[ESTRATÉGIA COGNITIVA — DOCUMENTO COMPLETO]: "
                "Entregue conteúdo extenso, organizado e sem abreviações antes de gerar o arquivo final."
            ),
        }
    if _RE_CODIGO.search(t) or _RE_THINKING_PROFUNDO.search(t):
        pensar = deve_ativar_thinking(t, usar_visao=usar_visao, origem_voz=origem_voz, hud_flutuante=hud_flutuante, categoria="codigo_engenharia")
        return {
            "categoria": "codigo_engenharia",
            "exige_raciocinio_forte": True,
            "preferir_visao": False,
            "enable_thinking": pensar,
            "max_tokens": 3000,
            "diretriz": (
                "[ESTRATÉGIA COGNITIVA — ENGENHARIA & CRIAÇÃO REAL]: "
                "Crie os arquivos completos diretamente no disco com as ferramentas ou delegue projetos multi-arquivo para 'delegar_opencode'. "
                "Nunca devolva código incompleto para o usuário colar sozinho."
            ),
        }
    if _RE_PESQUISA.search(t):
        return {
            "categoria": "pesquisa_analise",
            "exige_raciocinio_forte": True,
            "preferir_visao": False,
            "enable_thinking": False,
            "max_tokens": 1800,
            "diretriz": (
                "[ESTRATÉGIA COGNITIVA — PESQUISA PROFUNDA]: "
                "Use as ferramentas reais de busca/leitura e entregue uma síntese clara, crítica e direta."
            ),
        }
    return {
        "categoria": "conversa_parceiro",
        "exige_raciocinio_forte": False,
        "preferir_visao": False,
        "enable_thinking": False,
        "max_tokens": 1400,
        "diretriz": "",
    }


def registrar_experiencia(pedido: str, categoria: str, passos: list[str], sucesso: bool = True, resumo_final: str = ""):
    """Salva automaticamente o que funcionou (ou falhou) em uma tarefa com ferramentas para o J.A.R.V.I.S. aprender."""
    if not pedido or not passos:
        return
    termos = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ0-9_]{3,}", str(pedido))][:10]
    if not termos:
        return
    gatilhos = " ".join(dict.fromkeys(termos))
    ferramentas = [p.split("->")[0].strip() for p in passos[:5] if p]
    status_txt = "Funcionou" if sucesso else "Falhou/precisou ajuste"
    licao = f"{status_txt} para '{str(pedido)[:70]}': sequência [{' -> '.join(ferramentas)}]. {str(resumo_final or '')[:140]}".strip()
    chave = f"exp_{categoria}_{'_'.join(termos[:4])}"[:80]
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")

    try:
        with _conn() as conn:
            existente = conn.execute("SELECT id, usos FROM experiencias_agente WHERE chave = ?", (chave,)).fetchone()
            if existente:
                conn.execute(
                    "UPDATE experiencias_agente SET licao = ?, sucesso = ?, usos = ?, atualizado_em = ? WHERE id = ?",
                    (licao, 1 if sucesso else 0, int(existente["usos"]) + 1, agora, existente["id"]),
                )
                conn.execute("DELETE FROM experiencias_fts WHERE rowid = ?", (existente["id"],))
                conn.execute(
                    "INSERT INTO experiencias_fts (rowid, categoria, gatilhos, licao) VALUES (?, ?, ?, ?)",
                    (existente["id"], categoria, gatilhos, licao),
                )
            else:
                cur = conn.execute(
                    "INSERT INTO experiencias_agente (chave, categoria, gatilhos, licao, sucesso, usos, atualizado_em) VALUES (?, ?, ?, ?, ?, 1, ?)",
                    (chave, categoria, gatilhos, licao, 1 if sucesso else 0, agora),
                )
                conn.execute(
                    "INSERT INTO experiencias_fts (rowid, categoria, gatilhos, licao) VALUES (?, ?, ?, ?)",
                    (cur.lastrowid, categoria, gatilhos, licao),
                )
            conn.commit()
    except Exception:
        pass


def buscar_experiencias_relevantes(pedido: str, limite: int = 2) -> str:
    """Recupera via FTS5 BM25 as lições mais relevantes de tarefas parecidas para tunar o raciocínio atual."""
    termos = [t for t in re.findall(r"[A-Za-zÀ-ÿ0-9_]{3,}", str(pedido or ""))][:8]
    if not termos:
        return ""
    query_fts = " OR ".join(f'"{t}"' for t in termos)
    try:
        with _conn() as conn:
            rows = conn.execute(
                """
                SELECT e.licao, e.sucesso
                FROM experiencias_fts f
                JOIN experiencias_agente e ON e.id = f.rowid
                WHERE experiencias_fts MATCH ?
                ORDER BY e.sucesso DESC, bm25(experiencias_fts)
                LIMIT ?
                """,
                (query_fts, int(limite or 2)),
            ).fetchall()
        if not rows:
            return ""
        linhas = [f"- {r['licao']}" for r in rows]
        return "\n[EXPERIÊNCIAS APRENDIDAS PELO J.A.R.V.I.S.]\n" + "\n".join(linhas)
    except Exception:
        return ""
