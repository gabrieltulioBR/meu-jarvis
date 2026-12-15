---
name: auditoria-seguranca
description: Auditoria de segurança de código local (inspirado em cloudflare/security-audit-skill).
triggers: auditar, auditoria, seguranca codigo, vulnerabilidade, vazamento, senha no codigo, revisar seguranca
---
# Playbook Auditoria de Segurança
1. Execute `auditar_codigo_seguranca(caminho)` no arquivo ou pasta solicitada.
2. Priorize achados CRÍTICOS (chaves de API expostas) e ALTOS (`shell=True`, `eval`/`exec`).
3. Apresente cada risco com arquivo, linha e correção objetiva.
