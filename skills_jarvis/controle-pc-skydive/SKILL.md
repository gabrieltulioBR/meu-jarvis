---
name: controle-pc-skydive
description: Automação visual precisa no Windows com Set-of-Mark, apontamento na tela e Duplo Esc.
triggers: clica, clicar, tela, janela, apontar, mostrar onde, navegador, firefox, preencher, botao
---
# Playbook Controle Visual (Skydive)
1. Use `inspecionar_janela_ativa(set_of_mark=True)` quando precisar ver controles numerados [1]..[N].
2. Prefira `clicar_elemento_id(id)` em vez de coordenadas chutadas; use `apontar_na_tela(x, y, rotulo)` para guiar visualmente sem clicar.
3. Agrupe até 4 micro-ações previsíveis no mesmo turno; o usuário pode abortar a qualquer momento com Duplo Esc.
