// Rede neural 2D em <canvas> puro (sem WebGL/libs). ~38 nós, pulsos viajando pelas arestas,
// reativa aos estados do Jarvis e a eventos reais do backend (memória, provedor, ferramenta).
// ~30 FPS e pausa total quando document.hidden ou quando o canvas não está visível.
(() => {
  const canvas = document.getElementById("redeNeural");
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height, CX = W / 2, CY = H / 2, R = W * 0.42;
  const N = 38, FRAME_MS = 1000 / 32, MAX_PULSOS = 40;

  // PRNG determinístico: mesma rede a cada abertura
  let seed = 1337;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;

  const nos = [];
  for (let i = 0; i < N; i++) {
    const a = rnd() * Math.PI * 2, r = Math.sqrt(rnd()) * R;
    nos.push({ x: CX + Math.cos(a) * r, y: CY + Math.sin(a) * r, brilho: 0, fase: rnd() * 6.28, viz: [] });
  }
  const arestas = [];
  const chave = new Set();
  nos.forEach((n, i) => {
    nos.map((m, j) => ({ j, d: (m.x - n.x) ** 2 + (m.y - n.y) ** 2 }))
      .filter((o) => o.j !== i).sort((a, b) => a.d - b.d).slice(0, 3)
      .forEach((o) => {
        const k = i < o.j ? `${i}-${o.j}` : `${o.j}-${i}`;
        if (chave.has(k)) return;
        chave.add(k);
        arestas.push({ a: i, b: o.j, brilho: 0 });
        n.viz.push(arestas.length - 1); nos[o.j].viz.push(arestas.length - 1);
      });
  });

  const COR = {
    base: [148, 163, 184], idle: [125, 160, 250], ouvindo: [125, 211, 252], pensando: [167, 139, 250],
    falando: [96, 165, 250], memoria: [250, 204, 21], acao: [251, 146, 60], erro: [248, 113, 113],
  };
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${Math.max(0, Math.min(1, a)).toFixed(3)})`;

  let estado = "idle", nivel = 0, nivelAlvo = 0, t = 0, acumula = 0, ondaT = 0;
  const pulsos = [], ondas = [];

  function pulso(ai, de, cor, vel, cadeia) {
    if (pulsos.length >= MAX_PULSOS) return;
    pulsos.push({ ai, de, p: 0, cor, vel: vel || 0.9, cadeia: cadeia || 0 });
  }
  function pulsoAleatorio(cor, vel) {
    const ai = (rnd() * arestas.length) | 0;
    pulso(ai, rnd() < 0.5 ? arestas[ai].a : arestas[ai].b, cor, vel);
  }
  function onda(cor, x, y) { ondas.push({ x: x ?? CX, y: y ?? CY, r: 0, cor }); if (ondas.length > 6) ondas.shift(); }

  function proximosAoPonto(x, y, k) {
    return nos.map((n, i) => ({ i, d: (n.x - x) ** 2 + (n.y - y) ** 2 })).sort((a, b) => a.d - b.d).slice(0, k).map((o) => o.i);
  }

  // ---- API pública ----
  function setEstado(e) {
    estado = e || "idle";
    if (estado === "pensando") for (let i = 0; i < 3; i++) pulsoAleatorio(COR.pensando, 1.4);
    if (estado === "ouvindo") onda(COR.ouvindo);
  }
  function setNivel(v) { nivelAlvo = Math.max(0, Math.min(1, Number(v) || 0)); }

  function ativarMemoria(dados) {
    const total = Math.max(1, Math.min(10, Number((dados && dados.conexoes) || 4)));
    const centro = (rnd() * N) | 0;
    const grupo = proximosAoPonto(nos[centro].x, nos[centro].y, total + 1);
    grupo.forEach((i) => { nos[i].brilho = 1.6; nos[i].viz.forEach((ai) => { arestas[ai].brilho = 1; pulso(ai, i, COR.memoria, 1.1); }); });
    onda(COR.memoria, nos[centro].x, nos[centro].y);
    dica(`${Number((dados && dados.conexoes) || grupo.length)} conexões ativadas`);
  }
  function ativarAcao(dados) {
    const origem = (rnd() * N) | 0;
    nos[origem].brilho = 2;
    onda(COR.acao, nos[origem].x, nos[origem].y);
    nos[origem].viz.forEach((ai) => pulso(ai, origem, COR.acao, 2.0, 2));
    dica(dados && dados.nome ? `ação: ${String(dados.nome).replace(/_/g, " ")}` : "ação executada");
  }
  function ativarProvedor() { for (let i = 0; i < 2; i++) pulsoAleatorio(COR.pensando, 1.6); }

  let dicaEl = null, dicaTimer = null;
  function dica(txt) {
    canvas.title = txt;
    if (!dicaEl) {
      dicaEl = document.createElement("div");
      dicaEl.className = "rede-neural-dica";
      canvas.insertAdjacentElement("afterend", dicaEl);
    }
    dicaEl.textContent = txt;
    clearTimeout(dicaTimer);
    dicaTimer = setTimeout(() => { if (dicaEl) dicaEl.textContent = ""; canvas.title = ""; }, 3500);
  }

  // ---- simulação + desenho ----
  function passo(dt) {
    t += dt;
    nivel += (nivelAlvo - nivel) * Math.min(1, dt * 8);
    acumula += dt;
    const taxa = { idle: 0.8, ouvindo: 3 + nivel * 6, pensando: 2, falando: 1.5, executando: 5, gerando: 4, erro: 0 }[estado] ?? 0.8;
    const cor = COR[estado] || COR.idle;
    while (acumula > 1 / Math.max(0.3, taxa)) {
      acumula -= 1 / Math.max(0.3, taxa);
      if (estado !== "erro") pulsoAleatorio(cor, estado === "idle" ? 0.5 : 1);
    }
    if (estado === "falando") {
      ondaT += dt;
      if (ondaT > 0.55) { ondaT = 0; onda(COR.falando); }
    }
    for (let i = pulsos.length - 1; i >= 0; i--) {
      const pl = pulsos[i];
      pl.p += dt * pl.vel;
      if (pl.p >= 1) {
        const ar = arestas[pl.ai], destino = pl.de === ar.a ? ar.b : ar.a;
        nos[destino].brilho = Math.max(nos[destino].brilho, 1);
        // pensando = sinapses em cadeia: ao chegar, dispara na(s) aresta(s) vizinha(s)
        const cadeia = estado === "pensando" ? Math.max(pl.cadeia, 3) : pl.cadeia;
        if (cadeia > 0 && pulsos.length < MAX_PULSOS) {
          const v = nos[destino].viz.filter((x) => x !== pl.ai);
          if (v.length) pulso(v[(rnd() * v.length) | 0], destino, pl.cor, pl.vel, cadeia - 1);
        }
        pulsos.splice(i, 1);
      }
    }
    for (let i = ondas.length - 1; i >= 0; i--) {
      ondas[i].r += dt * R * 1.6;
      if (ondas[i].r > R * 1.4) { ondas.splice(i, 1); continue; }
      for (const n of nos) {
        if (Math.abs(Math.hypot(n.x - ondas[i].x, n.y - ondas[i].y) - ondas[i].r) < 14) n.brilho = Math.max(n.brilho, 0.8);
      }
    }
    for (const n of nos) n.brilho = Math.max(0, n.brilho - dt * 1.2);
    for (const a of arestas) a.brilho = Math.max(0, a.brilho - dt * 0.8);
  }

  function desenhar() {
    ctx.clearRect(0, 0, W, H);
    const expande = estado === "ouvindo" ? 1 + 0.05 * Math.sin(t * 4) + nivel * 0.12 : 1 + 0.015 * Math.sin(t * 1.2);
    ctx.save();
    ctx.translate(CX, CY); ctx.scale(expande, expande); ctx.translate(-CX, -CY);
    const corEstado = COR[estado] || COR.idle;
    ctx.lineWidth = 1.2;
    for (const a of arestas) {
      const p = nos[a.a], q = nos[a.b];
      ctx.strokeStyle = rgba(a.brilho > 0.05 ? COR.memoria : COR.base, 0.14 + a.brilho * 0.5);
      ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y); ctx.stroke();
    }
    for (const o of ondas) {
      ctx.strokeStyle = rgba(o.cor, 0.35 * (1 - o.r / (R * 1.4)));
      ctx.beginPath(); ctx.arc(o.x, o.y, o.r, 0, 6.2832); ctx.stroke();
    }
    for (const pl of pulsos) {
      const ar = arestas[pl.ai], de = nos[pl.de], para = nos[pl.de === ar.a ? ar.b : ar.a];
      const x = de.x + (para.x - de.x) * pl.p, y = de.y + (para.y - de.y) * pl.p;
      ctx.fillStyle = rgba(pl.cor, 0.18); ctx.beginPath(); ctx.arc(x, y, 8, 0, 6.2832); ctx.fill();
      ctx.fillStyle = rgba(pl.cor, 0.95); ctx.beginPath(); ctx.arc(x, y, 3, 0, 6.2832); ctx.fill();
    }
    for (const n of nos) {
      const respira = 0.5 + 0.5 * Math.sin(t * 1.5 + n.fase);
      const b = Math.min(1, n.brilho);
      ctx.fillStyle = rgba(b > 0.05 ? corEstado : COR.base, 0.35 + 0.25 * respira + b * 0.4);
      ctx.beginPath(); ctx.arc(n.x, n.y, 3 + b * 3 + (estado === "ouvindo" ? nivel * 2 : 0), 0, 6.2832); ctx.fill();
    }
    ctx.restore();
  }

  // ---- loop 30 FPS com pausa REAL: sem rAF agendado quando oculta/minimizada/fora do layout ----
  let raf = 0, ultimo = 0, noLayout = false;
  const deveRodar = () => !document.hidden && noLayout;
  function loop(agora) {
    raf = 0;
    if (!deveRodar()) return; // não reagenda: CPU zero até acordar()
    raf = requestAnimationFrame(loop);
    if (agora - ultimo < FRAME_MS) return;
    const dt = Math.min(0.1, (agora - ultimo) / 1000 || 0.03);
    ultimo = agora;
    passo(dt);
    desenhar();
  }
  function acordar() { if (!raf && deveRodar()) { ultimo = performance.now(); raf = requestAnimationFrame(loop); } }
  function pausar() { if (raf) cancelAnimationFrame(raf); raf = 0; }
  function reavaliar() { if (deveRodar()) acordar(); else pausar(); }
  document.addEventListener("visibilitychange", reavaliar);
  // Visível no layout = não está display:none (mini/barra) nem fora da viewport.
  if (typeof IntersectionObserver === "function") {
    new IntersectionObserver((es) => { noLayout = es.some((e) => e.isIntersecting) && canvas.offsetParent !== null; reavaliar(); })
      .observe(canvas);
  } else {
    noLayout = true;
  }

  document.body.classList.add("rede-neural-ativa");
  window.__redeNeural = { setEstado, setNivel, ativarMemoria, ativarAcao, ativarProvedor };
  reavaliar();
})();
