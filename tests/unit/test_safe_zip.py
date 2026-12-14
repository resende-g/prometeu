import struct
import zipfile
import zlib
from pathlib import Path

import pytest

from prometeu.conversion.safe_zip import SafeZip, ZipLimits
from prometeu.document.contracts import ExtractionError


def _zip(entries: dict[str, bytes], tmp_path: Path, compression=zipfile.ZIP_DEFLATED) -> Path:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w", compression) as archive:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name)
            info.compress_type = compression
            archive.writestr(info, data)  # preserva o nome exato
    return path


def _forge_name(path: Path, original: bytes, forged: bytes) -> None:
    """Troca o nome nos cabeçalhos local e central (mesmo tamanho), sem passar pelo zipfile."""
    raw = path.read_bytes()
    assert len(original) == len(forged) and raw.count(original) == 2
    path.write_bytes(raw.replace(original, forged))


def _refused(path: Path, limits: ZipLimits | None = None) -> ExtractionError:
    with pytest.raises(ExtractionError) as caught:
        SafeZip(path, limits or ZipLimits()).__enter__()
    assert caught.value.code == "ZIP_LIMIT"
    return caught.value


def test_reads_a_normal_entry(tmp_path):
    path = _zip({"a/b.txt": b"ola"}, tmp_path)
    with SafeZip(path, ZipLimits()) as archive:
        assert archive.read("a/b.txt", max_bytes=10) == b"ola"
        assert archive.names() == ("a/b.txt",)


def test_names_are_sorted_and_directories_are_allowed(tmp_path):
    path = _zip({"b.txt": b"1", "d/": b"", "a.txt": b"2"}, tmp_path)
    with SafeZip(path, ZipLimits()) as archive:
        assert archive.names() == ("a.txt", "b.txt", "d/")


@pytest.mark.parametrize("name", ["../x", "a/../../x", "/abs", "C:/x", "c:x", "a/./..", ".."])
def test_unsafe_entry_names_are_refused(tmp_path, name):
    error = _refused(_zip({name: b"x"}, tmp_path))
    assert name not in str(error)


@pytest.mark.parametrize("forged", [b"a\\b", b"a\x00b"])
def test_backslash_and_nul_in_raw_names_are_refused(tmp_path, forged):
    path = _zip({"a_b": b"x"}, tmp_path)
    _forge_name(path, b"a_b", forged)
    _refused(path)


def test_duplicate_names_are_refused_case_insensitively(tmp_path):
    path = tmp_path / "d.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("A.txt", b"1")
        archive.writestr("a.txt", b"2")
    _refused(path)


def test_exact_duplicate_names_are_refused(tmp_path):
    path = tmp_path / "d.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.txt", b"1")
        with pytest.warns(UserWarning):
            archive.writestr("a.txt", b"2")
    _refused(path)


def test_entry_count_limit(tmp_path):
    path = _zip({f"{i}.txt": b"x" for i in range(5)}, tmp_path)
    _refused(path, ZipLimits(max_entries=4))


def test_compression_ratio_bomb_is_refused_by_declared_sizes(tmp_path):
    path = _zip({"b.bin": b"\0" * (5 * 1024 * 1024)}, tmp_path)
    _refused(path, ZipLimits(max_ratio=100))


def test_declared_entry_size_limit(tmp_path):
    path = _zip({"a": b"x" * 600}, tmp_path, zipfile.ZIP_STORED)
    _refused(path, ZipLimits(max_entry_bytes=500))


def test_forged_header_size_is_detected_while_streaming(tmp_path):
    path = _zip({"a.txt": b"x" * 1000}, tmp_path)
    raw = bytearray(path.read_bytes())
    # forja o tamanho descomprimido do cabeçalho central para 10 (mentira)
    marker = raw.rfind(b"PK\x01\x02")
    raw[marker + 24 : marker + 28] = (10).to_bytes(4, "little")
    path.write_bytes(raw)
    with SafeZip(path, ZipLimits()) as archive, pytest.raises(ExtractionError) as caught:
        archive.read("a.txt", max_bytes=100)
    assert caught.value.code == "ZIP_LIMIT"


def test_read_stops_at_the_real_byte_ceiling(tmp_path):
    path = _zip({"a.txt": b"x" * 1000}, tmp_path)
    with SafeZip(path, ZipLimits()) as archive:
        with pytest.raises(ExtractionError) as caught:
            archive.read("a.txt", max_bytes=999)
        assert caught.value.code == "ZIP_LIMIT"
        assert len(archive.read("a.txt", max_bytes=1000)) == 1000


def test_read_is_capped_by_the_per_entry_limit(tmp_path):
    path = _zip({"a.txt": b"x" * 100}, tmp_path)
    with SafeZip(path, ZipLimits(max_entry_bytes=1000)) as archive:
        assert len(archive.read("a.txt", max_bytes=10_000)) == 100


def test_cumulative_reads_are_capped_by_the_total_limit(tmp_path):
    path = _zip({"a": b"x" * 600}, tmp_path, zipfile.ZIP_STORED)
    with SafeZip(path, ZipLimits(max_total_bytes=1000)) as archive:
        archive.read("a", max_bytes=1000)
        with pytest.raises(ExtractionError) as caught:
            archive.read("a", max_bytes=1000)
        assert caught.value.code == "ZIP_LIMIT"


def test_total_uncompressed_limit(tmp_path):
    path = _zip({"a": b"x" * 600, "b": b"y" * 600}, tmp_path, zipfile.ZIP_STORED)
    _refused(path, ZipLimits(max_total_bytes=1000))


def test_encrypted_entries_are_refused(tmp_path):
    path = _zip({"a.txt": b"segredo"}, tmp_path)
    raw = bytearray(path.read_bytes())
    for marker in (b"PK\x03\x04", b"PK\x01\x02"):
        at = raw.rfind(marker)
        offset = 6 if marker == b"PK\x03\x04" else 8
        raw[at + offset] |= 0x1  # bit 0 dos flags: criptografado
    path.write_bytes(raw)
    _refused(path)


def test_symlink_entries_are_refused(tmp_path):
    path = tmp_path / "s.zip"
    with zipfile.ZipFile(path, "w") as archive:
        info = zipfile.ZipInfo("link")
        info.create_system = 3
        info.external_attr = (0o120777) << 16
        archive.writestr(info, b"/etc/passwd")
    _refused(path)


def test_missing_entry_is_a_zip_error(tmp_path):
    path = _zip({"a": b"x"}, tmp_path)
    with SafeZip(path, ZipLimits()) as archive, pytest.raises(ExtractionError) as caught:
        archive.read("nao-existe", max_bytes=10)
    assert caught.value.code == "ZIP_LIMIT"


@pytest.mark.parametrize("content", [b"isto nao e um zip", b"", b"PK\x05\x06" + b"\0" * 18])
def test_corrupt_or_empty_archives_are_refused_not_leaked(tmp_path, content):
    path = tmp_path / "x.zip"
    path.write_bytes(content)
    if content.startswith(b"PK"):
        # arquivo vazio válido: sem entradas, aceito
        with SafeZip(path, ZipLimits()) as archive:
            assert archive.names() == ()
    else:
        _refused(path)


def test_context_manager_closes_the_file(tmp_path):
    path = _zip({"a": b"x"}, tmp_path)
    with SafeZip(path, ZipLimits()) as archive:
        pass
    path.unlink()  # no Windows falha se o arquivo ficou aberto
    assert not path.exists()
    assert isinstance(archive, SafeZip)


def test_path_may_be_a_str(tmp_path):
    path = _zip({"a": b"x"}, tmp_path)
    with SafeZip(str(path), ZipLimits()) as archive:
        assert archive.read("a", max_bytes=5) == b"x"


def test_nfc_and_nfd_duplicates_are_refused(tmp_path):
    path = tmp_path / "n.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("café.txt", b"1")  # NFC
        archive.writestr("café.txt", b"2")  # NFD
    _refused(path)


def test_forged_unicode_path_extra_pointing_at_an_existing_name_is_refused(tmp_path):
    path = tmp_path / "u.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.txt", b"1")
        info = zipfile.ZipInfo("b.txt")
        payload = struct.pack("<BL", 1, zlib.crc32(b"b.txt")) + b"a.txt"
        info.extra = struct.pack("<HH", 0x7075, len(payload)) + payload
        archive.writestr(info, b"2")
    error = _refused(path)
    assert "a.txt" not in str(error) and "b.txt" not in str(error)


def _with_unicode_path(tmp_path: Path, name: str, alias: bytes, crc_of: bytes) -> Path:
    path = tmp_path / "v.zip"
    with zipfile.ZipFile(path, "w") as archive:
        info = zipfile.ZipInfo(name)
        payload = struct.pack("<BL", 1, zlib.crc32(crc_of)) + alias
        info.extra = struct.pack("<HH", 0x7075, len(payload)) + payload
        archive.writestr(info, b"x")
    return path


@pytest.mark.parametrize("crc_of", [b"b.txt", b"outro"], ids=["crc-ok", "crc-errado"])
def test_unicode_path_extra_with_another_name_is_refused_on_every_python(tmp_path, crc_of):
    # o zipfile do 3.11 ignora o extra 0x7075; 7-Zip e Info-ZIP o aplicam
    error = _refused(_with_unicode_path(tmp_path, "b.txt", b"c.txt", crc_of))
    assert "nome divergente" in str(error)


def test_truncated_unicode_path_extra_is_refused(tmp_path):
    path = tmp_path / "t.zip"
    with zipfile.ZipFile(path, "w") as archive:
        info = zipfile.ZipInfo("b.txt")
        info.extra = struct.pack("<HH", 0x7075, 3) + b"\x01\x00\x00"
        archive.writestr(info, b"x")
    _refused(path)


def test_unicode_path_extra_matching_the_name_is_accepted(tmp_path):
    path = _with_unicode_path(tmp_path, "b.txt", b"b.txt", b"b.txt")
    with SafeZip(path, ZipLimits()) as archive:
        assert archive.names() == ("b.txt",)


@pytest.mark.parametrize(
    "name",
    [
        "a//b",
        "a/./b",
        "./a",
        "a:b",
        "a/b:stream",
        "CON",
        "con.txt",
        "a/NUL.txt",
        "Prn",
        "aux.tar.gz",
        "COM1",
        "com9.x",
        "LPT1",
        "lpt9.txt",
        "a.",
        "a /b",
        "a/b ",
        "a/b.",
    ],
)
def test_dangerous_names_are_refused(tmp_path, name):
    error = _refused(_zip({name: b"x"}, tmp_path))
    assert name not in str(error)


@pytest.mark.parametrize("name", ["d/", "a/b/", "console.txt", "COM10", "conx/a.txt", "a.b/c"])
def test_ordinary_names_and_directories_still_pass(tmp_path, name):
    with SafeZip(_zip({name: b""}, tmp_path), ZipLimits()) as archive:
        assert archive.names() == (name,)


def test_cumulative_read_never_pulls_more_than_the_total_ceiling(tmp_path, monkeypatch):
    path = _zip({"a": b"x" * 600}, tmp_path, zipfile.ZIP_STORED)
    pulled = 0
    original = zipfile.ZipExtFile.read

    def counting(self, n=-1):
        nonlocal pulled
        data = original(self, n)
        pulled += len(data)
        return data

    monkeypatch.setattr(zipfile.ZipExtFile, "read", counting)
    with SafeZip(path, ZipLimits(max_total_bytes=1000)) as archive:
        archive.read("a", max_bytes=1000)
        with pytest.raises(ExtractionError) as caught:
            archive.read("a", max_bytes=1000)
    assert caught.value.code == "ZIP_LIMIT"
    assert pulled <= 1001  # 1000 do teto + 1 byte de detecção do excesso
