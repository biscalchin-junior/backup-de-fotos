"""F-25: a janela "Juntar e organizar pastas" (`docs/escopo-juntar-pastas.md`).

Escolher as pastas de origem, o destino e a forma; "Ver o que vai acontecer" lê tudo (não grava
nada) e mostra quantos arquivos e quanto espaço; "Juntar agora" só grava depois da confirmação. No
fim, pergunta se os originais vão para a quarentena (padrão "Não"). A regra é de `juntar.py`; aqui
só ficam a tela e a linha de execução em segundo plano.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from backup_fotos import inventario, juntar, manifesto, mover, nucleos
from backup_fotos.controle import Cancelado, Controle

INTERVALO_MS = 100


class JanelaJuntar(tk.Toplevel):
    def __init__(
        self,
        mestre: tk.Misc,
        nivel: Callable[[], str],
        abrir_pasta: Callable[[Path], None],
        destino: str = "",
    ) -> None:
        super().__init__(mestre)
        self.title("Juntar e organizar pastas")
        self.minsize(720, 640)
        self.nivel = nivel
        self.abrir_pasta = abrir_pasta
        self.fila: queue.Queue = queue.Queue()
        self.controle = Controle()
        self.trabalho: threading.Thread | None = None
        self.analise: juntar.Analise | None = None
        self.resultado: juntar.Resultado | None = None
        self.potencia: nucleos.Potencia | None = None
        self.var_destino = tk.StringVar(value=destino)
        self.var_forma = tk.StringVar(value=juntar.ANO_MES)
        self.var_separar = tk.BooleanVar(value=False)
        self.var_voltar = tk.BooleanVar(value=False)
        self.var_status = tk.StringVar(value="Escolha as pastas e o destino.")
        self._montar()
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self.after(INTERVALO_MS, self._ler_fila)
        self._atualizar_botoes()

    # ---------- montagem ----------

    def _montar(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)

        origem = ttk.LabelFrame(self, text="1. De onde juntar (quantas pastas quiser)", padding=8)
        origem.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        origem.columnconfigure(0, weight=1)
        self.lista = tk.Listbox(origem, height=4, selectmode="extended")
        self.lista.grid(row=0, column=0, rowspan=2, sticky="ew")
        self.botao_adicionar = ttk.Button(origem, text="Adicionar...", command=self.adicionar)
        self.botao_adicionar.grid(row=0, column=1, padx=(8, 0), sticky="n")
        self.botao_tirar = ttk.Button(origem, text="Tirar da lista", command=self.tirar)
        self.botao_tirar.grid(row=1, column=1, padx=(8, 0), sticky="n", pady=(4, 0))

        destino = ttk.LabelFrame(self, text="2. Para onde juntar", padding=8)
        destino.grid(row=1, column=0, sticky="ew", padx=10, pady=4)
        destino.columnconfigure(0, weight=1)
        ttk.Entry(destino, textvariable=self.var_destino).grid(row=0, column=0, sticky="ew")
        self.botao_destino = ttk.Button(destino, text="Escolher...", command=self.escolher_destino)
        self.botao_destino.grid(row=0, column=1, padx=(8, 0))

        forma = ttk.LabelFrame(self, text="3. Como organizar", padding=8)
        forma.grid(row=2, column=0, sticky="ew", padx=10, pady=4)
        self.radios = []
        for linha, nome in enumerate(juntar.FORMAS):
            radio = ttk.Radiobutton(
                forma,
                text=juntar.NOMES_DAS_FORMAS[nome],
                value=nome,
                variable=self.var_forma,
                command=self._mudou_pedido,
            )
            radio.grid(row=linha, column=0, sticky="w")
            self.radios.append(radio)
        self.check_separar = ttk.Checkbutton(
            forma,
            text="Separar fotos e vídeos (pastas “Fotos” e “Vídeos”)",
            variable=self.var_separar,
            command=self._mudou_pedido,
        )
        self.check_separar.grid(row=len(juntar.FORMAS), column=0, sticky="w", pady=(4, 0))
        ttk.Label(
            forma,
            text="Destino que já existe mantém a forma dele, para não misturar.",
            foreground="#555555",
        ).grid(row=len(juntar.FORMAS) + 1, column=0, sticky="w")

        acoes = ttk.Frame(self)
        acoes.grid(row=3, column=0, sticky="ew", padx=10, pady=4)
        self.botao_ver = ttk.Button(
            acoes, text="Ver o que vai acontecer", width=26, command=self.ver
        )
        self.botao_ver.pack(side="left")
        self.botao_juntar = ttk.Button(acoes, text="Juntar agora", width=16, command=self.confirmar)
        self.botao_juntar.pack(side="left", padx=(8, 0))
        ttk.Label(acoes, text="Só grava depois que você confirmar.").pack(side="left", padx=8)

        saida = ttk.LabelFrame(self, text="Resumo", padding=4)
        saida.grid(row=4, column=0, sticky="nsew", padx=10, pady=4)
        saida.columnconfigure(0, weight=1)
        saida.rowconfigure(0, weight=1)
        self.log = tk.Text(saida, height=12, wrap="word", state="disabled")
        self.log.grid(row=0, column=0, sticky="nsew")
        rolagem = ttk.Scrollbar(saida, command=self.log.yview)
        rolagem.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=rolagem.set)
        self.linha_voltar = ttk.Frame(saida)
        self.linha_voltar.grid(row=1, column=0, columnspan=2, sticky="w")
        # só aparece quando há o que trazer de volta
        self.check_voltar = ttk.Checkbutton(
            self.linha_voltar,
            text="Trazer de volta o que eu retirei do destino",
            variable=self.var_voltar,
            command=self._mostrar_analise,
        )

        andamento = ttk.Frame(self)
        andamento.grid(row=5, column=0, sticky="ew", padx=10, pady=(4, 0))
        andamento.columnconfigure(0, weight=1)
        self.barra = ttk.Progressbar(andamento, mode="determinate", maximum=1000)
        self.barra.grid(row=0, column=0, sticky="ew")
        self.botao_pausar = ttk.Button(
            andamento, text="Pausar", width=10, command=self.pausar_ou_continuar
        )
        self.botao_pausar.grid(row=0, column=1, padx=(8, 0))
        self.botao_parar = ttk.Button(andamento, text="Parar", width=10, command=self.parar)
        self.botao_parar.grid(row=0, column=2, padx=(4, 0))
        ttk.Label(self, textvariable=self.var_status, anchor="w", wraplength=700).grid(
            row=6, column=0, sticky="ew", padx=10
        )

        rodape = ttk.Frame(self)
        rodape.grid(row=7, column=0, sticky="ew", padx=10, pady=(4, 10))
        self.botao_abrir = ttk.Button(
            rodape, text="Abrir o destino", width=18, command=self.abrir_destino
        )
        self.botao_abrir.pack(side="left")
        self.botao_desfazer = ttk.Button(
            rodape, text="Desfazer a quarentena", width=22, command=self.desfazer
        )
        self.botao_desfazer.pack(side="left", padx=(8, 0))

    # ---------- o que a pessoa escolheu ----------

    def origens(self) -> list[Path]:
        return [Path(p) for p in self.lista.get(0, tk.END)]

    def pedido(self) -> juntar.Pedido:
        texto = self.var_destino.get().strip()
        if not texto:
            raise ValueError("Escolha a pasta de destino.")
        return juntar.Pedido(
            self.origens(), Path(texto), self.var_forma.get(), self.var_separar.get()
        )

    def adicionar(self) -> None:
        pasta = filedialog.askdirectory(parent=self, title="Pasta de origem")
        if pasta and pasta not in self.lista.get(0, tk.END):
            self.lista.insert(tk.END, str(Path(pasta)))
            self._mudou_pedido()

    def tirar(self) -> None:
        for indice in reversed(self.lista.curselection()):
            self.lista.delete(indice)
        self._mudou_pedido()

    def escolher_destino(self) -> None:
        pasta = filedialog.askdirectory(parent=self, title="Pasta de destino")
        if pasta:
            self.var_destino.set(str(Path(pasta)))
            self._mudou_pedido()

    def _mudou_pedido(self) -> None:
        """Mexeu na escolha: a conta que estava na tela não vale mais."""
        if not self._trabalhando():
            self.analise = None
            self.resultado = None
        self._atualizar_botoes()

    # ---------- botões ----------

    def _trabalhando(self) -> bool:
        return self.trabalho is not None and self.trabalho.is_alive()

    def _estado(self, widget: ttk.Widget, ligado: bool) -> None:
        widget.state(["!disabled"] if ligado else ["disabled"])

    def _atualizar_botoes(self) -> None:
        livre = not self._trabalhando()
        for botao in (
            self.botao_adicionar,
            self.botao_tirar,
            self.botao_destino,
            self.botao_ver,
            self.check_separar,
            *self.radios,
        ):
            self._estado(botao, livre)
        a = self.analise
        pode = bool(
            livre
            and a is not None
            and a.a_copiar(self.var_voltar.get())[0] > 0
            and a.cabe(self.var_voltar.get())
        )
        self._estado(self.botao_juntar, pode)
        for botao in (self.botao_pausar, self.botao_parar):
            self._estado(botao, not livre)
        if livre:
            self.botao_pausar.configure(text="Pausar")
        destino = self.var_destino.get().strip()
        existe = bool(destino) and manifesto.caminho(Path(destino)).is_file()
        self._estado(self.botao_abrir, bool(destino) and Path(destino).is_dir())
        self._estado(self.botao_desfazer, livre and existe and mover.pode_desfazer(Path(destino)))
        # a opção de trazer de volta só aparece quando há o que trazer
        if a is not None and a.retiradas:
            self.check_voltar.pack(anchor="w")
        else:
            self.check_voltar.pack_forget()

    def _escrever(self, linhas: list[str]) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", tk.END)
        self.log.insert(tk.END, "\n".join(linhas))
        self.log.configure(state="disabled")

    def _status(self, texto: str) -> None:
        self.var_status.set(texto)

    # ---------- trabalho em segundo plano ----------

    def _iniciar(self, nome: str, executar: Callable[[], object]) -> None:
        self.controle = Controle()
        self.barra.configure(value=0)

        def rodar() -> None:
            try:
                self.fila.put((nome, executar()))
            except Cancelado:
                self.fila.put(("parado", nome))
            except Exception as e:  # o aviso é para a pessoa, não um erro escondido
                self.fila.put(("erro", f"{type(e).__name__}: {e}" if not str(e) else str(e)))

        self.trabalho = threading.Thread(target=rodar, daemon=True)
        self.trabalho.start()
        self._atualizar_botoes()

    def _avisar(self, progresso: juntar.Progresso) -> None:
        self.fila.put(("progresso", progresso))

    def _ler_fila(self) -> None:
        try:
            while True:
                tipo, dado = self.fila.get_nowait()
                self._tratar(tipo, dado)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(INTERVALO_MS, self._ler_fila)

    def _tratar(self, tipo: str, dado) -> None:
        if tipo == "progresso":
            self._mostrar_progresso(dado)
            return
        if tipo == "encheu":
            self._status(
                f"O disco {dado.disco} está cheio "
                f"(livre: {inventario.tamanho_legivel(dado.livre)}). "
                "Libere espaço e clique em Continuar."
            )
            self.botao_pausar.configure(text="Continuar")
            return
        if self.trabalho is not None:
            self.trabalho.join(timeout=2)
        self.barra.configure(value=0)
        if tipo == "analise":
            self.analise = dado
            self.var_forma.set(dado.forma)
            self.var_separar.set(dado.separar)
            self._mostrar_analise()
            self._status(
                "Conferiu tudo. Veja o resumo e, se estiver certo, clique em Juntar agora."
            )
        elif tipo == "juntado":
            self.resultado = dado
            self._escrever(juntar.formatar_resumo(dado, self.analise))
            self._status("Pronto: as fotos foram juntadas e conferidas.")
            self._atualizar_botoes()
            self._perguntar_quarentena()
            return
        elif tipo == "quarentena":
            self._escrever(
                juntar.formatar_resumo(self.resultado, self.analise, na_quarentena=True)
                + [""]
                + juntar.formatar_quarentena(dado)
            )
            self._status("Pronto: os originais estão na quarentena (dá para desfazer).")
        elif tipo == "desfeito":
            self._escrever(mover.formatar_desfazer(dado))
            self._status("Desfeito: os originais voltaram para o lugar de antes.")
        elif tipo == "parado":
            self._status(
                "Parado. O que já foi copiado está guardado; clique em “Ver o que vai acontecer” "
                "de novo para continuar de onde parou."
            )
            self.analise = None if dado == "analise" else self.analise
        elif tipo == "erro":
            self._status(f"Não deu certo: {dado}")
            self._escrever([f"Não deu certo: {dado}"])
        self._atualizar_botoes()

    def _mostrar_progresso(self, p: juntar.Progresso) -> None:
        numero = inventario.numero
        verbo = {
            "listar": "Listando",
            "ler": "Lendo",
            "copiar": "Copiando",
            "quarentena": "Conferindo e movendo",
        }[p.fase]
        if p.fase == "listar":
            self._status(f"{verbo} pastas: {numero(p.feitos)} fotos e vídeos achados...")
            self.barra.configure(value=0)
            return
        self._status(f"{verbo}: {numero(p.feitos)} de {numero(p.total)}  {Path(p.atual).name}")
        if p.bytes_total:
            self.barra.configure(value=min(1000, 1000 * p.bytes_feitos / p.bytes_total))
        elif p.total:
            self.barra.configure(value=1000 * p.feitos / p.total)

    # ---------- ações ----------

    def ver(self) -> None:
        """Lê tudo e mostra o que vai acontecer (não grava nada)."""
        if self._trabalhando():
            return
        try:
            pedido = self.pedido()
            pedido.validar()
        except ValueError as e:
            self._status(str(e))
            messagebox.showwarning("Juntar pastas", str(e), parent=self)
            return
        self.analise = None
        self.potencia = juntar.potencia(self.nivel())
        self._escrever(["Lendo as pastas..."])
        self._iniciar(
            "analise",
            lambda: juntar.analisar(
                pedido,
                controle=self.controle,
                ao_progredir=self._avisar,
                potencia=self.potencia,
            ),
        )

    def _mostrar_analise(self) -> None:
        if self.analise is not None:
            self._escrever(juntar.formatar_analise(self.analise, self.var_voltar.get()))
        self._atualizar_botoes()

    def confirmar(self) -> None:
        a = self.analise
        if a is None or self._trabalhando():
            return
        voltar = self.var_voltar.get()
        n, nbytes = a.a_copiar(voltar)
        if not messagebox.askyesno(
            "Juntar agora?",
            f"Copiar {inventario.numero(n)} arquivos ({inventario.tamanho_legivel(nbytes)}) para\n"
            f"{a.destino}\n\nCada arquivo é conferido depois de copiado. Os originais não são "
            "mexidos.",
            parent=self,
        ):
            return
        self.potencia = juntar.potencia(self.nivel())
        self._iniciar(
            "juntado",
            lambda: juntar.juntar(
                a,
                voltar,
                controle=self.controle,
                ao_progredir=self._avisar,
                ao_encher=lambda falta: self.fila.put(("encheu", falta)),
            ),
        )

    def _perguntar_quarentena(self) -> None:
        a, r = self.analise, self.resultado
        if a is None or r is None:
            return
        quantos = len(juntar.originais_elegiveis(a, r))
        if not quantos:
            return
        if not messagebox.askyesno(
            "Originais para a quarentena?",
            f"Mandar os {inventario.numero(quantos)} arquivos originais (que já têm cópia "
            "conferida no destino) para a quarentena do mesmo disco?\n\n"
            "Nada é apagado: a quarentena é uma pasta do programa e dá para desfazer. "
            "O padrão é NÃO.",
            default="no",
            parent=self,
        ):
            return
        self.potencia = juntar.potencia(self.nivel())
        self._iniciar(
            "quarentena",
            lambda: juntar.mandar_originais(
                a,
                r,
                controle=self.controle,
                ao_progredir=self._avisar,
                potencia=self.potencia,
            ),
        )

    def desfazer(self) -> None:
        if self._trabalhando():
            return
        destino = Path(self.var_destino.get().strip())
        if not messagebox.askyesno(
            "Desfazer?",
            "Pôr de volta, no lugar de antes, os originais da última vez que foram para a "
            "quarentena?\n\n" + "\n".join(mover.formatar_operacoes(destino)[:3]),
            parent=self,
        ):
            return
        self._iniciar(
            "desfeito",
            lambda: juntar.desfazer(destino, controle=self.controle, ao_progredir=None),
        )

    def pausar_ou_continuar(self) -> None:
        if not self._trabalhando():
            return
        if self.controle.pausado:
            self.controle.retomar()
            self.botao_pausar.configure(text="Pausar")
        else:
            self.controle.pausar()
            self.botao_pausar.configure(text="Continuar")

    def parar(self) -> None:
        if self._trabalhando():
            self.controle.parar()
            self._status("Parando...")

    def abrir_destino(self) -> None:
        destino = Path(self.var_destino.get().strip())
        try:
            self.abrir_pasta(destino)
        except OSError as e:
            self._status(f"Não consegui abrir a pasta: {e}")

    def fechar(self) -> None:
        if self._trabalhando():
            if not messagebox.askyesno(
                "Fechar?",
                "Ainda há trabalho em andamento. Parar e fechar? O que já foi copiado fica "
                "guardado.",
                parent=self,
            ):
                return
            self.controle.parar()
            if self.trabalho is not None:
                self.trabalho.join(timeout=5)
        self.destroy()
