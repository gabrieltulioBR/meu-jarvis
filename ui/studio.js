(() => {
  const api = () => window.pywebview && window.pywebview.api;

  let secaoAtual = "chats";
  let chatAtivoId = null;
  let chatsCache = [];
  let micAtivo = false;
  let estadoAtual = "idle";
  let passosTurnoAtual = [];
  let renameTargetId = null;
  let imagemAnexadaDataUrl = "";

  const sidebar = document.getElementById("sidebar");
  const btnExpandSb = document.getElementById("btnExpandSb");
  const chatSearch = document.getElementById("chatSearch");
  const chatListWrap = document.getElementById("chatListWrap");
  const stageTitle = document.getElementById("stageTitle");
  const stageOfflineBadge = document.getElementById("stageOfflineBadge");
  const stageAviso = document.getElementById("stageAviso");
  const imgFileInput = document.getElementById("imgFileInput");
  const imgPreviewBar = document.getElementById("imgPreviewBar");
  const imgPreviewThumb = document.getElementById("imgPreviewThumb");
  const imgPreviewName = document.getElementById("imgPreviewName");
  const selModoAprovacao = document.getElementById("selModoAprovacao");
  const sbNetStatus = document.getElementById("sbNetStatus");
  const sbStats = document.getElementById("sbStats");
  const sbSyncBadge = document.getElementById("sbSyncBadge");
  const remotoDot = document.getElementById("remotoDot");

  const emptyWelcome = document.getElementById("emptyWelcome");
  const chatMessages = document.getElementById("chatMessages");
  const messagesScroll = document.getElementById("messagesScroll");
  const thinkingRow = document.getElementById("thinkingRow");
  const composerInput = document.getElementById("composerInput");
  const btnStudioMic = document.getElementById("btnStudioMic");
  const studioMicLabel = document.getElementById("studioMicLabel");
  const btnStudioStop = document.getElementById("btnStudioStop");

  const stVoiceStatus = document.getElementById("stVoiceStatus");
  const stVoiceMeter = document.getElementById("stVoiceMeter");
  const renameModal = document.getElementById("renameModal");
  const renameInput = document.getElementById("renameInput");

  const ROTULOS_VOZ = {
    voicestudio: "VoiceStudio Local (Neural)",
    rvc: "J.A.R.V.I.S. (RVC Oficial)",
    kokoro_m: "Kokoro Masc. (PT-BR)",
    kokoro_f: "Kokoro Fem. (PT-BR)",
    rapida: "Neural Online (Edge PT-BR)",
    piper: "Piper Local (Offline)",
    mudo: "Silencioso (Mudo)",
  };

  function escapeHtml(txt) {
    return String(txt || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatInlineMarkdown(raw) {
    let s = escapeHtml(raw);
    s = s.replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return s;
  }

  function renderMarkdownSeguro(container, texto) {
    const src = String(texto || "");
    const partes = src.split(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g);
    for (let i = 0; i < partes.length; i += 3) {
      const trecho = partes[i];
      if (trecho && trecho.trim()) {
        const linhas = trecho.split(/\r?\n/);
        let listaAtual = null;
        let tipoLista = null;
        const fecharLista = () => {
          if (listaAtual) {
            container.appendChild(listaAtual);
            listaAtual = null;
            tipoLista = null;
          }
        };
        for (const linha of linhas) {
          const trim = linha.trim();
          if (!trim) {
            fecharLista();
            continue;
          }
          const mUl = trim.match(/^[-*•]\s+(.+)$/);
          const mOl = trim.match(/^\d+[.)]\s+(.+)$/);
          if (mUl) {
            if (tipoLista !== "ul") {
              fecharLista();
              listaAtual = document.createElement("ul");
              tipoLista = "ul";
            }
            const li = document.createElement("li");
            li.innerHTML = formatInlineMarkdown(mUl[1]);
            listaAtual.appendChild(li);
          } else if (mOl) {
            if (tipoLista !== "ol") {
              fecharLista();
              listaAtual = document.createElement("ol");
              tipoLista = "ol";
            }
            const li = document.createElement("li");
            li.innerHTML = formatInlineMarkdown(mOl[1]);
            listaAtual.appendChild(li);
          } else {
            fecharLista();
            const p = document.createElement("p");
            const limpoHead = trim.replace(/^#{1,4}\s+/, "");
            p.innerHTML = trim.startsWith("#")
              ? `<strong>${formatInlineMarkdown(limpoHead)}</strong>`
              : formatInlineMarkdown(linha);
            container.appendChild(p);
          }
        }
        fecharLista();
      }
      if (i + 2 < partes.length) {
        const lang = (partes[i + 1] || "código").trim();
        const codigo = (partes[i + 2] || "").replace(/\n$/, "");
        const wrap = document.createElement("div");
        wrap.className = "code-block-wrap";
        const head = document.createElement("div");
        head.className = "code-block-head";
        const lbl = document.createElement("span");
        lbl.textContent = lang;
        const btn = document.createElement("button");
        btn.className = "msg-mini-btn";
        btn.textContent = "Copiar código";
        btn.onclick = async () => {
          try {
            await navigator.clipboard.writeText(codigo);
            btn.textContent = "Copiado!";
            setTimeout(() => { btn.textContent = "Copiar código"; }, 1400);
          } catch (_) {}
        };
        head.append(lbl, btn);
        const pre = document.createElement("pre");
        pre.textContent = codigo;
        wrap.append(head, pre);
        container.appendChild(wrap);
      }
    }
  }

  function appendMensagemDOM(role, texto, origem = "", ms = null, imagemDataUrl = null) {
    if (!texto && !imagemDataUrl) return;
    if (emptyWelcome) emptyWelcome.hidden = true;
    const isUser = role === "user";
    const row = document.createElement("div");
    row.className = `msg-row ${isUser ? "user" : "jarvis"}`;

    if (isUser) {
      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";
      if (imagemDataUrl) {
        const img = document.createElement("img");
        img.className = "msg-user-img";
        img.src = imagemDataUrl.startsWith("data:") ? imagemDataUrl : `data:image/jpeg;base64,${imagemDataUrl}`;
        img.alt = "Imagem enviada";
        bubble.appendChild(img);
      }
      if (texto) {
        const span = document.createElement("div");
        span.textContent = String(texto);
        bubble.appendChild(span);
      }
      row.appendChild(bubble);
    } else {
      const head = document.createElement("div");
      head.className = "msg-head";
      const sender = document.createElement("span");
      sender.className = "msg-sender";
      sender.textContent = "J.A.R.V.I.S.";
      head.appendChild(sender);
      row.appendChild(head);

      const corpo = document.createElement("div");
      corpo.className = "msg-bubble-ai";
      if (passosTurnoAtual.length > 0) {
        const det = document.createElement("details");
        det.className = "activity-recap";
        const sum = document.createElement("summary");
        const durS = ms ? (Number(ms) / 1000).toFixed(1) : (turnoInicioMs ? ((Date.now() - turnoInicioMs) / 1000).toFixed(1) : null);
        sum.textContent = durS
          ? `Trabalhou por ${durS} s  ›`
          : `Atividade executada (${passosTurnoAtual.length} etapas)  ›`;
        det.appendChild(sum);
        const ul = document.createElement("ul");
        for (const stp of passosTurnoAtual) {
          const li = document.createElement("li");
          li.textContent = `✓ ${stp}`;
          ul.appendChild(li);
        }
        det.appendChild(ul);
        row.appendChild(det);
      }
      renderMarkdownSeguro(corpo, texto);
      row.appendChild(corpo);

      const actions = document.createElement("div");
      actions.className = "msg-actions";
      const btnCopy = document.createElement("button");
      btnCopy.className = "msg-mini-btn";
      btnCopy.textContent = "Copiar";
      btnCopy.onclick = async () => {
        try {
          await navigator.clipboard.writeText(String(texto));
          btnCopy.textContent = "Copiado";
          setTimeout(() => { btnCopy.textContent = "Copiar"; }, 1400);
        } catch (_) {}
      };
      const btnSpeak = document.createElement("button");
      btnSpeak.className = "msg-mini-btn";
      btnSpeak.textContent = "Ouvir";
      btnSpeak.onclick = () => {
        if (api() && typeof api().falar_texto === "function") api().falar_texto(String(texto));
      };
      actions.append(btnCopy, btnSpeak);
      row.appendChild(actions);
    }

    chatMessages.appendChild(row);
    messagesScroll.scrollTop = messagesScroll.scrollHeight;
  }

  function renderListaChats() {
    if (!chatListWrap) return;
    chatListWrap.innerHTML = "";
    const fixados = chatsCache.filter((c) => c.fixado);
    const normais = chatsCache.filter((c) => !c.fixado);

    const desenharGrupo = (titulo, itens) => {
      if (!itens.length) return;
      const lbl = document.createElement("div");
      lbl.className = "sb-group-label";
      lbl.textContent = titulo;
      chatListWrap.appendChild(lbl);

      for (const c of itens) {
        const el = document.createElement("div");
        el.className = `chat-item ${c.id === chatAtivoId ? "ativo" : ""}`;
        el.onclick = () => window.selecionarChatUI(c.id);

        const txt = document.createElement("div");
        txt.className = "chat-item-text";
        const t = document.createElement("div");
        t.className = "chat-item-title";
        t.textContent = c.titulo || "Novo chat";
        const m = document.createElement("div");
        m.className = "chat-item-meta";
        m.textContent = c.preview || c.atualizado_em || "";
        txt.append(t, m);

        const acts = document.createElement("div");
        acts.className = "chat-item-actions";
        const bPin = document.createElement("button");
        bPin.className = "chat-act-btn";
        bPin.title = c.fixado ? "Desafixar" : "Fixar no topo";
        bPin.textContent = c.fixado ? "★" : "☆";
        bPin.onclick = (ev) => { ev.stopPropagation(); window.fixarChatUI(c.id, !c.fixado); };

        const bRen = document.createElement("button");
        bRen.className = "chat-act-btn";
        bRen.title = "Renomear";
        bRen.textContent = "✎";
        bRen.onclick = (ev) => { ev.stopPropagation(); window.abrirRenameModal(c.id, c.titulo); };

        const bDel = document.createElement("button");
        bDel.className = "chat-act-btn del";
        bDel.title = "Excluir conversa";
        bDel.textContent = "×";
        bDel.onclick = (ev) => { ev.stopPropagation(); window.excluirChatUI(c.id); };

        acts.append(bPin, bRen, bDel);
        el.append(txt, acts);
        chatListWrap.appendChild(el);
      }
    };

    desenharGrupo("Fixados", fixados);
    desenharGrupo("Conversas", normais);
    if (!chatsCache.length) {
      const vazio = document.createElement("div");
      vazio.className = "sb-group-label";
      vazio.textContent = "Nenhuma conversa encontrada";
      chatListWrap.appendChild(vazio);
    }

    const ativo = chatsCache.find((c) => c.id === chatAtivoId);
    if (ativo && secaoAtual === "chats" && stageTitle) {
      stageTitle.textContent = ativo.titulo || "Novo chat";
    }
  }

  function renderMensagensAtivas(lista) {
    // Cards de aprovação pendentes chegam do Python possivelmente ANTES do init do Studio
    // terminar; limpar o chat sem guardá-los fazia o card sumir e a ação expirar recusada.
    const cartoes = Array.from(chatMessages.querySelectorAll(".msg-row")).filter((r) => r.querySelector(".approval-card .card-actions"));
    chatMessages.innerHTML = "";
    const msgs = Array.isArray(lista) ? lista : [];
    if (emptyWelcome) emptyWelcome.hidden = msgs.length > 0 || cartoes.length > 0;
    for (const m of msgs) {
      appendMensagemDOM(m.role, m.conteudo, m.origem || "", m.ms);
    }
    for (const c of cartoes) chatMessages.appendChild(c);
    messagesScroll.scrollTop = messagesScroll.scrollHeight;
  }

  function setFeedback(id, msg) {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = String(msg || "");
    if (msg) setTimeout(() => { if (el.textContent === msg) el.textContent = ""; }, 4500);
  }

  // --- NAVEGAÇÃO ENTRE SEÇÕES (3 SEÇÕES LIMPAS + SUB-ABAS) ---
  window.alternarSidebar = function() {
    const recolher = !sidebar.classList.contains("recolhida");
    sidebar.classList.toggle("recolhida", recolher);
    if (btnExpandSb) btnExpandSb.hidden = !recolher;
  };

  window.definirSubAbaConexoes = function(sub) {
    const alvo = (sub === "mcp" || sub === "plugins") ? sub : "remoto";
    const panes = { remoto: "paneConRemoto", mcp: "paneConMcp", plugins: "paneConPlugins" };
    const btns = { remoto: "subConRemoto", mcp: "subConMcp", plugins: "subConPlugins" };
    for (const k of Object.keys(panes)) {
      const p = document.getElementById(panes[k]);
      const b = document.getElementById(btns[k]);
      if (p) p.hidden = k !== alvo;
      if (b) b.classList.toggle("ativo", k === alvo);
    }
  };

  window.definirSubAbaConfig = function(sub) {
    const alvo = sub === "biometria" ? "biometria" : "geral";
    const panes = { geral: "paneCfgGeral", biometria: "paneCfgBio" };
    const btns = { geral: "subCfgGeral", biometria: "subCfgBio" };
    for (const k of Object.keys(panes)) {
      const p = document.getElementById(panes[k]);
      const b = document.getElementById(btns[k]);
      if (p) p.hidden = k !== alvo;
      if (b) b.classList.toggle("ativo", k === alvo);
    }
  };

  window.irParaSecao = async function(secao, subAba = "") {
    // Mapeia atalhos antigos ('remoto', 'mcp', 'biometria') para as 3 seções unificadas
    let destino = secao;
    let sub = subAba;
    if (secao === "remoto" || secao === "mcp" || secao === "plugins") {
      destino = "conexoes";
      sub = secao;
    } else if (secao === "biometria") {
      destino = "config";
      sub = "biometria";
    }
    const validas = { chats: "secChats", workspace: "secWorkspace", conexoes: "secConexoes", config: "secConfig" };
    const navs = { chats: "navChats", workspace: "navWorkspace", conexoes: "navConexoes", config: "navConfig" };
    const titulos = {
      chats: (chatsCache.find((c) => c.id === chatAtivoId)?.titulo) || "Novo chat",
      workspace: "Workspace J.A.R.V.I.S.",
      conexoes: "Conexões & Remoto",
      config: "Configurações & Voz",
    };
    secaoAtual = validas[destino] ? destino : "chats";
    for (const k of Object.keys(validas)) {
      const s = document.getElementById(validas[k]);
      const n = document.getElementById(navs[k]);
      if (s) s.hidden = k !== secaoAtual;
      if (n) n.classList.toggle("ativo", k === secaoAtual);
    }
    if (stageTitle) stageTitle.textContent = titulos[secaoAtual];
    if (secaoAtual === "workspace") {
      await carregarWorkspaceStudio();
    }
    if (secaoAtual === "conexoes") {
      if (sub) window.definirSubAbaConexoes(sub);
      await carregarHubStudio();
    }
    if (secaoAtual === "config") {
      if (sub) window.definirSubAbaConfig(sub);
      await carregarConfigStudio();
      await carregarBiometriaStudio();
    }
  };

  // --- MULTI-CHAT ---
  window.chatsAtualizados = async function() {
    if (!api() || typeof api().chats_listar !== "function") return;
    try {
      const busca = chatSearch ? chatSearch.value : "";
      const res = await api().chats_listar(busca);
      if (res) {
        chatAtivoId = res.ativo_id || chatAtivoId;
        chatsCache = res.chats || [];
        renderListaChats();
      }
    } catch (_) {}
  };

  window.criarNovoChat = async function() {
    if (!api() || typeof api().chat_criar !== "function") return;
    const res = await api().chat_criar("Novo chat");
    if (res && res.ok && res.chat) {
      chatAtivoId = res.chat.id;
      await window.chatsAtualizados();
      renderMensagensAtivas([]);
      await window.irParaSecao("chats");
      if (composerInput) composerInput.focus();
    }
  };

  window.selecionarChatUI = async function(chatId) {
    if (!api() || typeof api().chat_selecionar !== "function") return;
    const res = await api().chat_selecionar(chatId);
    if (res && res.ok) {
      chatAtivoId = res.chat.id;
      renderListaChats();
      renderMensagensAtivas(res.mensagens || []);
      await window.irParaSecao("chats");
      if (composerInput) composerInput.focus();
    }
  };

  window.fixarChatUI = async function(chatId, fixado) {
    if (!api() || typeof api().chat_fixar !== "function") return;
    await api().chat_fixar(chatId, Boolean(fixado));
    await window.chatsAtualizados();
  };

  window.abrirRenameModal = function(chatId, tituloAtual) {
    renameTargetId = chatId;
    if (renameInput) {
      renameInput.value = tituloAtual || "";
      renameModal.hidden = false;
      renameInput.focus();
      renameInput.select();
    }
  };

  window.fecharRenameModal = function() {
    renameTargetId = null;
    if (renameModal) renameModal.hidden = true;
  };

  window.confirmarRenameChat = async function() {
    const novo = (renameInput?.value || "").trim();
    if (!renameTargetId || !novo) { window.fecharRenameModal(); return; }
    if (api() && typeof api().chat_renomear === "function") {
      await api().chat_renomear(renameTargetId, novo);
      await window.chatsAtualizados();
    }
    window.fecharRenameModal();
  };

  window.excluirChatUI = async function(chatId) {
    if (!api() || typeof api().chat_excluir !== "function") return;
    const res = await api().chat_excluir(chatId);
    if (res && res.ok) {
      chatAtivoId = res.ativo_id || null;
      await window.chatsAtualizados();
      if (chatAtivoId) await window.selecionarChatUI(chatAtivoId);
    }
  };

  // --- ENVIO & COMPOSER ---
  function autoResizeComposer() {
    if (!composerInput) return;
    composerInput.style.height = "auto";
    composerInput.style.height = Math.min(160, composerInput.scrollHeight) + "px";
  }

  function definirImagemAnexada(dataUrl, rotulo = "Imagem pronta para análise") {
    imagemAnexadaDataUrl = String(dataUrl || "");
    if (imgPreviewThumb && imagemAnexadaDataUrl) imgPreviewThumb.src = imagemAnexadaDataUrl;
    if (imgPreviewName) imgPreviewName.textContent = rotulo;
    if (imgPreviewBar) imgPreviewBar.hidden = !imagemAnexadaDataUrl;
  }

  function compactarArquivoImagem(file, rotulo = "Imagem anexada") {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const maxW = 1280;
        const escala = img.width > maxW ? (maxW / img.width) : 1;
        const c = document.createElement("canvas");
        c.width = Math.max(1, Math.round(img.width * escala));
        c.height = Math.max(1, Math.round(img.height * escala));
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        definirImagemAnexada(c.toDataURL("image/jpeg", 0.82), rotulo);
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  }

  window.escolherImagemChat = function() {
    if (imgFileInput) imgFileInput.click();
  };

  window.removerImagemAnexada = function() {
    definirImagemAnexada("");
    if (imgFileInput) imgFileInput.value = "";
  };

  window.anexarPrintTelaChat = async function() {
    if (!api() || typeof api().capturar_tela_para_chat !== "function") return;
    window.aviso("Capturando tela…");
    const r = await api().capturar_tela_para_chat();
    window.aviso("");
    if (r && r.ok && r.data_url) {
      definirImagemAnexada(r.data_url, "Print da tela anexada");
      if (composerInput) composerInput.focus();
    }
  };

  window.mudarModoAprovacaoUI = async function(modo) {
    if (api() && typeof api().definir_modo_aprovacao === "function") {
      await api().definir_modo_aprovacao(modo);
    }
  };

  window.modoAprovacaoAtualizado = function(modo) {
    if (selModoAprovacao && modo) selModoAprovacao.value = modo;
  };

  window.pedirAprovacao = function(reqId, acao, detalhe, chatId = null) {
    if (chatId && chatAtivoId && chatId !== chatAtivoId) return;
    if (emptyWelcome) emptyWelcome.hidden = true;
    const row = document.createElement("div");
    row.className = "msg-row jarvis";
    const card = document.createElement("div");
    card.className = "approval-card";

    const tit = document.createElement("div");
    tit.className = "approval-title";
    tit.textContent = `J.A.R.V.I.S. quer executar: ${acao}`;
    const det = document.createElement("pre");
    det.className = "approval-detail";
    det.textContent = String(detalhe || "");
    const btns = document.createElement("div");
    btns.className = "card-actions";
    const st = document.createElement("div");
    st.className = "approval-status";

    const responder = async (dec, label) => {
      btns.remove();
      st.textContent = label;
      if (api() && typeof api().responder_aprovacao === "function") {
        await api().responder_aprovacao(reqId, dec);
      }
    };

    const opcoes = [
      ["uma_vez", "Aprovar esta vez", "btn-primary", "Aprovado para esta ação."],
      ["chat", "Aprovar só neste chat", "btn-ghost", "Aprovado para toda esta conversa."],
      ["tudo", "Aprovar tudo", "btn-ghost", "Acesso total ativado."],
      ["recusar", "Recusar", "btn-ghost danger", "Operação recusada."],
    ];
    for (const [dec, txt, cls, msgFim] of opcoes) {
      const b = document.createElement("button");
      b.className = cls;
      b.textContent = txt;
      b.onclick = () => responder(dec, msgFim);
      btns.appendChild(b);
    }
    card.append(tit, det, btns, st);
    row.appendChild(card);
    chatMessages.appendChild(row);
    messagesScroll.scrollTop = messagesScroll.scrollHeight;
  };

  window.enviarDoComposer = async function() {
    const txt = (composerInput?.value || "").trim();
    const img = imagemAnexadaDataUrl || "";
    if (!txt && !img) return;
    composerInput.value = "";
    autoResizeComposer();
    window.removerImagemAnexada();
    if (secaoAtual !== "chats") await window.irParaSecao("chats");
    if (api() && typeof api().enviar_comando === "function") {
      await api().enviar_comando(txt, chatAtivoId, img || null);
    }
  };

  window.enviarSugestao = async function(texto) {
    if (!texto) return;
    if (texto.endsWith(" ")) {
      await window.irParaSecao("chats");
      composerInput.value = texto;
      autoResizeComposer();
      composerInput.focus();
      return;
    }
    await window.irParaSecao("chats");
    if (api() && typeof api().enviar_comando === "function") {
      await api().enviar_comando(texto, chatAtivoId);
    }
  };

  window.toggleMicStudio = async function() {
    micAtivo = !micAtivo;
    if (btnStudioMic) btnStudioMic.classList.toggle("ativo", micAtivo);
    if (studioMicLabel) studioMicLabel.textContent = micAtivo ? "Ouvindo…" : "Mic";
    if (api() && typeof api().alternar_microfone === "function") {
      await api().alternar_microfone(micAtivo);
    }
  };

  window.alternarDitadoStudio = async function() {
    if (!api() || typeof api().alternar_modo_ditado !== "function") return;
    const r = await api().alternar_modo_ditado();
    window.modoDitadoAtualizado(Boolean(r?.ativo));
  };

  window.modoDitadoAtualizado = function(ativo) {
    const btn = document.getElementById("btnStudioDitado");
    const lbl = document.getElementById("studioDitadoLabel");
    if (btn) btn.classList.toggle("ativo", Boolean(ativo));
    if (lbl) lbl.textContent = ativo ? "Ditado ON" : "Ditado";
  };

  window.alternarSkydiveStudio = async function() {
    if (!api() || typeof api().alternar_skydive !== "function") return;
    const r = await api().alternar_skydive();
    window.skydiveAtualizado(Boolean(r?.ativo));
  };

  window.skydiveAtualizado = function(ativo) {
    const btn = document.getElementById("btnStudioSkydive");
    const lbl = document.getElementById("studioSkydiveLabel");
    if (btn) btn.classList.toggle("ativo", Boolean(ativo));
    if (lbl) lbl.textContent = ativo ? "Skydive ON" : "Skydive";
  };

  window.skydiveStatus = function(janela) {
    if (janela) window.aviso(`Skydive Ao Vivo • ${janela} (2× Esc p/ parar)`);
  };

  window.gerarQrRemotoStudio = async function() {
    if (!api() || typeof api().hub_qrcode_remoto !== "function") return;
    const r = await api().hub_qrcode_remoto();
    const wrap = document.getElementById("stQrWrap");
    const img = document.getElementById("stQrImg");
    const urlEl = document.getElementById("stQrUrl");
    if (r?.ok && wrap && img) {
      img.src = r.data_url;
      if (urlEl) urlEl.textContent = r.url || "";
      wrap.hidden = false;
    }
  };

  // --- WORKSPACE (KANBAN, ROTINAS, FINANÇAS, KEEP) ---
  async function carregarWorkspaceStudio() {
    if (!api() || typeof api().workspace_resumo !== "function") return;
    const d = await api().workspace_resumo();
    if (!d) return;
    const finEl = document.getElementById("wsFinResumo");
    if (finEl && d.financas) finEl.textContent = d.financas.mensagem || "Sem lançamentos.";

    const tList = document.getElementById("wsTaskList");
    if (tList) {
      tList.innerHTML = "";
      const itens = d.tarefas || [];
      if (!itens.length) {
        tList.innerHTML = '<div class="card-desc">Nenhuma tarefa no Kanban ainda.</div>';
      } else {
        for (const t of itens.slice(0, 14)) {
          const row = document.createElement("div");
          row.className = "item-row";
          const info = document.createElement("div");
          info.className = "item-main";
          const tit = document.createElement("div");
          tit.className = "item-title";
          tit.textContent = `#${t.id} [${String(t.prioridade || "").toUpperCase()} • ${t.status}] ${t.titulo}`;
          info.appendChild(tit);

          const acts = document.createElement("div");
          acts.className = "item-actions";
          if (t.status !== "feito") {
            const bRun = document.createElement("button");
            bRun.className = "btn-ghost";
            bRun.textContent = "Executar IA";
            bRun.onclick = async () => {
              await api().workspace_executar_tarefa(t.id, t.titulo);
              await window.irParaSecao("chats");
            };
            const bDone = document.createElement("button");
            bDone.className = "btn-primary";
            bDone.textContent = "Concluir";
            bDone.onclick = async () => {
              await api().workspace_mover_tarefa(t.id, "feito");
              await carregarWorkspaceStudio();
            };
            acts.append(bRun, bDone);
          }
          row.append(info, acts);
          tList.appendChild(row);
        }
      }
    }

    const kList = document.getElementById("wsKeepList");
    if (kList) {
      kList.innerHTML = "";
      const notas = d.keep || [];
      if (!notas.length) {
        kList.innerHTML = '<div class="card-desc">Nenhuma nota Keep salva ainda.</div>';
      } else {
        for (const n of notas.slice(0, 12)) {
          const row = document.createElement("div");
          row.className = "item-row";
          const info = document.createElement("div");
          info.className = "item-main";
          const tit = document.createElement("div");
          tit.className = "item-title";
          tit.textContent = (n.fixada ? "★ " : "") + (n.titulo || "Nota");
          const sub = document.createElement("div");
          sub.className = "item-sub";
          sub.textContent = n.conteudo || "";
          info.append(tit, sub);
          row.appendChild(info);
          kList.appendChild(row);
        }
      }
    }
  }

  window.criarTarefaStudio = async function() {
    const inp = document.getElementById("wsTaskTit");
    const prio = document.getElementById("wsTaskPrio")?.value || "media";
    const tit = (inp?.value || "").trim();
    if (!tit) return;
    const r = await api().workspace_criar_tarefa(tit, "Geral", prio);
    if (r?.ok && inp) inp.value = "";
    setFeedback("wsFeedback", r?.mensagem || "Tarefa criada.");
    await carregarWorkspaceStudio();
  };

  window.rodarRotinaStudio = async function(nome) {
    setFeedback("wsFeedback", `Executando rotina '${nome}'…`);
    const r = await api().workspace_rodar_rotina(nome);
    setFeedback("wsFeedback", r?.mensagem || "Rotina concluída.");
    await carregarWorkspaceStudio();
  };

  window.salvarFinancaStudio = async function() {
    const tipo = document.getElementById("wsFinTipo")?.value || "despesa";
    const valEl = document.getElementById("wsFinVal");
    const catEl = document.getElementById("wsFinCat");
    const val = parseFloat(valEl?.value || "0");
    if (!val || val <= 0) { setFeedback("wsFeedback", "Informe um valor maior que zero."); return; }
    const cat = (catEl?.value || "Geral").trim();
    const r = await api().workspace_registrar_financa(tipo, val, cat, cat);
    if (r?.ok) { if (valEl) valEl.value = ""; if (catEl) catEl.value = ""; }
    setFeedback("wsFeedback", r?.mensagem || "Lançamento salvo.");
    await carregarWorkspaceStudio();
  };

  window.salvarKeepStudio = async function() {
    const tEl = document.getElementById("wsKeepTit");
    const cEl = document.getElementById("wsKeepTxt");
    const tit = (tEl?.value || "").trim();
    const txt = (cEl?.value || "").trim();
    if (!tit && !txt) return;
    const r = await api().workspace_salvar_keep(tit || txt.slice(0, 32), txt);
    if (r?.ok) { if (tEl) tEl.value = ""; if (cEl) cEl.value = ""; }
    setFeedback("wsFeedback", r?.mensagem || "Nota salva.");
    await carregarWorkspaceStudio();
  };

  window.pararFalaStudio = async function() {
    if (api() && typeof api().parar === "function") await api().parar();
  };

  window.flutuarNoTopo = async function() {
    if (api() && typeof api().ir_para_topo === "function") {
      await api().ir_para_topo(false);
    }
  };

  window.abrirChamadaNoTopo = async function() {
    if (api() && typeof api().ativar_chamada_topo === "function") {
      await api().ativar_chamada_topo();
    }
  };

  window.compactarSessaoUI = async function() {
    if (!api() || typeof api().compactar_memoria_sessao !== "function") return;
    const res = await api().compactar_memoria_sessao();
    const msg = res && res.compactado
      ? `Contexto compactado (${res.chars_antes} → ${res.chars_depois} chars).`
      : "Contexto já está enxuto.";
    setFeedback("cfgFeedback", msg);
    window.aviso(msg);
  };

  // --- HUB REMOTO + MCP + PLUGINS ---
  async function carregarHubStudio(dadosPre = null) {
    if (!dadosPre && (!api() || typeof api().hub_resumo !== "function")) return;
    const dados = dadosPre || await api().hub_resumo();
    if (!dados) return;

    const rem = dados.remoto || {};
    const btnRem = document.getElementById("stBtnRemoto");
    if (btnRem) {
      btnRem.textContent = rem.ativo ? "Desligar Remoto" : "Ligar Remoto";
      btnRem.classList.toggle("ativo", Boolean(rem.ativo));
    }
    if (remotoDot) {
      remotoDot.textContent = rem.ativo ? "ON" : "OFF";
      remotoDot.classList.toggle("on", Boolean(rem.ativo));
    }
    const desc = document.getElementById("stRemotoDesc");
    if (desc) desc.textContent = rem.ativo ? `Ativo na porta ${rem.porta || 8765} • Pronto para celular/Tailscale` : "Desligado • 0 MB RAM em repouso";
    const tok = document.getElementById("stRemotoToken");
    if (tok) tok.textContent = rem.token_configurado ? `Ativo (${rem.token_mascara})` : "Não configurado — gere um token";
    const ts = document.getElementById("stUrlTailscale");
    const lan = document.getElementById("stUrlLan");
    const loc = document.getElementById("stUrlLocal");
    if (ts) ts.textContent = rem.tailscale || "Tailscale não detectado neste PC";
    if (lan) lan.textContent = rem.lan || "Sem IP Wi-Fi/LAN detectado";
    if (loc) loc.textContent = rem.local || "http://127.0.0.1:8765/painel";

    const mcp = dados.mcp || {};
    const sdk = document.getElementById("stMcpSdk");
    if (sdk) sdk.textContent = mcp.sdk_instalado ? "SDK MCP OK" : "SDK não instalado";

    const pGrid = document.getElementById("stMcpPresets");
    if (pGrid) {
      pGrid.innerHTML = "";
      for (const p of (mcp.presets || [])) {
        const card = document.createElement("div");
        card.className = "cat-card";
        card.innerHTML = `<div class="cat-head"><span class="cat-title"></span><button class="btn-ghost"></button></div><div class="cat-desc"></div>`;
        card.querySelector(".cat-title").textContent = p.titulo;
        card.querySelector(".cat-desc").textContent = p.descricao;
        const b = card.querySelector("button");
        b.textContent = p.instalado ? "Conectado" : "Adicionar";
        b.disabled = Boolean(p.instalado);
        b.onclick = async () => {
          const r = await api().hub_mcp_preset(p.id);
          setFeedback("mcpFeedback", r?.mensagem || "Preset MCP adicionado.");
          await carregarHubStudio();
        };
        pGrid.appendChild(card);
      }
    }

    const mLista = document.getElementById("stMcpLista");
    if (mLista) {
      mLista.innerHTML = "";
      const servs = mcp.servidores || [];
      if (!servs.length) {
        mLista.innerHTML = '<div class="card-desc">Nenhum servidor MCP conectado ainda (0 MB RAM).</div>';
      }
      for (const s of servs) {
        const row = document.createElement("div");
        row.className = "list-row";
        const info = document.createElement("div");
        info.innerHTML = `<strong></strong> <span class="tag-pill"></span><div class="cat-desc"></div>`;
        info.querySelector("strong").textContent = s.name;
        info.querySelector(".tag-pill").textContent = s.transport;
        info.querySelector(".cat-desc").textContent = s.target || "";
        const grp = document.createElement("div");
        grp.className = "card-actions";
        const bTog = document.createElement("button");
        bTog.className = "btn-ghost";
        bTog.textContent = s.enabled ? "Pausar" : "Ativar";
        bTog.onclick = async () => {
          const r = await api().hub_mcp_alternar(s.name, !s.enabled);
          setFeedback("mcpFeedback", r?.mensagem || "Atualizado.");
          await carregarHubStudio();
        };
        const bTest = document.createElement("button");
        bTest.className = "btn-ghost";
        bTest.textContent = "Testar";
        bTest.onclick = async () => {
          setFeedback("mcpFeedback", `Testando '${s.name}'…`);
          const r = await api().hub_mcp_testar(s.name);
          setFeedback("mcpFeedback", r?.mensagem || "Concluído.");
        };
        const bDel = document.createElement("button");
        bDel.className = "btn-ghost danger";
        bDel.textContent = "Remover";
        bDel.onclick = async () => {
          const r = await api().hub_mcp_remover(s.name);
          setFeedback("mcpFeedback", r?.mensagem || "Removido.");
          await carregarHubStudio();
        };
        grp.append(bTog, bTest, bDel);
        row.append(info, grp);
        mLista.appendChild(row);
      }
    }

    const pl = dados.plugins || {};
    const plGrid = document.getElementById("stPluginsGrid");
    if (plGrid) {
      plGrid.innerHTML = "";
      for (const item of (pl.catalogo || [])) {
        const card = document.createElement("div");
        card.className = "cat-card";
        card.innerHTML = `<div class="cat-head"><span class="cat-title"></span><span class="tag-pill"></span></div><div class="cat-desc"></div><div class="card-actions"><button class="btn-ghost"></button></div>`;
        card.querySelector(".cat-title").textContent = item.titulo;
        card.querySelector(".tag-pill").textContent = item.categoria;
        card.querySelector(".cat-desc").textContent = item.descricao;
        const b = card.querySelector("button");
        b.textContent = item.instalado ? "Remover" : "Instalar";
        if (item.instalado) b.classList.add("danger");
        b.onclick = async () => {
          const r = item.instalado ? await api().hub_plugin_remover(item.id) : await api().hub_plugin_instalar(item.id);
          setFeedback("mcpFeedback", r?.mensagem || "Atualizado.");
          await carregarHubStudio();
        };
        plGrid.appendChild(card);
      }
    }

    const skList = document.getElementById("stSkillsList");
    if (skList) {
      skList.innerHTML = "";
      for (const sk of (pl.instalados_extras || [])) {
        const row = document.createElement("div");
        row.className = "list-row";
        const info = document.createElement("div");
        info.innerHTML = `<strong></strong> <span class="tag-pill"></span>`;
        info.querySelector("strong").textContent = sk.titulo;
        info.querySelector(".tag-pill").textContent = sk.categoria;
        row.appendChild(info);
        if (!sk.nativo) {
          const b = document.createElement("button");
          b.className = "btn-ghost danger";
          b.textContent = "Remover";
          b.onclick = async () => {
            const r = await api().hub_plugin_remover(sk.id);
            setFeedback("mcpFeedback", r?.mensagem || "Removido.");
            await carregarHubStudio();
          };
          row.appendChild(b);
        }
        skList.appendChild(row);
      }
    }
  }

  window.alternarRemotoStudio = async function() {
    const r = await api().hub_alternar_remoto();
    setFeedback("remotoFeedback", r?.mensagem || "Atualizado.");
    await carregarHubStudio();
  };

  window.copiarElStudio = async function(id) {
    const txt = (document.getElementById(id)?.textContent || "").trim();
    if (!txt.startsWith("http")) { setFeedback("remotoFeedback", "Endereço indisponível."); return; }
    try { await navigator.clipboard.writeText(txt); setFeedback("remotoFeedback", "Link copiado!"); } catch (_) {}
  };

  window.copiarTokenStudio = async function() {
    const r = await api().hub_obter_token_remoto(false);
    if (r?.token) {
      try { await navigator.clipboard.writeText(r.token); setFeedback("remotoFeedback", "Token Bearer copiado!"); } catch (_) {}
      await carregarHubStudio();
    }
  };

  window.rotacionarTokenStudio = async function() {
    const r = await api().hub_obter_token_remoto(true);
    if (r?.token) {
      try { await navigator.clipboard.writeText(r.token); } catch (_) {}
      setFeedback("remotoFeedback", "Novo token gerado e copiado!");
      await carregarHubStudio();
    }
  };

  window.adicionarMcpStudio = async function() {
    const nome = (document.getElementById("stMcpNome")?.value || "").trim();
    const tr = document.getElementById("stMcpTransp")?.value || "http";
    const alvo = (document.getElementById("stMcpAlvo")?.value || "").trim();
    if (!nome || !alvo) { setFeedback("mcpFeedback", "Preencha nome e URL/comando do MCP."); return; }
    const r = await api().hub_mcp_adicionar(nome, tr, alvo);
    setFeedback("mcpFeedback", r?.mensagem || "Salvo.");
    if (r?.ok) {
      document.getElementById("stMcpNome").value = "";
      document.getElementById("stMcpAlvo").value = "";
    }
    await carregarHubStudio();
  };

  window.baixarPluginStudio = async function() {
    const url = (document.getElementById("stPluginUrl")?.value || "").trim();
    const nome = (document.getElementById("stPluginNome")?.value || "").trim();
    if (!url) { setFeedback("mcpFeedback", "Cole uma URL HTTPS de plugin ou SKILL.md."); return; }
    setFeedback("mcpFeedback", "Baixando plugin…");
    const r = await api().hub_plugin_baixar_url(url, nome);
    setFeedback("mcpFeedback", r?.mensagem || "Concluído.");
    if (r?.ok) {
      document.getElementById("stPluginUrl").value = "";
      document.getElementById("stPluginNome").value = "";
    }
    await carregarHubStudio();
  };

  // --- BIOMETRIA ---
  function renderBiometriaBadges(bio) {
    if (!bio) return;
    const vb = document.getElementById("stVoiceSavedBadge");
    const fb = document.getElementById("stFaceSavedBadge");
    if (vb && bio.voz) {
      const v = bio.voz;
      vb.textContent = v.cadastrado
        ? `Salvo (${v.amostras || 1} amostras • ${v.atualizado_em || "OK"})`
        : "Não cadastrado";
    }
    if (fb && bio.rosto) {
      const f = bio.rosto;
      fb.textContent = f.cadastrado
        ? `Salvo${f.protegido_por_senha ? " • Cofre com senha" : ""} (${f.atualizado_em || "OK"})`
        : "Não cadastrado";
    }
  }

  async function carregarBiometriaStudio(bioPre = null) {
    if (!bioPre && (!api() || typeof api().biometria_status !== "function")) return;
    const dados = bioPre || await api().biometria_status();
    renderBiometriaBadges(dados);
  }

  window.biometriaAtualizada = function(dados) {
    renderBiometriaBadges(dados);
  };

  window.rodarBiometriaVozStudio = async function(modo) {
    if (stVoiceStatus) {
      stVoiceStatus.className = "bio-status estado-calibrando";
      stVoiceStatus.textContent = "Silenciando Jarvis em segundo plano e preparando captura inteligente (fale no seu ritmo)…";
    }
    if (api() && typeof api().executar_modal_voz === "function") {
      await api().executar_modal_voz(modo);
    }
  };

  window.ouvirPreviaVozStudio = async function() {
    if (api() && typeof api().testar_voz === "function") await api().testar_voz();
  };

  window.rodarBiometriaFacialStudio = async function(tipo) {
    const senha = (document.getElementById("stVaultPass")?.value || "").trim();
    if (api() && typeof api().acao_rapida_biometria === "function") {
      await api().acao_rapida_biometria(tipo, senha);
    }
  };

  window.salvarCofreStudio = async function() {
    const inp = document.getElementById("stVaultPass");
    const senha = (inp?.value || "").trim();
    if (senha.length < 4) {
      window.voiceModalEstado("erro", "Use pelo menos 4 caracteres para a senha do cofre.");
      return;
    }
    const r = await api().configurar_senha_cofre(senha);
    if (r?.ok && inp) inp.value = "";
  };

  // --- CONFIGURAÇÕES ---
  async function carregarConfigStudio(cfgPre = null) {
    if (!cfgPre && (!api() || typeof api().configuracao !== "function")) return;
    const cfg = cfgPre || await api().configuracao();
    if (!cfg) return;
    const selVoz = document.getElementById("stSelVoz");
    if (selVoz) {
      selVoz.innerHTML = "";
      for (const m of (cfg.modos || ["rapida", "mudo"])) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = ROTULOS_VOZ[m] || m;
        if (m === cfg.voz) opt.selected = true;
        selVoz.appendChild(opt);
      }
    }
    const selMov = document.getElementById("stSelMov");
    if (selMov) selMov.value = cfg.movimento || "vivo";
    if (window.__jarvisOrbController) window.__jarvisOrbController.setMovimento(cfg.movimento || "vivo");
    const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
    setChk("stChkWake", cfg.wake);
    setChk("stChkLocalStt", cfg.local_stt);
    setChk("stChkVoiceAuth", cfg.voice_auth);
    setChk("stChkFaceAuth", cfg.face_auth);
    setChk("stChkAuto", cfg.modo_autonomo);
    setChk("stChkAdmin", cfg.modo_admin);
    setChk("stChkDrive", cfg.gdrive_sync);
    if (selModoAprovacao && cfg.modo_aprovacao) selModoAprovacao.value = cfg.modo_aprovacao;

    const admEl = document.getElementById("stAdminInfo");
    const btnAdm = document.getElementById("btnReiniciarAdmin");
    if (admEl) admEl.textContent = cfg.eh_admin ? "Privilégio atual: Administrador (acesso total ao Windows)" : "Privilégio atual: Usuário padrão (sem acesso a pastas restritas)";
    if (btnAdm) btnAdm.hidden = Boolean(cfg.eh_admin);
    const wEl = document.getElementById("stWorkerInfo");
    if (wEl) wEl.textContent = cfg.worker_status || "descarregado";
    if (cfg.calibracao_tts) {
      const c = cfg.calibracao_tts;
      const pEl = document.getElementById("stTtsPitch");
      const pvEl = document.getElementById("stTtsPitchVal");
      const rEl = document.getElementById("stTtsRate");
      const rvEl = document.getElementById("stTtsRateVal");
      const uEl = document.getElementById("stVsUrl");
      const vEl = document.getElementById("stVsVoice");
      if (pEl) pEl.value = c.pitch_hz ?? -5;
      if (pvEl) pvEl.textContent = `${(c.pitch_hz ?? -5) >= 0 ? "+" : ""}${c.pitch_hz ?? -5}Hz`;
      if (rEl) rEl.value = c.rate_pct ?? 2;
      if (rvEl) rvEl.textContent = `${(c.rate_pct ?? 2) >= 0 ? "+" : ""}${c.rate_pct ?? 2}%`;
      if (uEl) uEl.value = c.voicestudio_url || "";
      if (vEl) vEl.value = c.voicestudio_voice || "jarvis";
      window.__promptVoiceDesign = c.prompt_voice_design || "";
    }
    renderPoolSaude(cfg.pool_saude || null);
    window.conectividade(cfg.conectividade || "online");
    window.syncStatus(Boolean(cfg.sync_pendente), cfg.sessoes_offline_acumuladas || 0);
  }

  window.aplicarCalibracaoVozStudio = async function(tocarPrevia = true) {
    if (!api() || typeof api().calibrar_voz_tts !== "function") return;
    const pitch = parseInt(document.getElementById("stTtsPitch")?.value || "-5", 10);
    const rate = parseInt(document.getElementById("stTtsRate")?.value || "2", 10);
    const vsUrl = (document.getElementById("stVsUrl")?.value || "").trim();
    const vsVoice = (document.getElementById("stVsVoice")?.value || "jarvis").trim();
    const r = await api().calibrar_voz_tts(pitch, rate, vsUrl, vsVoice);
    setFeedback("cfgFeedback", r?.mensagem || "Calibração salva.");
    if (r?.ok) {
      await carregarConfigStudio();
      if (tocarPrevia && typeof api().testar_voz === "function") await api().testar_voz();
    }
  };

  window.copiarPromptVoiceDesign = async function() {
    const txt = window.__promptVoiceDesign || "Voz masculina brasileira adulta, timbre grave, sereno e sofisticado, dicção clara de assistente de IA.";
    try {
      await navigator.clipboard.writeText(txt);
      setFeedback("cfgFeedback", "Prompt Voice Design copiado! Cole dentro do VoiceStudio -> Voice Design.");
    } catch (_) {
      setFeedback("cfgFeedback", txt);
    }
  };

  function renderPoolSaude(saude) {
    const badge = document.getElementById("stPoolBadge");
    if (!badge || !saude) return;
    const on = Number(saude.provedores_online_ativos || 0);
    const rot = Number(saude.modelos_em_rotacao || 0);
    const offTxt = saude.offline_disponivel ? `Offline pronto (${saude.offline_modelos_qtd || 1})` : "Offline aguardando Ollama";
    badge.textContent = `${on} fontes ativas (${rot} rotas) • ${offTxt}`;
  }

  window.salvarChavePoolStudio = async function() {
    if (!api() || typeof api().salvar_chave_pool !== "function") return;
    const prov = document.getElementById("stPoolProv")?.value || "GitHubModels";
    const inp = document.getElementById("stPoolKey");
    const chave = (inp?.value || "").trim();
    if (chave.length < 8) {
      setFeedback("cfgFeedback", "Cole uma chave válida (mínimo 8 caracteres).");
      return;
    }
    const r = await api().salvar_chave_pool(prov, chave);
    if (r?.ok && inp) inp.value = "";
    if (r?.saude) renderPoolSaude(r.saude);
    setFeedback("cfgFeedback", r?.mensagem || "Pool atualizado.");
  };

  window.reiniciarAdminStudio = async function() {
    if (!api() || typeof api().reiniciar_como_admin !== "function") return;
    setFeedback("cfgFeedback", "Solicitando elevação de Administrador (UAC)…");
    const r = await api().reiniciar_como_admin();
    setFeedback("cfgFeedback", r?.mensagem || "Concluído.");
  };

  window.salvarConfigStudio = async function() {
    const voz = document.getElementById("stSelVoz")?.value || "rapida";
    const mov = document.getElementById("stSelMov")?.value || "vivo";
    const wake = Boolean(document.getElementById("stChkWake")?.checked);
    const localStt = Boolean(document.getElementById("stChkLocalStt")?.checked);
    const voiceAuth = Boolean(document.getElementById("stChkVoiceAuth")?.checked);
    const faceAuth = Boolean(document.getElementById("stChkFaceAuth")?.checked);
    const auto = Boolean(document.getElementById("stChkAuto")?.checked);
    const admin = Boolean(document.getElementById("stChkAdmin")?.checked);
    const drive = Boolean(document.getElementById("stChkDrive")?.checked);
    const ok = await api().configurar(voz, wake, localStt, mov, auto, admin, faceAuth, null, voiceAuth, drive);
    // Mostra o modo que o backend realmente aplicou (autônomo = "tudo"; desligado = "sensiveis").
    try {
      const cfgAtual = typeof api().configuracao === "function" ? await api().configuracao() : null;
      if (selModoAprovacao && cfgAtual && cfgAtual.modo_aprovacao) selModoAprovacao.value = cfgAtual.modo_aprovacao;
    } catch (_e) { /* mantém o seletor como está */ }
    setFeedback("cfgFeedback", ok ? "Configurações salvas com sucesso!" : "Não foi possível salvar.");
  };

  window.sincronizarDriveStudio = async function() {
    setFeedback("cfgFeedback", "Sincronizando com Google Drive…");
    const r = await api().sincronizar_drive_agora();
    setFeedback("cfgFeedback", r?.resumo || (r?.ok ? "Sincronizado!" : "Falha ao sincronizar."));
  };

  // --- EVENTOS EM TEMPO REAL DO PYTHON (ESPELHADOS COM A BARRA DO TOPO) ---
  window.mensagem = function(role, texto, origem = "", ms = null, chatId = null, imgDataUrl = null) {
    if (chatId && chatAtivoId && chatId !== chatAtivoId) return;
    appendMensagemDOM(role, texto, origem, ms, imgDataUrl);
  };

  let turnoInicioMs = 0;
  let turnoClockId = null;

  function renderDrawerSteps() {
    const dList = document.getElementById("drawerStepsList");
    if (!dList) return;
    if (!passosTurnoAtual.length) {
      dList.innerHTML = '<div class="rd-empty">Ações recentes aparecerão aqui em tempo real.</div>';
      return;
    }
    dList.innerHTML = "";
    for (let i = 0; i < passosTurnoAtual.length; i++) {
      const el = document.createElement("div");
      const ativo = i === passosTurnoAtual.length - 1 && estadoAtual === "pensando";
      el.className = `rd-item ${ativo ? "ativo" : ""}`;
      el.textContent = `${ativo ? "●" : "✓"} ${passosTurnoAtual[i]}`;
      dList.appendChild(el);
    }
  }

  function renderPassosStudio() {
    const listaEl = document.getElementById("activityStepsList");
    if (listaEl) {
      listaEl.innerHTML = "";
      for (let i = 0; i < passosTurnoAtual.length; i++) {
        const item = document.createElement("div");
        const ativo = i === passosTurnoAtual.length - 1 && estadoAtual === "pensando";
        item.className = `activity-step ${ativo ? "ativo" : "feito"}`;
        item.textContent = `${ativo ? "●" : "✓"} ${passosTurnoAtual[i]}`;
        listaEl.appendChild(item);
      }
    }
    renderDrawerSteps();
    if (messagesScroll) messagesScroll.scrollTop = messagesScroll.scrollHeight;
  }

  window.estado = function(nome) {
    estadoAtual = nome || "idle";
    if (window.__jarvisOrbController) window.__jarvisOrbController.setEstado(estadoAtual);
    if (thinkingRow) thinkingRow.hidden = estadoAtual !== "pensando";
    if (estadoAtual === "pensando") {
      if (!turnoInicioMs) turnoInicioMs = Date.now();
      if (!passosTurnoAtual.length) passosTurnoAtual = ["Analisando seu pedido…"];
      if (!turnoClockId) {
        turnoClockId = setInterval(() => {
          const thTxt = document.getElementById("thinkingText");
          if (thTxt && turnoInicioMs) {
            const s = ((Date.now() - turnoInicioMs) / 1000).toFixed(1);
            const ultimo = passosTurnoAtual[passosTurnoAtual.length - 1] || "Trabalhando…";
            thTxt.textContent = `${ultimo} (${s} s)`;
          }
        }, 200);
      }
      renderPassosStudio();
    } else if (estadoAtual === "idle") {
      if (turnoClockId) { clearInterval(turnoClockId); turnoClockId = null; }
      turnoInicioMs = 0;
      passosTurnoAtual = [];
      const thTxt = document.getElementById("thinkingText");
      if (thTxt) thTxt.textContent = "Analisando seu pedido…";
      renderPassosStudio();
    }
    if (btnStudioStop) btnStudioStop.hidden = !(estadoAtual === "falando" || estadoAtual === "gerando");
    if (sbNetStatus) {
      const rede = document.body.dataset.rede === "offline" ? "Offline" : "Online";
      const mapa = { idle: "Pronto", ouvindo: "Ouvindo", pensando: "Executando…", gerando: "Gerando voz…", falando: "Falando" };
      sbNetStatus.textContent = `${rede} • ${mapa[estadoAtual] || estadoAtual}`;
      const ppSt = document.getElementById("ppStatusLine");
      if (ppSt) ppSt.textContent = `J.A.R.V.I.S. • ${rede} • ${mapa[estadoAtual] || estadoAtual}`;
    }
    const callSub = document.getElementById("callPopSub");
    if (callSub && studioChamadaEstado === "ativa") {
      const subMap = {
        ouvindo: "Ouvindo você… (pode falar normalmente)",
        pensando: "Processando seu comando…",
        gerando: "Preparando resposta de voz…",
        falando: "Falando… (pode interromper falando)",
        idle: "Em chamada — pronto para ouvir",
      };
      callSub.textContent = subMap[estadoAtual] || "Em chamada ativa";
    }
  };

  window.progressoAcao = function(texto) {
    const msg = String(texto || "").trim();
    if (!msg) return;
    if (!passosTurnoAtual.length || passosTurnoAtual[passosTurnoAtual.length - 1] !== msg) {
      passosTurnoAtual.push(msg);
      if (passosTurnoAtual.length > 14) passosTurnoAtual.shift();
    }
    const thTxt = document.getElementById("thinkingText");
    if (thTxt) thTxt.textContent = msg;
    renderPassosStudio();
  };

  window.nivelAudio = function(nivel) {
    if (window.__jarvisOrbController) window.__jarvisOrbController.setNivel(nivel);
  };

  window.aviso = function(texto) {
    const msg = String(texto || "").trim();
    if (stageAviso) {
      stageAviso.hidden = !msg;
      stageAviso.textContent = msg;
    }
  };

  window.microfone = function(val) {
    if (typeof val === "boolean") {
      micAtivo = val;
      if (btnStudioMic) btnStudioMic.classList.toggle("ativo", micAtivo);
      if (studioMicLabel) studioMicLabel.textContent = micAtivo ? "Ouvindo…" : "Mic";
      const mBtn = document.getElementById("btnCallPopMute");
      const mLbl = document.getElementById("callPopMuteLabel");
      if (mBtn) mBtn.classList.toggle("mutado", !micAtivo);
      if (mLbl) mLbl.textContent = micAtivo ? "Silenciar" : "Ativar mic";
    }
  };

  window.stats = function(cpu, ram) {
    if (sbStats) sbStats.textContent = `CPU ${cpu}% • RAM ${ram}%`;
  };

  window.rotaIA = function() {};

  window.workerStatus = function(status) {
    const wEl = document.getElementById("stWorkerInfo");
    if (wEl && status) wEl.textContent = String(status);
  };

  window.syncStatus = function(pendente, sessoes = 0) {
    if (!sbSyncBadge) return;
    const tem = Boolean(pendente);
    sbSyncBadge.hidden = !tem;
    if (tem) sbSyncBadge.textContent = sessoes > 0 ? `Sync (${sessoes})` : "Sync";
  };

  window.conectividade = function(status) {
    const off = status === "offline";
    document.body.dataset.rede = off ? "offline" : "online";
    if (stageOfflineBadge) stageOfflineBadge.hidden = !off;
    window.estado(estadoAtual);
  };

  window.voiceModalNivel = function(nivel) {
    if (stVoiceMeter) {
      const pct = Math.max(0, Math.min(100, Math.round(Number(nivel || 0) * 100)));
      stVoiceMeter.style.width = `${pct}%`;
    }
  };

  window.voiceModalEstado = function(estado, texto) {
    if (stVoiceStatus) {
      stVoiceStatus.className = `bio-status estado-${estado || "idle"}`;
      stVoiceStatus.textContent = String(texto || "");
    }
  };

  // --- EVENT LISTENERS ---
  if (stageTitle) {
    stageTitle.addEventListener("click", () => {
      if (secaoAtual !== "chats" || !chatAtivoId) return;
      const atual = chatsCache.find((c) => c.id === chatAtivoId);
      window.abrirRenameModal(chatAtivoId, atual ? atual.titulo : stageTitle.textContent);
    });
  }

  if (chatSearch) {
    chatSearch.addEventListener("input", () => window.chatsAtualizados());
  }

  if (imgFileInput) {
    imgFileInput.addEventListener("change", () => {
      const f = imgFileInput.files && imgFileInput.files[0];
      if (f) compactarArquivoImagem(f, f.name || "Imagem selecionada");
    });
  }

  if (composerInput) {
    composerInput.addEventListener("input", autoResizeComposer);
    composerInput.addEventListener("paste", (ev) => {
      const items = ev.clipboardData && ev.clipboardData.items;
      if (!items) return;
      for (const it of items) {
        if (it.type && it.type.startsWith("image/")) {
          const blob = it.getAsFile();
          if (blob) {
            ev.preventDefault();
            compactarArquivoImagem(blob, "Imagem colada da área de transferência");
            return;
          }
        }
      }
    });
    composerInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey) {
        ev.preventDefault();
        window.enviarDoComposer();
      }
    });
  }

  if (renameInput) {
    renameInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") window.confirmarRenameChat();
      if (ev.key === "Escape") window.fecharRenameModal();
    });
  }

  // --- CHAMADA RÁPIDA + PALETA DE COMANDOS (Ctrl+K) ---
  let studioChamadaEstado = "idle";
  let studioCallTimer = null;
  let studioCallSec = 0;

  function fmtCallTime(s) {
    const m = String(Math.floor(s / 60)).padStart(2, "0");
    const r = String(s % 60).padStart(2, "0");
    return `${m}:${r}`;
  }

  window.estadoChamada = function(est) {
    studioChamadaEstado = est || "idle";
    const btn = document.getElementById("btnStudioCall");
    const lbl = document.getElementById("studioCallLabel");
    const pop = document.getElementById("callPopover");
    const popTimer = document.getElementById("callPopTimer");
    const popSub = document.getElementById("callPopSub");
    const sbBadge = document.getElementById("sbCallBadge");
    if (studioCallTimer) {
      clearInterval(studioCallTimer);
      studioCallTimer = null;
    }
    if (btn) {
      btn.classList.remove("ligando", "ativa");
      if (studioChamadaEstado === "ligando") btn.classList.add("ligando");
      if (studioChamadaEstado === "ativa") btn.classList.add("ativa");
    }
    if (sbBadge) sbBadge.hidden = studioChamadaEstado === "idle";
    if (studioChamadaEstado === "ligando") {
      if (lbl) lbl.textContent = "Ligando…";
      if (pop) pop.hidden = false;
      if (popTimer) popTimer.textContent = "Ligando…";
      if (popSub) popSub.textContent = "Tocando chamada clássica…";
      if (window.__jarvisOrbController) window.__jarvisOrbController.setEstado("ouvindo");
    } else if (studioChamadaEstado === "ativa") {
      studioCallSec = 0;
      if (lbl) lbl.textContent = "00:00";
      if (pop) pop.hidden = false;
      if (popTimer) popTimer.textContent = "00:00";
      if (popSub) popSub.textContent = "Em chamada — pode falar normalmente";
      studioCallTimer = setInterval(() => {
        studioCallSec += 1;
        const fmt = fmtCallTime(studioCallSec);
        if (lbl) lbl.textContent = fmt;
        if (popTimer) popTimer.textContent = fmt;
      }, 1000);
    } else {
      if (lbl) lbl.textContent = "Ligar";
      if (pop) pop.hidden = true;
    }
  };

  window.escolherMidiaChat = async function() {
    if (!api() || typeof api().escolher_midia_para_chat !== "function") return;
    const r = await api().escolher_midia_para_chat();
    if (!r || !r.ok || !r.caminho) return;
    const verbo = r.tipo === "video" ? "Analise este vídeo (quadros e áudio)" : "Ouça e transcreva este áudio";
    await window.enviarSugestao(`${verbo}: ${r.caminho}`);
  };

  window.fecharPopovers = function() {
    const pp = document.getElementById("profilePopover");
    const pm = document.getElementById("composerPlusMenu");
    if (pp) pp.hidden = true;
    if (pm) pm.hidden = true;
  };

  window.alternarProfilePopover = function(ev) {
    if (ev) ev.stopPropagation();
    const pp = document.getElementById("profilePopover");
    const pm = document.getElementById("composerPlusMenu");
    if (pm) pm.hidden = true;
    if (pp) pp.hidden = !pp.hidden;
  };

  window.alternarComposerPlus = function(ev) {
    if (ev) ev.stopPropagation();
    const pm = document.getElementById("composerPlusMenu");
    const pp = document.getElementById("profilePopover");
    if (pp) pp.hidden = true;
    if (pm) pm.hidden = !pm.hidden;
  };

  window.alternarRightDrawer = function(forcar) {
    const rd = document.getElementById("rightDrawer");
    const btn = document.getElementById("btnToggleDrawer");
    if (!rd) return;
    const abrir = typeof forcar === "boolean" ? forcar : rd.hidden;
    rd.hidden = !abrir;
    if (btn) btn.classList.toggle("ativo", abrir);
    if (abrir) renderDrawerSteps();
  };

  window.bgAtualizado = function(lista) {
    const box = document.getElementById("drawerBgList");
    if (!box) return;
    const itens = Array.isArray(lista) ? lista : [];
    box.innerHTML = "";
    for (const j of itens.slice(0, 5)) {
      const d = document.createElement("div");
      d.className = `rd-item ${j.status === "rodando" ? "ativo" : ""}`;
      d.textContent = `${j.status === "rodando" ? "◌" : "✓"} ${j.titulo}`;
      box.appendChild(d);
    }
  };

  document.addEventListener("click", (ev) => {
    const t = ev.target;
    if (t && !t.closest("#profilePopover") && !t.closest("#btnProfileFooter") && !t.closest("#composerPlusMenu") && !t.closest("#btnComposerPlus")) {
      window.fecharPopovers();
    }
  });

  window.alternarChamadaStudio = async function() {
    if (!api()) return;
    if (studioChamadaEstado === "idle") {
      if (typeof api().iniciar_chamada_jarvis === "function") {
        await api().iniciar_chamada_jarvis();
      }
    } else if (typeof api().encerrar_chamada_jarvis === "function") {
      await api().encerrar_chamada_jarvis();
    }
  };

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  const CMD_PALETTE_ITEMS = [
    { titulo: "Ligar para o J.A.R.V.I.S.", desc: "Toque clássico + saudação + microfone ativo", keys: "ligar chamada voz falar", run: () => window.alternarChamadaStudio() },
    { titulo: "Novo chat", desc: "Abrir conversa limpa", keys: "novo chat conversa", run: () => window.criarNovoChat() },
    { titulo: "Skydive Ao Vivo (Ver Tela)", desc: "Acompanha a tela em tempo real (2× Esc para sair)", keys: "skydive tela ao vivo visao", run: () => window.alternarSkydiveStudio && window.alternarSkydiveStudio() },
    { titulo: "Capturar Print da Tela", desc: "Anexar screenshot limpa direto no chat", keys: "print screenshot captura imagem", run: () => window.anexarPrintTelaChat && window.anexarPrintTelaChat() },
    { titulo: "Modo Ditado Global", desc: "Transcreve sua fala e digita onde o cursor estiver", keys: "ditado escrever teclado microfone", run: () => window.alternarDitadoStudio && window.alternarDitadoStudio() },
    { titulo: "Validar Projeto de Código", desc: "Roda py_compile + testes no meu-jarvis", keys: "codigo validar testes programador bug", run: () => window.enviarSugestao("Valide o projeto de código meu-jarvis agora e me diga se há algum erro") },
    { titulo: "Mapear Arquivos de Código", desc: "Lista arquitetura do projeto com fd", keys: "mapear projeto codigo arquivos", run: () => window.enviarSugestao("Mapeie os arquivos principais do projeto meu-jarvis") },
    { titulo: "Escanear Rede Wi-Fi", desc: "Lista dispositivos conectados na rede local", keys: "wifi rede ip dispositivos scanner", run: () => window.enviarSugestao("Escaneie os dispositivos conectados na minha rede Wi-Fi agora") },
    { titulo: "Abrir Workspace (Kanban & Rotinas)", desc: "Tarefas, rotinas, finanças, agenda e notas", keys: "workspace kanban tarefas rotinas agenda", run: () => window.irParaSecao("workspace") },
    { titulo: "Acesso Remoto, Plugins & MCP", desc: "Controle pelo celular, QR Code e conectores", keys: "remoto celular plugins mcp hub", run: () => window.irParaSecao("conexoes") },
    { titulo: "Configurações, Voz & Pool de APIs", desc: "Ajustar pitch/ritmo da voz, VoiceStudio e chaves", keys: "config voz calibrar chaves nvidia groq", run: () => window.irParaSecao("config", "sistema") },
    { titulo: "Biometria (Voz & Rosto)", desc: "Calibração vocal e scanner facial", keys: "biometria rosto facial seguranca cofre", run: () => window.irParaSecao("config", "biometria") },
    { titulo: "Flutuar no Topo", desc: "Minimizar chat e ativar a pílula flutuante", keys: "flutuar topo minimizar barra", run: () => window.flutuarNoTopo() },
  ];

  let cmdFiltrados = CMD_PALETTE_ITEMS.slice();
  let cmdSelIdx = 0;

  function renderCmdPalette(termo) {
    const lista = document.getElementById("cmdPaletteList");
    if (!lista) return;
    const q = String(termo || "").trim().toLowerCase();
    cmdFiltrados = q
      ? CMD_PALETTE_ITEMS.filter((it) => `${it.titulo} ${it.desc} ${it.keys}`.toLowerCase().includes(q))
      : CMD_PALETTE_ITEMS.slice();
    if (cmdSelIdx >= cmdFiltrados.length) cmdSelIdx = 0;
    lista.innerHTML = "";
    if (!cmdFiltrados.length) {
      const vazio = document.createElement("div");
      vazio.className = "cmd-empty";
      vazio.textContent = "Nenhum comando encontrado.";
      lista.appendChild(vazio);
      return;
    }
    cmdFiltrados.forEach((it, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cmd-item" + (idx === cmdSelIdx ? " ativo" : "");
      const st = document.createElement("strong");
      st.textContent = it.titulo;
      const sp = document.createElement("span");
      sp.textContent = it.desc;
      btn.append(st, sp);
      btn.addEventListener("click", () => executarCmdPalette(idx));
      lista.appendChild(btn);
    });
  }

  function executarCmdPalette(idx) {
    const it = cmdFiltrados[idx];
    window.fecharCmdPalette();
    try {
      if (it && typeof it.run === "function") it.run();
    } catch (_) {}
  }

  window.abrirCmdPalette = function() {
    try {
      window.fecharPopovers();
      const modal = document.getElementById("cmdPaletteModal");
      const inp = document.getElementById("cmdPaletteInput");
      if (!modal) return;
      modal.hidden = false;
      cmdSelIdx = 0;
      renderCmdPalette("");
      if (inp) {
        inp.value = "";
        requestAnimationFrame(() => {
          try { inp.focus({ preventScroll: true }); } catch (_) {}
        });
      }
    } catch (_) {}
  };

  window.fecharCmdPalette = function() {
    const modal = document.getElementById("cmdPaletteModal");
    if (modal) modal.hidden = true;
  };

  const cmdInputEl = document.getElementById("cmdPaletteInput");
  if (cmdInputEl) {
    cmdInputEl.addEventListener("input", () => {
      cmdSelIdx = 0;
      renderCmdPalette(cmdInputEl.value);
    });
    cmdInputEl.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        if (cmdFiltrados.length) {
          cmdSelIdx = (cmdSelIdx + 1) % cmdFiltrados.length;
          renderCmdPalette(cmdInputEl.value);
        }
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        if (cmdFiltrados.length) {
          cmdSelIdx = (cmdSelIdx - 1 + cmdFiltrados.length) % cmdFiltrados.length;
          renderCmdPalette(cmdInputEl.value);
        }
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        executarCmdPalette(cmdSelIdx);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        window.fecharCmdPalette();
      }
    });
  }

  document.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "n") {
      ev.preventDefault();
      window.criarNovoChat();
    } else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      const modal = document.getElementById("cmdPaletteModal");
      if (modal && !modal.hidden) window.fecharCmdPalette();
      else window.abrirCmdPalette();
    } else if ((ev.ctrlKey || ev.metaKey) && ev.key === ",") {
      ev.preventDefault();
      window.fecharPopovers();
      window.irParaSecao("config", "sistema");
    } else if (ev.key === "Escape") {
      window.fecharPopovers();
      const modal = document.getElementById("cmdPaletteModal");
      if (modal && !modal.hidden) window.fecharCmdPalette();
    }
  });

  // Spotlight radial suave estilo Uiverse.io acompanhando o cursor nos cards iniciais
  document.querySelectorAll(".starter-card").forEach((card) => {
    card.addEventListener("pointermove", (ev) => {
      const r = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${ev.clientX - r.left}px`);
      card.style.setProperty("--my", `${ev.clientY - r.top}px`);
    });
  });

  // Captura automática de erros JS -> grava direto em logs/erros.log
  window.addEventListener("error", (ev) => {
    try {
      if (api() && typeof api().registrar_erro_js === "function") {
        api().registrar_erro_js(
          "studio",
          String(ev.message || "Erro JS"),
          String(ev.filename || "studio.js"),
          ev.lineno || 0,
          ev.error && ev.error.stack ? String(ev.error.stack) : ""
        );
      }
    } catch (_) {}
  });
  window.addEventListener("unhandledrejection", (ev) => {
    try {
      if (api() && typeof api().registrar_erro_js === "function") {
        const r = ev.reason;
        api().registrar_erro_js(
          "studio.promise",
          String((r && r.message) || r || "Promise rejeitada"),
          "studio.js",
          0,
          r && r.stack ? String(r.stack) : ""
        );
      }
    } catch (_) {}
  });

  window.addEventListener("pywebviewready", async () => {
    if (!api() || typeof api().studio_estado_inicial !== "function") return;
    try {
      const init = await api().studio_estado_inicial();
      if (!init) return;
      chatAtivoId = init.ativo_id || null;
      chatsCache = init.chats || [];
      renderListaChats();
      renderMensagensAtivas(init.mensagens || []);
      await carregarConfigStudio(init.config || null);
      await carregarHubStudio(init.hub || null);
      renderBiometriaBadges(init.biometria || null);
      await window.irParaSecao(init.secao || "chats");
      if (composerInput && (init.secao || "chats") === "chats") composerInput.focus();
    } catch (_) {}
  });
})();
