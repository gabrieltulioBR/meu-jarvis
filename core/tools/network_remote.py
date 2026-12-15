"""Ferramentas de Rede Wi-Fi, LAN, Wake-on-LAN e SSH seguro (inspirado no WebSSH — 0 dependências extras)."""
from concurrent.futures import ThreadPoolExecutor
import os
import re
import shutil
import socket
import subprocess

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _obter_wifi_info() -> dict:
    info = {"ssid": "", "sinal": "", "banda": "", "ip_local": "", "gateway": ""}
    try:
        r = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=5,
            shell=False,
            creationflags=FLAGS,
        )
        txt = r.stdout or ""
        m_ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", txt, re.M)
        m_sig = re.search(r"^\s*(?:Sinal|Signal)\s*:\s*(.+)$", txt, re.M)
        m_rad = re.search(r"^\s*(?:Tipo de r[aá]dio|Radio type)\s*:\s*(.+)$", txt, re.M)
        if m_ssid:
            info["ssid"] = m_ssid.group(1).strip()
        if m_sig:
            info["sinal"] = m_sig.group(1).strip()
        if m_rad:
            info["banda"] = m_rad.group(1).strip()
    except Exception:
        pass

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        info["ip_local"] = s.getsockname()[0]
        s.close()
    except Exception:
        pass

    try:
        r_ip = subprocess.run(
            ["ipconfig"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=5,
            shell=False,
            creationflags=FLAGS,
        )
        m_gw = re.search(r"(?:Gateway Padr[aã]o|Default Gateway)[^:\n]*:\s*(\d+\.\d+\.\d+\.\d+)", r_ip.stdout or "")
        if m_gw:
            info["gateway"] = m_gw.group(1).strip()
    except Exception:
        pass
    return info


def _resolver_nome(ip: str) -> str:
    try:
        socket.setdefaulttimeout(0.45)
        nome, _, _ = socket.gethostbyaddr(ip)
        return nome.split(".")[0]
    except Exception:
        return ""


def escanear_rede_wifi(resolver_nomes: bool = True) -> dict:
    """Inspeciona sua rede Wi-Fi, roteador/gateway e lista dispositivos/IPs ativos na LAN local."""
    wifi = _obter_wifi_info()
    dispositivos = []
    try:
        r = subprocess.run(
            ["arp", "-a"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=6,
            shell=False,
            creationflags=FLAGS,
        )
        vistos = set()
        for ln in (r.stdout or "").splitlines():
            m = re.match(r"^\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F\-]{17})\s+(\S+)", ln)
            if not m:
                continue
            ip, mac, tipo = m.group(1), m.group(2).lower(), m.group(3).lower()
            # Filtra multicast/broadcast (224.x..255.x e ff-ff-ff-ff-ff-ff)
            primeiro = int(ip.split(".")[0])
            if primeiro >= 224 or ip.endswith(".255") or mac == "ff-ff-ff-ff-ff-ff" or ip in vistos:
                continue
            vistos.add(ip)
            dispositivos.append({"ip": ip, "mac": mac, "tipo": tipo, "host": ""})
    except Exception:
        pass

    if resolver_nomes and dispositivos:
        alvos = dispositivos[:14]
        try:
            with ThreadPoolExecutor(max_workers=6) as ex:
                nomes = list(ex.map(lambda d: _resolver_nome(d["ip"]), alvos))
            for d, n in zip(alvos, nomes):
                d["host"] = n
        except Exception:
            pass

    linhas = []
    if wifi["ssid"]:
        linhas.append(f"Wi-Fi: {wifi['ssid']} (sinal {wifi['sinal'] or 'n/d'})")
    linhas.append(f"IP local: {wifi['ip_local'] or 'n/d'} | Roteador (Gateway): {wifi['gateway'] or 'n/d'}")
    linhas.append(f"Dispositivos visíveis na LAN ({len(dispositivos)}):")
    for d in dispositivos[:18]:
        rot = f" ({d['host']})" if d["host"] else (" (Roteador)" if d["ip"] == wifi["gateway"] else "")
        linhas.append(f"- {d['ip']}{rot} | MAC {d['mac']}")

    return {
        "ok": True,
        "wifi": wifi,
        "dispositivos": dispositivos[:25],
        "mensagem": "\n".join(linhas),
    }


def acordar_pc_wol(mac: str, broadcast: str = "255.255.255.255", porta: int = 9) -> str:
    """Envia pacote mágico Wake-on-LAN (UDP) para ligar um PC/servidor na rede local."""
    limpo = re.sub(r"[^0-9a-fA-F]", "", str(mac or ""))
    if len(limpo) != 12:
        return "MAC inválido. Informe 12 dígitos hexadecimais (ex.: AA:BB:CC:DD:EE:FF)."
    try:
        pacote = b"\xff" * 6 + bytes.fromhex(limpo) * 16
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.sendto(pacote, (str(broadcast or "255.255.255.255"), int(porta or 9)))
        mac_fmt = ":".join(limpo[i : i + 2] for i in range(0, 12, 2)).upper()
        return f"Pacote Wake-on-LAN enviado para {mac_fmt} ({broadcast}:{porta})."
    except Exception as exc:
        return f"Erro ao enviar Wake-on-LAN: {type(exc).__name__}."


def executar_ssh_remoto(host: str, usuario: str, comando: str, porta: int = 22) -> str:
    """Executa comando remoto via OpenSSH nativo do Windows (estilo WebSSH, shell=False, BatchMode seguro)."""
    h = str(host or "").strip()
    u = str(usuario or "").strip()
    cmd_rem = str(comando or "").strip()
    if not h or not u or not cmd_rem:
        return "Informe host, usuario e comando para executar via SSH."
    if not re.match(r"^[A-Za-z0-9._\-:]+$", h) or not re.match(r"^[A-Za-z0-9._\-]+$", u):
        return "Host ou usuário SSH contém caracteres inválidos."
    ssh_bin = shutil.which("ssh")
    if not ssh_bin:
        return "Cliente OpenSSH (ssh.exe) não encontrado no Windows."
    try:
        res = subprocess.run(
            [
                ssh_bin,
                "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=7",
                "-o", "StrictHostKeyChecking=accept-new",
                "-p", str(int(porta or 22)),
                f"{u}@{h}",
                cmd_rem,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=20,
            shell=False,
            creationflags=FLAGS,
        )
        out = (res.stdout or "").strip() or (res.stderr or "").strip()
        if res.returncode != 0:
            return f"SSH retornou erro ({res.returncode}): {out[:1000]}"
        return out[:3000] or "Comando SSH executado sem saída."
    except subprocess.TimeoutExpired:
        return f"Tempo limite excedido na conexão SSH com {u}@{h}."
    except Exception as exc:
        return f"Erro ao executar SSH: {type(exc).__name__}."
