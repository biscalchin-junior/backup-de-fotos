"""Vários núcleos sem travar o computador (F-04, `docs/escopo-passos.md`).

Não sabe nada de fotos: o passo 1 e a busca de repetidos (F-12) usam.

- **Níveis:** Normal (metade dos núcleos), Forte (três quartos), Extra forte (o máximo útil). Nunca
  todos: sobra 1. A memória livre também limita. O nível pode ser trocado no meio (`Potencia.nivel`)
  e vale a partir do próximo arquivo.
- **Máximo útil:** medido com trabalho de verdade no começo da primeira rodada (`Medicao`: roda com
  1, 2, 4... processos e vê onde a velocidade para de subir) e guardado para aquele computador.
- **Prioridade baixa:** o computador continua respondendo enquanto o programa trabalha.
- **Equipe:** os processos. Só o processo principal decide o que fazer e grava o resultado; cada
  processo executa uma tarefa por vez e usa `checar()` (pausar e parar) e `leu()` (andamento).
"""

from __future__ import annotations

import json
import multiprocessing
import os
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
from pathlib import Path

from backup_fotos.controle import Cancelado, Controle

NORMAL = "normal"
FORTE = "forte"
EXTRA = "extra"
NIVEIS = (NORMAL, FORTE, EXTRA)
NOMES = {NORMAL: "Normal", FORTE: "Forte", EXTRA: "Extra forte"}

MEMORIA_POR_PROCESSO = 384 * 1024**2  # uma foto grande inteira na memória e decodificada
RESERVA_DE_MEMORIA = 1024**3  # fica livre para o Windows e os outros programas
TETO_DO_WINDOWS = 61  # o ProcessPoolExecutor não passa disso no Windows
TICK = 0.1  # segundos entre uma olhada e outra nos processos


# ---------- a máquina ----------


def nucleos_da_maquina() -> int:
    return os.cpu_count() or 1


def memoria_livre() -> int | None:
    """Bytes de memória física livre (None quando não dá para saber)."""
    estado = _estado_da_memoria()
    return estado[0] if estado else None


def memoria_total() -> int | None:
    """Bytes de memória física do computador (None quando não dá para saber)."""
    estado = _estado_da_memoria()
    return estado[1] if estado else None


def _estado_da_memoria() -> tuple[int, int] | None:
    """(livre, total) em bytes."""
    if sys.platform != "win32":
        return None
    import ctypes

    class Estado(ctypes.Structure):
        _fields_ = [
            ("tamanho", ctypes.c_ulong),
            ("carga", ctypes.c_ulong),
            ("total", ctypes.c_ulonglong),
            ("livre", ctypes.c_ulonglong),
            ("resto", ctypes.c_ulonglong * 5),
        ]

    estado = Estado()
    estado.tamanho = ctypes.sizeof(estado)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(estado)):
        return None
    return estado.livre, estado.total


def memoria_do_programa() -> int | None:
    """Bytes de memória que este processo e os processos dele ocupam agora (aproximado: o que
    é dividido entre eles conta mais de uma vez)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Contadores(ctypes.Structure):
        _fields_ = [
            ("tamanho", wintypes.DWORD),
            ("faltas", wintypes.DWORD),
            ("pico", ctypes.c_size_t),
            ("em_uso", ctypes.c_size_t),
            ("resto", ctypes.c_size_t * 6),
        ]

    kernel32 = _kernel32()
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(Contadores),
        wintypes.DWORD,
    ]
    total = 0
    for pid in [os.getpid(), *(p.pid for p in multiprocessing.active_children())]:
        processo = kernel32.OpenProcess(0x1000, False, pid)  # só consultar
        if not processo:
            continue
        contadores = Contadores()
        contadores.tamanho = ctypes.sizeof(contadores)
        if kernel32.K32GetProcessMemoryInfo(processo, ctypes.byref(contadores), contadores.tamanho):
            total += contadores.em_uso
        kernel32.CloseHandle(processo)
    return total or None


# ---------- prioridade ----------

_ABAIXO_DO_NORMAL = 0x4000  # BELOW_NORMAL_PRIORITY_CLASS


def _kernel32():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.GetPriorityClass.argtypes = [wintypes.HANDLE]
    kernel32.GetPriorityClass.restype = wintypes.DWORD
    kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    return kernel32


def prioridade_atual() -> int | None:
    """Classe de prioridade deste processo no Windows (None fora dele)."""
    if sys.platform != "win32":
        return None
    kernel32 = _kernel32()
    return kernel32.GetPriorityClass(kernel32.GetCurrentProcess()) or None


def _mudar_prioridade(classe: int) -> None:
    kernel32 = _kernel32()
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), classe)


def baixar_prioridade() -> None:
    """Deixa este processo atrás dos outros programas."""
    if sys.platform == "win32":
        _mudar_prioridade(_ABAIXO_DO_NORMAL)
    elif hasattr(os, "nice"):
        os.nice(5)


@contextmanager
def prioridade_baixa() -> Iterator[None]:
    """Prioridade baixa só durante o trabalho; no fim volta a de antes (Windows)."""
    anterior = prioridade_atual()
    if anterior is None:  # fora do Windows não dá para voltar: só os processos baixam
        yield
        return
    _mudar_prioridade(_ABAIXO_DO_NORMAL)
    try:
        yield
    finally:
        _mudar_prioridade(anterior)


# ---------- a medida guardada ----------


def arquivo_da_medida() -> Path:
    """Onde fica o resultado do teste de velocidade deste computador."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "backup-fotos" / "velocidade.json"


def ler_medida(arquivo: Path | None = None) -> int | None:
    """Máximo útil medido neste computador (None: ainda não medido, ou o processador mudou)."""
    try:
        dados = json.loads((arquivo or arquivo_da_medida()).read_text(encoding="utf-8"))
        if dados["nucleos"] != nucleos_da_maquina():
            return None
        util = int(dados["util"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return util if util >= 1 else None


def guardar_medida(util: int, velocidades: dict[int, float], arquivo: Path | None = None) -> None:
    arquivo = arquivo or arquivo_da_medida()
    dados = {
        "nucleos": nucleos_da_maquina(),
        "util": util,
        "mb_por_segundo": {str(n): round(v / 1e6, 1) for n, v in sorted(velocidades.items())},
        "medido_em": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(dados, indent=2), encoding="utf-8")
    except OSError:
        pass  # sem poder guardar, mede de novo na próxima


def apagar_medida(arquivo: Path | None = None) -> None:
    """ "Medir de novo": a próxima rodada faz o teste outra vez."""
    (arquivo or arquivo_da_medida()).unlink(missing_ok=True)


class Medicao:
    """Teste de velocidade feito com o trabalho de verdade (nada é lido ou gravado a mais).

    Roda um tempo com 1 processo, depois 2, 4, 6... até o teto, e para antes se duas subidas
    seguidas não melhorarem. O máximo útil é o menor número que chega perto (95%) do mais rápido.
    """

    GANHO = 1.05  # menos que 5% mais rápido não conta como melhora
    PERTO = 0.95

    def __init__(
        self, teto: int, segundos: float = 8.0, bytes_minimos: int = 200 * 1024**2
    ) -> None:
        self.degraus = sorted({1, teto, *range(2, teto, 2)})
        self.segundos = segundos
        self.bytes_minimos = bytes_minimos
        self.velocidades: dict[int, float] = {}
        self.util: int | None = None  # preenchido quando o teste termina
        self._degrau = 0
        self._sem_ganho = 0
        self._tempo = 0.0
        self._bytes = 0

    @property
    def processos(self) -> int:
        return self.util or self.degraus[self._degrau]

    def andar(self, segundos: float, nbytes: int) -> None:
        """Mais um pedaço de trabalho (pausa não entra: quem chama não a conta)."""
        if self.util is not None:
            return
        self._tempo += segundos
        self._bytes += nbytes
        if self._tempo < self.segundos or self._bytes < self.bytes_minimos:
            return
        velocidade = self._bytes / max(self._tempo, 1e-9)
        melhor = max(self.velocidades.values(), default=0.0)
        self.velocidades[self.processos] = velocidade
        self._sem_ganho = 0 if velocidade >= melhor * self.GANHO else self._sem_ganho + 1
        self._tempo, self._bytes = 0.0, 0
        if self._degrau + 1 < len(self.degraus) and self._sem_ganho < 2:
            self._degrau += 1
            return
        maior = max(self.velocidades.values())
        self.util = min(n for n, v in self.velocidades.items() if v >= maior * self.PERTO)


# ---------- quantos processos ----------


class Potencia:
    """O nível escolhido e quantos processos ele dá nesta máquina.

    `nivel` pode ser trocado a qualquer momento, de outra linha de execução (a janela).
    `medir`: fazer o teste de velocidade; None = só quando este computador ainda não foi medido.
    """

    def __init__(
        self,
        nivel: str = NORMAL,
        *,
        nucleos: int | None = None,
        arquivo: Path | None = None,
        medir: bool | None = None,
    ) -> None:
        self.nivel = nivel
        self.nucleos = nucleos or nucleos_da_maquina()
        self.arquivo = arquivo
        self.trabalhando = 0  # processos com tarefa agora (a janela mostra)
        # nunca todos: sobra 1 para o resto do computador
        self.teto = max(1, min(self.nucleos - 1, TETO_DO_WINDOWS))
        self.util = None if medir else ler_medida(arquivo)
        medir = self.util is None if medir is None else medir
        self.medicao = Medicao(self.teto) if medir and self.teto > 1 else None

    @property
    def nivel(self) -> str:
        return self._nivel

    @nivel.setter
    def nivel(self, nivel: str) -> None:
        if nivel not in NIVEIS:
            raise ValueError(f"nível desconhecido: {nivel}")
        self._nivel = nivel

    def do_nivel(self, nivel: str | None = None) -> int:
        """Processos que o nível pede (sem contar o teste nem a memória)."""
        nivel = nivel or self.nivel
        util = min(self.util or self.teto, self.teto)
        pedido = {NORMAL: self.nucleos // 2, FORTE: self.nucleos * 3 // 4, EXTRA: util}[nivel]
        return max(1, min(pedido, util))

    def processos(self, em_uso: int = 0) -> int:
        """Quantos processos podem trabalhar agora (`em_uso`: quantos já estão trabalhando)."""
        quer = self.medicao.processos if self.medicao else self.do_nivel()
        livre = memoria_livre()
        if livre is not None:
            # a memória livre já desconta o que os que estão trabalhando usam
            cabem = em_uso + max(0, livre - RESERVA_DE_MEMORIA) // MEMORIA_POR_PROCESSO
            quer = min(quer, cabem)
        return max(1, quer)

    def limite_do_disco(self) -> int | None:
        """O máximo medido, quando é menor do que o nível escolhido pediria (None: não limita)."""
        if self.util is None or self.medicao is not None:
            return None
        pediria = {NORMAL: self.nucleos // 2, FORTE: self.nucleos * 3 // 4, EXTRA: self.teto}
        return self.util if self.util < min(pediria[self.nivel], self.teto) else None

    def so_processador(self) -> Potencia:
        """Para trabalho que não lê o disco: sem teste de velocidade e sem o limite que ele mediu.

        O nível continua o desta (trocar aqui fora vale lá).
        """
        return _SoProcessador(self)

    def andar(self, segundos: float, nbytes: int) -> None:
        """Alimenta o teste de velocidade; quando termina, guarda o resultado."""
        if self.medicao is None:
            return
        self.medicao.andar(segundos, nbytes)
        if self.medicao.util is not None:
            self.util = self.medicao.util
            guardar_medida(self.util, self.medicao.velocidades, self.arquivo)
            self.medicao = None


class _SoProcessador(Potencia):
    def __init__(self, origem: Potencia) -> None:
        self.origem = origem
        self.nucleos, self.teto = origem.nucleos, origem.teto
        self.arquivo = self.util = self.medicao = None

    @property
    def trabalhando(self) -> int:
        return self.origem.trabalhando

    @trabalhando.setter
    def trabalhando(self, quantos: int) -> None:
        self.origem.trabalhando = quantos

    @property
    def nivel(self) -> str:
        return self.origem.nivel


# ---------- dentro de cada processo ----------

_livre = None  # Event: limpo enquanto o trabalho está pausado
_parar = None
_lidos = None  # contador de bytes lidos, dividido entre todos


def _iniciar(livre, parar, lidos) -> None:
    global _livre, _parar, _lidos
    _livre, _parar, _lidos = livre, parar, lidos
    baixar_prioridade()


def checar() -> None:
    """Ponto seguro da tarefa: espera enquanto pausado; levanta `Cancelado` no "parar"."""
    if _livre is None:
        return
    while not _livre.wait(0.5):
        pai = multiprocessing.parent_process()
        if pai is not None and not pai.is_alive():
            raise Cancelado  # o programa foi fechado durante a pausa
    if _parar.is_set():
        raise Cancelado


def leu(nbytes: int) -> None:
    """Avisa o processo principal do que acabou de ser lido."""
    if _lidos is not None:
        with _lidos.get_lock():
            _lidos.value += nbytes


# ---------- a equipe ----------

ADIAR = "adiar"  # esta tarefa só depois que outra terminar; as seguintes podem ir
ESPERAR = "esperar"  # nada agora: espera uma terminar


class Equipe:
    """Os processos que executam as tarefas. Uma `Equipe` serve para vários lotes seguidos.

    `cancelar`: o mesmo do resto do programa (`threading.Event` ou `Controle`, para pausar).
    `ao_ler` recebe, no processo principal, os bytes que os processos leram.
    """

    def __init__(
        self,
        potencia: Potencia,
        cancelar: threading.Event | Controle | None = None,
        ao_ler: Callable[[int], None] | None = None,
    ) -> None:
        self.potencia = potencia
        self.cancelar = cancelar
        self.ao_ler = ao_ler
        self._ctx = multiprocessing.get_context("spawn")
        self._livre = self._ctx.Event()
        self._livre.set()
        self._parar = self._ctx.Event()
        self._lidos = self._ctx.Value("q", 0)
        self._ja_contados = 0
        self._pool: ProcessPoolExecutor | None = None

    def __enter__(self) -> Equipe:
        return self

    def __exit__(self, *erro) -> None:
        self.fechar()

    def fechar(self) -> None:
        self._parar.set()
        self._livre.set()
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._pool = None

    def _executor(self) -> ProcessPoolExecutor:
        if self._pool is None:
            # um processo só nasce quando há tarefa e nenhum parado: o teto não custa memória
            self._pool = ProcessPoolExecutor(
                max_workers=self.potencia.teto,
                mp_context=self._ctx,
                initializer=_iniciar,
                initargs=(self._livre, self._parar, self._lidos),
            )
        return self._pool

    def _parado(self) -> bool:
        if isinstance(self.cancelar, Controle):
            return self.cancelar.parado
        return self.cancelar is not None and self.cancelar.is_set()

    def _pausado(self) -> bool:
        return isinstance(self.cancelar, Controle) and self.cancelar.pausado

    def _contar(self) -> int:
        agora = self._lidos.value
        novos, self._ja_contados = agora - self._ja_contados, agora
        if novos and self.ao_ler is not None:
            self.ao_ler(novos)
        return novos

    def executar(
        self,
        tarefas: Iterable,
        funcao: Callable,
        preparar: Callable,
        aplicar: Callable,
        caiu: Callable,
    ) -> None:
        """Executa `funcao` num processo para cada tarefa, na ordem, vários ao mesmo tempo.

        - `preparar(tarefa, em_voo)` → os argumentos de `funcao`, ou `ADIAR` / `ESPERAR` (só quando
          há tarefa em voo: com nenhuma, ela tem de devolver os argumentos ou levantar um erro);
        - `aplicar(tarefa, resultado)` roda no processo principal; False = fazer a tarefa de novo;
        - `caiu(tarefa)`: o processo morreu mesmo com a tarefa sozinha (arquivo que derruba o
          programa); ela não é tentada outra vez.

        Ao parar, o que terminou é aplicado e levanta `Cancelado`.
        """
        fila = deque(tarefas)
        adiadas: deque = deque()
        suspeitas: deque = deque()  # estavam em voo quando um processo caiu: uma por vez
        em_voo: dict[Future, tuple] = {}  # futuro -> (tarefa, está sozinha)
        anterior = time.monotonic()
        try:
            while fila or adiadas or suspeitas or em_voo:
                if self._parado():
                    self._parar.set()
                    self._livre.set()
                    self._recolher(em_voo, aplicar)
                    raise Cancelado
                pausado = self._pausado()
                if pausado:
                    self._livre.clear()
                else:
                    self._livre.set()
                    self._despachar(fila, adiadas, suspeitas, em_voo, funcao, preparar)
                self.potencia.trabalhando = len(em_voo)
                if not em_voo:
                    time.sleep(TICK)
                    anterior = time.monotonic()
                    continue
                prontos, _ = wait(em_voo, timeout=TICK, return_when=FIRST_COMPLETED)
                agora = time.monotonic()
                novos = self._contar()
                if not pausado:
                    self.potencia.andar(agora - anterior, novos)
                anterior = agora
                quebrou = False
                for futuro in prontos:
                    tarefa, sozinha = em_voo.pop(futuro)
                    try:
                        resultado = futuro.result()
                    except BrokenProcessPool:
                        quebrou = True
                        if sozinha:
                            caiu(tarefa)
                        else:
                            suspeitas.append(tarefa)
                        continue
                    except Cancelado:
                        fila.appendleft(tarefa)  # parou: a volta do laço trata
                        continue
                    if not aplicar(tarefa, resultado):
                        fila.appendleft(tarefa)
                if prontos:
                    fila.extendleft(reversed(adiadas))
                    adiadas.clear()
                if quebrou:
                    suspeitas.extend(tarefa for tarefa, _ in em_voo.values())
                    em_voo.clear()
                    self._pool.shutdown(wait=True, cancel_futures=True)
                    self._pool = None
        except BaseException:
            if em_voo:
                self._parar.set()
                self._livre.set()
                wait(em_voo)
                self._parar.clear()
            raise
        finally:
            self.potencia.trabalhando = 0
            self._contar()

    def _despachar(self, fila, adiadas, suspeitas, em_voo, funcao, preparar) -> None:
        if suspeitas or any(sozinha for _, sozinha in em_voo.values()):
            if not em_voo:
                tarefa = suspeitas.popleft()
                args = preparar(tarefa, 0)
                em_voo[self._executor().submit(funcao, *args)] = (tarefa, True)
            return
        while fila and len(em_voo) < self.potencia.processos(len(em_voo)):
            args = preparar(fila[0], len(em_voo))
            if args == ESPERAR:
                return
            tarefa = fila.popleft()
            if args == ADIAR:
                adiadas.append(tarefa)
                continue
            em_voo[self._executor().submit(funcao, *args)] = (tarefa, False)

    def _recolher(self, em_voo: dict, aplicar: Callable) -> None:
        """Ao parar: espera os processos e guarda o que terminou inteiro."""
        wait(em_voo)
        for futuro, (tarefa, _) in list(em_voo.items()):
            if futuro.exception() is None:
                aplicar(tarefa, futuro.result())
        em_voo.clear()
        self._contar()
