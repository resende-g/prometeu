import json
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FRONT = RAIZ / "web" / "frontend"
ICONE_TSX = FRONT / "src" / "components" / "Icone.tsx"

# Mapa de uso -> ícone lucide, conforme docs/design/grafo-mcp.md (seção Identidade visual).
MAPA_ICONES = {
    "upload": "FilePlus",
    "conhecimento": "Layers",
    "conectar-ia": "Link",
    "configuracoes": "Settings",
    "termos": "LockKeyhole",
    "buscar": "Search",
    "filtrar": "Filter",
    "mostrar": "Eye",
    "ocultar": "EyeOff",
    "expandir": "Expand",
    "erro": "TriangleAlert",
    "carregando": "LoaderCircle",
    "confirmar": "Check",
}


def test_notice_registra_kit_como_base():
    notice = RAIZ / "NOTICE"
    assert notice.is_file(), "NOTICE deve existir na raiz do repositório"
    texto = notice.read_text(encoding="utf-8")
    assert "Minimal Landing Page Design" in texto
    assert "Figma" in texto
    assert "sem ativos copiados" in texto
    assert "lucide" in texto
    assert "ISC" in texto


def test_icone_mapeia_usos_para_lucide():
    assert ICONE_TSX.is_file(), "Icone.tsx deve existir em web/frontend/src/components"
    texto = ICONE_TSX.read_text(encoding="utf-8")
    assert 'from "lucide-react"' in texto
    for uso, nome_lucide in MAPA_ICONES.items():
        padrao = rf'["\']?{re.escape(uso)}["\']?\s*:\s*{nome_lucide}\b'
        assert re.search(padrao, texto), f"uso {uso!r} deve mapear para {nome_lucide}"


def test_icones_sem_arquivo_svg_nem_rede():
    texto = ICONE_TSX.read_text(encoding="utf-8")
    assert ".svg" not in texto
    assert "http://" not in texto
    assert "https://" not in texto


def test_lucide_react_pinado_com_licenca_isc():
    pacote = json.loads((FRONT / "package.json").read_text(encoding="utf-8"))
    versao = pacote["dependencies"]["lucide-react"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", versao), "versão de lucide-react deve ser exata"
    lock = json.loads((FRONT / "package-lock.json").read_text(encoding="utf-8"))
    entrada = lock["packages"]["node_modules/lucide-react"]
    assert entrada["version"] == versao
    assert entrada["license"] == "ISC"
