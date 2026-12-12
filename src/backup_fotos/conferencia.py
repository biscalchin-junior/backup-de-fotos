"""Passo 2 da janela, "Extrair e tirar duplicados" (F-02 M3): Etapas 3 e 4 do roteiro.

Lê de novo, direto dos zips (e das pastas soltas), cada foto e vídeo verificado no passo 1:

- Etapa 3 (`validacao.py`): confere se o conteúdo é mesmo uma foto ou um vídeo inteiro. A mesma
  foto em várias pastas (mesmo SHA-256) é conferida uma vez só, e o resultado fica guardado no
  manifesto: rodar de novo não lê o que já foi conferido.
- Pasta solta: calcula o SHA-256 de cada foto e vídeo (o passo 1 só lista).
- Etapa 4 (`duplicatas.py`): decide o estado de cada arquivo (copiar, duplicata, corrompido,
  ignorado) e guarda no manifesto, com o álbum de cada cópia.

**Nada é copiado ainda**: a cópia para a biblioteca é o passo 3 (Etapa 6). A origem é só leitura.
Pode ser pausado, continuado e parado (`Controle`); o que terminou fica gravado.
"""

from __future__ import annotations

import hashlib
import shutil
import time
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from backup_fotos import casamento, duplicatas, inventario, manifesto, validacao
from backup_fotos.controle import Cancelado, Controle

BLOCO = inventario.BLOCO
GRAVAR_A_CADA = 2.0  # segundos entre uma gravação parcial e outra (o que terminou não se perde)
MAX_CORROMPIDOS_LISTADOS = 50


class SemVerificacao(Exception):
    """O passo 1 ainda não rodou (ou não terminou) para esta biblioteca."""


@dataclass
class Resultado:
    manifesto: Path
    rodada: str  # verificação (passo 1) que foi conferida
    feito_em: str
    situacoes: Counter = field(default_factory=Counter)  # estado -> arquivos
    ignorados: Counter = field(default_factory=Counter)  # motivo -> arquivos
    copiar_fotos: int = 0
    copiar_videos: int = 0
    bytes_copiar: int = 0
    conteudos_repetidos: int = 0  # fotos e vídeos que têm mais de uma cópia
    duplicatas_de_pasta: int = 0  # cópias de pasta solta que já vieram nos zips
    corrompidos: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # (fonte, arquivo, motivo)
    corrompidos_com_copia_boa: int = 0
    nao_testados: int = 0
    em_albuns: int = 0  # fotos e vídeos a copiar que estão em pelo menos um álbum
    espaco_livre: int | None = None
    total: int = 0  # arquivos da verificação

    @property
    def conta_fecha(self) -> bool:
        return self.total == sum(self.situacoes.values())

    @property
    def cabe(self) -> bool:
        return self.espaco_livre is None or self.espaco_livre >= self.bytes_copiar


def _checar(cancelar: Controle | None) -> None:
    if cancelar is not None:
        cancelar.checar()


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _ultima_rodada(con) -> str | None:
    linha = con.execute("SELECT MAX(rodada) FROM fontes").fetchone()
    return linha[0] if linha else None


def _carregar(con, rodada: str) -> list[duplicatas.Arquivo]:
    return [
        duplicatas.Arquivo(*linha)
        for linha in con.execute(
            "SELECT a.id, a.fonte_id, f.tipo, f.ordem, f.caminho, a.caminho, a.tamanho, a.crc,"
            " a.sha256, a.integridade, a.erro, a.tipo, a.formato, a.json_id,"
            " c.validacao, c.motivo"
            " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
            " LEFT JOIN conteudos c ON c.sha256 = a.sha256"
            " WHERE f.rodada = ? AND f.situacao IN ('integro', 'com_erros', 'listada')"
            " ORDER BY f.ordem, a.id",
            (rodada,),
        )
    ]


def _planejar(arquivos: list[duplicatas.Arquivo]) -> dict[int, list[duplicatas.Arquivo]]:
    """O que precisa ser lido, por fonte: conteúdo ainda não conferido e pasta solta sem SHA-256."""
    plano: dict[int, list[duplicatas.Arquivo]] = defaultdict(list)
    planejados: set[str] = set()
    for arquivo in arquivos:
        if not arquivo.eh_midia or arquivo.integridade in ("corrompido", "erro_leitura"):
            continue
        if arquivo.sha256 is None:
            if not arquivo.de_zip:  # pasta solta: o passo 1 só listou
                plano[arquivo.fonte_id].append(arquivo)
            continue
        if arquivo.validacao is None and arquivo.sha256 not in planejados:
            planejados.add(arquivo.sha256)
            plano[arquivo.fonte_id].append(arquivo)
    return plano


def examinar(
    arquivo, tamanho: int, formato: str | None, ao_ler: Callable[[int], None], checar: Callable
) -> tuple[str, validacao.Resultado]:
    """Lê o arquivo aberto uma vez só: SHA-256 e conferência do conteúdo."""
    h = hashlib.sha256()
    primeiro = arquivo.read(BLOCO)
    h.update(primeiro)
    ao_ler(len(primeiro))
    inicio = primeiro[: validacao.BYTES_INICIO]
    if validacao.le_inteira(inicio, tamanho):
        partes = [primeiro]
        while bloco := arquivo.read(BLOCO):
            checar()
            h.update(bloco)
            ao_ler(len(bloco))
            partes.append(bloco)
        return h.hexdigest(), validacao.validar_foto(b"".join(partes), formato)
    fluxo = validacao.ConferenciaEmFluxo(inicio)
    fluxo.alimentar(primeiro)
    total = len(primeiro)
    while bloco := arquivo.read(BLOCO):
        checar()
        h.update(bloco)
        ao_ler(len(bloco))
        fluxo.alimentar(bloco)
        total += len(bloco)
    falso = validacao.vazio_ou_falso(inicio, total, formato)
    return h.hexdigest(), falso or fluxo.fim(total)


def _abrir_na_pasta(base: Path, nome: str):
    return open(base / nome, "rb")


def _ler(con, arquivos, cancelar: Controle | None, ao_progredir) -> None:
    plano = _planejar(arquivos)
    fontes = sorted(plano, key=lambda fid: plano[fid][0].ordem)
    medidor = inventario.Medidor(
        len(fontes), sum(a.tamanho or 0 for itens in plano.values() for a in itens), ao_progredir
    )
    conhecidos = {sha for (sha,) in con.execute("SELECT sha256 FROM conteudos")}
    ultimo_commit = time.monotonic()

    def checar() -> None:
        _checar(cancelar)

    for indice, fonte_id in enumerate(fontes, start=1):
        itens = plano[fonte_id]
        primeiro = itens[0]
        caminho_fonte = Path(primeiro.caminho_fonte)
        peso = sum(a.tamanho or 0 for a in itens)
        medidor.comecar(indice, caminho_fonte.name, peso)
        medidor.ler_conteudo(peso)
        checar()
        try:
            zf = zipfile.ZipFile(caminho_fonte) if primeiro.de_zip else None
        except Exception as e:  # zip sumiu ou mudou desde o passo 1
            erro = f"a fonte não abre mais desde o passo 1 ({type(e).__name__}: {e})"
            con.executemany(
                "UPDATE arquivos SET integridade = 'erro_leitura', erro = ? WHERE id = ?",
                [(erro, a.id) for a in itens],
            )
            medidor.terminar()
            continue
        abrir = zf.open if zf is not None else partial(_abrir_na_pasta, caminho_fonte)
        try:
            for n, arquivo in enumerate(itens, start=1):
                medidor.arquivos(n - 1, len(itens))
                checar()
                try:
                    with abrir(arquivo.caminho) as aberto:
                        sha, (situacao, motivo, como) = examinar(
                            aberto, arquivo.tamanho or 0, arquivo.formato, medidor.leu, checar
                        )
                except Cancelado:
                    raise
                except (zipfile.BadZipFile, EOFError, zlib.error) as e:
                    con.execute(
                        "UPDATE arquivos SET integridade = 'corrompido', erro = ? WHERE id = ?",
                        (f"dados danificados ao ler de novo ({e})", arquivo.id),
                    )
                    continue
                except Exception as e:  # nada some: o erro fica registrado no arquivo
                    con.execute(
                        "UPDATE arquivos SET integridade = 'erro_leitura', erro = ? WHERE id = ?",
                        (f"{type(e).__name__}: {e}", arquivo.id),
                    )
                    continue
                if not arquivo.de_zip:
                    con.execute(
                        "UPDATE arquivos SET sha256 = ?, integridade = 'ok', erro = NULL"
                        " WHERE id = ?",
                        (sha, arquivo.id),
                    )
                if sha not in conhecidos:
                    conhecidos.add(sha)
                    con.execute(
                        "INSERT OR REPLACE INTO conteudos"
                        " (sha256, validacao, motivo, testado_com, testado_em)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (sha, situacao, motivo, como, _agora()),
                    )
                if time.monotonic() - ultimo_commit >= GRAVAR_A_CADA:
                    con.commit()
                    ultimo_commit = time.monotonic()
            medidor.arquivos(len(itens), len(itens))
        finally:
            if zf is not None:
                zf.close()
        medidor.terminar()
        con.commit()
        ultimo_commit = time.monotonic()


def conferir(
    destino: Path = inventario.DESTINO_PADRAO,
    *,
    refazer: bool = False,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
) -> Resultado:
    """Passo 2: confere o conteúdo e separa os duplicados da última verificação de `destino`.

    `refazer` confere de novo até o que já foi conferido. Ao parar, levanta `Cancelado`; o que já
    foi conferido fica gravado e a próxima execução continua dali.
    """
    destino = Path(destino).resolve()
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        raise SemVerificacao("Faça primeiro o passo 1 (Verificar o Takeout) nesta biblioteca.")
    try:
        rodada = _ultima_rodada(con)
        if rodada is None or casamento.resumo(con, rodada) is None:
            raise SemVerificacao(
                "A última verificação não terminou. Faça o passo 1 (Verificar o Takeout) de novo."
            )
        if refazer:
            con.execute("DELETE FROM conteudos")
        else:  # o que deu defeito é conferido de novo: o verificador pode ter melhorado (F-07)
            con.execute("DELETE FROM conteudos WHERE validacao = ?", (validacao.CORROMPIDO,))
        _ler(con, _carregar(con, rodada), cancelar, ao_progredir)
        _checar(cancelar)
        separar_e_gravar(con, rodada)
        con.commit()
        return _resumir(con, destino, rodada)
    except Cancelado:
        con.commit()  # só há conferências inteiras pendentes: guardar não deixa nada pela metade
        raise
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def separar_e_gravar(con, rodada: str) -> None:
    """Etapa 4: o estado de cada arquivo da `rodada` (copiar, duplicata, corrompido, ignorado).

    O que já está na biblioteca continua `copiado`. Marca a rodada como conferida (o passo 3 e a
    quarentena dependem disso). Não faz commit: quem chama decide.
    """
    arquivos = _carregar(con, rodada)
    decisoes = duplicatas.separar(arquivos)
    na_biblioteca = {
        sha for (sha,) in con.execute("SELECT sha256 FROM biblioteca WHERE copiado_em IS NOT NULL")
    }
    for arquivo in arquivos:
        decisao = decisoes[arquivo.id]
        if decisao.situacao == duplicatas.COPIAR and arquivo.sha256 in na_biblioteca:
            decisao.situacao = duplicatas.COPIADO
    con.executemany(
        "UPDATE arquivos SET situacao = ?, motivo = ?, duplicata_de = ?, album = ? WHERE id = ?",
        [
            (d.situacao, d.motivo, d.duplicata_de, d.album, arquivo_id)
            for arquivo_id, d in decisoes.items()
        ],
    )
    manifesto.gravar_meta(con, "conferencia_rodada", rodada)
    manifesto.gravar_meta(con, "conferencia_em", _agora())


def _resumir(con, destino: Path, rodada: str) -> Resultado:
    resultado = Resultado(
        manifesto.caminho(destino), rodada, manifesto.ler_meta(con, "conferencia_em") or ""
    )
    linhas = con.execute(
        "SELECT a.id, f.caminho, f.tipo, a.caminho, a.tamanho, a.tipo, a.situacao, a.motivo,"
        " a.duplicata_de, a.album, c.validacao"
        " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
        " LEFT JOIN conteudos c ON c.sha256 = a.sha256"
        " WHERE f.rodada = ? AND f.situacao IN ('integro', 'com_erros', 'listada')"
        " ORDER BY f.ordem, a.id",
        (rodada,),
    ).fetchall()
    resultado.total = len(linhas)
    repetidos: set[int] = set()
    albuns: dict[int, bool] = {}
    for linha in linhas:
        arquivo_id, fonte, tipo_fonte, caminho, tamanho, tipo, situacao, motivo, dup, album, val = (
            linha
        )
        if situacao == duplicatas.COPIADO:  # o resumo do passo 2 conta como "para copiar"
            situacao = duplicatas.COPIAR
        if situacao is not None:
            resultado.situacoes[situacao] += 1
        if situacao == duplicatas.COPIAR:
            resultado.bytes_copiar += tamanho or 0
            resultado.copiar_fotos += tipo == "foto"
            resultado.copiar_videos += tipo == "video"
            resultado.nao_testados += val == validacao.NAO_TESTADO
        elif situacao == duplicatas.DUPLICATA:
            repetidos.add(dup)
            resultado.duplicatas_de_pasta += tipo_fonte == "pasta"
        elif situacao == duplicatas.IGNORADO:
            resultado.ignorados[motivo] += 1
        elif situacao == duplicatas.CORROMPIDO:
            resultado.corrompidos.append((Path(fonte).name, caminho, motivo or ""))
            resultado.corrompidos_com_copia_boa += dup is not None
        if situacao in (duplicatas.COPIAR, duplicatas.DUPLICATA) and album:
            albuns[dup or arquivo_id] = True
    copiados = {linha[0] for linha in linhas if linha[6] in (duplicatas.COPIAR, duplicatas.COPIADO)}
    resultado.conteudos_repetidos = len(repetidos)
    resultado.em_albuns = sum(1 for i in albuns if i in copiados)
    try:
        resultado.espaco_livre = shutil.disk_usage(destino).free
    except OSError:
        resultado.espaco_livre = None
    return resultado


def ultimo_resultado(destino: Path) -> Resultado | None:
    """O passo 2 gravado, se ele foi feito sobre a última verificação; senão None."""
    destino = Path(destino).resolve()
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        return None
    try:
        rodada = _ultima_rodada(con)
        if rodada is None or manifesto.ler_meta(con, "conferencia_rodada") != rodada:
            return None
        return _resumir(con, destino, rodada)
    finally:
        con.close()


def formatar_resumo(resultado: Resultado) -> list[str]:
    """Resumo do passo 2 em português simples, usado pela linha de comando e pela janela."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    s = resultado.situacoes
    linhas = [
        "Passo 2: conteúdo conferido e duplicados separados (nada foi copiado ainda)",
        f"  para copiar: {numero(resultado.copiar_fotos)} fotos e "
        f"{numero(resultado.copiar_videos)} vídeos ({tamanho(resultado.bytes_copiar)})",
        f"  duplicados (não serão copiados de novo): {numero(s[duplicatas.DUPLICATA])}"
        + (
            f", cópias de {numero(resultado.conteudos_repetidos)} fotos e vídeos"
            if resultado.conteudos_repetidos
            else ""
        )
        + (
            f"; {numero(resultado.duplicatas_de_pasta)} de pastas soltas já vieram nos zips"
            if resultado.duplicatas_de_pasta
            else ""
        ),
        f"  corrompidos (não serão copiados): {numero(s[duplicatas.CORROMPIDO])}"
        + (
            f"; {numero(resultado.corrompidos_com_copia_boa)} deles têm cópia boa em outra pasta"
            if resultado.corrompidos_com_copia_boa
            else ""
        ),
        f"  ignorados: {numero(s[duplicatas.IGNORADO])}"
        + (
            " ("
            + " · ".join(f"{m}: {numero(n)}" for m, n in resultado.ignorados.most_common())
            + ")"
            if resultado.ignorados
            else ""
        ),
    ]
    soma = " + ".join(
        numero(s[e])
        for e in (
            duplicatas.COPIAR,
            duplicatas.DUPLICATA,
            duplicatas.CORROMPIDO,
            duplicatas.IGNORADO,
        )
    )
    if resultado.conta_fecha:
        linhas.append(f"  a conta fecha: {numero(resultado.total)} arquivos = {soma}")
    else:
        linhas.append(
            f"  ATENÇÃO: a conta não fecha: {numero(resultado.total)} arquivos, mas {soma} "
            "têm estado. Rode o passo 2 de novo."
        )
    if resultado.em_albuns:
        linhas.append(
            f"Fotos e vídeos em álbuns do Google: {numero(resultado.em_albuns)} "
            "(o vínculo com cada álbum fica guardado no manifesto)"
        )
    if resultado.nao_testados:
        linhas.append(
            f"Formatos sem verificador (serão copiados sem conferir o conteúdo): "
            f"{numero(resultado.nao_testados)}"
        )
    if resultado.espaco_livre is not None:
        linhas.append(
            f"Espaço: a biblioteca vai ocupar cerca de {tamanho(resultado.bytes_copiar)}; "
            f"livre no disco dela: {tamanho(resultado.espaco_livre)}"
            + ("" if resultado.cabe else ". NÃO CABE: escolha outro disco para a biblioteca.")
        )
    if resultado.corrompidos:
        linhas.append("Atenção, arquivos corrompidos:")
        linhas += [
            f"  - {fonte} → {arquivo}: {motivo}"
            for fonte, arquivo, motivo in resultado.corrompidos[:MAX_CORROMPIDOS_LISTADOS]
        ]
        if len(resultado.corrompidos) > MAX_CORROMPIDOS_LISTADOS:
            resto = len(resultado.corrompidos) - MAX_CORROMPIDOS_LISTADOS
            linhas.append(f"  ... e mais {numero(resto)} (todos estão no manifesto)")
    return linhas
