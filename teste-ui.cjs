const { chromium } = require('playwright');
const { pathToFileURL } = require('url');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
    args: ['--disable-gpu', '--no-first-run'],
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 520, height: 54 },
      deviceScaleFactor: 2,
    });
    page.setDefaultTimeout(3500);
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text());
    });

    const view = async (mode) => {
      const [width, height] = { barra: [520, 54], orbe: [520, 460], mini: [165, 44] }[mode];
      await page.waitForFunction((m) => document.body.dataset.view === m, mode);
      await page.setViewportSize({ width, height });
      await page.waitForTimeout(260);
      const outside = await page.evaluate(() =>
        Array.from(document.querySelectorAll('button,input,#miniPill,#topBar,#hudPanel'))
          .filter((el) => el.checkVisibility({ visibilityProperty: true }) && !el.closest('[hidden]'))
          .filter((el) => {
            const b = el.getBoundingClientRect();
            return b.top < -0.5 || b.left < -0.5 || b.right > innerWidth + 0.5 || b.bottom > innerHeight + 0.5;
          })
          .map((el) => el.id || el.className)
      );
      assert.deepEqual(outside, []);
    };

    async function photo(name) {
      if (process.env.JARVIS_PREVIEWS) {
        await page.screenshot({
          path: path.join(process.env.JARVIS_PREVIEWS, name + '.png'),
          omitBackground: true,
        });
      }
    }

    await page.goto(pathToFileURL(path.join(__dirname, 'ui/index.html')).href);
    await page.evaluate(() => {
      window.modesRequested = [];
      window.pywebview = {
        api: {
          configuracao: async () => ({
            modos: ['kokoro_m', 'kokoro_f', 'rapida', 'rvc', 'mudo'],
            voz: 'kokoro_m',
            wake: false,
            whisper: true,
            local_stt: false,
            movimento: 'vivo',
          }),
          configurar: async () => true,
          definir_modo: async (m) => window.modesRequested.push(m),
          minimizar: async () => window.modesRequested.push('mini'),
          parar: async () => true,
          testar_voz: async () => true,
          alternar_microfone: (v) => {
            window.microfone(v);
            window.estado(v ? 'ouvindo' : 'idle');
          },
          enviar_comando: async (t) => {
            window.mensagem('user', t);
            window.mensagem('jarvis', 'CPU em 12%, RAM em 63% e bateria em 99%.', 'PC', 56);
            return true;
          },
        },
      };
      window.dispatchEvent(new Event('pywebviewready'));
      window.stats(12, 63);
    });

    await view('barra');
    assert.equal(await page.locator('#hudPanel').isVisible(), false);
    assert.equal(await page.locator('#btnMic').getAttribute('aria-pressed'), 'false');
    await photo('barra');

    // Minimizar e restaurar
    await page.click('button[title="Minimizar para pílula"]');
    await view('mini');
    await photo('mini');
    await page.dblclick('#miniPill');
    await view('barra');

    // Expandir HUD e verificar geometria alinhada com core/hud.py (y=0..54 e y=60..460)
    await page.click('#btnHud');
    await view('orbe');
    await photo('hud');
    const geom = await page.evaluate(() => {
      const bar = document.getElementById('topBar').getBoundingClientRect();
      const hud = document.getElementById('hudPanel').getBoundingClientRect();
      return {
        barTop: Math.round(bar.top),
        barBottom: Math.round(bar.bottom),
        hudTop: Math.round(hud.top),
        hudBottom: Math.round(hud.bottom),
      };
    });
    assert.deepEqual(geom, { barTop: 0, barBottom: 54, hudTop: 60, hudBottom: 460 });

    // Animação do orbe
    const frame = await page.evaluate(() => document.querySelector('#mainOrb').toDataURL());
    await page.waitForTimeout(180);
    assert.ok(await page.evaluate((first) => document.querySelector('#mainOrb').toDataURL() !== first, frame));

    // Gaveta de ajustes (Kokoro + RVC)
    await page.click('#btnVoiceChip');
    await page.waitForTimeout(150);
    await photo('ajustes');
    assert.equal(await page.locator('#settingsDrawer').isVisible(), true);
    await page.selectOption('#selVoz', 'rvc');
    await page.click('#settingsDrawer .btn-primary');
    assert.equal((await page.textContent('#voiceNameLabel')).trim(), 'Jarvis RVC');

    // Minimizar a partir do HUD e restaurar
    await page.click('button[title="Minimizar para pílula"]');
    await view('mini');
    await page.click('.mini-expand');
    await view('orbe');

    // Recolher para barra, testar microfone booleano + texto, wake word e envio de comando
    await page.click('#btnHud');
    await view('barra');
    await page.click('#btnMic');
    assert.equal(await page.getAttribute('#btnMic', 'aria-pressed'), 'true');
    await page.evaluate(() => window.microfone('escutando teste'));
    await page.click('#btnWake');
    assert.equal((await page.textContent('#wakeLabel')).trim(), 'Só Jarvis');

    await page.locator('#cmd').fill('Status do PC');
    await page.keyboard.press('Enter');
    await view('orbe');
    assert.equal((await page.locator('#chatFeed .msg.user').innerText()).trim(), 'Status do PC');

    // Ciclo de todos os estados garantindo limpeza das classes anteriores
    for (const st of ['ouvindo', 'pensando', 'gerando', 'falando', 'idle']) {
      await page.evaluate((s) => window.estado(s), st);
      const classes = await page.evaluate(() =>
        Array.from(document.body.classList).filter((c) => c.startsWith('estado-'))
      );
      assert.deepEqual(classes, [`estado-${st}`]);
    }

    await page.evaluate(() => window.estado('falando'));
    await photo('falando');
    await page.click('button[title="Minimizar para pílula"]');
    await view('mini');
    await photo('mini-voz');
    await page.evaluate(() => window.expandir(true));
    await view('orbe');
    assert.equal(await page.getAttribute('#btnMic', 'aria-pressed'), 'true');

    assert.deepEqual(
      await page.evaluate(() => window.modesRequested.slice(0, 7)),
      ['mini', 'barra', 'orbe', 'mini', 'orbe', 'barra', 'orbe']
    );
    assert.deepEqual(errors, []);
    console.log('Interface OK');
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
