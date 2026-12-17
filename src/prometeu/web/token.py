"""Token de acesso do servidor web: 32 bytes aleatórios, só em memória (nunca em arquivo)."""

import hmac
import secrets

TAMANHO_TOKEN_BYTES = 32


def gerar_token() -> str:
    """Token novo: 32 bytes do SO em base64url sem padding (43 caracteres)."""
    return secrets.token_urlsafe(TAMANHO_TOKEN_BYTES)


def comparar_token(recebido: str | None, esperado: str) -> bool:
    """Compara em tempo constante; texto de qualquer tipo (inclusive não ASCII) só dá ``False``."""
    if not recebido:
        return False
    try:
        return hmac.compare_digest(
            recebido.encode("utf-8", "surrogatepass"), esperado.encode("utf-8")
        )
    except UnicodeError:
        return False
