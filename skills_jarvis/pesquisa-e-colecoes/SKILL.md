---
name: pesquisa-e-colecoes
description: Organiza e consulta coleções locais de documentos (FTS5 offline) e notas rápidas.
triggers: colecao, colecoes, indexar, meus arquivos, documentos, apostila, estudar, nota rapida
---
# Playbook Coleções & Conhecimento Local
1. Para indexar arquivos ou PDFs para consulta offline, use `consultar_colecao(acao='indexar', colecao=..., caminho=...)`.
2. Para pesquisar nesses arquivos mesmo sem internet, use `consultar_colecao(acao='buscar', consulta=...)`.
3. Salve lembretes curtos e anotações com `nota_rapida`.
