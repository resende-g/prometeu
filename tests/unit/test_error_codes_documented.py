from pathlib import Path

from prometeu.document.codes import NEW_ERROR_CODES, NEW_WARNING_CODES

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "guia-de-manutencao.md"


def test_every_new_code_is_documented_in_the_maintenance_guide():
    guide = GUIDE.read_text("utf-8")
    missing = [code for code in (*NEW_ERROR_CODES, *NEW_WARNING_CODES) if f"`{code}`" not in guide]
    assert missing == []
