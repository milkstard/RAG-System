import docx

from rag.loaders import load_path


def test_text_and_dir_skips_unsupported(tmp_path):
    (tmp_path / "a.md").write_text("# Hi\nbody")
    (tmp_path / "b.bin").write_bytes(b"\x00")
    docs = load_path(tmp_path)
    assert [d.metadata["source"] for d in docs] == ["a.md"]


def test_html_strips_scripts(tmp_path):
    (tmp_path / "p.html").write_text(
        "<html><head><title>T</title></head><body><script>x()</script><p>Hello</p></body></html>"
    )
    (d,) = load_path(tmp_path / "p.html")
    assert "Hello" in d.text and "x()" not in d.text
    assert d.metadata["title"] == "T"


def test_docx(tmp_path):
    f = tmp_path / "d.docx"
    doc = docx.Document()
    doc.add_paragraph("Paragraph one")
    doc.save(f)
    (d,) = load_path(f)
    assert "Paragraph one" in d.text


def test_normalize_text_maps_math_letters_and_ligatures():
    from rag.loaders import normalize_text

    assert normalize_text("\U0001d464 = \U0001d434 \u2212 \U0001d435") == "w = A \u2212 B"
    assert normalize_text("\ufb01nal") == "final"
