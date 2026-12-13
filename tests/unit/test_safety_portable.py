import hashlib
import os
import sys
import time
from types import SimpleNamespace
from typing import Any

import pytest

from prometeu.application import pipeline as pipeline_module
from prometeu.application import safety
from prometeu.application.pipeline import ConversionPipeline
from prometeu.document.contracts import (
    ConversionLimits,
    ConversionRequest,
    DocumentKind,
    InputError,
    InspectionResult,
)
from prometeu.document.model import (
    BoundingBox,
    PhysicalDocument,
    PhysicalLine,
    PhysicalPage,
    PhysicalSpan,
    TextStyle,
)


def test_input_and_snapshot_are_byte_exact_even_with_crlf_and_ctrl_z(tmp_path):
    raw = b"%PDF-1.4\r\n\x1a\r\nresto\r\n"
    source = tmp_path / "in.pdf"
    source.write_bytes(raw)
    with safety.open_input(source, ConversionLimits()) as fd:
        digest = safety.snapshot(fd, tmp_path / "snap.pdf", ConversionLimits())
    assert (tmp_path / "snap.pdf").read_bytes() == raw
    assert digest == hashlib.sha256(raw).hexdigest()


def test_windows_branch_publishes_with_link_and_no_dir_fd(tmp_path, monkeypatch):
    source, temporary, output = (tmp_path / n for n in ("in.pdf", "tmp.epub", "out.epub"))
    source.write_bytes(b"%PDF-1.4")
    temporary.write_bytes(b"novo")
    monkeypatch.setattr(sys, "platform", "win32")
    calls: list[dict[str, Any]] = []
    real_link = os.link

    def spy(src, dst, **kwargs):
        calls.append(kwargs)
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", spy)
    with (
        safety.open_input(source, ConversionLimits()) as fd,
        safety.output_directory(output, source) as (target, directory),
    ):
        safety.publish(temporary, target.name, directory, fd, False, directory=target.parent)
    assert output.read_bytes() == b"novo"
    assert calls == [{}]  # nenhum dir_fd nem follow_symlinks


def test_windows_branch_replaces_with_force_without_dir_fd(tmp_path, monkeypatch):
    source, temporary, output = (tmp_path / n for n in ("in.pdf", "tmp.epub", "out.epub"))
    source.write_bytes(b"%PDF-1.4")
    temporary.write_bytes(b"novo")
    output.write_bytes(b"anterior")
    monkeypatch.setattr(sys, "platform", "win32")
    calls: list[dict[str, Any]] = []
    real_replace = os.replace

    def spy(src, dst, **kwargs):
        calls.append(kwargs)
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    with (
        safety.open_input(source, ConversionLimits()) as fd,
        safety.output_directory(output, source) as (target, directory),
    ):
        expected = safety.check_destination(
            target.name, directory, fd, True, directory=target.parent
        )
        safety.publish(
            temporary, target.name, directory, fd, True, expected, directory=target.parent
        )
    assert output.read_bytes() == b"novo"
    assert calls == [{}]


def test_windows_branch_still_refuses_to_overwrite(tmp_path, monkeypatch):
    source, output = tmp_path / "in.pdf", tmp_path / "out.epub"
    source.write_bytes(b"%PDF-1.4")
    output.write_bytes(b"anterior")
    monkeypatch.setattr(sys, "platform", "win32")
    with (
        safety.open_input(source, ConversionLimits()) as fd,
        safety.output_directory(output, source) as (target, directory),
        pytest.raises(InputError) as caught,
    ):
        safety.check_destination(target.name, directory, fd, False, directory=target.parent)
    assert caught.value.code == "OUTPUT_EXISTS"
    assert output.read_bytes() == b"anterior"


def test_deadline_is_checked_between_steps_without_sigalrm(tmp_path, monkeypatch):
    now = {"t": 0.0}
    monkeypatch.setattr(time, "monotonic", lambda: now["t"])
    style = TextStyle("Helvetica", 12.0)
    box = BoundingBox(72, 72, 200, 84)
    line = PhysicalLine("p1-l1", 1, box, (PhysicalSpan("p1-l1-s1", "Olá", box, style),))
    physical = PhysicalDocument("pdf-x", (PhysicalPage(1, 595, 842, (line,)),))

    class SlowExtractor:
        def inspect(self, path, limits):
            return InspectionResult(DocumentKind.TEXTUAL, 1, (1,), (), ())

        def extract(self, path, inspection, limits):
            now["t"] += 1000.0  # a extração "demorou" além do prazo
            return physical

    pdf = tmp_path / "in.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    result = ConversionPipeline(extractor=SlowExtractor()).run(
        ConversionRequest(pdf, tmp_path / "out.epub", limits=ConversionLimits(timeout_seconds=100))
    )
    assert result.exit_code == 4
    assert [d.code for d in result.diagnostics if d.severity.value == "ERROR"] == ["TIME_LIMIT"]
    assert not (tmp_path / "out.epub").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="renomear diretório aberto")
def test_directory_unchanged_detects_a_swapped_directory(tmp_path):
    folder = tmp_path / "saida"
    folder.mkdir()
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert safety.directory_unchanged(folder, fd)
        folder.rename(tmp_path / "antiga")
        folder.mkdir()
        assert not safety.directory_unchanged(folder, fd)
    finally:
        os.close(fd)


def test_windows_directory_swap_is_detected(tmp_path, monkeypatch):
    # Sem handle aberto, o Windows renomeia o diretório; o POSIX também.
    monkeypatch.setattr(sys, "platform", "win32")
    folder = tmp_path / "saida"
    folder.mkdir()
    source = tmp_path / "in.pdf"
    source.write_bytes(b"%PDF-1.4")
    with safety.output_directory(folder / "out.epub", source) as (target, directory):
        assert safety.directory_unchanged(target.parent, directory)
        folder.rename(tmp_path / "antiga")
        folder.mkdir()
        assert not safety.directory_unchanged(target.parent, directory)


def test_windows_directory_without_inode_falls_back_to_creation_time(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    pinned = SimpleNamespace(st_dev=7, st_ino=0, st_ctime_ns=100)
    same = SimpleNamespace(st_dev=7, st_ino=0, st_ctime_ns=100)
    swapped = SimpleNamespace(st_dev=7, st_ino=0, st_ctime_ns=200)
    assert safety._same_directory(same, pinned)  # type: ignore[arg-type]
    assert not safety._same_directory(swapped, pinned)  # type: ignore[arg-type]
    other_volume = SimpleNamespace(st_dev=8, st_ino=0, st_ctime_ns=100)
    assert not safety._same_directory(other_volume, pinned)  # type: ignore[arg-type]


def test_same_file_without_inode_compares_size_and_mtime():
    base = SimpleNamespace(st_dev=1, st_ino=0, st_size=10, st_mtime_ns=5)
    equal = SimpleNamespace(st_dev=1, st_ino=0, st_size=10, st_mtime_ns=5)
    resized = SimpleNamespace(st_dev=1, st_ino=0, st_size=11, st_mtime_ns=5)
    touched = SimpleNamespace(st_dev=1, st_ino=0, st_size=10, st_mtime_ns=6)
    assert safety._same_file(equal, base)  # type: ignore[arg-type]
    assert not safety._same_file(resized, base)  # type: ignore[arg-type]
    assert not safety._same_file(touched, base)  # type: ignore[arg-type]


def test_windows_sentinel_descriptors_stay_far_from_minus_one(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    source = tmp_path / "in.pdf"
    source.write_bytes(b"%PDF-1.4")
    with safety.output_directory(tmp_path / "out.epub", source) as (_, directory):
        assert directory <= -1_000_000


@pytest.mark.parametrize("windows", [False, True], ids=["nativo", "ramo-windows"])
@pytest.mark.parametrize(
    "stage", ["reconstruct", "normalize", "export", "validate", "fsync", "publish"]
)
def test_deadline_is_checked_after_every_late_stage(tmp_path, monkeypatch, stage, windows):
    if windows:
        monkeypatch.setattr(sys, "platform", "win32")
    now = {"t": 0.0}
    monkeypatch.setattr(time, "monotonic", lambda: now["t"])
    style = TextStyle("Helvetica", 12.0)
    box = BoundingBox(72, 72, 200, 84)
    line = PhysicalLine("p1-l1", 1, box, (PhysicalSpan("p1-l1-s1", "Olá", box, style),))
    physical = PhysicalDocument("pdf-x", (PhysicalPage(1, 595, 842, (line,)),))

    class Extractor:
        def inspect(self, path, limits):
            return InspectionResult(DocumentKind.TEXTUAL, 1, (1,), (), ())

        def extract(self, path, inspection, limits):
            return physical

    def late(real):
        def wrapper(*args, **kwargs):
            result = real(*args, **kwargs)
            now["t"] += 1000.0  # a etapa "demorou" além do prazo
            return result

        return wrapper

    pipe = ConversionPipeline(extractor=Extractor())
    reached: list[str] = []
    real_export, real_validate = pipe.exporter.export, pipe.validator.validate

    def export(*args, **kwargs):
        reached.append("export")
        return (late(real_export) if stage == "export" else real_export)(*args, **kwargs)

    monkeypatch.setattr(pipe.exporter, "export", export)
    if stage == "validate":
        monkeypatch.setattr(pipe.validator, "validate", late(real_validate))
    if stage == "reconstruct":
        monkeypatch.setattr(pipeline_module, "reconstruct", late(pipeline_module.reconstruct))
    if stage == "normalize":
        monkeypatch.setattr(pipeline_module, "normalize", late(pipeline_module.normalize))
    if stage == "fsync":
        monkeypatch.setattr(os, "fsync", late(os.fsync))
    if stage == "publish":  # após a última checagem anterior à publicação
        monkeypatch.setattr(
            pipeline_module, "directory_unchanged", late(pipeline_module.directory_unchanged)
        )
    pdf = tmp_path / "in.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    result = pipe.run(
        ConversionRequest(pdf, tmp_path / "out.epub", limits=ConversionLimits(timeout_seconds=100))
    )
    assert result.exit_code == 4
    assert [d.code for d in result.diagnostics if d.severity.value == "ERROR"] == ["TIME_LIMIT"]
    assert not (tmp_path / "out.epub").exists()
    if stage in ("reconstruct", "normalize"):
        assert reached == []  # o prazo é checado antes de exportar
