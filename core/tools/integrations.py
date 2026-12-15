"""Ferramentas inspiradas nos projetos open-source dos vídeos (Vane, LibreTranslate, Buzz, Podcastfy, Cloudflare Audit, GWS, 20 Apps Grátis).

100% lazy (0 MB de RAM quando ocioso) e compatível com Windows 11 / 8 GB RAM / modo híbrido Online-Offline.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
import urllib.request
import wave

from core.connectivity import esta_online

ROOT = Path(__file__).resolve().parents[2]
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Catálogo curado offline dos 20 apps open-source grátis do GitHub que substituem assinaturas pagas
CATALOGO_OPENSOURCE_GRATIS = {
    "figma": ("Penpot", "https://github.com/penpot/penpot", "Design UI/UX e prototipagem open-source"),
    "jira": ("Plane", "https://github.com/makeplane/plane", "Gestão de projetos e sprints (substitui Jira, Linear, Monday, ClickUp)"),
    "linear": ("Plane", "https://github.com/makeplane/plane", "Gestão de projetos ágeis open-source"),
    "notion": ("SiYuan", "https://github.com/siyuan-note/siyuan", "Base de conhecimento local-first com blocos e Markdown"),
    "loom": ("Cap", "https://github.com/CapSoftware/Cap", "Gravação de tela e compartilhamento de vídeo"),
    "perplexity": ("Vane", "https://github.com/ItzCrazyKns/Vane", "Motor de busca com IA e citações"),
    "elevenlabs": ("Kokoro", "https://github.com/hexgrad/kokoro", "Síntese de voz neural local (já integrado no J.A.R.V.I.S.!)"),
    "docusign": ("Documenso", "https://github.com/documenso/documenso", "Assinatura digital de documentos"),
    "calendly": ("Cal.com DIY", "https://github.com/calcom/cal.diy", "Agendamento de reuniões"),
    "salesforce": ("Twenty", "https://github.com/twentyhq/twenty", "CRM moderno open-source"),
    "slack": ("Agentes Chat", "https://github.com/agentes-chat/agentes-chat", "Chat de equipe open-source"),
    "notebooklm": ("Podcastfy", "https://github.com/souzatharsis/podcastfy", "Transforma textos/PDFs em áudio-podcast"),
    "superhuman": ("Inbox Zero", "https://github.com/elie222/inbox-zero", "Assistente de limpeza e triagem de e-mail com IA"),
    "wispr": ("Handy", "https://github.com/cjpais/Handy", "Ditado de voz local no computador"),
    "granola": ("Anarlog", "https://github.com/fastrepl/anarlog", "Notas automáticas de reunião"),
    "traducao": ("LibreTranslate", "https://github.com/LibreTranslate/LibreTranslate", "API de tradução neural self-hosted"),
    "transcricao": ("Buzz", "https://github.com/chidiwilliams/buzz", "Transcrição offline de áudio/vídeo com Whisper"),
    "upscale": ("Upscayl", "https://github.com/upscayl/upscayl", "Upscaler de imagens com IA offline"),
    "chatgpt": ("Cherry Studio", "https://github.com/CherryHQ/cherry-studio", "Cliente desktop multi-modelo de IA"),
    "intercom": ("Chatwoot", "https://github.com/chatwoot/chatwoot", "Central de atendimento omnichannel"),
    "buffer": ("Postiz", "https://github.com/gitroomhq/postiz-app", "Agendamento de redes sociais"),
    # Top 10 GitHub Trending (Outubro 2026 — Tecnativo)
    "voicestudio": ("VoiceStudio", "https://github.com/debpalash/VoiceStudio", "Estúdio open-source de síntese e clonagem vocal"),
    "ponytail": ("Ponytail", "https://github.com/DietrichGebert/ponytail", "Ferramenta open-source de alta performance"),
    "seguranca_codigo": ("Cloudflare Security Audit Skill", "https://github.com/cloudflare/security-audit-skill", "Auditoria de segurança de código (já integrado no J.A.R.V.I.S.!)"),
    "ecc": ("ECC", "https://github.com/affaan-m/ECC", "Configurações, skills e padrões avançados para agentes de IA"),
    "paperclip": ("Paperclip", "https://github.com/paperclipai/paperclip", "Orquestração de agentes e automação de tarefas"),
    "hyperframes": ("HyperFrames", "https://github.com/heygen-com/hyperframes", "Composição programática de vídeos com IA"),
    "agent_reach": ("Agent Reach", "https://github.com/Panniantong/Agent-Reach", "Acesso multi-plataforma web/social para agentes de IA"),
    "impeccable": ("Impeccable", "https://github.com/pbakaus/impeccable", "Skills de polimento de UI/UX e design para agentes"),
    "ai_engineering": ("AI Engineering from Scratch", "https://github.com/rohitg00/ai-engineering-from-scratch", "Guia prático de engenharia de IA do zero"),
    "ghidra": ("Ghidra (NSA)", "https://github.com/NationalSecurityAgency/ghidra", "Suite open-source de engenharia reversa de binários"),
}

_REGRAS_AUDITORIA = (
    ("shell_true", "ALTA", re.compile(r"\bshell\s*=\s*True\b"), "Uso de shell=True (risco de command injection)."),
    ("eval_exec", "ALTA", re.compile(r"(?<!\.)\b(?:eval|exec)\s*\("), "Uso de eval()/exec() dinâmico."),
    ("segredo_api", "CRÍTICA", re.compile(r"(?:gsk_[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z_\-]{18,}|sk-[A-Za-z0-9_\-]{18,}|xai-[A-Za-z0-9_\-]{14,})"), "Possível chave de API exposta em texto claro."),
    ("yaml_inseguro", "MÉDIA", re.compile(r"\byaml\.load\s*\([^)]*\)(?!.*SafeLoader)"), "yaml.load sem SafeLoader (use yaml.safe_load)."),
    ("pickle_loads", "MÉDIA", re.compile(r"\bpickle\.loads?\s*\("), "Desserialização pickle insegura para dados externos."),
    ("sql_concat", "MÉDIA", re.compile(r"(?:SELECT|INSERT|UPDATE|DELETE)\s+.{0,40}(?:\+\s*[a-zA-Z_]|f[\"'])", re.I), "Possível concatenação direta em query SQL (use parâmetros '?')."),
)


def consultar_alternativa_opensource(termo: str = "") -> str:
    """Consulta o catálogo offline dos 20 apps open-source grátis do GitHub que substituem assinaturas pagas."""
    q = str(termo or "").strip().lower()
    if not q:
        linhas = [f"- {nome} (substitui {k.title()}): {desc} — {url}" for k, (nome, url, desc) in list(CATALOGO_OPENSOURCE_GRATIS.items())[:10]]
        return "Principais alternativas grátis open-source do GitHub:\n" + "\n".join(linhas)
    achados = []
    for k, (nome, url, desc) in CATALOGO_OPENSOURCE_GRATIS.items():
        if q in k or q in nome.lower() or q in desc.lower():
            achados.append(f"{nome} ({url}) — {desc} [substitui {k.title()}]")
    if not achados:
        return f"Não encontrei no catálogo local uma alternativa específica para '{termo}'. Consulte https://github.com/btw-so/open-source-alternatives."
    return "Alternativas grátis open-source encontradas:\n" + "\n".join(f"- {a}" for a in achados[:5])


def traduzir_texto(texto: str, destino: str = "en", origem: str = "auto") -> str:
    """Traduz texto usando LibreTranslate local/configurado ou fallback HTTP gratuito MyMemory."""
    txt = str(texto or "").strip()
    if not txt:
        return "Informe o texto que deseja traduzir."
    dst = str(destino or "en").strip().lower()[:5]
    src = str(origem or "auto").strip().lower()[:5]

    # 1) Tenta LibreTranslate local/configurado (funciona até offline se rodando em 127.0.0.1:5000!)
    lt_url = os.getenv("LIBRETRANSLATE_URL", "").strip()
    if lt_url:
        try:
            payload = json.dumps({"q": txt[:2000], "source": src, "target": dst, "format": "text"}).encode("utf-8")
            req = urllib.request.Request(
                lt_url.rstrip("/") + "/translate",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                dados = json.loads(resp.read().decode("utf-8"))
                trad = str(dados.get("translatedText") or "").strip()
                if trad:
                    return f"Tradução ({dst}): {trad}"
        except Exception:
            pass

    if not esta_online():
        return "No momento eu não posso traduzir online, pois estou sem acesso à internet (e nenhum LibreTranslate local está ativo)."

    # 2) Fallback online leve (MyMemory REST API gratuita, 0 dependências extras)
    par_src = "pt" if src == "auto" else src
    if par_src == dst:
        par_src = "en" if dst == "pt" else "pt"
    try:
        qs = urllib.parse.urlencode({"q": txt[:500], "langpair": f"{par_src}|{dst}"})
        req = urllib.request.Request(
            f"https://api.mymemory.translated.net/get?{qs}",
            headers={"User-Agent": "JARVIS-Desktop/2.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
            trad = str((dados.get("responseData") or {}).get("translatedText") or "").strip()
            if trad:
                return f"Tradução ({par_src} -> {dst}): {trad}"
    except Exception as exc:
        return f"Não consegui concluir a tradução no momento ({type(exc).__name__})."
    return "Não foi possível traduzir o texto informado."


def pesquisa_profunda(consulta: str, max_fontes: int = 3) -> str:
    """Pesquisa profunda com citações numeradas [1]..[N] inspirada no Vane/Perplexity (DDGS + extração de páginas)."""
    q = str(consulta or "").strip()
    if not q:
        return "Informe o tema da pesquisa profunda."
    if not esta_online():
        return "No momento eu não posso, pois estou sem acesso à internet."
    try:
        from ddgs import DDGS
    except ImportError:
        return "Biblioteca ddgs indisponível para pesquisa profunda."

    try:
        with DDGS() as ddgs:
            brutos = list(ddgs.text(q, region="br-pt", max_results=max(2, min(5, int(max_fontes)))))
    except Exception as exc:
        return f"Erro na pesquisa profunda: {type(exc).__name__}."

    if not brutos:
        return f"Nenhum resultado encontrado na web para '{q}'."

    blocos = []
    for idx, item in enumerate(brutos[: int(max_fontes)], start=1):
        titulo = str(item.get("title") or "Fonte").strip()
        url = str(item.get("href") or "").strip()
        snippet = str(item.get("body") or "").strip()
        extra = ""
        if url and idx <= 2:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                html = urllib.request.urlopen(req, timeout=6).read().decode("utf-8", errors="ignore")
                try:
                    import trafilatura

                    limpo_tf = trafilatura.extract(html, include_comments=False, include_tables=False) or ""
                except Exception:
                    limpo_tf = ""
                if limpo_tf:
                    extra = " ".join(limpo_tf.split())[:420]
                else:
                    limpo = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
                    limpo = re.sub(r"<[^>]+>", " ", limpo)
                    extra = " ".join(limpo.split())[:320]
            except Exception:
                extra = ""
        corpo = extra or snippet
        blocos.append(f"[{idx}] {titulo} ({url})\n{corpo[:360]}")
    return f"Dossiê de pesquisa profunda para '{q}':\n\n" + "\n\n".join(blocos)


def transcrever_arquivo_audio(caminho_arquivo: str, salvar_em_notas: bool = False) -> str:
    """Transcreve arquivo de áudio local (.wav/.mp3/.m4a/.ogg) 100% offline via faster-whisper (.piper), estilo Buzz/Anarlog."""
    p = Path(str(caminho_arquivo or "").strip().strip('"'))
    if not p.is_file():
        return f"Arquivo de áudio não encontrado: {caminho_arquivo}"

    pcm = b""
    try:
        if p.suffix.lower() == ".wav":
            with wave.open(str(p), "rb") as f:
                if f.getnchannels() == 1 and f.getsampwidth() == 2 and f.getframerate() == 16000:
                    pcm = f.readframes(f.getnframes())
        if not pcm:
            ffmpeg = Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe"
            ffmpeg_bin = str(ffmpeg) if ffmpeg.is_file() else (shutil.which("ffmpeg") or "")
            if not ffmpeg_bin:
                return "FFmpeg não encontrado para converter este formato de áudio (use WAV 16kHz mono ou instale FFmpeg)."
            with tempfile.TemporaryDirectory(prefix="jarvis-tr-") as tmp:
                wav_tmp = Path(tmp) / "conv.wav"
                subprocess.run(
                    [ffmpeg_bin, "-loglevel", "error", "-y", "-i", str(p), "-ac", "1", "-ar", "16000", "-f", "wav", str(wav_tmp)],
                    check=True,
                    timeout=30,
                    capture_output=True,
                    creationflags=FLAGS,
                )
                with wave.open(str(wav_tmp), "rb") as f:
                    pcm = f.readframes(f.getnframes())
    except Exception as exc:
        return f"Falha ao preparar áudio '{p.name}': {type(exc).__name__}."

    from core.ai_worker import transcrever_offline_worker

    texto = transcrever_offline_worker(pcm, prompt="Transcrição fiel em Português do Brasil.")
    if not texto:
        return f"Não consegui extrair fala audível do arquivo '{p.name}'."
    if salvar_em_notas:
        try:
            from core.tools.documents import nota_rapida

            nota_rapida("salvar", texto[:2500], titulo=f"Transcrição {p.name}")
        except Exception:
            pass
    return f"Transcrição de '{p.name}':\n{texto}"


def gerar_podcast_resumo(texto: str, nome_arquivo: str = "", destino_dir=None) -> str:
    """Converte texto/resumo em arquivo WAV narrado local (estilo Podcastfy offline usando nossa Sintese)."""
    conteudo = " ".join(str(texto or "").split()).strip()
    if len(conteudo) < 12:
        return "Informe um texto ou resumo maior para gerar o áudio-podcast."
    pasta = Path(destino_dir) if destino_dir else (Path.home() / "Desktop")
    pasta.mkdir(parents=True, exist_ok=True)
    nome = re.sub(r"[^a-zA-Z0-9_\-\.]+", "_", str(nome_arquivo or "").strip())
    if not nome:
        nome = f"jarvis_podcast_{datetime.now():%Y%m%d_%H%M%S}.wav"
    if not nome.lower().endswith(".wav"):
        nome += ".wav"
    saida = pasta / nome

    from core.speech import Sintese, validar_wav

    sintese = Sintese()
    cancel = threading.Event()
    chunks_pcm = []
    params_wav = None
    for _, wav_bytes in sintese.gerar_stream_com_texto(conteudo[:2500], "piper", cancel, lambda *_: None, limite=220):
        if not validar_wav(wav_bytes):
            continue
        with wave.open(io_bytes(wav_bytes), "rb") as f:
            if params_wav is None:
                params_wav = (f.getnchannels(), f.getsampwidth(), f.getframerate())
            if (f.getnchannels(), f.getsampwidth(), f.getframerate()) == params_wav:
                chunks_pcm.append(f.readframes(f.getnframes()))

    if not chunks_pcm or params_wav is None:
        return "Não foi possível sintetizar o áudio-resumo no momento."
    with wave.open(str(saida), "wb") as out:
        out.setnchannels(params_wav[0])
        out.setsampwidth(params_wav[1])
        out.setframerate(params_wav[2])
        out.writeframes(b"".join(chunks_pcm))
    return f"Áudio-resumo (podcast) gerado em: {saida}"


def io_bytes(data: bytes):
    import io

    return io.BytesIO(data)


def auditar_codigo_seguranca(caminho: str) -> str:
    """Audita arquivo ou pasta de código contra vulnerabilidades comuns (estilo Cloudflare Security Audit Skill)."""
    alvo = Path(str(caminho or "").strip().strip('"'))
    if not alvo.exists():
        return f"Caminho não encontrado para auditoria: {caminho}"

    arquivos = [alvo] if alvo.is_file() else [
        p for p in alvo.rglob("*")
        if p.is_file()
        and p.suffix.lower() in {".py", ".js", ".ts", ".cjs", ".mjs", ".json", ".env"}
        and not any(ign in p.parts for ign in (".venv", ".piper", "node_modules", ".git", "__pycache__"))
    ][:80]

    achados = []
    for arq in arquivos:
        try:
            linhas = arq.read_text("utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for num, linha in enumerate(linhas, start=1):
            for cod, sev, padrao, desc in _REGRAS_AUDITORIA:
                if padrao.search(linha):
                    achados.append(f"[{sev}] {arq.name}:{num} ({cod}) — {desc}")
                    if len(achados) >= 25:
                        break
            if len(achados) >= 25:
                break
        if len(achados) >= 25:
            break

    if not achados:
        return f"Auditoria concluída em {len(arquivos)} arquivo(s): nenhuma vulnerabilidade óbvia encontrada."
    return f"Auditoria encontrou {len(achados)} alerta(s) em {len(arquivos)} arquivo(s):\n" + "\n".join(achados)


def executar_google_workspace_cli(comando: str) -> str:
    """Executa subcomandos seguros do Google Workspace CLI (gws) sem shell=True quando instalado no PATH."""
    if not esta_online():
        return "No momento eu não posso acessar o Google Workspace, pois estou sem acesso à internet."
    gws_bin = shutil.which("gws")
    if not gws_bin:
        return (
            "O Google Workspace CLI (gws) ainda não está instalado neste PC. "
            "Para usar Gmail/Agenda/Planilhas via CLI, instale de https://github.com/googleworkspace/cli."
        )
    partes = [p for p in str(comando or "").strip().split() if p]
    if not partes:
        return "Informe o subcomando do gws (ex.: 'calendar events list' ou 'gmail messages list')."
    if partes[0].lower() == "gws":
        partes = partes[1:]
    permitidos = {"calendar", "gmail", "drive", "sheets", "docs"}
    if not partes or partes[0].lower() not in permitidos:
        return f"Subcomando gws não permitido. Use um de: {', '.join(sorted(permitidos))}."
    try:
        res = subprocess.run(
            [gws_bin, *partes],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            creationflags=FLAGS,
        )
        saida = (res.stdout or res.stderr or "").strip()
        return saida[:1800] if saida else f"gws finalizado com código {res.returncode}."
    except Exception as exc:
        return f"Erro ao executar gws: {type(exc).__name__}."


def melhorar_imagem_upscale(caminho_imagem: str, escala: int = 2, destino_dir=None) -> str:
    """Melhora resolução e nitidez de uma imagem 100% offline (estilo Upscayl; usa upscayl-bin se instalado ou Pillow Lanczos+nitidez)."""
    from PIL import Image, ImageEnhance, ImageFilter

    p = Path(str(caminho_imagem or "").strip().strip('"'))
    if not p.is_file():
        return f"Imagem não encontrada: {caminho_imagem}"
    fator = max(2, min(4, int(escala)))
    pasta = Path(destino_dir) if destino_dir else p.parent
    pasta.mkdir(parents=True, exist_ok=True)
    saida = pasta / f"{p.stem}_upscale_{fator}x.png"

    # 1) Se upscayl-bin estiver instalado no PATH, usa o motor neural Real-ESRGAN nativo
    up_bin = shutil.which("upscayl-bin")
    if up_bin:
        try:
            subprocess.run(
                [up_bin, "-i", str(p), "-o", str(saida), "-s", str(fator)],
                check=True,
                timeout=60,
                capture_output=True,
                shell=False,
                creationflags=FLAGS,
            )
            if saida.is_file():
                return f"Imagem ampliada {fator}x via Upscayl salva em: {saida}"
        except Exception:
            pass

    # 2) Motor local nativo leve (0 MB extra): Lanczos + UnsharpMask + contraste equilibrado
    try:
        with Image.open(p) as im:
            rgb = im.convert("RGB")
            nova_w = min(7680, rgb.width * fator)
            nova_h = min(4320, rgb.height * fator)
            ampliada = rgb.resize((nova_w, nova_h), Image.Resampling.LANCZOS)
            ampliada = ampliada.filter(ImageFilter.UnsharpMask(radius=1.4, percent=145, threshold=3))
            ampliada = ImageEnhance.Contrast(ampliada).enhance(1.06)
            ampliada.save(saida, format="PNG", optimize=True)
        return f"Imagem ampliada {fator}x ({nova_w}x{nova_h}) salva em: {saida}"
    except Exception as exc:
        return f"Não foi possível melhorar a imagem '{p.name}': {type(exc).__name__}."


def gravar_tela_video(duracao_s: int = 10, fps: int = 15, nome_arquivo: str = "", destino_dir=None) -> str:
    """Grava vídeo da tela do Windows em MP4 leve via FFmpeg gdigrab (estilo Cap/Loom, 0 MB RAM quando ocioso)."""
    dur = max(2, min(120, int(duracao_s)))
    fps_val = max(5, min(30, int(fps)))
    pasta = Path(destino_dir) if destino_dir else (Path.home() / "Desktop")
    pasta.mkdir(parents=True, exist_ok=True)
    nome = re.sub(r"[^a-zA-Z0-9_\-\.]+", "_", str(nome_arquivo or "").strip())
    if not nome:
        nome = f"jarvis_gravacao_{datetime.now():%Y%m%d_%H%M%S}.mp4"
    if not nome.lower().endswith(".mp4"):
        nome += ".mp4"
    saida = pasta / nome

    ffmpeg = Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe"
    ffmpeg_bin = str(ffmpeg) if ffmpeg.is_file() else (shutil.which("ffmpeg") or "")
    if not ffmpeg_bin:
        return "FFmpeg não encontrado para gravar a tela em MP4."

    try:
        subprocess.run(
            [
                ffmpeg_bin,
                "-loglevel",
                "error",
                "-y",
                "-f",
                "gdigrab",
                "-framerate",
                str(fps_val),
                "-t",
                str(dur),
                "-i",
                "desktop",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                str(saida),
            ],
            check=True,
            timeout=dur + 20,
            capture_output=True,
            shell=False,
            creationflags=FLAGS,
        )
        if saida.is_file() and saida.stat().st_size > 1024:
            return f"Gravação de tela ({dur}s) salva em: {saida}"
        return "A gravação terminou mas o arquivo MP4 ficou vazio."
    except Exception as exc:
        return f"Erro ao gravar a tela: {type(exc).__name__}."


def editar_video_ffmpeg(
    caminho_video: str,
    acao: str = "cortar",
    inicio: str = "00:00:00",
    fim: str = "",
    destino_dir=None,
) -> str:
    """Edita vídeo/áudio localmente via FFmpeg sem shell=True (cortar, extrair_audio, comprimir_whatsapp, reels_shorts)."""
    p = Path(str(caminho_video or "").strip().strip('"'))
    if not p.is_file():
        return f"Arquivo de vídeo não encontrado: {caminho_video}"

    ffmpeg = Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe"
    ffmpeg_bin = str(ffmpeg) if ffmpeg.is_file() else (shutil.which("ffmpeg") or "")
    if not ffmpeg_bin:
        return "FFmpeg não encontrado no sistema para editar o vídeo."

    pasta = Path(destino_dir) if destino_dir else p.parent
    pasta.mkdir(parents=True, exist_ok=True)
    op = str(acao or "cortar").strip().lower()
    ts_re = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?$|^\d+(?:\.\d+)?$")
    t_ini = str(inicio or "00:00:00").strip()
    t_fim = str(fim or "").strip()
    if t_ini and not ts_re.match(t_ini):
        return "Formato de tempo inicial inválido (use HH:MM:SS ou segundos)."
    if t_fim and not ts_re.match(t_fim):
        return "Formato de tempo final inválido (use HH:MM:SS ou segundos)."

    if op == "cortar":
        saida = pasta / f"{p.stem}_corte{p.suffix or '.mp4'}"
        cmd = [ffmpeg_bin, "-loglevel", "error", "-y", "-ss", t_ini, "-i", str(p)]
        if t_fim:
            cmd.extend(["-to", t_fim])
        cmd.extend(["-c", "copy", str(saida)])
    elif op == "extrair_audio":
        saida = pasta / f"{p.stem}_audio.mp3"
        cmd = [ffmpeg_bin, "-loglevel", "error", "-y", "-i", str(p), "-vn", "-c:a", "libmp3lame", "-q:a", "3", str(saida)]
    elif op == "comprimir_whatsapp":
        saida = pasta / f"{p.stem}_whatsapp.mp4"
        cmd = [
            ffmpeg_bin, "-loglevel", "error", "-y", "-i", str(p),
            "-vf", "scale='min(1280,iw)':-2", "-c:v", "libx264", "-crf", "28",
            "-preset", "fast", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(saida),
        ]
    elif op == "reels_shorts":
        saida = pasta / f"{p.stem}_reels_9x16.mp4"
        cmd = [ffmpeg_bin, "-loglevel", "error", "-y"]
        if t_ini and t_ini != "00:00:00":
            cmd.extend(["-ss", t_ini])
        cmd.extend(["-i", str(p)])
        if t_fim:
            cmd.extend(["-to", t_fim])
        cmd.extend([
            "-vf", "crop='min(iw,ih*9/16)':ih,scale=1080:1920:flags=lanczos",
            "-c:v", "libx264", "-crf", "24", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", str(saida),
        ])
    else:
        return "Ação inválida. Use: cortar, extrair_audio, comprimir_whatsapp ou reels_shorts."

    try:
        subprocess.run(cmd, check=True, timeout=120, capture_output=True, shell=False, creationflags=FLAGS)
        if saida.is_file() and saida.stat().st_size > 512:
            return f"Edição '{op}' concluída com sucesso: {saida}"
        return f"FFmpeg concluiu '{op}', mas o arquivo de saída ficou vazio."
    except Exception as exc:
        return f"Erro na edição FFmpeg ({op}): {type(exc).__name__}."


def _localizar_executavel_cli(nome: str, extras: list[Path] | None = None) -> str:
    achado = shutil.which(nome)
    if achado:
        return achado
    for cand in (extras or []):
        if cand.is_file():
            return str(cand)
    return ""


def usar_agent_browser(acao: str = "ler_url", alvo: str = "", texto: str = "") -> str:
    """Controla a CLI oficial vercel-labs/agent-browser usando o motor Mozilla Firefox (sem duplicar Chromium)."""
    if not esta_online() and acao != "fechar":
        return "No momento eu não posso navegar na web, pois estou sem acesso à internet."
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming")))
    cli = _localizar_executavel_cli(
        "agent-browser",
        [appdata / "npm/agent-browser.cmd", appdata / "npm/agent-browser.exe"],
    )
    if not cli:
        return "CLI agent-browser não encontrada no sistema. Instale com: npm install -g agent-browser."

    op = str(acao or "ler_url").strip().lower()
    alvo_s = str(alvo or "").strip()
    txt_s = str(texto or "").strip()

    def _run_ab(args_cmd: list[str], timeout_s: int = 28) -> tuple[int, str]:
        p = subprocess.run(
            [cli, *args_cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=timeout_s,
            shell=False,
            creationflags=FLAGS,
        )
        out = (p.stdout or "").strip() or (p.stderr or "").strip()
        return p.returncode, out

    try:
        if op == "ler_url":
            if not alvo_s:
                return "Informe uma URL para ler com agent-browser."
            if not alvo_s.startswith(("http://", "https://")):
                alvo_s = "https://" + alvo_s
            code, out = _run_ab(["read", alvo_s], timeout_s=24)
            return out[:4500] if out else f"Página lida sem texto retornável (código {code})."

        if op == "abrir":
            if not alvo_s:
                return "Informe a URL para abrir no agent-browser."
            if not alvo_s.startswith(("http://", "https://")):
                alvo_s = "https://" + alvo_s
            code, out1 = _run_ab(["--engine", "firefox", "open", alvo_s], timeout_s=32)
            if code != 0:
                return f"Falha ao abrir URL no agent-browser: {out1[:800]}"
            _, snap = _run_ab(["--engine", "firefox", "snapshot", "-i"], timeout_s=20)
            return (f"{out1}\n{snap}").strip()[:4500]

        if op == "snapshot":
            _, snap = _run_ab(["--engine", "firefox", "snapshot", "-i"], timeout_s=20)
            return snap[:4500] or "Nenhum elemento interativo visível."

        if op == "clicar":
            if not alvo_s:
                return "Informe o @ref (ex: @e1) ou seletor para clicar."
            code, out1 = _run_ab(["--engine", "firefox", "click", alvo_s], timeout_s=20)
            if code != 0:
                return f"Não foi possível clicar em '{alvo_s}': {out1[:600]}"
            _, snap = _run_ab(["--engine", "firefox", "snapshot", "-i"], timeout_s=20)
            return (f"{out1}\n{snap}").strip()[:4500]

        if op == "preencher":
            if not alvo_s:
                return "Informe o @ref do campo para preencher."
            code, out1 = _run_ab(["--engine", "firefox", "fill", alvo_s, txt_s], timeout_s=20)
            return out1[:2000] if code == 0 else f"Erro ao preencher '{alvo_s}': {out1[:600]}"

        if op == "fechar":
            _, out1 = _run_ab(["close"], timeout_s=12)
            return out1 or "Sessão agent-browser fechada."

        return "Ação inválida. Use: ler_url, abrir, snapshot, clicar, preencher ou fechar."
    except subprocess.TimeoutExpired:
        return f"Tempo limite excedido no agent-browser ({op})."
    except Exception as exc:
        return f"Erro no agent-browser ({op}): {type(exc).__name__}."


def usar_agent_reach(canal: str = "youtube", acao: str = "search", alvo: str = "") -> str:
    """Executa a CLI oficial Panniantong/Agent-Reach para pesquisar/ler YouTube (legendas), GitHub, Web e mais."""
    if not esta_online() and str(canal or "").strip().lower() != "channels":
        return "No momento eu não posso consultar plataformas online, pois estou sem acesso à internet."
    cli = _localizar_executavel_cli(
        "agent-reach",
        [Path.home() / ".local/bin/agent-reach.exe"],
    )
    if not cli:
        return "CLI agent-reach não encontrada no sistema."

    ch = str(canal or "youtube").strip().lower()
    op = str(acao or "search").strip().lower()
    alvo_s = str(alvo or "").strip()
    permitidos = {"channels", "read", "youtube", "github", "web", "v2ex", "bilibili", "reddit"}
    if ch not in permitidos:
        return f"Canal '{ch}' não permitido. Use: {', '.join(sorted(permitidos))}."

    if ch == "channels":
        cmd = [cli, "channels"]
    elif ch == "read":
        if not alvo_s:
            return "Informe a URL para leitura via agent-reach."
        cmd = [cli, "read", alvo_s]
    else:
        if not alvo_s:
            return f"Informe o termo ou URL para {ch} {op}."
        cmd = [cli, ch, op, alvo_s]

    try:
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=35,
            shell=False,
            creationflags=FLAGS,
        )
        out = (p.stdout or "").strip() or (p.stderr or "").strip()
        if not out:
            return f"Agent-Reach finalizou sem saída (código {p.returncode})."
        return out[:4500]
    except subprocess.TimeoutExpired:
        return f"Tempo limite excedido ao consultar {ch} no Agent-Reach."
    except Exception as exc:
        return f"Erro no Agent-Reach ({ch}): {type(exc).__name__}."



