"""Janela clicável (item F-02 da fila, docs/escopo-menu.md).

Aba "Passos" (F-05, `docs/escopo-passos.md`), com dois passos:

1. "Conferir e extrair" (`extracao.py`): primeiro quanto falta gravar e a confirmação; depois lê
   cada zip e pasta solta uma vez, confere e põe o que é novo em Ano/Mês. Antes, a janela "Onde
   salvar" (`janela_discos.py`) mostra o espaço e os discos; com o disco cheio, pergunta de novo e
   a biblioteca continua em outro disco (outra parte, `partes.py`).
2. "Ver o relatório" (`relatorio.py`): gera o relatório HTML e CSV e abre no navegador.

A janela chama as mesmas funções da linha de comando (sem lógica duplicada), roda o trabalho em
segundo plano, com barra, tempo restante, "Pausar"/"Continuar" e "Parar" (o que terminou fica).

F-03 (`docs/escopo-quarentena.md`): no fim do passo 1, se houver originais de pastas soltas que já
estão na biblioteca, pergunta se eles vão para a quarentena do programa no mesmo disco (`mover.py`,
`quarentena.py`; zips nunca), com "Não" como resposta padrão.

Aba "Ferramentas": busca de repetidos, "Rearrumar em Ano/Mês" (biblioteca antiga de pastas
numeradas; simulação e confirmação), "Medir a velocidade de novo", a lista das 10 últimas operações,
cada uma com "Desfazer", quanto a quarentena ocupa e "Abrir a quarentena". O programa nunca apaga a
quarentena: quem apaga é o usuário, no Explorer.

F-12 e F-14: seletor "Potência" (Normal, Forte, Extra forte), lembrado entre usos e trocável no
meio. Embaixo dele, durante o trabalho: quantos processos estão trabalhando e a memória usada.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from backup_fotos import (
    __version__,
    conferencia,
    duplicados,
    extracao,
    inventario,
    janela_discos,
    janela_duplicados,
    janela_juntar,
    janela_revisao,
    manifesto,
    mover,
    nucleos,
    organizacao,
    partes,
    quarentena,
    rearrumacao,
    relatorio,
    revisao,
    tirar,
)
from backup_fotos.controle import Cancelado, Controle

PASSOS = [
    (
        "extrair",
        "1. Conferir e extrair",
        "Confere cada foto e vídeo e põe o que é novo na biblioteca, em pastas de ano e mês.",
    ),
    ("relatorio", "2. Ver o relatório", "Abre no navegador a conta de cada arquivo (HTML e CSV)."),
]
MANUTENCAO = [
    ("rearrumar", "Rearrumar em Ano/Mês"),
    ("medir", "Medir a velocidade de novo"),
]

FERRAMENTAS = [
    (
        "duplicados",
        "Procurar duplicados em qualquer pasta",
        "Escolha as pastas e procure fotos e vídeos repetidos (só procura).",
    ),
    ("tipo", "Organizar por tipo (fotos, vídeos, prints)", None),
    ("album", "Organizar por álbum do Google", None),
    (
        "juntar",
        "Juntar e organizar pastas",
        "Junte as fotos e vídeos de várias pastas numa só, organizada por data (sem Takeout).",
    ),
]
COLUNAS_OPERACOES = (
    ("data", "Data", 130),
    ("arquivos", "Arquivos", 80),
    ("tamanho", "Tamanho", 90),
    ("situacao", "Situação", 260),
)

SEM_GANHO = "Esta etapa não ganha com mais núcleos: ela só troca arquivos de pasta, um por vez."
INTERVALO_MS = 100
SEGUNDOS_PARA_ESTIMAR = 5  # antes disso a estimativa de tempo restante oscila demais


def arquivo_config() -> Path:
    """Onde a janela lembra as pastas escolhidas (fora do repositório e da biblioteca)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "backup-fotos" / "janela.json"


def _data_br(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


@dataclass
class Tarefa:
    """Um trabalho que roda em segundo plano, com os textos de cada um."""

    nome: str  # "conferência", "simulação", "quarentena"
    verbo: str  # "Conferindo", "Preparando", "Movendo"
    executar: Callable[[Controle, Callable], object]
    resumo: Callable[[object], list[str]]
    tem_problemas: Callable[[object], bool]
    depois: Callable[[object], None] | None = None  # o que fazer quando terminar bem
    sem_ganho: bool = False  # só troca arquivos de pasta: mais núcleos não adiantam


def texto_andamento(p: inventario.Progresso, verbo: str = "Verificando") -> str:
    """Linha de status: qual fonte está sendo lida e em que arquivo."""
    texto = f"{verbo} {p.indice} de {p.total}: {p.nome}"
    if p.itens:
        texto += f" (arquivo {inventario.numero(p.feitos)} de {inventario.numero(p.itens)})"
    elif p.feitos:
        texto += f" ({inventario.numero(p.feitos)} arquivos listados)"
    return texto


def _duracao(segundos: float) -> str:
    minutos = round(segundos / 60)
    if minutos < 1:
        return "menos de 1 min"
    horas, minutos = divmod(minutos, 60)
    if horas:
        return f"cerca de {horas} h {minutos:02d} min"
    return f"cerca de {minutos} min"


def texto_restante(
    p: inventario.Progresso, segundos_ativos: float, sem_medida: str = "Listando pastas soltas..."
) -> str:
    """Porcentagem e tempo restante, medidos pelo tamanho dos zips (pausas não contam)."""
    fracao = p.fracao
    if fracao is None:
        return sem_medida
    texto = f"{fracao:.0%}".replace(".", ",")
    falta = p.bytes_total - p.bytes_feitos
    if falta <= 0:
        return texto
    if p.bytes_lidos <= 0 or segundos_ativos < SEGUNDOS_PARA_ESTIMAR:
        return f"{texto} · calculando o tempo restante..."
    return f"{texto} · faltam {_duracao(falta * segundos_ativos / p.bytes_lidos)}"


def andamento_da_busca(
    p: duplicados.Progresso, segundos_ativos: float
) -> tuple[float | None, str, str]:
    """(fração da barra, tempo restante, linha de status) da busca de repetidos."""
    numero = inventario.numero
    if p.fase == "listar":
        return None, "", f"Listando: {numero(p.feitos)} fotos e vídeos encontrados ({p.atual})"
    if p.fase == "comparar":
        fracao = p.feitos / p.total if p.total else None
        return fracao, "", f"Comparando fotos: {numero(p.feitos)} de {numero(p.total)}"
    medida = inventario.Progresso(
        1,
        1,
        "",
        bytes_feitos=p.bytes_feitos,
        bytes_total=p.bytes_total,
        bytes_lidos=p.bytes_feitos,
    )
    restante = texto_restante(medida, segundos_ativos, "")
    status = f"Lendo {numero(p.feitos)} de {numero(p.total)}: {p.atual}"
    return medida.fracao, restante, status


def texto_uso(
    trabalhando: int,
    nucleos_total: int,
    do_programa: int | None,
    livre: int | None,
    total: int | None,
    medindo: int | None = None,
    limite_do_disco: int | None = None,
) -> str:
    """A linha de uso durante a busca (`medindo`: com quantos processos o teste está agora)."""
    tamanho = inventario.tamanho_legivel
    # sem tarefa em processo nenhum, quem trabalha é o próprio programa
    quantos = max(1, trabalhando)
    texto = f"Trabalhando com {quantos} processo{'s' if quantos > 1 else ''}"
    texto += f" ({nucleos_total} núcleos)"
    if medindo:
        texto += f" · testando a velocidade com {medindo}"
    if limite_do_disco:
        texto += f" · este disco não rende com mais de {limite_do_disco}"
    if do_programa is not None:
        texto += f" · memória do programa: {tamanho(do_programa)}"
    if livre is not None and total is not None:
        texto += f" · livre no computador: {tamanho(livre)} de {tamanho(total)}"
    return texto


def texto_estado(
    resultado: inventario.Resultado | None,
    conferido: conferencia.Resultado | None = None,
    organizado: organizacao.Resultado | None = None,
) -> str:
    """Situação atual e próximo passo sugerido, a partir do manifesto."""
    if resultado is None:
        return "Nada conferido ainda. Próximo passo: 1. Conferir e extrair."
    quando = _data_br(resultado.rodada)
    numero = inventario.numero
    problemas = (
        " Há arquivos ou zips com problema (veja o resumo abaixo): baixe de novo essas partes e "
        "rode o passo 1 outra vez."
        if resultado.tem_problemas
        else ""
    )
    if conferido is not None and organizado is not None:
        falta = (
            f" Faltam {numero(organizado.a_copiar)}: clique em 1. Conferir e extrair de novo."
            if organizado.a_copiar
            else ""
        )
        return (
            f"Feito em {_data_br(organizado.feito_em)}: "
            f"{numero(organizado.ja_copiados)} fotos e vídeos na biblioteca, em "
            f"{numero(organizado.pastas)} pastas.{falta}{problemas} "
            "Próximo passo: 2. Ver o relatório."
        )
    if not resultado.zips and not resultado.pastas:
        return f"Última leitura em {quando}: nenhum zip encontrado. Confira a pasta dos zips."
    return (
        f"Última leitura em {quando}: ainda não há fotos guardadas na biblioteca.{problemas} "
        "Clique em 1. Conferir e extrair (continua de onde parou)."
    )


class Janela:
    def __init__(self, raiz: tk.Tk | tk.Toplevel, config: Path | None = None) -> None:
        self.raiz = raiz
        self.config = config if config is not None else arquivo_config()
        self.fila: queue.Queue = queue.Queue()
        self.trabalho: threading.Thread | None = None
        self.controle = Controle()
        self.tarefa: Tarefa | None = None
        self.botoes: dict[str, ttk.Button] = {}
        self.titulo = f"Backup de Fotos {__version__}"

        salvo = self._ler_config()
        self.var_zips = tk.StringVar(value=salvo.get("pasta_zips", ""))
        self.var_destino = tk.StringVar(value=salvo.get("destino", str(inventario.DESTINO_PADRAO)))
        self.var_estado = tk.StringVar()
        self.var_status = tk.StringVar(value="Pronto.")
        self.var_restante = tk.StringVar()
        self.var_quarentena = tk.StringVar()
        nivel = salvo.get("potencia")
        self.var_potencia = tk.StringVar(
            value=nucleos.NOMES[nivel if nivel in nucleos.NIVEIS else nucleos.NORMAL]
        )
        self.potencia: nucleos.Potencia | None = None  # a da busca que está rodando
        self.var_potencia.trace_add("write", lambda *_: self._mudou_potencia())
        self.var_uso = tk.StringVar()
        self._uso_visto = 0.0
        self.mover_arquivo: Callable[[Path, Path], None] | None = None  # testes trocam
        self.operacoes: dict[str, mover.Operacao] = {}
        self.janela_busca: janela_duplicados.JanelaBusca | None = None
        self.janela_revisao: janela_revisao.JanelaRevisao | None = None
        self.janela_juntar: janela_juntar.JanelaJuntar | None = None
        self.registro_da_operacao: dict[str, Path] = {}

        raiz.title(self.titulo)
        raiz.minsize(760, 640)
        raiz.protocol("WM_DELETE_WINDOW", self.fechar)
        self._montar()
        for pasta in salvo.get("pastas_soltas", []):
            self.lista_soltas.insert(tk.END, pasta)
        self.atualizar_estado()

    # ---------- montagem ----------

    def _montar(self) -> None:
        raiz = self.raiz
        raiz.columnconfigure(0, weight=1)
        raiz.rowconfigure(2, weight=1)

        pastas = ttk.LabelFrame(raiz, text="Onde estão as fotos", padding=8)
        pastas.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        pastas.columnconfigure(1, weight=1)

        ttk.Label(pastas, text="Pasta dos zips do Takeout:").grid(row=0, column=0, sticky="w")
        ttk.Entry(pastas, textvariable=self.var_zips).grid(row=0, column=1, sticky="ew", padx=4)
        self.botoes["escolher_zips"] = ttk.Button(
            pastas, text="Escolher...", command=self.escolher_zips
        )
        self.botoes["escolher_zips"].grid(row=0, column=2)

        ttk.Label(pastas, text="Pastas soltas\n(lidas depois dos zips):").grid(
            row=1, column=0, sticky="nw", pady=4
        )
        self.lista_soltas = tk.Listbox(pastas, height=3)
        self.lista_soltas.grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        botoes_soltas = ttk.Frame(pastas)
        botoes_soltas.grid(row=1, column=2, sticky="n", pady=4)
        self.botoes["adicionar_solta"] = ttk.Button(
            botoes_soltas, text="Adicionar...", command=self.adicionar_solta
        )
        self.botoes["adicionar_solta"].pack(fill="x")
        self.botoes["tirar_solta"] = ttk.Button(
            botoes_soltas, text="Tirar da lista", command=self.tirar_solta
        )
        self.botoes["tirar_solta"].pack(fill="x", pady=(4, 0))

        ttk.Label(pastas, text="Biblioteca organizada:").grid(row=2, column=0, sticky="w")
        ttk.Entry(pastas, textvariable=self.var_destino).grid(row=2, column=1, sticky="ew", padx=4)
        self.botoes["escolher_destino"] = ttk.Button(
            pastas, text="Escolher...", command=self.escolher_destino
        )
        self.botoes["escolher_destino"].grid(row=2, column=2)

        abas = ttk.Notebook(raiz)
        abas.grid(row=1, column=0, sticky="ew", padx=10, pady=4)

        passos = ttk.Frame(abas, padding=8)
        abas.add(passos, text="Passos")
        passos.columnconfigure(1, weight=1)
        acoes = {"extrair": self.conferir_e_extrair, "relatorio": self.ver_relatorio}
        for linha, (chave, titulo, descricao) in enumerate(PASSOS):
            botao = ttk.Button(passos, text=titulo, width=32, command=acoes[chave])
            botao.grid(row=linha, column=0, sticky="w", pady=2)
            self.botoes[chave] = botao
            ttk.Label(passos, text=descricao).grid(row=linha, column=1, sticky="w", padx=8)
        ttk.Label(passos, textvariable=self.var_estado, wraplength=680, foreground="#1a4f8b").grid(
            row=len(PASSOS), column=0, columnspan=2, sticky="w", pady=(8, 0)
        )

        ferramentas = ttk.Frame(abas, padding=8)
        abas.add(ferramentas, text="Ferramentas")
        ferramentas.columnconfigure(1, weight=1)
        for linha, (chave, titulo, descricao) in enumerate(FERRAMENTAS):
            botao = ttk.Button(ferramentas, text=titulo, width=40)
            botao.grid(row=linha, column=0, sticky="w", pady=2)
            if chave == "duplicados":
                botao.configure(command=self.abrir_duplicados)
                self.botoes[chave] = botao
            elif chave == "juntar":
                botao.configure(command=self.abrir_juntar)
                self.botoes[chave] = botao
            else:
                botao.state(["disabled"])
            ttk.Label(ferramentas, text=descricao or "Em breve.").grid(
                row=linha, column=1, sticky="w", padx=8
            )
        manutencao = ttk.Frame(ferramentas)
        manutencao.grid(row=len(FERRAMENTAS), column=0, columnspan=2, sticky="w", pady=2)
        comandos = {"rearrumar": self.rearrumar_biblioteca, "medir": self.medir_de_novo}
        for chave, titulo in MANUTENCAO:
            self.botoes[chave] = ttk.Button(
                manutencao, text=titulo, width=28, command=comandos[chave]
            )
            self.botoes[chave].pack(side="left", padx=(0, 8))
        self._montar_desfazer(ferramentas, len(FERRAMENTAS) + 1)

        saida = ttk.LabelFrame(raiz, text="Resumo", padding=4)
        saida.grid(row=2, column=0, sticky="nsew", padx=10, pady=4)
        saida.columnconfigure(0, weight=1)
        saida.rowconfigure(0, weight=1)
        self.log = tk.Text(saida, height=12, wrap="word", state="disabled")
        self.log.grid(row=0, column=0, sticky="nsew")
        rolagem = ttk.Scrollbar(saida, command=self.log.yview)
        rolagem.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=rolagem.set)

        andamento = ttk.Frame(raiz)
        andamento.grid(row=3, column=0, sticky="ew", padx=10, pady=(4, 0))
        andamento.columnconfigure(0, weight=1)
        self.barra = ttk.Progressbar(andamento, mode="determinate", maximum=1000)
        self.barra.grid(row=0, column=0, sticky="ew")
        self.botao_pausar = ttk.Button(
            andamento, text="Pausar", width=10, command=self.pausar_ou_continuar
        )
        self.botao_pausar.grid(row=0, column=1, padx=(8, 0))
        self.botao_parar = ttk.Button(andamento, text="Parar", width=10, command=self.parar)
        self.botao_parar.grid(row=0, column=2, padx=(4, 0))
        ttk.Label(andamento, textvariable=self.var_restante, anchor="w").grid(
            row=1, column=0, columnspan=3, sticky="ew"
        )
        potencia = ttk.Frame(andamento)
        potencia.grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Label(potencia, text="Potência (núcleos do processador):").pack(side="left")
        ttk.Combobox(
            potencia,
            textvariable=self.var_potencia,
            values=list(nucleos.NOMES.values()),
            state="readonly",
            width=12,
        ).pack(side="left", padx=4)
        ttk.Label(
            potencia, text="vale para todos os trabalhos pesados; dá para trocar no meio"
        ).pack(side="left")
        ttk.Label(andamento, textvariable=self.var_uso, anchor="w").grid(
            row=3, column=0, columnspan=3, sticky="ew"
        )
        for botao in (self.botao_pausar, self.botao_parar):
            botao.state(["disabled"])
        # F-19: abrir pastas no Explorer; fora de `self.botoes` para valer durante o trabalho
        abrir = ttk.Frame(andamento)
        abrir.grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.botao_ver_biblioteca = ttk.Button(
            abrir, text="Abrir a biblioteca", width=22, command=self.abrir_biblioteca
        )
        self.botao_ver_biblioteca.pack(side="left")
        self.botao_ver_quarentena = ttk.Button(
            abrir, text="Abrir a quarentena", width=22, command=self.abrir_quarentena
        )
        self.botao_ver_quarentena.pack(side="left", padx=(8, 0))
        ttk.Label(abrir, text="Na extração, as fotos novas vão para Ano/Mês só no fim.").pack(
            side="left", padx=(8, 0)
        )

        self.rotulo_status = ttk.Label(raiz, textvariable=self.var_status, anchor="w")
        self.rotulo_status.grid(row=4, column=0, sticky="ew", padx=10, pady=(0, 8))

    def _montar_desfazer(self, pai: ttk.Frame, linha: int) -> None:
        """F-03: as 10 últimas operações, cada uma com o seu "Desfazer", e a quarentena."""
        quadro = ttk.LabelFrame(
            pai, text=f"Desfazer (as {mover.OPERACOES_LISTADAS} últimas operações)", padding=6
        )
        quadro.grid(row=linha, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        quadro.columnconfigure(0, weight=1)
        self.lista_operacoes = ttk.Treeview(
            quadro,
            columns=[c for c, _, _ in COLUNAS_OPERACOES],
            show="headings",
            height=4,
            selectmode="browse",
        )
        for coluna, titulo, largura in COLUNAS_OPERACOES:
            self.lista_operacoes.heading(coluna, text=titulo)
            self.lista_operacoes.column(coluna, width=largura, stretch=coluna == "situacao")
        self.lista_operacoes.grid(row=0, column=0, rowspan=2, sticky="ew")
        rolagem = ttk.Scrollbar(quadro, command=self.lista_operacoes.yview)
        rolagem.grid(row=0, column=1, rowspan=2, sticky="ns")
        self.lista_operacoes.configure(yscrollcommand=rolagem.set)
        self.botoes["desfazer"] = ttk.Button(
            quadro, text="Desfazer a escolhida", width=22, command=self.desfazer_escolhida
        )
        self.botoes["desfazer"].grid(row=0, column=2, sticky="n", padx=(8, 0))
        self.botoes["abrir_quarentena"] = ttk.Button(
            quadro, text="Abrir a quarentena", width=22, command=self.abrir_quarentena
        )
        self.botoes["abrir_quarentena"].grid(row=1, column=2, sticky="n", padx=(8, 0))
        ttk.Label(quadro, textvariable=self.var_quarentena, wraplength=680).grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(4, 0)
        )

    # ---------- pastas ----------

    def escolher_zips(self) -> None:
        pasta = filedialog.askdirectory(title="Pasta dos zips do Takeout", mustexist=True)
        if pasta:
            self.var_zips.set(str(Path(pasta)))
            self._salvar_config()

    def adicionar_solta(self) -> None:
        pasta = filedialog.askdirectory(title="Pasta solta com fotos", mustexist=True)
        if pasta and str(Path(pasta)) not in self.lista_soltas.get(0, tk.END):
            self.lista_soltas.insert(tk.END, str(Path(pasta)))
            self._salvar_config()

    def tirar_solta(self) -> None:
        for indice in reversed(self.lista_soltas.curselection()):
            self.lista_soltas.delete(indice)
        self._salvar_config()

    def escolher_destino(self) -> None:
        pasta = filedialog.askdirectory(title="Biblioteca organizada (destino)")
        if pasta:
            self.var_destino.set(str(Path(pasta)))
            self._salvar_config()
            self.atualizar_estado()

    def _ler_config(self) -> dict:
        try:
            return json.loads(self.config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _salvar_config(self) -> None:
        dados = {
            "pasta_zips": self.var_zips.get().strip(),
            "pastas_soltas": list(self.lista_soltas.get(0, tk.END)),
            "destino": self.var_destino.get().strip(),
            "potencia": self._nivel(),
        }
        try:
            self.config.parent.mkdir(parents=True, exist_ok=True)
            self.config.write_text(json.dumps(dados, ensure_ascii=False, indent=2), "utf-8")
        except OSError:
            pass  # lembrar as pastas é conveniência; não impede o trabalho

    # ---------- potência (F-12) ----------

    def _nivel(self) -> str:
        nome = self.var_potencia.get()
        return next((n for n, texto in nucleos.NOMES.items() if texto == nome), nucleos.NORMAL)

    def _mudou_potencia(self) -> None:
        if self.potencia is not None:
            self.potencia.nivel = self._nivel()  # vale a partir do próximo arquivo
        self._salvar_config()

    def _mostrar_uso(self) -> None:
        forca = self.potencia
        if forca is None or time.monotonic() - self._uso_visto < 1:
            return
        self._uso_visto = time.monotonic()
        medicao = forca.medicao
        self.var_uso.set(
            texto_uso(
                forca.trabalhando,
                forca.nucleos,
                nucleos.memoria_do_programa(),
                nucleos.memoria_livre(),
                nucleos.memoria_total(),
                medicao.processos if medicao else None,
                forca.limite_do_disco(),
            )
        )

    # ---------- estado e saída ----------

    def _ler_estado(self, destino: str):
        """(fontes lidas, conta de cada estado, biblioteca) gravados no manifesto de `destino`."""
        resultado = inventario.ultimo_resultado(Path(destino)) if destino else None
        conferido = conferencia.ultimo_resultado(Path(destino)) if resultado else None
        organizado = organizacao.ultimo_resultado(Path(destino)) if conferido else None
        return resultado, conferido, organizado

    def atualizar_estado(self) -> None:
        destino = self.var_destino.get().strip()
        try:
            resultado, conferido, organizado = self._ler_estado(destino)
        except Exception as e:  # manifesto ilegível não pode impedir a janela de abrir
            self.var_estado.set(f"Não consegui ler o manifesto: {e}")
            return
        self.var_estado.set(texto_estado(resultado, conferido, organizado))
        self.atualizar_operacoes()
        if resultado is not None and self.trabalho is None:
            linhas = inventario.formatar_resumo(resultado)
            if conferido is not None:
                linhas += ["", *extracao.formatar_conta(conferido)]
            self._escrever(linhas, limpar=True)

    def atualizar_estado_sem_resumo(self) -> None:
        """Só a linha de estado (depois de um passo, o resumo já está escrito na tela)."""
        try:
            estado = self._ler_estado(self.var_destino.get().strip())
        except Exception as e:
            self.var_estado.set(f"Não consegui ler o manifesto: {e}")
            return
        self.var_estado.set(texto_estado(*estado))
        self.atualizar_operacoes()

    def atualizar_operacoes(self) -> None:
        """Lista das últimas operações e quanto a quarentena ocupa (só lê o manifesto e o disco)."""
        numero, tamanho = inventario.numero, inventario.tamanho_legivel
        self.lista_operacoes.delete(*self.lista_operacoes.get_children())
        self.operacoes = {}
        self.registro_da_operacao = {}
        registros = self._registros()
        if not registros:
            self.var_quarentena.set("")
            return
        try:
            operacoes = [
                (registro, op) for registro in registros for op in mover.listar_operacoes(registro)
            ]
            bases: list[Path] = []
            for registro in registros:
                bases += [b for b in mover.pastas_da_quarentena(registro) if b not in bases]
            arquivos, ocupa = quarentena.ocupado(bases)
        except Exception as e:  # manifesto ilegível não pode impedir a janela de abrir
            self.var_quarentena.set(f"Não consegui ler as operações: {e}")
            return
        operacoes.sort(key=lambda par: par[1].iniciada_em, reverse=True)
        for registro, op in operacoes:
            if op.desfeita:
                situacao = f"desfeita em {_data_br(op.desfeita_em)}"
            elif op.pendentes < op.arquivos:
                situacao = f"desfeita em parte ({numero(op.pendentes)} ainda fora do lugar)"
            elif op.tipo == mover.REARRUMAR:
                situacao = "rearrumada em Ano/Mês: pode desfazer"
            else:
                situacao = "na quarentena: pode desfazer"
            iid = str(op.id)
            if registro == duplicados.PASTA_SEM_BIBLIOTECA:
                iid = f"sem-{iid}"
            self.lista_operacoes.insert(
                "",
                tk.END,
                iid=iid,
                values=(
                    _data_br(op.iniciada_em),
                    numero(op.arquivos),
                    tamanho(op.bytes),
                    situacao,
                ),
            )
            self.operacoes[iid] = op
            self.registro_da_operacao[iid] = registro
        if bases:
            self.var_quarentena.set(
                f"A quarentena ocupa {tamanho(ocupa)} ({numero(arquivos)} arquivos) em "
                + "; ".join(str(b) for b in bases)
                + ". O programa nunca apaga a quarentena: quando quiser, apague a pasta no "
                "Explorer."
            )
        elif operacoes:
            self.var_quarentena.set("A quarentena está vazia.")
        else:
            self.var_quarentena.set("Nenhuma operação ainda: nada foi para a quarentena.")

    def _escrever(self, linhas: list[str], limpar: bool = False) -> None:
        self.log.configure(state="normal")
        if limpar:
            self.log.delete("1.0", tk.END)
        self.log.insert(tk.END, "\n".join(linhas) + "\n")
        self.log.see(tk.END)
        self.log.configure(state="disabled")

    def _status(self, texto: str, erro: bool = False) -> None:
        self.var_status.set(texto)
        self.rotulo_status.configure(foreground="#b00020" if erro else "")

    def _ocupado(self, ocupado: bool) -> None:
        for botao in self.botoes.values():
            botao.state(["disabled"] if ocupado else ["!disabled"])
        for botao in (self.botao_pausar, self.botao_parar):
            botao.state(["!disabled"] if ocupado else ["disabled"])
        self.botao_pausar.configure(text="Pausar")
        if not ocupado:
            self.raiz.title(self.titulo)

    def _mostrar_progresso(self, p: inventario.Progresso | duplicados.Progresso) -> None:
        if isinstance(p, duplicados.Progresso):
            self._mostrar_busca(p)
            return
        fracao = p.fracao
        self.barra.configure(value=round((fracao or 0) * 1000))
        verbo = self.tarefa.verbo if self.tarefa else "Verificando"
        sem_medida = "Listando pastas soltas..." if verbo == "Conferindo" else ""
        restante = texto_restante(p, self.controle.segundos_ativos(), sem_medida)
        self.var_restante.set(restante + self._aviso_de_medida())
        if fracao is not None:
            self.raiz.title(f"{fracao:.0%} · {self.titulo}")
        self._status(texto_andamento(p, verbo))

    def _mostrar_busca(self, p: duplicados.Progresso) -> None:
        fracao, restante, status = andamento_da_busca(p, self.controle.segundos_ativos())
        if p.fase == "ler":
            restante += self._aviso_de_medida()
        self.barra.configure(value=round((fracao or 0) * 1000))
        self.var_restante.set(restante)
        if fracao is not None:
            self.raiz.title(f"{fracao:.0%} · {self.titulo}")
        self._status(status)

    def _aviso_de_medida(self) -> str:
        if self.potencia is None or not self.potencia.medicao:
            return ""
        return " · medindo a velocidade deste disco (o nível escolhido vale depois)"

    # ---------- verificar duplicados (F-10) ----------

    def abrir_duplicados(self) -> None:
        """Ferramenta "Procurar duplicados": a janela de escolha de pastas, filtros e tipos."""
        if self._trabalhando():
            return
        if self.janela_busca is not None and self.janela_busca.winfo_exists():
            self.janela_busca.lift()
            return
        destino = self.var_destino.get().strip()
        # só usa a biblioteca como registro se ela já existe (a busca não cria uma)
        existe = bool(destino) and manifesto.caminho(Path(destino)).is_file()
        biblioteca = Path(destino) if existe else None
        self.janela_busca = janela_duplicados.JanelaBusca(
            self.raiz,
            biblioteca,
            self.procurar_duplicados,
            ultima=self._ultima_revisao(biblioteca),
            continuar=self.revisar_duplicados,
            var_potencia=self.var_potencia,
        )

    def abrir_juntar(self) -> None:
        """Ferramenta "Juntar e organizar pastas" (F-25): janela própria, sem Takeout."""
        if self._trabalhando():
            self._status("Espere o trabalho atual terminar para juntar pastas.", erro=True)
            return
        if self.janela_juntar is not None and self.janela_juntar.winfo_exists():
            self.janela_juntar.lift()
            return
        self.janela_juntar = janela_juntar.JanelaJuntar(
            self.raiz, self._nivel, self.abrir_pasta, destino=""
        )

    def procurar_duplicados(self, pedido: duplicados.Pedido, biblioteca: Path | None) -> bool:
        if self._trabalhando():
            self._status("Espere o trabalho atual terminar para procurar.", erro=True)
            return False
        forca = duplicados.potencia(self._nivel())
        self.potencia = forca
        self._iniciar(
            Tarefa(
                "busca",
                "Procurando",
                lambda controle, avisar: duplicados.buscar(
                    pedido, biblioteca, controle=controle, ao_progredir=avisar, potencia=forca
                ),
                duplicados.formatar_resumo,
                lambda resultado: False,
                depois=lambda resultado: (
                    self.revisar_duplicados(resultado.busca_id, biblioteca)
                    if resultado.grupos
                    else None
                ),
            ),
            "Procurando repetidos (só leitura: nada é movido nem apagado) ...",
        )
        return True

    def _registros(self) -> list[Path]:
        """Onde há operações para listar: a biblioteca e o registro das buscas sem biblioteca."""
        destino = self.var_destino.get().strip()
        registros = [Path(destino)] if destino else []
        sem = duplicados.PASTA_SEM_BIBLIOTECA
        if manifesto.caminho(sem).is_file() and sem not in registros:
            registros.append(sem)
        return registros

    def _ultima_revisao(self, biblioteca: Path | None) -> tuple[int, str] | None:
        if not manifesto.caminho(duplicados.pasta_do_registro(biblioteca)).is_file():
            return None
        try:
            achada = revisao.ultima_revisao(biblioteca)
        except Exception as e:  # registro ilegível não pode impedir uma busca nova
            self._status(f"Não consegui ler a busca anterior: {e}", erro=True)
            return None
        return (achada[0], _data_br(achada[1])) if achada else None

    def revisar_duplicados(self, busca_id: int, biblioteca: Path | None) -> bool:
        """Monta a revisão (lê o que precisar, com barra e parada) e abre a janela dela."""
        if self._trabalhando():
            self._status("Espere o trabalho atual terminar para revisar.", erro=True)
            return False
        if self.janela_revisao is not None and self.janela_revisao.winfo_exists():
            self.janela_revisao.destroy()
        forca = duplicados.potencia(self._nivel())
        self.potencia = forca
        self._iniciar(
            Tarefa(
                "revisão",
                "Preparando",
                lambda controle, avisar: revisao.montar(
                    busca_id, biblioteca, controle=controle, ao_progredir=avisar, potencia=forca
                ),
                lambda r: [f"Revisão: {inventario.numero(len(r.grupos))} grupo(s) para olhar."],
                lambda r: False,
                depois=self._abrir_revisao,
            ),
            "Preparando a revisão dos repetidos ...",
            limpar=False,
        )
        return True

    def _abrir_revisao(self, r: revisao.Revisao) -> None:
        self.janela_revisao = janela_revisao.JanelaRevisao(self.raiz, r, self.tirar_repetidos)

    def tirar_repetidos(self, r: revisao.Revisao) -> bool:
        """Simulação em segundo plano; a quarentena só depois da confirmação."""
        if self._trabalhando():
            return False
        self._iniciar(
            Tarefa(
                "simulação",
                "Preparando",
                lambda controle, avisar: tirar.tirar(r, simular=True),
                tirar.formatar_resumo,
                lambda resultado: False,
                depois=lambda resultado: self._confirmar_tirar(r, resultado),
            ),
            "Calculando o que vai para a quarentena (nada é movido ainda) ...",
            limpar=False,
        )
        return True

    def _confirmar_tirar(self, r: revisao.Revisao, simulacao: tirar.Resultado) -> None:
        numero, tamanho = inventario.numero, inventario.tamanho_legivel
        if not simulacao.a_tirar:
            self._status("Nada para a quarentena.")
            return
        texto = (
            f"Mandar {numero(simulacao.a_tirar)} cópias repetidas "
            f"({numero(simulacao.arquivos_a_tirar)} arquivos, "
            f"{tamanho(simulacao.bytes_a_tirar)}) para a quarentena?\n\n"
            "Antes de cada uma sair, ela e a cópia que fica são lidas de novo e conferidas "
            f"(SHA-256). Elas vão para a pasta “{quarentena.NOME}” do mesmo disco: nada é "
            "apagado de vez.\n\n"
            "Dá para desfazer em Ferramentas → Desfazer.\n\n"
            "Na dúvida, responda Não: tudo fica onde está."
        )
        if not self.confirmar("Mandar para a quarentena", texto, padrao_nao=True):
            self._status("Nenhum arquivo foi movido. As escolhas ficaram guardadas.")
            return
        mover_arquivo = self.mover_arquivo
        forca = duplicados.potencia(self._nivel())
        self.potencia = forca
        self._iniciar(
            Tarefa(
                "quarentena",
                "Movendo",
                lambda controle, avisar: tirar.tirar(
                    r,
                    mover_arquivo=mover_arquivo,
                    cancelar=controle,
                    ao_progredir=avisar,
                    potencia=forca,
                ),
                tirar.formatar_resumo,
                lambda resultado: bool(resultado.falhas),
            ),
            "Conferindo cada cópia e levando para a quarentena ...",
            limpar=False,
        )

    # ---------- pausar, continuar, parar ----------

    def _trabalhando(self) -> bool:
        return self.trabalho is not None and self.trabalho.is_alive()

    def pausar_ou_continuar(self) -> None:
        if not self._trabalhando():
            return
        if self.controle.pausado:
            self.controle.retomar()
            self.botao_pausar.configure(text="Pausar")
            self._status("Continuando...")
        else:
            self.controle.pausar()
            self.botao_pausar.configure(text="Continuar")
            self._status("Pausado. Clique em Continuar para seguir de onde parou.")

    def parar(self) -> None:
        if not self._trabalhando():
            return
        self.controle.parar()
        for botao in (self.botao_pausar, self.botao_parar):
            botao.state(["disabled"])
        self._status("Parando com segurança...")

    # ---------- passo 1: conferir e extrair ----------

    def conferir_e_extrair(self) -> None:
        """Primeiro quanto falta gravar (em segundo plano); a extração depois da confirmação."""
        if self._trabalhando():
            return
        pasta = self.var_zips.get().strip()
        destino = self.var_destino.get().strip()
        soltas = [Path(p) for p in self.lista_soltas.get(0, tk.END)]
        if not pasta or not Path(pasta).is_dir():
            self._status("Escolha a pasta onde estão os zips do Takeout.", erro=True)
            return
        if not destino:
            self._status("Escolha a pasta da biblioteca organizada.", erro=True)
            return
        faltando = [str(p) for p in soltas if not p.is_dir()]
        if faltando:
            self._status(f"Pasta solta não encontrada: {faltando[0]}", erro=True)
            return

        self._salvar_config()
        zips, biblioteca = Path(pasta), Path(destino)
        self._iniciar(
            Tarefa(
                "simulação",
                "Preparando",
                lambda controle, avisar: extracao.estimar(zips, biblioteca, soltas),
                extracao.formatar_estimativa,
                lambda estimativa: False,
                depois=lambda estimativa: self._confirmar_extracao(
                    zips, biblioteca, soltas, estimativa
                ),
            ),
            "Vendo quanto falta gravar (nada é gravado ainda) ...",
        )

    def confirmar(self, titulo: str, texto: str, padrao_nao: bool = False) -> bool:
        padrao = messagebox.NO if padrao_nao else messagebox.YES
        return messagebox.askyesno(titulo, texto, parent=self.raiz, default=padrao)

    def _texto_da_extracao(self, destino: Path, estimativa: extracao.Estimativa) -> str:
        numero, tamanho = inventario.numero, inventario.tamanho_legivel
        texto = (
            f"Conferir e gravar até {numero(estimativa.arquivos)} fotos e vídeos "
            f"({tamanho(estimativa.bytes)}) em\n{destino}?\n\n"
        )
        if not estimativa.cabe:
            texto += (
                "ATENÇÃO: não cabe tudo neste disco. Quando ele encher, o programa pergunta onde "
                "continuar (outro disco) ou para ali.\n\n"
            )
        return texto + (
            "Os zips e as pastas de origem não mudam. Dá para pausar e parar; o que já foi "
            "feito fica."
        )

    def escolher_onde(self, destino: Path, estimativa: extracao.Estimativa) -> Path | None:
        """Antes de gravar (regra 6): a janela "Onde salvar". None = a pessoa cancelou."""
        return janela_discos.escolher_disco(
            self.raiz,
            titulo="Conferir e extrair: onde salvar",
            texto=self._texto_da_extracao(destino, estimativa),
            necessario=estimativa.bytes,
            discos=partes.listar_discos(),
            preferida=destino,
            atual=estimativa.onde or destino,
            rotulo_ok="Conferir e extrair",
        )

    def perguntar_outro_disco(self, falta: extracao.Falta) -> Path | None:
        """O disco encheu no meio: outro disco, "liberei espaço" ou None (parar aqui)."""
        tamanho = inventario.tamanho_legivel
        return janela_discos.escolher_disco(
            self.raiz,
            titulo=f"Disco {falta.disco} cheio",
            texto=(
                f"O disco {falta.disco} encheu (livre: {tamanho(falta.livre)}; faltam cerca de "
                f"{tamanho(falta.faltam)}). Escolha outro disco para a biblioteca continuar "
                "(vira a parte seguinte, com as mesmas pastas de ano e mês), ou libere espaço "
                "neste. Nada do que já foi feito se perde."
            ),
            necessario=falta.faltam,
            discos=partes.listar_discos(),
            atual=falta.raiz,
            aviso=falta.aviso,
            rotulo_ok="Continuar neste disco",
            rotulo_parar="Parar aqui",
            permitir_mesma=True,
        )

    def _na_tela(self, funcao: Callable, padrao=None):
        """Roda `funcao` na janela (chamado pelo trabalho em segundo plano) e espera a resposta."""
        resposta: queue.Queue = queue.Queue()
        self.fila.put(("na_tela", (funcao, resposta)))
        while True:
            try:
                return resposta.get(timeout=0.3)
            except queue.Empty:
                if self.controle.parado:
                    return padrao

    def _repor_sumidas(self, quantas: int) -> bool:
        return self._na_tela(
            lambda: self.confirmar(
                "Fotos que sumiram da biblioteca",
                f"{inventario.numero(quantas)} fotos e vídeos da biblioteca não estão mais nas "
                "pastas (e o disco da parte delas está ligado).\n\n"
                "Extrair de novo do Takeout? Responda Não se você os apagou de propósito: nada "
                "será extraído de novo e o resumo avisa quantos faltam.",
            ),
            padrao=False,
        )

    def _confirmar_extracao(
        self, zips: Path, destino: Path, soltas: list[Path], estimativa: extracao.Estimativa
    ) -> None:
        """Simulação antes de gravar (regra 6). Sem nada novo, segue sem perguntar."""
        onde = None
        if estimativa.arquivos:
            escolhida = self.escolher_onde(destino, estimativa)
            if escolhida is None:
                self._status("Cancelado: nada foi gravado.")
                return
            if manifesto.caminho(destino).is_file():
                onde = Path(escolhida)  # parte que já existe, ou outro disco (parte nova)
            elif Path(escolhida) != destino:  # biblioteca nova: a pasta escolhida é a primeira
                destino = Path(escolhida)
                self.var_destino.set(str(destino))
                self._salvar_config()
        forca = nucleos.Potencia(self._nivel())
        self.potencia = forca

        def executar(controle: Controle, avisar: Callable) -> extracao.Resultado:
            return extracao.extrair(
                zips,
                destino,
                soltas,
                cancelar=controle,
                ao_progredir=avisar,
                potencia=forca,
                escolher_parte=lambda falta: self._na_tela(
                    lambda: self.perguntar_outro_disco(falta)
                ),
                ao_faltar_parte=lambda faltando: self.fila.put(("faltaparte", faltando)),
                repor_sumidas=self._repor_sumidas,
                onde=onde,
            )

        self._iniciar(
            Tarefa(
                "conferência",
                "Conferindo",
                executar,
                self._resumo_da_extracao,
                lambda r: bool(r.falhas or r.sem_lugar) or not r.conferencia.conta_fecha,
                depois=self._depois_de_extrair,
            ),
            f"Conferindo cada foto e vídeo e guardando o que é novo em {destino} ...",
            limpar=False,  # a estimativa continua na tela
        )

    def _resumo_da_extracao(self, resultado: extracao.Resultado) -> list[str]:
        verificado = inventario.ultimo_resultado(resultado.destino)
        linhas = inventario.formatar_resumo(verificado) if verificado is not None else []
        return [*linhas, "", *extracao.formatar_resumo(resultado)]

    def _depois_de_extrair(self, resultado: extracao.Resultado) -> None:
        simulacao = resultado.quarentena
        if simulacao is None:
            return
        if simulacao.a_mover or simulacao.pulados:
            self._escrever(["", *mover.formatar_resumo(simulacao)])
        self._confirmar_quarentena(simulacao)

    # ---------- quarentena (M5 + F-03) ----------

    def _confirmar_quarentena(self, simulacao: mover.Resultado) -> None:
        numero, tamanho = inventario.numero, inventario.tamanho_legivel
        if not simulacao.a_mover:
            return
        texto = (
            f"Mandar {numero(simulacao.a_mover)} originais ({tamanho(simulacao.bytes_a_mover)}) "
            f"de {numero(len(simulacao.por_pasta))} pasta(s) solta(s) para a quarentena?\n\n"
            "Todos já estão copiados e conferidos na biblioteca. Antes de cada um sair, o "
            "original e a cópia são lidos de novo e conferidos (SHA-256). Eles vão para a pasta "
            f"“{quarentena.NOME}” do mesmo disco: nada é apagado de vez. Os zips nunca saem do "
            "lugar.\n\n"
            "Dá para desfazer em Ferramentas → Desfazer.\n\n"
            "Na dúvida, responda Não: os originais ficam onde estão."
        )
        if not self.confirmar("Mandar para a quarentena", texto, padrao_nao=True):
            self._status(
                "Nada foi para a quarentena: os originais continuam no lugar (para mandar "
                "depois, clique em 1. Conferir e extrair de novo)."
            )
            return
        destino = simulacao.destino
        mover_arquivo = self.mover_arquivo
        forca = duplicados.potencia(self._nivel())
        self.potencia = forca
        self._iniciar(
            Tarefa(
                "quarentena",
                "Movendo",
                lambda controle, avisar: mover.mover(
                    destino,
                    mover_arquivo=mover_arquivo,
                    cancelar=controle,
                    ao_progredir=avisar,
                    potencia=forca,
                ),
                mover.formatar_resumo,
                lambda resultado: bool(resultado.falhas),
            ),
            "Conferindo cada original e levando para a quarentena ...",
            limpar=False,
        )

    # ---------- manutenção: rearrumar em Ano/Mês e medir a velocidade ----------

    def rearrumar_biblioteca(self) -> None:
        """Biblioteca de pastas numeradas para Ano/Mês: simulação antes e confirmação."""
        if self._trabalhando():
            return
        destino = self.var_destino.get().strip()
        if not destino:
            self._status("Escolha a pasta da biblioteca organizada.", erro=True)
            return
        self._iniciar(
            Tarefa(
                "simulação",
                "Preparando",
                lambda controle, avisar: rearrumacao.rearrumar(
                    Path(destino), simular=True, cancelar=controle, ao_progredir=avisar
                ),
                rearrumacao.formatar_resumo,
                lambda resultado: False,
                depois=self._confirmar_rearrumacao,
            ),
            "Vendo o que mudaria de pasta e de nome (nada muda ainda) ...",
        )

    def _confirmar_rearrumacao(self, simulacao: rearrumacao.Resultado) -> None:
        numero = inventario.numero
        if not simulacao.a_trocar and not simulacao.so_no_manifesto:
            self._status("Nada a mudar: a biblioteca já está em Ano/Mês.")
            return
        texto = (
            f"Mudar de pasta e de nome {numero(simulacao.a_trocar)} arquivos da biblioteca, para "
            "pastas de ano e mês?\n\n"
            "É no mesmo disco, sem copiar de novo. Dá para desfazer em Ferramentas → Desfazer. "
            "Há exemplos no resumo da janela.\n\n"
            "Na dúvida, responda Não: tudo fica como está."
        )
        if not self.confirmar("Rearrumar em Ano/Mês", texto, padrao_nao=True):
            self._status("Nada mudou.")
            return
        destino = simulacao.destino
        self._iniciar(
            Tarefa(
                "rearrumação",
                "Rearrumando",
                lambda controle, avisar: rearrumacao.rearrumar(
                    destino, cancelar=controle, ao_progredir=avisar
                ),
                rearrumacao.formatar_resumo,
                lambda resultado: bool(resultado.pulados),
                sem_ganho=True,
            ),
            "Mudando de pasta e de nome ...",
            limpar=False,
        )

    def medir_de_novo(self) -> None:
        """Apaga a velocidade medida: o próximo trabalho mede outra vez."""
        if self._trabalhando():
            return
        try:
            nucleos.apagar_medida()
            nucleos.apagar_medida(duplicados.potencia().arquivo)
        except OSError as e:
            self._status(f"Não consegui apagar a medida: {e}", erro=True)
            return
        self._status("Medida apagada: o próximo trabalho pesado mede a velocidade de novo.")

    def desfazer_escolhida(self) -> None:
        """Ferramenta "Desfazer": a operação escolhida na lista, com simulação e confirmação."""
        if self._trabalhando():
            return
        escolhida = self.lista_operacoes.selection()
        if not escolhida:
            if not self.operacoes:
                self._status("Não há operação para desfazer nesta biblioteca.", erro=True)
            else:
                self._status("Escolha na lista a operação que quer desfazer.", erro=True)
            return
        op = self.operacoes.get(escolhida[0])
        if op is None or op.desfeita:
            self._status("Essa operação já foi desfeita.", erro=True)
            return
        registro = self.registro_da_operacao[escolhida[0]]
        self._iniciar(
            Tarefa(
                "simulação",
                "Preparando",
                lambda controle, avisar: mover.desfazer(registro, operacao=op.id, simular=True),
                mover.formatar_desfazer,
                lambda resultado: False,
                depois=self._confirmar_desfazer,
            ),
            f"Vendo o que a operação de {_data_br(op.iniciada_em)} tirou do lugar "
            "(nada muda ainda) ...",
        )

    def _confirmar_desfazer(self, simulacao: mover.ResultadoDesfazer) -> None:
        numero = inventario.numero
        if simulacao.tipo == mover.REARRUMAR:
            texto = (
                f"Voltar {numero(simulacao.a_restaurar)} arquivos da biblioteca para a pasta e o "
                f"nome que tinham antes da rearrumação de {_data_br(simulacao.operacao_em)}?\n\n"
                "Cada um troca de pasta no mesmo disco, sem copiar. Nada é substituído."
            )
        elif simulacao.tipo == mover.DUPLICADOS:
            texto = (
                f"Pôr de volta {numero(simulacao.a_restaurar)} arquivos repetidos tirados em "
                f"{_data_br(simulacao.operacao_em)}?\n\n"
                "Cada um volta da quarentena para a pasta de onde saiu. Nada é substituído."
            )
        else:
            texto = (
                f"Pôr de volta {numero(simulacao.a_restaurar)} originais da operação de "
                f"{_data_br(simulacao.operacao_em)} no lugar de antes?\n\n"
                "Cada um volta da quarentena para a pasta de onde saiu. Nada é substituído."
            )
        if simulacao.a_recriar:
            texto += (
                f"\n\n{numero(simulacao.a_recriar)} não estão mais na quarentena: serão "
                "recriados a partir da cópia conferida (SHA-256)."
            )
        if not self.confirmar("Desfazer", texto):
            self._status("Nada foi desfeito.")
            return
        destino, operacao = simulacao.destino, simulacao.operacao
        self._iniciar(
            Tarefa(
                "restauração",
                "Restaurando",
                lambda controle, avisar: mover.desfazer(
                    destino, operacao=operacao, cancelar=controle, ao_progredir=avisar
                ),
                mover.formatar_desfazer,
                lambda resultado: bool(resultado.falhas),
                sem_ganho=True,
            ),
            "Pondo os originais de volta ...",
            limpar=False,
        )

    def abrir_biblioteca(self) -> None:
        destino = self.var_destino.get().strip()
        if not destino or not Path(destino).is_dir():
            self._status("A biblioteca ainda não existe: ela é criada no passo 1.")
            return
        try:
            self.abrir_pasta(Path(destino))
        except OSError as e:
            self._status(f"Não consegui abrir a biblioteca: {e}", erro=True)
            return
        self._status("Biblioteca aberta no Explorer.")

    def abrir_quarentena(self) -> None:
        try:
            bases = []
            for registro in self._registros():
                bases += [b for b in mover.pastas_da_quarentena(registro) if b not in bases]
        except Exception as e:
            self._status(f"Não consegui ler o manifesto: {e}", erro=True)
            return
        if not bases:
            self._status("A quarentena está vazia: nada foi para lá ainda.")
            return
        try:
            for base in bases:
                self.abrir_pasta(base)
        except OSError as e:
            self._status(f"Não consegui abrir a quarentena: {e}", erro=True)
            return
        self._status("Quarentena aberta no Explorer.")

    def abrir_pasta(self, pasta: Path) -> None:
        os.startfile(pasta)  # Windows: abre no Explorer

    def ver_relatorio(self) -> None:
        """Passo 2: gera o relatório (é rápido: só lê o manifesto) e abre no navegador."""
        if self._trabalhando():
            return
        destino = self.var_destino.get().strip()
        if not destino:
            self._status("Escolha a pasta da biblioteca organizada.", erro=True)
            return
        try:
            arquivo_html, _ = relatorio.gerar(Path(destino))
            linhas = relatorio.resumo(Path(destino))
        except relatorio.SemVerificacao as e:
            self._status(str(e), erro=True)
            return
        except Exception as e:
            self._status(f"Não consegui gerar o relatório: {e}", erro=True)
            return
        self._escrever(["", *linhas])
        try:
            self.abrir_relatorio(arquivo_html)
        except OSError:
            self._status(f"Relatório gerado, mas não abriu sozinho: abra {arquivo_html}", erro=True)
            return
        self._status("Relatório aberto no navegador.")

    def abrir_relatorio(self, arquivo: Path) -> None:
        relatorio.abrir(arquivo)

    def _iniciar(self, tarefa: Tarefa, primeira_linha: str, limpar: bool = True) -> None:
        self.tarefa = tarefa
        self.controle = Controle()
        self.barra.configure(value=0)
        self.var_restante.set("")
        self.var_uso.set(SEM_GANHO if tarefa.sem_ganho else "")
        self._ocupado(True)
        self._escrever([primeira_linha] if limpar else ["", primeira_linha], limpar=limpar)
        self._status(f"{tarefa.verbo}...")
        self.trabalho = threading.Thread(target=self._rodar, args=(tarefa,), daemon=True)
        self.trabalho.start()
        self.raiz.after(INTERVALO_MS, self._ler_fila)

    def _rodar(self, tarefa: Tarefa) -> None:
        try:
            resultado = tarefa.executar(self.controle, lambda p: self.fila.put(("progresso", p)))
            self.fila.put(("fim", resultado))
        except Cancelado:
            self.fila.put(("cancelado", None))
        except Exception as e:  # o erro aparece na janela em vez de sumir com a thread
            conhecidos = (
                conferencia.SemVerificacao,
                organizacao.SemConferencia,
                organizacao.SemEspaco,
                organizacao.RodadaNova,
                extracao.ErroDeGravacao,
                partes.ParteInvalida,
                rearrumacao.SemBiblioteca,
                mover.SemBiblioteca,
                mover.NadaParaDesfazer,
            )
            texto = str(e) if isinstance(e, conhecidos) else f"{type(e).__name__}: {e}"
            self.fila.put(("erro", texto))

    def _ler_fila(self) -> None:
        ultimo_progresso = None
        while True:
            try:
                tipo, dado = self.fila.get_nowait()
            except queue.Empty:
                break
            if tipo == "progresso":
                passo = isinstance(dado, inventario.Progresso)
                if passo and dado.feitos == 0 and dado.itens == 0:
                    self._escrever([f"[{dado.indice}/{dado.total}] {dado.nome}"])
                ultimo_progresso = dado
            elif tipo == "na_tela":
                funcao, resposta = dado
                resposta.put(funcao())  # a pergunta é feita aqui, na janela
            elif tipo == "faltaparte":
                self._avisar_parte_desligada(dado)
            elif tipo == "fim":
                tarefa = self.tarefa
                self._terminar()
                linhas = tarefa.resumo(dado)
                if linhas:
                    self._escrever(["", *linhas])
                self.atualizar_estado_sem_resumo()
                self._status(
                    f"{tarefa.nome.capitalize()} concluída.", erro=tarefa.tem_problemas(dado)
                )
                self.barra.configure(value=1000)
                self.var_restante.set("")
                if tarefa.depois is not None and not tarefa.tem_problemas(dado):
                    tarefa.depois(dado)
                return
            elif tipo == "cancelado":
                nome = self.tarefa.nome
                self._terminar()
                self._escrever(
                    [
                        "Parado. O que já terminou ficou guardado no manifesto; a próxima "
                        f"{nome} continua dali."
                    ]
                )
                self._status(f"{nome.capitalize()} parada.")
                self.var_restante.set("")
                return
            elif tipo == "erro":
                nome = self.tarefa.nome
                self._terminar()
                self._escrever([f"Erro: {dado}"])
                self._status(f"A {nome} falhou: {dado}", erro=True)
                return
        self._mostrar_uso()
        if ultimo_progresso is not None and not self.controle.pausado and not self.controle.parado:
            self._mostrar_progresso(ultimo_progresso)
        self.raiz.after(INTERVALO_MS, self._ler_fila)

    def _avisar_parte_desligada(self, faltando: list[partes.Parte]) -> None:
        """O passo já se pausou: o botão vira "Continuar" (depois de ligar o disco)."""
        texto = (
            "Falta ligar parte da biblioteca: "
            + "; ".join(partes.descrever(p) for p in faltando)
            + ". Ligue o disco e clique em Continuar, ou em Parar (o que já foi feito fica)."
        )
        self.botao_pausar.configure(text="Continuar")
        self._escrever(["", texto])
        self._status(texto, erro=True)

    def _terminar(self) -> None:
        if self.trabalho is not None:
            self.trabalho.join(timeout=5)
        self.trabalho = None
        self.tarefa = None
        self.potencia = None
        self.var_uso.set("")
        self._ocupado(False)

    def fechar(self) -> None:
        if self._trabalhando():
            nome = self.tarefa.nome if self.tarefa else "verificação"
            parar = messagebox.askyesno(
                f"Parar a {nome}?",
                f"A {nome} ainda está rodando. Parar agora?\n\n"
                f"O que já terminou fica guardado e a próxima {nome} continua dali.",
            )
            if not parar:
                return
            self.controle.parar()  # acorda o trabalho se estiver pausado
            self.trabalho.join(timeout=10)
        self.raiz.destroy()


def _nitidez_no_windows() -> None:
    """Evita a janela borrada em telas com escala (125%, 150%) no Windows."""
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def main() -> int:
    _nitidez_no_windows()
    raiz = tk.Tk()
    Janela(raiz)
    raiz.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
