"""F-10, Etapa 4: a janela de escolha da busca de repetidos (`docs/escopo-duplicados.md`).

Árvore dos discos com quadradinhos, filtros e tipos de busca. Só monta o `duplicados.Pedido`; quem
roda a busca (com barra, pausa e parada) é a janela principal, e a regra é de `duplicados.py`.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from tkinter import ttk

from backup_fotos import duplicados, nucleos

VAZIA, MARCADA, DENTRO, PARCIAL = "vazia", "marcada", "dentro", "parcial"
QUADRADOS = {VAZIA: "☐", MARCADA: "☑", DENTRO: "☑", PARCIAL: "▣"}
NOMES_DAS_MIDIAS = (
    (duplicados.AMBOS, "Fotos e vídeos"),
    (duplicados.FOTOS, "Só fotos"),
    (duplicados.VIDEOS, "Só vídeos"),
)
RIGORES = {"Estrita (quase iguais)": "estrita", "Média": "media", "Solta": "solta"}
_ESPERA = "?espera"  # filho de mentira: faz a setinha aparecer antes de ler a pasta
AVISO_DEMORA = (
    "Atenção: régua solta com “girada ou espelhada” pode demorar muito em pastas com muitas fotos."
)


class Selecao:
    """As pastas marcadas. Marcar uma pasta inclui tudo o que está dentro dela."""

    def __init__(self) -> None:
        self.marcadas: set[Path] = set()

    def estado(self, pasta: Path) -> str:
        if pasta in self.marcadas:
            return MARCADA
        if any(p in self.marcadas for p in pasta.parents):
            return DENTRO
        if any(pasta in m.parents for m in self.marcadas):
            return PARCIAL
        return VAZIA

    def alternar(self, pasta: Path) -> bool:
        """Marca ou desmarca; False se ela já está incluída por uma pasta de cima."""
        estado = self.estado(pasta)
        if estado == DENTRO:
            return False
        if estado == MARCADA:
            self.marcadas.discard(pasta)
        else:
            self.marcadas = {m for m in self.marcadas if pasta not in m.parents}
            self.marcadas.add(pasta)
        return True


def ler_data(texto: str) -> date | None:
    texto = texto.strip()
    if not texto:
        return None
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except ValueError:
        raise ValueError(f"Data inválida: {texto} (use dia/mês/ano, ex.: 31/12/2020).") from None


class JanelaBusca(tk.Toplevel):
    def __init__(
        self,
        pai: tk.Misc,
        biblioteca: Path | None,
        procurar: Callable[[duplicados.Pedido, Path | None], bool],
        ultima: tuple[int, str] | None = None,
        continuar: Callable[[int, Path | None], bool] | None = None,
        var_potencia: tk.StringVar | None = None,
    ) -> None:
        super().__init__(pai)
        self.var_potencia = var_potencia
        self.var_demora = tk.StringVar()
        self.ultima = ultima
        self.continuar = continuar
        self.botao_continuar: ttk.Button | None = None
        self.biblioteca = biblioteca
        self.procurar = procurar
        self.selecao = Selecao()
        self.pastas_dos_itens: dict[str, Path] = {}

        self.var_tamanho = tk.StringVar(value=str(duplicados.TAMANHO_MINIMO // 1024))
        self.var_midia = tk.StringVar(value=duplicados.AMBOS)
        self.var_entre_pastas = tk.BooleanVar(value=False)
        self.var_inicio = tk.StringVar()
        self.var_fim = tk.StringVar()
        self.var_tipos = {
            t: tk.BooleanVar(value=t == duplicados.IDENTICO) for t in duplicados.TIPOS
        }
        self.var_rigor = tk.StringVar(value=next(iter(RIGORES)))
        self.var_girada = tk.BooleanVar(value=False)
        self.var_marcadas = tk.StringVar()
        self.var_aviso = tk.StringVar()

        self.title("Procurar duplicados")
        self.minsize(780, 520)
        self.transient(pai)
        self._montar()
        self._carregar_raizes()
        self._redesenhar()

    # ---------- montagem ----------

    def _montar(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        pastas = ttk.LabelFrame(self, text="1. Onde procurar", padding=6)
        pastas.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(10, 4), pady=(10, 4))
        pastas.columnconfigure(0, weight=1)
        pastas.rowconfigure(1, weight=1)
        ttk.Label(pastas, text="Clique no nome da pasta para marcar; a setinha abre a pasta.").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        self.arvore = ttk.Treeview(pastas, show="tree", selectmode="browse", height=16)
        self.arvore.column("#0", width=380, stretch=True)
        self.arvore.grid(row=1, column=0, sticky="nsew")
        rolagem = ttk.Scrollbar(pastas, command=self.arvore.yview)
        rolagem.grid(row=1, column=1, sticky="ns")
        self.arvore.configure(yscrollcommand=rolagem.set)
        self.arvore.bind("<<TreeviewOpen>>", lambda e: self.abrir(self.arvore.focus()))
        self.arvore.bind("<Button-1>", self._clique)
        self.arvore.bind("<space>", lambda e: self.alternar(self.arvore.focus()))
        ttk.Label(pastas, textvariable=self.var_marcadas, wraplength=400).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )

        tipos = ttk.LabelFrame(self, text="2. O que é repetido", padding=6)
        tipos.grid(row=0, column=1, sticky="new", padx=(4, 10), pady=(10, 4))
        textos = {
            duplicados.IDENTICO: "Idêntico (mesmo conteúdo)",
            duplicados.PARECIDA: "Parecida (outro tamanho ou formato; só fotos)",
            duplicados.RAPIDA: "Rápida (mesmo nome e tamanho, sem abrir)",
            duplicados.MESMA_HORA: "Mesma hora de captura (mesmo segundo)",
        }
        for tipo in duplicados.TIPOS:
            ttk.Checkbutton(tipos, text=textos[tipo], variable=self.var_tipos[tipo]).pack(
                anchor="w"
            )
        rigor = ttk.Frame(tipos)
        rigor.pack(anchor="w", padx=(20, 0), pady=(4, 0))
        ttk.Label(rigor, text="Rigor da parecida:").pack(side="left")
        ttk.Combobox(
            rigor, textvariable=self.var_rigor, values=list(RIGORES), state="readonly", width=22
        ).pack(side="left", padx=4)
        ttk.Checkbutton(
            tipos, text="Parecida: achar também girada ou espelhada", variable=self.var_girada
        ).pack(anchor="w", padx=(20, 0))
        ttk.Label(tipos, textvariable=self.var_demora, foreground="#8a5a00", wraplength=320).pack(
            anchor="w", padx=(20, 0)
        )
        for var in (self.var_tipos[duplicados.PARECIDA], self.var_rigor, self.var_girada):
            var.trace_add("write", lambda *_: self._avisar_demora())
        if self.var_potencia is not None:
            potencia = ttk.Frame(tipos)
            potencia.pack(anchor="w", pady=(6, 0))
            ttk.Label(potencia, text="Potência:").pack(side="left")
            ttk.Combobox(
                potencia,
                textvariable=self.var_potencia,
                values=list(nucleos.NOMES.values()),
                state="readonly",
                width=12,
            ).pack(side="left", padx=4)

        filtros = ttk.LabelFrame(self, text="3. Filtros", padding=6)
        filtros.grid(row=1, column=1, sticky="new", padx=(4, 10), pady=4)
        ttk.Label(filtros, text="Ignorar menores que (KB):").grid(row=0, column=0, sticky="w")
        ttk.Entry(filtros, textvariable=self.var_tamanho, width=12).grid(
            row=0, column=1, sticky="w"
        )
        for linha, (valor, nome) in enumerate(NOMES_DAS_MIDIAS, start=1):
            ttk.Radiobutton(filtros, text=nome, value=valor, variable=self.var_midia).grid(
                row=linha, column=0, columnspan=2, sticky="w"
            )
        ttk.Checkbutton(
            filtros, text="Só repetidos entre pastas diferentes", variable=self.var_entre_pastas
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        for linha, (texto, var) in enumerate(
            (("Data de (dd/mm/aaaa):", self.var_inicio), ("até:", self.var_fim)), start=5
        ):
            ttk.Label(filtros, text=texto).grid(row=linha, column=0, sticky="w")
            ttk.Entry(filtros, textvariable=var, width=12).grid(row=linha, column=1, sticky="w")

        registro = (
            f"A busca fica guardada na biblioteca ({self.biblioteca})."
            if self.biblioteca
            else "Sem biblioteca: a busca fica guardada na sua pasta de usuário."
        )
        rodape = ttk.Frame(self, padding=(10, 4, 10, 10))
        rodape.grid(row=2, column=0, columnspan=2, sticky="ew")
        rodape.columnconfigure(0, weight=1)
        aviso = " Esta busca só lê: nenhum arquivo é movido nem apagado."
        ttk.Label(rodape, text=registro + aviso, wraplength=520).grid(row=0, column=0, sticky="w")
        ttk.Label(rodape, textvariable=self.var_aviso, foreground="#b00020", wraplength=520).grid(
            row=1, column=0, sticky="w"
        )
        self.botao_procurar = ttk.Button(rodape, text="Procurar", command=self.confirmar_busca)
        self.botao_procurar.grid(row=0, column=1, rowspan=2, padx=4)
        ttk.Button(rodape, text="Fechar", command=self.destroy).grid(row=0, column=2, rowspan=2)
        if self.ultima is not None and self.continuar is not None:
            self.botao_continuar = ttk.Button(
                rodape,
                text=f"Continuar a revisão de {self.ultima[1]}",
                command=self.continuar_revisao,
            )
            self.botao_continuar.grid(row=2, column=0, sticky="w", pady=(6, 0))

    def _avisar_demora(self) -> None:
        demora = (
            self.var_tipos[duplicados.PARECIDA].get()
            and self.var_girada.get()
            and RIGORES[self.var_rigor.get()] == "solta"
        )
        self.var_demora.set(AVISO_DEMORA if demora else "")

    # ---------- árvore ----------

    def _carregar_raizes(self) -> None:
        if self.biblioteca is not None:
            self._inserir("", self.biblioteca, f"Biblioteca organizada ({self.biblioteca})")
        for disco in duplicados.discos():
            self._inserir("", disco, str(disco))

    def _inserir(self, pai: str, pasta: Path, nome: str) -> None:
        item = self.arvore.insert(pai, tk.END, text=nome)
        self.pastas_dos_itens[item] = pasta
        self.arvore.insert(item, tk.END, iid=item + _ESPERA)

    def abrir(self, item: str) -> None:
        """Lê as subpastas na primeira vez que a pasta é aberta."""
        if not item or not self.arvore.exists(item + _ESPERA):
            return
        self.arvore.delete(item + _ESPERA)
        for pasta in duplicados.subpastas(self.pastas_dos_itens[item]):
            self._inserir(item, pasta, pasta.name)
        self._redesenhar()

    def _clique(self, evento) -> str | None:
        item = self.arvore.identify_row(evento.y)
        if not item or "indicator" in self.arvore.identify_element(evento.x, evento.y):
            return None  # a setinha só abre
        self.arvore.focus(item)
        self.arvore.selection_set(item)
        self.alternar(item)
        return "break"

    def alternar(self, item: str) -> None:
        if item not in self.pastas_dos_itens:
            return
        if self.selecao.alternar(self.pastas_dos_itens[item]):
            self.var_aviso.set("")
        else:
            self.var_aviso.set("Essa pasta já está incluída: a pasta de cima está marcada.")
        self._redesenhar()

    def _redesenhar(self) -> None:
        for item, pasta in self.pastas_dos_itens.items():
            texto = self.arvore.item(item, "text")
            if texto[:2].strip() in QUADRADOS.values():
                texto = texto[2:]
            quadrado = QUADRADOS[self.selecao.estado(pasta)]
            self.arvore.item(item, text=f"{quadrado} {texto}")
        marcadas = sorted(str(p) for p in self.selecao.marcadas)
        self.var_marcadas.set(
            "Marcadas: " + "; ".join(marcadas) if marcadas else "Nenhuma pasta marcada."
        )

    def continuar_revisao(self) -> None:
        if self.continuar(self.ultima[0], self.biblioteca):
            self.destroy()
        else:
            self.var_aviso.set("Espere o trabalho atual terminar para revisar.")

    # ---------- procurar ----------

    def pedido(self) -> duplicados.Pedido:
        """O pedido com o que está marcado na tela (`ValueError` com o motivo se faltar algo)."""
        tamanho = self.var_tamanho.get().strip() or "0"
        if not tamanho.isdecimal():
            raise ValueError("O tamanho mínimo deve ser um número inteiro de KB.")
        pedido = duplicados.Pedido(
            pastas=sorted(self.selecao.marcadas),
            tipos=tuple(t for t in duplicados.TIPOS if self.var_tipos[t].get()),
            tamanho_minimo=int(tamanho) * 1024,
            midia=self.var_midia.get(),
            so_entre_pastas=self.var_entre_pastas.get(),
            inicio=ler_data(self.var_inicio.get()),
            fim=ler_data(self.var_fim.get()),
            rigor=RIGORES[self.var_rigor.get()],
            girada=self.var_girada.get(),
        )
        pedido.validar()
        return pedido

    def confirmar_busca(self) -> None:
        try:
            pedido = self.pedido()
        except ValueError as e:
            self.var_aviso.set(str(e))
            return
        if self.procurar(pedido, self.biblioteca):
            self.destroy()
        else:
            self.var_aviso.set("Espere o trabalho atual terminar para procurar.")
