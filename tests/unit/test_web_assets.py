import json
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FRONT = RAIZ / "web" / "frontend"
ICONE_TSX = FRONT / "src" / "components" / "Icone.tsx"

KIT_TS = FRONT / "src" / "components" / "iconesKit.ts"
FOLHA = RAIZ / "docs" / "brand" / "fonte" / "icones.svg"

# Usos da interface que precisam de desenho (gate J: folha de ícones fornecida pelo Gabriel).
USOS = (
    "upload",
    "conhecimento",
    "conectar-ia",
    "configuracoes",
    "termos",
    "buscar",
    "filtrar",
    "mostrar",
    "ocultar",
    "expandir",
    "erro",
    "carregando",
    "confirmar",
)


def test_notice_registra_kit_como_base():
    notice = RAIZ / "NOTICE"
    assert notice.is_file(), "NOTICE deve existir na raiz do repositório"
    texto = notice.read_text(encoding="utf-8")
    assert "Minimal Landing Page Design" in texto
    assert "Figma" in texto
    assert "sem ativos copiados" in texto
    assert "lucide" in texto
    assert "ISC" in texto


def test_icone_desenha_os_usos_com_a_folha_do_projeto():
    texto = ICONE_TSX.read_text(encoding="utf-8")
    assert 'from "./iconesKit"' in texto and "lucide" not in texto
    for uso in USOS:
        assert re.search(rf'["\']?{re.escape(uso)}["\']?\s*:\s*"[a-z-]+"', texto), uso
    kit = KIT_TS.read_text(encoding="utf-8")
    assert "docs/brand/fonte/icones.svg" in kit and FOLHA.is_file()


def test_icones_sem_arquivo_svg_nem_rede():
    for arquivo in (ICONE_TSX, KIT_TS):
        texto = arquivo.read_text(encoding="utf-8")
        assert not re.search(r"^import .*\.svg", texto, re.M), arquivo.name
        assert "http://" not in texto and "https://" not in texto, arquivo.name
        assert "#717171" not in texto, arquivo.name  # a cor da folha vira currentColor


def test_lucide_saiu_da_interface_web():
    pacote = json.loads((FRONT / "package.json").read_text(encoding="utf-8"))
    assert "lucide-react" not in pacote["dependencies"]
