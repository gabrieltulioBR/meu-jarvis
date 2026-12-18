(() => {
  const ROTULOS_VOZ = {
    voicestudio: "VoiceStudio (Local)",
    kokoro_m: "Kokoro Masc. (PT-BR)",
    kokoro_f: "Kokoro Fem. (PT-BR)",
    rapida: "Neural Online (PT-BR)",
    rvc: "J.A.R.V.I.S. (RVC)",
    piper: "Piper Local",
    mudo: "Silencioso",
  };

  // Paletas monocromáticas líquidas -> modulam suavemente conforme voz/estado (estilo ChatGPT Voice + Slim Glass)
  const PALETAS = {
    idle:     { c1: [226, 232, 244], c2: [148, 163, 184], c3: [91, 124, 250] },  // Prata-Gelo Monocromático -> Safira sutil
    ouvindo:  { c1: [244, 248, 255], c2: [125, 211, 252], c3: [91, 124, 250] },  // Branco-Gelo Vivo -> Azul Cristal
    pensando: { c1: [224, 231, 255], c2: [139, 92, 246],  c3: [91, 124, 250] },  // Neblina Prata -> Violeta Ender
    gerando:  { c1: [232, 240, 255], c2: [129, 140, 248], c3: [167, 139, 250] }, // Prata -> Índigo -> Lavanda
    falando:  { c1: [248, 250, 252], c2: [96, 165, 250],  c3: [139, 92, 246] },  // Luz Branca Líquida -> Safira -> Ender
  };

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function lerpRgb(atual, alvo, t) {
    atual[0] = lerp(atual[0], alvo[0], t);
    atual[1] = lerp(atual[1], alvo[1], t);
    atual[2] = lerp(atual[2], alvo[2], t);
  }

  function rgba(c, a) {
    return `rgba(${Math.round(c[0])}, ${Math.round(c[1])}, ${Math.round(c[2])}, ${a})`;
  }

  // Traça contorno orgânico suave usando curvas quadráticas pelos pontos médios (zero polígonos serrilhados)
  function tracarBlobSuave(ctx, pts) {
    const n = pts.length;
    if (n < 3) return;
    const xm0 = (pts[n - 1].x + pts[0].x) * 0.5;
    const ym0 = (pts[n - 1].y + pts[0].y) * 0.5;
    ctx.beginPath();
    ctx.moveTo(xm0, ym0);
    for (let i = 0; i < n; i++) {
      const p = pts[i];
      const prox = pts[(i + 1) % n];
      ctx.quadraticCurveTo(p.x, p.y, (p.x + prox.x) * 0.5, (p.y + prox.y) * 0.5);
    }
    ctx.closePath();
  }

  class OrbeJarvis {
    constructor(canvas, tamanhoLogico, modoMini = false) {
      this.canvas = canvas;
      this.ctx = canvas ? canvas.getContext("2d") : null;
      this.size = tamanhoLogico;
      this.modoMini = modoMini;
      this.tempo = Math.random() * 60;
      this.nivelAlvo = 0;
      this.nivelSuave = 0;
      this.estado = "idle";
      this.movimento = "vivo";
      this.c1 = [...PALETAS.idle.c1];
      this.c2 = [...PALETAS.idle.c2];
      this.c3 = [...PALETAS.idle.c3];

      // Partículas orbitais discretas (somente na orbe grande)
      this.particulas = Array.from({ length: modoMini ? 0 : 18 }, (_, i) => ({
        ang: (i / 18) * Math.PI * 2 + Math.random() * 0.4,
        dist: 1.18 + Math.random() * 0.24,
        vel: (Math.random() * 0.35 + 0.15) * (i % 2 === 0 ? 1 : -1),
        tam: Math.random() * 1.6 + 0.9,
        fase: Math.random() * Math.PI * 2,
      }));
    }

    setEstado(estado) {
      this.estado = PALETAS[estado] ? estado : "idle";
    }

    setNivel(nivel) {
      this.nivelAlvo = Math.max(0, Math.min(1, Number(nivel) || 0));
    }

    setMovimento(movimento) {
      this.movimento = movimento || "vivo";
    }

    _pontosHarmonicos(cx, cy, raioBase, amp, fase, freqA, freqB, qtd) {
      const pts = [];
      for (let i = 0; i < qtd; i++) {
        const th = (i / qtd) * Math.PI * 2;
        const h1 = Math.sin(th * freqA + fase * 1.45) * amp;
        const h2 = Math.cos(th * freqB - fase * 1.12) * (amp * 0.56);
        const h3 = Math.sin(th * 2 + fase * 0.72) * (amp * 0.34);
        const r = raioBase + h1 + h2 + h3;
        pts.push({ x: cx + Math.cos(th) * r, y: cy + Math.sin(th) * r });
      }
      return pts;
    }

    desenhar(dt) {
      if (!this.ctx || !this.canvas) return;
      const ctx = this.ctx;
      const w = this.size;
      const h = this.size;
      const cx = w * 0.5;
      const cy = h * 0.5;

      // Interpolação suave de cor e envelope de áudio (ataque rápido, decaimento fluido)
      const pal = PALETAS[this.estado] || PALETAS.idle;
      const tCor = Math.min(1, dt * 4.5);
      lerpRgb(this.c1, pal.c1, tCor);
      lerpRgb(this.c2, pal.c2, tCor);
      lerpRgb(this.c3, pal.c3, tCor);

      const movEscala = this.movimento === "parado" ? 0 : (this.movimento === "suave" ? 0.48 : 1.0);
      const alvo = movEscala === 0 ? 0 : this.nivelAlvo;
      const fatorEnv = alvo > this.nivelSuave ? 0.30 : 0.10;
      this.nivelSuave = lerp(this.nivelSuave, alvo, fatorEnv);

      let vel = 1.15;
      if (this.estado === "ouvindo") vel = 1.65 + this.nivelSuave * 1.5;
      else if (this.estado === "pensando") vel = 2.75;
      else if (this.estado === "gerando") vel = 2.15;
      else if (this.estado === "falando") vel = 2.0 + this.nivelSuave * 2.8;

      this.tempo += dt * vel * movEscala;
      ctx.clearRect(0, 0, w, h);

      const respiracao = movEscala > 0 ? Math.sin(this.tempo * 1.2) * 0.012 : 0;
      const raioBase = this.modoMini
        ? w * (0.31 + respiracao + this.nivelSuave * 0.04)
        : w * (0.245 + respiracao + this.nivelSuave * 0.045);

      // 1) Aura atmosférica externa
      const haloR = raioBase * (1.72 + this.nivelSuave * 0.34);
      const aura = ctx.createRadialGradient(cx, cy, raioBase * 0.2, cx, cy, haloR);
      aura.addColorStop(0, rgba(this.c1, 0.34 + this.nivelSuave * 0.16));
      aura.addColorStop(0.48, rgba(this.c2, 0.16));
      aura.addColorStop(0.78, rgba(this.c3, 0.06));
      aura.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(cx, cy, haloR, 0, Math.PI * 2);
      ctx.fill();

      // 2) Anel de onda harmônica reativa a áudio + anéis holográficos J.A.R.V.I.S. (orbe grande)
      if (!this.modoMini) {
        ctx.save();
        // Anel técnico externo com marcações sutis giratórias
        ctx.translate(cx, cy);
        ctx.rotate(this.tempo * 0.18);
        const rTick = raioBase * 1.38;
        ctx.strokeStyle = rgba(this.c1, 0.18 + this.nivelSuave * 0.18);
        ctx.lineWidth = 1.1;
        ctx.beginPath();
        for (let i = 0; i < 36; i++) {
          const a = (i / 36) * Math.PI * 2;
          const len = i % 6 === 0 ? 7 : 3;
          ctx.moveTo(Math.cos(a) * rTick, Math.sin(a) * rTick);
          ctx.lineTo(Math.cos(a) * (rTick + len), Math.sin(a) * (rTick + len));
        }
        ctx.stroke();

        // Arco orbital contra-rotativo
        ctx.rotate(-this.tempo * 0.52);
        ctx.strokeStyle = rgba(this.c2, 0.36);
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.arc(0, 0, raioBase * 1.24, 0.25, Math.PI * 0.92);
        ctx.stroke();
        ctx.strokeStyle = rgba(this.c3, 0.28);
        ctx.beginPath();
        ctx.arc(0, 0, raioBase * 1.24, Math.PI * 1.25, Math.PI * 1.78);
        ctx.stroke();
        ctx.restore();

        // Onda harmônica fluida ao redor da esfera (pulsa ao ouvir/falar)
        const ampOnda = raioBase * (0.028 + this.nivelSuave * 0.12) * movEscala;
        const ptsOnda = this._pontosHarmonicos(cx, cy, raioBase * 1.14, ampOnda, this.tempo * 1.25, 5, 3, 44);
        ctx.save();
        tracarBlobSuave(ctx, ptsOnda);
        ctx.strokeStyle = rgba(this.c1, 0.26 + this.nivelSuave * 0.42);
        ctx.lineWidth = 1.4;
        ctx.stroke();
        ctx.restore();
      }

      // 3) Esfera principal de plasma líquido monocromático (deforma organicamente com a voz)
      const ampBlob = raioBase * (0.042 + this.nivelSuave * 0.145) * movEscala;
      const ptsPrincipal = this._pontosHarmonicos(cx, cy, raioBase, ampBlob, this.tempo * (1 + this.nivelSuave * 0.65), 3, 5, 36);

      ctx.save();
      tracarBlobSuave(ctx, ptsPrincipal);

      // Base profunda obsidiana-safira para contraste luminoso
      const baseGrad = ctx.createRadialGradient(
        cx - raioBase * 0.25, cy - raioBase * 0.25, raioBase * 0.08,
        cx, cy, raioBase * 1.15
      );
      baseGrad.addColorStop(0, rgba(this.c1, 0.95));
      baseGrad.addColorStop(0.55, rgba(this.c2, 0.92));
      baseGrad.addColorStop(1, "rgba(10, 16, 34, 0.98)");
      ctx.fillStyle = baseGrad;
      ctx.fill();
      ctx.clip();

      // Camadas internas de plasma com mistura aditiva ("lighter")
      ctx.globalCompositeOperation = "lighter";
      const camadas = [
        { cor: this.c1, ox: Math.cos(this.tempo * 1.15) * 0.34, oy: Math.sin(this.tempo * 0.95) * 0.34, esc: 0.78, op: 0.62 },
        { cor: this.c3, ox: Math.cos(-this.tempo * 0.88 + 2.1) * 0.38, oy: Math.sin(-this.tempo * 1.1 + 1.4) * 0.32, esc: 0.72, op: 0.54 },
        { cor: this.c2, ox: Math.sin(this.tempo * 0.7 + 4.0) * 0.28, oy: Math.cos(this.tempo * 1.25) * 0.36, esc: 0.68, op: 0.48 },
      ];
      for (const cam of camadas) {
        const px = cx + cam.ox * raioBase;
        const py = cy + cam.oy * raioBase;
        const pr = raioBase * (cam.esc + this.nivelSuave * 0.14);
        const g = ctx.createRadialGradient(px, py, 1, px, py, pr);
        g.addColorStop(0, rgba(cam.cor, cam.op));
        g.addColorStop(0.55, rgba(cam.cor, cam.op * 0.32));
        g.addColorStop(1, "rgba(0, 0, 0, 0)");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(px, py, pr, 0, Math.PI * 2);
        ctx.fill();
      }

      // Núcleo incandescente central (pulsa com a voz)
      const nucleoR = raioBase * (0.44 + this.nivelSuave * 0.18);
      const nucleo = ctx.createRadialGradient(
        cx - raioBase * 0.12, cy - raioBase * 0.14, 1,
        cx, cy, nucleoR
      );
      nucleo.addColorStop(0, `rgba(255, 255, 255, ${0.72 + this.nivelSuave * 0.22})`);
      nucleo.addColorStop(0.42, rgba(this.c1, 0.38));
      nucleo.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = nucleo;
      ctx.beginPath();
      ctx.arc(cx, cy, nucleoR, 0, Math.PI * 2);
      ctx.fill();

      // Reflexo especular de vidro no topo da esfera
      ctx.globalCompositeOperation = "source-over";
      const reflexo = ctx.createLinearGradient(cx, cy - raioBase, cx, cy);
      reflexo.addColorStop(0, "rgba(255, 255, 255, 0.46)");
      reflexo.addColorStop(0.65, "rgba(255, 255, 255, 0.05)");
      reflexo.addColorStop(1, "rgba(255, 255, 255, 0)");
      ctx.fillStyle = reflexo;
      ctx.beginPath();
      ctx.ellipse(cx, cy - raioBase * 0.46, raioBase * 0.64, raioBase * 0.28, -0.14, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // 4) Borda Fresnel luminosa em volta do blob
      ctx.save();
      tracarBlobSuave(ctx, ptsPrincipal);
      ctx.strokeStyle = rgba(this.c1, 0.55 + this.nivelSuave * 0.35);
      ctx.lineWidth = this.modoMini ? 1.1 : 1.7;
      ctx.stroke();
      ctx.restore();

      // 5) Micro-partículas orbitais (orbe grande)
      if (this.particulas.length) {
        const multVel = this.estado === "pensando" ? 2.4 : (1.0 + this.nivelSuave * 2.2);
        for (const p of this.particulas) {
          p.ang += p.vel * dt * multVel * movEscala;
          const r = raioBase * (p.dist + Math.sin(this.tempo * 1.8 + p.fase) * 0.05 + this.nivelSuave * 0.08);
          const x = cx + Math.cos(p.ang) * r;
          const y = cy + Math.sin(p.ang) * r;
          const alpha = 0.28 + 0.42 * (0.5 + 0.5 * Math.sin(this.tempo * 2.3 + p.fase));
          ctx.fillStyle = rgba(this.c1, alpha);
          ctx.beginPath();
          ctx.arc(x, y, p.tam, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
  }

  const orbes = [];
  const defs = [
    ["mainOrb", 320, false],
    ["studioOrb", 160, false],
    ["callOrb", 72, true],
    ["barOrb", 64, true],
    ["miniOrb", 56, true],
  ];
  for (const [id, tam, mini] of defs) {
    const el = document.getElementById(id);
    if (el) orbes.push(new OrbeJarvis(el, tam, mini));
  }

  // ---- Loop: só orbes VISÍVEIS, 30 FPS, pausa total (sem rAF) quando nada aparece ----
  // "Visível" = canvas com área no layout (display:none da rede neural ativa / janela mini
  // escondida => fora) e intersectando a viewport. document.hidden pausa tudo.
  const FRAME_MS = 1000 / 30;
  const visiveis = new Set();
  let raf = 0;
  let ultimoFrame = 0;

  function loop(agora) {
    raf = 0;
    if (document.hidden || visiveis.size === 0) return; // pausa de verdade: nenhum rAF agendado
    raf = requestAnimationFrame(loop);
    if (agora - ultimoFrame < FRAME_MS - 1) return;
    const dt = Math.min(0.05, Math.max(0.001, (agora - ultimoFrame) / 1000));
    ultimoFrame = agora;
    for (const o of visiveis) o.desenhar(dt);
  }

  function acordar() {
    if (raf || document.hidden || visiveis.size === 0) return;
    ultimoFrame = performance.now() - FRAME_MS;
    raf = requestAnimationFrame(loop);
  }

  function atualizarVisibilidade(orbe, visivel) {
    const no_layout = !!orbe.canvas && orbe.canvas.offsetParent !== null;
    if (visivel && no_layout) visiveis.add(orbe);
    else visiveis.delete(orbe);
    acordar();
  }

  const observador = typeof IntersectionObserver === "function"
    ? new IntersectionObserver((entradas) => {
        for (const e of entradas) {
          const orbe = orbes.find((o) => o.canvas === e.target);
          if (orbe) atualizarVisibilidade(orbe, e.isIntersecting);
        }
      })
    : null;
  for (const o of orbes) {
    if (observador) observador.observe(o.canvas);
    else atualizarVisibilidade(o, true); // sem IntersectionObserver: cai no teste de layout
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { if (raf) cancelAnimationFrame(raf); raf = 0; } else acordar();
  });
  window.__jarvisOrbController = {
    setEstado(estado) { for (const o of orbes) o.setEstado(estado); },
    setNivel(nivel) { for (const o of orbes) o.setNivel(nivel); },
    setMovimento(mov) { for (const o of orbes) o.setMovimento(mov); },
    rotuloVoz(chave) { return ROTULOS_VOZ[chave] || chave || "Neural Online"; },
  };
})();
