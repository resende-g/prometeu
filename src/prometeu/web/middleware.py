"""Regras comuns a toda resposta do servidor web: erro padronizado, ``Host`` e cabeçalhos."""

from collections.abc import Mapping

HOST_LOOPBACK = "127.0.0.1"
CABECALHO_PROPRIO = "X-Prometeu-Token"

CSP = (
    "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'none'; worker-src 'self'"
)

# Em toda resposta, de sucesso ou de erro. Nenhum cabeçalho CORS, de propósito.
CABECALHOS_DE_SEGURANCA: tuple[tuple[str, str], ...] = (
    ("Content-Security-Policy", CSP),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
)


class ErroWeb(Exception):
    """Erro de requisição: vira ``{"codigo","mensagem"}`` com o status HTTP, sem pilha."""

    def __init__(self, status: int, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.status = status
        self.codigo = codigo
        self.mensagem = mensagem


def _origem_invalida() -> ErroWeb:
    return ErroWeb(403, "WEB_ORIGIN_INVALID", "Origem da requisição não permitida.")


def verificar_csrf(
    headers: Mapping[str, str], origin: str | None, porta: int | None = None
) -> None:
    """CSRF: cabeçalho próprio obrigatório (força preflight; sem CORS é recusado) e ``Origin``.

    ``Origin`` ausente passa (cliente que não é navegador). Presente, tem de ser exatamente
    ``http://127.0.0.1:<porta>`` (qualquer porta numérica se ``porta`` não for dada); senão 403.
    """
    if CABECALHO_PROPRIO.lower() not in {nome.lower() for nome in headers}:
        raise _origem_invalida()
    if origin is None:
        return
    prefixo = f"http://{HOST_LOOPBACK}:"
    if porta is None:
        proprio = origin.startswith(prefixo) and origin[len(prefixo) :].isascii()
        proprio = proprio and origin[len(prefixo) :].isdigit()
    else:
        proprio = origin == f"{prefixo}{porta}"
    if not proprio:
        raise _origem_invalida()


def verificar_host(host: str | None, porta: int) -> None:
    """``Host`` exatamente ``127.0.0.1:<porta>`` (contra DNS rebinding); senão 421."""
    if host != f"{HOST_LOOPBACK}:{porta}":
        raise ErroWeb(421, "WEB_HOST_INVALID", "Cabeçalho Host inválido para este servidor.")
