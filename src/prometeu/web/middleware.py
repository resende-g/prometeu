"""Regras comuns a toda resposta do servidor web: erro padronizado, ``Host`` e cabeçalhos."""

HOST_LOOPBACK = "127.0.0.1"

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


def verificar_host(host: str | None, porta: int) -> None:
    """``Host`` exatamente ``127.0.0.1:<porta>`` (contra DNS rebinding); senão 421."""
    if host != f"{HOST_LOOPBACK}:{porta}":
        raise ErroWeb(421, "WEB_HOST_INVALID", "Cabeçalho Host inválido para este servidor.")
