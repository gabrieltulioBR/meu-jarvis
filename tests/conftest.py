"""Isolamento obrigatório dos testes: nenhum teste toca os dados reais do usuário.

Redireciona para uma pasta temporária, em TODO teste (autouse):
  - jarvis_memory.db (core.memory + core.memoria_grafo, que tem DB_PATH próprio);
  - preferencias.json (main.PREFS_PATH e as cópias em cloud_memory/mcp_client/
    remote_bridge/vision_auth/voice_auth);
  - perfis biométricos (owner_voice.json, owner_face.jpg, biometric_vault.json);
  - mente_jarvis/ e notas_jarvis.md.

No fim da sessão confere se o banco real e as preferências reais mudaram e avisa
(o Jarvis rodando ao mesmo tempo também pode mexer neles, por isso é aviso, não falha).
"""
from __future__ import annotations

import json
import shutil
import warnings
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
_ARQUIVOS_REAIS = (
    RAIZ / "jarvis_memory.db",
    RAIZ / "jarvis_memory.db-wal",
    RAIZ / "preferencias.json",
)


def _assinatura(caminho: Path):
    try:
        st = caminho.stat()
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return None


@pytest.fixture(scope="session", autouse=True)
def _vigia_dados_reais():
    antes = {p: _assinatura(p) for p in _ARQUIVOS_REAIS}
    yield
    mudaram = [p.name for p in _ARQUIVOS_REAIS if _assinatura(p) != antes[p]]
    if mudaram:
        warnings.warn(
            f"Arquivos reais mudaram durante os testes: {mudaram}. "
            "Se o Jarvis não estava aberto, algum teste escapou do isolamento.",
            stacklevel=1,
        )


@pytest.fixture(autouse=True)
def _dados_isolados(tmp_path, monkeypatch):
    pasta = tmp_path / "dados_jarvis"
    pasta.mkdir()
    db = str(pasta / "jarvis_memory.db")
    prefs = pasta / "preferencias.json"
    exemplo = RAIZ / "preferencias.example.json"
    if exemplo.is_file():
        shutil.copyfile(exemplo, prefs)
    else:
        prefs.write_text(json.dumps({}), encoding="utf-8")

    import core.memoria_grafo as grafo
    import core.memory as mem

    monkeypatch.setattr(mem, "DB_PATH", db)
    monkeypatch.setattr(grafo, "DB_PATH", db)

    alvos = {
        "main": {"PREFS_PATH": prefs},
        "core.cloud_memory": {"PREFS_PATH": prefs},
        "core.mcp_client": {"PREFS_PATH": prefs},
        "core.remote_bridge": {"PREFS_PATH": prefs},
        "core.vision_auth": {"PREFS_PATH": prefs, "REF_FACE_PATH": pasta / "owner_face.jpg"},
        "core.voice_auth": {"PREFS_PATH": prefs, "VOICEPRINT_PATH": pasta / "owner_voice.json"},
        "core.biometric_vault": {"VAULT_PATH": pasta / "biometric_vault.json"},
        "core.persona": {"MENTE_DIR": pasta / "mente_jarvis"},
        "core.tools.documents": {"NOTAS_PATH": pasta / "notas_jarvis.md"},
    }
    import importlib

    for nome_mod, attrs in alvos.items():
        try:
            mod = importlib.import_module(nome_mod)
        except Exception:
            continue
        for attr, valor in attrs.items():
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, valor)
    yield pasta
