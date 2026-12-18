"""Segurança unificada: sanitização única e bloqueio de arquivos secretos nas ferramentas."""
import os

import pytest

from core import segredos
from core.segredos import caminho_protegido, comando_toca_arquivo_protegido, sanitizar_segredos


@pytest.mark.parametrize(
    "chave",
    ["gsk_abcdefghij1234", "AIzaSyA1234567890abcdef", "nvapi-abcdefghij12", "sk-or-v1-abcdefghij12",
     "sk-abcdefghijklmnop1234", "ghp_abcdefghij1234", "github_pat_abcdefghij12", "xai-abcdefghijkl"],
)
def test_sanitizar_formatos(chave):
    assert chave not in sanitizar_segredos(f"x {chave} y")
    assert "[REDACTED]" in sanitizar_segredos(chave)


def test_copias_antigas_usam_modulo_unico():
    import core.cloud_memory, core.hooks, core.logger, core.persona
    import main
    assert main.sanitizar_segredos is sanitizar_segredos
    for mod, nome in ((core.hooks, "_PADRAO_SEGREDO_HOOK"), (core.logger, "_PADRAO_SEGREDO"),
                      (core.persona, "_PADRAO_SEGREDO_MENTE"), (core.cloud_memory, "_PADRAO_SEGREDO_CLOUD")):
        assert getattr(mod, nome) is segredos.PADRAO_SEGREDO


@pytest.mark.parametrize(
    "caminho",
    [".env", "C:\\x\\.env", "a/b/.ENV", ".env.local", "jarvis_memory.db", "J:\\IA\\meu-jarvis\\preferencias.json",
     "vozes/owner_voice.json", "owner_face.jpg", "vozes/biometric_vault.json", "biometric_vault/x.bin",
     "pasta/../.env", ".env.", ".env ", ".env::$DATA"],
)
def test_caminhos_protegidos(caminho):
    assert caminho_protegido(caminho)


@pytest.mark.parametrize("caminho", ["", ".env.example", "preferencias.example.json", "notas.md", "environment.txt", "x/.envrc_nao"])
def test_caminhos_livres(caminho):
    assert not caminho_protegido(caminho)


def test_symlink_resolvido(tmp_path):
    alvo = tmp_path / ".env"
    alvo.write_text("K=1")
    link = tmp_path / "inocente.txt"
    try:
        os.symlink(alvo, link)
    except (OSError, NotImplementedError):
        pytest.skip("sem permissão para symlink")
    assert caminho_protegido(str(link))


@pytest.mark.parametrize(
    "cmd",
    ["Get-Content .env", "type C:\\x\\jarvis_memory.db", "cat preferencias.json", "gc .\\vozes\\owner_voice.json",
     "Copy-Item owner_face.jpg x.jpg", "dir vozes\\biometric_vault.json", "Get-Content ..\\.env",
     "gc .e*", "gc *.env", "gc jarvis_mem*", "gc pref*.json", "gc ('.e'+'nv')", "gc \".e\" + \"nv\"",
     "gc .e`nv", "powershell -ec ZwBj", "pwsh -e ZwBjACAA", "powershell -EncodedComm ZwBj", "cmd /c type .env",
     "gc (('.e','nv') -join '')", "gc ('{0}nv' -f '.e')", "gc ('.xnv' -replace 'x','e')", "gc ([char]46+'env')", "gc %USERPROFILE%\\x", "powershell -enc ZwBjACAALgBlAG4AdgA=", "iex 'gc .env'", "gc 'owner_voice.json'"],
)
def test_powershell_toca_secreto(cmd):
    assert comando_toca_arquivo_protegido(cmd)


@pytest.mark.parametrize("cmd", ["Get-Process", "Get-ChildItem *.txt", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 3", "Get-Date -Format yyyy", "Get-Content .env.example", "$env:PATH", "git status", "echo environment"])
def test_powershell_livre(cmd):
    assert not comando_toca_arquivo_protegido(cmd)


def test_executar_powershell_bloqueia_sem_rodar(monkeypatch):
    from core.tools import web_system

    def nao_deve_rodar(*a, **k):
        raise AssertionError("subprocess não pode rodar")

    monkeypatch.setattr(web_system.subprocess, "run", nao_deve_rodar)
    r = web_system.executar_powershell("Get-Content .env")
    assert r["ok"] is False and r["dados"].get("bloqueado")


@pytest.mark.parametrize("operacao", ["ler_arquivo", "editar_arquivo", "criar_arquivo", "apagar"])
def test_gerenciar_arquivos_bloqueia(tmp_path, operacao):
    from core.tools.web_system import gerenciar_sistema_arquivos_estruturado as g

    segredo = tmp_path / ".env"
    segredo.write_text("CHAVE=1")
    r = g(operacao, str(tmp_path), ".env", "novo", "SIM")
    assert r["ok"] is False
    assert segredo.read_text() == "CHAVE=1"


def test_ler_arquivo_bloqueia(tmp_path):
    from core.tools.documents import ler_arquivo_markitdown

    (tmp_path / "preferencias.json").write_text('{"k": 1}')
    assert ler_arquivo_markitdown(str(tmp_path / "preferencias.json")).startswith("Bloqueado:")


@pytest.mark.parametrize("usar_rg", [True, False])
def test_buscar_texto_arquivos_ignora_segredos(tmp_path, monkeypatch, usar_rg):
    from core.tools import web_system

    (tmp_path / ".env").write_text("CHAVE=palavra_secreta_xyz")
    (tmp_path / "preferencias.json").write_text("palavra_secreta_xyz")
    (tmp_path / "ok.txt").write_text("palavra_secreta_xyz publica")
    if not usar_rg:
        monkeypatch.setattr(web_system.shutil, "which", lambda *_a, **_k: None)
    r = web_system.buscar_texto_arquivos("palavra_secreta_xyz", str(tmp_path))
    assert "ok.txt" in r and ".env" not in r and "preferencias.json" not in r


def test_buscar_texto_arquivos_recusa_alvo_protegido_ou_arquivo(tmp_path):
    from core.tools import web_system

    (tmp_path / ".env").write_text("palavra_xyz")
    (tmp_path / "ok.txt").write_text("palavra_xyz")
    assert web_system.buscar_texto_arquivos("palavra_xyz", str(tmp_path / ".env")).startswith("Bloqueado")
    assert "pasta" in web_system.buscar_texto_arquivos("palavra_xyz", str(tmp_path / "ok.txt"))
    # termo com cara de opção/regex não quebra a busca (-F, -e)
    assert "Nenhuma" in web_system.buscar_texto_arquivos("-palavra|(", str(tmp_path))


@pytest.mark.parametrize(
    "cmd",
    [
        "Get-Process | Format-List *",
        "Get-ChildItem | Where-Object Name -match \"^a\"",
        "[System.Environment]::OSVersion",
        "\"{0:N2}\" -f 3.14",
        "(Get-Date) -replace '2026','26'",
        "(Get-Content notas.txt) -replace 'a','b'",
        "Get-Service | Where-Object Status -eq Running | Sort-Object Name -Descending",
    ],
)
def test_powershell_comum_nao_e_tratado_como_ofuscacao(cmd):
    """Revisão 3: operadores/curingas comuns não podem virar 'arquivo protegido'."""
    assert not comando_toca_arquivo_protegido(cmd)


@pytest.mark.parametrize("cmd", ["gc *", "Get-Content *", "gc ('.e' + 'nv')", "gc ('.e^nv')", "cat (\"{0}nv\" -f '.e')"])
def test_curinga_amplo_ou_nome_montado_em_leitura_continua_bloqueado(cmd):
    assert comando_toca_arquivo_protegido(cmd)


@pytest.mark.parametrize(
    "cmd",
    [
        "[IO.File]::ReadAllText((\"{0}nv\" -f 'x'))",
        "[System.IO.File]::ReadAllText(('a' -join 'b'))",
        "gc -Path:('x' -replace 'x','y')",
        "Get-Content -LiteralPath:$p -f",
    ],
)
def test_operador_com_leitura_dotnet_ou_caminho_calculado_bloqueia(cmd):
    assert comando_toca_arquivo_protegido(cmd)


@pytest.mark.parametrize("cmd", ["Get-ChildItem .e*", "Get-Process j*", "ls pref*.json"])
def test_curinga_com_letras_que_casa_segredo_e_sempre_bloqueado(cmd):
    assert comando_toca_arquivo_protegido(cmd)


def test_regex_de_caminho_calculado_nao_tem_backtracking_catastrofico():
    import time

    for ruim in ("gc " + "-a x " * 400 + "z", "gc " + "-a " * 800 + "z", "gc " + "-a:b " * 600 + "z"):
        ini = time.perf_counter()
        comando_toca_arquivo_protegido(ruim)
        assert time.perf_counter() - ini < 1.0


@pytest.mark.parametrize("cmd", ["gc -Raw -- ($p) -replace a,b", "gc -- $p -f", "Get-Content -Raw -Path:($p) -replace 'a','b'", "cat -Encoding utf8 -- ('x' -join 'y')"])
def test_leitura_com_caminho_calculado_em_qualquer_sintaxe_de_parametro(cmd):
    assert comando_toca_arquivo_protegido(cmd)
