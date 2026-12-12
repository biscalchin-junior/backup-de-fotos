"""Passo 3 da janela, "Organizar por data" (F-02 M4): Etapas 5 e 6 do roteiro.

Pega cada foto e vídeo que o passo 2 mandou copiar (um por conteúdo, sem duplicados) e:

1. Etapa 5 (`datas.py`): descobre a data em que foi tirado (EXIF → JSON → vídeo → nome → sem data).
   Só o começo de cada arquivo é lido (o EXIF fica no início); o que foi lido fica no manifesto.
2. Monta o plano da biblioteca (Ano/Mês, `docs/escopo-passos.md`, F-08):
   - a pasta do ano e, dentro, uma por mês: `2023\\07 - julho\\`; o mês fica inteiro numa pasta só,
     sem limite de arquivos; no fim, `Sem data\\` e `Lixeira do Google\\`;
   - arquivo `15-07-2023 14h22m33 - IMG_1234.jpg` (sem número de ordem); sem data, o nome
     original; nome igual na mesma pasta ganha ` (2)`, ` (3)`...;
   - o que estava na lixeira do Google Fotos (`Takeout/Google Fotos/Lixeira`) não entra nos meses:
     vai para `Lixeira do Google`, com os mesmos nomes de arquivo (decisão do usuário em
     10/12/2026, F-07).
3. Etapa 6: copia cada um direto do zip (ou da pasta solta), conferindo o SHA-256 do que foi lido e
   o da cópia gravada (regra 3); a data de modificação da cópia vira a data da foto. Grava primeiro
   num `.parcial` e só dá o nome final depois de conferido: nunca sobra cópia pela metade.

Regras de segurança: a origem é só leitura; nada na biblioteca é substituído (arquivo com o mesmo
nome e outro conteúdo vira falha); o espaço livre é conferido antes de copiar (regra 7); `simular`
mostra o plano sem copiar nada (regra 6). O plano é refeito enquanto nada foi copiado; depois da
primeira cópia ele fica fixo, e rodar de novo só termina o que faltou (retomada) ou não muda nada.
Acrescentar fotos novas a uma biblioteca já organizada é a rodada nova (M8), que ainda não existe.
"""

from __future__ import annotations

import errno
import hashlib
import os
import posixpath
import re
import shutil
import time
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from backup_fotos import casamento, datas, duplicatas, inventario, manifesto, nucleos
from backup_fotos.controle import Cancelado, Controle

BLOCO = inventario.BLOCO
MESES = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)
PASTA_SEM_DATA = "Sem data"
PASTA_LIXEIRA = "Lixeira do Google"  # o que estava na lixeira do Google Fotos (F-07)
MARGEM_ESPACO = 1024**3  # deixa pelo menos 1 GiB livre no disco da biblioteca
LIMITE_CAMINHO = 250  # caminho inteiro da cópia (o Windows recusa acima de 260 sem ajuste)
MINIMO_NOME = 20  # caracteres do nome original que ficam, mesmo com caminho longo
GRAVAR_A_CADA = 2.0
SUFIXO_PARCIAL = ".parcial"
MAX_FALHAS_LISTADAS = 50
EXTENSOES = {
    "jpeg": "jpg",
    "png": "png",
    "gif": "gif",
    "heic": "heic",
    "avif": "avif",
    "webp": "webp",
    "bmp": "bmp",
    "tiff": "tif",
    "dng": "dng",
    "mp4": "mp4",
    "mov": "mov",
    "3gp": "3gp",
    "avi": "avi",
    "mkv": "mkv",
    "webm": "webm",
    "mts": "mts",
    "wmv": "wmv",
    "mpeg": "mpg",
}
_PROIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVADOS = {"CON", "PRN", "AUX", "NUL"} | {
    f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10)
}


class SemConferencia(Exception):
    """O passo 2 ainda não rodou sobre a última verificação."""


class SemEspaco(Exception):
    """Não há espaço livre no disco da biblioteca para as cópias."""


class RodadaNova(Exception):
    """A biblioteca já tem cópias e apareceram fotos novas (rodada nova: M8, ainda não existe)."""


@dataclass
class Item:
    """Uma foto ou vídeo que vai para a biblioteca (a cópia que o passo 2 mandou copiar)."""

    sha256: str
    arquivo_id: int
    fonte_id: int
    tipo_fonte: str
    ordem: int
    caminho_fonte: str
    caminho: str
    tamanho: int
    tipo: str
    formato: str | None
    json_id: int | None
    data_conteudo: str | None
    origem_conteudo: str | None
    data_lida_em: str | None
    data: datetime | None = None
    origem_data: str = datas.SEM_DATA

    @property
    def nome(self) -> str:
        return posixpath.basename(self.caminho)

    @property
    def de_zip(self) -> bool:
        return self.tipo_fonte != "pasta"

    @property
    def da_lixeira(self) -> bool:
        return duplicatas.da_lixeira(self.tipo_fonte, self.caminho)


@dataclass
class Plano:
    """Uma linha da tabela `biblioteca`: onde cada conteúdo fica na biblioteca."""

    sha256: str
    caminho: str  # relativo à biblioteca, com `/`
    pasta: str
    tamanho: int
    tipo: str
    data: str | None
    origem_data: str
    fonte: str
    origem: str
    copiado_em: str | None = None
    erro: str | None = None


@dataclass
class Resultado:
    manifesto: Path
    destino: Path
    simulacao: bool
    feito_em: str
    fotos: int = 0
    videos: int = 0
    pastas: int = 0
    bytes_total: int = 0  # a biblioteca inteira
    a_copiar: int = 0  # o que faltava copiar quando o passo começou
    bytes_a_copiar: int = 0
    copiados_agora: int = 0
    bytes_copiados_agora: int = 0
    ja_copiados: int = 0
    refeitos: int = 0  # cópias que tinham sumido da biblioteca e foram feitas de novo
    falhas: list[tuple[str, str]] = field(default_factory=list)  # (cópia, motivo)
    sem_origem: int = 0  # no plano, ainda não copiado, sem a origem nesta verificação
    origens: Counter = field(default_factory=Counter)  # origem da data -> arquivos
    primeira_pasta: str | None = None
    ultima_pasta: str | None = None
    espaco_livre: int | None = None
    relatorio: Path | None = None
    erro_relatorio: str | None = None  # a cópia deu certo, mas o relatório não foi gerado
    do_manifesto: bool = False  # só o estado gravado (ao abrir a janela), sem cópia agora

    @property
    def arquivos(self) -> int:
        return self.fotos + self.videos

    @property
    def cabe(self) -> bool:
        if self.espaco_livre is None or not self.bytes_a_copiar:
            return True
        return self.espaco_livre >= self.bytes_a_copiar + MARGEM_ESPACO


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _checar(cancelar: Controle | None) -> None:
    if cancelar is not None:
        cancelar.checar()


# ---------- carregar do manifesto ----------


def _rodada_conferida(con) -> str:
    linha = con.execute("SELECT MAX(rodada) FROM fontes").fetchone()
    rodada = linha[0] if linha else None
    if rodada is None or manifesto.ler_meta(con, "conferencia_rodada") != rodada:
        raise SemConferencia(
            "Faça primeiro o passo 2 (Extrair e tirar duplicados) sobre a última verificação."
        )
    return rodada


def _carregar_itens(con, rodada: str) -> dict[str, Item]:
    itens: dict[str, Item] = {}
    for linha in con.execute(
        "SELECT a.sha256, a.id, a.fonte_id, f.tipo, f.ordem, f.caminho, a.caminho, a.tamanho,"
        " a.tipo, a.formato, a.json_id, c.data_conteudo, c.origem_conteudo, c.data_lida_em"
        " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
        " LEFT JOIN conteudos c ON c.sha256 = a.sha256"
        " WHERE f.rodada = ? AND f.situacao IN ('integro', 'com_erros', 'listada')"
        " AND a.situacao IN (?, ?) AND a.sha256 IS NOT NULL"
        " ORDER BY f.ordem, a.id",
        (rodada, duplicatas.COPIAR, duplicatas.COPIADO),
    ):
        item = Item(*linha)
        item.tamanho = item.tamanho or 0
        itens.setdefault(item.sha256, item)
    return itens


@dataclass
class _Json:
    id: int
    fonte_id: int
    tipo_fonte: str
    caminho_fonte: str
    caminho: str
    data_json: str | None


def _carregar_jsons(con, ids: set[int]) -> dict[int, _Json]:
    if not ids:
        return {}
    jsons: dict[int, _Json] = {}
    lista = sorted(ids)
    for inicio in range(0, len(lista), 500):
        parte = lista[inicio : inicio + 500]
        marcas = ",".join("?" * len(parte))
        for linha in con.execute(
            "SELECT a.id, a.fonte_id, f.tipo, f.caminho, a.caminho, a.data_json"
            f" FROM arquivos a JOIN fontes f ON f.id = a.fonte_id WHERE a.id IN ({marcas})",
            parte,
        ):
            jsons[linha[0]] = _Json(*linha)
    return jsons


def _carregar_plano(con) -> dict[str, Plano]:
    return {
        linha[0]: Plano(*linha)
        for linha in con.execute(
            "SELECT sha256, caminho, pasta, tamanho, tipo, data, origem_data, fonte, origem,"
            " copiado_em, erro FROM biblioteca ORDER BY caminho"
        )
    }


# ---------- Etapa 5: datas ----------


class _Fontes:
    """Abre cada zip uma vez só; pasta solta é lida direto do disco."""

    def __init__(self) -> None:
        self._zips: dict[str, zipfile.ZipFile] = {}

    def abrir(self, tipo_fonte: str, caminho_fonte: str, caminho: str):
        if tipo_fonte == "pasta":
            return open(Path(caminho_fonte) / caminho, "rb")
        zf = self._zips.get(caminho_fonte)
        if zf is None:
            zf = self._zips[caminho_fonte] = zipfile.ZipFile(caminho_fonte)
        return zf.open(caminho)

    def fechar(self) -> None:
        for zf in self._zips.values():
            zf.close()
        self._zips.clear()


def _data_do_conteudo(fontes: _Fontes, item: Item) -> tuple[str | None, str | None]:
    """(data em texto, origem) lida de dentro do arquivo: EXIF da foto ou `mvhd` do vídeo."""
    with fontes.abrir(item.tipo_fonte, item.caminho_fonte, item.caminho) as arquivo:
        cabecalho = arquivo.read(datas.BYTES_CABECALHO)
    if item.tipo == "video":
        return datas.para_texto(datas.data_do_video(cabecalho)), datas.VIDEO
    inteiro = len(cabecalho) < datas.BYTES_CABECALHO
    try:
        data = datas.data_do_exif(cabecalho, inteiro=inteiro)
    except datas.FaltaDados:
        data = None
        if item.tamanho <= datas.LIMITE_LEITURA_INTEIRA:
            with fontes.abrir(item.tipo_fonte, item.caminho_fonte, item.caminho) as arquivo:
                data = datas.data_do_exif(arquivo.read(), inteiro=True)
    return datas.para_texto(data), datas.EXIF


def _ler_datas(
    con,
    itens: list[Item],
    jsons: dict[int, _Json],
    cancelar: Controle | None,
    ao_progredir: inventario.ProgressoCallback | None,
) -> None:
    """Lê o que ainda não foi lido: o começo de cada foto/vídeo e cada JSON. Grava no manifesto.

    A barra mede arquivos lidos (não bytes): cada leitura é pequena.
    """
    leituras: dict[tuple[str, str], list] = defaultdict(list)  # (tipo, caminho da fonte) -> ...
    ordem: dict[tuple[str, str], int] = {}
    for item in itens:
        if item.data_lida_em is None:
            chave = (item.tipo_fonte, item.caminho_fonte)
            leituras[chave].append(item)
            ordem.setdefault(chave, item.ordem)
    vistos: set[int] = set()
    for item in itens:
        js = jsons.get(item.json_id) if item.json_id else None
        if js is not None and js.data_json is None and js.id not in vistos:
            vistos.add(js.id)
            chave = (js.tipo_fonte, js.caminho_fonte)
            leituras[chave].append(js)
            ordem.setdefault(chave, item.ordem)
    if not leituras:
        return
    chaves = sorted(leituras, key=lambda c: ordem[c])
    medidor = inventario.Medidor(len(chaves), sum(len(v) for v in leituras.values()), ao_progredir)
    fontes = _Fontes()
    ultimo_commit = time.monotonic()
    try:
        for indice, chave in enumerate(chaves, start=1):
            lista = leituras[chave]
            medidor.comecar(indice, Path(chave[1]).name, len(lista))
            medidor.ler_conteudo(len(lista))
            for n, alvo in enumerate(lista, start=1):
                medidor.arquivos(n - 1, len(lista))
                _checar(cancelar)
                try:
                    if isinstance(alvo, Item):
                        texto, origem = _data_do_conteudo(fontes, alvo)
                        alvo.data_conteudo = texto
                        alvo.origem_conteudo = origem if texto else None
                        alvo.data_lida_em = _agora()
                        con.execute(
                            "UPDATE conteudos SET data_conteudo = ?, origem_conteudo = ?,"
                            " data_lida_em = ? WHERE sha256 = ?",
                            (texto, alvo.origem_conteudo, alvo.data_lida_em, alvo.sha256),
                        )
                    else:
                        with fontes.abrir(alvo.tipo_fonte, alvo.caminho_fonte, alvo.caminho) as f:
                            data = datas.data_do_json(f.read(4 * 1024 * 1024))
                        alvo.data_json = datas.para_texto(data) or ""
                        con.execute(
                            "UPDATE arquivos SET data_json = ? WHERE id = ?",
                            (alvo.data_json, alvo.id),
                        )
                except Cancelado:
                    raise
                except Exception:
                    pass  # não deu para ler agora (zip sumiu?): fica para a próxima; a data segue
                medidor.leu(1)
                if time.monotonic() - ultimo_commit >= GRAVAR_A_CADA:
                    con.commit()
                    ultimo_commit = time.monotonic()
            medidor.arquivos(len(lista), len(lista))
            medidor.terminar()
            con.commit()
    finally:
        fontes.fechar()


def _datar(itens: list[Item], jsons: dict[int, _Json], fuso: datas.Fuso) -> None:
    for item in itens:
        conteudo = datas.local(datas.de_texto(item.data_conteudo), fuso)
        js = jsons.get(item.json_id) if item.json_id else None
        do_json = datas.local(datas.de_texto(js.data_json), fuso) if js is not None else None
        item.data, item.origem_data = datas.escolher(
            conteudo, item.origem_conteudo, do_json, item.nome
        )


# ---------- o plano da biblioteca ----------


def nome_da_pasta(data: datetime | None) -> str:
    """`2023/07 - julho` (a pasta do ano e, dentro, a do mês; com `/`); sem data: `Sem data`."""
    if data is None:
        return PASTA_SEM_DATA
    return f"{data.year:04d}/{data.month:02d} - {MESES[data.month - 1]}"


def pasta_de(item: Item) -> str:
    """A pasta do item no plano: `Lixeira do Google` (F-07) ou a do mês (ou `Sem data`)."""
    return PASTA_LIXEIRA if item.da_lixeira else nome_da_pasta(item.data)


def sobra_do_nome(destino: Path, pasta: str) -> int:
    """Caracteres livres para o nome do arquivo em `pasta` (o caminho inteiro até 250)."""
    return LIMITE_CAMINHO - (len(str(destino)) + 1) - len(pasta) - 1


def _nome_seguro(item: Item) -> tuple[str, str]:
    """(nome sem extensão, extensão com ponto) do arquivo original, aceito pelo Windows."""
    nome = _PROIBIDOS.sub("_", item.nome).strip()
    achado = casamento.tipo_pelo_nome(nome)
    if achado is not None and achado[0] in ("foto", "video"):
        raiz, _, ext = nome.rpartition(".")
        ext = "." + ext
    else:  # sem extensão (ou extensão estranha): a extensão vem do formato do conteúdo
        raiz = nome
        ext = "." + EXTENSOES[item.formato] if item.formato in EXTENSOES else ""
    raiz = raiz.rstrip(" .") or "arquivo"
    if raiz.split(".")[0].upper() in _RESERVADOS:  # `CON.jpg` não abre no Windows
        raiz = "_" + raiz
    return raiz, ext


def nome_do_arquivo(item: Item, sobra: int, repeticao: int = 1) -> str:
    """`15-07-2023 14h22m33 - IMG_1234.jpg`; sem data, o nome original (`IMG_1234.jpg`).

    `repeticao` > 1 acrescenta ` (2)`, ` (3)`... antes da extensão (nome igual na mesma pasta);
    `sobra` = caracteres livres para o nome (o nome original é cortado, a extensão fica).
    """
    prefixo = f"{item.data:%d-%m-%Y %Hh%Mm%S} - " if item.data is not None else ""
    sufixo = f" ({repeticao})" if repeticao > 1 else ""
    raiz, ext = _nome_seguro(item)
    cabe = max(MINIMO_NOME, sobra - len(prefixo) - len(sufixo) - len(ext))
    return prefixo + raiz[:cabe].rstrip(" .") + sufixo + ext


def _em_ordem(itens: list[Item]) -> list[Item]:
    """Os com data em ordem cronológica (e pelo nome); os sem data no fim, na ordem da origem."""
    com_data = sorted(
        (i for i in itens if i.data is not None),
        key=lambda i: (i.data, i.nome.casefold(), i.sha256),
    )
    sem_data = sorted(
        (i for i in itens if i.data is None),
        key=lambda i: (i.ordem, i.caminho.casefold(), i.sha256),
    )
    return com_data + sem_data


def _grupos(itens: list[Item]) -> list[tuple[str, list[Item]]]:
    """(pasta, itens): um mês inteiro por pasta (sem limite), `Sem data` e, no fim, a lixeira."""
    grupos: dict[str, list[Item]] = {}
    for item in _em_ordem([i for i in itens if not i.da_lixeira]):
        grupos.setdefault(pasta_de(item), []).append(item)
    # o que estava na lixeira do Google (decisão do usuário, 10/12/2026, F-07): numa pasta só,
    # fora dos meses, com os mesmos nomes de arquivo
    lixeira = _em_ordem([i for i in itens if i.da_lixeira])
    if lixeira:
        grupos[PASTA_LIXEIRA] = lixeira
    return list(grupos.items())


def planejar(itens: list[Item], destino: Path, ocupados: Iterable[str] = ()) -> list[Plano]:
    """Onde cada foto e vídeo fica na biblioteca (só cálculo; quem grava é `organizar`).

    `ocupados`: caminhos que já estão na biblioteca (relativos, com `/`); nenhum nome novo os
    repete. Nome igual na mesma pasta (o Windows não separa maiúscula de minúscula) ganha ` (2)`.
    """
    usados = {c.casefold() for c in ocupados}
    plano: list[Plano] = []
    for pasta, grupo in _grupos(itens):
        sobra = sobra_do_nome(destino, pasta)
        for item in grupo:
            repeticao = 1
            caminho = f"{pasta}/{nome_do_arquivo(item, sobra)}"
            while caminho.casefold() in usados:
                repeticao += 1
                caminho = f"{pasta}/{nome_do_arquivo(item, sobra, repeticao)}"
            usados.add(caminho.casefold())
            plano.append(
                Plano(
                    sha256=item.sha256,
                    caminho=caminho,
                    pasta=pasta,
                    tamanho=item.tamanho,
                    tipo=item.tipo,
                    data=datas.para_texto(item.data),
                    origem_data=item.origem_data,
                    fonte=Path(item.caminho_fonte).name,
                    origem=item.caminho,
                )
            )
    return plano


def _gravar_plano(con, plano: list[Plano]) -> None:
    agora = _agora()
    con.execute("DELETE FROM biblioteca")
    con.executemany(
        "INSERT INTO biblioteca (sha256, caminho, pasta, tamanho, tipo, data, origem_data, fonte,"
        " origem, planejado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                p.sha256,
                p.caminho,
                p.pasta,
                p.tamanho,
                p.tipo,
                p.data,
                p.origem_data,
                p.fonte,
                p.origem,
                agora,
            )
            for p in plano
        ],
    )


# ---------- Etapa 6: cópia conferida ----------


def _hash_do_arquivo(caminho: Path, checar: Callable, ao_ler: Callable[[int], None]) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as arquivo:
        while bloco := arquivo.read(BLOCO):
            checar()
            h.update(bloco)
            ao_ler(len(bloco))
    return h.hexdigest()


def _hash_no_processo(caminho: Path):
    """`_hash_do_arquivo` num processo: ((tamanho, data de modificação, SHA-256), erro)."""
    nucleos.checar()
    try:
        st = caminho.stat()
        sha = _hash_do_arquivo(caminho, nucleos.checar, nucleos.leu)
    except OSError as e:
        return None, e
    return (st.st_size, st.st_mtime_ns, sha), None


def conferir_em_processos(
    itens: list,
    arquivos: Callable[[object], list[Path]],
    tratar: Callable[[object, Callable], None],
    forca: nucleos.Potencia,
    controle: Controle | None,
) -> None:
    """Calcula o SHA-256 em vários processos e entrega os itens **um por vez, na ordem** (F-14).

    `arquivos(item)` diz o que ler antes de tratar o item; `tratar(item, ler_sha)` roda no processo
    principal e é quem confere, move e grava. `ler_sha` tem a assinatura de `_hash_do_arquivo` e
    devolve o que já foi calculado; lê de novo o que mudou de tamanho ou de data desde então (e o
    que não estava na lista).
    """
    pedidos = [list(arquivos(item)) for item in itens]
    lidos: dict[Path, tuple] = {}
    proximo = 0

    def ler_sha(caminho: Path, checar: Callable, ao_ler: Callable[[int], None]) -> str:
        if caminho in lidos:
            dados, erro = lidos[caminho]
            if erro is not None:
                raise erro
            st = caminho.stat()
            if (st.st_size, st.st_mtime_ns) == dados[:2]:
                ao_ler(dados[0])  # a barra anda como se tivesse lido agora
                return dados[2]
        return _hash_do_arquivo(caminho, checar, ao_ler)

    def entregar(no_fim: bool = False) -> None:
        nonlocal proximo
        while proximo < len(itens) and all(c in lidos for c in pedidos[proximo]):
            # parando ou pausado: nada sai do lugar agora (no fim, quem trata espera ou para)
            if not no_fim and controle is not None and (controle.parado or controle.pausado):
                return
            proximo += 1
            tratar(itens[proximo - 1], ler_sha)

    def aplicar(caminho: Path, resultado: tuple) -> bool:
        lidos[caminho] = resultado
        entregar()
        return True

    def caiu(caminho: Path) -> None:
        aplicar(caminho, (None, OSError("o programa caiu ao ler este arquivo")))

    with nucleos.Equipe(forca, controle) as equipe:
        equipe.executar(
            dict.fromkeys(c for pedido in pedidos for c in pedido),
            _hash_no_processo,
            lambda caminho, em_voo: (caminho,),
            aplicar,
            caiu,
        )
    entregar(no_fim=True)


def copiar_conferido(
    abrir_origem: Callable,
    final: Path,
    sha256: str,
    data: datetime | None,
    fuso: datas.Fuso = None,
    checar: Callable = lambda: None,
    ao_ler: Callable[[int], None] = lambda n: None,
    tentativas: int = 2,
) -> str | None:
    """Copia para `final` conferindo o SHA-256. Devolve None se deu certo, ou o motivo da falha.

    Nunca substitui um arquivo que já existe com outro conteúdo. Grava num `.parcial` e só dá o
    nome final depois de conferido. Se a conferência falhar, tenta de novo (`tentativas`).
    """
    if final.exists():
        if _hash_do_arquivo(final, checar, lambda n: None) == sha256:
            return None  # a mesma foto já está lá (cópia de uma execução anterior)
        return "já existe outro arquivo com este nome na biblioteca (não foi substituído)"
    final.parent.mkdir(parents=True, exist_ok=True)
    parcial = final.with_name(final.name + SUFIXO_PARCIAL)
    motivo = None
    try:
        for _ in range(tentativas):
            h = hashlib.sha256()
            with abrir_origem() as origem, open(parcial, "wb") as copia:
                while bloco := origem.read(BLOCO):
                    checar()
                    h.update(bloco)
                    copia.write(bloco)
                    ao_ler(len(bloco))
            if h.hexdigest() != sha256:
                motivo = "o que foi lido da origem não bate com o conferido no passo 2 (SHA-256)"
                continue
            if _hash_do_arquivo(parcial, checar, ao_ler) != sha256:
                motivo = "a cópia gravada no disco não bate com a origem (SHA-256)"
                continue
            if data is not None:
                instante = datas.para_timestamp(data, fuso)
                os.utime(parcial, (instante, instante))
            os.replace(parcial, final)
            return None
        return motivo
    finally:
        if parcial.exists():
            parcial.unlink()


def _copiar_tudo(
    con,
    destino: Path,
    pendentes: list[tuple[Plano, Item]],
    fuso: datas.Fuso,
    cancelar: Controle | None,
    ao_progredir: inventario.ProgressoCallback | None,
    resultado: Resultado,
) -> None:
    por_fonte: dict[str, list[tuple[Plano, Item]]] = defaultdict(list)
    for plano, item in sorted(pendentes, key=lambda par: (par[1].ordem, par[1].arquivo_id)):
        por_fonte[item.caminho_fonte].append((plano, item))
    total = sum(item.tamanho for _, item in pendentes)
    medidor = inventario.Medidor(len(por_fonte), 2 * total, ao_progredir)  # ler + conferir
    ultimo_commit = time.monotonic()

    def checar() -> None:
        _checar(cancelar)

    for indice, (caminho_fonte, lista) in enumerate(por_fonte.items(), start=1):
        peso = 2 * sum(item.tamanho for _, item in lista)
        medidor.comecar(indice, Path(caminho_fonte).name, peso)
        medidor.ler_conteudo(peso)
        checar()
        try:
            zf = zipfile.ZipFile(caminho_fonte) if lista[0][1].de_zip else None
        except Exception as e:
            motivo = f"a origem não abre mais desde o passo 1 ({type(e).__name__}: {e})"
            for plano, _ in lista:
                _falhou(con, plano, motivo)
            medidor.terminar()
            con.commit()
            continue
        try:
            for n, (plano, item) in enumerate(lista, start=1):
                medidor.arquivos(n - 1, len(lista))
                abrir = (
                    partial(zf.open, item.caminho)
                    if zf is not None
                    else partial(open, Path(caminho_fonte) / item.caminho, "rb")
                )
                try:
                    motivo = copiar_conferido(
                        abrir,
                        destino / plano.caminho,
                        plano.sha256,
                        datas.de_texto(plano.data),
                        fuso,
                        checar,
                        medidor.leu,
                    )
                except Cancelado:
                    raise
                except OSError as e:
                    if e.errno == errno.ENOSPC:
                        raise SemEspaco(
                            "O disco da biblioteca encheu durante a cópia. O que já foi copiado "
                            "ficou guardado; libere espaço e rode o passo 3 de novo."
                        ) from e
                    motivo = f"{type(e).__name__}: {e}"
                except Exception as e:  # nada some: a falha fica registrada
                    motivo = f"{type(e).__name__}: {e}"
                if motivo is None:
                    agora = _agora()
                    con.execute(
                        "UPDATE biblioteca SET copiado_em = ?, erro = NULL WHERE sha256 = ?",
                        (agora, plano.sha256),
                    )
                    plano.copiado_em, plano.erro = agora, None
                    resultado.copiados_agora += 1
                    resultado.bytes_copiados_agora += item.tamanho
                else:
                    _falhou(con, plano, motivo)
                if time.monotonic() - ultimo_commit >= GRAVAR_A_CADA:
                    con.commit()
                    ultimo_commit = time.monotonic()
            medidor.arquivos(len(lista), len(lista))
        finally:
            if zf is not None:
                zf.close()
        medidor.terminar()
        con.commit()
        ultimo_commit = time.monotonic()


def _falhou(con, plano: Plano, motivo: str) -> None:
    con.execute("UPDATE biblioteca SET erro = ? WHERE sha256 = ?", (motivo, plano.sha256))
    plano.erro = motivo


def _marcar_copiados(con, itens: dict[str, Item], plano: dict[str, Plano]) -> None:
    """Regra 4: a foto que já está na biblioteca passa de `copiar` para `copiado`."""
    con.executemany(
        "UPDATE arquivos SET situacao = ? WHERE id = ?",
        [
            (
                duplicatas.COPIADO
                if sha in plano and plano[sha].copiado_em is not None
                else duplicatas.COPIAR,
                item.arquivo_id,
            )
            for sha, item in itens.items()
        ],
    )


# ---------- o passo 3 ----------


def organizar(
    destino: Path = inventario.DESTINO_PADRAO,
    *,
    simular: bool = False,
    fuso: datas.Fuso = None,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
) -> Resultado:
    """Passo 3: organiza por data, na biblioteca `destino`, o que o passo 2 mandou copiar.

    `simular` monta o plano e mostra o que seria feito, sem copiar nada. Ao parar, levanta
    `Cancelado`; o que já foi copiado fica gravado e a próxima execução continua dali.
    """
    destino = Path(destino).resolve()
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        raise SemConferencia("Faça primeiro os passos 1 e 2 nesta biblioteca.")
    try:
        if not simular:
            from backup_fotos import rearrumacao

            rearrumacao.acertar_interrompidas(con, destino)  # rearrumação que caiu no meio
        rodada = _rodada_conferida(con)
        itens = _carregar_itens(con, rodada)
        plano = _carregar_plano(con)
        fixo = any(p.copiado_em is not None for p in plano.values())
        if fixo:
            novos = [sha for sha in itens if sha not in plano]
            if novos:
                raise RodadaNova(
                    f"A biblioteca já foi organizada e há {inventario.numero(len(novos))} fotos ou "
                    "vídeos novos. Acrescentar o que é novo sem renumerar as pastas é a rodada "
                    "nova (etapa M8 do menu), que ainda não existe. Nada foi copiado."
                )
        else:
            lista = list(itens.values())
            jsons = _carregar_jsons(con, {i.json_id for i in lista if i.json_id})
            _ler_datas(con, lista, jsons, cancelar, ao_progredir)
            _datar(lista, jsons, fuso)
            plano = {p.sha256: p for p in planejar(lista, destino)}
            if not simular:
                _gravar_plano(con, list(plano.values()))
                con.commit()

        resultado = Resultado(manifesto.caminho(destino), destino, simular, _agora())
        _contar(resultado, plano)

        tiradas = {
            sha
            for (sha,) in con.execute("SELECT sha256 FROM biblioteca WHERE tirada_em IS NOT NULL")
        }
        pendentes: list[tuple[Plano, Item]] = []
        for sha, p in plano.items():
            if sha in tiradas:  # a pessoa tirou como repetida (F-10): não é copiada de novo
                continue
            if p.copiado_em is not None and not simular:
                if (destino / p.caminho).is_file():
                    continue
                p.copiado_em = None  # sumiu da biblioteca: copia de novo
                resultado.refeitos += 1
            elif p.copiado_em is not None:
                continue
            if sha in itens:
                pendentes.append((p, itens[sha]))
            else:
                resultado.sem_origem += 1
        resultado.ja_copiados = sum(1 for p in plano.values() if p.copiado_em is not None)
        resultado.a_copiar = len(pendentes)
        resultado.bytes_a_copiar = sum(item.tamanho for _, item in pendentes)
        try:
            resultado.espaco_livre = shutil.disk_usage(_existente(destino)).free
        except OSError:
            resultado.espaco_livre = None

        if simular:
            return resultado
        if not resultado.cabe:
            raise SemEspaco(
                f"Não cabe: faltam copiar {inventario.tamanho_legivel(resultado.bytes_a_copiar)} "
                f"e o disco da biblioteca tem {inventario.tamanho_legivel(resultado.espaco_livre)} "
                "livres (é preciso deixar 1 GiB de folga). Escolha outro disco. Nada foi copiado."
            )
        if resultado.refeitos:
            con.executemany(
                "UPDATE biblioteca SET copiado_em = NULL WHERE sha256 = ?",
                [(p.sha256,) for p, _ in pendentes],
            )
        try:
            _copiar_tudo(con, destino, pendentes, fuso, cancelar, ao_progredir, resultado)
        finally:
            _marcar_copiados(con, itens, plano)
            manifesto.gravar_meta(con, "organizacao_em", _agora())
            con.commit()
        resultado.falhas = [(p.caminho, p.erro) for p in plano.values() if p.erro]
        resultado.ja_copiados = sum(1 for p in plano.values() if p.copiado_em is not None)
    except Cancelado:
        con.commit()
        raise
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()

    from backup_fotos import relatorio  # o relatório lê o manifesto já fechado

    try:
        resultado.relatorio = relatorio.gerar(destino)[0]
    except Exception as e:  # as cópias já estão feitas: o relatório pode ser gerado no passo 4
        resultado.erro_relatorio = f"{type(e).__name__}: {e}"
    return resultado


def _existente(caminho: Path) -> Path:
    """O próprio caminho ou a pasta mais próxima que já existe (para medir o espaço livre)."""
    while not caminho.exists() and caminho.parent != caminho:
        caminho = caminho.parent
    return caminho


def _contar(resultado: Resultado, plano: dict[str, Plano]) -> None:
    por_pasta: Counter = Counter()
    for p in plano.values():
        resultado.fotos += p.tipo == "foto"
        resultado.videos += p.tipo == "video"
        resultado.bytes_total += p.tamanho or 0
        resultado.origens[p.origem_data] += 1
        por_pasta[p.pasta] += 1
    pastas = sorted(por_pasta)
    resultado.pastas = len(pastas)
    resultado.primeira_pasta = pastas[0] if pastas else None
    resultado.ultima_pasta = pastas[-1] if pastas else None


def ultimo_resultado(destino: Path) -> Resultado | None:
    """A biblioteca como está no manifesto, se alguma cópia já foi feita; senão None."""
    destino = Path(destino).resolve()
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        return None
    try:
        plano = _carregar_plano(con)
    finally:
        con.close()
    copiados = [p.copiado_em for p in plano.values() if p.copiado_em]
    if not copiados:
        return None
    resultado = Resultado(manifesto.caminho(destino), destino, False, max(copiados))
    resultado.do_manifesto = True
    _contar(resultado, plano)
    resultado.ja_copiados = len(copiados)
    resultado.a_copiar = sum(1 for p in plano.values() if not p.copiado_em)
    resultado.falhas = [(p.caminho, p.erro) for p in plano.values() if p.erro]
    return resultado


def formatar_resumo(resultado: Resultado) -> list[str]:
    """Resumo do passo 3 em português simples, usado pela linha de comando e pela janela."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    if resultado.simulacao:
        linhas = ["Passo 3, simulação (nada foi copiado ainda):"]
    else:
        quando = ""
        if resultado.do_manifesto:
            try:
                ultima = datetime.fromisoformat(resultado.feito_em)
                quando = f" (última cópia em {ultima:%d/%m/%Y %H:%M})"
            except ValueError:
                pass
        linhas = [f"Passo 3: biblioteca organizada em {resultado.destino}{quando}"]
    linhas.append(
        f"  na biblioteca: {numero(resultado.fotos)} fotos e {numero(resultado.videos)} vídeos "
        f"({tamanho(resultado.bytes_total)}) em {numero(resultado.pastas)} pastas"
    )
    if resultado.primeira_pasta:
        linhas.append(f"  pastas de “{resultado.primeira_pasta}” a “{resultado.ultima_pasta}”")
    linhas.append(
        "  data de cada um: "
        + " · ".join(
            f"{datas.NOMES_DAS_ORIGENS[o]}: {numero(resultado.origens[o])}"
            for o in datas.ORIGENS
            if resultado.origens[o]
        )
    )
    if resultado.simulacao:
        if resultado.a_copiar:
            ja = resultado.ja_copiados
            linhas.append(
                f"  a copiar: {numero(resultado.a_copiar)} ({tamanho(resultado.bytes_a_copiar)})"
                + (f"; já copiados: {numero(ja)}" if ja else "")
            )
        else:
            linhas.append("  nada a copiar: a biblioteca já está completa")
        if resultado.espaco_livre is not None and resultado.a_copiar:
            linhas.append(
                f"  livre no disco da biblioteca: {tamanho(resultado.espaco_livre)}"
                + ("" if resultado.cabe else ". NÃO CABE: escolha outro disco para a biblioteca.")
            )
    elif resultado.do_manifesto:
        if resultado.a_copiar:
            linhas.append(f"  faltam copiar: {numero(resultado.a_copiar)} (rode o passo 3 de novo)")
    elif resultado.copiados_agora or resultado.a_copiar:
        linhas.append(
            f"  copiados agora: {numero(resultado.copiados_agora)} "
            f"({tamanho(resultado.bytes_copiados_agora)}), cada cópia conferida pelo SHA-256"
        )
    else:
        linhas.append("  nada novo para copiar: a biblioteca já estava completa")
    if not resultado.simulacao and not resultado.do_manifesto:
        ja = resultado.ja_copiados - resultado.copiados_agora
        if ja:
            linhas.append(f"  já estavam na biblioteca: {numero(ja)}")
        if resultado.refeitos:
            linhas.append(f"  refeitos (tinham sumido da biblioteca): {numero(resultado.refeitos)}")
    if resultado.sem_origem:
        linhas.append(
            f"  {numero(resultado.sem_origem)} do plano não estão mais na última verificação "
            "(não foram copiados)"
        )
    if resultado.falhas:
        linhas.append(f"Atenção, {numero(len(resultado.falhas))} cópias falharam:")
        linhas += [f"  - {c}: {m}" for c, m in resultado.falhas[:MAX_FALHAS_LISTADAS]]
        if len(resultado.falhas) > MAX_FALHAS_LISTADAS:
            resto = len(resultado.falhas) - MAX_FALHAS_LISTADAS
            linhas.append(f"  ... e mais {numero(resto)} (todas estão no relatório)")
        linhas.append("  Rode o passo 3 de novo para tentar outra vez.")
    if resultado.erro_relatorio:
        linhas.append(
            f"O relatório não foi gerado ({resultado.erro_relatorio}); use o passo 4 para gerar."
        )
    if resultado.relatorio is not None:
        linhas.append(f"Relatório: {resultado.relatorio}")
    return linhas
