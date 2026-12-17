# Jarvis para Windows

Abra **Iniciar-Jarvis.cmd** (ou `iniciar_jarvis.vbs`) na pasta do projeto. Só existe uma instância: abrir de novo apenas traz a barra flutuante para frente. Se algo falhar no boot, aparece uma caixa de erro e o detalhe fica em `logs\startup.log`. Para ver o console, use `.venv\Scripts\python.exe main.py` no PowerShell.

- **Parar tudo:** `Parar-Jarvis.cmd` (encerra só os processos do Jarvis deste projeto).
- **Inicialização do Windows:** `Inicializacao-Windows.cmd on` / `off` / sem argumento mostra o estado.
- **Dupla palma:** vem desligada. Clique no botão de mãos na barra → *Armar dupla palma*. Nada escuta nem apita sem esse clique.
- **Controle pelo celular (sem Telegram):** clique no botão 📱 da barra. Ele liga o painel e abre o QR Code no navegador do PC. Aponte a câmera do celular (mesmo Wi-Fi); o token já vai no QR. Na primeira vez rode `Liberar-Firewall-Remoto.cmd` (libera a porta TCP 8765 só em redes Privadas). Fora de casa, use o endereço Tailscale que aparece na página do QR.

## Primeira conversa

1. O Jarvis abre na barra no topo da tela. Puxe pelos seis pontinhos ou pelo pequeno orbe à esquerda para mover a janela. Digite “Status do PC” e pressione Enter. O painel se abre abaixo da barra. O tempo ao lado de cada resposta mede o processamento até o texto, sem a transcrição nem a fala.
2. **HUD** abre e recolhe o painel. Use **Alt + Espaço** para expandir e digitar. O botão **–** ativa a miniatura. Clique na seta ou dê dois cliques na miniatura para voltar ao modo anterior.
3. Ligue o microfone no botão à direita do campo de texto. No modo **Só Jarvis**, comece a frase com “Jarvis”. No modo **Livre**, fale direto. O microfone sempre inicia desligado.
4. Abra o **HUD** e clique no nome da voz ou no ícone de ajustes. Compare **Rápida** e **Jarvis RVC** em **Ouvir prévia**. As amostras locais usam a mesma frase de teste. O botão de parar interrompe a fala. Fora da janela de ajustes, Esc também interrompe.

## O que funciona sem chave de voz

| Modo | Origem da fala | Uso |
|---|---|---|
| Rápida | Edge TTS, voz Antônio em PT-BR e tratamento de timbre com FFmpeg | Padrão. Precisa de internet para frases novas. |
| Jarvis RVC | Mesma voz base, convertida localmente com o Applio e misturada ao original | Experimental. Precisa de internet para a base. É mais lento e pode soar metálico. |
| Piper local | Faber, português brasileiro | Opcional. Requer instalação inicial com internet. Depois sintetiza sem rede. |
| Só texto | Nenhuma | Mantém a transcrição e o chat. |

Algumas frases curtas, como a saudação e “Ok, senhor”, usam gravações já existentes. O arquivo jarvis_ref.wav não é enviado a um serviço de clonagem. A conversão usa os pesos locais já disponíveis, sem treinar um modelo novo. Use apenas vozes que tenha autorização para utilizar. A prévia RVC é uma conversão sintética.

Para instalar o Piper, execute **Instalar-Piper.cmd**. O instalador usa uv e Python 3.12 em .piper, baixa o modelo, verifica se produz WAV e pede para reiniciar o Jarvis. Se a instalação falhar, o modo continuará desativado. A instalação não foi validada com internet nesta sessão.

## Comandos e privacidade

“Que horas são?”, “Status do PC”, “Abra a calculadora”, “Próxima música” e “Pesquise no YouTube edição no Premiere” dispensam o modelo de conversa. O último abre o navegador, que precisa de rede para mostrar os resultados. Confirme ações de arquivo e PowerShell somente depois de conferir o pedido exibido. Ao tirar um print, o aplicativo cria um PNG com nome único na área de trabalho.

O Vosk usa model-pt no PC. Marque **Transcrever só neste PC** para manter o áudio do microfone local. O reconhecimento pode errar nomes próprios. Com a opção desligada e a chave da Groq presente, trechos de fala seguem ao Whisper antes do filtro de ativação. O Vosk assume em caso de falha. Nenhum dos dois modos faz escuta durante a reprodução do assistente.

O chat tenta Groq e NVIDIA quando configurados no .env, depois Ollama em 127.0.0.1 na porta 11434, modelo llama3.2:1b. O histórico recente, memórias e resultados de ferramentas podem ir aos provedores de conversa. A opção de transcrição local não desativa esses envios. Para uma conversa local, retire as duas chaves do ambiente de execução, inicie o Ollama e use Piper ou Só texto. A pesquisa na web continua dependendo de internet. O modelo local só conversa. Os atalhos de comando continuam disponíveis.

## Arquivos e testes

Esta atualização é para a pasta meu-jarvis existente. O ZIP contém o código e as prévias processadas. Não redistribui pesos, gravações de origem, chaves, banco de memória, ambientes Python nem o modelo Vosk. Preserve as pastas locais e o arquivo .env. Há uma cópia do código anterior em backup-inicial no computador.

O RVC foi testado com a instalação local do Applio Desktop em AppData/Local/Applio e o arquivo vozes/jarvis_weights.pt específico desta máquina. O trabalhador Python 3.12 valida o hash e as dimensões do modelo de 48 kHz. Ele usa CPU, libera o modelo após 60 segundos sem uso e mantém no máximo 12 sínteses recentes em memória. Caso o Applio seja movido, ajuste APPLIO_HOME.

Para validar, rode `.venv\Scripts\python.exe -m unittest discover -s tests -v`. O teste de janela opcional usa `.venv\Scripts\python.exe teste-janela.py` e o de interface usa `node teste-ui.cjs` com Playwright disponível e Chrome instalado. Nenhum deles abre seus aplicativos pessoais ou liga o microfone.

### Referências

- [Applio](https://github.com/IAHispano/Applio)
- [Edge TTS](https://github.com/rany2/edge-tts)
- [Piper](https://github.com/OHF-Voice/piper1-gpl) e [modelo Faber](https://huggingface.co/rhasspy/piper-voices/tree/main/pt/pt_BR/faber/medium)
- [Vosk](https://github.com/alphacep/vosk-api)
