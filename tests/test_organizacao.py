"""Passo 3 (F-02 M4): Etapas 5 e 6 do roteiro, data de cada foto, pastas e cópia conferida.

Takeouts sintéticos criados aqui; os nomes imitam os do Takeout real.
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import sqlite3
from collections import namedtuple
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import criar_zip, jpeg, mp4, png

from backup_fotos import conferencia, datas, inventario, manifesto, organizacao
from backup_fotos.cli import main
from backup_fotos.controle import Cancelado, Controle

BRASILIA = timezone(timedelta(hours=-3))
RAIZ = "Takeout/Google Fotos/"
ANO = RAIZ + "Fotos de 2019/"
ALBUM = RAIZ + "Viagem/"
INSTANTE = 1569160129  # 2019-09-22 13:48:49 UTC = 10:48:49 em Brasília
DE_1970_A_1904 = 2_082_844_800
VIDEO_UTC = datetime(2021, 3, 4, 12, 0, 0, tzinfo=UTC)  # 09:00 em Brasília

PASTA_1 = "2018/01 - janeiro"
SETEMBRO = "2019/09 - setembro"
ESPERADOS = {
    f"{PASTA_1}/05-01-2018 10h10m10 - Screenshot_20180105-101010.png": "nome",
    f"{SETEMBRO}/22-09-2019 10h48m49 - IMG_B.jpg": "json",
    f"{SETEMBRO}/22-09-2019 15h48m49 - IMG_A.jpg": "exif",
    "2020/02 - fevereiro/02-02-2020 20h20m20 - IMG_SEM_EXTENSAO.jpg": "exif",
    "2021/03 - março/04-03-2021 09h00m00 - VID_X.mp4": "video",
    "Sem data/sem_nada.jpg": "sem_data",
}


def _json(segundos: int) -> bytes:
    return f'{{"photoTakenTime": {{"timestamp": "{segundos}"}}}}'.encode()


def _conteudos() -> dict[str, bytes]:
    cortada = jpeg(9, (320, 240))
    return {
        ANO + "IMG_A.jpg": jpeg(1, data="2019:09:22 15:48:49"),
        ANO + "IMG_A.jpg.supplemental-metadata.json": _json(INSTANTE - 86400 * 30),  # EXIF vence
        ANO + "IMG_B.jpg": jpeg(2),
        ANO + "IMG_B.jpg.supplemental-metadata.json": _json(INSTANTE),
        ANO + "Screenshot_20180105-101010.png": png(3),
        ANO + "VID_X.mp4": mp4(4, criado=int(VIDEO_UTC.timestamp()) + DE_1970_A_1904),
        ANO + "sem_nada.jpg": jpeg(5),
        ANO + "IMG_SEM_EXTENSAO": jpeg(6, data="2020:02:02 20:20:20"),
        ANO + "IMG_CORTADA.jpg": cortada[: len(cortada) // 2],
        ALBUM + "IMG_A.jpg": jpeg(1, data="2019:09:22 15:48:49"),
        ALBUM + "metadados.json": b"{}",
    }


def _preparar(pastas, conteudos=None, zips_extras: dict[str, dict] | None = None):
    zips, destino = pastas
    criar_zip(zips / "a.zip", conteudos or _conteudos())
    for nome, arquivos in (zips_extras or {}).items():
        criar_zip(zips / nome, arquivos)
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)
    return zips, destino


def _biblioteca(destino: Path) -> dict[str, bytes]:
    return {
        p.relative_to(destino).as_posix(): p.read_bytes()
        for p in destino.rglob("*")
        if p.is_file() and manifesto.PASTA not in p.parts
    }


def _situacoes(destino: Path) -> dict[str, str]:
    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        return dict(con.execute("SELECT caminho, situacao FROM arquivos"))
    finally:
        con.close()


def test_simular_nao_copia_nada(pastas):
    _, destino = _preparar(pastas)

    resultado = organizacao.organizar(destino, simular=True, fuso=BRASILIA)

    assert _biblioteca(destino) == {}
    assert resultado.simulacao
    assert (resultado.fotos, resultado.videos, resultado.pastas) == (5, 1, 5)
    assert resultado.a_copiar == 6
    assert resultado.copiados_agora == 0
    assert dict(resultado.origens) == {"exif": 2, "json": 1, "video": 1, "nome": 1, "sem_data": 1}
    assert organizacao.ultimo_resultado(destino) is None
    texto = "\n".join(organizacao.formatar_resumo(resultado))
    assert "simulação (nada foi copiado ainda)" in texto
    assert "5 fotos e 1 vídeos" in texto
    assert PASTA_1 in texto


def test_organiza_por_data_e_cada_copia_confere(pastas):
    _, destino = _preparar(pastas)
    originais = _conteudos()

    resultado = organizacao.organizar(destino, fuso=BRASILIA)

    copias = _biblioteca(destino)
    assert set(copias) == set(ESPERADOS)
    fontes = {
        "Screenshot_20180105-101010.png": ANO + "Screenshot_20180105-101010.png",
        "IMG_B.jpg": ANO + "IMG_B.jpg",
        "IMG_A.jpg": ANO + "IMG_A.jpg",
        "IMG_SEM_EXTENSAO.jpg": ANO + "IMG_SEM_EXTENSAO",
        "VID_X.mp4": ANO + "VID_X.mp4",
        "sem_nada.jpg": ANO + "sem_nada.jpg",
    }
    for caminho, conteudo in copias.items():
        original = originais[fontes[posixpath.basename(caminho).rsplit(" - ", 1)[-1]]]
        assert hashlib.sha256(conteudo).digest() == hashlib.sha256(original).digest()
    # a data de modificação da cópia é a data da foto
    copia_a = destino / f"{SETEMBRO}/22-09-2019 15h48m49 - IMG_A.jpg"
    esperado = datas.para_timestamp(datetime(2019, 9, 22, 15, 48, 49), BRASILIA)
    assert copia_a.stat().st_mtime == esperado
    assert not list(destino.rglob("*.parcial"))

    assert resultado.copiados_agora == 6
    assert not resultado.falhas
    assert resultado.relatorio is not None and resultado.relatorio.is_file()
    s = _situacoes(destino)
    assert s[ANO + "IMG_A.jpg"] == "copiado"
    assert s[ALBUM + "IMG_A.jpg"] == "duplicata"
    assert s[ANO + "IMG_CORTADA.jpg"] == "corrompido"
    assert s[ANO + "IMG_B.jpg.supplemental-metadata.json"] == "ignorado"
    assert set(s.values()) == {"copiado", "duplicata", "corrompido", "ignorado"}  # regra 4

    con = sqlite3.connect(manifesto.caminho(destino))
    try:
        origens = dict(con.execute("SELECT caminho, origem_data FROM biblioteca"))
    finally:
        con.close()
    assert origens == ESPERADOS

    ultimo = organizacao.ultimo_resultado(destino)
    assert (ultimo.ja_copiados, ultimo.pastas, ultimo.a_copiar) == (6, 5, 0)


def test_segunda_execucao_nao_muda_nada(pastas):
    _, destino = _preparar(pastas)
    organizacao.organizar(destino, fuso=BRASILIA)
    antes = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in destino.rglob("*") if p.is_file()}
    antes = {p: v for p, v in antes.items() if manifesto.PASTA not in p.parts}
    lidos = []

    resultado = organizacao.organizar(destino, fuso=BRASILIA, ao_progredir=lidos.append)

    depois = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in antes}
    assert depois == antes
    assert set(_biblioteca(destino)) == set(ESPERADOS)
    assert resultado.copiados_agora == 0
    assert resultado.ja_copiados == 6
    assert lidos == []  # nada foi lido de novo
    # passo 2 de novo (mesma verificação) não desfaz o "copiado"
    conferencia.conferir(destino)
    assert _situacoes(destino)[ANO + "IMG_A.jpg"] == "copiado"
    assert conferencia.ultimo_resultado(destino).copiar_fotos == 5


def test_parar_no_meio_e_continuar_depois(pastas):
    zips, destino = pastas
    extras = {"b.zip": {RAIZ + "Fotos de 2022/IMG_20220101_101010.jpg": jpeg(20)}}
    _preparar(pastas, zips_extras=extras)
    organizacao.organizar(destino, simular=True, fuso=BRASILIA)  # as datas ficam guardadas
    controle = Controle()

    def ao_progredir(p):
        if p.nome == "b.zip":
            controle.parar()

    with pytest.raises(Cancelado):
        organizacao.organizar(destino, fuso=BRASILIA, cancelar=controle, ao_progredir=ao_progredir)

    assert len(_biblioteca(destino)) == 6  # o a.zip terminou
    assert not list(destino.rglob("*.parcial"))
    assert organizacao.ultimo_resultado(destino).a_copiar == 1
    lidos = []
    resultado = organizacao.organizar(destino, fuso=BRASILIA, ao_progredir=lidos.append)
    assert {p.nome for p in lidos} == {"b.zip"}
    assert resultado.copiados_agora == 1
    assert len(_biblioteca(destino)) == 7


def test_copia_que_sumiu_da_biblioteca_e_refeita(pastas):
    _, destino = _preparar(pastas)
    organizacao.organizar(destino, fuso=BRASILIA)
    apagada = destino / f"{SETEMBRO}/22-09-2019 10h48m49 - IMG_B.jpg"
    apagada.unlink()

    resultado = organizacao.organizar(destino, fuso=BRASILIA)

    assert apagada.is_file()
    assert resultado.refeitos == 1
    assert resultado.copiados_agora == 1


def test_nunca_substitui_arquivo_que_ja_esta_na_biblioteca(pastas):
    _, destino = _preparar(pastas)
    ocupado = destino / f"{SETEMBRO}/22-09-2019 15h48m49 - IMG_A.jpg"
    ocupado.parent.mkdir(parents=True)
    ocupado.write_bytes(b"outra coisa do usuario")

    resultado = organizacao.organizar(destino, fuso=BRASILIA)

    assert ocupado.read_bytes() == b"outra coisa do usuario"
    assert resultado.copiados_agora == 5
    assert len(resultado.falhas) == 1
    assert "não foi substituído" in resultado.falhas[0][1]
    assert _situacoes(destino)[ANO + "IMG_A.jpg"] == "copiar"  # não copiado: fica pendente
    texto = "\n".join(organizacao.formatar_resumo(resultado))
    assert "1 cópias falharam" in texto
    assert main(["organizar", "--destino", str(destino)]) == 1  # ainda falha: não sobrescreve


def test_sem_espaco_nao_copia_nada(pastas, monkeypatch):
    _, destino = _preparar(pastas)
    Uso = namedtuple("Uso", "total used free")
    monkeypatch.setattr(organizacao.shutil, "disk_usage", lambda _: Uso(10, 5, 5))

    simulacao = organizacao.organizar(destino, simular=True)
    assert not simulacao.cabe
    assert "NÃO CABE" in "\n".join(organizacao.formatar_resumo(simulacao))
    with pytest.raises(organizacao.SemEspaco):
        organizacao.organizar(destino)
    assert _biblioteca(destino) == {}


def test_fotos_novas_numa_biblioteca_organizada_ficam_para_a_rodada_nova(pastas):
    zips, destino = _preparar(pastas)
    organizacao.organizar(destino, fuso=BRASILIA)
    antes = _biblioteca(destino)
    criar_zip(zips / "c.zip", {RAIZ + "Fotos de 2023/IMG_NOVA.jpg": jpeg(30)})
    inventario.verificar(zips, destino)
    conferencia.conferir(destino)

    with pytest.raises(organizacao.RodadaNova, match="1 fotos ou vídeos novos"):
        organizacao.organizar(destino, simular=True)
    with pytest.raises(organizacao.RodadaNova):
        organizacao.organizar(destino)
    assert _biblioteca(destino) == antes


def test_sem_o_passo_2_avisa(pastas):
    zips, destino = pastas
    with pytest.raises(organizacao.SemConferencia):
        organizacao.organizar(destino)
    criar_zip(zips / "a.zip", {ANO + "A.jpg": jpeg(1)})
    inventario.verificar(zips, destino)
    with pytest.raises(organizacao.SemConferencia):
        organizacao.organizar(destino)


def test_fuso_decide_o_dia_da_foto_so_com_json(pastas):
    # 02:00 de 1º de janeiro de 2020 em UTC ainda é 31 de dezembro de 2019 em Brasília
    conteudos = {
        ANO + "IMG_N.jpg": jpeg(1),
        ANO + "IMG_N.jpg.supplemental-metadata.json": _json(1577844000),
    }
    _, destino = _preparar(pastas, conteudos)

    organizacao.organizar(destino, fuso=BRASILIA)

    assert set(_biblioteca(destino)) == {"2019/12 - dezembro/31-12-2019 23h00m00 - IMG_N.jpg"}


def test_origem_nao_e_alterada(pastas, tmp_path):
    zips, destino = pastas
    solta = tmp_path / "solta"
    solta.mkdir()
    (solta / "IMG_20200101_101010.jpg").write_bytes(jpeg(40))
    criar_zip(zips / "a.zip", _conteudos())
    arquivos = [*zips.iterdir(), *solta.iterdir()]
    antes = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in arquivos}
    inventario.verificar(zips, destino, [solta])
    conferencia.conferir(destino)

    resultado = organizacao.organizar(destino, fuso=BRASILIA)

    assert resultado.copiados_agora == 7
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in arquivos} == antes


# ---------- o plano das pastas (só cálculo) ----------


def _item(
    n: int,
    data: datetime | None,
    nome: str = "IMG.jpg",
    formato: str = "jpeg",
    pasta: str = "Fotos de 2019",
):
    return organizacao.Item(
        sha256=f"{n:064x}",
        arquivo_id=n,
        fonte_id=1,
        tipo_fonte="zip_takeout",
        ordem=1,
        caminho_fonte="C:/zips/a.zip",
        caminho=f"Takeout/Google Fotos/{pasta}/{nome}",
        tamanho=10,
        tipo="foto",
        formato=formato,
        json_id=None,
        data_conteudo=None,
        origem_conteudo=None,
        data_lida_em=None,
        data=data,
        origem_data=datas.EXIF if data else datas.SEM_DATA,
    )


def _caminhos(itens, destino=Path("C:/Biblioteca"), ocupados=()):
    return [p.caminho for p in organizacao.planejar(itens, destino, ocupados)]


def test_plano_ano_e_mes_sem_limite_por_pasta():
    """F-08: a pasta do ano e, dentro, uma por mês; o mês fica inteiro, sem limite de 1000."""
    itens = [
        _item(n, datetime(2023, 7, 1 + n % 28, 8, n // 60 % 60, n % 60), f"F{n}.jpg")
        for n in range(1, 1201)
    ]
    itens += [
        _item(2001, datetime(2023, 8, 31, 23, 59, 59), "IMG_1234.jpg"),
        _item(2002, datetime(2022, 12, 31, 10), "VELHA.jpg"),
        _item(2003, datetime(2023, 3, 2, 14, 22, 33), "MARCO.jpg"),
        _item(2004, None, "sem_nada.jpg"),
    ]

    plano = organizacao.planejar(itens, Path("C:/Biblioteca"))

    por_pasta: dict[str, int] = {}
    for p in plano:
        por_pasta[p.pasta] = por_pasta.get(p.pasta, 0) + 1
        assert p.caminho.startswith(p.pasta + "/")
    assert list(por_pasta) == [  # ordem cronológica, Sem data no fim
        "2022/12 - dezembro",
        "2023/03 - março",
        "2023/07 - julho",
        "2023/08 - agosto",
        "Sem data",
    ]
    assert por_pasta["2023/07 - julho"] == 1200
    caminhos = [p.caminho for p in plano]
    assert "2023/08 - agosto/31-08-2023 23h59m59 - IMG_1234.jpg" in caminhos
    assert "2023/03 - março/02-03-2023 14h22m33 - MARCO.jpg" in caminhos
    assert caminhos[-1] == "Sem data/sem_nada.jpg"  # sem data: o nome original
    julho = [c for c in caminhos if c.startswith("2023/07")]
    assert julho == sorted(julho, key=lambda c: datetime.strptime(c[16:35], "%d-%m-%Y %Hh%Mm%S"))
    assert len(set(caminhos)) == len(caminhos)


def test_nome_igual_na_mesma_pasta_ganha_numero():
    data = datetime(2023, 7, 15, 14, 22, 33)
    itens = [
        _item(1, data, "IMG_1234.jpg"),
        _item(2, data, "img_1234.JPG", pasta="Viagem"),  # o Windows não separa maiúsculas
        _item(3, data, "IMG_1234.jpg", pasta="Outro"),
        _item(4, None, "foto.jpg"),
        _item(5, None, "foto.jpg", pasta="Viagem"),
        _item(6, datetime(2023, 7, 15, 14, 22, 34), "IMG_1234.jpg"),  # outro segundo: sem número
    ]

    assert _caminhos(itens) == [
        "2023/07 - julho/15-07-2023 14h22m33 - IMG_1234.jpg",
        "2023/07 - julho/15-07-2023 14h22m33 - img_1234 (2).JPG",
        "2023/07 - julho/15-07-2023 14h22m33 - IMG_1234 (3).jpg",
        "2023/07 - julho/15-07-2023 14h22m34 - IMG_1234.jpg",
        "Sem data/foto.jpg",
        "Sem data/foto (2).jpg",
    ]


def test_plano_nao_repete_caminho_ja_ocupado():
    """Base para acrescentar: o nome que já está na biblioteca nunca é usado de novo."""
    data = datetime(2023, 7, 15, 14, 22, 33)
    ocupados = [
        "2023/07 - julho/15-07-2023 14h22m33 - img_1234.jpg",
        "2023/07 - julho/15-07-2023 14h22m33 - IMG_1234 (2).jpg",
        "Sem data/foto.jpg",
    ]

    assert _caminhos(
        [_item(1, data, "IMG_1234.jpg"), _item(2, None, "foto.jpg")], ocupados=ocupados
    ) == [
        "2023/07 - julho/15-07-2023 14h22m33 - IMG_1234 (3).jpg",
        "Sem data/foto (2).jpg",
    ]


def test_lixeira_do_google_fica_numa_pasta_separada():
    """F-07 (decisão do usuário, 10/12/2026): o que estava na lixeira fica fora dos meses."""
    itens = [
        _item(1, datetime(2020, 1, 1, 10), "A.jpg"),
        _item(2, datetime(2020, 1, 1, 9), "L1.jpg", pasta="Lixeira"),
        _item(3, None, "L2.jpg", pasta="Lixeira"),
        _item(4, datetime(2019, 5, 5, 8), "L3.jpg", pasta="Lixeira"),
        _item(5, None, "S.jpg"),
        _item(6, None, "S.jpg", pasta="Lixeira"),
    ]

    assert _caminhos(itens) == [
        "2020/01 - janeiro/01-01-2020 10h00m00 - A.jpg",
        "Sem data/S.jpg",
        "Lixeira do Google/05-05-2019 08h00m00 - L3.jpg",
        "Lixeira do Google/01-01-2020 09h00m00 - L1.jpg",
        "Lixeira do Google/L2.jpg",
        "Lixeira do Google/S.jpg",  # outra pasta: o mesmo nome não ganha número
    ]


def test_nome_do_arquivo():
    data = datetime(2015, 3, 2, 14, 22, 33)
    assert (
        organizacao.nome_do_arquivo(_item(1, data, "IMG_1234.jpg"), 200)
        == "02-03-2015 14h22m33 - IMG_1234.jpg"
    )
    assert (
        organizacao.nome_do_arquivo(_item(1, data, "IMG_1234.jpg"), 200, 2)
        == "02-03-2015 14h22m33 - IMG_1234 (2).jpg"
    )
    # sem data: o nome original; sem extensão: vem do formato do conteúdo
    assert organizacao.nome_do_arquivo(_item(1, None, "VID", "mp4"), 200) == "VID.mp4"
    # caractere que o Windows não aceita vira _
    assert organizacao.nome_do_arquivo(_item(1, None, 'a:b?"c.jpg'), 200) == "a_b__c.jpg"
    # nome reservado do Windows (sem data fica o nome original)
    assert organizacao.nome_do_arquivo(_item(1, None, "CON.jpg"), 200) == "_CON.jpg"
    assert organizacao.nome_do_arquivo(_item(1, None, "nul.tar.jpg"), 200) == "_nul.tar.jpg"
    # caminho longo: o nome original é cortado, o número e a extensão ficam
    longo = organizacao.nome_do_arquivo(_item(1, data, "x" * 300 + ".jpg"), 120)
    assert len(longo) == 120 and longo.endswith("x.jpg")
    longo = organizacao.nome_do_arquivo(_item(1, data, "x" * 300 + ".jpg"), 120, 12)
    assert len(longo) == 120 and longo.endswith("x (12).jpg")
    assert organizacao.nome_da_pasta(data) == "2015/03 - março"
    assert organizacao.nome_da_pasta(None) == "Sem data"


def test_caminho_longo_cabe_no_limite_do_windows():
    destino = Path("C:/" + "b" * 100)
    itens = [_item(n, datetime(2023, 7, 15, 14, 22, 33), "x" * 300 + ".jpg") for n in (1, 2)]

    caminhos = _caminhos(itens, destino)

    assert caminhos[1].endswith(" (2).jpg")
    assert all(len(str(destino)) + 1 + len(c) <= organizacao.LIMITE_CAMINHO for c in caminhos)


# ---------- a cópia conferida ----------


def test_copia_que_nao_confere_nao_fica(tmp_path):
    conteudo = b"conteudo da foto"
    final = tmp_path / "bib" / "foto.jpg"

    motivo = organizacao.copiar_conferido(
        lambda: io.BytesIO(conteudo), final, hashlib.sha256(b"outro").hexdigest(), None
    )

    assert "não bate" in motivo
    assert not final.exists()
    assert not list(tmp_path.rglob("*.parcial"))
    sha = hashlib.sha256(conteudo).hexdigest()
    assert organizacao.copiar_conferido(lambda: io.BytesIO(conteudo), final, sha, None) is None
    assert final.read_bytes() == conteudo
    # a mesma foto já no lugar: não copia de novo e não acusa falha
    assert organizacao.copiar_conferido(lambda: io.BytesIO(b"x"), final, sha, None) is None
    assert final.read_bytes() == conteudo


def test_cli_organizar(pastas, capsys):
    _, destino = _preparar(pastas)

    assert main(["organizar", "--destino", str(destino), "--simular"]) == 0
    assert "simulação" in capsys.readouterr().out
    assert _biblioteca(destino) == {}

    assert main(["organizar", "--destino", str(destino)]) == 0
    saida = capsys.readouterr().out
    assert "copiados agora: 6" in saida
    assert "Relatório:" in saida
    assert len(_biblioteca(destino)) == 6


def test_cli_organizar_sem_o_passo_2(tmp_path, capsys):
    assert main(["organizar", "--destino", str(tmp_path / "bib")]) == 2
    assert "passos 1 e 2" in capsys.readouterr().err


def test_manifesto_do_schema_3_ganha_as_colunas_das_datas(tmp_path):
    destino = tmp_path / "biblioteca"
    arquivo = manifesto.caminho(destino)
    arquivo.parent.mkdir(parents=True)
    con = sqlite3.connect(arquivo)
    con.executescript(
        "CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);"
        "INSERT INTO meta VALUES ('versao_schema', '3');"
        "CREATE TABLE arquivos (id INTEGER PRIMARY KEY, fonte_id INTEGER NOT NULL,"
        " caminho TEXT NOT NULL, sha256 TEXT);"
        "CREATE TABLE conteudos (sha256 TEXT PRIMARY KEY, validacao TEXT NOT NULL, motivo TEXT,"
        " testado_com TEXT, testado_em TEXT);"
        "INSERT INTO conteudos (sha256, validacao) VALUES ('abc', 'ok');"
    )
    con.commit()
    con.close()

    con = manifesto.abrir(destino)
    try:
        conteudos = {linha[1] for linha in con.execute("PRAGMA table_info(conteudos)")}
        arquivos = {linha[1] for linha in con.execute("PRAGMA table_info(arquivos)")}
        linhas = con.execute("SELECT sha256, validacao, data_lida_em FROM conteudos").fetchall()
        biblioteca = con.execute("SELECT COUNT(*) FROM biblioteca").fetchone()
    finally:
        con.close()
    assert {"data_conteudo", "origem_conteudo", "data_lida_em"} <= conteudos
    assert "data_json" in arquivos
    assert linhas == [("abc", "ok", None)]
    assert biblioteca == (0,)


def test_resumo_da_biblioteca_gravada(pastas):
    _, destino = _preparar(pastas)
    organizacao.organizar(destino, fuso=BRASILIA)

    texto = "\n".join(organizacao.formatar_resumo(organizacao.ultimo_resultado(destino)))

    assert "última cópia em" in texto
    assert "5 fotos e 1 vídeos" in texto
    assert "copiados agora" not in texto
    assert "nada novo" not in texto
    segunda = organizacao.formatar_resumo(organizacao.organizar(destino, fuso=BRASILIA))
    assert "  nada novo para copiar: a biblioteca já estava completa" in segunda
