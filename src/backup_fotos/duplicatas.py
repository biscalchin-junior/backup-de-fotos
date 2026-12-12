"""Etapa 4 do roteiro (docs/roteiro-mvp.md): duplicados e o estado final de cada arquivo.

Cada arquivo da verificação termina em exatamente um estado (regra 4 do roteiro):

- `copiar`: foto ou vídeo que vai para a biblioteca; o passo 3 (Etapa 6) troca por `copiado`
  depois da cópia conferida;
- `duplicata`: mesmo conteúdo (SHA-256) de outro arquivo que fica; `duplicata_de` aponta para ele;
- `corrompido`: falhou no CRC do zip, não pôde ser lido ou o conteúdo não é uma foto/vídeo inteiro;
- `ignorado`: JSON de metadados ou arquivo que não é foto nem vídeo.

Qual cópia fica, nesta ordem: a de fora da lixeira do Google (`Takeout/Google Fotos/Lixeira`);
a que veio de zip (pasta solta que já veio nos zips é duplicata); a de "Fotos de AAAA" /
"Photos from AAAA" em vez da de álbum; a que tem JSON; a primeira lida.
Versão editada tem outro conteúdo, então não é duplicata. O álbum de cada cópia fica guardado
(nome como veio, com `�`), para a organização por álbum (M7) não perder o vínculo.
Tudo aqui é só cálculo: quem grava é `conferencia.py`.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass

COPIAR = "copiar"
COPIADO = "copiado"
DUPLICATA = "duplicata"
CORROMPIDO = "corrompido"
IGNORADO = "ignorado"

_PASTA_DE_ANO = re.compile(r"^(fotos de|photos from) \d{4}$", re.IGNORECASE)
_RAIZES_TAKEOUT = ("google fotos", "google photos")
_PASTAS_DA_LIXEIRA = ("lixeira", "trash", "bin")


@dataclass
class Arquivo:
    """Uma linha do manifesto com o que a Etapa 4 precisa."""

    id: int
    fonte_id: int
    tipo_fonte: str  # zip_takeout | zip_album | pasta
    ordem: int
    caminho_fonte: str
    caminho: str
    tamanho: int | None
    crc: int | None
    sha256: str | None
    integridade: str | None
    erro: str | None
    tipo: str | None
    formato: str | None
    json_id: int | None
    validacao: str | None  # da tabela conteudos (Etapa 3)
    motivo_validacao: str | None

    @property
    def eh_midia(self) -> bool:
        return self.tipo in ("foto", "video")

    @property
    def de_zip(self) -> bool:
        return self.tipo_fonte != "pasta"


@dataclass
class Decisao:
    situacao: str
    motivo: str | None = None
    duplicata_de: int | None = None
    album: str | None = None


def da_lixeira(tipo_fonte: str, caminho: str) -> bool:
    """Se veio da lixeira do Google Fotos (`Takeout/Google Fotos/Lixeira/...`)."""
    partes = caminho.split("/")
    return (
        tipo_fonte == "zip_takeout"
        and len(partes) >= 4
        and partes[1].casefold() in _RAIZES_TAKEOUT
        and partes[2].casefold() in _PASTAS_DA_LIXEIRA
    )


def album_de(arquivo: Arquivo) -> str | None:
    """Álbum do Google de onde veio esta cópia; None para "Fotos de AAAA", lixeira e pasta solta."""
    partes = arquivo.caminho.split("/")
    if arquivo.tipo_fonte == "zip_takeout":
        if da_lixeira(arquivo.tipo_fonte, arquivo.caminho):
            return None
        # Takeout/Google Fotos/<pasta>/arquivo
        if len(partes) >= 4 and partes[1].casefold() in _RAIZES_TAKEOUT:
            pasta = partes[2]
            return None if _PASTA_DE_ANO.match(pasta) else pasta
        return None
    if arquivo.tipo_fonte == "zip_album":
        if len(partes) >= 2:
            return partes[0]
        nome = posixpath.basename(arquivo.caminho_fonte.replace("\\", "/"))
        return re.sub(r"(-\d+-\d+)?\.zip$", "", nome, flags=re.IGNORECASE)
    return None


def _de_ano(arquivo: Arquivo) -> bool:
    partes = arquivo.caminho.split("/")
    return (
        arquivo.tipo_fonte == "zip_takeout"
        and len(partes) >= 4
        and bool(_PASTA_DE_ANO.match(partes[2]))
    )


def _preferencia(arquivo: Arquivo) -> tuple:
    """Menor = fica. Fora da lixeira do Google antes dela, zip antes de pasta solta, pasta do
    ano antes de álbum, com JSON antes."""
    return (
        da_lixeira(arquivo.tipo_fonte, arquivo.caminho),
        not arquivo.de_zip,
        not _de_ano(arquivo),
        arquivo.json_id is None,
        arquivo.ordem,
        arquivo.id,
    )


def separar(arquivos: list[Arquivo]) -> dict[int, Decisao]:
    """Decide o estado de cada arquivo. Devolve {id do arquivo: Decisao}."""
    decisoes: dict[int, Decisao] = {}
    bons_por_crc: dict[tuple[int, int], Arquivo] = {}
    grupos: dict[str, list[Arquivo]] = defaultdict(list)

    for arquivo in arquivos:
        album = album_de(arquivo) if arquivo.eh_midia else None
        if arquivo.tipo in ("json", "json_album"):
            decisoes[arquivo.id] = Decisao(IGNORADO, "metadados do Google (JSON)")
        elif not arquivo.eh_midia:
            decisoes[arquivo.id] = Decisao(IGNORADO, "não é foto nem vídeo")
        elif arquivo.integridade in ("corrompido", "erro_leitura"):
            decisoes[arquivo.id] = Decisao(
                CORROMPIDO, arquivo.erro or "não pôde ser lido", None, album
            )
        elif arquivo.sha256 is None or arquivo.validacao is None:
            decisoes[arquivo.id] = Decisao(
                CORROMPIDO, "não foi conferido (rode o passo 2 de novo)", None, album
            )
        elif arquivo.validacao == CORROMPIDO:
            decisoes[arquivo.id] = Decisao(
                CORROMPIDO, arquivo.motivo_validacao or "conteúdo danificado", None, album
            )
        else:
            grupos[arquivo.sha256].append(arquivo)
            if arquivo.crc is not None and arquivo.tamanho is not None:
                bons_por_crc.setdefault((arquivo.crc, arquivo.tamanho), arquivo)

    for copias in grupos.values():
        copias.sort(key=_preferencia)
        fica = copias[0]
        motivo = (
            "formato sem verificador: copiado sem conferir"
            if (fica.validacao == "nao_testado")
            else None
        )
        decisoes[fica.id] = Decisao(COPIAR, motivo, None, album_de(fica))
        for outra in copias[1:]:
            if da_lixeira(outra.tipo_fonte, outra.caminho) and not da_lixeira(
                fica.tipo_fonte, fica.caminho
            ):
                porque = "estava na lixeira do Google (fica a cópia de fora dela)"
            elif fica.de_zip and not outra.de_zip:
                porque = "já veio nos zips"
            elif _de_ano(fica) and album_de(outra):
                porque = "cópia do álbum (fica a da pasta do ano)"
            else:
                porque = "mesmo conteúdo de outra cópia"
            decisoes[outra.id] = Decisao(DUPLICATA, porque, fica.id, album_de(outra))

    # Arquivo do zip com CRC errado que tem cópia boa (mesmo CRC original e tamanho): nada se perde
    for arquivo in arquivos:
        decisao = decisoes[arquivo.id]
        if (
            decisao.situacao == CORROMPIDO
            and arquivo.integridade == "corrompido"
            and arquivo.crc is not None
            and (arquivo.crc, arquivo.tamanho) in bons_por_crc
        ):
            boa = bons_por_crc[(arquivo.crc, arquivo.tamanho)]
            decisao.motivo = f"{decisao.motivo} (há uma cópia boa em outra pasta: nada se perde)"
            decisao.duplicata_de = decisoes[boa.id].duplicata_de or boa.id
    return decisoes
