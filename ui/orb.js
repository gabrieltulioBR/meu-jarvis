(() => {
  const ROTULOS_VOZ = {
    kokoro_m: "Kokoro Masc. (PT-BR)",
    kokoro_f: "Kokoro Fem. (PT-BR)",
    rapida: "Rápida",
    rvc: "Jarvis RVC",
    piper: "Piper local",
    mudo: "Só texto"
  };

  class OrbeLiquido {
    constructor(canvas, tamanhoLogico, modoMini = false) {
      this.canvas = canvas;
      this.ctx = canvas ? canvas.getContext("2d") : null;
      this.size = tamanhoLogico;
      this.modoMini = modoMini;
      this.tempo = Math.random() * 100;
      this.nivel = 0;
      this.estado = "idle";
      this.movimento = "vivo";
    }

    setEstado(estado) { this.estado = estado || "idle"; }
    setNivel(nivel) { this.nivel = Math.max(0, Math.min(1, Number(nivel) || 0)); }
    setMovimento(movimento) { this.movimento = movimento || "vivo"; }

    desenhar(dt) {
      if (!this.ctx || !this.canvas) return;
      const ctx = this.ctx;
      const w = this.size;
      const h = this.size;
      const cx = w / 2;
      const cy = h / 2;

      const escalaMov = this.movimento === "parado" ? 0 : (this.movimento === "suave" ? 0.45 : 1.0);
      const puloAudio = this.movimento === "parado" ? 0 : this.nivel;

      let vel = 1.25;
      if (this.estado === "pensando") vel = 2.65;
      else if (this.estado === "falando") vel = 2.25 + puloAudio * 2.5;

      this.tempo += dt * vel * escalaMov;
      ctx.clearRect(0, 0, w, h);

      const raioBase = this.modoMini ? w * 0.31 : w * (0.25 + puloAudio * 0.038);

      let c1 = [99, 140, 255];
      let c2 = [168, 85, 247];
      let c3 = [34, 211, 238];

      if (this.estado === "pensando") {
        c1 = [251, 191, 36];
        c2 = [168, 85, 247];
        c3 = [99, 140, 255];
      } else if (this.estado === "falando") {
        c1 = [52, 211, 153];
        c2 = [99, 140, 255];
        c3 = [192, 132, 252];
      }

      const haloRaio = raioBase * (1.45 + puloAudio * 0.25);
      const aura = ctx.createRadialGradient(cx, cy, raioBase * 0.2, cx, cy, haloRaio);
      aura.addColorStop(0, `rgba(${c1[0]}, ${c1[1]}, ${c1[2]}, 0.35)`);
      aura.addColorStop(0.55, `rgba(${c2[0]}, ${c2[1]}, ${c2[2]}, 0.18)`);
      aura.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(cx, cy, haloRaio, 0, Math.PI * 2);
      ctx.fill();

      const pontos = 72;
      const amp = raioBase * (0.07 + puloAudio * 0.115) * (this.movimento === "parado" ? 0 : 1);
      const coords = [];

      for (let i = 0; i <= pontos; i++) {
        const ang = (i / pontos) * Math.PI * 2;
        const onda1 = Math.sin(ang * 3 + this.tempo * 1.45) * amp;
        const onda2 = Math.cos(ang * 5 - this.tempo * 1.1) * (amp * 0.55);
        const onda3 = Math.sin(ang * 2 + this.tempo * 0.75) * (amp * 0.35);
        const r = raioBase + onda1 + onda2 + onda3;
        coords.push({ x: cx + Math.cos(ang) * r, y: cy + Math.sin(ang) * r });
      }

      ctx.save();
      ctx.beginPath();
      for (let i = 0; i < coords.length; i++) {
        const p = coords[i];
        if (i === 0) ctx.moveTo(p.x, p.y);
        else ctx.lineTo(p.x, p.y);
      }
      ctx.closePath();

      const deslocX = Math.cos(this.tempo * 0.9) * raioBase * 0.28;
      const deslocY = Math.sin(this.tempo * 0.8) * raioBase * 0.28;
      const grad = ctx.createLinearGradient(cx - raioBase + deslocX, cy - raioBase + deslocY, cx + raioBase, cy + raioBase);
      grad.addColorStop(0, `rgba(${c3[0]}, ${c3[1]}, ${c3[2]}, 0.96)`);
      grad.addColorStop(0.5, `rgba(${c1[0]}, ${c1[1]}, ${c1[2]}, 0.94)`);
      grad.addColorStop(1, `rgba(${c2[0]}, ${c2[1]}, ${c2[2]}, 0.96)`);
      ctx.fillStyle = grad;
      ctx.fill();
      ctx.clip();

      const focoX = cx + Math.cos(this.tempo * 1.2) * raioBase * 0.35;
      const focoY = cy + Math.sin(this.tempo * 1.1) * raioBase * 0.35;
      const luzInterna = ctx.createRadialGradient(focoX, focoY, 2, focoX, focoY, raioBase * 0.95);
      luzInterna.addColorStop(0, "rgba(255, 255, 255, 0.58)");
      luzInterna.addColorStop(0.5, `rgba(${c3[0]}, ${c3[1]}, ${c3[2]}, 0.24)`);
      luzInterna.addColorStop(1, "rgba(15, 23, 42, 0)");
      ctx.fillStyle = luzInterna;
      ctx.fillRect(0, 0, w, h);

      const brilho = ctx.createLinearGradient(cx, cy - raioBase, cx, cy + raioBase * 0.2);
      brilho.addColorStop(0, "rgba(255, 255, 255, 0.45)");
      brilho.addColorStop(1, "rgba(255, 255, 255, 0)");
      ctx.fillStyle = brilho;
      ctx.beginPath();
      ctx.ellipse(cx, cy - raioBase * 0.45, raioBase * 0.72, raioBase * 0.36, -0.15, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      if (!this.modoMini) {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(this.tempo * 0.35);
        ctx.strokeStyle = "rgba(255, 255, 255, 0.24)";
        ctx.lineWidth = 1.3;
        ctx.beginPath();
        ctx.ellipse(0, 0, raioBase * 1.22, raioBase * 1.14, 0.4, 0.2, Math.PI * 1.45);
        ctx.stroke();
        ctx.restore();
      }
    }
  }

  const orbes = [
    new OrbeLiquido(document.getElementById("mainOrb"), 320, false),
    new OrbeLiquido(document.getElementById("barOrb"), 64, true),
    new OrbeLiquido(document.getElementById("miniOrb"), 56, true)
  ];

  let ultimoFrame = performance.now();
  function loop(agora) {
    const dt = Math.min(0.05, (agora - ultimoFrame) / 1000);
    ultimoFrame = agora;
    for (const o of orbes) o.desenhar(dt);
    requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);

  window.__jarvisOrbController = {
    setEstado(estado) { for (const o of orbes) o.setEstado(estado); },
    setNivel(nivel) { for (const o of orbes) o.setNivel(nivel); },
    setMovimento(mov) { for (const o of orbes) o.setMovimento(mov); },
    rotuloVoz(chave) { return ROTULOS_VOZ[chave] || chave || "Rápida"; }
  };
})();
