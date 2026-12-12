"""A janela "Onde salvar" (F-05, Etapa 5, `docs/escopo-passos.md`).

Mostra o espaço de que o passo 1 precisa e a lista de discos internos e externos (USB) com o livre
de cada um e se "cabe tudo", "cabe parte" ou "não cabe". A pessoa escolhe o disco e a pasta
(sugestão: `<disco>\\Fotos organizadas`). Serve para duas horas: antes de começar e quando o disco
enche no meio ("Disco C: cheio"), com "Parar aqui". A regra das partes é de `partes.py`; aqui só
fica a tela.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from backup_fotos import inventario, partes


class JanelaDiscos(tk.Toplevel):
    def __init__(
        self,
        mestre: tk.Misc,
        *,
        titulo: str,
        texto: str,
        necessario: int,
        discos: list[partes.Disco],
        preferida: Path | None = None,
        atual: Path | None = None,
        aviso: str = "",
        rotulo_ok: str = "Usar este disco",
        rotulo_parar: str = "Cancelar",
        permitir_mesma: bool = False,
    ) -> None:
        super().__init__(mestre)
        self.title(titulo)
        self.minsize(640, 420)
        self.resultado: Path | None = None
        self.discos = discos
        self.necessario = necessario
        self.atual = atual
        self.var_pasta = tk.StringVar()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        ttk.Label(self, text=texto, wraplength=600, justify="left").grid(
            row=0, column=0, sticky="ew", padx=12, pady=(12, 4)
        )
        if aviso:
            ttk.Label(self, text=aviso, wraplength=600, foreground="#b00020").grid(
                row=1, column=0, sticky="ew", padx=12, pady=(0, 4)
            )
        quadro = ttk.Frame(self)
        quadro.grid(row=2, column=0, sticky="nsew", padx=12, pady=4)
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(0, weight=1)
        self.lista = ttk.Treeview(
            quadro,
            columns=("disco", "tipo", "livre", "cabe"),
            show="headings",
            height=6,
            selectmode="browse",
        )
        for chave, nome, largura in (
            ("disco", "Disco", 240),
            ("tipo", "Tipo", 110),
            ("livre", "Livre", 90),
            ("cabe", f"Precisa de {inventario.tamanho_legivel(necessario)}", 150),
        ):
            self.lista.heading(chave, text=nome)
            self.lista.column(chave, width=largura, anchor="w")
        self.lista.grid(row=0, column=0, sticky="nsew")
        for indice, linha in enumerate(partes.linhas_dos_discos(discos, necessario)):
            self.lista.insert("", "end", iid=str(indice), values=linha)
        self.lista.bind("<<TreeviewSelect>>", self._escolheu_disco)
        if not discos:
            ttk.Label(
                quadro, text="Nenhum disco encontrado. Escolha a pasta à mão.", foreground="#555"
            ).grid(row=1, column=0, sticky="w", pady=4)

        pasta = ttk.Frame(self)
        pasta.grid(row=3, column=0, sticky="ew", padx=12, pady=4)
        pasta.columnconfigure(1, weight=1)
        ttk.Label(pasta, text="Pasta:").grid(row=0, column=0, padx=(0, 6))
        ttk.Entry(pasta, textvariable=self.var_pasta).grid(row=0, column=1, sticky="ew")
        ttk.Button(pasta, text="Escolher outra pasta...", command=self._outra_pasta).grid(
            row=0, column=2, padx=(6, 0)
        )

        botoes = ttk.Frame(self)
        botoes.grid(row=4, column=0, sticky="e", padx=12, pady=(4, 12))
        self.botao_ok = ttk.Button(botoes, text=rotulo_ok, command=self.usar)
        self.botao_ok.grid(row=0, column=0, padx=4)
        if permitir_mesma and atual is not None:
            ttk.Button(
                botoes, text="Liberei espaço: continuar aqui", command=self.continuar_aqui
            ).grid(row=0, column=1, padx=4)
        ttk.Button(botoes, text=rotulo_parar, command=self.parar).grid(row=0, column=2, padx=4)

        self.protocol("WM_DELETE_WINDOW", self.parar)
        self.transient(mestre)
        self._preselecionar(preferida)
        self.grab_set()

    # ---------- escolha ----------

    def _preselecionar(self, preferida: Path | None) -> None:
        if not self.discos:
            if preferida is not None:
                self.var_pasta.set(str(preferida))
            return
        alvo = partes.disco_de(preferida, self.discos) if preferida is not None else None
        if alvo is None:
            alvo = max(self.discos, key=lambda d: d.livre)
        indice = str(self.discos.index(alvo))
        self.lista.selection_set(indice)
        self.lista.see(indice)
        if preferida is not None and partes.disco_de(preferida, [alvo]) is not None:
            self.var_pasta.set(str(preferida))  # a pasta que a pessoa já tinha escolhido

    def _disco_selecionado(self) -> partes.Disco | None:
        marcado = self.lista.selection()
        return self.discos[int(marcado[0])] if marcado else None

    def _escolheu_disco(self, _evento=None) -> None:
        disco = self._disco_selecionado()
        if disco is not None:
            self.var_pasta.set(str(partes.pasta_inicial(disco, self.atual)))

    def _outra_pasta(self) -> None:
        inicial = self.var_pasta.get() or None
        escolhida = filedialog.askdirectory(parent=self, initialdir=inicial, mustexist=False)
        if escolhida:
            self.var_pasta.set(str(Path(escolhida)))

    # ---------- respostas ----------

    def usar(self) -> None:
        texto = self.var_pasta.get().strip()
        if not texto:
            messagebox.showwarning("Onde salvar", "Escolha o disco ou a pasta.", parent=self)
            return
        pasta = Path(texto)
        disco = partes.disco_de(pasta, self.discos)
        if disco is not None and partes.situacao(disco.livre, self.necessario) == "nada":
            messagebox.showwarning(
                "Onde salvar",
                f"O disco {disco.nome} está sem espaço (é preciso deixar 1 GiB de folga). "
                "Escolha outro disco.",
                parent=self,
            )
            return
        self.resultado = pasta
        self.destroy()

    def continuar_aqui(self) -> None:
        self.resultado = self.atual
        self.destroy()

    def parar(self) -> None:
        self.resultado = None
        self.destroy()


def escolher_disco(mestre: tk.Misc, **argumentos) -> Path | None:
    """Abre a janela e espera a resposta: a pasta escolhida, ou None (cancelou / parar aqui)."""
    janela = JanelaDiscos(mestre, **argumentos)
    mestre.wait_window(janela)
    return janela.resultado
