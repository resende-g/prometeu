"""Checagem do cabeçalho ``Host`` contra DNS rebinding (I5): exatamente ``127.0.0.1:<porta>``."""

import pytest

from prometeu.web.middleware import ErroWeb, verificar_host


def test_host_exato_passa() -> None:
    assert verificar_host("127.0.0.1:8080", 8080) is None


@pytest.mark.parametrize(
    "host",
    [
        None,
        "",
        "127.0.0.1",
        "127.0.0.1:",
        "127.0.0.1:9999",
        "127.0.0.1:08080",
        "127.0.0.1:8080 ",
        " 127.0.0.1:8080",
        "127.0.0.1:8080, evil.example",
        "localhost:8080",
        "0.0.0.0:8080",
        "[::1]:8080",
        "127.0.0.1.evil.example:8080",
        "evil.example:8080",
    ],
)
def test_host_diferente_do_exato_e_421(host: str | None) -> None:
    with pytest.raises(ErroWeb) as erro:
        verificar_host(host, 8080)
    assert erro.value.status == 421
    assert erro.value.codigo == "WEB_HOST_INVALID"
