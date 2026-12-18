(() => {
  const api = () => window.pywebview && window.pywebview.api;

  let hudAberto = false;
  let modoMini = false;
  let micAtivo = false;
  let wakeAtivo = false;
let wakeMenuAberto = false;
  let estadoAtual = "idle";
  let ultimoErro = "";
  let estadoErroTimer = null;
  let movimentoAtual = "vivo";
  let chamadaEstado = "idle";
  let chamadaInicioMs = 0;
  let chamadaTimer = null;

  const body = document.body;
  const cmdInput = document.getElementById("cmd");
  const avisoBadge = document.getElementById("avisoBadge");
  const btnCall = document.getElementById("btnCall");
  const callLabel = document.getElementById("callLabel");
  const btnMic = document.getElementById("btnMic");
  const btnStop = document.getElementById("btnStop");
  const btnHud = document.getElementById("btnHud");
  const statusText = document.getElementById("statusText");
  const micLiveBar = document.getElementById("micLiveBar");
  const liveStepsFeed = document.getElementById("liveStepsFeed");
  const chatFeed = document.getElementById("chatFeed");
  let passosAoVivo = [];
  const miniLabel = document.getElementById("miniLabel");
  const offlineBadge = document.getElementById("offlineBadge");
  const syncBadge = document.getElementById("syncBadge");
  const hudPanel = document.getElementById("hudPanel");
  const chatEmptyState = document.getElementById("chatEmptyState");

  function syncBodyClasses() {
    body.classList.toggle("hud-aberto", hudAberto);
    body.classList.toggle("modo-mini", modoMini);
    body.dataset.view = modoMini ? "mini" : (hudAberto ? "orbe" : "barra");
    if (hudPanel) hudPanel.setAttribute("aria-hidden", String(!hudAberto || modoMini));
    if (btnMic) {
      btnMic.classList.toggle("ativo", micAtivo);
      btnMic.setAttribute("aria-pressed", String(micAtivo));
    }
    if (btnHud) btnHud.classList.toggle("aberto", hudAberto);
  }

  function atualizarTextoStatus() {
    if (estadoAtual === "falando") {
      if (statusText) statusText.textContent = "Falando";
      if (miniLabel) miniLabel.textContent = "FALANDO";
      if (btnStop) btnStop.hidden = false;
    } else if (estadoAtual === "gerando") {
      if (statusText) statusText.textContent = "Preparando voz…";
      if (miniLabel) miniLabel.textContent = "VOZ";
      if (btnStop) btnStop.hidden = false;
    } else if (estadoAtual === "erro") {
      if (statusText) statusText.textContent = ultimoErro || "Erro — veja o aviso";
      if (miniLabel) miniLabel.textContent = "ERRO";
      if (btnStop) btnStop.hidden = true;
    } else if (estadoAtual === "executando") {
      const passo = passosAoVivo.length ? passosAoVivo[passosAoVivo.length - 1] : "Executando ação…";
      if (statusText) statusText.textContent = passo;
      if (miniLabel) miniLabel.textContent = "EXECUTANDO";
      if (btnStop) btnStop.hidden = true;
    } else if (estadoAtual === "pensando") {
      const ultimoPasso = passosAoVivo.length ? passosAoVivo[passosAoVivo.length - 1] : "Analisando…";
      if (statusText) statusText.textContent = ultimoPasso;
      if (miniLabel) miniLabel.textContent = "PENSANDO";
      if (btnStop) btnStop.hidden = true;
    } else if (estadoAtual === "ouvindo" || micAtivo) {
      if (statusText) statusText.textContent = wakeAtivo ? "Aguardando 'Jarvis'" : "Ouvindo";
      if (miniLabel) miniLabel.textContent = "OUVINDO";
      if (btnStop) btnStop.hidden = true;
    } else {
      if (statusText) statusText.textContent = "Pronto";
      if (miniLabel) miniLabel.textContent = "J.A.R.V.I.S.";
      if (btnStop) btnStop.hidden = true;
    }
  }

  function renderPassosHUD() {
    if (!liveStepsFeed) return;
    if (!passosAoVivo.length) {
      liveStepsFeed.hidden = true;
      liveStepsFeed.innerHTML = "";
      return;
    }
    liveStepsFeed.hidden = false;
    liveStepsFeed.innerHTML = "";
    const ultimos = passosAoVivo.slice(-4);
    ultimos.forEach((txt, idx) => {
      const linha = document.createElement("div");
      const ativo = idx === ultimos.length - 1 && estadoAtual === "pensando";
      linha.className = `live-step-item ${ativo ? "ativo" : "feito"}`;
      linha.textContent = `${ativo ? "●" : "✓"} ${txt}`;
      liveStepsFeed.appendChild(linha);
    });
  }

  window.progressoAcao = function(texto) {
    const msg = String(texto || "").trim();
    if (!msg) return;
    if (!passosAoVivo.length || passosAoVivo[passosAoVivo.length - 1] !== msg) {
      passosAoVivo.push(msg);
      if (passosAoVivo.length > 10) passosAoVivo.shift();
    }
    // Passo de ferramenta durante o turno: indicador muda de "pensando" para "executando".
    if (estadoAtual === "pensando") {
      estadoAtual = "executando";
      body.classList.remove("estado-pensando");
      body.classList.add("estado-executando");
    }
    if (statusText) statusText.textContent = msg;
    window.aviso(msg.slice(0, 44));
    renderPassosHUD();
  };

  // Eventos reais do backend (Cerebro): memoria | provedor | ferramenta
  window.eventoCerebro = function(tipo, dados) {
    const rn = window.__redeNeural;
    if (!rn) return;
    if (tipo === "memoria") rn.ativarMemoria(dados);
    else if (tipo === "ferramenta") rn.ativarAcao(dados);
    else if (tipo === "provedor") rn.ativarProvedor(dados);
  };

  window.estado = function(nome, detalhe) {
    estadoAtual = nome || "idle";
    if (estadoErroTimer) { clearTimeout(estadoErroTimer); estadoErroTimer = null; }
    if (estadoAtual === "pensando" && !passosAoVivo.length) {
      passosAoVivo = ["Analisando seu pedido…"];
    } else if (estadoAtual === "idle") {
      passosAoVivo = [];
    } else if (estadoAtual === "erro") {
      ultimoErro = String(detalhe || "").trim().slice(0, 60);
      passosAoVivo = [];
      // Erro fica visível por 6 s e volta para "Pronto" sozinho.
      estadoErroTimer = setTimeout(() => { if (estadoAtual === "erro") window.estado("idle"); }, 6000);
    }
    body.classList.remove(
      "estado-idle",
      "estado-ouvindo",
      "estado-pensando",
      "estado-executando",
      "estado-erro",
      "estado-gerando",
      "estado-falando"
    );
    body.classList.add(`estado-${estadoAtual}`);
    if (window.__jarvisOrbController) window.__jarvisOrbController.setEstado(estadoAtual);
    if (window.__redeNeural) window.__redeNeural.setEstado(estadoAtual);
    atualizarTextoStatus();
    renderPassosHUD();
  };

  window.aviso = function(texto) {
    const msg = String(texto || "").trim();
    if (avisoBadge) {
      avisoBadge.hidden = !msg;
      avisoBadge.textContent = msg;
    }
  };

  window.microfone = function(val) {
    if (typeof val === "boolean") {
      micAtivo = val;
      if (btnMic) {
        btnMic.classList.toggle("ativo", micAtivo);
        btnMic.setAttribute("aria-pressed", String(micAtivo));
      }
      if (!micAtivo && micLiveBar) {
        micLiveBar.hidden = true;
        micLiveBar.textContent = "";
      }
      atualizarTextoStatus();
      return;
    }
    const msg = String(val || "").trim();
    if (micLiveBar) {
      micLiveBar.hidden = !msg || !micAtivo;
      micLiveBar.textContent = msg;
    }
  };

  window.nivelAudio = function(nivel) {
    if (window.__jarvisOrbController) window.__jarvisOrbController.setNivel(nivel);
    if (window.__redeNeural) window.__redeNeural.setNivel(nivel);
  };

  window.stats = function(cpu, ram) {
    const c = document.getElementById("statCpu");
    const r = document.getElementById("statRam");
    if (c) c.textContent = `CPU ${cpu}%`;
    if (r) r.textContent = `RAM ${ram}%`;
  };

  window.motorVoz = function(motor) {
    const m = String(motor || "").trim();
    const motoresFallback = ["Piper local", "SAPI5 local", "Kokoro Masc.", "Kokoro Fem.", "Kokoro PT-BR"];
    if (motoresFallback.includes(m)) {
      window.aviso(`Voz alternativa: ${m} (voz principal indisponível)`);
    }
  };

  window.rotaIA = function() {};

  window.workerStatus = function() {};

  window.syncStatus = function(pendente, sessoes = 0) {
    if (!syncBadge) return;
    const temPendencia = Boolean(pendente);
    syncBadge.hidden = !temPendencia;
    if (temPendencia) {
      const n = Number(sessoes || 0);
      syncBadge.textContent = n > 0 ? `Sync (${n})` : "Sync";
    }
  };

  window.conectividade = function(status) {
    const modoRede = status === "offline" ? "offline" : "online";
    body.dataset.rede = modoRede;
    if (offlineBadge) offlineBadge.hidden = modoRede !== "offline";
    if (modoRede === "offline") {
      window.aviso("Modo offline");
    } else if (avisoBadge && avisoBadge.textContent === "Modo offline") {
      window.aviso("");
    }
  };

  window.notificar = function(titulo, mensagem) {
    const msg = String(mensagem || titulo || "").trim();
    if (msg) window.aviso(msg.slice(0, 46));
  };

  window.mensagem = function(role, texto, origem = "", ms = null) {
    if (!chatFeed || !texto) return;
    if (chatEmptyState) chatEmptyState.hidden = true;
    const item = document.createElement("div");
    item.className = `msg ${role === "user" ? "user" : "jarvis"}`;

    if (role !== "user") {
      const meta = document.createElement("div");
      meta.className = "msg-meta";
      const badge = document.createElement("span");
      badge.className = "meta-badge";
      badge.textContent = "J.A.R.V.I.S.";
      meta.appendChild(badge);
      item.appendChild(meta);
    }

    const corpo = document.createElement("div");
    corpo.textContent = texto || "";
    item.appendChild(corpo);
    chatFeed.appendChild(item);
    chatFeed.scrollTop = chatFeed.scrollHeight;
  };

  window.expandir = async function(focar = false) {
    modoMini = false;
    hudAberto = true;
    syncBodyClasses();
    if (api()) await api().definir_modo("orbe", true);
    if (focar && cmdInput) cmdInput.focus();
  };

  window.animarEntradaTopo = function() {
    const bar = document.getElementById("topBar");
    if (!bar) return;
    bar.classList.remove("glide-in");
    void bar.offsetWidth;
    bar.classList.add("glide-in");
    setTimeout(() => bar.classList.remove("glide-in"), 520);
  };

  window.abrirChatSeparado = async function(secao = "chats") {
    if (api() && typeof api().abrir_studio === "function") {
      await api().abrir_studio(secao || "chats", false);
    }
  };

  window.abrirModalVoz = async function() {
    await window.abrirChatSeparado("config");
  };

  window.toggleHUD = async function() {
    modoMini = false;
    hudAberto = !hudAberto;
    syncBodyClasses();
    if (api()) await api().definir_modo(hudAberto ? "orbe" : "barra", true);
  };

  window.minimizar = async function() {
    modoMini = true;
    syncBodyClasses();
    if (api()) await api().definir_modo("mini", true);
  };

  window.restaurar = async function(focar = false) {
    modoMini = false;
    syncBodyClasses();
    if (api()) await api().definir_modo(hudAberto ? "orbe" : "barra", true);
    if (focar && cmdInput) cmdInput.focus();
  };

  window.toggleMic = async function() {
    micAtivo = !micAtivo;
    if (btnMic) {
      btnMic.classList.toggle("ativo", micAtivo);
      btnMic.setAttribute("aria-pressed", String(micAtivo));
    }
    if (!micAtivo) window.microfone("");
    atualizarTextoStatus();
    if (api()) await api().alternar_microfone(micAtivo);
  };

  window.pararFala = async function() { if (api()) await api().parar(); };
  window.fecharApp = async function() { if (api()) await api().fechar(); };

  window.ativarWakeDuplaPalma = async function() {
    const btn = document.getElementById("btnWake");
    const menu = document.getElementById("wakeMenu");
    if (!btn || !menu) return;
    if (wakeMenuAberto) {
      menu.hidden = true;
      wakeMenuAberto = false;
      return;
    }
    const r = btn.getBoundingClientRect();
    menu.style.left = Math.round(r.left) + "px";
    menu.style.top = Math.round(r.bottom + 7) + "px";
    menu.hidden = false;
    wakeMenuAberto = true;
    const handler = (e) => {
      if (!menu.contains(e.target) && e.target !== btn) {
        menu.hidden = true;
        wakeMenuAberto = false;
        document.removeEventListener("click", handler);
      }
    };
    setTimeout(() => document.addEventListener("click", handler), 50);
  };

  window.wakeAcao = async function(acao) {
    const menu = document.getElementById("wakeMenu");
    if (menu) { menu.hidden = true; wakeMenuAberto = false; }
    if (!api()) return;
    if (acao === "status") {
      try {
        const st = await api().wake_status();
        const mic = st.mic_ativo ? "mic aberto" : "mic fechado";
        const pausado = st.pausado ? "pausado" : "escutando";
        const armado = st.armado ? "armado" : "desligado";
        const badge = document.getElementById("avisoBadge");
        if (badge) {
          badge.textContent = `Wake: ${armado} • ${pausado} • ${mic}`;
          badge.hidden = false;
          setTimeout(() => { badge.hidden = true; }, 2500);
        }
      } catch (e) { /* status indisponível */ }
    } else if (acao === "pausar" || acao === "desarmar") {
      try { await api().wake_desarmar(); } catch (e) { /* ignorar */ }
    } else if (acao === "rearmar" || acao === "armar") {
      try { await api().wake_armar(); } catch (e) { /* ignorar */ }
    }
  };

  // Botão 📱: liga o painel remoto e abre o QR Code (com token) no navegador do PC.
  window.abrirQrRemoto = async function() {
    if (!api()) return;
    window.aviso("Abrindo QR do controle remoto…");
    try {
      const r = await api().abrir_qr_remoto();
      window.aviso(r && r.ok ? `Celular: ${r.lan || r.tailscale || "QR aberto"}` : (r && r.mensagem) || "Falha no painel remoto");
    } catch (e) {
      window.estado("erro", "Painel remoto falhou");
    }
  };

  // Indicador visual do detector de dupla palma (aceso só quando armado pelo usuário).
  window.wakeArmado = function(armado) {
    const btn = document.getElementById("btnWake");
    if (btn) {
      btn.classList.toggle("ativo", Boolean(armado));
      btn.setAttribute("aria-pressed", String(Boolean(armado)));
    }
    window.aviso(armado ? "Dupla palma armada" : "");
  };

  function atualizarRelogioChamada() {
    if (!callLabel) return;
    if (chamadaEstado === "ligando") {
      callLabel.textContent = "Ligando…";
      return;
    }
    if (chamadaEstado === "ativa") {
      const segs = Math.max(0, Math.floor((Date.now() - chamadaInicioMs) / 1000));
      const mm = String(Math.floor(segs / 60)).padStart(2, "0");
      const ss = String(segs % 60).padStart(2, "0");
      callLabel.textContent = `${mm}:${ss}`;
      return;
    }
    callLabel.textContent = "Ligar";
  }

  window.estadoChamada = function(est) {
    chamadaEstado = est || "idle";
    body.classList.remove("chamada-ligando", "chamada-ativa");
    if (chamadaTimer) { clearInterval(chamadaTimer); chamadaTimer = null; }
    if (chamadaEstado === "ligando") {
      body.classList.add("chamada-ligando");
      atualizarRelogioChamada();
    } else if (chamadaEstado === "ativa") {
      body.classList.add("chamada-ativa");
      chamadaInicioMs = Date.now();
      atualizarRelogioChamada();
      chamadaTimer = setInterval(atualizarRelogioChamada, 1000);
    } else {
      atualizarRelogioChamada();
    }
  };

  window.alternarChamada = async function() {
    if (!api()) return;
    if (chamadaEstado === "idle") {
      if (typeof api().iniciar_chamada_jarvis === "function") await api().iniciar_chamada_jarvis();
    } else {
      if (typeof api().encerrar_chamada_jarvis === "function") await api().encerrar_chamada_jarvis();
    }
  };
  window.skydiveAtualizado = function(ativo) { body.classList.toggle("skydive-ativo", Boolean(ativo)); };
  window.skydiveStatus = function(janela) {
    if (body.classList.contains("skydive-ativo") && janela) window.aviso(`Skydive • ${janela}`);
  };

  async function carregarConfigAtual() {
    if (!api() || typeof api().configuracao !== "function") return null;
    try { return await api().configuracao(); } catch (_) { return null; }
  }

  cmdInput.addEventListener("keydown", async (ev) => {
    if (ev.key === "Enter") {
      const texto = cmdInput.value.trim();
      if (!texto) return;
      cmdInput.value = "";
      await window.expandir();
      if (api()) await api().enviar_comando(texto);
    }
  });

  document.addEventListener("keydown", async (ev) => {
    if (ev.key === "Escape") {
      if (estadoAtual === "falando" || estadoAtual === "gerando") await window.pararFala();
    }
  });

  // Captura automática de erros JS na barra flutuante -> grava em logs/erros.log
  window.addEventListener("error", (ev) => {
    try {
      if (api() && typeof api().registrar_erro_js === "function") {
        api().registrar_erro_js(
          "hud",
          String(ev.message || "Erro JS"),
          String(ev.filename || "app.js"),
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
          "hud.promise",
          String((r && r.message) || r || "Promise rejeitada"),
          "app.js",
          0,
          r && r.stack ? String(r.stack) : ""
        );
      }
    } catch (_) {}
  });

  window.addEventListener("pywebviewready", async () => {
    const cfg = await carregarConfigAtual();
    if (cfg) {
      wakeAtivo = Boolean(cfg.wake);
      movimentoAtual = cfg.movimento || "vivo";
      body.classList.remove("motion-vivo", "motion-suave", "motion-parado");
      body.classList.add(`motion-${movimentoAtual}`);
      if (window.__jarvisOrbController) window.__jarvisOrbController.setMovimento(movimentoAtual);
      window.syncStatus(Boolean(cfg.sync_pendente), cfg.sessoes_offline_acumuladas || 0);
      syncBodyClasses();
      atualizarTextoStatus();
    }
  });

  syncBodyClasses();
  atualizarTextoStatus();
})();
