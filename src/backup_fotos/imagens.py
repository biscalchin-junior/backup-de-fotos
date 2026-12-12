"""Abrir com o Pillow as fotos grandes do próprio usuário (F-17).

O Pillow recusa, por segurança, imagem acima de 179 milhões de pontos (`DecompressionBombError`);
celular de 200 MP passa disso. Aqui a foto não é ataque: é do usuário.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

_trava = threading.Lock()
_abertas = 0
_limite: int | None = None


@contextmanager
def sem_limite() -> Iterator[None]:
    """Tira o limite do Pillow e o devolve quando a última abertura em andamento termina."""
    from PIL import Image

    global _abertas, _limite
    with _trava:
        if _abertas == 0:
            _limite, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, None
        _abertas += 1
    try:
        yield
    finally:
        with _trava:
            _abertas -= 1
            if _abertas == 0:
                Image.MAX_IMAGE_PIXELS = _limite
