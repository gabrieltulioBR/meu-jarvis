(() => {
  const api = () => window.pywebview && window.pywebview.api;

  let hudAberto = false;
  let modoMini = false;
  let micAtivo = false;
  let wakeAtivo = false;
  let estadoAtual = "idle";
  let movimentoAtual = "vivo";

  const body = document.body;
  const cmdInput = document.getElementById("cmd");
  const avisoBadge = document.getElementById("avisoBadge");
  const btnMic = document.getElementById("btnMic");
  const btnStop = document.getElementById("btnStop");
  const btnWake = document.getElementById("btnWake");
  const wakeLabel = document.getElementById("wakeLabel");
  const btnHud = document.getElementById("btnHud");
  const statusText = document.getElementById("statusText");
  const micLiveBar = document.getElementById("micLiveBar");
  const chatFeed = document.getElementById("chatFeed");
  const miniLabel = document.getElementById("miniLabel");
  const voiceNameLabel = document.getElementById("voiceNameLabel");
  const routeBadge = document.getElementById("routeBadge");
  const workerBadge = document.getElementById("workerBadge");
  const settingsDrawer = document.getElementById("settingsDrawer");
  const hudPanel = document.getElementById("hudPanel");

  function syncBodyClasses() {
    body.classList.toggle("hud-aberto", hudAberto);
    body.classList.toggle("modo-mini", modoMini);
    body.dataset.view = modoMini ? "mini" : (hudAberto ? "orbe" : "barra");
    if (hudPanel) hudPanel.setAttribute("aria-hidden", String(!hudAberto || modoMini));
    btnMic.classList.toggle("ativo", micAtivo);
    btnMic.setAttribute("aria-pressed", String(micAtivo));
    btnHud.classList.toggle("aberto", hudAberto);
    btnWake.classList.toggle("ativo", wakeAtivo);
    wakeLabel.textContent = wakeAtivo ? "Só Jarvis" : "Livre";
  }

  function atualizarTextoStatus() {
    if (estadoAtual === "falando") {
      statusText.textContent = "Falando";
      miniLabel.textContent = "FALANDO";
      btnStop.hidden = false;
    } else if (estadoAtual === "gerando") {
      statusText.textContent = "Preparando voz...";
      miniLabel.textContent = "VOZ";
      btnStop.hidden = false;
    } else if (estadoAtual === "pensando") {
      statusText.textContent = "Processando...";
      miniLabel.textContent = "PENSANDO";
      btnStop.hidden = true;
    } else if (estadoAtual === "ouvindo" || micAtivo) {
      statusText.textContent = wakeAtivo ? "Aguardando 'Jarvis'" : "Ouvindo";
      miniLabel.textContent = "OUVINDO";
      btnStop.hidden = true;
    } else {
      statusText.textContent = "Pronto";
      miniLabel.textContent = "J.A.R.V.I.S.";
      btnStop.hidden = true;
    }
  }

  window.estado = function(nome) {
    estadoAtual = nome || "idle";
    body.classList.remove(
      "estado-idle",
      "estado-ouvindo",
      "estado-pensando",
      "estado-gerando",
      "estado-falando"
    );
    body.classList.add(`estado-${estadoAtual}`);
    if (window.__jarvisOrbController) window.__jarvisOrbController.setEstado(estadoAtual);
    atualizarTextoStatus();
  };

  window.aviso = function(texto) {
    const msg = String(texto || "").trim();
    avisoBadge.hidden = !msg;
    avisoBadge.textContent = msg;
  };

  window.microfone = function(val) {
    if (typeof val === "boolean") {
      micAtivo = val;
      btnMic.classList.toggle("ativo", micAtivo);
      btnMic.setAttribute("aria-pressed", String(micAtivo));
      if (!micAtivo) {
        micLiveBar.hidden = true;
        micLiveBar.textContent = "";
      }
      atualizarTextoStatus();
      return;
    }
    const msg = String(val || "").trim();
    micLiveBar.hidden = !msg || !micAtivo;
    micLiveBar.textContent = msg;
  };

  window.nivelAudio = function(nivel) {
    if (window.__jarvisOrbController) window.__jarvisOrbController.setNivel(nivel);
  };

  window.stats = function(cpu, ram) {
    document.getElementById("statCpu").textContent = `CPU ${cpu}%`;
    document.getElementById("statRam").textContent = `RAM ${ram}%`;
  };

  window.motorVoz = function(motor) {
    if (motor && voiceNameLabel) {
      voiceNameLabel.textContent = String(motor);
    }
  };

  window.rotaIA = function(rota) {
    if (routeBadge && rota) {
      routeBadge.textContent = String(rota);
    }
  };

  window.workerStatus = function(status) {
    if (workerBadge && status) {
      workerBadge.textContent = String(status);
    }
  };

  window.conectividade = function(status) {
    const modoRede = status === "offline" ? "offline" : "online";
    body.dataset.rede = modoRede;
    if (modoRede === "offline") {
      window.rotaIA("Offline");
      window.aviso("Modo offline ativo");
    } else if (avisoBadge.textContent === "Modo offline ativo") {
      window.aviso("");
    }
  };

  window.mensagem = function(role, texto, origem = "", ms = null) {
    const item = document.createElement("div");
    item.className = `msg ${role === "user" ? "user" : "jarvis"}`;

    if (role !== "user") {
      const meta = document.createElement("div");
      meta.className = "msg-meta";
      const badge = document.createElement("span");
      badge.className = "meta-badge";
      badge.textContent = "J.A.R.V.I.S.";
      meta.appendChild(badge);
      if (origem) {
        const rBadge = document.createElement("span");
        rBadge.className = "meta-route";
        rBadge.textContent = String(origem);
        meta.appendChild(rBadge);
      }
      if (ms !== null && ms !== undefined) {
        const tempo = document.createElement("span");
        tempo.textContent = `${(Number(ms) / 1000).toFixed(1)}s`;
        meta.appendChild(tempo);
      }
      const btnCopy = document.createElement("button");
      btnCopy.type = "button";
      btnCopy.className = "msg-copy-btn";
      btnCopy.textContent = "Copiar";
      btnCopy.title = "Copiar resposta";
      btnCopy.onclick = async () => {
        try {
          await navigator.clipboard.writeText(texto || "");
          btnCopy.textContent = "Copiado";
          setTimeout(() => { btnCopy.textContent = "Copiar"; }, 1400);
        } catch (_) {}
      };
      meta.appendChild(btnCopy);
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

  window.toggleHUD = async function() {
    modoMini = false;
    hudAberto = !hudAberto;
    syncBodyClasses();
    if (api()) await api().definir_modo(hudAberto ? "orbe" : "barra", true);
  };

  window.minimizar = async function() {
    settingsDrawer.hidden = true;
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
    btnMic.classList.toggle("ativo", micAtivo);
    btnMic.setAttribute("aria-pressed", String(micAtivo));
    if (!micAtivo) window.microfone("");
    atualizarTextoStatus();
    if (api()) await api().alternar_microfone(micAtivo);
  };

  window.toggleWake = async function() {
    wakeAtivo = !wakeAtivo;
    syncBodyClasses();
    atualizarTextoStatus();
    const cfg = await carregarConfigAtual();
    if (cfg && api()) await api().configurar(cfg.voz, wakeAtivo, cfg.local_stt, movimentoAtual);
  };

  window.pararFala = async function() { if (api()) await api().parar(); };
  window.fecharApp = async function() { if (api()) await api().fechar(); };

  async function carregarConfigAtual() {
    if (!api() || typeof api().configuracao !== "function") return null;
    try { return await api().configuracao(); } catch (_) { return null; }
  }

  window.toggleSettings = async function() {
    if (!settingsDrawer.hidden) {
      settingsDrawer.hidden = true;
      return;
    }
    const cfg = await carregarConfigAtual();
    if (cfg) {
      const selVoz = document.getElementById("selVoz");
      selVoz.innerHTML = "";
      for (const m of (cfg.modos || ["rapida", "mudo"])) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = window.__jarvisOrbController ? window.__jarvisOrbController.rotuloVoz(m) : m;
        if (m === cfg.voz) opt.selected = true;
        selVoz.appendChild(opt);
      }
      document.getElementById("selMovimento").value = cfg.movimento || movimentoAtual;
      document.getElementById("chkWake").checked = Boolean(cfg.wake);
      document.getElementById("chkLocalStt").checked = Boolean(cfg.local_stt);
      document.getElementById("lblLocalStt").style.display = cfg.whisper ? "flex" : "none";
      if (cfg.worker_status) window.workerStatus(cfg.worker_status);
    }
    settingsDrawer.hidden = false;
  };

  window.testarVozPreview = async function() {
    if (api() && typeof api().testar_voz === "function") await api().testar_voz();
  };

  window.acaoBiometria = async function(tipo) {
    settingsDrawer.hidden = true;
    if (api() && typeof api().acao_rapida_biometria === "function") {
      await api().acao_rapida_biometria(tipo);
    }
  };

  window.salvarConfiguracoes = async function() {
    const voz = document.getElementById("selVoz").value || "rapida";
    const movimento = document.getElementById("selMovimento").value || "vivo";
    const wake = document.getElementById("chkWake").checked;
    const localStt = document.getElementById("chkLocalStt").checked;

    movimentoAtual = movimento;
    wakeAtivo = wake;
    body.classList.remove("motion-vivo", "motion-suave", "motion-parado");
    body.classList.add(`motion-${movimentoAtual}`);
    if (window.__jarvisOrbController) window.__jarvisOrbController.setMovimento(movimentoAtual);
    voiceNameLabel.textContent = window.__jarvisOrbController ? window.__jarvisOrbController.rotuloVoz(voz) : voz;

    if (api() && typeof api().configurar === "function") {
      await api().configurar(voz, wakeAtivo, localStt, movimentoAtual);
    }
    syncBodyClasses();
    atualizarTextoStatus();
    settingsDrawer.hidden = true;
  };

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
      if (!settingsDrawer.hidden) settingsDrawer.hidden = true;
      else if (estadoAtual === "falando" || estadoAtual === "gerando") await window.pararFala();
    }
  });

  window.addEventListener("pywebviewready", async () => {
    const cfg = await carregarConfigAtual();
    if (cfg) {
      wakeAtivo = Boolean(cfg.wake);
      movimentoAtual = cfg.movimento || "vivo";
      voiceNameLabel.textContent = window.__jarvisOrbController ? window.__jarvisOrbController.rotuloVoz(cfg.voz) : cfg.voz;
      body.classList.remove("motion-vivo", "motion-suave", "motion-parado");
      body.classList.add(`motion-${movimentoAtual}`);
      if (window.__jarvisOrbController) window.__jarvisOrbController.setMovimento(movimentoAtual);
      if (cfg.worker_status) window.workerStatus(cfg.worker_status);
      syncBodyClasses();
      atualizarTextoStatus();
    }
  });

  syncBodyClasses();
  atualizarTextoStatus();
})();
