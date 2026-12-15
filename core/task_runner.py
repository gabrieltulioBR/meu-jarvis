"""Executor Multitarefa em Background do J.A.R.V.I.S. (até 3 tarefas paralelas sem travar o chat/voz, 0 MB ocioso)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import threading
import uuid


class BackgroundTaskRunner:
    """Gerencia tarefas simultâneas em segundo plano com acompanhamento ao vivo."""

    def __init__(self, max_workers: int = 3):
        self._max_workers = max(1, min(4, int(max_workers)))
        self._pool = None
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}

    def _garantir_pool(self):
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=self._max_workers, thread_name_prefix="jarvis-bg")
        return self._pool

    def enviar(self, titulo: str, fn, on_update=None) -> dict:
        job_id = uuid.uuid4().hex[:8]
        agora = datetime.now().strftime("%H:%M:%S")
        reg = {
            "id": job_id,
            "titulo": str(titulo or "Tarefa em segundo plano")[:90],
            "status": "rodando",
            "resultado": "",
            "iniciado_em": agora,
            "finalizado_em": "",
        }
        with self._lock:
            self._jobs[job_id] = reg
            if len(self._jobs) > 20:
                antigos = [k for k, v in self._jobs.items() if v["status"] != "rodando"]
                for k in antigos[: len(self._jobs) - 20]:
                    self._jobs.pop(k, None)

        def _exec():
            try:
                res = fn()
                txt = str(res or "Concluído.").strip()
                with self._lock:
                    reg["status"] = "concluido"
                    reg["resultado"] = txt[:1600]
                    reg["finalizado_em"] = datetime.now().strftime("%H:%M:%S")
            except Exception as exc:
                with self._lock:
                    reg["status"] = "erro"
                    reg["resultado"] = f"Erro: {type(exc).__name__}: {exc}"[:400]
                    reg["finalizado_em"] = datetime.now().strftime("%H:%M:%S")
            if on_update:
                try:
                    on_update(dict(reg))
                except Exception:
                    pass

        self._garantir_pool().submit(_exec)
        return dict(reg)

    def obter(self, job_id: str) -> dict | None:
        with self._lock:
            v = self._jobs.get(str(job_id or ""))
            return dict(v) if v is not None else None

    def listar(self) -> list[dict]:
        with self._lock:
            return [dict(v) for v in reversed(list(self._jobs.values()))]

    def ativos_qtd(self) -> int:
        with self._lock:
            return sum(1 for v in self._jobs.values() if v["status"] == "rodando")

    def encerrar(self):
        if self._pool is not None:
            try:
                self._pool.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            self._pool = None


task_runner = BackgroundTaskRunner()
