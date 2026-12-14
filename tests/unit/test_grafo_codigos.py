"""Códigos novos do grafo: registrados como avisos, com nome estável (arquitetura, seção 8)."""

from prometeu.document.codes import NEW_ERROR_CODES, NEW_WARNING_CODES


def test_codigos_do_parser_estao_registrados_como_avisos() -> None:
    assert {"INDEX_LIMIT", "INDEX_NOTE_SKIPPED"} <= NEW_WARNING_CODES


def test_codigos_do_parser_nao_entram_no_registro_de_erros_de_ingestao() -> None:
    # `NEW_ERROR_CODES` é do exit code da ingestão (39 códigos, fixados no gate F).
    assert not {"INDEX_LIMIT", "INDEX_NOTE_SKIPPED"} & set(NEW_ERROR_CODES)
