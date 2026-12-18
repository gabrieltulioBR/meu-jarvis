"""Tratamento da saída do modelo/ferramentas: JSON de tool-call, deduplicação, falhas de ação. Funções puras."""
import json
import re

from core.brain_pool import limpar_pensamento_interno
from core.segredos import sanitizar_segredos


def reparar_json_argumentos(bruto) -> dict:
    """Repara localmente JSON malformado de tool-calls antes de desperdiçar outra chamada ao LLM."""
    if isinstance(bruto, dict):
        return bruto
    txt = str(bruto or "").strip()
    if not txt:
        return {}
    try:
        parsed = json.loads(txt)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        pass
    # Remove cercas markdown ```json ... ```
    limpo = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.I | re.S).strip()
    inicio = limpo.find("{")
    if inicio >= 0:
        limpo = limpo[inicio:]
    # Fecha chaves faltantes e remove vírgulas pendentes antes de } ou ]
    limpo = re.sub(r",\s*([}\]])", r"\1", limpo)
    if limpo.count("{") > limpo.count("}"):
        limpo += "}" * (limpo.count("{") - limpo.count("}"))
    try:
        parsed = json.loads(limpo)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        pass
    # Fallback seguro para dict Python com aspas simples (ast.literal_eval)
    try:
        import ast

        val = ast.literal_eval(limpo)
        return val if isinstance(val, dict) else {}
    except Exception:
        return {}


def deve_parar_por_confirmacao(texto_res) -> bool:
    low = str(texto_res or "").lower()
    return any(
        m in low
        for m in (
            "mais de um contato parecido",
            "diga qual deles",
            "protocolo de segurança bloqueado",
            "operação cancelada.",
        )
    )


def acao_especulativa_falhou(texto_res, bruto):
    if isinstance(bruto, dict) and bruto.get("ok") is False:
        return True
    low = str(texto_res or "").lower()
    marcadores_erro = (
        "não encontrad",
        "nao encontrad",
        "não encontrei",
        "nao encontrei",
        "não consegui confirmar",
        "nao consegui confirmar",
        "erro ao executar",
        "id de elemento inválido",
        "operação cancelada",
        "nenhuma mensagem foi enviada",
        "mensagem não enviada",
        "ação ui desconhecida",
        "ação de mouse desconhecida",
        "ferramenta desconhecida",
    )
    return any(m in low for m in marcadores_erro)


def deduplicar_texto(texto):
    limpo = limpar_pensamento_interno(sanitizar_segredos(texto))
    limpo = re.sub(r"\s*\((?:Chame|Execute|Use|Consulte)\s+[a-z]+_[a-z_]+(?:\([^()]*\))?[^()]*\)", "", limpo)
    linhas = [l.strip() for l in limpo.splitlines() if l.strip()]
    unicas = list(dict.fromkeys(linhas))
    return "\n".join(unicas).strip()


def eh_saida_tecnica(texto):
    s = str(texto or "").strip()
    if not s:
        return True
    marcadores = ("Janela real:", "Controles Set-of-Mark:", "Traceback (most recent call last)", "[Screenshot anotada") 
    return any(m in s for m in marcadores)


def normalizar_mensagens_texto(mensagens):
    limpas = []
    for m in mensagens:
        conteudo = m.get("content")
        if isinstance(conteudo, list):
            partes = [p.get("text", "") for p in conteudo if isinstance(p, dict) and p.get("type") == "text"]
            limpas.append({**m, "content": " ".join(p for p in partes if p)})
        else:
            limpas.append(m)
    return limpas


def extrair_resultado_ferramenta(bruto):
    if isinstance(bruto, dict):
        screenshot_b64 = bruto.get("screenshot_b64")
        texto_res = bruto.get("texto")
        if not texto_res:
            sem_img = {k: v for k, v in bruto.items() if k != "screenshot_b64"}
            texto_res = json.dumps(sem_img, ensure_ascii=False)
        return str(texto_res), screenshot_b64
    return str(bruto), None
