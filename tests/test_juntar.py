"""F-25: juntar e organizar pastas, sem Takeout (só arquivos sintéticos, criados no teste).

As fotos ficam numa pasta de caminho curto (`base_curta`); a quarentena vai para uma pasta do teste.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import jpeg, mp4

from backup_fotos import extracao, juntar, manifesto, mover, nucleos
from backup_fotos.controle import Cancelado, Controle
from backup_fotos.juntar import ANO, ANO_MES, ANO_MES_DIA, PLANA, Pedido


@pytest.fixture(autouse=True)
def _quarentena(quarentena_de_teste):
    return quarentena_de_teste


@pytest.fixture(autouse=True)
def _sem_appdata(monkeypatch):
    """A pasta temporária do teste fica em `AppData`, que o programa bloqueia de verdade."""
    monkeypatch.setattr(juntar, "BLOQUEADAS", juntar.BLOQUEADAS - {"appdata"})


@pytest.fixture
def base(base_curta) -> Path:
    return base_curta


def _gravar(caminho: Path, dados: bytes) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(dados)
    return caminho


def _arquivos(destino: Path) -> list[str]:
    """Os arquivos do destino (relativos, com `/`), sem a área do programa."""
    return sorted(
        p.relative_to(destino).as_posix()
        for p in destino.rglob("*")
        if p.is_file() and manifesto.PASTA not in p.parts
    )


def _tudo(origens, destino, forma=ANO_MES, separar=False, voltar=False, potencia=None):
    pedido = Pedido(list(origens), destino, forma, separar)
    analise = juntar.analisar(pedido, potencia=potencia)
    return analise, juntar.juntar(analise, voltar)


def _duas_pastas(base: Path) -> tuple[Path, Path]:
    a, b = base / "a", base / "b"
    _gravar(a / "praia.jpg", jpeg(1, data="2024:03:15 10:20:30"))
    _gravar(a / "festa.jpg", jpeg(2, data="2023:12:31 23:59:00"))
    _gravar(b / "copia da praia.jpg", jpeg(1, data="2024:03:15 10:20:30"))  # idêntica à de a
    return a, b


def test_junta_por_ano_e_mes_e_a_foto_identica_entra_uma_vez(base):
    a, b = _duas_pastas(base)
    destino = base / "juntas"
    analise, r = _tudo([a, b], destino)
    assert len(analise.listagem.arquivos) == 3
    assert analise.identicas == 1 and len(analise.novos) == 2
    assert r.copiados == 2 and not r.falhas
    assert _arquivos(destino) == [
        "2023/12 - dezembro/31-12-2023 23h59m00 - festa.jpg",
        "2024/03 - março/15-03-2024 10h20m30 - praia.jpg",
    ]
    # a origem não foi mexida
    assert (a / "praia.jpg").is_file() and (b / "copia da praia.jpg").is_file()


def test_cada_forma_de_organizar(base):
    a, _ = _duas_pastas(base)
    _gravar(a / "video.mp4", mp4(3, criado=3_800_000_000))
    esperado = {
        ANO: ("2024/", "2023/"),
        ANO_MES_DIA: ("2024/03 - março/15/", "2023/12 - dezembro/31/"),
        PLANA: ("", ""),
    }
    for forma, (pasta_a, pasta_b) in esperado.items():
        destino = base / f"d-{forma}"
        _tudo([a], destino, forma)
        nomes = _arquivos(destino)
        assert any(n.startswith(pasta_a) and "praia" in n for n in nomes), (forma, nomes)
        assert any(n.startswith(pasta_b) and "festa" in n for n in nomes), (forma, nomes)
        if forma == PLANA:
            assert all("/" not in n for n in nomes), nomes


def test_separar_fotos_e_videos(base):
    a, _ = _duas_pastas(base)
    _gravar(a / "video.mp4", mp4(3))
    destino = base / "sep"
    _tudo([a], destino, ANO, separar=True)
    nomes = _arquivos(destino)
    assert sum(n.startswith("Fotos/") for n in nomes) == 2
    assert sum(n.startswith("Vídeos/") for n in nomes) == 1
    destino2 = base / "sep-plana"
    _tudo([a], destino2, PLANA, separar=True)
    assert {n.split("/")[0] for n in _arquivos(destino2)} == {"Fotos", "Vídeos"}


def test_sem_data_no_exif_vale_o_nome_e_depois_a_pasta_sem_data(base):
    a = base / "a"
    _gravar(a / "IMG_20190922_154849.jpg", jpeg(1))
    _gravar(a / "aleatoria.jpg", jpeg(2))
    destino = base / "d"
    _tudo([a], destino)
    assert _arquivos(destino) == [
        "2019/09 - setembro/22-09-2019 15h48m49 - IMG_20190922_154849.jpg",
        "Sem data/aleatoria.jpg",
    ]


def test_nome_igual_com_conteudo_diferente_ganha_numero(base):
    a, b = base / "a", base / "b"
    _gravar(a / "IMG.jpg", jpeg(1, data="2024:03:15 10:20:30"))
    _gravar(b / "IMG.jpg", jpeg(2, data="2024:03:15 10:20:30"))
    destino = base / "d"
    _tudo([a, b], destino)
    assert len(_arquivos(destino)) == 2
    assert any("(2)" in n for n in _arquivos(destino))


def test_rodar_de_novo_nao_copia_nem_duplica(base):
    a, b = _duas_pastas(base)
    destino = base / "d"
    _tudo([a, b], destino)
    analise, r = _tudo([a, b], destino)
    assert not analise.novos and len(analise.ja_la) == 2
    assert r.copiados == 0
    assert len(_arquivos(destino)) == 2


def test_foto_retirada_do_destino_so_volta_se_a_pessoa_pedir(base):
    a, b = _duas_pastas(base)
    destino = base / "d"
    _tudo([a, b], destino)
    sumiu = destino / "2023/12 - dezembro/31-12-2023 23h59m00 - festa.jpg"
    sumiu.unlink()
    analise, r = _tudo([a, b], destino)
    assert len(analise.retiradas) == 1 and not analise.novos
    assert r.copiados == 0 and not sumiu.exists()
    analise, r = _tudo([a, b], destino, voltar=True)
    assert r.copiados == 1 and r.voltaram == 1 and sumiu.is_file()


def test_destino_que_ja_existe_mantem_a_forma(base):
    a, b = _duas_pastas(base)
    destino = base / "d"
    _tudo([a], destino, ANO_MES)
    _gravar(b / "nova.jpg", jpeg(9, data="2022:01:02 03:04:05"))
    analise, _ = _tudo([b], destino, PLANA, separar=True)
    assert analise.forma == ANO_MES and analise.forma_herdada and not analise.separar
    assert "2022/01 - janeiro/02-01-2022 03h04m05 - nova.jpg" in _arquivos(destino)


def test_copia_interrompida_sem_registro_nao_vira_duplicata(base):
    a, _ = _duas_pastas(base)
    destino = base / "d"
    analise = juntar.analisar(Pedido([a], destino))
    primeira = juntar.planejar(analise)[0]
    _gravar(destino / primeira.relativo, primeira.lido.caminho.read_bytes())  # sobrou de antes
    r = juntar.juntar(analise)
    assert r.ja_estavam == 1 and r.copiados == 1
    assert len(_arquivos(destino)) == 2 and not any("(2)" in n for n in _arquivos(destino))


def test_arquivo_estranho_no_destino_nao_e_substituido(base):
    a, _ = _duas_pastas(base)
    destino = base / "d"
    analise = juntar.analisar(Pedido([a], destino))
    primeira = juntar.planejar(analise)[0]
    outro = _gravar(destino / primeira.relativo, b"outro conteudo")
    r = juntar.juntar(analise)
    assert outro.read_bytes() == b"outro conteudo"
    assert r.copiados == 2 and not r.falhas
    assert any("(2)" in n for n in _arquivos(destino))


def test_origem_que_mudou_depois_da_leitura_nao_entra(base):
    a, _ = _duas_pastas(base)
    destino = base / "d"
    analise = juntar.analisar(Pedido([a], destino))
    _gravar(a / "praia.jpg", jpeg(7, data="2024:03:15 10:20:30"))  # outro conteúdo
    r = juntar.juntar(analise)
    assert len(r.falhas) == 1 and "SHA-256" in r.falhas[0][1]
    assert r.copiados == 1
    assert not any("praia" in n for n in _arquivos(destino))
    assert not list(destino.rglob("*.parcial"))


# ---------- pastas que não podem ser origem ----------


def test_pastas_de_sistema_e_disco_inteiro_nao_sao_origem(base):
    destino = base / "d"
    for ruim in (Path("C:/Windows"), Path("C:/Windows/System32"), Path("C:/Program Files/X")):
        with pytest.raises(ValueError, match="não pode ser origem"):
            Pedido([ruim], destino).validar()
    with pytest.raises(ValueError, match="disco inteiro"):
        Pedido([Path(base.anchor)], destino).validar()
    with pytest.raises(ValueError, match="Escolha pelo menos uma"):
        Pedido([], destino).validar()
    with pytest.raises(ValueError, match="dentro do destino"):
        Pedido([destino / "sub"], destino).validar()
    with pytest.raises(ValueError, match="Forma"):
        Pedido([base], destino, forma="x").validar()
    with pytest.raises(ValueError, match="destino não pode"):
        Pedido([base], Path("C:/Windows/fotos")).validar()


def test_destino_dentro_da_origem_nao_e_lido_de_volta(base):
    a, _ = _duas_pastas(base)
    destino = a / "juntas"
    _tudo([a], destino)
    analise, r = _tudo([a], destino)
    assert (
        len(analise.listagem.arquivos) == 2 and r.copiados == 0
    )  # só as de `a`, não as do destino


def test_quarentena_e_area_do_programa_ficam_de_fora(base):
    a, _ = _duas_pastas(base)
    _gravar(a / manifesto.PASTA / "x.jpg", jpeg(5))
    _gravar(a / "Quarentena backup-fotos" / "y.jpg", jpeg(6))
    analise = juntar.analisar(Pedido([a], base / "d"))
    assert len(analise.listagem.arquivos) == 2  # praia e festa; as outras duas ficam de fora


# ---------- espaço ----------


def test_nao_cabe_nao_comeca(base, monkeypatch):
    a, _ = _duas_pastas(base)
    analise = juntar.analisar(Pedido([a], base / "d"))
    monkeypatch.setattr(extracao, "livre", lambda caminho: 10)
    analise.livre = 10
    assert not analise.cabe()
    with pytest.raises(juntar.SemEspaco, match="Não cabe"):
        juntar.juntar(analise)
    assert not (base / "d").exists() or not _arquivos(base / "d")
    assert any("NÃO CABE" in linha for linha in juntar.formatar_analise(analise))


def test_disco_que_enche_pausa_e_continua(base, monkeypatch):
    a, _ = _duas_pastas(base)
    analise = juntar.analisar(Pedido([a], base / "d"))
    folga = 1024**3
    estado = {"livre": folga + 10_000_000}
    monkeypatch.setattr(extracao, "livre", lambda caminho: estado["livre"])
    controle = Controle()
    avisos = []

    def ao_encher(falta):
        avisos.append(falta)
        estado["livre"] = folga + 10_000_000
        controle.retomar()

    # depois da primeira foto o disco "enche"
    original = juntar.organizacao.copiar_conferido
    chamadas = []

    def copiar(*args, **kwargs):
        resultado = original(*args, **kwargs)
        chamadas.append(1)
        if len(chamadas) == 1:
            estado["livre"] = 5
        return resultado

    monkeypatch.setattr(juntar.organizacao, "copiar_conferido", copiar)
    r = juntar.juntar(analise, controle=controle, ao_encher=ao_encher)
    assert len(avisos) == 1 and r.pausas_por_espaco == 1 and r.copiados == 2


def test_disco_que_enche_sem_quem_responda_para_com_aviso(base, monkeypatch):
    a, _ = _duas_pastas(base)
    analise = juntar.analisar(Pedido([a], base / "d"))
    estado = {"livre": 5 * 1024**3}
    monkeypatch.setattr(extracao, "livre", lambda caminho: estado["livre"])
    original = juntar.organizacao.copiar_conferido

    def copiar(*args, **kwargs):
        resultado = original(*args, **kwargs)
        estado["livre"] = 5
        return resultado

    monkeypatch.setattr(juntar.organizacao, "copiar_conferido", copiar)
    with pytest.raises(juntar.SemEspaco, match="encheu"):
        juntar.juntar(analise)
    assert len(_arquivos(base / "d")) == 1  # o que já foi copiado ficou


# ---------- arquivo que não abre, parar, vários núcleos ----------


def test_arquivo_que_nao_abre_vai_para_a_lista(base, monkeypatch):
    a, _ = _duas_pastas(base)
    ruim = a / "praia.jpg"
    abrir = open

    def abrir_com_defeito(caminho, *args, **kwargs):
        if str(caminho) == str(ruim):
            raise OSError(22, "Invalid argument")
        return abrir(caminho, *args, **kwargs)

    monkeypatch.setattr("builtins.open", abrir_com_defeito)
    analise = juntar.analisar(Pedido([a], base / "d"))
    monkeypatch.undo()
    assert len(analise.sem_leitura) == 1 and "nuvem" in analise.sem_leitura[0][1]
    assert len(analise.novos) == 1


def test_parar_na_analise_levanta_cancelado(base):
    a, _ = _duas_pastas(base)
    controle = Controle()
    controle.parar()
    with pytest.raises(Cancelado):
        juntar.analisar(Pedido([a], base / "d"), controle=controle)


def test_varios_nucleos_da_o_mesmo_resultado(base, tmp_path):
    a, b = _duas_pastas(base)
    forca = nucleos.Potencia(nucleos.EXTRA, nucleos=5, arquivo=tmp_path / "v.json", medir=False)
    um, _ = _tudo([a, b], base / "um")
    varios, _ = _tudo([a, b], base / "varios", potencia=forca)
    assert _arquivos(base / "um") == _arquivos(base / "varios")
    assert [lido.sha256 for lido in um.novos] == [lido.sha256 for lido in varios.novos]
    assert [lido.data for lido in um.novos] == [lido.data for lido in varios.novos]


# ---------- originais para a quarentena ----------


def test_originais_vao_para_a_quarentena_e_o_desfazer_poe_de_volta(base, _quarentena):
    a, b = _duas_pastas(base)
    destino = base / "d"
    analise, r = _tudo([a, b], destino)
    saida = juntar.mandar_originais(analise, r)
    assert saida.mandados == 3 and not saida.falhas  # as 3 origens, inclusive a idêntica
    assert not (a / "praia.jpg").exists() and not (a / "festa.jpg").exists()
    assert len(_arquivos(destino)) == 2  # as cópias ficam
    assert _quarentena.is_dir()
    assert mover.listar_operacoes(destino)[0].tipo == mover.JUNTAR

    volta = juntar.desfazer(destino)
    assert volta.restaurados == 3 and volta.desfeita and not volta.falhas
    assert (a / "praia.jpg").is_file() and (b / "copia da praia.jpg").is_file()
    assert (a / "festa.jpg").is_file()


def test_quarentena_com_varios_nucleos(base):
    a, b = _duas_pastas(base)
    forca = nucleos.Potencia(nucleos.EXTRA, nucleos=5, arquivo=base / "v.json", medir=False)
    analise, r = _tudo([a, b], base / "d", potencia=forca)
    saida = juntar.mandar_originais(analise, r, potencia=forca)
    assert saida.mandados == 3 and not saida.falhas


def test_original_que_mudou_nao_vai_para_a_quarentena(base):
    a, b = _duas_pastas(base)
    analise, r = _tudo([a, b], base / "d")
    _gravar(a / "festa.jpg", b"mudou depois da copia")
    saida = juntar.mandar_originais(analise, r)
    assert saida.mandados == 2 and len(saida.falhas) == 1
    assert (a / "festa.jpg").read_bytes() == b"mudou depois da copia"


def test_copia_estragada_no_destino_segura_o_original(base):
    a, b = _duas_pastas(base)
    destino = base / "d"
    _tudo([a, b], destino)  # o destino já tem tudo
    analise, r = _tudo([a, b], destino)  # agora "já estavam": a quarentena relê a cópia
    (destino / r.destinos[analise.ja_la[0].sha256]).write_bytes(b"estragada")
    saida = juntar.mandar_originais(analise, r)
    assert len(saida.falhas) >= 1
    assert all(f[1].startswith("a cópia no destino") for f in saida.falhas)


def test_original_retirado_que_nao_voltou_nao_vai_para_a_quarentena(base):
    a, b = _duas_pastas(base)
    destino = base / "d"
    _tudo([a, b], destino)
    (destino / "2023/12 - dezembro/31-12-2023 23h59m00 - festa.jpg").unlink()
    analise, r = _tudo([a, b], destino)  # `festa` é retirada e não volta
    saida = juntar.mandar_originais(analise, r)
    assert (a / "festa.jpg").is_file()
    assert saida.mandados == 2  # só as duas da praia


def test_quarentena_move_arquivo_do_teste_sem_levar_o_destino(base):
    a, _ = _duas_pastas(base)
    destino = base / "d"
    analise, r = _tudo([a], destino)

    def recusa(origem, alvo):
        raise OSError("sem permissão")

    saida = juntar.mandar_originais(analise, r, mover_arquivo=recusa)
    assert saida.mandados == 0 and len(saida.falhas) == 2
    assert saida.operacao is None  # nada saiu: não há o que desfazer
    assert (a / "praia.jpg").is_file()


def test_textos_em_portugues(base):
    a, b = _duas_pastas(base)
    analise, r = _tudo([a, b], base / "d")
    texto = "\n".join(juntar.formatar_analise(analise))
    assert "Vão ser copiados: 2 arquivos" in texto and "idênticas" in texto
    resumo = "\n".join(juntar.formatar_resumo(r, analise))
    assert "Copiados e conferidos: 2 fotos" in resumo and "Os originais não foram mexidos" in resumo
    saida = juntar.mandar_originais(analise, r)
    assert "Quarentena: 3 originais" in "\n".join(juntar.formatar_quarentena(saida))
    assert os.path.isdir(base / "d")


def test_resumo_diz_o_que_nao_foi_copiado_o_motivo_e_como_tentar_de_novo(base):
    a, b = _duas_pastas(base)
    analise, r = _tudo([a, b], base / "d")
    analise.sem_leitura.append((str(a / "nuvem.jpg"), "o arquivo está só na nuvem"))
    r.falhas.append((str(a / "x.jpg"), "a cópia não bateu no SHA-256"))
    texto = "\n".join(juntar.formatar_resumo(r, analise))
    assert "Copiados e conferidos: 2" in texto and "Não copiados: 2" in texto
    assert "só na nuvem" in texto and "não bateu no SHA-256" in texto
    assert "Para tentar de novo" in texto and "Juntar agora" in texto
    assert "nada foi apagado" in texto


def test_resumo_sem_falhas_diz_nenhum(base):
    a, b = _duas_pastas(base)
    analise, r = _tudo([a, b], base / "d")
    texto = "\n".join(juntar.formatar_resumo(r, analise))
    assert "Não copiados: nenhum." in texto and "Para tentar de novo" not in texto
    depois = "\n".join(juntar.formatar_resumo(r, analise, na_quarentena=True))
    assert "Os originais não foram mexidos" not in depois and "quarentena" in depois
