---
name: whatsapp-inteligente
description: Envia mensagens e reage a conversas no WhatsApp Desktop com verificação de contato e foco.
triggers: whatsapp, whats, zap, mensagem, manda oi, responder conversa, reagir, provocar
---
# Playbook WhatsApp Inteligente
1. Para enviar mensagem direta, chame `enviar_whatsapp(contato, mensagem)` diretamente.
2. Para reagir ou rebater uma mensagem recebida, chame `ler_conversa_whatsapp()` primeiro, elabore uma resposta criativa e só então envie.
3. Se houver ambiguidade entre dois contatos parecidos, pare e peça confirmação ao usuário.
