"""Welche Projektdateien der EXE-Bau neben die EXE legt."""

import hashlib
import importlib.util
import os
import re
import sys

import pytest

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _exe_bauen():
    spec = importlib.util.spec_from_file_location(
        "exe_bauen", os.path.join(WURZEL, "werkzeuge", "exe_bauen.py"))
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_docs_ohne_bilder_neben_die_exe(tmp_path):
    _exe_bauen().projekt_dateien(WURZEL, str(tmp_path))
    erwartet = sorted(n for n in os.listdir(os.path.join(WURZEL, "docs")) if n.endswith(".md"))
    assert erwartet, "docs/ enthaelt keine Markdown-Dateien"
    assert sorted(os.listdir(tmp_path / "docs")) == erwartet
    for name in ("LICENSE", "NOTICE", "README.md", "README.en.md", "CHANGELOG.md", "SECURITY.md",
                 "LICENSES"):
        assert (tmp_path / name).exists(), name


def test_readme_links_auf_docs_gibt_es_im_zip(tmp_path):
    # Jeder Verweis der READMEs auf docs/*.md muss im Programmordner aufloesbar sein
    _exe_bauen().projekt_dateien(WURZEL, str(tmp_path))
    for readme in ("README.md", "README.en.md"):
        text = (tmp_path / readme).read_text(encoding="utf-8")
        ziele = set(re.findall(r"\]\((docs/[^)#\s]+\.md)", text))
        assert ziele, readme
        for ziel in ziele:
            assert (tmp_path / ziel).is_file(), f"{readme} -> {ziel}"


def test_keine_toten_links_im_programmordner(tmp_path):
    bau = _exe_bauen()
    bau.projekt_dateien(WURZEL, str(tmp_path))
    assert bau.tote_links(str(tmp_path)) == []


def test_tote_links_findet_fehlende_ziele(tmp_path):
    bau = _exe_bauen()
    bau.projekt_dateien(WURZEL, str(tmp_path))
    (tmp_path / "docs" / "datenschutz.md").unlink()
    (tmp_path / "README.en.md").write_text(
        "[a](./docs/weg.en.md#teil) [b](<docs/auch weg.md>) ![c](docs/bilder/x.png)\n"
        "[d](https://example.org/weg.md) [e](#anker) [f](CONTRIBUTING.md)\n"
        "[ref]: docs/referenz.md\n"
        "```\n[g](im-code.md)\n```\n", encoding="utf-8")
    tot = bau.tote_links(str(tmp_path))
    assert "README.md -> docs/datenschutz.md" in tot
    assert "docs/datenschutz.en.md -> datenschutz.md" in tot
    assert "README.en.md -> ./docs/weg.en.md" in tot
    assert "README.en.md -> docs/referenz.md" in tot
    # Bild, Webadresse, reiner Anker, bewusste Ausnahme und Codeblock zaehlen nicht
    assert not any(t.endswith(("x.png", "example.org/weg.md", "CONTRIBUTING.md", "im-code.md"))
                   for t in tot)


def test_tote_links_prueft_security(tmp_path):
    bau = _exe_bauen()
    bau.projekt_dateien(WURZEL, str(tmp_path))
    (tmp_path / "SECURITY.md").write_text("[x](../../security/advisories/new)\n", encoding="utf-8")
    assert bau.tote_links(str(tmp_path)) == ["SECURITY.md -> ../../security/advisories/new"]


def test_tote_links_ausserhalb_des_ordners(tmp_path):
    # Liegt das Ziel neben dem Programmordner (etwa in dist/), fehlt es trotzdem im ZIP
    ordner = tmp_path / "Silberkorn"
    ordner.mkdir()
    (tmp_path / "daneben.md").write_text("da", encoding="utf-8")
    bau = _exe_bauen()
    bau.projekt_dateien(WURZEL, str(ordner))
    (ordner / "SECURITY.md").write_text("[x](../daneben.md)\n", encoding="utf-8")
    assert bau.tote_links(str(ordner)) == ["SECURITY.md -> ../daneben.md"]


def _lesen(*pfad: str) -> str:
    with open(os.path.join(WURZEL, *pfad), encoding="utf-8") as datei:
        return datei.read()


def test_pruefsumme_mit_unix_zeilenende(tmp_path):
    archiv = tmp_path / "paket.zip"
    archiv.write_bytes(b"inhalt")
    _exe_bauen().pruefsumme_schreiben(str(archiv))
    erwartet = hashlib.sha256(b"inhalt").hexdigest()
    assert (tmp_path / "paket.zip.sha256").read_bytes() == f"{erwartet}  paket.zip\n".encode()


def test_dll_ohne_lizenz_faellt_auf(tmp_path):
    intern = tmp_path / "_internal"
    for pfad in ("libssl-3.dll", "libcrypto-3.dll", "sqlite3.dll", "libffi-8.dll", "python314.dll",
                 "python3.dll", "ucrtbase.dll", "api-ms-win-crt-math-l1-1-0.dll",
                 "numpy.libs/msvcp140-a4c2.dll", "rawpy/VCOMP140.DLL", "rawpy/raw_r.dll",
                 "onnxruntime/capi/onnxruntime.dll", "PySide6/Qt6Core.dll",
                 "shiboken6/shiboken6.abi3.dll", "cupy/_core.pyd", "neu/fremd.dll", "libneu.dll"):
        (intern / pfad).parent.mkdir(parents=True, exist_ok=True)
        (intern / pfad).write_bytes(b"")
    assert _exe_bauen().dlls_ohne_lizenz(str(tmp_path)) == ["libneu.dll", "neu/fremd.dll"]


def test_openssl_1_1_faellt_auf(tmp_path):
    """OpenSSL 1.1 steht nicht unter Apache-2.0 - DRITTANBIETER.txt saehe dann falsch aus."""
    intern = tmp_path / "_internal"
    intern.mkdir()
    (intern / "libssl-1_1.dll").write_bytes(b"")
    (intern / "libcrypto-1_1-x64.dll").write_bytes(b"")
    assert len(_exe_bauen().dlls_ohne_lizenz(str(tmp_path))) == 2


def test_bau_pfad_nur_windows_und_python():
    """Git for Windows brachte sonst sein OpenSSL (libssl-3-x64.dll) ins Buendel."""
    behalten = [_ordner("Windows", "System32"), _ordner("Py314"), _ordner("Py314", "DLLs")]
    entfernen = [_ordner("Program Files", "Git", "ucrt64", "bin"), _ordner("Py3140"),
                 _ordner("Windows2", "bin"), _ordner("CUDA"), "", "   ", ".",
                 os.path.join(_ordner("Py314"), os.pardir, "Git", "bin")]
    pfad = os.pathsep.join([entfernen[0], *behalten, *entfernen[1:]])
    sauber = _exe_bauen().sauberer_pfad(pfad, [_ordner("Windows"), _ordner("Py314") + os.sep, ""])
    assert sauber.split(os.pathsep) == behalten


def _ordner(*teile):
    return os.path.join(os.sep, *teile)


def test_bau_pfad_mit_anfuehrungszeichen_und_ohne_erlaubte_ordner():
    exe_bauen = _exe_bauen()
    system32 = _ordner("Windows", "System32")
    assert exe_bauen.sauberer_pfad(f' "{system32}" ', [_ordner("Windows")]) == system32
    assert exe_bauen.sauberer_pfad(system32, []) == ""


def test_bau_pfad_ohne_gross_kleinschreibung(monkeypatch):
    """Unter Windows ist C:\\WINDOWS\\system32 derselbe Ordner wie C:\\Windows."""
    monkeypatch.setattr(os.path, "normcase", str.lower)
    eintrag = _ordner("WINDOWS", "system32")
    assert _exe_bauen().sauberer_pfad(eintrag, [_ordner("Windows")]) == eintrag


@pytest.mark.parametrize("systemroot", [
    _ordner("Win"),
    # Rueckfall C:\Windows - mit Laufwerksbuchstaben, darum nur unter Windows
    pytest.param("", marks=pytest.mark.skipif(os.name != "nt", reason="nur Windows"))])
def test_pfad_saeubern_behaelt_windows_und_python(monkeypatch, capsys, systemroot):
    exe_bauen = _exe_bauen()
    windows = systemroot or r"C:\Windows"
    behalten = [os.path.join(windows, "System32"), os.path.join(_ordner("venv"), "Scripts"),
                os.path.join(_ordner("Py314"), "DLLs")]
    git = _ordner("Git", "ucrt64", "bin")
    monkeypatch.setenv("SystemRoot", systemroot)
    monkeypatch.setenv("PATH", os.pathsep.join([git, *behalten]))
    monkeypatch.setattr(sys, "prefix", _ordner("venv"))
    monkeypatch.setattr(sys, "base_prefix", _ordner("Py314"))
    exe_bauen.pfad_saeubern()
    assert os.environ["PATH"].split(os.pathsep) == behalten
    assert git in capsys.readouterr().out


def test_pfad_saeubern_bricht_bei_leerem_pfad_ab(monkeypatch):
    monkeypatch.setenv("PATH", _ordner("Git", "bin"))
    with pytest.raises(SystemExit, match="leer"):
        _exe_bauen().pfad_saeubern()


def test_bau_saeubert_pfad_vor_pyinstaller(monkeypatch):
    exe_bauen = _exe_bauen()
    schritte = []
    monkeypatch.setattr(exe_bauen, "umgebung_pruefen", lambda: schritte.append("umgebung"))
    monkeypatch.setattr(exe_bauen, "pfad_saeubern", lambda: schritte.append("pfad"))

    def pyinstaller():
        schritte.append("pyinstaller")
        raise SystemExit("Stopp nach PyInstaller")

    monkeypatch.setattr(exe_bauen, "pyinstaller", pyinstaller)
    with pytest.raises(SystemExit, match="Stopp"):
        exe_bauen.main()
    assert schritte == ["umgebung", "pfad", "pyinstaller"]


def test_dll_pruefung_ohne_programmordner_bricht_ab(tmp_path):
    with pytest.raises(SystemExit, match="_internal"):
        _exe_bauen().dlls_ohne_lizenz(str(tmp_path))


def test_interpreter_bibliotheken_mit_lizenzpfad():
    zeilen = _exe_bauen().interpreter_bibliotheken().splitlines()
    assert [z.split()[0] for z in zeilen] == ["OpenSSL", "SQLite", "libffi"]
    # Auch "1.1.1t": aeltere Python-Fassungen fuer Windows bringen noch OpenSSL 1.1 mit
    assert re.search(r"OpenSSL\s+\d\S*\s+Apache-2\.0 \(lizenzen/OpenSSL/LICENSE\.txt\)$", zeilen[0])
    assert re.search(r"SQLite\s+\d\S*\s+Public Domain \(lizenzen/SQLite/LICENSE\.txt\)$", zeilen[1])
    assert zeilen[2].endswith("MIT (lizenzen/Python/LICENSE.txt)")


def test_lizenztexte_der_interpreter_bibliotheken_liegen_bereit():
    bau = _exe_bauen()
    assert set(bau.INTERPRETER_LIZENZEN) == {"OpenSSL", "SQLite"}
    for name in bau.INTERPRETER_LIZENZEN:
        assert f"lizenzen/{name}/LICENSE.txt" in bau.interpreter_bibliotheken()
    assert "Apache License" in _lesen("LICENSES", bau.INTERPRETER_LIZENZEN["OpenSSL"])
    assert "public domain" in _lesen("LICENSES", bau.INTERPRETER_LIZENZEN["SQLite"])


def test_notice_nennt_was_der_interpreter_mitbringt():
    text = " ".join(_lesen("NOTICE").split())
    for angabe in ("OpenSSL (Apache License 2.0,", "SQLite (public domain,", "libffi (MIT)",
                   "Microsoft Visual C++ and Windows runtime libraries"):
        assert angabe in text, angabe


def test_versionsfehler():
    fehler_von = _exe_bauen().versionsfehler
    gut = {"ProductName": "Silberkorn", "ProductVersion": "1.2.3", "FileVersion": "1.2.3",
           "LegalCopyright": "Copyright X, MIT License. Created with assistance of Claude AI"}
    assert fehler_von(gut, "1.2.3") == []
    assert len(fehler_von(gut, "1.2.4")) == 2
    assert len(fehler_von({}, "1.2.3")) == 4
    assert fehler_von({**gut, "ProductName": ""}, "1.2.3") == ["ProductName ist ''"]
    assert fehler_von({**gut, "LegalCopyright": "Copyright X"}, "1.2.3") == [
        "LegalCopyright ohne den Hinweis auf Claude AI"]


def test_exe_nennt_die_ki_mithilfe():
    assert re.search(r'"LegalCopyright", "Copyright 2026 Alexander Unverhau, MIT License\. "\n'
                     r'\s+"Created with assistance of Claude AI"\)',
                     _lesen("silberkorn.spec"))


def test_readmes_nennen_erststart_und_lizenzliste():
    for name, hinweis in (("README.md", "**Weitere Informationen → Trotzdem ausführen**"),
                          ("README.en.md", "**More info → Run anyway**")):
        text = _lesen(name)
        assert "SmartScreen" in text and hinweis in text and "SHA-256" in text, name
        assert "`DRITTANBIETER.txt`" in text, name
    assert "DRITTANBIETER.txt" in _lesen("NOTICE")


def test_fehlerlog_ist_offengelegt():
    for pfad in (("SECURITY.md",), ("docs", "datenschutz.md"), ("docs", "datenschutz.en.md")):
        assert "`silberkorn-fehler.log`" in _lesen(*pfad), pfad


def test_ci_prueft_die_umgebung_der_exe():
    text = _lesen(".github", "workflows", "ci.yml")
    assert re.search(r'^\s+python: \[.*"3\.14".*\]$', text, re.M)
    assert re.search(r"- if: runner\.os == 'Windows'\n\s+run: pip install PySide6$", text, re.M)
    assert re.search(r"^\s+QT_PFLICHT: \$\{\{ runner\.os == 'Windows' && '1' \|\| '' \}\}$",
                     text, re.M)


def test_qt_pflicht_macht_fehlendes_qt_zum_fehler(monkeypatch):
    import conftest
    monkeypatch.setitem(sys.modules, "PySide6.QtPdf", None)
    monkeypatch.delenv("QT_PFLICHT", raising=False)
    conftest.pytest_configure(None)
    monkeypatch.setenv("QT_PFLICHT", "1")
    if importlib.util.find_spec("PySide6") is None:
        monkeypatch.setitem(sys.modules, "PySide6.QtWidgets", None)
    with pytest.raises(ImportError):
        conftest.pytest_configure(None)


def test_dependabot_laesst_untergrenzen_und_cuda_festlegung():
    text = _lesen(".github", "dependabot.yml")
    pip, actions = text.split('- package-ecosystem: "github-actions"')
    assert '- package-ecosystem: "pip"' in pip
    assert re.search(r'^    versioning-strategy: "increase-if-necessary"$', pip, re.M)
    for paket, grenze in (("onnxruntime-gpu", ">=1.27"), ("cuda-toolkit", ">=12.9"),
                          ("nvidia-cudnn-cu12", ">=9.11"), ("tensorrt-cu12-libs", ">=10.15")):
        assert re.search(rf'- dependency-name: "{paket}"\n\s+versions: \["{grenze}"\]', pip), paket
    assert 'interval: "monthly"' in actions


def test_raqm_lizenz_wird_beigelegt_und_steht_in_der_notice():
    bau = _exe_bauen()
    ziele = {os.path.relpath(ziel, "pillow").replace(os.sep, "/"): quelle
             for quelle, ziel in bau.pillow_zusatz("pillow", "codecs")}
    assert set(ziele) == {"avif/LICENSE-aom", "avif/LICENSE-libyuv", "raqm/LICENSE.txt"}
    with open(ziele["raqm/LICENSE.txt"], encoding="utf-8") as datei:
        text = datei.read()
    assert "Khaled Hosny" in text and "Permission is hereby granted" in text
    assert "Pillow bundles Raqm" in _lesen("NOTICE")


def test_pillow_und_python_untergrenzen_passen_zusammen():
    projekt = _lesen("pyproject.toml")
    pillow = re.search(r'"Pillow>=(\d+)"', projekt).group(1)
    assert int(pillow) >= 13                              # davor Luecken beim Oeffnen von Bildern
    assert re.search(rf"^Pillow>={pillow}\b", _lesen("requirements.txt"), re.M)
    assert int(re.search(r"^Pillow==(\d+)", _lesen("requirements-build.txt"), re.M).group(1)) \
        >= int(pillow)
    python = re.search(r'^requires-python = ">=(3\.\d+)"', projekt, re.M).group(1)
    assert f'python: ["{python}",' in _lesen(".github", "workflows", "ci.yml")
    assert f"| {python} oder neuer |" in _lesen("README.md")
    assert f"| {python} or newer |" in _lesen("README.en.md")
