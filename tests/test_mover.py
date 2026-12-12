"""Quarentena com desfazer (F-02 M5 ajustada pelo F-03, `docs/escopo-quarentena.md`).

A quarentena vai para uma pasta do teste (fixture `quarentena_de_teste`): os testes nunca criam nada
na raiz do disco de verdade. Fotos sintéticas criadas aqui.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import timedelta, timezone
from pathlib import Path

import pytest
from conftest import criar_zip, jpeg

from backup_fotos import conferencia, inventario, manifesto, mover, nucleos, organizacao, quarentena
from backup_fotos.cli import main
from backup_fotos.controle import Cancelado, Controle

BRASILIA = timezone(timedelta(hours=-3))
ANO = "Takeout/Google Fotos/Fotos de 2019/"
FOTO_ZIP = jpeg(1, data="2019:09:22 15:48:49")
FOTO_C = jpeg(2, data="2020:01:01 10:00:00")
CORTADA = jpeg(3, (320, 240))[:300]


@pytest.fixture
def pastas(base_curta):
    """(pasta dos zips, biblioteca) num caminho curto (a quarentena imita o caminho inteiro)."""
    zips = base_curta / "zips"
    zips.mkdir()
    return zips, base_curta / "biblioteca"


@pytest.fixture(autouse=True)
def _quarentena(quarentena_de_teste):
    return quarentena_de_teste


class Falsa:
    """Troca de pasta de mentira: recusa alguns nomes ou para no meio."""

    def __init__(self, recusar: set[str] | None = None, parar: Controle | None = None):
        self.recusar = recusar or set()
        self.parar = parar
        self.movidos: list[Path] = []

    def __call__(self, original: Path, alvo: Path) -> None:
        if original.name in self.recusar:
            raise PermissionError("arquivo em uso (de mentira)")
        mover.trocar_de_pasta(original, alvo)
        self.movidos.append(original)
        if self.parar is not None:
            self.parar.parar()


def _preparar(pastas):
    """Zip com 1 foto; pasta solta com: a mesma foto do zip, C, C repetida, um texto e um JPEG
    cortado. Passos 1 a 3 feitos."""
    zips, destino = pastas
    criar_zip(zips / "takeout.zip", {ANO + "A.jpg": FOTO_ZIP})
    solta = zips / "solta"
    (solta / "sub").mkdir(parents=True)
    (solta / "A.jpg").write_bytes(FOTO_ZIP)
    (solta / "C.jpg").write_bytes(FOTO_C)
    (solta / "sub" / "C (1).jpg").write_bytes(FOTO_C)
    (solta / "nota.txt").write_bytes(b"lista de compras")
    (solta / "cortada.jpg").write_bytes(CORTADA)
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    organizacao.organizar(destino, fuso=BRASILIA)
    return zips, solta, destino


def _movidos(solta: Path) -> list[Path]:
    return [solta / "A.jpg", solta / "C.jpg", solta / "sub" / "C (1).jpg"]


def _estado(arquivos: list[Path]) -> dict[Path, tuple[bytes, int]]:
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in arquivos}


def _operacoes(destino: Path) -> list[tuple]:
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        return con.execute(
            "SELECT id, terminada_em IS NOT NULL, desfeita_em FROM operacoes"
        ).fetchall()
    finally:
        con.close()


def _na_quarentena(raiz: Path) -> list[Path]:
    return sorted(p for p in raiz.rglob("*") if p.is_file()) if raiz.exists() else []


def test_simular_so_conta(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)

    resultado = mover.mover(destino, simular=True)

    assert resultado.a_mover == 3
    assert resultado.bytes_a_mover == len(FOTO_ZIP) + 2 * len(FOTO_C)
    assert dict(resultado.por_pasta) == {str(solta.resolve()): 3}
    assert all(p.is_file() for p in _movidos(solta))
    assert _operacoes(destino) == []
    assert not _quarentena.exists()
    texto = "\n".join(mover.formatar_resumo(resultado))
    assert "simulação (nada saiu do lugar ainda)" in texto
    assert "os zips nunca saem do lugar" in texto


def test_mover_leva_para_a_quarentena_imitando_o_caminho(pastas, _quarentena):
    zips, solta, destino = _preparar(pastas)
    zip_antes = (zips / "takeout.zip").read_bytes()
    antes = _estado(_movidos(solta))
    ids = {p: p.stat().st_ino for p in _movidos(solta)}

    resultado = mover.mover(destino)

    assert resultado.movidos == 3
    assert not resultado.falhas
    assert not any(p.exists() for p in _movidos(solta))
    pasta_op = _quarentena / resultado.pasta
    assert resultado.quarentenas == [str(pasta_op)]
    for original in _movidos(solta):
        o = original.resolve()
        na_q = pasta_op / o.relative_to(o.anchor)  # o caminho de antes, sem a letra do disco
        assert (na_q.read_bytes(), na_q.stat().st_mtime_ns) == antes[original]
        assert na_q.stat().st_ino == ids[original]  # troca de pasta, não cópia: sem limite
    assert len(_na_quarentena(_quarentena)) == 3
    # ficam: o zip (intocado), o que não é foto, o corrompido
    assert (zips / "takeout.zip").read_bytes() == zip_antes
    assert (solta / "nota.txt").is_file()
    assert (solta / "cortada.jpg").is_file()
    assert len(_operacoes(destino)) == 1
    assert mover.pode_desfazer(destino)
    assert "saíram do lugar" in "\n".join(mover.formatar_resumo(resultado))

    # segunda vez: nada muda
    de_novo = mover.mover(destino)
    assert (de_novo.movidos, de_novo.ja_na_quarentena, de_novo.operacao) == (0, 3, None)
    assert len(_na_quarentena(_quarentena)) == 3
    assert len(_operacoes(destino)) == 1


def test_quarentena_e_ignorada_na_verificacao(pastas, _quarentena):
    zips, solta, destino = _preparar(pastas)
    dentro = solta / quarentena.NOME / "2026-01-01 10h00m00"
    dentro.mkdir(parents=True)
    (dentro / "Z.jpg").write_bytes(jpeg(9))

    inventario.verificar(zips, destino)

    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        caminhos = [linha[0] for linha in con.execute("SELECT caminho FROM arquivos")]
    finally:
        con.close()
    assert caminhos and not any(quarentena.NOME in c for c in caminhos)


def test_desfazer_poe_de_volta_com_a_mesma_data(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)
    antes = _estado(_movidos(solta))
    mover.mover(destino)

    simulacao = mover.desfazer(destino, simular=True)
    assert (simulacao.a_restaurar, simulacao.a_recriar) == (3, 0)
    assert not any(p.exists() for p in _movidos(solta))

    resultado = mover.desfazer(destino)

    assert (resultado.restaurados, resultado.da_biblioteca) == (3, 0)
    assert resultado.desfeita
    assert _estado(_movidos(solta)) == antes
    assert _na_quarentena(_quarentena) == []  # voltou de verdade (e as pastas vazias saíram)
    assert not mover.pode_desfazer(destino)
    with pytest.raises(mover.NadaParaDesfazer):
        mover.desfazer(destino)
    assert "voltaram para o lugar" in "\n".join(mover.formatar_desfazer(resultado))

    # depois de desfeito, dá para mover de novo (vira outra operação, em outra pasta)
    assert mover.mover(destino).movidos == 3
    assert len(_operacoes(destino)) == 2


def test_desfazer_uma_operacao_do_meio_da_lista(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)
    antes = _estado(_movidos(solta))
    primeira = mover.mover(destino, mover_arquivo=Falsa(recusar={"C.jpg", "C (1).jpg"}))
    segunda = mover.mover(destino)
    assert (primeira.movidos, segunda.movidos) == (1, 2)
    assert primeira.pasta != segunda.pasta  # cada operação na sua pasta, mesmo no mesmo segundo

    lista = mover.listar_operacoes(destino)
    assert [op.id for op in lista] == [segunda.operacao, primeira.operacao]
    assert [(op.arquivos, op.pendentes) for op in lista] == [(2, 2), (1, 1)]

    resultado = mover.desfazer(destino, operacao=primeira.operacao)

    assert (resultado.restaurados, resultado.desfeita) == (1, True)
    assert _estado([solta / "A.jpg"]) == {solta / "A.jpg": antes[solta / "A.jpg"]}
    assert not (solta / "C.jpg").exists()  # a outra operação continua na quarentena
    lista = mover.listar_operacoes(destino)
    assert [op.desfeita for op in lista] == [False, True]
    with pytest.raises(mover.NadaParaDesfazer, match="já foi desfeita"):
        mover.desfazer(destino, operacao=primeira.operacao)

    assert mover.desfazer(destino).operacao == segunda.operacao  # padrão: a mais nova pendente
    assert _estado(_movidos(solta)) == antes


def test_so_as_10_ultimas_operacoes_entram_na_lista(pastas):
    _, _, destino = _preparar(pastas)
    con = manifesto.abrir(destino)
    con.executemany(
        "INSERT INTO operacoes (tipo, iniciada_em, terminada_em) VALUES ('mover', ?, ?)",
        [(f"2026-12-{d:02d}T10:00:00",) * 2 for d in range(1, 12)],
    )
    con.commit()
    con.close()

    lista = mover.listar_operacoes(destino)

    assert len(lista) == 10
    assert lista[0].id == 11 and lista[-1].id == 2
    with pytest.raises(mover.NadaParaDesfazer, match="não está entre as 10 últimas"):
        mover.desfazer(destino, operacao=1)


def test_desfazer_nunca_substitui_e_tenta_de_novo_so_o_que_faltou(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)
    mover.mover(destino)
    (solta / "C.jpg").write_bytes(b"outro arquivo que apareceu no lugar")

    resultado = mover.desfazer(destino)

    assert resultado.restaurados == 2
    assert not resultado.desfeita
    assert len(resultado.falhas) == 1
    assert "não foi substituído" in resultado.falhas[0][1]
    assert "continua na quarentena" in resultado.falhas[0][1]
    assert (solta / "C.jpg").read_bytes() == b"outro arquivo que apareceu no lugar"
    assert len(_na_quarentena(_quarentena)) == 1
    assert mover.pode_desfazer(destino)

    (solta / "C.jpg").unlink()
    de_novo = mover.desfazer(destino)
    assert (de_novo.restaurados, de_novo.desfeita) == (1, True)
    assert (solta / "C.jpg").read_bytes() == FOTO_C


def test_quarentena_apagada_pelo_usuario_recria_pela_biblioteca(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)
    antes = _estado(_movidos(solta))
    mover.mover(destino)
    for arquivo in _na_quarentena(_quarentena):
        arquivo.unlink()  # o usuário apagou a quarentena no Explorer

    simulacao = mover.desfazer(destino, simular=True)
    assert simulacao.a_recriar == 3
    resultado = mover.desfazer(destino)

    assert (resultado.restaurados, resultado.da_biblioteca, resultado.desfeita) == (3, 3, True)
    assert _estado(_movidos(solta)) == antes
    assert "recriados a partir da cópia conferida" in "\n".join(mover.formatar_desfazer(resultado))


def test_arquivo_mexido_na_quarentena_fica_la(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)
    mover.mover(destino)
    (na_q,) = [p for p in _na_quarentena(_quarentena) if p.name == "A.jpg"]
    na_q.write_bytes(bytes(len(FOTO_ZIP)))  # mesmo tamanho, outro conteúdo, outra data

    resultado = mover.desfazer(destino)

    assert resultado.restaurados == 2
    assert [m for _, m in resultado.falhas] == [
        "o arquivo na quarentena mudou (SHA-256 não bate; fica lá, não foi posto de volta)"
    ]
    assert not (solta / "A.jpg").exists() and na_q.is_file()


def test_original_que_mudou_nao_vai_para_a_quarentena(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)
    (solta / "A.jpg").write_bytes(FOTO_ZIP + b"mais")  # mudou o tamanho
    c = solta / "C.jpg"
    estado = c.stat()
    c.write_bytes(bytes(len(FOTO_C)))  # mesmo tamanho e mesma data, outro conteúdo
    os.utime(c, ns=(estado.st_atime_ns, estado.st_mtime_ns))

    resultado = mover.mover(destino)

    assert resultado.movidos == 1
    assert [m for _, m in resultado.pulados] == [
        "mudou depois da verificação (rode o passo 1 de novo)"
    ]
    assert [m for _, m in resultado.falhas] == [
        "o original mudou: o SHA-256 não bate com o conferido antes"
    ]
    assert (solta / "A.jpg").is_file() and c.is_file()
    assert not (solta / "sub" / "C (1).jpg").exists()


def test_copia_da_biblioteca_estragada_segura_o_original(pastas):
    _, solta, destino = _preparar(pastas)
    con = sqlite3.connect(manifesto.caminho(destino))
    (copia,) = con.execute("SELECT caminho FROM biblioteca WHERE caminho LIKE '%C.jpg'").fetchone()
    con.close()
    (destino / copia).write_bytes(bytes(len(FOTO_C)))

    resultado = mover.mover(destino)

    assert resultado.movidos == 1
    assert len(resultado.falhas) == 2
    assert all("a cópia na biblioteca não bate" in m for _, m in resultado.falhas)
    assert (solta / "C.jpg").is_file() and (solta / "sub" / "C (1).jpg").is_file()


def test_troca_que_falha_deixa_no_lugar_e_sem_registro(pastas, _quarentena):
    _, solta, destino = _preparar(pastas)
    falsa = Falsa(recusar={"A.jpg", "C.jpg", "C (1).jpg"})

    resultado = mover.mover(destino, mover_arquivo=falsa)

    assert resultado.movidos == 0
    assert len(resultado.falhas) == 3
    assert all("arquivo em uso" in m for _, m in resultado.falhas)
    assert all(p.is_file() for p in _movidos(solta))
    assert _operacoes(destino) == []  # nada saiu do lugar: nada a desfazer
    assert not mover.pode_desfazer(destino)
    assert _na_quarentena(_quarentena) == []


def test_sem_permissao_para_criar_a_quarentena_nada_sai_do_disco(pastas, monkeypatch, base_curta):
    _, solta, destino = _preparar(pastas)
    bloqueio = base_curta / "bloqueio"
    bloqueio.write_bytes(b"um arquivo no lugar da pasta")  # a pasta não pode ser criada
    monkeypatch.setattr(quarentena, "raiz", lambda caminho: bloqueio / quarentena.NOME)

    resultado = mover.mover(destino)

    assert resultado.movidos == 0
    assert len(resultado.falhas) == 3
    assert all("nada sai deste disco" in m for _, m in resultado.falhas)
    assert all(p.is_file() for p in _movidos(solta))
    assert _operacoes(destino) == []


def test_caminho_longo_demais_fica_no_lugar(pastas, _quarentena):
    zips, destino = pastas
    criar_zip(zips / "takeout.zip", {ANO + "A.jpg": FOTO_ZIP})
    solta = zips / "solta"
    funda = solta
    while len(str(funda.resolve())) < 200:
        funda = funda / "pasta-com-nome-comprido"
    funda.mkdir(parents=True)
    longa = funda / "C.jpg"
    longa.write_bytes(FOTO_C)
    (solta / "A.jpg").write_bytes(FOTO_ZIP)
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    organizacao.organizar(destino, fuso=BRASILIA)

    resultado = mover.mover(destino)

    assert resultado.movidos == 1
    assert [m.split(" (")[0] for _, m in resultado.falhas] == [
        "o caminho na quarentena passaria de 260 caracteres"
    ]
    assert longa.is_file() and not (solta / "A.jpg").exists()


def test_parar_no_meio_guarda_o_que_foi_e_da_para_desfazer(pastas):
    _, solta, destino = _preparar(pastas)
    controle = Controle()
    falsa = Falsa(parar=controle)

    with pytest.raises(Cancelado):
        mover.mover(destino, mover_arquivo=falsa, cancelar=controle)

    assert len(falsa.movidos) == 1
    assert _operacoes(destino)[0][1]  # a operação ficou fechada
    resultado = mover.desfazer(destino)
    assert (resultado.restaurados, resultado.desfeita) == (1, True)
    assert all(p.is_file() for p in _movidos(solta))


def test_operacao_antiga_da_lixeira_volta_pela_biblioteca(pastas):
    """Manifesto da M5 (schema 5): item `na_lixeira` sem caminho na quarentena."""
    _, solta, destino = _preparar(pastas)
    original = (solta / "A.jpg").resolve()
    st = original.stat()
    con = sqlite3.connect(manifesto.caminho(destino))
    sha, copia = con.execute(
        "SELECT sha256, caminho FROM biblioteca WHERE tamanho = ?", (len(FOTO_ZIP),)
    ).fetchone()
    con.execute("ALTER TABLE operacao_itens DROP COLUMN quarentena")
    con.execute("ALTER TABLE operacoes DROP COLUMN pasta")
    con.execute("UPDATE meta SET valor = '5' WHERE chave = 'versao_schema'")
    con.execute("INSERT INTO operacoes (id, tipo, iniciada_em) VALUES (1, 'mover', '2026-12-10')")
    con.execute(
        "INSERT INTO operacao_itens (operacao_id, original, sha256, tamanho, mtime_ns, copia,"
        " situacao) VALUES (1, ?, ?, ?, ?, ?, 'na_lixeira')",
        (str(original), sha, st.st_size, st.st_mtime_ns, copia),
    )
    con.commit()
    con.close()
    original.unlink()

    resultado = mover.desfazer(destino)  # abre e migra para o schema 6

    assert (resultado.restaurados, resultado.da_biblioteca, resultado.desfeita) == (1, 1, True)
    assert original.read_bytes() == FOTO_ZIP and original.stat().st_mtime_ns == st.st_mtime_ns
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        assert con.execute("SELECT valor FROM meta WHERE chave = 'versao_schema'").fetchone() == (
            str(manifesto.VERSAO_SCHEMA),
        )
        colunas = {linha[1] for linha in con.execute("PRAGMA table_info(operacao_itens)")}
    finally:
        con.close()
    assert "quarentena" in colunas


def test_sem_o_passo_3_avisa(pastas):
    zips, destino = pastas
    criar_zip(zips / "takeout.zip", {ANO + "A.jpg": FOTO_ZIP})
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)

    with pytest.raises(mover.SemBiblioteca, match="passo 3"):
        mover.mover(destino, simular=True)
    with pytest.raises(mover.NadaParaDesfazer):
        mover.desfazer(destino, simular=True)


def test_linha_de_comando_mover_e_desfazer(pastas, monkeypatch, capsys):
    _, solta, destino = _preparar(pastas)

    assert main(["mover", "--destino", str(destino), "--simular"]) == 0
    assert all(p.is_file() for p in _movidos(solta))
    monkeypatch.setattr("builtins.input", lambda texto: "n")
    assert main(["mover", "--destino", str(destino)]) == 0
    assert "Nada foi mexido." in capsys.readouterr().out
    assert all(p.is_file() for p in _movidos(solta))

    assert main(["mover", "--destino", str(destino), "--sim"]) == 0
    assert not any(p.exists() for p in _movidos(solta))
    assert "saíram do lugar" in capsys.readouterr().out

    assert main(["desfazer", "--destino", str(destino), "--listar"]) == 0
    saida = capsys.readouterr().out
    assert "pode desfazer" in saida and "A quarentena ocupa" in saida

    (operacao,) = [op.id for op in mover.listar_operacoes(destino)]
    assert main(["desfazer", "--destino", str(destino), "--operacao", str(operacao), "--sim"]) == 0
    assert all(p.is_file() for p in _movidos(solta))
    assert main(["desfazer", "--destino", str(destino), "--sim"]) == 2


def test_mover_em_varios_nucleos_da_o_mesmo_que_um(base_curta, _quarentena, monkeypatch):
    monkeypatch.setattr(nucleos, "memoria_livre", lambda: 64 * 1024**3)
    vistos = {}
    for nome in ("um", "varios"):
        zips = base_curta / nome / "z"
        zips.mkdir(parents=True)
        _, solta, destino = _preparar((zips, base_curta / nome / "bib"))
        forca = None
        if nome == "varios":
            forca = nucleos.Potencia(
                nucleos.EXTRA, nucleos=5, arquivo=base_curta / "v.json", medir=False
            )
        falsa = Falsa()
        feito = mover.mover(destino, mover_arquivo=falsa, potencia=forca)
        saiu = [p.relative_to(solta.resolve()).as_posix() for p in falsa.movidos]
        vistos[nome] = (feito.movidos, feito.bytes_movidos, saiu, len(feito.falhas))

    assert vistos["um"] == vistos["varios"] and vistos["um"][0] > 0
