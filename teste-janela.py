"""Ensaio com WebView2 oculto, sem ligar o microfone nem tocar áudio."""
import os
import threading
import time

from main import JarvisAPI, ROOT, criar_janela, webview


def limite():
    print('Tempo excedido no teste de janela', flush=True)
    os._exit(2)


timer = threading.Timer(40, limite)
timer.daemon = True
timer.start()
api = JarvisAPI()
api._voice.modo = 'mudo'
win = criar_janela(api, oculta=True)
ok = False
inicial = {}


def antes_de_ocultar():
    # pywebview restaura a opacidade para 1 ao ocultar uma janela de teste.
    inicial.update(opacidade=win.native.Opacity, topo=win.native.TopMost)


win.events.before_show += antes_de_ocultar


def teste():
    from System import Action
    from System.Windows.Forms import Screen
    global ok
    try:
        assert win.events.loaded.wait(15)
        time.sleep(.55)

        def conferir(modo):
            dados = {}
            def ler():
                f = win.native
                area = Screen.FromControl(f).WorkingArea
                dados.update(x=f.Left, y=f.Top, w=f.Width, h=f.Height, livre=area.Top,
                             centro=area.Left+area.Width//2, dpi=api._hud._px(96),
                             canto=f.Region.IsVisible(0, 0),
                             intervalo=f.Region.IsVisible(12, api._hud._px(57)),
                             painel=f.Region.IsVisible(100, api._hud._px(130)))
            win.native.Invoke(Action(ler))
            fator = dados['dpi'] / 96
            w, h = {'mini':(165,44),'orbe':(520,460),'barra':(520,54)}[modo]
            assert abs(dados['w']-w*fator)<=1 and abs(dados['h']-h*fator)<=1, dados
            assert not dados['canto'] and not dados['intervalo'], dados
            assert dados['painel'] == (modo == 'orbe'), dados
            assert win.evaluate_js("document.body.dataset.view") == modo
            print(modo, dados)
            return dados

        assert inicial['topo'] and .8 < inicial['opacidade'] < 1, inicial
        first = conferir('barra')
        assert abs(first['x'] + first['w']/2-first['centro'])<=1
        assert abs(first['y']-max(first['livre'],42*first['dpi']/96))<=1
        # O move do pywebview normalmente exibe a janela. Interceptar só a última
        # etapa permite testar o manipulador de arraste sem mostrar o ensaio.
        from System.Drawing import Point
        moves = []
        def mover(x, y):
            moves.append((x, y))
            def aplicar():
                win.native.Location = Point(api._hud._px(x), api._hud._px(y))
            win.native.Invoke(Action(aplicar))

        win.move = mover
        def arrastar(alvo):
            win.run_js("""
                document.querySelector('%s').dispatchEvent(new MouseEvent('mousedown',
                  {bubbles:true,clientX:20,clientY:24,buttons:1}))
                window.dispatchEvent(new MouseEvent('mousemove',
                  {screenX:480,screenY:104,buttons:1}))
                window.dispatchEvent(new MouseEvent('mouseup'))
            """ % alvo)
            time.sleep(.25)
        arrastar('#cmd')
        assert not moves
        arrastar('.drag-grip')
        assert moves == [(460, 80)], moves
        movida = conferir('barra')
        assert movida['x'] == api._hud._px(460) and movida['y'] == api._hud._px(80)
        win.run_js("document.querySelector('#btnHud').click()")
        time.sleep(.65)
        hud = conferir('orbe')
        assert movida['y'] == hud['y'] and movida['x'] == hud['x']
        geom = win.evaluate_js("""(() => {
            const b = document.getElementById('topBar').getBoundingClientRect();
            const h = document.getElementById('hudPanel').getBoundingClientRect();
            return [Math.round(b.top), Math.round(b.bottom), Math.round(h.top), Math.round(h.bottom)];
        })()""")
        assert geom == [0, 54, 60, 460], geom
        win.run_js("document.querySelector('button[title=\"Minimizar para pílula\"]').click()")
        time.sleep(.45)
        conferir('mini')
        win.run_js("document.querySelector('.mini-expand').click()")
        time.sleep(.5)
        conferir('orbe')
        win.run_js("document.querySelector('#btnHud').click()")
        time.sleep(.5)
        conferir('barra')
        win.run_js("window.microfone(true); window.microfone('teste'); window.microfone(false);")
        for st in ('ouvindo', 'pensando', 'gerando', 'falando', 'idle'):
            win.run_js(f"window.estado('{st}')")
            cls = win.evaluate_js("Array.from(document.body.classList).filter(c => c.startsWith('estado-'))")
            assert cls == [f"estado-{st}"], cls
        win.run_js("window.expandir(); window.pywebview.api.enviar_comando('Status do PC')")
        for _ in range(40):
            time.sleep(.1)
            if win.evaluate_js("document.querySelector('#chatFeed').textContent.includes('CPU')"):
                break
        assert win.evaluate_js("document.querySelector('#chatFeed').textContent.includes('CPU')")
        time.sleep(.45)
        conferir('orbe')
        ok = True
    finally:
        win.destroy()


webview.start(teste,storage_path=str(ROOT/'.webview-test'))
print('WebView2 OK' if ok else 'Falha')
raise SystemExit(int(not ok))
