"""Gancho leve de auto-melhoria (inspirado em Harness²: Propose/Probe, sem editar código sozinho).

Após uma tarefa com ferramentas que falhou ou precisou de várias tentativas,
registra 1 frase curta de "lição aprendida" na memória do usuário — nunca o
histórico bruto — para a próxima conversa herdar via RAG (`resumo_para_prompt`),
sem inflar tokens nem exigir verificador/labels (que o Jarvis não tem).
"""
from __future__ import annotations

LIMIAR_PASSOS_REFLEXAO = 3

# Origens devolvidas por Cerebro.responder que NÃO são sucesso:
ORIGENS_FALHA = frozenset({"Sem conexão", "Sem tool", "erro"})   # tarefa não foi cumprida -> lição de falha
ORIGENS_IGNORADAS = frozenset({"Cancelado"})                      # decisão do usuário, não lição nenhuma


def registrar_licao_se_relevante(
    tarefa: str, passos_executados: int, ok: bool, detalhe_falha: str = "", origem: str = ""
) -> bool:
    """Grava uma lição curta só quando a tarefa foi custosa (>= LIMIAR passos) ou falhou. Retorna se gravou.

    `passos_executados` = ferramentas REAIS executadas (nunca mensagens de progresso). Se `origem` vier
    de `Cerebro.responder`: "Cancelado" não gera lição; "Sem tool"/"Sem conexão"/"erro" são sempre falha,
    mesmo que o chamador tenha passado ok=True.
    """
    tarefa_s = str(tarefa or "").strip()
    if not tarefa_s:
        return False
    origem_s = str(origem or "").strip()
    if origem_s in ORIGENS_IGNORADAS:
        return False
    if origem_s in ORIGENS_FALHA:
        ok = False
        detalhe_falha = detalhe_falha or origem_s
    custosa = int(passos_executados or 0) >= LIMIAR_PASSOS_REFLEXAO
    if ok and not custosa:
        return False

    from core.memory import salvar_memoria

    if ok:
        licao = f"Tarefa '{tarefa_s[:80]}' levou {passos_executados} passos de ferramenta para concluir."
    else:
        motivo = str(detalhe_falha or "motivo não registrado")[:140]
        licao = f"Tarefa '{tarefa_s[:80]}' falhou após {passos_executados} passos: {motivo}."
    salvar_memoria(licao, categoria="licao_aprendida")
    return True
