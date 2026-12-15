"""Lista fechada de órgãos da regra ``orgaos`` (G6).

Só entra aqui o que a regra liga. O id é ``orgao-`` + a chave canônica (arquitetura 4.2):
a **sigla em minúsculas** quando o órgão tem sigla, ou o slug do nome quando não tem.
A regra de julgados (G5) gera os mesmos ids para STF e STJ: o id depende só da chave
canônica, nunca da forma escrita no texto.

Decisões:

* ``siglas`` são formas exatas, em maiúsculas. Cada sigla aponta para um único órgão.
* ``nomes`` são formas por extenso exatas (com acento, maiúsculas e minúsculas como aqui).
  Órgão cuja sigla tem mais de um id (BACEN e BCB, ambos o Banco Central) fica **sem nome**:
  o nome sozinho não diz qual id usar.
* Siglas ambíguas (``TRF`` sem região, ``TJ``, ``TRT``, ``TRE``, ``MP``) não entram: só as
  formas que identificam um órgão só (``TRF1`` a ``TRF6``).
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Orgao:
    id: str
    titulo: str  # derivado da tabela, nunca do texto da nota
    siglas: tuple[str, ...]
    nomes: tuple[str, ...]


def _com_sigla(sigla: str, *nomes: str) -> Orgao:
    return Orgao(f"orgao-{sigla.lower()}", sigla, (sigla,), nomes)


def _sem_sigla(slug: str, nome: str) -> Orgao:
    return Orgao(f"orgao-{slug}", nome, (), (nome,))


ORGAOS: tuple[Orgao, ...] = (
    _com_sigla("STF", "Supremo Tribunal Federal"),
    _com_sigla("STJ", "Superior Tribunal de Justiça"),
    _com_sigla("TST", "Tribunal Superior do Trabalho"),
    _com_sigla("TSE", "Tribunal Superior Eleitoral"),
    _com_sigla("STM", "Superior Tribunal Militar"),
    _com_sigla("TCU", "Tribunal de Contas da União"),
    _com_sigla("CNJ", "Conselho Nacional de Justiça"),
    _com_sigla("CNMP", "Conselho Nacional do Ministério Público"),
    _com_sigla("AGU", "Advocacia-Geral da União"),
    _com_sigla("ANPD", "Autoridade Nacional de Proteção de Dados"),
    _com_sigla("CVM", "Comissão de Valores Mobiliários"),
    _com_sigla("BACEN"),
    _com_sigla("BCB"),
    _com_sigla("TRF1", "Tribunal Regional Federal da 1ª Região"),
    _com_sigla("TRF2", "Tribunal Regional Federal da 2ª Região"),
    _com_sigla("TRF3", "Tribunal Regional Federal da 3ª Região"),
    _com_sigla("TRF4", "Tribunal Regional Federal da 4ª Região"),
    _com_sigla("TRF5", "Tribunal Regional Federal da 5ª Região"),
    _com_sigla("TRF6", "Tribunal Regional Federal da 6ª Região"),
    _sem_sigla("congresso-nacional", "Congresso Nacional"),
    _sem_sigla("presidencia-republica", "Presidência da República"),
    _sem_sigla("ministerio-justica", "Ministério da Justiça"),
)
