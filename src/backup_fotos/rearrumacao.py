"""Rearrumar a biblioteca já copiada em pastas Ano/Mês (F-08, Etapa 2 de `docs/roteiro-passos.md`).

A biblioteca organizada antes do F-08 tem pastas numeradas de até 1000 arquivos
(`0001 - 02-03-2015 a 10-01-2016`) e nomes com número de ordem
(`0001 - 02-03-2015 14h22m33 - IMG_1234.jpg`). Aqui cada foto e vídeo já copiado troca de pasta e de
nome **no mesmo disco**, sem copiar de novo, para o plano novo (`organizacao.planejar`):
`2015\\03 - março\\02-03-2015 14h22m33 - IMG_1234.jpg`. A data de cada um é a que já está no
manifesto (nada é lido de novo).

Regras de segurança (`docs/escopo-passos.md`):

- `simular` mostra quantos mudam e alguns exemplos, sem mexer em nada (regra 6);
- o que já está no formato novo fica onde está: rodar de novo não muda nada;
- nenhum nome novo repete um arquivo que já existe na biblioteca: nada é substituído;
- cada troca fica anotada no manifesto (`operacoes` tipo `rearrumar`; em `operacao_itens`, o
  caminho antigo em `copia` e o novo em `novo`) **antes** de acontecer; o "Desfazer" das 10 últimas
  operações (F-03) põe cada arquivo de volta no caminho antigo;
- o conteúdo não é lido de novo (trocar de pasta no mesmo disco não muda o conteúdo), mas arquivo
  com tamanho diferente do conferido não é mexido e fica listado;
- o que está no plano e ainda não foi copiado (ou falhou na cópia) só muda no manifesto: se houver
  um arquivo com aquele nome, ele não é do programa e não sai do lugar;
- se o programa cair no meio, `acertar_interrompidas` (chamada ao rearrumar, ao desfazer, no passo 3
  e na quarentena) olha o disco e deixa o manifesto de acordo com onde cada arquivo está.
"""

from __future__ import annotations

import os
import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backup_fotos import datas, inventario, manifesto, mover, organizacao, quarentena
from backup_fotos.controle import Cancelado, Controle

LOTE = 200  # trocas anotadas no manifesto de uma vez, antes de mexer no disco
MAX_LISTADOS = 50
EXEMPLOS = 5
_REPETICAO = re.compile(r" \((\d+)\)(\.[^.]*)?$")


class SemBiblioteca(Exception):
    """Nada foi copiado ainda nesta biblioteca: não há o que rearrumar."""


@dataclass
class Troca:
    """Um arquivo da biblioteca que muda de pasta e de nome."""

    sha256: str
    antigo: str  # relativo à biblioteca, com `/`
    novo: str
    tamanho: int
    copiado: bool  # o arquivo no caminho antigo é a cópia conferida do programa


@dataclass
class Resultado:
    destino: Path
    simulacao: bool
    feito_em: str
    total: int = 0  # fotos e vídeos no plano da biblioteca
    ja_no_formato: int = 0  # já estão em Ano/Mês: ficam onde estão
    a_trocar: int = 0  # arquivos que mudam de pasta e de nome
    bytes_a_trocar: int = 0
    so_no_manifesto: int = 0  # no plano sem arquivo (não copiado ou sumiu): só o manifesto muda
    pastas: int = 0  # pastas da biblioteca depois de rearrumar
    primeira_pasta: str | None = None
    ultima_pasta: str | None = None
    exemplos: list[tuple[str, str]] = field(default_factory=list)  # (antigo, novo)
    trocados: int = 0
    pulados: list[tuple[str, str]] = field(default_factory=list)  # (antigo, motivo): não mexidos
    operacao: int | None = None
    relatorio: Path | None = None
    erro_relatorio: str | None = None


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _checar(cancelar: Controle | None) -> None:
    if cancelar is not None:
        cancelar.checar()


def _pasta(caminho: str) -> str:
    return posixpath.dirname(caminho)


# ---------- o plano ----------


def _itens(con) -> list[tuple[organizacao.Item, str, bool]]:
    """(item como o plano precisa, caminho de hoje, já copiado) de cada linha da biblioteca.

    A data vem do manifesto; o tipo da fonte (lixeira do Google), a ordem e o formato vêm da
    origem que foi copiada (a linha de `arquivos` com o mesmo conteúdo e o mesmo caminho).
    """
    origens: dict[str, list[tuple]] = defaultdict(list)
    for linha in con.execute(
        "SELECT a.sha256, a.id, a.fonte_id, f.tipo, f.ordem, f.caminho, a.caminho, a.formato"
        " FROM arquivos a JOIN fontes f ON f.id = a.fonte_id"
        " WHERE a.sha256 IN (SELECT sha256 FROM biblioteca) ORDER BY f.ordem, a.id"
    ):
        origens[linha[0]].append(linha)
    itens = []
    for sha, caminho, tamanho, tipo, data, origem_data, fonte, origem, copiado_em in con.execute(
        "SELECT sha256, caminho, tamanho, tipo, data, origem_data, fonte, origem, copiado_em"
        " FROM biblioteca WHERE tirada_em IS NULL AND parte = 1 ORDER BY caminho"
    ):  # só a primeira parte: as outras já nascem em Ano/Mês (Etapa 5)
        origem = origem or posixpath.basename(caminho)
        candidatos = origens.get(sha, [])
        escolhida = next(
            (c for c in candidatos if c[6] == origem and Path(c[5]).name == fonte),
            next((c for c in candidatos if c[6] == origem), candidatos[0] if candidatos else None),
        )
        if escolhida is not None:
            _, arquivo_id, fonte_id, tipo_fonte, ordem, caminho_fonte, _, formato = escolhida
        else:  # a origem saiu do manifesto: o nome e a data bastam
            arquivo_id, fonte_id, tipo_fonte, ordem, caminho_fonte, formato = (
                0,
                0,
                "zip",
                0,
                fonte or "",
                None,
            )
        item = organizacao.Item(
            sha256=sha,
            arquivo_id=arquivo_id,
            fonte_id=fonte_id,
            tipo_fonte=tipo_fonte,
            ordem=ordem or 0,
            caminho_fonte=caminho_fonte,
            caminho=origem,
            tamanho=tamanho or 0,
            tipo=tipo,
            formato=formato,
            json_id=None,
            data_conteudo=None,
            origem_conteudo=None,
            data_lida_em=None,
            data=datas.de_texto(data),
            origem_data=origem_data,
        )
        itens.append((item, caminho, copiado_em is not None))
    return itens


def _ja_no_formato(item: organizacao.Item, caminho: str, destino: Path) -> bool:
    """O caminho de hoje já é um nome que o plano Ano/Mês daria a este arquivo?"""
    pasta = organizacao.pasta_de(item)
    if _pasta(caminho) != pasta:
        return False
    nome = posixpath.basename(caminho)
    sobra = organizacao.sobra_do_nome(destino, pasta)
    if nome == organizacao.nome_do_arquivo(item, sobra):
        return True
    achado = _REPETICAO.search(nome)
    return achado is not None and nome == organizacao.nome_do_arquivo(
        item, sobra, int(achado.group(1))
    )


def _no_disco(destino: Path) -> set[str]:
    """Os arquivos que estão hoje na biblioteca (relativos, com `/`), fora a área escondida."""
    achados: set[str] = set()
    for raiz, pastas, arquivos in os.walk(destino):
        if Path(raiz) == destino:
            pastas[:] = [p for p in pastas if p != manifesto.PASTA]
        relativa = Path(raiz).relative_to(destino).as_posix()
        for nome in arquivos:
            achados.add(nome if relativa == "." else f"{relativa}/{nome}")
    return achados


def planejar(con, destino: Path, resultado: Resultado) -> list[Troca]:
    """As trocas de pasta e de nome (só cálculo: não mexe em nada)."""
    itens = _itens(con)
    resultado.total = len(itens)
    ocupados = _no_disco(destino) | {caminho for _, caminho, _ in itens}
    # a foto tirada como repetida (F-10) não troca de nome, e ninguém pega o lugar dela: o Desfazer
    # a põe de volta lá
    ocupados |= {
        c for (c,) in con.execute("SELECT caminho FROM biblioteca WHERE tirada_em IS NOT NULL")
    }
    moventes: list[tuple[organizacao.Item, str, bool]] = []
    pastas: set[str] = set()
    for item, caminho, copiado in itens:
        if _ja_no_formato(item, caminho, destino):
            resultado.ja_no_formato += 1
            pastas.add(_pasta(caminho))
        else:
            moventes.append((item, caminho, copiado))
    de_hoje = {item.sha256: (caminho, copiado) for item, caminho, copiado in moventes}
    trocas: list[Troca] = []
    for plano in organizacao.planejar([m[0] for m in moventes], destino, ocupados):
        antigo, copiado = de_hoje[plano.sha256]
        trocas.append(Troca(plano.sha256, antigo, plano.caminho, plano.tamanho or 0, copiado))
        pastas.add(plano.pasta)
    for t in trocas:
        if t.copiado and (destino / t.antigo).is_file():
            resultado.a_trocar += 1
            resultado.bytes_a_trocar += t.tamanho
            if len(resultado.exemplos) < EXEMPLOS:
                resultado.exemplos.append((t.antigo, t.novo))
        else:
            resultado.so_no_manifesto += 1
    ordenadas = sorted(pastas)
    resultado.pastas = len(ordenadas)
    resultado.primeira_pasta = ordenadas[0] if ordenadas else None
    resultado.ultima_pasta = ordenadas[-1] if ordenadas else None
    return trocas


# ---------- interrompida no meio ----------


def acertar_interrompidas(con, destino: Path, operacao: int | None = None) -> None:
    """Deixa o manifesto de acordo com o disco depois de uma rearrumação (ou desfazer) que caiu.

    `enviando`: se o arquivo já está no caminho novo, a troca aconteceu; senão, a anotação sai.
    `voltando`: se já está no caminho antigo, o desfazer aconteceu; senão, volta a `rearrumado`.
    """
    filtro, parametros = "", [mover.REARRUMAR, mover.ENVIANDO, mover.VOLTANDO]
    if operacao is not None:
        filtro, parametros = " AND o.id = ?", [*parametros, operacao]
    pendentes = con.execute(
        "SELECT i.id, i.sha256, i.copia, i.novo, i.situacao FROM operacao_itens i"
        " JOIN operacoes o ON o.id = i.operacao_id"
        f" WHERE o.tipo = ? AND i.situacao IN (?, ?){filtro}",
        parametros,
    ).fetchall()
    if not pendentes:
        return
    agora = _agora()
    for item, sha, antigo, novo, situacao in pendentes:
        no_novo = (destino / novo).is_file()
        no_antigo = (destino / antigo).exists()
        if situacao == mover.ENVIANDO:
            if no_novo and not no_antigo:
                _marcar(con, item, sha, mover.REARRUMADO, novo, agora, "feito_em")
            else:
                con.execute("DELETE FROM operacao_itens WHERE id = ?", (item,))
        elif no_antigo and not no_novo:
            _marcar(con, item, sha, mover.RESTAURADO, antigo, agora, "restaurado_em")
        else:
            con.execute(
                "UPDATE operacao_itens SET situacao = ? WHERE id = ?", (mover.REARRUMADO, item)
            )
    con.commit()


def _marcar(con, item: int, sha: str, situacao: str, caminho: str, agora: str, coluna: str) -> None:
    """O item muda de situação e a biblioteca passa a apontar para `caminho`, juntos."""
    con.execute(
        f"UPDATE operacao_itens SET situacao = ?, {coluna} = ? WHERE id = ?",
        (situacao, agora, item),
    )
    con.execute(
        "UPDATE biblioteca SET caminho = ?, pasta = ? WHERE sha256 = ?",
        (caminho, _pasta(caminho), sha),
    )


# ---------- rearrumar ----------


def _trocar(destino: Path, t: Troca) -> str | None:
    """Troca um arquivo de pasta e de nome. None = feito (ou só o manifesto muda); ou o motivo."""
    antigo, novo = destino / t.antigo, destino / t.novo
    if novo.exists():
        return "já existe um arquivo com o nome novo (não foi substituído)"
    if not t.copiado or not antigo.exists():
        return None  # sem arquivo do programa no caminho antigo: só o manifesto muda
    if not antigo.is_file():
        return "no caminho antigo há uma pasta, não o arquivo (não foi mexido)"
    if t.tamanho and antigo.stat().st_size != t.tamanho:
        return "o tamanho não bate com a cópia conferida (não foi mexido)"
    novo.parent.mkdir(parents=True, exist_ok=True)
    try:
        mover.trocar_de_pasta(antigo, novo)
    except OSError:
        quarentena.limpar_pastas_vazias(novo.parent, destino)
        raise
    return None


def _trocar_tudo(
    con,
    destino: Path,
    trocas: list[Troca],
    cancelar: Controle | None,
    ao_progredir: inventario.ProgressoCallback | None,
    resultado: Resultado,
) -> None:
    medidor = inventario.Medidor(1, len(trocas), ao_progredir)  # a barra mede arquivos
    medidor.comecar(1, "biblioteca", len(trocas))
    medidor.ler_conteudo(len(trocas))
    pastas_antigas: set[str] = set()
    try:
        for inicio in range(0, len(trocas), LOTE):
            lote = trocas[inicio : inicio + LOTE]
            _checar(cancelar)
            if resultado.operacao is None:
                resultado.operacao = con.execute(
                    "INSERT INTO operacoes (tipo, iniciada_em) VALUES (?, ?)",
                    (mover.REARRUMAR, _agora()),
                ).lastrowid
            ids = [
                con.execute(
                    "INSERT INTO operacao_itens (operacao_id, original, sha256, tamanho, copia,"
                    " novo, situacao) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        resultado.operacao,
                        str(destino / t.antigo),
                        t.sha256,
                        t.tamanho,
                        t.antigo,
                        t.novo,
                        mover.ENVIANDO,
                    ),
                ).lastrowid
                for t in lote
            ]
            con.commit()  # anotado antes: se o programa cair no meio, o desfazer sabe
            for n, (t, item) in enumerate(zip(lote, ids, strict=True)):
                medidor.arquivos(inicio + n, len(trocas))
                _checar(cancelar)
                try:
                    motivo = _trocar(destino, t)
                except OSError as e:
                    motivo = f"não deu para trocar de pasta ({type(e).__name__}: {e})"
                medidor.leu(1)
                if motivo is not None:
                    con.execute("DELETE FROM operacao_itens WHERE id = ?", (item,))
                    resultado.pulados.append((t.antigo, motivo))
                    continue
                _marcar(con, item, t.sha256, mover.REARRUMADO, t.novo, _agora(), "feito_em")
                resultado.trocados += 1
                pastas_antigas.add(_pasta(t.antigo))
            con.commit()
        medidor.arquivos(len(trocas), len(trocas))
        medidor.terminar()
    finally:
        if resultado.operacao is not None:
            acertar_interrompidas(con, destino, resultado.operacao)
            con.execute(
                "UPDATE operacoes SET terminada_em = ? WHERE id = ?",
                (_agora(), resultado.operacao),
            )
            vazia = not con.execute(
                "SELECT 1 FROM operacao_itens WHERE operacao_id = ? LIMIT 1", (resultado.operacao,)
            ).fetchone()
            if vazia:  # nada mudou: não há o que desfazer
                con.execute("DELETE FROM operacoes WHERE id = ?", (resultado.operacao,))
                resultado.operacao = None
            con.commit()
        for pasta in pastas_antigas:
            if pasta:
                quarentena.limpar_pastas_vazias(destino / pasta, destino)


def _gerar_relatorio(destino: Path) -> tuple[Path | None, str | None]:
    """O relatório mostra os caminhos da biblioteca: é refeito depois de mudá-los."""
    from backup_fotos import relatorio

    try:
        return relatorio.gerar(destino)[0], None
    except Exception as e:  # os arquivos já mudaram: o relatório pode ser gerado no passo 4
        return None, f"{type(e).__name__}: {e}"


def rearrumar(
    destino: Path = inventario.DESTINO_PADRAO,
    *,
    simular: bool = False,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
) -> Resultado:
    """Troca de pasta e de nome, no mesmo disco, a biblioteca já copiada para Ano/Mês.

    `simular` só calcula e mostra. Ao parar, levanta `Cancelado`: o que já mudou fica registrado e
    dá para desfazer (Ferramentas → Desfazer, ou `backup-fotos desfazer`).
    """
    destino = Path(destino).resolve()
    con = manifesto.abrir_se_existir(destino)
    if con is None:
        raise SemBiblioteca("Não há biblioteca organizada nesta pasta.")
    try:
        copiados = con.execute(
            "SELECT COUNT(*) FROM biblioteca WHERE copiado_em IS NOT NULL"
        ).fetchone()[0]
        if not copiados:
            raise SemBiblioteca(
                "Nada foi copiado ainda nesta biblioteca: o que entrar já vai para Ano/Mês."
            )
        if not simular:
            acertar_interrompidas(con, destino)
        resultado = Resultado(destino, simular, _agora())
        trocas = planejar(con, destino, resultado)
        if simular or not trocas:
            return resultado
        _trocar_tudo(con, destino, trocas, cancelar, ao_progredir, resultado)
    except Cancelado:
        con.commit()
        raise
    finally:
        con.close()
    resultado.relatorio, resultado.erro_relatorio = _gerar_relatorio(destino)
    return resultado


def formatar_resumo(resultado: Resultado) -> list[str]:
    """Resumo da rearrumação em português simples (linha de comando e janela)."""
    numero, tamanho = inventario.numero, inventario.tamanho_legivel
    if resultado.simulacao:
        linhas = ["Rearrumar em Ano/Mês, simulação (nada mudou ainda):"]
        if resultado.a_trocar or resultado.so_no_manifesto:
            linhas.append(
                f"  mudam de pasta e de nome: {numero(resultado.a_trocar)} arquivos "
                f"({tamanho(resultado.bytes_a_trocar)}), no mesmo disco, sem copiar de novo"
            )
            if resultado.exemplos:
                linhas.append("  por exemplo:")
                linhas += [f"    {a}  →  {n}" for a, n in resultado.exemplos]
            linhas.append("  dá para desfazer (Ferramentas → Desfazer, ou `backup-fotos desfazer`)")
        else:
            linhas.append("  nada a mudar: a biblioteca já está em Ano/Mês")
    else:
        linhas = [
            f"Rearrumar em Ano/Mês: {numero(resultado.trocados)} arquivos mudaram de pasta e de "
            f"nome em {resultado.destino}"
        ]
    if resultado.ja_no_formato:
        linhas.append(
            f"  já estavam em Ano/Mês (ficam onde estão): {numero(resultado.ja_no_formato)}"
        )
    if resultado.so_no_manifesto:
        linhas.append(
            f"  {numero(resultado.so_no_manifesto)} do plano ainda sem arquivo na biblioteca (não "
            "copiados ou sumidos): só o nome planejado muda; a próxima cópia usa o lugar novo"
        )
    if resultado.primeira_pasta:
        linhas.append(
            f"  a biblioteca fica com {numero(resultado.pastas)} pastas, de "
            f"“{resultado.primeira_pasta}” a “{resultado.ultima_pasta}”"
        )
    if resultado.pulados:
        linhas.append(
            f"Atenção, {numero(len(resultado.pulados))} ficaram com o nome antigo (não mexidos):"
        )
        linhas += [f"  - {a}: {m}" for a, m in resultado.pulados[:MAX_LISTADOS]]
        if len(resultado.pulados) > MAX_LISTADOS:
            linhas.append(f"  ... e mais {numero(len(resultado.pulados) - MAX_LISTADOS)}")
    if not resultado.simulacao and resultado.trocados:
        linhas.append(
            "Para voltar ao formato antigo: Ferramentas → escolha a operação na lista → Desfazer "
            "(ou `backup-fotos desfazer`)."
        )
    if resultado.erro_relatorio:
        linhas.append(
            f"O relatório não foi refeito ({resultado.erro_relatorio}); use “Ver o relatório”."
        )
    if resultado.relatorio is not None:
        linhas.append(f"Relatório: {resultado.relatorio}")
    return linhas


# ---------- desfazer ----------


def _restaurar(con, destino: Path, sha: str, antigo: str, novo: str) -> tuple[str | None, bool]:
    """(motivo da falha ou None, precisa trocar de pasta). Só olha: não mexe em nada.

    Sem arquivo no caminho novo (já voltou, ou só o manifesto tinha mudado), só o manifesto volta.
    """
    ocupado = con.execute(
        "SELECT 1 FROM biblioteca WHERE caminho = ? AND sha256 <> ?", (antigo, sha)
    ).fetchone()
    if ocupado:
        return "outra foto da biblioteca já usa o caminho antigo (não foi posto de volta)", False
    if not (destino / novo).is_file():
        return None, False
    if (destino / antigo).exists():
        return (
            f"já existe outro arquivo no caminho antigo (não foi substituído); o arquivo continua "
            f"em {novo}",
            False,
        )
    return None, True


def desfazer(
    con,
    destino: Path,
    op: mover.Operacao,
    *,
    simular: bool = False,
    cancelar: Controle | None = None,
    ao_progredir: inventario.ProgressoCallback | None = None,
) -> mover.ResultadoDesfazer:
    """Põe cada arquivo de uma rearrumação de volta no caminho antigo (via `mover.desfazer`).

    Nada é substituído. Se tudo voltar, a operação fica desfeita; se algo falhar, rodar de novo
    tenta só o que faltou.
    """
    resultado = mover.ResultadoDesfazer(
        destino, simular, _agora(), op.id, op.iniciada_em, tipo=mover.REARRUMAR
    )
    if not simular:
        acertar_interrompidas(con, destino, op.id)
    itens = con.execute(
        "SELECT id, sha256, copia, novo, tamanho FROM operacao_itens"
        " WHERE operacao_id = ? AND situacao IN (?, ?) ORDER BY id DESC",
        (op.id, mover.REARRUMADO, mover.VOLTANDO),
    ).fetchall()
    resultado.a_restaurar = len(itens)
    resultado.bytes_a_restaurar = sum(linha[4] or 0 for linha in itens)
    if simular:
        for _, sha, antigo, novo, _ in itens:
            motivo, trocar = _restaurar(con, destino, sha, antigo, novo)
            if motivo is not None:
                resultado.falhas.append((antigo, motivo))
            elif not trocar and (destino / antigo).exists():
                resultado.ja_no_lugar += 1
        return resultado

    medidor = inventario.Medidor(1, len(itens), ao_progredir)
    medidor.comecar(1, "biblioteca", len(itens))
    medidor.ler_conteudo(len(itens))
    pastas_novas: set[str] = set()
    try:
        for inicio in range(0, len(itens), LOTE):
            lote = []
            for item, sha, antigo, novo, _ in itens[inicio : inicio + LOTE]:
                motivo, trocar = _restaurar(con, destino, sha, antigo, novo)
                if motivo is not None:
                    resultado.falhas.append((antigo, motivo))
                    medidor.leu(1)
                    continue
                if trocar:
                    con.execute(
                        "UPDATE operacao_itens SET situacao = ? WHERE id = ?",
                        (mover.VOLTANDO, item),
                    )
                lote.append((item, sha, antigo, novo, trocar))
            con.commit()  # anotado antes de mexer no disco
            for n, (item, sha, antigo, novo, trocar) in enumerate(lote):
                medidor.arquivos(inicio + n, len(itens))
                _checar(cancelar)
                if trocar:
                    origem, alvo = destino / novo, destino / antigo
                    try:
                        alvo.parent.mkdir(parents=True, exist_ok=True)
                        mover.trocar_de_pasta(origem, alvo)
                    except OSError as e:
                        con.execute(
                            "UPDATE operacao_itens SET situacao = ? WHERE id = ?",
                            (mover.REARRUMADO, item),
                        )
                        resultado.falhas.append(
                            (antigo, f"não deu para trocar de pasta ({type(e).__name__}: {e})")
                        )
                        medidor.leu(1)
                        continue
                    resultado.restaurados += 1
                    pastas_novas.add(_pasta(novo))
                else:
                    resultado.ja_no_lugar += (destino / antigo).exists()
                _marcar(con, item, sha, mover.RESTAURADO, antigo, _agora(), "restaurado_em")
                medidor.leu(1)
            con.commit()
        medidor.arquivos(len(itens), len(itens))
        medidor.terminar()
        if not resultado.falhas:
            con.execute("UPDATE operacoes SET desfeita_em = ? WHERE id = ?", (_agora(), op.id))
            resultado.desfeita = True
        con.commit()
    finally:
        acertar_interrompidas(con, destino, op.id)
        for pasta in pastas_novas:
            if pasta:
                quarentena.limpar_pastas_vazias(destino / pasta, destino)
    _gerar_relatorio(destino)
    return resultado


def formatar_desfazer(resultado: mover.ResultadoDesfazer) -> list[str]:
    numero = inventario.numero
    quando = mover._data_br(resultado.operacao_em)
    if resultado.simulacao:
        linhas = [
            f"Desfazer, simulação (nada mudou ainda): a rearrumação de {quando} mudou "
            f"{numero(resultado.a_restaurar)} arquivos da biblioteca para Ano/Mês",
            "  cada um volta para a pasta e o nome de antes, no mesmo disco; nada é substituído",
        ]
        if resultado.ja_no_lugar:
            linhas.append(f"  já estão no lugar de antes: {numero(resultado.ja_no_lugar)}")
    else:
        linhas = [
            f"Desfazer a rearrumação de {quando}: {numero(resultado.restaurados)} arquivos "
            "voltaram para a pasta e o nome de antes"
        ]
        if resultado.ja_no_lugar:
            linhas.append(f"  já estavam no lugar: {numero(resultado.ja_no_lugar)}")
        if resultado.desfeita:
            linhas.append("  operação desfeita.")
    if resultado.falhas:
        linhas.append(f"Atenção, {numero(len(resultado.falhas))} não voltaram:")
        linhas += [f"  - {o}: {m}" for o, m in resultado.falhas[:MAX_LISTADOS]]
        if len(resultado.falhas) > MAX_LISTADOS:
            linhas.append(f"  ... e mais {numero(len(resultado.falhas) - MAX_LISTADOS)}")
        if not resultado.simulacao:
            linhas.append("  Rode o desfazer de novo para tentar outra vez só o que faltou.")
    return linhas
