"""CLI: argumentos e apresentação, sem heurísticas ou XML."""

import argparse
import sys
import unicodedata
from pathlib import Path

from prometeu.application.ingest import IngestPipeline
from prometeu.application.pipeline import ConversionPipeline
from prometeu.cli import assuntos as assuntos_command
from prometeu.cli import index as index_command
from prometeu.cli import integrar as integrar_command
from prometeu.cli import organizar as organizar_command
from prometeu.document.contracts import ConversionRequest, PrometeuError
from prometeu.document.ingest import IngestRequest, IngestResult, IngestStatus


def _escape(message: str) -> str:
    """Troca caracteres de controle e de formatação por `\\uXXXX` antes de imprimir."""
    return "".join(
        f"\\u{ord(char):04x}" if unicodedata.category(char) in {"Cc", "Cf"} else char
        for char in message
    )


def _print_ingest(result: IngestResult) -> None:
    labels = {
        IngestStatus.INGESTED: "OK",
        IngestStatus.UNCHANGED: "SEM MUDANÇA",
        IngestStatus.FAILED: "FALHA",
    }
    for outcome in result.files:
        line = f"{labels[outcome.status]} {outcome.name}"
        if outcome.status is IngestStatus.FAILED:
            line += f": {outcome.code}"
        elif outcome.note is not None:
            line += f" -> {outcome.note.as_posix()}"
        print(_escape(line))
        for diagnostic in outcome.diagnostics:
            print(_escape(f"  {diagnostic.severity}: {diagnostic.code}: {diagnostic.message}"))
    failed = sum(f.status is IngestStatus.FAILED for f in result.files)
    total = len(result.files)
    print(f"{total} arquivo(s): {total - failed} sem falha, {failed} com falha.")
    if result.mechanisms:
        print(_escape("Supervisão: " + ", ".join(result.mechanisms)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prometeu",
        description="Conhecimento local: documentos em notas, notas em grafo, grafo para agentes.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    convert = subcommands.add_parser("convert", help="Converter um PDF textual, sem rede.")
    convert.add_argument("input", type=Path, help="Arquivo PDF de entrada")
    convert.add_argument("-o", "--output", type=Path, help="Destino; padrão: entrada com .epub")
    convert.add_argument("--title", help="Sobrescrever título")
    convert.add_argument("--author", help="Sobrescrever autor")
    convert.add_argument("--language", help="Idioma BCP 47; desconhecido: und")
    convert.add_argument("--identifier", help="Identificador da publicação")
    convert.add_argument("--force", action="store_true", help="Substituir saída; nunca a entrada")
    ingest = subcommands.add_parser(
        "ingest", help="Ingerir PDF, EPUB ou DOCX como notas Markdown num vault, sem rede."
    )
    ingest.add_argument("input", type=Path, nargs="+", help="Arquivo(s) ou pasta (não recursiva)")
    ingest.add_argument("--vault", type=Path, required=True, help="Pasta do vault (já existente)")
    ingest.add_argument(
        "--force",
        action="store_true",
        help="substitui a parte gerada de notas editadas à mão; "
        "a nota antiga vai antes para .prometeu/backup/",
    )
    ingest.add_argument(
        "--sem-assunto",
        action="store_true",
        help="não organiza por assunto: a nota nova fica em prometeu/documentos/",
    )
    index_command.registrar(subcommands)
    integrar_command.registrar(subcommands)
    organizar_command.registrar(subcommands)
    assuntos_command.registrar(subcommands)
    mcp_parser = subcommands.add_parser(
        "mcp", help="Expor o grafo local pelo Model Context Protocol."
    )
    mcp_commands = mcp_parser.add_subparsers(dest="mcp_command", required=True)
    serve = mcp_commands.add_parser("serve", help="Servir o vault por stdio, sem rede.")
    serve.add_argument("--vault", type=Path, required=True, help="Pasta do vault (já existente)")
    serve.add_argument(
        "--permitir-ingestao",
        action="store_true",
        help="habilita a ferramenta de ingestão (entregue na tarefa H7)",
    )
    graph_parser = subcommands.add_parser(
        "graph", help="Abrir o grafo do vault no navegador, só em 127.0.0.1."
    )
    graph_commands = graph_parser.add_subparsers(dest="graph_command", required=True)
    graph_serve = graph_commands.add_parser("serve", help="Servir o app web local, sem rede.")
    graph_serve.add_argument(
        "--vault", type=Path, required=True, help="Pasta do vault (já existente)"
    )
    graph_serve.add_argument(
        "--porta", type=int, default=0, help="Porta local; 0 escolhe uma livre"
    )
    graph_serve.add_argument(
        "--nao-abrir", action="store_true", help="não abre o navegador; só imprime o endereço"
    )
    args = parser.parse_args(argv)
    if args.command == "graph":
        try:
            from prometeu.web.server import servir as servir_web

            servir_web(args.vault, porta=args.porta, abrir_navegador=not args.nao_abrir)
        except PrometeuError as erro:
            print(_escape(f"erro: {erro.code}: {erro}"), file=sys.stderr)
            return erro.exit_code
        return 0
    if args.command == "mcp":
        try:
            from prometeu.mcp.server import servir

            servir(args.vault, permitir_ingestao=args.permitir_ingestao)
        except PrometeuError as erro:
            print(_escape(f"erro: {erro.code}: {erro}"), file=sys.stderr)
            return erro.exit_code
        return 0
    if args.command == "assuntos":
        return assuntos_command.executar(args, _escape)
    if args.command == "organizar":
        return organizar_command.executar(args, _escape)
    if args.command == "integrar":
        return integrar_command.executar(args, _escape)
    if args.command == "index":
        index_command.validar(parser, args)
        return index_command.executar(args, _escape)
    if args.command == "ingest":
        outcome = IngestPipeline().run(
            IngestRequest(
                tuple(args.input), args.vault, force=args.force, subjects=not args.sem_assunto
            )
        )
        _print_ingest(outcome)
        return outcome.exit_code
    result = ConversionPipeline().run(
        ConversionRequest(
            input_path=args.input,
            output_path=args.output,
            title=args.title,
            author=args.author,
            language=args.language,
            identifier=args.identifier,
            overwrite=args.force,
        )
    )
    for diagnostic in result.diagnostics:
        message = f"{diagnostic.severity}: {diagnostic.code}: {diagnostic.message}"
        print(_escape(message))
    for validation in result.validations:
        print(f"Validação {validation.name}: {validation.status.value}")
    if result.success:
        stats = result.statistics
        print(
            f"EPUB publicado: {stats.pages} páginas, {stats.paragraphs} parágrafos, "
            f"{stats.output_bytes} bytes."
        )
    return result.exit_code
