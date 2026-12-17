from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_notice_registra_kit_como_base():
    notice = RAIZ / "NOTICE"
    assert notice.is_file(), "NOTICE deve existir na raiz do repositório"
    texto = notice.read_text(encoding="utf-8")
    assert "Minimal Landing Page Design" in texto
    assert "Figma" in texto
    assert "sem ativos copiados" in texto
    assert "lucide" in texto
    assert "ISC" in texto
