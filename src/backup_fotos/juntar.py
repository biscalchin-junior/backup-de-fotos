"""F-25, "Juntar e organizar pastas" (`docs/escopo-juntar-pastas.md`): sem Takeout.

A pessoa escolhe pastas de origem (quantas quiser), uma pasta de destino e a forma de organizar. O
programa só mostra o que vai fazer (quantos arquivos, quanto espaço) depois de ler tudo; só grava
depois da confirmação.

1. `analisar` (só lê): lista as fotos e vídeos das origens, lê cada um **uma vez** (SHA-256 e a data
   de dentro, em vários núcleos) e separa: o que é novo, o que é idêntico a outro (entra uma vez
   só), o que o destino já tem e o que a pessoa **retirou** do destino antes (volta só se ela
   pedir). Arquivo que não abriu (ex.: só na nuvem) vai para uma lista.
2. `juntar` (grava): copia cada novo para a pasta da forma escolhida, conferindo o SHA-256 da
   leitura e o da cópia gravada (`organizacao.copiar_conferido`). Nunca substitui nada. Falta de
   espaço: pausa e avisa. O registro (`juntadas`) fica no manifesto do destino.
3. `mandar_originais` (opcional, padrão "Não"): leva os originais para a quarentena do mesmo disco
   (`quarentena.py`), depois de ler o original e a cópia de novo e conferir. Dá para desfazer
   (`mover.desfazer`, operação do tipo `juntar`).

Formas: ano e mês (`2024/03 - março`), só ano, ano/mês/dia (`2024/03 - março/15`) e tudo numa
pasta só; em qualquer uma, dá para separar `Fotos` e `Vídeos`. Sem data de dentro, vale a do nome do
arquivo; sem nenhuma, a pasta `Sem data`. Destino que já tem a forma gravada mantém a dela.

Pastas de sistema e de programas, o disco inteiro, a quarentena e a área do programa não podem ser
origem (a proteção geral dessas pastas é o F-22).
"""

from __future__ import annotations

import errno
import hashlib
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from backup_fotos import (
    casamento,
    datas,
    duplicados,
    extracao,
    inventario,
    manifesto,
    mover,
    nucleos,
    organizacao,
    quarentena,
)
from backup_fotos.controle import Cancelado, Controle

ANO_MES = "ano_mes"
ANO = "ano"
ANO_MES_DIA = "ano_mes_dia"
PLANA = "plana"
FORMAS = (ANO_MES, ANO, ANO_MES_DIA, PLANA)
NOMES_DAS_FORMAS = {
    ANO_MES: "Ano e mês (2024\\03 - março)",
    ANO: "Só o ano (2024)",
    ANO_MES_DIA: "Ano, mês e dia (2024\\03 - março\\15)",
    PLANA: "Tudo numa pasta só, sem subpastas",
}
PASTA_FOTOS = "Fotos"
PASTA_VIDEOS = "Vídeos"
BLOCO = inventario.BLOCO
MAX_LISTADOS = mover.MAX_LISTADOS
META_FORMA = "juntar_forma"
META_SEPARAR = "juntar_separar"
MARGEM = organizacao.MARGEM_ESPACO
BLOQUEADAS = duplicados.PASTAS_DO_SISTEMA  # pastas que nunca são origem nem destino (testes trocam)


# ---------- o pedido ----------


@dataclass
class Pedido:
    origens: list[Path]
    destino: Path
    forma: str = ANO_MES
    separar: bool = False  # `Fotos` e `Vídeos` em pastas separadas, na raiz do destino

    def validar(self) -> None:
        if not self.origens:
            raise ValueError("Escolha pelo menos uma pasta de origem.")
        if self.forma not in FORMAS:
            raise ValueError(f"Forma de organizar desconhecida: {self.forma}.")
        destino = Path(self.destino).resolve()
        motivo = pasta_bloqueada(destino)
        if motivo:
            raise ValueError(f"A pasta de destino não pode ser usada: {motivo}.")
        for origem in self.origens:
            origem = Path(origem).resolve()
            motivo = pasta_bloqueada(origem)
            if motivo:
                raise ValueError(f"A pasta {origem} não pode ser origem: {motivo}.")
            if origem == destino or destino in origem.parents:
                raise ValueError(f"A pasta {origem} está dentro do destino: escolha outra.")


def pasta_bloqueada(pasta: Path) -> str | None:
    """Por que `pasta` nunca entra (origem ou destino), ou None se pode."""
    pasta = Path(pasta)
    if pasta == Path(pasta.anchor):
        return "é o disco inteiro"
    if any(p.casefold() in BLOQUEADAS for p in pasta.parts):
        return "é pasta do Windows ou de programas"
    if quarentena.dentro_da_quarentena(pasta):
        return "é a quarentena do programa"
    if any(p.casefold() == manifesto.PASTA for p in pasta.parts):
        return "é a área do programa"
    return None


def potencia(nivel: str = nucleos.NORMAL) -> nucleos.Potencia:
    """A potência da junção (a medida de velocidade fica separada: as pastas podem estar em
    outro disco)."""
    arquivo = nucleos.arquivo_da_medida().with_name("velocidade-juntar.json")
    return nucleos.Potencia(nivel, arquivo=arquivo)


# ---------- progresso ----------


@dataclass
class Progresso:
    fase: str  # listar | ler | copiar | quarentena
    feitos: int
    total: int  # 0 = ainda não se sabe
    bytes_feitos: int = 0
    bytes_total: int = 0
    atual: str = ""


ProgressoCallback = Callable[[Progresso], None]


class _Aviso:
    """Avisa o andamento no máximo a cada décimo de segundo."""

    def __init__(self, ao_progredir: ProgressoCallback | None) -> None:
        self.ao_progredir = ao_progredir
        self.ultimo = 0.0

    def __call__(self, p: Progresso, forcar: bool = False) -> None:
        if self.ao_progredir is None:
            return
        agora = time.monotonic()
        if forcar or agora - self.ultimo >= 0.1:
            self.ultimo = agora
            self.ao_progredir(p)


def _checar(controle: Controle | None) -> None:
    if controle is not None:
        controle.checar()


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------- 1. listar e ler ----------


@dataclass
class Achado:
    caminho: Path
    tipo: str  # foto | video
    tamanho: int
    mtime_ns: int


@dataclass
class Listagem:
    arquivos: list[Achado] = field(default_factory=list)
    erros: list[tuple[str, str]] = field(default_factory=list)  # (caminho, motivo)

    @property
    def bytes(self) -> int:
        return sum(a.tamanho for a in self.arquivos)


def listar(
    pedido: Pedido,
    controle: Controle | None = None,
    ao_progredir: ProgressoCallback | None = None,
) -> Listagem:
    """As fotos e vídeos das origens (sem repetir arquivo, sem entrar no destino)."""
    pedido.validar()
    destino = Path(pedido.destino).resolve()
    avisar = _Aviso(ao_progredir)
    listagem = Listagem()
    vistos: set[str] = set()
    for raiz in duplicados._raizes(pedido.origens):
        pilha = [raiz]
        while pilha:
            pasta = pilha.pop()
            try:
                with os.scandir(pasta) as it:
                    entradas = sorted(it, key=lambda e: e.name.casefold(), reverse=True)
            except OSError as e:
                listagem.erros.append((str(pasta), e.strerror or str(e)))
                continue
            for entrada in entradas:
                _checar(controle)
                try:
                    if entrada.is_dir(follow_symlinks=False):
                        sub = Path(entrada.path)
                        if (
                            not entrada.is_junction()
                            and sub != destino
                            and not duplicados.pasta_pulada(sub)
                        ):
                            pilha.append(sub)
                        continue
                    if not entrada.is_file(follow_symlinks=False):
                        continue
                    tipo = casamento.tipo_pelo_nome(entrada.name)
                    if tipo is None or tipo[0] not in ("foto", "video"):
                        continue
                    st = entrada.stat(follow_symlinks=False)
                except OSError as e:
                    listagem.erros.append((entrada.path, e.strerror or str(e)))
                    continue
                if entrada.path in vistos:
                    continue
                vistos.add(entrada.path)
                listagem.arquivos.append(
                    Achado(Path(entrada.path), tipo[0], st.st_size, st.st_mtime_ns)
                )
            avisar(Progresso("listar", len(listagem.arquivos), 0, atual=str(pasta)))
    return listagem


@dataclass
class Lido:
    achado: Achado
    sha256: str | None = None
    data: datetime | None = None
    origem_data: str = datas.SEM_DATA
    erro: str | None = None

    @property
    def caminho(self) -> Path:
        return self.achado.caminho


def _data_de_dentro(caminho: Path, tipo: str, cabecalho: bytes, tamanho: int):
    """(data de dentro, origem) do começo do arquivo; a foto que precisa dele inteiro é relida."""
    if tipo == "video":
        return datas.data_do_video(cabecalho), datas.VIDEO
    try:
        data = datas.data_do_exif(cabecalho, inteiro=len(cabecalho) >= tamanho)
    except datas.FaltaDados:
        if tamanho > datas.LIMITE_LEITURA_INTEIRA:
            return None, None
        data = datas.data_do_exif(caminho.read_bytes())
    return data, datas.EXIF


def _ler(caminho: Path, tipo: str):
    """Lê o arquivo uma vez: ((tamanho, mtime, SHA-256, data de dentro, origem), erro).

    Roda em outro processo (`nucleos.Equipe`) ou no principal.
    """
    nucleos.checar()
    try:
        st = caminho.stat()
        h = hashlib.sha256()
        cabecalho = bytearray()
        with open(caminho, "rb") as arquivo:
            while bloco := arquivo.read(BLOCO):
                nucleos.checar()
                h.update(bloco)
                if len(cabecalho) < datas.BYTES_CABECALHO:
                    cabecalho += bloco[: datas.BYTES_CABECALHO - len(cabecalho)]
                nucleos.leu(len(bloco))
        data, origem = _data_de_dentro(caminho, tipo, bytes(cabecalho), st.st_size)
    except OSError as e:
        return None, e
    return (st.st_size, st.st_mtime_ns, h.hexdigest(), datas.para_texto(data), origem), None


def _texto_do_erro(e: OSError) -> str:
    if getattr(e, "winerror", None) in (362, 395) or e.errno == errno.EINVAL:
        return (
            f"não abriu ({e.strerror or e}); pode estar só na nuvem (OneDrive): deixe-o baixar "
            "e rode de novo"
        )
    return f"não abriu ({type(e).__name__}: {e.strerror or e})"


def _ler_tudo(
    achados: list[Achado],
    controle: Controle | None,
    avisar: _Aviso,
    potencia: nucleos.Potencia | None,
) -> list[Lido]:
    lidos = [Lido(a) for a in achados]
    total_bytes = sum(a.tamanho for a in achados)
    estado = {"feitos": 0, "bytes": 0}

    def andamento(forcar: bool = False) -> None:
        avisar(
            Progresso("ler", estado["feitos"], len(achados), estado["bytes"], total_bytes),
            forcar,
        )

    def aplicar_um(lido: Lido, resultado: tuple) -> None:
        dados, erro = resultado
        if erro is not None:
            lido.erro = _texto_do_erro(erro) if isinstance(erro, OSError) else str(erro)
        else:
            tamanho, mtime_ns, sha, data_texto, origem = dados
            lido.achado = Achado(lido.achado.caminho, lido.achado.tipo, tamanho, mtime_ns)
            lido.sha256 = sha
            data_conteudo = datas.local(datas.de_texto(data_texto))
            lido.data, lido.origem_data = datas.escolher(
                data_conteudo, origem, None, lido.achado.caminho.name
            )
        estado["feitos"] += 1

    if potencia is None:
        for lido in lidos:
            _checar(controle)
            aplicar_um(lido, _ler(lido.achado.caminho, lido.achado.tipo))
            estado["bytes"] += lido.achado.tamanho
            andamento()
        andamento(True)
        return lidos

    def aplicar(i: int, resultado: tuple) -> bool:
        aplicar_um(lidos[i], resultado)
        andamento()
        return True

    def caiu(i: int) -> None:
        aplicar(i, (None, "o programa caiu ao ler este arquivo"))

    def ao_ler(nbytes: int) -> None:
        estado["bytes"] += nbytes

    with nucleos.prioridade_baixa(), nucleos.Equipe(potencia, controle, ao_ler) as equipe:
        equipe.executar(
            range(len(lidos)),
            _ler,
            lambda i, em_voo: (lidos[i].achado.caminho, lidos[i].achado.tipo),
            aplicar,
            caiu,
        )
    andamento(True)
    return lidos


# ---------- o destino: forma e o que já tem ----------


def forma_do_destino(destino: Path) -> tuple[str, bool] | None:
    """(forma, separar) que o destino já tem, ou None se ele é novo.

    Vale a gravada pela primeira junção; uma biblioteca do passo 1 (sem forma gravada) é Ano/Mês.
    """
    con = manifesto.abrir_se_existir(Path(destino).resolve())
    if con is None:
        return None
    try:
        forma = manifesto.ler_meta(con, META_FORMA)
        if forma in FORMAS:
            return forma, manifesto.ler_meta(con, META_SEPARAR) == "1"
        if con.execute("SELECT 1 FROM biblioteca WHERE copiado_em IS NOT NULL LIMIT 1").fetchone():
            return ANO_MES, False
    finally:
        con.close()
    return None


def _conhecidas(destino: Path) -> dict[str, tuple[str, bool]]:
    """sha256 → (caminho relativo, está lá agora?) do que o destino já recebeu pelo programa."""
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        return {}
    try:
        linhas = con.execute("SELECT sha256, caminho FROM juntadas").fetchall()
        linhas += con.execute(
            "SELECT sha256, caminho FROM biblioteca WHERE copiado_em IS NOT NULL AND parte = 1"
        ).fetchall()
    finally:
        con.close()
    achadas: dict[str, tuple[str, bool]] = {}
    for sha, relativo in linhas:
        if sha not in achadas or (destino / relativo).is_file():
            achadas[sha] = (relativo, (destino / relativo).is_file())
    return achadas


# ---------- 2. a análise (o que vai acontecer) ----------


@dataclass
class Analise:
    pedido: Pedido
    destino: Path
    forma: str
    separar: bool
    forma_herdada: bool  # o destino já tinha forma: a escolha da pessoa não valeu
    listagem: Listagem
    lidos: list[Lido]
    novos: list[Lido] = field(default_factory=list)  # um por conteúdo ainda não no destino
    ja_la: list[Lido] = field(default_factory=list)  # o destino já tem (um por conteúdo)
    retiradas: list[Lido] = field(default_factory=list)  # o destino já teve e a pessoa tirou
    identicas: int = 0  # cópias extras (mesmo conteúdo) dentro das próprias origens
    sem_leitura: list[tuple[str, str]] = field(default_factory=list)
    conhecidas: dict[str, tuple[str, bool]] = field(default_factory=dict)
    livre: int | None = None

    @property
    def bytes_novos(self) -> int:
        return sum(lido.achado.tamanho for lido in self.novos)

    @property
    def bytes_retiradas(self) -> int:
        return sum(lido.achado.tamanho for lido in self.retiradas)

    def a_copiar(self, voltar_retiradas: bool = False) -> tuple[int, int]:
        """(arquivos, bytes) que a cópia grava."""
        n = len(self.novos) + (len(self.retiradas) if voltar_retiradas else 0)
        return n, self.bytes_novos + (self.bytes_retiradas if voltar_retiradas else 0)

    def cabe(self, voltar_retiradas: bool = False) -> bool:
        """Cabe no disco, deixando 1 GiB de folga (não sabe medir: diz que cabe)."""
        if self.livre is None:
            return True
        return self.livre >= self.a_copiar(voltar_retiradas)[1] + organizacao.MARGEM_ESPACO


def analisar(
    pedido: Pedido,
    *,
    controle: Controle | None = None,
    ao_progredir: ProgressoCallback | None = None,
    potencia: nucleos.Potencia | None = None,
) -> Analise:
    """Lista e lê tudo, sem gravar nada (nem no destino). Ao parar, levanta `Cancelado`."""
    pedido.validar()
    destino = Path(pedido.destino).resolve()
    listagem = listar(pedido, controle, ao_progredir)
    avisar = _Aviso(ao_progredir)
    lidos = _ler_tudo(listagem.arquivos, controle, avisar, potencia)
    herdada = forma_do_destino(destino)
    forma, separar = herdada if herdada else (pedido.forma, pedido.separar)
    analise = Analise(pedido, destino, forma, separar, herdada is not None, listagem, lidos)
    analise.conhecidas = _conhecidas(destino)
    vistos: set[str] = set()
    for lido in lidos:
        if lido.erro is not None:
            analise.sem_leitura.append((str(lido.caminho), lido.erro))
            continue
        if lido.sha256 in vistos:
            analise.identicas += 1
            continue
        vistos.add(lido.sha256)
        conhecida = analise.conhecidas.get(lido.sha256)
        if conhecida is None:
            analise.novos.append(lido)
        elif conhecida[1]:
            analise.ja_la.append(lido)
        else:
            analise.retiradas.append(lido)
    analise.livre = extracao.livre(destino)
    return analise


def formatar_analise(analise: Analise, voltar_retiradas: bool = False) -> list[str]:
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    n, nbytes = analise.a_copiar(voltar_retiradas)
    linhas = [
        f"Achei {numero(len(analise.listagem.arquivos))} fotos e vídeos "
        f"({tamanho(analise.listagem.bytes)}) nas pastas escolhidas.",
        f"Vão ser copiados: {numero(n)} arquivos, {tamanho(nbytes)}.",
    ]
    if analise.identicas:
        linhas.append(
            f"  {numero(analise.identicas)} são cópias idênticas de outro arquivo das origens: "
            "entram uma vez só."
        )
    if analise.ja_la:
        linhas.append(f"  {numero(len(analise.ja_la))} já estão no destino: não são copiados.")
    if analise.retiradas:
        linhas.append(
            f"  {numero(len(analise.retiradas))} já estiveram no destino e foram retirados "
            f"({tamanho(analise.bytes_retiradas)}): "
            + (
                "voltam, como você pediu."
                if voltar_retiradas
                else "não voltam, a menos que você peça."
            )
        )
    if analise.livre is not None:
        linhas.append(
            f"Espaço livre no disco do destino: {tamanho(analise.livre)} (o programa deixa "
            f"{tamanho(organizacao.MARGEM_ESPACO)} de folga)."
        )
        if not analise.cabe(voltar_retiradas):
            linhas.append("NÃO CABE: escolha outro disco de destino ou libere espaço.")
    nome = NOMES_DAS_FORMAS[analise.forma]
    separado = " (fotos e vídeos em pastas separadas)" if analise.separar else ""
    herdada = " — a forma que este destino já tem" if analise.forma_herdada else ""
    linhas.append(f"Forma de organizar: {nome}{separado}{herdada}.")
    if analise.sem_leitura:
        linhas.append(
            f"Atenção, {numero(len(analise.sem_leitura))} arquivos não puderam ser lidos:"
        )
        linhas += [f"  - {o}: {m}" for o, m in analise.sem_leitura[:MAX_LISTADOS]]
        if len(analise.sem_leitura) > MAX_LISTADOS:
            linhas.append(f"  ... e mais {numero(len(analise.sem_leitura) - MAX_LISTADOS)}")
    if analise.listagem.erros:
        linhas.append(
            f"Atenção, {numero(len(analise.listagem.erros))} pastas ou arquivos não lidos:"
        )
        linhas += [f"  - {o}: {m}" for o, m in analise.listagem.erros[:MAX_LISTADOS]]
    return linhas


# ---------- o plano (onde cada arquivo fica) ----------


def pasta_de(data: datetime | None, tipo: str, forma: str, separar: bool) -> str:
    """Pasta relativa (com `/`) de um arquivo; vazia na raiz do destino."""
    partes: list[str] = []
    if separar:
        partes.append(PASTA_FOTOS if tipo == "foto" else PASTA_VIDEOS)
    if forma != PLANA:
        if data is None:
            partes.append(organizacao.PASTA_SEM_DATA)
        else:
            partes.append(f"{data.year:04d}")
            if forma in (ANO_MES, ANO_MES_DIA):
                partes.append(f"{data.month:02d} - {organizacao.MESES[data.month - 1]}")
            if forma == ANO_MES_DIA:
                partes.append(f"{data.day:02d}")
    return "/".join(partes)


@dataclass
class Copia:
    lido: Lido
    relativo: str
    ja_esta: bool = (
        False  # um arquivo idêntico já está nesse caminho (retomada de uma cópia que caiu)
    )


def planejar(analise: Analise, voltar_retiradas: bool = False) -> list[Copia]:
    """Onde cada um fica (só cálculo e conferência de nomes no disco). Nome igual vira ` (2)`."""
    destino = analise.destino
    escolhidos = analise.novos + (analise.retiradas if voltar_retiradas else [])
    itens = {}
    for ordem, lido in enumerate(escolhidos):
        itens[lido.sha256] = organizacao.Item(
            sha256=lido.sha256,
            arquivo_id=0,
            fonte_id=0,
            tipo_fonte="pasta",
            ordem=ordem,
            caminho_fonte=str(lido.caminho.parent),
            caminho=lido.caminho.name,
            tamanho=lido.achado.tamanho,
            tipo=lido.achado.tipo,
            formato=None,
            json_id=None,
            data_conteudo=None,
            origem_conteudo=None,
            data_lida_em=None,
            data=lido.data,
            origem_data=lido.origem_data,
        )
    por_sha = {lido.sha256: lido for lido in escolhidos}
    usados: set[str] = set()
    plano: list[Copia] = []
    for item in organizacao._em_ordem(list(itens.values())):
        lido = por_sha[item.sha256]
        pasta = pasta_de(item.data, item.tipo, analise.forma, analise.separar)
        sobra = organizacao.sobra_do_nome(destino, pasta)
        repeticao = 1
        while True:
            nome = organizacao.nome_do_arquivo(item, sobra, repeticao)
            relativo = f"{pasta}/{nome}" if pasta else nome
            final = destino / relativo
            ja_esta = False
            if relativo.casefold() not in usados:
                if not final.exists():
                    break
                if (
                    final.is_file()
                    and final.stat().st_size == item.tamanho
                    and organizacao._hash_do_arquivo(final, lambda: None, lambda n: None)
                    == item.sha256
                ):
                    ja_esta = True
                    break
            repeticao += 1
        usados.add(relativo.casefold())
        plano.append(Copia(lido, relativo, ja_esta))
    return plano


# ---------- 3. juntar (grava) ----------


@dataclass
class Resultado:
    destino: Path
    forma: str
    feito_em: str
    copiados: int = 0
    bytes_copiados: int = 0
    ja_estavam: int = 0  # o arquivo certo já estava no caminho (retomada)
    voltaram: int = 0  # retirados antes e copiados de novo
    falhas: list[tuple[str, str]] = field(default_factory=list)  # (origem, motivo)
    pausas_por_espaco: int = 0
    destinos: dict[str, str] = field(default_factory=dict)  # sha256 → caminho relativo no destino
    verificados: set[str] = field(default_factory=set)  # sha256 conferidos nesta rodada


class SemEspaco(organizacao.SemEspaco):
    """O disco do destino não tem espaço para a junção."""


def _esperar_espaco(
    destino: Path,
    tamanho: int,
    restante: int,
    controle: Controle | None,
    ao_encher: Callable[[extracao.Falta], None] | None,
    resultado: Resultado,
    cheio: bool = False,
) -> None:
    """Antes de gravar: com menos de 1 GiB de folga, pausa e avisa (ou para com `SemEspaco`)."""
    while True:
        agora = extracao.livre(destino)
        if not cheio and (agora is None or agora - tamanho >= organizacao.MARGEM_ESPACO):
            return
        cheio = False
        falta = extracao.Falta(
            disco=destino.anchor or str(destino), livre=agora or 0, faltam=max(tamanho, restante)
        )
        resultado.pausas_por_espaco += 1
        if ao_encher is None or controle is None:
            raise SemEspaco(
                f"O disco {falta.disco} do destino encheu (livre: "
                f"{inventario.tamanho_legivel(falta.livre)}; é preciso deixar 1 GiB de folga). "
                "O que "
                "já foi copiado ficou guardado; libere espaço e rode de novo."
            )
        controle.pausar()
        ao_encher(falta)
        controle.checar()  # espera o "continuar" (ou levanta Cancelado)


def _registrar(con, c: Copia, agora: str) -> None:
    lido = c.lido
    con.execute(
        "INSERT OR REPLACE INTO juntadas (sha256, caminho, tamanho, tipo, data, origem_data,"
        " origem, copiado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            lido.sha256,
            c.relativo,
            lido.achado.tamanho,
            lido.achado.tipo,
            datas.para_texto(lido.data),
            lido.origem_data,
            str(lido.caminho),
            agora,
        ),
    )


def juntar(
    analise: Analise,
    voltar_retiradas: bool = False,
    *,
    controle: Controle | None = None,
    ao_progredir: ProgressoCallback | None = None,
    ao_encher: Callable[[extracao.Falta], None] | None = None,
) -> Resultado:
    """Copia os novos (e, se pedido, os retirados) para o destino, conferindo cada um.

    Ao parar, levanta `Cancelado`; o que já foi copiado fica registrado e a próxima análise o
    reconhece. Nada no destino é substituído.
    """
    destino = analise.destino
    resultado = Resultado(destino, analise.forma, _agora())
    n, total = analise.a_copiar(voltar_retiradas)
    livre = extracao.livre(destino)
    if livre is not None and livre < total + MARGEM:
        raise SemEspaco(
            f"Não cabe: faltam {inventario.tamanho_legivel(total + MARGEM - livre)} no disco "
            f"{destino.anchor or destino} (a cópia usa {inventario.tamanho_legivel(total)} e o "
            "programa deixa 1 GiB de folga)."
        )
    for lido in analise.ja_la:
        resultado.destinos[lido.sha256] = analise.conhecidas[lido.sha256][0]
    plano = planejar(analise, voltar_retiradas)
    retiradas = {lido.sha256 for lido in analise.retiradas}
    avisar = _Aviso(ao_progredir)
    con = manifesto.abrir(destino)
    ultimo_commit = time.monotonic()
    feitos = 0
    bytes_feitos = 0
    try:
        if manifesto.ler_meta(con, META_FORMA) not in FORMAS:
            manifesto.gravar_meta(con, META_FORMA, analise.forma)
            manifesto.gravar_meta(con, META_SEPARAR, "1" if analise.separar else "0")
            con.commit()

        def checar() -> None:
            _checar(controle)

        def ao_ler(nbytes: int) -> None:
            nonlocal bytes_feitos
            bytes_feitos += nbytes
            avisar(Progresso("copiar", feitos, n, bytes_feitos, total * 3, atual))

        atual = ""
        for c in plano:
            checar()
            lido = c.lido
            atual = str(lido.caminho)
            avisar(Progresso("copiar", feitos, n, bytes_feitos, total * 3, atual), True)
            final = destino / c.relativo
            motivo = None
            if not c.ja_esta:
                restante = total - resultado.bytes_copiados
                cheio = False
                while True:
                    _esperar_espaco(
                        destino,
                        lido.achado.tamanho,
                        restante,
                        controle,
                        ao_encher,
                        resultado,
                        cheio,
                    )
                    try:
                        motivo = organizacao.copiar_conferido(
                            partial(open, lido.caminho, "rb"),
                            final,
                            lido.sha256,
                            lido.data,
                            None,
                            checar,
                            ao_ler,
                        )
                    except OSError as e:
                        if e.errno == errno.ENOSPC:
                            cheio = True
                            continue
                        motivo = f"não deu para copiar ({type(e).__name__}: {e.strerror or e})"
                    break
            if motivo is not None:
                resultado.falhas.append((str(lido.caminho), motivo))
                continue
            _registrar(con, c, _agora())
            resultado.destinos[lido.sha256] = c.relativo
            resultado.verificados.add(lido.sha256)
            if c.ja_esta:
                resultado.ja_estavam += 1
            else:
                resultado.copiados += 1
                resultado.bytes_copiados += lido.achado.tamanho
                resultado.voltaram += lido.sha256 in retiradas
            feitos += 1
            if time.monotonic() - ultimo_commit >= organizacao.GRAVAR_A_CADA:
                con.commit()
                ultimo_commit = time.monotonic()
        avisar(Progresso("copiar", feitos, n, bytes_feitos, total * 3, ""), True)
        return resultado
    finally:
        con.commit()
        con.close()


def _por_motivo(falhas: list[tuple[str, str]]) -> list[str]:
    """Linhas do resumo: cada motivo com quantos arquivos, e alguns exemplos."""
    numero = inventario.numero
    grupos: dict[str, list[str]] = {}
    for origem, motivo in falhas:
        grupos.setdefault(motivo, []).append(origem)
    linhas: list[str] = []
    mostrados = 0
    for motivo, origens in sorted(grupos.items(), key=lambda g: -len(g[1])):
        linhas.append(f"  {numero(len(origens))} arquivo(s): {motivo}")
        for origem in origens:
            if mostrados >= MAX_LISTADOS:
                break
            linhas.append(f"    - {origem}")
            mostrados += 1
    if len(falhas) > mostrados:
        linhas.append(f"    ... e mais {numero(len(falhas) - mostrados)}")
    return linhas


def formatar_resumo(
    resultado: Resultado, analise: Analise | None = None, na_quarentena: bool = False
) -> list[str]:
    """O resumo do fim: quantos foram, quantos não e por quê, como tentar de novo e os originais."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    sem_leitura = analise.sem_leitura if analise is not None else []
    nao_copiados = [*sem_leitura, *resultado.falhas]
    linhas = [
        "RESUMO",
        f"Copiados e conferidos: {numero(resultado.copiados)} fotos e vídeos "
        f"({tamanho(resultado.bytes_copiados)}) em {resultado.destino}, cada um conferido pelo "
        "SHA-256 (o que foi lido e o que foi gravado).",
    ]
    if resultado.voltaram:
        linhas.append(f"  {numero(resultado.voltaram)} eram retirados do destino e voltaram.")
    if resultado.ja_estavam:
        linhas.append(f"  {numero(resultado.ja_estavam)} já estavam no lugar (retomada).")
    if analise is not None and analise.identicas:
        linhas.append(
            f"  {numero(analise.identicas)} eram cópias idênticas de outro arquivo das origens: "
            "entraram uma vez só (não é falha)."
        )
    if resultado.pausas_por_espaco:
        linhas.append(
            f"  o disco encheu {numero(resultado.pausas_por_espaco)} vez(es) e o trabalho pausou."
        )
    if not nao_copiados:
        linhas.append("Não copiados: nenhum.")
    else:
        linhas.append(f"Não copiados: {numero(len(nao_copiados))}, por estes motivos:")
        if sem_leitura:
            linhas += _por_motivo([(o, f"não deu para ler: {m}") for o, m in sem_leitura])
        if resultado.falhas:
            linhas += _por_motivo(resultado.falhas)
        linhas.append(
            "Para tentar de novo: clique em “Ver o que vai acontecer” e depois em “Juntar agora”. "
            "O que já foi copiado é pulado; só o que faltou é tentado outra vez. Se o motivo for "
            "arquivo que não abre agora (na nuvem, em uso ou sem permissão), resolva isso antes."
        )
    if na_quarentena:
        linhas.append(
            "Originais: os que foram para a quarentena estão listados abaixo; nada foi apagado e "
            "dá para desfazer. Os demais continuam onde estavam."
        )
    else:
        linhas.append(
            "Os originais não foram mexidos e nada foi apagado. Mandar os originais para a "
            "quarentena só acontece se você pedir (padrão “Não”); mesmo lá, nada é apagado de vez: "
            "quem apaga a quarentena é você."
        )
    return linhas


# ---------- 4. originais para a quarentena (opcional) ----------


@dataclass
class ResultadoQuarentena:
    a_mandar: int = 0
    bytes_a_mandar: int = 0
    mandados: int = 0
    bytes_mandados: int = 0
    falhas: list[tuple[str, str]] = field(default_factory=list)
    operacao: int | None = None
    pasta: str | None = None
    quarentenas: list[str] = field(default_factory=list)


def originais_elegiveis(analise: Analise, resultado: Resultado) -> list[Lido]:
    """Os originais com cópia no destino: os que foram lidos e cujo conteúdo está lá."""
    return [
        lido for lido in analise.lidos if lido.erro is None and lido.sha256 in resultado.destinos
    ]


def mandar_originais(
    analise: Analise,
    resultado: Resultado,
    *,
    mover_arquivo: Callable[[Path, Path], None] | None = None,
    controle: Controle | None = None,
    ao_progredir: ProgressoCallback | None = None,
    potencia: nucleos.Potencia | None = None,
) -> ResultadoQuarentena:
    """Leva para a quarentena os originais que têm cópia conferida no destino.

    Antes de cada um sair, ele é lido de novo (tem de bater com o SHA-256 da análise) e a cópia no
    destino também (a copiada agora já foi conferida na gravação; a que já estava é lida de novo).
    Tudo o que sai fica numa operação `juntar` (desfazer: `mover.desfazer`).
    """
    destino = analise.destino
    mover_arquivo = mover_arquivo or mover.trocar_de_pasta
    elegiveis = originais_elegiveis(analise, resultado)
    saida = ResultadoQuarentena(
        a_mandar=len(elegiveis), bytes_a_mandar=sum(e.achado.tamanho for e in elegiveis)
    )
    if not elegiveis:
        return saida
    con = manifesto.abrir(destino)
    avisar = _Aviso(ao_progredir)
    sem_quarentena: dict[Path, str] = {}
    conferidas: dict[str, bool] = {}
    feitos = 0
    bytes_feitos = 0

    def checar() -> None:
        _checar(controle)

    def leu(nbytes: int) -> None:
        nonlocal bytes_feitos
        bytes_feitos += nbytes

    def a_ler(lido: Lido) -> list[Path]:
        pedidos = [lido.caminho]
        if lido.sha256 not in resultado.verificados:
            pedidos.append(destino / resultado.destinos[lido.sha256])
        return pedidos

    def copia_confere(lido: Lido, ler_sha: Callable) -> str | None:
        sha = lido.sha256
        if sha not in conferidas:
            arquivo = destino / resultado.destinos[sha]
            if not arquivo.is_file():
                conferidas[sha] = False
            elif sha in resultado.verificados:
                conferidas[sha] = arquivo.stat().st_size == lido.achado.tamanho
            else:
                conferidas[sha] = ler_sha(arquivo, checar, leu) == sha
        if not conferidas[sha]:
            return "a cópia no destino não existe ou não bate (SHA-256); o original fica"
        return None

    def tratar(item: tuple[int, Lido], ler_sha: Callable) -> None:
        nonlocal feitos
        n, lido = item
        avisar(
            Progresso(
                "quarentena",
                n,
                len(elegiveis),
                bytes_feitos,
                saida.bytes_a_mandar,
                str(lido.caminho),
            )
        )
        checar()
        try:
            st = lido.caminho.stat()
            if (st.st_size, st.st_mtime_ns) != (lido.achado.tamanho, lido.achado.mtime_ns):
                saida.falhas.append((str(lido.caminho), "mudou desde a leitura; o original fica"))
                return
            if ler_sha(lido.caminho, checar, leu) != lido.sha256:
                saida.falhas.append(
                    (str(lido.caminho), "mudou: o SHA-256 não bate; o original fica")
                )
                return
            motivo = copia_confere(lido, ler_sha)
        except Cancelado:
            raise
        except OSError as e:
            saida.falhas.append((str(lido.caminho), f"não deu para ler ({e.strerror or e})"))
            return
        if motivo is not None:
            saida.falhas.append((str(lido.caminho), motivo))
            return
        _mandar_um(con, lido, resultado.destinos[lido.sha256], saida, sem_quarentena, mover_arquivo)
        feitos += 1

    try:
        itens = list(enumerate(elegiveis))
        if potencia is None:
            for item in itens:
                tratar(item, organizacao._hash_do_arquivo)
        else:
            with nucleos.prioridade_baixa():
                organizacao.conferir_em_processos(
                    itens, lambda it: a_ler(it[1]), tratar, potencia, controle
                )
        avisar(
            Progresso(
                "quarentena", len(elegiveis), len(elegiveis), bytes_feitos, saida.bytes_a_mandar
            ),
            True,
        )
    finally:
        if saida.operacao is not None:
            con.execute(
                "UPDATE operacoes SET terminada_em = ? WHERE id = ?", (_agora(), saida.operacao)
            )
            vazia = not con.execute(
                "SELECT 1 FROM operacao_itens WHERE operacao_id = ? LIMIT 1", (saida.operacao,)
            ).fetchone()
            if vazia:  # nada saiu do lugar: não há o que desfazer
                con.execute("DELETE FROM operacoes WHERE id = ?", (saida.operacao,))
                saida.operacao = None
        con.commit()
        con.close()
    return saida


def _mandar_um(
    con,
    lido: Lido,
    relativo: str,
    saida: ResultadoQuarentena,
    sem_quarentena: dict[Path, str],
    mover_arquivo: Callable[[Path, Path], None],
) -> None:
    if saida.operacao is None:
        saida.pasta = mover._pasta_da_operacao(con)
        saida.operacao = con.execute(
            "INSERT INTO operacoes (tipo, iniciada_em, pasta) VALUES (?, ?, ?)",
            (mover.JUNTAR, _agora(), saida.pasta),
        ).lastrowid
    original = lido.caminho
    alvo = quarentena.destino_de(original, saida.pasta)
    motivo = mover._preparar_alvo(alvo, sem_quarentena)
    if motivo is not None:
        saida.falhas.append((str(original), motivo))
        return
    item = con.execute(
        "INSERT INTO operacao_itens (operacao_id, original, sha256, tamanho, mtime_ns, copia,"
        " situacao, quarentena) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            saida.operacao,
            str(original),
            lido.sha256,
            lido.achado.tamanho,
            lido.achado.mtime_ns,
            relativo,
            mover.ENVIANDO,
            str(alvo),
        ),
    ).lastrowid
    con.commit()  # anotado antes: se o programa cair no meio, o desfazer sabe
    erro = None
    try:
        mover_arquivo(original, alvo)
    except Exception as e:
        erro = str(e) or type(e).__name__
    if original.exists():
        con.execute("DELETE FROM operacao_itens WHERE id = ?", (item,))
        quarentena.limpar_pastas_vazias(alvo.parent, quarentena.base_de(alvo) or alvo.parent)
        con.commit()
        saida.falhas.append(
            (str(original), f"não foi para a quarentena ({erro or 'continua no lugar'}); fica")
        )
        return
    con.execute(
        "UPDATE operacao_itens SET situacao = ?, feito_em = ?, erro = ? WHERE id = ?",
        (mover.NA_QUARENTENA, _agora(), erro, item),
    )
    con.commit()
    saida.mandados += 1
    saida.bytes_mandados += lido.achado.tamanho
    base = quarentena.base_de(alvo)
    if base is not None and str(base / saida.pasta) not in saida.quarentenas:
        saida.quarentenas.append(str(base / saida.pasta))
    if erro or not alvo.is_file():
        saida.falhas.append(
            (
                str(original),
                f"saiu do lugar, mas confira a quarentena ({erro or 'não apareceu lá'})",
            )
        )


def formatar_quarentena(saida: ResultadoQuarentena) -> list[str]:
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    linhas = [
        f"Quarentena: {numero(saida.mandados)} originais ({tamanho(saida.bytes_mandados)}) "
        "saíram do lugar, cada um conferido antes pelo SHA-256 (o original e a cópia no destino)."
    ]
    linhas += [f"  estão em: {pasta}" for pasta in saida.quarentenas]
    if saida.falhas:
        linhas.append(f"Atenção, {numero(len(saida.falhas))} ficaram no lugar:")
        linhas += [f"  - {o}: {m}" for o, m in saida.falhas[:MAX_LISTADOS]]
        if len(saida.falhas) > MAX_LISTADOS:
            linhas.append(f"  ... e mais {numero(len(saida.falhas) - MAX_LISTADOS)}")
    if saida.mandados:
        linhas.append(
            "Para pôr de volta: Desfazer nesta janela. O programa nunca apaga a quarentena: quem "
            "apaga, quando quiser, é você, no Explorer."
        )
    return linhas


def desfazer(
    destino: Path,
    *,
    controle: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
) -> mover.ResultadoDesfazer:
    """Põe de volta os originais da última operação ainda não desfeita deste destino."""
    return mover.desfazer(destino, cancelar=controle, ao_progredir=ao_progredir)
