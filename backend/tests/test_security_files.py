"""Seguridad: documentos ejecutables y fotos de citas servidas sin sesión."""
from app.main import DATA_DIR


def _upload(client, headers, name: str, content: bytes, mime: str):
    return client.post(
        "/api/documents",
        files={"file": (name, content, mime)},
        data={"folder": "General"},
        headers=headers,
    )


def test_documento_html_y_svg_rechazados(client, admin):
    for name, mime in (("informe.html", "text/html"), ("logo.svg", "image/svg+xml"), ("x.xhtml", "text/html")):
        r = _upload(client, admin, name, b"<script>alert(1)</script>", mime)
        assert r.status_code == 422, name


def test_documento_pdf_se_descarga_con_cabeceras_seguras(client, admin):
    r = _upload(client, admin, "factura.pdf", b"%PDF-1.4 test", "application/pdf")
    assert r.status_code == 200, r.text
    g = client.get(r.json()["url"])
    assert g.status_code == 200
    assert g.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in g.headers["content-security-policy"]
    assert g.headers["content-disposition"].startswith("attachment")


def test_imagen_sigue_inline(client, admin):
    r = _upload(client, admin, "foto.png", b"\x89PNG\r\n\x1a\n", "image/png")
    assert r.status_code == 200, r.text
    g = client.get(r.json()["url"])
    assert g.status_code == 200
    assert "content-disposition" not in g.headers


def test_fotos_de_citas_no_se_sirven_sin_sesion(client):
    folder = DATA_DIR / "media" / "appointments"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "appt_prueba.jpg").write_bytes(b"\xff\xd8\xff")
    for path in (
        "/api/media/appointments/appt_prueba.jpg",
        "/api/media//appointments/appt_prueba.jpg",
        "/api/media/%2Fappointments/appt_prueba.jpg",
        "/api/media/x/../appointments/appt_prueba.jpg",
        "/api/media/APPOINTMENTS/appt_prueba.jpg",
    ):
        assert client.get(path).status_code == 404, path
    (folder / "appt_prueba.jpg").unlink()


def test_media_publica_sigue_accesible(client):
    folder = DATA_DIR / "media" / "recipes"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "r_prueba.jpg").write_bytes(b"\xff\xd8\xff")
    assert client.get("/api/media/recipes/r_prueba.jpg").status_code == 200
    (folder / "r_prueba.jpg").unlink()
