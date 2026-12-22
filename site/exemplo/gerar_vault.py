"""Vault fictício das capturas e do céu do site.

Tudo aqui é inventado: pessoas, empresas, obras (ISBN de zeros) e julgados (números que não
existem, marcados como fictícios). Só as leis citadas são reais, para o grafo ter o que ligar.

Uso, na raiz do repositório e com o Prometeu instalado (ver ``site/README.md``)::

    python site/exemplo/gerar_vault.py <pasta nova>
"""

import subprocess
import sys
import textwrap
from html import escape
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from tests.support.docx import paragraph, write_docx  # noqa: E402
from tests.support.epub import EpubChapter, write_epub  # noqa: E402
from tests.support.pdf import TextLine, write_pdf  # noqa: E402

Secao = tuple[str, list[str]]
Documento = tuple[str, str, str, list[Secao]]  # arquivo, título, autoria, seções

DOCUMENTOS: list[Documento] = [
    (
        "garantias-na-locacao.pdf",
        "Garantias na locação residencial",
        "Helena Prado Vasques",
        [
            (
                "As garantias da lei",
                [
                    "O art. 37 da Lei 8.245/1991 enumera as garantias que o locador pode exigir: "
                    "caução, fiança, seguro de fiança locatícia e cessão fiduciária de quotas de "
                    "fundo de investimento. O contrato só pode prever uma delas.",
                    "A escolha da garantia muda o caminho do despejo. Sem garantia, o art. 59 da "
                    "Lei 8.245/1991 permite pedir a desocupação liminar por falta de pagamento.",
                ],
            ),
            (
                "Boa-fé na cobrança",
                [
                    "A cobrança do fiador segue a boa-fé do art. 422 do CC. No REsp "
                    "9.999.901/SP (julgado fictício), o STJ teria afastado a cobrança de encargos "
                    "que o fiador não conhecia.",
                ],
            ),
        ],
    ),
    (
        "vicio-do-produto.docx",
        "Vício do produto e prazo para reclamar",
        "Caio Brandão Lemos",
        [
            (
                "O prazo de trinta dias",
                [
                    "Pelo art. 18 do CDC, o fornecedor tem trinta dias para sanar o vício. Depois "
                    "disso, o consumidor escolhe entre a troca, a devolução do valor pago e o "
                    "abatimento do preço.",
                    "O prazo para reclamar está no art. 26 do CDC: trinta dias para produtos não "
                    "duráveis e noventa dias para os duráveis.",
                ],
            ),
            (
                "Fornecedor e boa-fé",
                [
                    "A informação clara é direito básico do art. 6º do CDC e conversa com a boa-fé "
                    "do art. 422 do CC.",
                    "No REsp 9.999.902/RJ (julgado fictício), o STJ teria contado o prazo a partir "
                    "da entrega do produto.",
                ],
            ),
        ],
    ),
    (
        "dados-de-pacientes.pdf",
        "Dados de pacientes em clínicas pequenas",
        "Iara Monteiro Sá",
        [
            (
                "Dados sensíveis",
                [
                    "O dado de saúde é sensível, e o art. 11 da LGPD restringe o seu uso. A "
                    "clínica precisa registrar a base legal de cada tratamento.",
                    "O art. 46 da LGPD pede medidas de segurança. A ANPD orienta agentes de "
                    "pequeno porte sobre o tema.",
                ],
            ),
            (
                "Relação com o consumidor",
                [
                    "O paciente também é consumidor. O art. 14 do CDC trata da falha na prestação "
                    "do serviço, e o art. 5º da CF/88 protege os dados pessoais.",
                ],
            ),
        ],
    ),
    (
        "trabalho-remoto.docx",
        "Trabalho remoto e reembolso de despesas",
        "Helena Prado Vasques",
        [
            (
                "O que o contrato precisa dizer",
                [
                    "O art. 75-B da CLT define o teletrabalho. O art. 75-D da CLT remete ao "
                    "contrato escrito a responsabilidade pelos equipamentos e pelo reembolso.",
                    "O STF teria decidido, no ARE 9.999.903 (julgado fictício), que o silêncio do "
                    "contrato não transfere o custo ao empregado. Falta conferir a posição do TST.",
                ],
            ),
            (
                "Monitoramento",
                [
                    "O controle por programa de computador trata dados pessoais e precisa "
                    "respeitar o art. 7º da LGPD e a boa-fé do art. 422 do CC.",
                ],
            ),
        ],
    ),
    (
        "dispensa-de-licitacao.docx",
        "Dispensa de licitação em compras pequenas",
        "Otávio Reis Campelo",
        [
            (
                "Quando cabe a dispensa",
                [
                    "O art. 75 da Lei 14.133/2021 lista os casos de dispensa. A pesquisa de preços "
                    "do art. 23 da Lei 14.133/2021 continua obrigatória.",
                    "O TCU cobra a justificativa do preço e da escolha do fornecedor.",
                ],
            ),
        ],
    ),
    (
        "contrato-de-servicos.pdf",
        "Contrato de prestação de serviços",
        "Caio Brandão Lemos",
        [
            (
                "Função social e boa-fé",
                [
                    "O art. 421 do CC trata da função social do contrato, e o art. 422 do "
                    "CC, da boa-fé na execução.",
                    "Se quem contrata é destinatário final, vale também o art. 14 do CDC.",
                ],
            ),
            (
                "Dados e sigilo",
                [
                    "A cláusula de sigilo deve dizer quem responde pelos dados, como pede o "
                    "art. 46 da LGPD.",
                ],
            ),
        ],
    ),
    (
        "ler-com-fichas.epub",
        "Ler com fichas",
        "Nadir Assunção Teles",
        [
            (
                "Uma ideia por ficha",
                [
                    "Cada ficha guarda uma ideia, a página de onde ela saiu e uma pergunta. Sem a "
                    "página, a ficha vira opinião.",
                    "Fichas antigas voltam a servir quando apontam umas para as outras.",
                ],
            ),
            (
                "Referências",
                [
                    "TELES, Nadir Assunção. Ler com fichas. Editora Fictícia. "
                    "ISBN 978-0-00-000000-2.",
                    "SOEIRO, Bento. O caderno e a memória. Editora Fictícia. "
                    "ISBN 978-0-00-000001-9.",
                ],
            ),
        ],
    ),
    (
        "bibliotecas-de-bairro.epub",
        "Bibliotecas de bairro",
        "Bento Soeiro Luz",
        [
            (
                "Quem guarda os livros",
                [
                    "A biblioteca do bairro fictício de Vila Aurora começou com duas estantes e um "
                    "caderno de empréstimos.",
                    "O acesso à cultura está no art. 215 da CF/88.",
                ],
            ),
            (
                "Referências",
                [
                    "TELES, Nadir Assunção. Ler com fichas. Editora Fictícia. "
                    "ISBN 978-0-00-000000-2.",
                ],
            ),
        ],
    ),
]

# Notas escritas pela pessoa, fora da pasta do Prometeu.
NOTAS: dict[str, str] = {
    "Estudos/Boa-fé nos contratos.md": """
        ---
        tags: [boa-fé, contratos]
        ---
        # Boa-fé nos contratos

        O art. 422 do CC aparece em quase tudo o que li este mês.

        - [[{garantias-na-locacao}]]: cobrança do fiador
        - [[{contrato-de-servicos}]]: execução do contrato
        - [[{trabalho-remoto}]]: monitoramento

        Falta comparar com o art. 6º do CDC.
        """,
    "Estudos/Perguntas para a aula.md": """
        ---
        tags: [consumidor, estudo]
        ---
        # Perguntas para a aula

        1. O prazo do art. 26 do CDC conta da entrega ou do defeito? Ver [[{vicio-do-produto}]].
        2. Clínica pequena responde como fornecedora? Ver [[{dados-de-pacientes}]].
        """,
    "Estudos/Método de fichamento.md": """
        ---
        tags: [estudo, leitura]
        ---
        # Método de fichamento

        Resumo de [[{ler-com-fichas}]]: uma ideia por nota, sempre com a página.
        Exemplo aplicado em [[Boa-fé nos contratos]].
        """,
    "Casos/Oficina Aurora.md": """
        ---
        tags: [caso, contratos, dados-pessoais]
        ---
        # Oficina Aurora (caso fictício)

        Cliente fictícia. Quer rever o contrato de serviços e o cadastro de clientes.

        - Base: [[{contrato-de-servicos}]] e [[{dados-de-pacientes}]]
        - Normas: art. 14 do CDC e art. 46 da LGPD
        """,
    "Casos/Apartamento da rua Doze.md": """
        ---
        tags: [caso, locação]
        ---
        # Apartamento da rua Doze (caso fictício)

        Contrato sem garantia. Conferir o art. 59 da Lei 8.245/1991 em [[{garantias-na-locacao}]].
        """,
}


def _pdf(destino: Path, titulo: str, autoria: str, secoes: list[Secao]) -> None:
    linhas = [TextLine(titulo, 72, 770, 20, bold=True)]
    y = 730.0
    for nome, paragrafos in secoes:
        linhas.append(TextLine(nome, 72, y, 15, bold=True))
        y -= 26
        for paragrafo in paragrafos:
            for linha in textwrap.wrap(paragrafo, 78):
                linhas.append(TextLine(linha, 72, y, 11))
                y -= 15
            y -= 14
        y -= 8
    write_pdf(destino, [linhas], {"Title": titulo, "Author": autoria})


def _docx(destino: Path, titulo: str, autoria: str, secoes: list[Secao]) -> None:
    corpo = [paragraph(titulo, style="Heading1"), paragraph(f"Por {autoria}")]
    for nome, paragrafos in secoes:
        corpo.append(paragraph(nome, style="Heading2"))
        corpo.extend(paragraph(p) for p in paragrafos)
    write_docx(destino, "".join(corpo))


def _epub(destino: Path, titulo: str, autoria: str, secoes: list[Secao]) -> None:
    capitulos = [
        EpubChapter(
            f"c{i}.xhtml",
            f"<h1>{escape(nome)}</h1>" + "".join(f"<p>{escape(p)}</p>" for p in paragrafos),
        )
        for i, (nome, paragrafos) in enumerate(secoes, 1)
    ]
    write_epub(destino, capitulos, title=titulo, author=autoria)


GRAVAR = {".pdf": _pdf, ".docx": _docx, ".epub": _epub}


def _prometeu(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "prometeu", *args], check=True)


def main(destino: Path) -> None:
    """Cria ``<destino>/documentos`` e ``<destino>/Acervo de exemplo`` já indexado."""
    documentos = destino / "documentos"
    vault = destino / "Acervo de exemplo"
    documentos.mkdir(parents=True)
    vault.mkdir()
    for arquivo, titulo, autoria, secoes in DOCUMENTOS:
        caminho = documentos / arquivo
        GRAVAR[caminho.suffix](caminho, titulo, autoria, secoes)
    _prometeu("ingest", str(documentos), "--vault", str(vault))

    # O nome da nota traz um pedaço do hash; a ligação usa o nome real do arquivo.
    nomes = {
        Path(arquivo).stem: _nota_de(vault, titulo).stem for arquivo, titulo, _, _ in DOCUMENTOS
    }
    for caminho_relativo, texto in NOTAS.items():
        nota = vault / caminho_relativo
        nota.parent.mkdir(exist_ok=True)
        corpo = textwrap.dedent(texto).lstrip()
        for chave, nome in nomes.items():
            corpo = corpo.replace("{" + chave + "}", nome)
        nota.write_text(corpo, encoding="utf-8", newline="\n")
    _prometeu("index", "--vault", str(vault))


def _nota_de(vault: Path, titulo: str) -> Path:
    for nota in sorted((vault / "prometeu" / "documentos").rglob("*.md")):
        if titulo in nota.read_text(encoding="utf-8")[:1200]:
            return nota
    raise SystemExit(f"Nota não encontrada: {titulo}")


if __name__ == "__main__":
    if len(sys.argv) != 2:  # noqa: PLR2004
        raise SystemExit("Uso: python site/exemplo/gerar_vault.py <pasta nova>")
    main(Path(sys.argv[1]).resolve())
