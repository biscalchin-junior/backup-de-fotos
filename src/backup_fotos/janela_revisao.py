"""F-10, Etapa 5: a janela de revisão dos repetidos (`docs/escopo-duplicados.md`).

Lista de grupos e, ao lado, as cópias do grupo em colunas com miniatura. A janela só mostra e chama
`revisao.py` (escolhas, sugestão, pasta preferida, intocáveis, exportar); quem tira para a
quarentena (com barra, simulação e confirmação) é a janela principal, por `tirar.py`.
"""

from __future__ import annotations

import os
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, ttk

from backup_fotos import duplicados, imagens, inventario, revisao

LADO_DA_MINIATURA = 220
MAX_COLUNAS = 24  # grupos enormes: mostrar todas as miniaturas travaria a janela
_VARIANTES_SEM_AVISO = (None, "", "igual")


def miniatura(caminho: Path, lado: int = LADO_DA_MINIATURA):
    """Imagem Pillow reduzida e já de pé (pela marcação do EXIF), ou None se não abrir."""
    try:
        import pillow_heif
        from PIL import Image, ImageOps

        pillow_heif.register_heif_opener()
        with imagens.sem_limite(), Image.open(caminho) as imagem:
            imagem.draft("RGB", (lado * 2, lado * 2))  # JPEG grande abre bem mais rápido
            reduzida = ImageOps.exif_transpose(imagem)
            reduzida.thumbnail((lado, lado))
            return reduzida.convert("RGB")
    except Exception:  # arquivo estragado ou formato que o Pillow não abre: fica o ícone
        return None


def situacao_do_grupo(r: revisao.Revisao, g: revisao.Grupo) -> str:
    saem = r.saem(g)
    if saem:
        return f"{len(saem)} sai(em)"
    if r.decidido(g):
        return "todas ficam"
    return "provável" if g.provavel else "sem escolha"


def detalhes(u: revisao.Unidade) -> list[str]:
    """Linhas de texto debaixo da miniatura de uma cópia."""
    linhas = [u.principal.name, str(u.principal.parent), inventario.tamanho_legivel(u.bytes)]
    if u.largura:
        linhas.append(f"{u.largura}×{u.altura}")
    linhas.append(u.data.strftime("%d/%m/%Y %H:%M") if u.data else "sem data da foto")
    if u.gps:
        linhas.append("com localização (GPS)")
    if u.variante not in _VARIANTES_SEM_AVISO:
        linhas.append(u.variante)
    juntos = [a.caminho.name for a in u.arquivos[1:]]
    if juntos:
        linhas.append("vão juntos: " + ", ".join(juntos))
    return linhas


class JanelaRevisao(tk.Toplevel):
    def __init__(
        self,
        pai: tk.Misc,
        r: revisao.Revisao,
        tirar: Callable[[revisao.Revisao], bool],
    ) -> None:
        super().__init__(pai)
        self.r = r
        self.tirar = tirar
        self.grupo: revisao.Grupo | None = None
        self.itens: dict[str, revisao.Grupo] = {}
        self.marcas: dict[str, tk.BooleanVar] = {}  # chave da unidade -> "esta fica"
        self._imagens: dict[str, object] = {}  # PhotoImage por caminho (o Tk não guarda sozinho)

        self.var_total = tk.StringVar()
        self.var_titulo = tk.StringVar()
        self.var_pastas = tk.StringVar()
        self.var_avisos = tk.StringVar()
        self.var_recado = tk.StringVar()

        self.title("Revisar repetidos")
        self.minsize(1000, 640)
        self.transient(pai)
        self._montar()
        self.atualizar_lista()

    # ---------- montagem ----------

    def _montar(self) -> None:
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        ttk.Label(self, textvariable=self.var_total, padding=(10, 8, 10, 0)).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )

        lista = ttk.LabelFrame(self, text="Grupos (o que mais ocupa primeiro)", padding=6)
        lista.grid(row=1, column=0, sticky="nsew", padx=(10, 4), pady=4)
        lista.rowconfigure(0, weight=1)
        colunas = (("copias", "Cópias", 55), ("tamanho", "Ocupa", 80), ("situacao", "Escolha", 100))
        self.lista = ttk.Treeview(
            lista, columns=[c for c, _, _ in colunas], selectmode="browse", height=20
        )
        self.lista.heading("#0", text="Arquivo")
        self.lista.column("#0", width=170)
        for coluna, titulo, largura in colunas:
            self.lista.heading(coluna, text=titulo)
            self.lista.column(coluna, width=largura, stretch=False)
        self.lista.grid(row=0, column=0, sticky="nsew")
        rolagem = ttk.Scrollbar(lista, command=self.lista.yview)
        rolagem.grid(row=0, column=1, sticky="ns")
        self.lista.configure(yscrollcommand=rolagem.set)
        self.lista.bind("<<TreeviewSelect>>", lambda e: self._escolheu_na_lista())

        direita = ttk.LabelFrame(self, text="Cópias do grupo", padding=6)
        direita.grid(row=1, column=1, sticky="nsew", padx=(4, 10), pady=4)
        direita.columnconfigure(0, weight=1)
        direita.rowconfigure(1, weight=1)
        ttk.Label(direita, textvariable=self.var_titulo).grid(row=0, column=0, sticky="w")
        self.tela = tk.Canvas(direita, highlightthickness=0, width=600, height=420)
        self.tela.grid(row=1, column=0, sticky="nsew")
        horizontal = ttk.Scrollbar(direita, orient="horizontal", command=self.tela.xview)
        horizontal.grid(row=2, column=0, sticky="ew")
        vertical = ttk.Scrollbar(direita, command=self.tela.yview)
        vertical.grid(row=1, column=1, sticky="ns")
        self.tela.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.colunas = ttk.Frame(self.tela)
        self.tela.create_window((0, 0), window=self.colunas, anchor="nw")
        self.colunas.bind(
            "<Configure>", lambda e: self.tela.configure(scrollregion=self.tela.bbox("all"))
        )
        ttk.Label(direita, textvariable=self.var_avisos, foreground="#b00020", wraplength=600).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )
        grupo = ttk.Frame(direita)
        grupo.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        for texto, comando in (
            ("Aceitar a sugestão", self.aceitar_sugestao),
            ("Limpar a escolha", self.limpar_escolha),
            ("Não são repetidas", self.nao_sao_repetidas),
            ("Próximo sem escolha", self.proximo),
        ):
            ttk.Button(grupo, text=texto, command=comando).pack(side="left", padx=(0, 4))

        pastas = ttk.LabelFrame(self, text="Regras para todos os grupos", padding=6)
        pastas.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=4)
        pastas.columnconfigure(0, weight=1)
        ttk.Label(pastas, textvariable=self.var_pastas, wraplength=620).grid(
            row=0, column=0, rowspan=2, sticky="w"
        )
        for coluna, (texto, comando) in enumerate(
            (
                ("Pasta preferida...", self.escolher_preferida),
                ("Pasta intocável...", self.escolher_intocavel),
                ("Limpar regras", self.limpar_regras),
                ("Marcadas como não repetidas...", self.ver_nao_repetidas),
            ),
            start=1,
        ):
            ttk.Button(pastas, text=texto, command=comando).grid(row=0, column=coluna, padx=2)

        rodape = ttk.Frame(self, padding=(10, 4, 10, 10))
        rodape.grid(row=3, column=0, columnspan=2, sticky="ew")
        rodape.columnconfigure(1, weight=1)
        self.botao_aceitar = ttk.Button(
            rodape, text="Aceitar as sugestões dos grupos idênticos", command=self.aceitar_todas
        )
        self.botao_aceitar.grid(row=0, column=0, sticky="w")
        ttk.Label(rodape, textvariable=self.var_recado, wraplength=360).grid(
            row=0, column=1, sticky="w", padx=8
        )
        ttk.Button(rodape, text="Exportar a lista", command=self.exportar).grid(row=0, column=2)
        self.botao_tirar = ttk.Button(
            rodape, text="Mandar para a quarentena...", command=self.mandar
        )
        self.botao_tirar.grid(row=0, column=3, padx=4)
        ttk.Button(rodape, text="Fechar", command=self.destroy).grid(row=0, column=4)

    # ---------- lista de grupos ----------

    def atualizar_lista(self, manter: revisao.Grupo | None = None) -> None:
        r = self.r
        self.lista.delete(*self.lista.get_children())
        self.itens = {}
        for n, g in enumerate(r.grupos):
            self.itens[str(n)] = g
            self.lista.insert("", tk.END, iid=str(n), text=g.sugerida.principal.name)
        self._atualizar_textos()
        escolhido = next((i for i, g in self.itens.items() if g is manter), None)
        if escolhido is None and self.itens:
            escolhido = "0"
        if escolhido is None:
            self.mostrar(None)
        else:
            self.lista.selection_set(escolhido)
            self.lista.see(escolhido)
            self.mostrar(self.itens[escolhido])

    def _atualizar_textos(self) -> None:
        r = self.r
        numero, tamanho = inventario.numero, inventario.tamanho_legivel
        for item, g in self.itens.items():
            self.lista.item(
                item, values=(len(g.unidades), tamanho(g.bytes), situacao_do_grupo(r, g))
            )
        sem = sum(1 for g in r.grupos if not r.decidido(g))
        total = (
            f"{numero(len(r.grupos))} grupo(s), {numero(sem)} sem escolha. "
            f"Espaço que será liberado: {tamanho(r.espaco_liberado)}. "
            "As escolhas ficam guardadas: dá para fechar e continuar depois."
        )
        if r.fora:
            total += f" Fora da revisão (mudaram ou sumiram): {numero(len(r.fora))}."
        self.var_total.set(total)
        regras = []
        if r.preferida:
            regras.append(f"Sempre manter a cópia de: {r.preferida}")
        regras += [f"Intocável (nada sai daqui): {p}" for p in r.intocaveis]
        self.var_pastas.set("\n".join(regras) or "Sem pasta preferida nem intocável.")

    def _escolheu_na_lista(self) -> None:
        selecao = self.lista.selection()
        if selecao:
            g = self.itens.get(selecao[0])
            if g is not None and g is not self.grupo:
                self.mostrar(g)

    # ---------- o grupo ----------

    def mostrar(self, g: revisao.Grupo | None) -> None:
        """Desenha as cópias do grupo lado a lado."""
        self.grupo = g
        for filho in self.colunas.winfo_children():
            filho.destroy()
        self.marcas = {}
        self.tela.xview_moveto(0)
        self.tela.yview_moveto(0)
        if g is None:
            self.var_titulo.set("Nenhum grupo de repetidos para revisar.")
            self.var_avisos.set("")
            return
        tipos = ", ".join(duplicados.NOMES_DOS_TIPOS[t] for t in g.tipos)
        titulo = f"Achado por: {tipos}"
        if g.rigor:
            titulo += f" (rigor {g.rigor})"
        if g.provavel:
            titulo += ". Só nome e tamanho: provável, sem confirmação pelo conteúdo"
        titulo += ". Marque o que FICA; duplo clique na imagem abre o arquivo."
        if len(g.unidades) > MAX_COLUNAS:
            titulo += f" Mostrando {MAX_COLUNAS} de {len(g.unidades)} cópias."
        self.var_titulo.set(titulo)
        for coluna, u in enumerate(g.unidades[:MAX_COLUNAS]):
            self._coluna(g, u, coluna)
        self._atualizar_marcas()

    def _coluna(self, g: revisao.Grupo, u: revisao.Unidade, coluna: int) -> None:
        quadro = ttk.Frame(self.colunas, padding=6, relief="groove", borderwidth=1)
        quadro.grid(row=0, column=coluna, sticky="n", padx=3)
        imagem = self._imagem(u)
        moldura = ttk.Frame(quadro, width=LADO_DA_MINIATURA, height=LADO_DA_MINIATURA)
        moldura.pack()
        moldura.pack_propagate(False)
        if imagem is None:
            video = u.arquivos[0].papel == "video"
            figura = ttk.Label(
                moldura,
                text="▶\nvídeo" if video else "sem miniatura",
                anchor="center",
                justify="center",
                font=("Segoe UI", 20 if video else 11),
            )
        else:
            figura = ttk.Label(moldura, image=imagem, anchor="center")
        figura.pack(expand=True, fill="both")
        figura.bind("<Double-Button-1>", lambda e: self.abrir(u.principal))

        var = tk.BooleanVar()
        self.marcas[u.chave] = var
        caixa = ttk.Checkbutton(
            quadro, text="Esta fica", variable=var, command=lambda: self.marcar(u)
        )
        caixa.pack(anchor="w", pady=(4, 0))
        if self.r.intocavel(u):
            caixa.state(["disabled"])
            ttk.Label(quadro, text="intocável: sempre fica").pack(anchor="w")
        elif u is g.sugerida:
            ttk.Label(quadro, text="★ sugerida para ficar", foreground="#1a4f8b").pack(anchor="w")
        for linha in detalhes(u):
            ttk.Label(quadro, text=linha, wraplength=LADO_DA_MINIATURA).pack(anchor="w")
        ttk.Button(quadro, text="Abrir", command=lambda: self.abrir(u.principal)).pack(
            anchor="w", pady=(4, 0)
        )

    def _imagem(self, u: revisao.Unidade):
        if u.arquivos[0].papel != "foto":
            return None
        if u.chave not in self._imagens:
            from PIL import ImageTk

            reduzida = miniatura(u.principal)
            self._imagens[u.chave] = (
                None if reduzida is None else ImageTk.PhotoImage(reduzida, master=self)
            )
        return self._imagens[u.chave]

    def _atualizar_marcas(self) -> None:
        """Caixas e avisos conforme a escolha guardada (sem escolha: mostra a sugestão)."""
        g, r = self.grupo, self.r
        if g is None:
            return
        escolhido = any(u.chave in r.escolhas for u in g.unidades)
        sugestao = {u.chave for u in r.sugestao_de_saida(g)}
        for u in g.unidades:
            var = self.marcas.get(u.chave)
            if var is not None:
                var.set(escolhido and r.escolhas.get(u.chave) == revisao.FICA)
        saem = r.saem(g) if escolhido else [u for u in g.unidades if u.chave in sugestao]
        avisos = revisao.avisos(g, saem)
        if avisos and not escolhido:
            avisos.insert(0, "Se aceitar a sugestão:")
        self.var_avisos.set("\n".join(avisos))

    def abrir(self, caminho: Path) -> None:
        try:
            os.startfile(caminho)  # Windows: visualizador padrão
        except OSError as e:
            self.var_recado.set(f"Não consegui abrir: {e}")

    # ---------- escolhas ----------

    def _depois_de_escolher(self) -> None:
        self.var_recado.set("")
        self._atualizar_marcas()
        self._atualizar_textos()

    def marcar(self, u: revisao.Unidade) -> None:
        """Clique em "Esta fica". No primeiro clique do grupo, só a clicada fica."""
        g = self.grupo
        ficam = {chave for chave, var in self.marcas.items() if var.get()}
        if len(g.unidades) > MAX_COLUNAS:  # o que não aparece mantém a escolha que tinha
            ficam |= {
                x.chave
                for x in g.unidades[MAX_COLUNAS:]
                if self.r.escolhas.get(x.chave) == revisao.FICA
            }
        try:
            revisao.escolher(self.r, g, ficam)
        except ValueError as e:
            self._atualizar_marcas()
            self.var_recado.set(str(e))
            return
        self._depois_de_escolher()

    def aceitar_sugestao(self) -> None:
        if self.grupo is None:
            return
        saem = {u.chave for u in self.r.sugestao_de_saida(self.grupo)}
        revisao.escolher(
            self.r, self.grupo, [u.chave for u in self.grupo.unidades if u.chave not in saem]
        )
        self._depois_de_escolher()

    def limpar_escolha(self) -> None:
        if self.grupo is None:
            return
        revisao.desfazer_escolha(self.r, self.grupo)
        self._depois_de_escolher()

    def aceitar_todas(self) -> None:
        saem = revisao.aceitar_identicas(self.r)
        self._depois_de_escolher()
        self.var_recado.set(
            f"{inventario.numero(saem)} cópia(s) idêntica(s) marcada(s) para sair. Parecidas e "
            "mesma hora você escolhe grupo a grupo. Nenhum arquivo foi movido ainda."
        )

    def nao_sao_repetidas(self) -> None:
        if self.grupo is None:
            return
        revisao.nao_sao_repetidas(self.r, self.grupo)
        self.grupo = None
        self.atualizar_lista()
        self.var_recado.set("Grupo marcado: não aparece mais (dá para desmarcar).")

    def proximo(self) -> None:
        itens = list(self.itens)
        atual = next((n for n, i in enumerate(itens) if self.itens[i] is self.grupo), -1)
        for item in itens[atual + 1 :] + itens[: atual + 1]:
            if not self.r.decidido(self.itens[item]):
                self.lista.selection_set(item)
                self.lista.see(item)
                self.mostrar(self.itens[item])
                return
        self.var_recado.set("Todos os grupos já têm escolha.")

    # ---------- regras de pasta ----------

    def _pedir_pasta(self, titulo: str) -> Path | None:
        pasta = filedialog.askdirectory(title=titulo, mustexist=True, parent=self)
        return Path(pasta) if pasta else None

    def _ajustar(self, preferida: Path | None, intocaveis: list[Path]) -> None:
        revisao.ajustar(self.r, preferida, intocaveis)
        self.atualizar_lista(manter=self.grupo)

    def escolher_preferida(self) -> None:
        pasta = self._pedir_pasta("Sempre manter a cópia que está nesta pasta")
        if pasta:
            self._ajustar(pasta, self.r.intocaveis)

    def escolher_intocavel(self) -> None:
        pasta = self._pedir_pasta("Pasta intocável: nada sai dela")
        if pasta and pasta.resolve() not in self.r.intocaveis:
            self._ajustar(self.r.preferida, [*self.r.intocaveis, pasta])

    def limpar_regras(self) -> None:
        self._ajustar(None, [])

    # ---------- "não são repetidas" ----------

    def ver_nao_repetidas(self) -> None:
        marcadas = revisao.marcadas_como_nao_repetidas(self.r.biblioteca)
        if not marcadas:
            self.var_recado.set("Nenhum grupo foi marcado como não repetido.")
            return
        janela = tk.Toplevel(self)
        janela.title("Marcadas como não repetidas")
        janela.transient(self)
        lista = tk.Listbox(janela, width=100, height=12)
        lista.pack(fill="both", expand=True, padx=8, pady=8)
        for _, caminhos in marcadas:
            lista.insert(tk.END, "; ".join(caminhos))

        def desmarcar() -> None:
            for indice in lista.curselection():
                revisao.desmarcar(marcadas[indice][0], self.r.biblioteca)
                del marcadas[indice]
                lista.delete(indice)
                self.var_recado.set(
                    "Desmarcado: o grupo volta quando a revisão for aberta de novo."
                )

        ttk.Button(janela, text="Desmarcar a escolhida", command=desmarcar).pack(pady=(0, 8))
        self.janela_marcadas = janela

    # ---------- exportar e mover ----------

    def exportar(self) -> None:
        try:
            html, _ = revisao.exportar(self.r)
        except OSError as e:
            self.var_recado.set(f"Não consegui exportar: {e}")
            return
        self.var_recado.set(f"Lista gravada em {html.parent} (duplicados.html e .csv).")
        self.abrir(html)

    def mandar(self) -> None:
        if not any(self.r.saem(g) for g in self.r.grupos):
            self.var_recado.set("Nenhuma cópia marcada para sair.")
            return
        if self.tirar(self.r):
            self.destroy()
        else:
            self.var_recado.set("Espere o trabalho atual terminar.")
