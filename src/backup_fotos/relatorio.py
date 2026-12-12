"""Etapa 7 do roteiro (docs/roteiro-mvp.md): relatório HTML estático + CSV, sem servidor.

Gerado a partir do manifesto, em `<biblioteca>\\.backup-fotos\\relatorio.html` e `relatorio.csv`:

- a conta (regra 4): cada arquivo de entrada em exatamente um estado (copiado, duplicata,
  corrompido, ignorado; ou "ainda não copiado" enquanto o passo 3 não terminar) e a soma fechando
  com o total;
- contagem por estado, por ano da foto e por zip ou pasta solta;
- origem da data de cada foto (EXIF, JSON, vídeo, nome, sem data);
- corrompidos e de qual zip vieram; falhas de cópia; zips repetidos ou ilegíveis; JSON órfãos;
- quantas pastas a biblioteca tem;
- cada grupo de duplicados com o caminho de todas as cópias.

O CSV tem uma linha por arquivo de entrada (abre no Excel: separador `;`, UTF-8 com BOM).
Todo texto que vem de nome de arquivo é escapado: o HTML não executa nada.
"""

from __future__ import annotations

import csv
import html
import os
import posixpath
import webbrowser
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backup_fotos import __version__, casamento, datas, duplicatas, inventario, manifesto, partes

ARQUIVO_HTML = "relatorio.html"
ARQUIVO_CSV = "relatorio.csv"
AINDA_NAO_COPIADO = "ainda não copiado"
SEM_ESTADO = "sem estado"
ESTADOS = (
    duplicatas.COPIADO,
    AINDA_NAO_COPIADO,
    duplicatas.DUPLICATA,
    duplicatas.CORROMPIDO,
    duplicatas.IGNORADO,
    SEM_ESTADO,
)
NOMES_DOS_ESTADOS = {
    duplicatas.COPIADO: "copiado para a biblioteca",
    AINDA_NAO_COPIADO: "ainda não copiado (organização pendente ou cópia que falhou)",
    duplicatas.DUPLICATA: "duplicata (já há outra cópia)",
    duplicatas.CORROMPIDO: "corrompido (não copiado)",
    duplicatas.IGNORADO: "ignorado",
    SEM_ESTADO: "sem estado (rode a conferência de novo)",
}
_TIPOS_FONTE = {
    "zip_takeout": "zip do Takeout",
    "zip_album": "zip de álbum",
    "pasta": "pasta solta",
}


class SemVerificacao(Exception):
    """Nenhuma verificação (passo 1) gravada nesta biblioteca."""


def caminhos(destino: Path) -> tuple[Path, Path]:
    """(relatório HTML, CSV) da biblioteca `destino`."""
    pasta = manifesto.caminho(Path(destino).resolve()).parent
    return pasta / ARQUIVO_HTML, pasta / ARQUIVO_CSV


@dataclass
class _Linha:
    id: int
    fonte: str
    tipo_fonte: str
    caminho: str
    tamanho: int
    tipo: str | None
    situacao: str | None
    motivo: str | None
    duplicata_de: int | None
    album: str | None
    sha256: str | None
    na_biblioteca: str | None
    copiado_em: str | None
    erro_copia: str | None
    data: str | None
    origem_data: str | None
    estado: str = ""


@dataclass
class Dados:
    destino: Path
    rodada: str
    conferido_em: str | None
    organizado_em: str | None
    linhas: list[_Linha]
    fontes: list[tuple]  # (caminho, tipo, situacao, arquivos, erro, repetido_de)
    casamento: casamento.Casamento | None
    estados: Counter = field(default_factory=Counter)
    # F-05, Etapa 5: (parte, pasta, disco, arquivos); vazio se a biblioteca tem uma parte só
    partes: list[tuple] = field(default_factory=list)

    @property
    def conta_fecha(self) -> bool:
        return len(self.linhas) == sum(self.estados.values())


def _estado(linha: _Linha) -> str:
    if linha.situacao in (duplicatas.COPIAR, duplicatas.COPIADO):
        return duplicatas.COPIADO if linha.copiado_em else AINDA_NAO_COPIADO
    if linha.situacao in (duplicatas.DUPLICATA, duplicatas.CORROMPIDO, duplicatas.IGNORADO):
        return linha.situacao
    return SEM_ESTADO


def carregar(destino: Path) -> Dados:
    destino = Path(destino).resolve()
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        raise SemVerificacao("Faça primeiro o passo 1 (conferir o Takeout) nesta biblioteca.")
    try:
        linha = con.execute("SELECT MAX(rodada) FROM fontes").fetchone()
        rodada = linha[0] if linha else None
        if rodada is None:
            raise SemVerificacao("Faça primeiro o passo 1 (conferir o Takeout) nesta biblioteca.")
        conferido = manifesto.ler_meta(con, "conferencia_rodada") == rodada
        linhas = [
            _Linha(*valores)
            for valores in con.execute(
                "SELECT a.id, f.caminho, f.tipo, a.caminho, COALESCE(a.tamanho, 0), a.tipo,"
                " a.situacao, a.motivo, a.duplicata_de, a.album, a.sha256, b.caminho,"
                " b.copiado_em, b.erro, b.data, b.origem_data"
                " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
                " LEFT JOIN biblioteca b ON b.sha256 = a.sha256"
                "  AND a.situacao IN ('copiar', 'copiado', 'duplicata')"
                " WHERE f.rodada = ? AND f.situacao IN ('integro', 'com_erros', 'listada')"
                " ORDER BY f.ordem, a.id",
                (rodada,),
            )
        ]
        if not conferido:  # passo 2 de uma verificação antiga: os estados não valem
            for item in linhas:
                item.situacao = None
        fontes = con.execute(
            "SELECT f.caminho, f.tipo, f.situacao, f.arquivos, f.erro, r.caminho"
            " FROM fontes f LEFT JOIN fontes r ON r.id = f.repetido_de"
            " WHERE f.rodada = ? ORDER BY f.ordem",
            (rodada,),
        ).fetchall()
        dados = Dados(
            destino,
            rodada,
            manifesto.ler_meta(con, "conferencia_em") if conferido else None,
            manifesto.ler_meta(con, "organizacao_em"),
            linhas,
            fontes,
            casamento.resumo(con, rodada),
        )
        registradas = partes.listar(con)
        if len(registradas) > 1:
            por_parte = dict(
                con.execute(
                    "SELECT parte, COUNT(*) FROM biblioteca WHERE copiado_em IS NOT NULL"
                    " GROUP BY parte"
                )
            )
            dados.partes = [
                (p.numero, p.raiz, p.rotulo, por_parte.get(p.numero, 0)) for p in registradas
            ]
    finally:
        con.close()
    for item in dados.linhas:
        item.estado = _estado(item)
        dados.estados[item.estado] += 1
    return dados


# ---------- CSV ----------

_COLUNAS_CSV = (
    "fonte",
    "caminho na origem",
    "tipo",
    "tamanho (bytes)",
    "estado",
    "motivo",
    "data da foto",
    "origem da data",
    "na biblioteca",
    "álbum do Google",
    "cópia que fica",
    "sha256",
)


def _data_br(texto: str | None) -> str:
    data = datas.de_texto(texto)
    return data.strftime("%d/%m/%Y %H:%M:%S") if data else ""


def _escrever_csv(dados: Dados, arquivo: Path) -> None:
    por_id = {linha.id: linha for linha in dados.linhas}
    with open(arquivo, "w", encoding="utf-8-sig", newline="") as saida:
        escritor = csv.writer(saida, delimiter=";")
        escritor.writerow(_COLUNAS_CSV)
        for linha in dados.linhas:
            fica = por_id.get(linha.duplicata_de) if linha.duplicata_de else None
            motivo = linha.motivo or ""
            if linha.estado == AINDA_NAO_COPIADO and linha.erro_copia:
                motivo = f"a cópia falhou: {linha.erro_copia}"
            escritor.writerow(
                (
                    Path(linha.fonte).name,
                    linha.caminho,
                    linha.tipo or "",
                    linha.tamanho,
                    linha.estado,
                    motivo,
                    _data_br(linha.data),
                    datas.NOMES_DAS_ORIGENS.get(linha.origem_data, ""),
                    linha.na_biblioteca or "",
                    linha.album or "",
                    f"{Path(fica.fonte).name} → {fica.caminho}" if fica else "",
                    linha.sha256 or "",
                )
            )


# ---------- HTML ----------

_CSS = """
body { font-family: "Segoe UI", system-ui, sans-serif; margin: 2rem auto; max-width: 70rem;
  padding: 0 1rem; color: #1d2733; line-height: 1.45; }
h1 { font-size: 1.6rem; margin-bottom: .2rem; }
h2 { font-size: 1.2rem; margin-top: 2rem; border-bottom: 2px solid #d9e2ec; padding-bottom: .2rem; }
.sub { color: #52606d; margin-top: 0; }
table { border-collapse: collapse; margin: .6rem 0; }
th, td { border: 1px solid #d9e2ec; padding: .25rem .6rem; text-align: left; vertical-align: top; }
th { background: #f0f4f8; }
td.n { text-align: right; font-variant-numeric: tabular-nums; }
.ok { color: #1b7f3b; font-weight: 600; }
.erro { color: #b00020; font-weight: 600; }
.aviso { background: #fff7e0; border-left: 4px solid #e0a800; padding: .5rem .8rem; }
details { margin: .3rem 0; }
summary { cursor: pointer; }
code { font-family: Consolas, monospace; font-size: .92em; }
"""


def _e(texto) -> str:
    return html.escape(str(texto), quote=True)


def _n(valor: int) -> str:
    return inventario.numero(valor)


def _tabela(cabecalho: tuple[str, ...], linhas: list[tuple], numericas: set[int] = frozenset()):
    partes = ["<table><thead><tr>"]
    partes += [f"<th>{_e(c)}</th>" for c in cabecalho]
    partes.append("</tr></thead><tbody>")
    for linha in linhas:
        partes.append("<tr>")
        for i, valor in enumerate(linha):
            if i in numericas:
                texto = _n(valor) if isinstance(valor, int) else _e(valor)
                partes.append(f'<td class="n">{texto}</td>')
            else:
                partes.append(f"<td>{_e(valor)}</td>")
        partes.append("</tr>")
    partes.append("</tbody></table>")
    return "".join(partes)


def _quando(texto: str | None) -> str:
    if not texto:
        return "—"
    try:
        return datetime.fromisoformat(texto).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return texto


def _html(dados: Dados, csv_nome: str) -> str:
    p: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="pt-BR"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Relatório do backup de fotos</title>",
        f"<style>{_CSS}</style></head><body>",
        "<h1>Relatório do backup de fotos</h1>",
        f'<p class="sub">Biblioteca: <code>{_e(dados.destino)}</code><br>'
        f"Verificação: {_e(_quando(dados.rodada))} · "
        f"conferência: {_e(_quando(dados.conferido_em))} · "
        f"organização: {_e(_quando(dados.organizado_em))}<br>"
        f"Gerado em {_e(_quando(datetime.now().isoformat()))} "
        f"por Backup de Fotos {_e(__version__)}."
        f" A lista completa, arquivo por arquivo, está em <code>{_e(csv_nome)}</code>.</p>",
    ]

    if dados.partes:
        p.append("<h2>Onde estão as partes da biblioteca</h2>")
        p.append(
            '<p class="aviso">A biblioteca está em vários discos: cada parte tem a mesma árvore '
            "de ano e mês. Para ver tudo, ligue todos os discos. Cada parte também guarda, em "
            "<code>.backup-fotos</code>, a etiqueta dela e este mapa.</p>"
        )
        p.append(
            _tabela(
                ("Parte", "Pasta (última conhecida)", "Disco", "Fotos e vídeos"),
                [(n, raiz, nome or "—", qtd) for n, raiz, nome, qtd in dados.partes],
                {3},
            )
        )

    # a conta
    total = len(dados.linhas)
    p.append("<h2>A conta (cada arquivo em um estado)</h2>")
    p.append(
        _tabela(
            ("Estado", "Arquivos"),
            [(NOMES_DOS_ESTADOS[e], dados.estados[e]) for e in ESTADOS if dados.estados[e]]
            + [("Total de arquivos de entrada", total)],
            {1},
        )
    )
    soma = " + ".join(_n(dados.estados[e]) for e in ESTADOS if dados.estados[e]) or "0"
    if dados.conta_fecha:
        p.append(f'<p class="ok">A conta fecha: {_n(total)} arquivos = {soma}.</p>')
    else:  # pragma: no cover (cada linha recebe um estado; fica como proteção)
        p.append(f'<p class="erro">A conta NÃO fecha: {_n(total)} arquivos, mas {soma}.</p>')
    pendentes = dados.estados[AINDA_NAO_COPIADO] + dados.estados[SEM_ESTADO]
    if pendentes:
        p.append(
            '<p class="aviso">Ainda há arquivos sem o estado final: rode os passos que faltam '
            "(2. Extrair e tirar duplicados, 3. Organizar por data).</p>"
        )

    # na biblioteca
    na_biblioteca = {
        linha.sha256: linha for linha in dados.linhas if linha.estado == duplicatas.COPIADO
    }
    if na_biblioteca:
        por_ano: Counter = Counter()
        origens: Counter = Counter()
        por_pasta: Counter = Counter()
        for linha in na_biblioteca.values():
            data = datas.de_texto(linha.data)
            por_ano[str(data.year) if data else "sem data"] += 1
            origens[linha.origem_data] += 1
            por_pasta[posixpath.dirname(linha.na_biblioteca)] += 1
        p.append("<h2>Fotos e vídeos por ano</h2>")
        anos = sorted(a for a in por_ano if a != "sem data") + (
            ["sem data"] if "sem data" in por_ano else []
        )
        p.append(_tabela(("Ano da foto", "Fotos e vídeos"), [(a, por_ano[a]) for a in anos], {1}))
        p.append("<h2>De onde veio a data de cada foto</h2>")
        p.append(
            _tabela(
                ("Origem da data", "Fotos e vídeos"),
                [(datas.NOMES_DAS_ORIGENS[o], origens[o]) for o in datas.ORIGENS if origens[o]],
                {1},
            )
        )
        p.append(f"<p>{_n(len(por_pasta))} pastas na biblioteca.</p>")

    # por zip ou pasta
    p.append("<h2>Por zip ou pasta solta</h2>")
    por_fonte: dict[str, Counter] = defaultdict(Counter)
    for linha in dados.linhas:
        por_fonte[linha.fonte][linha.estado] += 1
    linhas_fonte = []
    for caminho, tipo, situacao, arquivos, erro, repetido_de in dados.fontes:
        contagem = por_fonte.get(caminho, Counter())
        if situacao == "repetido":
            nota = f"repetido de {Path(repetido_de).name}: não foi usado" if repetido_de else ""
        elif situacao == "ilegivel":
            nota = f"ilegível: {erro or ''}"
        elif erro:
            nota = erro
        else:
            nota = ""
        linhas_fonte.append(
            (
                Path(caminho).name,
                _TIPOS_FONTE.get(tipo, tipo),
                arquivos or 0,
                contagem[duplicatas.COPIADO],
                contagem[duplicatas.DUPLICATA],
                contagem[duplicatas.CORROMPIDO],
                contagem[duplicatas.IGNORADO],
                contagem[AINDA_NAO_COPIADO] + contagem[SEM_ESTADO],
                nota,
            )
        )
    p.append(
        _tabela(
            (
                "Zip ou pasta",
                "Tipo",
                "Arquivos",
                "Copiados",
                "Duplicatas",
                "Corrompidos",
                "Ignorados",
                "Pendentes",
                "Observação",
            ),
            linhas_fonte,
            {2, 3, 4, 5, 6, 7},
        )
    )

    # corrompidos
    corrompidos = [linha for linha in dados.linhas if linha.estado == duplicatas.CORROMPIDO]
    p.append(f"<h2>Corrompidos ({_n(len(corrompidos))})</h2>")
    if corrompidos:
        p.append(
            _tabela(
                ("Zip ou pasta", "Arquivo", "Motivo"),
                [(Path(c.fonte).name, c.caminho, c.motivo or "") for c in corrompidos],
            )
        )
    else:
        p.append('<p class="ok">Nenhum arquivo corrompido.</p>')

    # falhas de cópia
    falhas = [
        linha for linha in dados.linhas if linha.estado == AINDA_NAO_COPIADO and linha.erro_copia
    ]
    if falhas:
        p.append(f"<h2>Cópias que falharam ({_n(len(falhas))})</h2>")
        p.append("<p>Rode a organização de novo para tentar outra vez.</p>")
        p.append(
            _tabela(
                ("Zip ou pasta", "Arquivo", "Destino", "Motivo"),
                [
                    (Path(f.fonte).name, f.caminho, f.na_biblioteca or "", f.erro_copia)
                    for f in falhas
                ],
            )
        )

    # ignorados
    ignorados = Counter(
        linha.motivo or "" for linha in dados.linhas if linha.estado == duplicatas.IGNORADO
    )
    if ignorados:
        p.append(f"<h2>Ignorados ({_n(sum(ignorados.values()))})</h2>")
        p.append(_tabela(("Motivo", "Arquivos"), ignorados.most_common(), {1}))

    # JSON órfãos
    if dados.casamento is not None and dados.casamento.orfaos:
        c = dados.casamento
        p.append("<h2>Pode faltar parte do Takeout</h2>")
        p.append(
            f'<p class="aviso">{_n(c.orfaos)} JSON de metadados estão sem a foto ou o vídeo '
            "correspondente. Compare o total de fotos com o que o Google Fotos mostra.</p>"
        )
        p.append(_tabela(("Pasta com mais órfãos", "JSON órfãos"), c.pastas_orfaos, {1}))

    # duplicados
    grupos: dict[int, list[_Linha]] = defaultdict(list)
    for linha in dados.linhas:
        if linha.estado == duplicatas.DUPLICATA and linha.duplicata_de:
            grupos[linha.duplicata_de].append(linha)
    por_id = {linha.id: linha for linha in dados.linhas}
    p.append(f"<h2>Duplicados ({_n(sum(len(g) for g in grupos.values()))} cópias repetidas)</h2>")
    if grupos:
        p.append(
            "<p>Em cada grupo, a primeira linha é a cópia que fica (vai para a biblioteca); as "
            "outras não são copiadas de novo.</p>"
        )
        for fica_id, copias in grupos.items():
            fica = por_id.get(fica_id)
            if fica is None:
                continue
            destino = f" → {fica.na_biblioteca}" if fica.na_biblioteca else ""
            p.append(
                f"<details><summary>{_e(posixpath.basename(fica.caminho))} "
                f"({_n(len(copias) + 1)} cópias){_e(destino)}</summary><ul>"
                f"<li><strong>fica:</strong> {_e(Path(fica.fonte).name)} → {_e(fica.caminho)}</li>"
            )
            p += [
                f"<li>{_e(Path(c.fonte).name)} → {_e(c.caminho)} ({_e(c.motivo or '')})</li>"
                for c in copias
            ]
            p.append("</ul></details>")
    else:
        p.append("<p>Nenhum duplicado.</p>")

    p.append("</body></html>")
    return "\n".join(p)


def gerar(destino: Path) -> tuple[Path, Path]:
    """Gera o relatório HTML e o CSV da biblioteca `destino`. Devolve (html, csv)."""
    dados = carregar(destino)
    arquivo_html, arquivo_csv = caminhos(destino)
    arquivo_html.parent.mkdir(parents=True, exist_ok=True)
    temporario = arquivo_csv.with_name(arquivo_csv.name + ".parcial")
    _escrever_csv(dados, temporario)
    os.replace(temporario, arquivo_csv)
    temporario = arquivo_html.with_name(arquivo_html.name + ".parcial")
    temporario.write_text(_html(dados, arquivo_csv.name), encoding="utf-8")
    os.replace(temporario, arquivo_html)
    return arquivo_html, arquivo_csv


def resumo(destino: Path) -> list[str]:
    """Poucas linhas sobre o relatório (linha de comando e janela)."""
    dados = carregar(destino)
    arquivo_html, arquivo_csv = caminhos(destino)
    soma = " + ".join(f"{_n(dados.estados[e])} {e}" for e in ESTADOS if dados.estados[e])
    return [
        "Relatório gerado:",
        f"  {arquivo_html}",
        f"  {arquivo_csv} (um arquivo por linha; abre no Excel)",
        f"  a conta: {_n(len(dados.linhas))} arquivos = {soma}"
        + ("" if dados.conta_fecha else " (NÃO FECHA)"),
    ]


def abrir(arquivo: Path) -> None:
    """Abre o relatório no navegador padrão."""
    if hasattr(os, "startfile"):
        os.startfile(arquivo)  # Windows: abre com o programa padrão (o navegador)
    else:  # pragma: no cover
        webbrowser.open(Path(arquivo).resolve().as_uri())
