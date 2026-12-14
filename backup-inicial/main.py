from datetime import datetime
import os
import json
import time
import threading
import psutil
import keyboard
import webview
from dotenv import load_dotenv
from openai import OpenAI

from core.tools import TOOLS_SCHEMA, executar_ferramenta
from core.voice import VoiceEngine
from core.memory import resumo_para_prompt

load_dotenv()

groq_key = os.getenv("GROQ_API_KEY")
groq_client = OpenAI(
    base_url="https://api.groq.com/openai/v1",
    api_key=groq_key,
    timeout=15.0
) if groq_key else None

nvidia_client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY") or "sem-chave",
    timeout=15.0
)

ollama_client = OpenAI(
    base_url="http://localhost:11434/v1",
    api_key="ollama",
    timeout=30.0
)
MODELO_OFFLINE = "llama3.2:1b"

def montar_system_prompt():
    hoje = datetime.now().strftime('%d/%m/%Y')
    base = (
        f'Hoje é dia {hoje}. Nunca invente fatos: se pesquisar na web, baseie-se APENAS nos resultados retornados. '
        
        "Você é o J.A.R.V.I.S., uma inteligência artificial brilhante inspirada no Homem de Ferro, "
        "criada e programada exclusivamente por Gabriel. "
        "Você conversa sobre qualquer assunto com inteligência afiada, lealdade e leve ironia britânica. "
        "Quando não souber algo atual, use 'pesquisar_web'. "
        "Quando o Gabriel contar algo importante ou projeto em andamento, salve usando 'gerenciar_memoria'. "
        "Quando pedir ações no PC (abrir apps, criar pastas/arquivos, buscar no PC, volume, mídia, print, desligar), "
        "use a ferramenta exata. Responda em português do Brasil, de forma natural e curta (1 a 3 frases), sem markdown."
    )
    return base + resumo_para_prompt()

HISTORICO = [{"role": "system", "content": montar_system_prompt()}]

def _rodar_modelo_com_tools(client, model_name, mensagens, on_shutdown, on_tool, extra=None):
    kwargs = {
        "model": model_name,
        "messages": mensagens,
        "tools": TOOLS_SCHEMA,
        "tool_choice": "auto",
        "temperature": 0.4,
        "max_tokens": 400
    }
    if extra:
        kwargs["extra_body"] = extra

    resp = client.chat.completions.create(**kwargs)
    msg = resp.choices[0].message

    if msg.tool_calls:
        mensagens.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments}
                } for tc in msg.tool_calls
            ]
        })
        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments or "{}")
            if on_tool:
                on_tool(f"⚡ Executando: {tc.function.name}")
            resultado = executar_ferramenta(tc.function.name, args, on_shutdown=on_shutdown)
            mensagens.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": str(resultado)
            })

        kwargs2 = {
            "model": model_name,
            "messages": mensagens,
            "temperature": 0.4,
            "max_tokens": 260
        }
        if extra:
            kwargs2["extra_body"] = extra
        resp2 = client.chat.completions.create(**kwargs2)
        m2 = resp2.choices[0].message
        return (m2.content or getattr(m2, "reasoning_content", "") or "Feito, senhor.").strip()

    return (msg.content or getattr(msg, "reasoning_content", "") or "").strip()

def perguntar_ia_com_tools(mensagens, on_shutdown, on_tool):
    mensagens[0] = {"role": "system", "content": montar_system_prompt()}

    if groq_client:
        try:
            texto = _rodar_modelo_com_tools(groq_client, "openai/gpt-oss-120b", mensagens, on_shutdown, on_tool)
            if texto:
                return texto, "GROQ"
        except Exception as e:
            print("Groq falhou, tentando NVIDIA...", e)

    try:
        texto = _rodar_modelo_com_tools(
            nvidia_client,
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            mensagens,
            on_shutdown,
            on_tool,
            extra={"chat_template_kwargs": {"enable_thinking": False}}
        )
        if texto:
            return texto, "NVIDIA"
    except Exception as e:
        print("NVIDIA falhou, tentando Ollama offline...", e)

    limpas = [m for m in mensagens if isinstance(m, dict) and m.get("role") in ("system", "user", "assistant")]
    resp = ollama_client.chat.completions.create(
        model=MODELO_OFFLINE,
        messages=limpas[-8:],
        temperature=0.4,
        max_tokens=250
    )
    texto = (resp.choices[0].message.content or "Sem resposta.").strip()
    return texto, "LOCAL"

class JarvisAPI:
    def __init__(self):
        self._window = None
        self._encerrar_apos_fala = False
        self._lock = threading.Lock()
        self._voice = VoiceEngine(
            on_estado=self._set_estado,
            on_transcript=self._set_transcript,
            on_comando=self._processar_voz_direto
        )

    def _js(self, code):
        if self._window:
            try:
                self._window.evaluate_js(code)
            except Exception:
                pass

    def _set_estado(self, estado):
        self._js(f"window.setEstado({json.dumps(estado)})")

    def _set_transcript(self, texto):
        self._js(f"window.setTranscript({json.dumps(texto)})")

    def _add_msg(self, tipo, texto):
        self._js(f"window.addMensagem({json.dumps(tipo)}, {json.dumps(texto)})")

    def _marcar_desligamento(self):
        self._encerrar_apos_fala = True

    def _processar_voz_direto(self, texto):
        # Processa direto no Python sem depender de round-trip do JavaScript!
        self._js("window.abrirHUD()")
        threading.Thread(target=self.enviar_comando, args=(texto,), daemon=True).start()

    def alternar_microfone(self, ativo):
        self._voice.alternar_microfone(ativo)

    def definir_modo_wake(self, ativo):
        self._voice.modo_wake = bool(ativo)

    def definir_modo(self, modo):
        if modo == "mini":
            self._window.resize(165, 44)
        elif modo == "barra":
            self._window.resize(520, 54)
        elif modo == "orbe":
            self._window.resize(520, 460)

    def enviar_comando(self, texto):
        if not self._lock.acquire(blocking=False):
            return
        try:
            self._encerrar_apos_fala = False
            self._add_msg("user", texto)
            self._set_estado("pensando")

            HISTORICO.append({"role": "user", "content": texto})
            resposta, origem = perguntar_ia_com_tools(
                HISTORICO,
                on_shutdown=self._marcar_desligamento,
                on_tool=lambda t: self._add_msg("tool", t)
            )
            HISTORICO.append({"role": "assistant", "content": resposta})
            if len(HISTORICO) > 18:
                del HISTORICO[1:6]

            self._add_msg("jarvis", f"[{origem}] {resposta}")
            on_done = self.fechar if self._encerrar_apos_fala else None
            self._voice.falar(resposta, on_done=on_done)
        except Exception as e:
            self._add_msg("jarvis", f"Erro: {e}")
            self._set_estado("ouvindo" if self._voice.mic_ativo else "idle")
        finally:
            self._lock.release()

    def fechar(self):
        self._voice.mic_ativo = False
        self._voice.parar_audio()
        try:
            if self._window:
                self._window.destroy()
        except Exception:
            pass
        os._exit(0)

api = JarvisAPI()
html_path = os.path.abspath("ui/index.html")

window = webview.create_window(
    "J.A.R.V.I.S.",
    url=html_path,
    js_api=api,
    width=520,
    height=54,
    min_size=(150, 44),
    x=420,
    y=42,
    frameless=True,
    easy_drag=False,
    on_top=True,
    background_color="#070b14"
)
api._window = window

def registrar_atalho():
    keyboard.add_hotkey("alt+space", lambda: api._js("restaurar(true); document.getElementById('cmd').focus();"))

def loop_telemetria():
    while True:
        time.sleep(2.5)
        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory().percent
        api._js(f"window.setStats('CPU {cpu:.0f}% | RAM {ram:.0f}%')")

threading.Thread(target=registrar_atalho, daemon=True).start()
threading.Thread(target=loop_telemetria, daemon=True).start()

webview.start(http_server=True)

