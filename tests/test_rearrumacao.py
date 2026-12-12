"""Rearrumar a biblioteca antiga em Ano/Mês e desfazer (F-08, Etapa 2 de `docs/roteiro-passos.md`).

A biblioteca "antiga" (pastas numeradas, nomes com número de ordem) é imitada aqui: o passo 3 de
hoje já organiza em Ano/Mês, então o teste troca os nomes para o formato antigo, à mão, antes de
rearrumar. Fotos sintéticas criadas no próprio teste.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import timedelta, timezone
from pathlib import Path

import pytest
from conftest import criar_zip, jpeg

from backup_fotos import (
    conferencia,
    extracao,
    inventario,
    manifesto,
    mover,
    organizacao,
    rearrumacao,
)
from backup_fotos.cli import main
from backup_fotos.controle import Cancelado, Controle

BRASILIA = timezone(timedelta(hours=-3))
ANO = "Takeout/Google Fotos/Fotos de 2019/"
PASTA_ANTIGA = "0001 - 22-09-2019 a 01-01-2020"
NOVO_A = "2019/09 - setembro/22-09-2019 15h48m49 - A.jpg"


def _biblioteca(zips: Path, destino: Path) -> Path:
    """Takeout com 5 fotos (2 no mesmo mês, 1 em 2020, 1 sem data, 1 da lixeira), passos 1 a 3."""
    criar_zip(
        zips / "takeout.zip",
        {
            ANO + "A.jpg": jpeg(1, data="2019:09:22 15:48:49"),
            ANO + "B.jpg": jpeg(2, data="2019:09:23 10:00:00"),
            "Takeout/Google Fotos/Fotos de 2020/C.jpg": jpeg(3, data="2020:01:01 10:00:00"),
            ANO + "sem.jpg": jpeg(4),
            "Takeout/Google Fotos/Lixeira/L.jpg": jpeg(5, data="2018:05:05 08:00:00"),
        },
    )
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    organizacao.organizar(destino, fuso=BRASILIA)
    return destino


def _tirar_pastas_vazias(destino: Path) -> None:
    for raiz, _, _ in sorted(os.walk(destino), key=lambda t: -len(t[0])):
        if Path(raiz) != destino and manifesto.PASTA not in Path(raiz).parts:
            try:
                Path(raiz).rmdir()
            except OSError:
                pass


def _para_formato_antigo(destino: Path) -> None:
    """Imita a biblioteca de antes do F-08: `0001 - ... a .../0001 - <nome>`."""
    con = manifesto.abrir(destino)
    try:
        linhas = con.execute("SELECT sha256, caminho FROM biblioteca ORDER BY caminho").fetchall()
        for n, (sha, caminho) in enumerate(linhas, start=1):
            lixeira = caminho.startswith(organizacao.PASTA_LIXEIRA + "/")
            pasta = organizacao.PASTA_LIXEIRA if lixeira else PASTA_ANTIGA
            antigo = f"{pasta}/{n:04d} - {caminho.rsplit('/', 1)[1]}"
            (destino / antigo).parent.mkdir(parents=True, exist_ok=True)
            os.rename(destino / caminho, destino / antigo)
            con.execute(
                "UPDATE biblioteca SET caminho = ?, pasta = ? WHERE sha256 = ?",
                (antigo, pasta, sha),
            )
        con.commit()
    finally:
        con.close()
    _tirar_pastas_vazias(destino)


def _estado(destino: Path) -> tuple[dict[str, tuple[bytes, int]], set[str]]:
    """(arquivo -> (conteúdo, data de modificação), pastas) da biblioteca, fora a área escondida."""
    arquivos, pastas = {}, set()
    for raiz, subpastas, nomes in os.walk(destino):
        if Path(raiz) == destino:
            subpastas[:] = [p for p in subpastas if p != manifesto.PASTA]
        relativa = Path(raiz).relative_to(destino).as_posix()
        if relativa != ".":
            pastas.add(relativa)
        for nome in nomes:
            arquivo = Path(raiz) / nome
            chave = nome if relativa == "." else f"{relativa}/{nome}"
            arquivos[chave] = (arquivo.read_bytes(), arquivo.stat().st_mtime_ns)
    return arquivos, pastas


def _manifesto(destino: Path) -> list[tuple]:
    con = manifesto.abrir(destino)
    try:
        return con.execute(
            "SELECT sha256, caminho, pasta, copiado_em, parte FROM biblioteca ORDER BY sha256"
        ).fetchall()
    finally:
        con.close()


def _situacoes(destino: Path) -> list[str]:
    con = manifesto.abrir(destino)
    try:
        return [
            linha[0]
            for linha in con.execute("SELECT situacao FROM operacao_itens ORDER BY id").fetchall()
        ]
    finally:
        con.close()


@pytest.fixture
def antiga(pastas):
    """(biblioteca no formato antigo, estado e manifesto do passo 3 em Ano/Mês)."""
    destino = _biblioteca(*pastas)
    novo = (_estado(destino), _manifesto(destino))
    _para_formato_antigo(destino)
    return destino, novo


def test_acrescentar_depois_de_rearrumar_nao_mexe_no_que_ja_esta(antiga, pastas):
    """O cenário real: biblioteca antiga rearrumada e, depois, um Takeout novo."""
    destino, _ = antiga
    zips, _ = pastas
    rearrumacao.rearrumar(destino)
    antes = _estado(destino)[0]
    criar_zip(zips / "takeout-novo.zip", {ANO + "N.jpg": jpeg(9, data="2019:09:24 10:00:00")})

    resultado = extracao.extrair(zips, destino, fuso=BRASILIA)

    assert (resultado.colocados, resultado.ja_na_biblioteca, resultado.refeitos) == (1, 5, 0)
    assert not resultado.falhas and not resultado.sem_lugar
    depois = _estado(destino)[0]
    assert set(depois) - set(antes) == {"2019/09 - setembro/24-09-2019 10h00m00 - N.jpg"}
    assert all(depois[nome] == dados for nome, dados in antes.items())


def test_rearrumar_e_desfazer_voltam_ao_estado_anterior(antiga):
    destino, (estado_novo, manifesto_novo) = antiga
    estado_antigo, manifesto_antigo = _estado(destino), _manifesto(destino)
    assert PASTA_ANTIGA in estado_antigo[1]

    simulacao = rearrumacao.rearrumar(destino, simular=True)
    assert (simulacao.total, simulacao.a_trocar, simulacao.ja_no_formato) == (5, 5, 0)
    assert simulacao.so_no_manifesto == 0
    assert (_estado(destino), _manifesto(destino)) == (estado_antigo, manifesto_antigo)
    assert not mover.listar_operacoes(destino)

    resultado = rearrumacao.rearrumar(destino)

    assert resultado.trocados == 5 and not resultado.pulados
    assert _estado(destino) == estado_novo  # os mesmos nomes, pastas e datas do passo 3 de hoje
    assert _manifesto(destino) == manifesto_novo
    assert resultado.relatorio is not None and resultado.relatorio.is_file()
    [op] = mover.listar_operacoes(destino)
    assert (op.tipo, op.arquivos, op.pendentes, op.desfeita) == (mover.REARRUMAR, 5, 5, False)

    de_novo = rearrumacao.rearrumar(destino)  # já está em Ano/Mês: nada muda
    assert (de_novo.trocados, de_novo.ja_no_formato, de_novo.operacao) == (0, 5, None)
    assert len(mover.listar_operacoes(destino)) == 1

    simulacao = mover.desfazer(destino, simular=True)
    assert (simulacao.tipo, simulacao.a_restaurar, simulacao.falhas) == (mover.REARRUMAR, 5, [])
    assert _estado(destino) == estado_novo

    desfeito = mover.desfazer(destino)

    assert (desfeito.restaurados, desfeito.desfeita, desfeito.falhas) == (5, True, [])
    assert _estado(destino) == estado_antigo  # arquivos, datas e pastas de antes
    assert _manifesto(destino) == manifesto_antigo
    assert set(_situacoes(destino)) == {mover.RESTAURADO}
    assert mover.listar_operacoes(destino)[0].desfeita
    texto = "\n".join(mover.formatar_desfazer(desfeito))
    assert "rearrumação" in texto and "operação desfeita" in texto


def test_simulacao_mostra_exemplos_e_as_pastas_novas(antiga):
    destino, _ = antiga
    texto = "\n".join(rearrumacao.formatar_resumo(rearrumacao.rearrumar(destino, simular=True)))

    assert "nada mudou ainda" in texto
    assert f"{PASTA_ANTIGA}/0001 - 22-09-2019 15h48m49 - A.jpg  →  {NOVO_A}" in texto
    assert "4 pastas" in texto  # 2018 não: a lixeira fica à parte
    assert "“2019/09 - setembro” a “Sem data”" in texto


def test_nome_novo_ocupado_por_arquivo_de_fora_ganha_2_e_ele_fica(antiga):
    destino, _ = antiga
    de_fora = destino / NOVO_A
    de_fora.parent.mkdir(parents=True)
    de_fora.write_bytes(b"arquivo que o programa nao conhece")

    resultado = rearrumacao.rearrumar(destino)

    assert resultado.trocados == 5
    assert de_fora.read_bytes() == b"arquivo que o programa nao conhece"
    assert (destino / NOVO_A.replace(" - A.jpg", " - A (2).jpg")).is_file()
    mover.desfazer(destino)
    assert de_fora.read_bytes() == b"arquivo que o programa nao conhece"


def test_arquivo_com_outro_tamanho_nao_e_mexido(antiga):
    destino, _ = antiga
    con = manifesto.abrir(destino)
    caminho = con.execute("SELECT caminho FROM biblioteca WHERE caminho LIKE '%B.jpg'").fetchone()[
        0
    ]
    con.close()
    with open(destino / caminho, "ab") as arquivo:
        arquivo.write(b"mexido depois")

    resultado = rearrumacao.rearrumar(destino)

    assert resultado.trocados == 4
    assert resultado.pulados == [
        (caminho, "o tamanho não bate com a cópia conferida (não foi mexido)")
    ]
    assert (destino / caminho).is_file()
    assert caminho in [linha[1] for linha in _manifesto(destino)]


def test_planejado_e_nao_copiado_so_muda_no_manifesto(antiga):
    destino, _ = antiga
    con = manifesto.abrir(destino)
    caminho = con.execute("SELECT caminho FROM biblioteca WHERE caminho LIKE '%C.jpg'").fetchone()[
        0
    ]
    con.execute("UPDATE biblioteca SET copiado_em = NULL WHERE caminho = ?", (caminho,))
    con.commit()
    con.close()
    estado_antigo, manifesto_antigo = _estado(destino), _manifesto(destino)

    resultado = rearrumacao.rearrumar(destino)

    assert (resultado.trocados, resultado.so_no_manifesto) == (5, 1)
    assert (destino / caminho).is_file()  # não é do programa: não sai do lugar
    assert "2020/01 - janeiro/01-01-2020 10h00m00 - C.jpg" in [r[1] for r in _manifesto(destino)]
    mover.desfazer(destino)
    assert (_estado(destino), _manifesto(destino)) == (estado_antigo, manifesto_antigo)


def test_parada_no_meio_fica_registrada_e_desfaz(antiga, monkeypatch):
    destino, _ = antiga
    estado_antigo, manifesto_antigo = _estado(destino), _manifesto(destino)
    controle = Controle()
    trocar = mover.trocar_de_pasta
    feitos = []

    def troca_e_para(origem: Path, alvo: Path) -> None:
        trocar(origem, alvo)
        feitos.append(alvo)
        if len(feitos) == 2:
            controle.parar()

    monkeypatch.setattr(mover, "trocar_de_pasta", troca_e_para)
    with pytest.raises(Cancelado):
        rearrumacao.rearrumar(destino, cancelar=controle)
    monkeypatch.undo()

    assert _situacoes(destino) == [mover.REARRUMADO, mover.REARRUMADO]
    for _, caminho, *_ in _manifesto(destino):
        assert (destino / caminho).is_file()  # o manifesto bate com o disco
    [op] = mover.listar_operacoes(destino)
    assert (op.arquivos, op.pendentes) == (2, 2)

    mover.desfazer(destino)
    assert (_estado(destino), _manifesto(destino)) == (estado_antigo, manifesto_antigo)


def test_queda_no_meio_e_acertada_sem_copiar_de_novo(antiga):
    """O programa caiu: um trocou de pasta e não foi gravado; outro foi anotado e não trocou."""
    destino, (estado_novo, _) = antiga
    estado_antigo, manifesto_antigo = _estado(destino), _manifesto(destino)
    rearrumacao.rearrumar(destino)
    con = manifesto.abrir(destino)
    itens = con.execute("SELECT id, sha256, copia, novo FROM operacao_itens ORDER BY id").fetchall()
    (x, sha_x, antigo_x, _), (y, sha_y, antigo_y, novo_y) = itens[0], itens[1]
    con.execute("UPDATE operacao_itens SET situacao = ? WHERE id IN (?, ?)", (mover.ENVIANDO, x, y))
    for sha, antigo in ((sha_x, antigo_x), (sha_y, antigo_y)):
        con.execute(
            "UPDATE biblioteca SET caminho = ?, pasta = ? WHERE sha256 = ?",
            (antigo, antigo.rsplit("/", 1)[0], sha),
        )
    con.commit()
    con.close()
    (destino / antigo_y).parent.mkdir(parents=True, exist_ok=True)
    os.rename(destino / novo_y, destino / antigo_y)  # Y não chegou a trocar

    resultado = organizacao.organizar(destino, fuso=BRASILIA)  # o passo 3 acerta antes de copiar

    assert (resultado.refeitos, resultado.copiados_agora) == (0, 0)
    for _, caminho, *_ in _manifesto(destino):
        assert (destino / caminho).is_file()
    assert len(_situacoes(destino)) == 4  # Y saiu do registro: não tinha trocado
    mover.desfazer(destino)
    assert (_estado(destino), _manifesto(destino)) == (estado_antigo, manifesto_antigo)


def test_desfazer_que_caiu_no_meio_termina_na_vez_seguinte(antiga):
    destino, _ = antiga
    estado_antigo, manifesto_antigo = _estado(destino), _manifesto(destino)
    rearrumacao.rearrumar(destino)
    con = manifesto.abrir(destino)
    item, antigo, novo = con.execute(
        "SELECT id, copia, novo FROM operacao_itens ORDER BY id"
    ).fetchone()
    con.execute("UPDATE operacao_itens SET situacao = ? WHERE id = ?", (mover.VOLTANDO, item))
    con.commit()
    con.close()
    (destino / antigo).parent.mkdir(parents=True, exist_ok=True)
    os.rename(destino / novo, destino / antigo)  # voltou, mas não foi gravado

    resultado = mover.desfazer(destino)

    assert (resultado.restaurados, resultado.desfeita) == (4, True)
    assert (_estado(destino), _manifesto(destino)) == (estado_antigo, manifesto_antigo)


def test_desfazer_quarentena_depois_de_rearrumar_recria_pela_copia_no_lugar_novo(
    base_curta, quarentena_de_teste
):
    zips, destino = base_curta / "zips", base_curta / "biblioteca"
    solta = zips / "solta"
    solta.mkdir(parents=True)
    foto = jpeg(7, data="2020:01:01 10:00:00")
    (solta / "C.jpg").write_bytes(foto)
    data_antes = (solta / "C.jpg").stat().st_mtime_ns
    _biblioteca(zips, destino)
    _para_formato_antigo(destino)
    quarentena_op = mover.mover(destino)
    assert quarentena_op.movidos == 1
    rearrumacao.rearrumar(destino)
    for arquivo in Path(quarentena_op.quarentenas[0]).rglob("C.jpg"):
        arquivo.unlink()  # o usuário apagou a quarentena

    resultado = mover.desfazer(destino, operacao=quarentena_op.operacao)

    assert (resultado.restaurados, resultado.da_biblioteca, resultado.falhas) == (1, 1, [])
    assert (solta / "C.jpg").read_bytes() == foto
    assert (solta / "C.jpg").stat().st_mtime_ns == data_antes


def test_sem_biblioteca_nao_ha_o_que_rearrumar(tmp_path, capsys):
    with pytest.raises(rearrumacao.SemBiblioteca):
        rearrumacao.rearrumar(tmp_path / "vazia", simular=True)
    assert main(["rearrumar", "--destino", str(tmp_path / "vazia")]) == 2
    assert "Não há biblioteca" in capsys.readouterr().err


def test_linha_de_comando_rearrumar_e_desfazer(antiga, capsys):
    destino, (estado_novo, _) = antiga
    estado_antigo = _estado(destino)

    assert main(["rearrumar", "--destino", str(destino), "--simular"]) == 0
    assert "simulação" in capsys.readouterr().out
    assert _estado(destino) == estado_antigo

    assert main(["rearrumar", "--destino", str(destino), "--sim"]) == 0
    assert _estado(destino) == estado_novo

    assert main(["desfazer", "--destino", str(destino), "--listar"]) == 0
    assert "rearrumação em Ano/Mês" in capsys.readouterr().out
    assert main(["desfazer", "--destino", str(destino), "--sim"]) == 0
    assert _estado(destino) == estado_antigo


def test_manifesto_do_schema_6_ganha_a_parte_e_o_caminho_novo(tmp_path):
    destino = tmp_path / "biblioteca"
    arquivo = manifesto.caminho(destino)
    arquivo.parent.mkdir(parents=True)
    con = sqlite3.connect(arquivo)
    con.executescript(
        "CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);"
        "INSERT INTO meta VALUES ('versao_schema', '6');"
        "CREATE TABLE biblioteca (sha256 TEXT PRIMARY KEY, caminho TEXT NOT NULL UNIQUE,"
        " pasta TEXT NOT NULL, tamanho INTEGER, tipo TEXT, data TEXT, origem_data TEXT NOT NULL,"
        " fonte TEXT, origem TEXT, planejado_em TEXT, copiado_em TEXT, erro TEXT);"
        "INSERT INTO biblioteca (sha256, caminho, pasta, origem_data)"
        " VALUES ('abc', '0001 - x/0001 - A.jpg', '0001 - x', 'exif');"
        "CREATE TABLE operacao_itens (id INTEGER PRIMARY KEY, operacao_id INTEGER NOT NULL,"
        " original TEXT NOT NULL, sha256 TEXT NOT NULL, tamanho INTEGER, mtime_ns INTEGER,"
        " copia TEXT NOT NULL, situacao TEXT NOT NULL, feito_em TEXT, restaurado_em TEXT,"
        " erro TEXT, quarentena TEXT);"
    )
    con.commit()
    con.close()

    con = manifesto.abrir(destino)
    try:
        itens = {linha[1] for linha in con.execute("PRAGMA table_info(operacao_itens)")}
        linhas = con.execute("SELECT sha256, caminho, parte FROM biblioteca").fetchall()
        versao = manifesto.ler_meta(con, "versao_schema")
    finally:
        con.close()
    assert "novo" in itens
    assert linhas == [("abc", "0001 - x/0001 - A.jpg", 1)]  # tudo o que existe está na parte 1
    assert versao == str(manifesto.VERSAO_SCHEMA)
