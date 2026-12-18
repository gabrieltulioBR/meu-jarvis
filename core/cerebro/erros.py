"""Classificação de erros de provedores LLM (429, auth, pagamento, modelo inexistente). Funções puras."""


def eh_erro_429(exc):
    if getattr(exc, "status_code", None) == 429:
        return True
    txt = str(exc or "").lower()
    return "429" in txt or "rate limit" in txt or "too many requests" in txt or "resource_exhausted" in txt


def eh_erro_auth(exc):
    if getattr(exc, "status_code", None) in (401, 403):
        return True
    txt = str(exc or "").lower()
    return "401" in txt or "403" in txt or "invalid api key" in txt or "unauthorized" in txt


def eh_erro_pagamento(exc):
    if getattr(exc, "status_code", None) == 402:
        return True
    txt = str(exc or "").lower()
    return "402" in txt or "payment required" in txt or "insufficient credits" in txt


def eh_erro_modelo(exc):
    if getattr(exc, "status_code", None) in (404, 410):
        return True
    txt = str(exc or "").lower()
    return "404" in txt or "410" in txt or "model not found" in txt or "does not exist" in txt or "decommissioned" in txt
