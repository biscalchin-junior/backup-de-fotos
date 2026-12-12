import pytest

from backup_fotos import __version__
from backup_fotos.cli import main


def test_sem_comando_mostra_ajuda(capsys):
    assert main([]) == 0
    assert "backup-fotos" in capsys.readouterr().out


def test_version(capsys):
    with pytest.raises(SystemExit) as saida:
        main(["--version"])
    assert saida.value.code == 0
    assert __version__ in capsys.readouterr().out
