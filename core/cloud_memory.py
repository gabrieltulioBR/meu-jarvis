"""Sincronização sob demanda com Google Drive API v3 (pasta JARVIS_Memory, 0 MB de RAM quando desativada)."""
from datetime import datetime
import importlib.util
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PREFS_PATH = ROOT / "preferencias.json"
CREDENTIALS_PATH = ROOT / "credentials_gdrive.json"
TOKEN_PATH = ROOT / "token_gdrive.json"
PASTA_DRIVE_NOME = "JARVIS_Memory"
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

_PADRAO_SEGREDO_CLOUD = re.compile(
    r"(?:gsk_[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{15,}|nvapi-[A-Za-z0-9_\-]{10,}|"
    r"sk-or-v1-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|(?<=Bearer\s)[A-Za-z0-9._\-]{12,})"
)


def _sanitizar_cloud(texto) -> str:
    return _PADRAO_SEGREDO_CLOUD.sub("[REDACTED]", str(texto or ""))


def gdrive_sync_ativo(prefs_path=None) -> bool:
    """Retorna True somente se 'gdrive_sync': true estiver habilitado em preferencias.json."""
    caminho = Path(prefs_path) if prefs_path else PREFS_PATH
    try:
        dados = json.loads(caminho.read_text("utf-8"))
        return bool(dados.get("gdrive_sync", False))
    except (OSError, ValueError, AttributeError):
        return False


def gdrive_sdk_disponivel() -> bool:
    """Verifica disponibilidade do SDK oficial Google Drive sem importá-lo na memória (0 MB RAM)."""
    return (
        importlib.util.find_spec("googleapiclient") is not None
        and importlib.util.find_spec("google_auth_oauthlib") is not None
    )


def gdrive_status(prefs_path=None, credentials_path=None, token_path=None) -> dict:
    cred = Path(credentials_path) if credentials_path else CREDENTIALS_PATH
    tok = Path(token_path) if token_path else TOKEN_PATH
    return {
        "ativo": gdrive_sync_ativo(prefs_path),
        "sdk_instalado": gdrive_sdk_disponivel(),
        "credentials_presente": cred.is_file(),
        "token_presente": tok.is_file(),
        "pasta": PASTA_DRIVE_NOME,
    }


def coletar_snapshot_memoria_local(notas_path=None) -> dict:
    """Monta snapshot sanitizado de fatos permanentes, resumos episódicos e notas rápidas para backup na nuvem."""
    from core.memory import listar_episodios_recentes, listar_fatos, listar_memorias

    arq_notas = Path(notas_path) if notas_path else (ROOT / "notas_jarvis.md")
    notas_txt = ""
    if arq_notas.is_file():
        try:
            notas_txt = _sanitizar_cloud(arq_notas.read_text("utf-8", errors="ignore").strip())[:25000]
        except OSError:
            notas_txt = ""

    episodios = [
        {"data": d, "resumo": _sanitizar_cloud(r), "criado_em": dt}
        for d, r, dt in listar_episodios_recentes(limite=30)
    ]
    try:
        from core.persona import exportar_mente_dict

        mente = exportar_mente_dict()
    except Exception:
        mente = {}
    return {
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "fatos_usuario": _sanitizar_cloud(listar_fatos(limite=50)),
        "memorias": _sanitizar_cloud(listar_memorias(limite=50)),
        "episodios": episodios,
        "notas": notas_txt,
        "mente_jarvis": mente,
    }




def _norm_chave_linha(texto) -> str:
    limpa = re.sub(r"^-\s*\[\d{2}/\d{2}/\d{4}(?:\s+\d{2}:\d{2})?\]\s*", "", str(texto or "").strip())
    return " ".join(limpa.lower().split())


def _unir_linhas_deduplicadas(bloco_a: str, bloco_b: str, limite=80) -> str:
    ignorar = {"nenhum fato permanente cadastrado ainda.", "nenhuma memória salva ainda."}
    saida = []
    vistos = set()
    for bloco in (bloco_a or "", bloco_b or ""):
        for linha in str(bloco).splitlines():
            limpa = _sanitizar_cloud(linha.strip())
            if not limpa:
                continue
            chave = _norm_chave_linha(limpa)
            if chave in ignorar or chave in vistos:
                continue
            vistos.add(chave)
            saida.append(limpa)
            if len(saida) >= int(limite):
                return "\n".join(saida)
    return "\n".join(saida)


def mesclar_snapshots_memoria(local_snap: dict, remoto_snap: dict | None = None) -> dict:
    """Une snapshot local e remoto deduplicando fatos, memórias, episódios e notas sem perder histórico offline."""
    remoto = remoto_snap if isinstance(remoto_snap, dict) else {}
    local = local_snap if isinstance(local_snap, dict) else {}

    fatos = _unir_linhas_deduplicadas(local.get("fatos_usuario", ""), remoto.get("fatos_usuario", ""), limite=100)
    memorias = _unir_linhas_deduplicadas(local.get("memorias", ""), remoto.get("memorias", ""), limite=100)
    notas = _unir_linhas_deduplicadas(local.get("notas", ""), remoto.get("notas", ""), limite=200)

    episodios = []
    vistos_ep = set()
    for lista in (local.get("episodios") or [], remoto.get("episodios") or []):
        for ep in lista:
            if not isinstance(ep, dict):
                continue
            data = str(ep.get("data") or "").strip()
            resumo = _sanitizar_cloud(str(ep.get("resumo") or "").strip())
            if not resumo:
                continue
            chave = (data, _norm_chave_linha(resumo))
            if chave in vistos_ep:
                continue
            vistos_ep.add(chave)
            episodios.append({"data": data, "resumo": resumo, "criado_em": str(ep.get("criado_em") or "")})

    mente_local = local.get("mente_jarvis") if isinstance(local.get("mente_jarvis"), dict) else {}
    mente_rem = remoto.get("mente_jarvis") if isinstance(remoto.get("mente_jarvis"), dict) else {}
    mente_unida = {}
    for sec in set(mente_local.keys()) | set(mente_rem.keys()):
        mente_unida[sec] = _unir_linhas_deduplicadas(mente_local.get(sec, ""), mente_rem.get(sec, ""), limite=120)

    return {
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "fatos_usuario": fatos,
        "memorias": memorias,
        "episodios": episodios[:80],
        "notas": notas,
        "mente_jarvis": mente_unida,
    }


class GoogleDriveMemorySync:
    """Cliente sob demanda para sincronizar resumos, fatos e notas na pasta JARVIS_Memory do Google Drive."""

    def __init__(self, prefs_path=None, credentials_path=None, token_path=None):
        self.prefs_path = Path(prefs_path) if prefs_path else PREFS_PATH
        self.credentials_path = Path(credentials_path) if credentials_path else CREDENTIALS_PATH
        self.token_path = Path(token_path) if token_path else TOKEN_PATH
        self._service = None

    def _autenticar(self):
        if not gdrive_sdk_disponivel():
            raise RuntimeError(
                "SDK Google Drive não instalado. Instale sob demanda com: "
                r"uv pip install --python .venv\Scripts\python.exe google-api-python-client google-auth-oauthlib"
            )
        if not self.credentials_path.is_file() and not self.token_path.is_file():
            raise FileNotFoundError(
                f"Arquivo {self.credentials_path.name} ausente na raiz do projeto. "
                "Baixe suas credenciais OAuth Desktop no Google Cloud Console."
            )

        # Imports estritamente lazy (0 MB quando desativado)
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        creds = None
        if self.token_path.is_file():
            creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(str(self.credentials_path), SCOPES)
                creds = flow.run_local_server(port=0)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")

        self._service = build("drive", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def _obter_ou_criar_pasta(self, service) -> str:
        q = f"name='{PASTA_DRIVE_NOME}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
        resp = service.files().list(q=q, spaces="drive", fields="files(id, name)", pageSize=5).execute()
        arquivos = resp.get("files") or []
        if arquivos:
            return arquivos[0]["id"]
        criada = service.files().create(
            body={"name": PASTA_DRIVE_NOME, "mimeType": "application/vnd.google-apps.folder"},
            fields="id",
        ).execute()
        return criada["id"]

    def _upsert_arquivo_texto(self, service, pasta_id: str, nome: str, conteudo: str, mime="application/json") -> str:
        from googleapiclient.http import MediaIoBaseUpload

        q = f"name='{nome}' and '{pasta_id}' in parents and trashed=false"
        resp = service.files().list(q=q, spaces="drive", fields="files(id)", pageSize=5).execute()
        existentes = resp.get("files") or []
        media = MediaIoBaseUpload(io.BytesIO(conteudo.encode("utf-8")), mimetype=mime, resumable=False)
        if existentes:
            fid = existentes[0]["id"]
            service.files().update(fileId=fid, media_body=media).execute()
            return fid
        criado = service.files().create(
            body={"name": nome, "parents": [pasta_id]},
            media_body=media,
            fields="id",
        ).execute()
        return criado["id"]

    def _ler_snapshot_remoto(self, service, pasta_id: str) -> dict | None:
        q = f"name='jarvis_memory_snapshot.json' and '{pasta_id}' in parents and trashed=false"
        resp = service.files().list(q=q, spaces="drive", fields="files(id)", pageSize=5).execute()
        arquivos = resp.get("files") or []
        if not arquivos:
            return None
        bruto = service.files().get_media(fileId=arquivos[0]["id"]).execute()
        dados = json.loads(bruto.decode("utf-8", errors="ignore"))
        return dados if isinstance(dados, dict) else None

    def reconciliar_memoria_nuvem(self, forcar=False) -> dict:
        """Lê snapshot remoto, aplica merge deduplicado com o SQLite local, envia ao Drive e zera pendente_envio."""
        from core.memory import marcar_sync_concluido

        if not forcar and not gdrive_sync_ativo(self.prefs_path):
            return {"ok": False, "mensagem": "Sincronização com Google Drive está desativada em preferencias.json (gdrive_sync: false)."}
        try:
            service = self._service or self._autenticar()
            pasta_id = self._obter_ou_criar_pasta(service)
            remoto = self._ler_snapshot_remoto(service, pasta_id)
            local = coletar_snapshot_memoria_local()
            mesclado = mesclar_snapshots_memoria(local, remoto)
            self._upsert_arquivo_texto(
                service, pasta_id, "jarvis_memory_snapshot.json", json.dumps(mesclado, ensure_ascii=False, indent=2)
            )
            if mesclado.get("notas"):
                self._upsert_arquivo_texto(service, pasta_id, "notas_jarvis.md", mesclado["notas"], mime="text/markdown")
            if isinstance(mesclado.get("mente_jarvis"), dict) and mesclado["mente_jarvis"]:
                try:
                    from core.persona import mesclar_mente_dict

                    mesclar_mente_dict(mesclado["mente_jarvis"])
                except Exception:
                    pass
                self._upsert_arquivo_texto(
                    service,
                    pasta_id,
                    "mente_jarvis.json",
                    json.dumps(mesclado["mente_jarvis"], ensure_ascii=False, indent=2),
                )
            marcar_sync_concluido()
            return {
                "ok": True,
                "pasta": PASTA_DRIVE_NOME,
                "episodios_total": len(mesclado.get("episodios") or []),
                "mensagem": f"Memória reconciliada e enviada para '{PASTA_DRIVE_NOME}' sem duplicatas.",
            }
        except Exception as exc:
            return {"ok": False, "mensagem": f"Falha na reconciliação com Google Drive: {exc}"}

    def sincronizar_para_nuvem(self, forcar=False) -> dict:
        if not forcar and not gdrive_sync_ativo(self.prefs_path):
            return {"ok": False, "mensagem": "Sincronização com Google Drive está desativada em preferencias.json (gdrive_sync: false)."}
        try:
            service = self._service or self._autenticar()
            pasta_id = self._obter_ou_criar_pasta(service)
            snap = coletar_snapshot_memoria_local()
            self._upsert_arquivo_texto(
                service, pasta_id, "jarvis_memory_snapshot.json", json.dumps(snap, ensure_ascii=False, indent=2)
            )
            if snap.get("notas"):
                self._upsert_arquivo_texto(service, pasta_id, "notas_jarvis.md", snap["notas"], mime="text/markdown")
            return {
                "ok": True,
                "pasta": PASTA_DRIVE_NOME,
                "mensagem": f"Memória e notas sincronizadas com sucesso na pasta '{PASTA_DRIVE_NOME}' do Google Drive.",
            }
        except Exception as exc:
            return {"ok": False, "mensagem": f"Não foi possível sincronizar com o Google Drive: {exc}"}

    def consultar_nuvem(self, termo="") -> dict:
        try:
            service = self._service or self._autenticar()
            pasta_id = self._obter_ou_criar_pasta(service)
            q = f"name='jarvis_memory_snapshot.json' and '{pasta_id}' in parents and trashed=false"
            resp = service.files().list(q=q, spaces="drive", fields="files(id, name, modifiedTime)", pageSize=5).execute()
            arquivos = resp.get("files") or []
            if not arquivos:
                return {"ok": False, "mensagem": f"Nenhum backup encontrado na pasta '{PASTA_DRIVE_NOME}' do Google Drive."}
            bruto = service.files().get_media(fileId=arquivos[0]["id"]).execute()
            dados = json.loads(bruto.decode("utf-8", errors="ignore"))
            q_low = str(termo or "").strip().lower()
            if not q_low:
                return {
                    "ok": True,
                    "dados": dados,
                    "mensagem": f"Backup na nuvem atualizado em {dados.get('atualizado_em', '?')}. Fatos e {len(dados.get('episodios') or [])} episódios disponíveis.",
                }
            linhas = []
            for bloco in (dados.get("fatos_usuario", ""), dados.get("memorias", ""), dados.get("notas", "")):
                for l in str(bloco).splitlines():
                    if q_low in l.lower():
                        linhas.append(l.strip())
            for ep in dados.get("episodios") or []:
                if q_low in str(ep.get("resumo", "")).lower():
                    linhas.append(f"[{ep.get('data')}] {ep.get('resumo')}")
            if not linhas:
                return {"ok": True, "mensagem": f"Nenhum registro contendo '{termo}' encontrado no Google Drive."}
            return {"ok": True, "mensagem": "Encontrado no Google Drive:\n" + "\n".join(linhas[:8])}
        except Exception as exc:
            return {"ok": False, "mensagem": f"Erro ao consultar Google Drive: {exc}"}


def sincronizar_memoria_nuvem(acao="status", termo="", forcar=True) -> dict:
    """Atalho sob demanda para status, upload ou consulta na pasta JARVIS_Memory do Google Drive."""
    acao_g = str(acao or "status").strip().lower()
    if acao_g == "status":
        st = gdrive_status()
        msg = (
            f"Google Drive sync: {'ativo' if st['ativo'] else 'desativado'}. "
            f"SDK: {'instalado' if st['sdk_instalado'] else 'ausente'}. "
            f"Credenciais: {'ok' if st['credentials_presente'] else 'pendentes'}."
        )
        return {"ok": True, "mensagem": msg, "dados": st}
    cli = GoogleDriveMemorySync()
    if acao_g == "consultar":
        return cli.consultar_nuvem(termo=termo)
    return cli.reconciliar_memoria_nuvem(forcar=forcar)


def reconciliar_memoria_nuvem(forcar=False) -> dict:
    """Atalho direto para reconciliação com merge deduplicado na pasta JARVIS_Memory."""
    return GoogleDriveMemorySync().reconciliar_memoria_nuvem(forcar=forcar)
