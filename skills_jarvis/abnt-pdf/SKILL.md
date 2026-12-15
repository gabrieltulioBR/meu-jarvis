---
name: abnt-pdf
description: Gera trabalhos acadêmicos, redações e relatórios em PDF nas normas ABNT NBR 14724.
triggers: pdf, abnt, trabalho, redacao, monografia, tcc, relatorio, paginas
---
# Playbook ABNT / PDF
1. Gere TODO o conteúdo completo de todas as seções pedidas antes de chamar `criar_pdf`.
2. Use `#` para títulos principais e `##` para subtítulos; desenvolva parágrafos completos sem abreviar.
3. Passe `abnt=True` por padrão e um nome de arquivo limpo terminando em `.pdf`.
