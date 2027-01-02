"""Proxy de Papra: etiquetas múltiples, `family` obligatorio y avisos WS."""
import re

import pytest

from app.routers import papra
from app.ws import manager


class FakeResponse:
    def __init__(self, status_code, data=None, content=b""):
        self.status_code = status_code
        self._data = data
        self.content = content
        self.headers = {"content-type": "application/pdf"}
        self.text = str(data)

    def json(self):
        return self._data


class FakePapra:
    def __init__(self):
        self.org = "org1"
        self.tags = [
            {
                "id": "tag-family",
                "name": "family",
                "normalizedName": "family",
                "color": "#4f6af5",
            }
        ]
        self.docs = {}
        self.next_tag = 1
        self.next_doc = 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def add_doc(self, doc_id, name, tag_ids):
        tags = [t for t in self.tags if t["id"] in tag_ids]
        self.docs[doc_id] = {
            "id": doc_id,
            "name": name,
            "originalName": name,
            "originalSize": 1234,
            "mimeType": "application/pdf",
            "createdAt": "2027-01-01T10:00:00",
            "tags": tags,
        }
        return self.docs[doc_id]

    async def get(self, url, params=None):
        if url == f"/api/organizations/{self.org}/tags":
            return FakeResponse(200, {"tags": self.tags})
        if url == f"/api/organizations/{self.org}/documents":
            batch = list(reversed(list(self.docs.values())))
            return FakeResponse(200, {"documents": batch})
        m = re.fullmatch(rf"/api/organizations/{self.org}/documents/([^/]+)", url)
        if m:
            doc = self.docs.get(m.group(1))
            if not doc:
                return FakeResponse(404, {"error": "not found"})
            return FakeResponse(200, {"document": doc})
        return FakeResponse(404, {})

    async def post(self, url, json=None, files=None):
        if url == f"/api/organizations/{self.org}/tags":
            tid = f"tag-{self.next_tag}"
            self.next_tag += 1
            tag = {
                "id": tid,
                "name": json["name"],
                "normalizedName": json["name"].lower(),
                "color": json.get("color"),
            }
            self.tags.append(tag)
            return FakeResponse(201, {"tag": tag})
        if url == f"/api/organizations/{self.org}/documents":
            doc_id = f"doc-{self.next_doc}"
            self.next_doc += 1
            name = files["file"][0]
            self.add_doc(doc_id, name, ["tag-family"])
            return FakeResponse(201, {"document": self.docs[doc_id]})
        m = re.fullmatch(rf"/api/organizations/{self.org}/documents/([^/]+)/tags", url)
        if m:
            doc = self.docs[m.group(1)]
            tag = next(t for t in self.tags if t["id"] == json["tagId"])
            if tag in doc["tags"]:
                return FakeResponse(409, {})
            doc["tags"].append(tag)
            return FakeResponse(204)
        return FakeResponse(404, {})

    async def delete(self, url):
        m = re.fullmatch(
            rf"/api/organizations/{self.org}/documents/([^/]+)/tags/([^/]+)", url
        )
        if m:
            doc = self.docs[m.group(1)]
            doc["tags"] = [t for t in doc["tags"] if t["id"] != m.group(2)]
            return FakeResponse(204)
        m = re.fullmatch(rf"/api/organizations/{self.org}/documents/([^/]+)", url)
        if m:
            self.docs.pop(m.group(1), None)
            return FakeResponse(204)
        return FakeResponse(404, {})


@pytest.fixture()
def papra_fake(monkeypatch):
    fake = FakePapra()
    events = []

    async def fake_client():
        return fake

    async def fake_broadcast(type_, payload, **kwargs):
        events.append((type_, payload, kwargs))

    monkeypatch.setattr(papra, "PAPRA_URL", "http://papra.test")
    monkeypatch.setattr(papra, "PAPRA_API_KEY", "test-key")
    monkeypatch.setattr(papra, "PAPRA_ORG_ID", "org1")
    monkeypatch.setattr(papra, "_client", fake_client)
    monkeypatch.setattr(manager, "broadcast", fake_broadcast)
    papra._tag_cache.clear()
    yield fake, events
    papra._tag_cache.clear()


def test_upload_accepts_multiple_tags_and_keeps_family(client, admin, papra_fake):
    fake, events = papra_fake
    res = client.post(
        "/api/papra/documents",
        headers=admin,
        files={"file": ("receta.pdf", b"%PDF-1.4 receta", "application/pdf")},
        data={"tag": ["colegio", "salud"]},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["tags"] == ["family", "colegio", "salud"]
    assert body["mime_type"] == "application/pdf"
    stored = fake.docs[body["id"]]
    assert {t["name"] for t in stored["tags"]} == {"family", "colegio", "salud"}
    assert events[-1][0] == "document.created"
    assert events[-1][1]["id"] == body["id"]


def test_patch_tags_replaces_custom_and_never_removes_family(
    client, admin, papra_fake
):
    fake, events = papra_fake
    fake.tags.append(
        {"id": "tag-old", "name": "viejo", "normalizedName": "viejo", "color": "#94a3b8"}
    )
    fake.add_doc("doc-1", "Informe.pdf", ["tag-family", "tag-old"])

    res = client.patch(
        "/api/papra/documents/doc-1/tags",
        headers=admin,
        json={"tags": ["colegio", "colegio", "family", "  ", "salud"]},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["tags"] == ["family", "colegio", "salud"]
    stored = fake.docs["doc-1"]
    assert {t["name"] for t in stored["tags"]} == {"family", "colegio", "salud"}
    assert "tag-old" not in {t["id"] for t in stored["tags"]}
    assert events[-1][0] == "document.updated"
    assert events[-1][1]["tags"] == ["family", "colegio", "salud"]

    # Quitar todas las extra conserva `family`.
    res = client.patch(
        "/api/papra/documents/doc-1/tags", headers=admin, json={"tags": []}
    )
    assert res.status_code == 200
    assert res.json()["tags"] == ["family"]
    assert {t["name"] for t in fake.docs["doc-1"]["tags"]} == {"family"}


def test_patch_tags_hides_documents_without_family_or_too_long(
    client, admin, papra_fake
):
    fake, _ = papra_fake
    fake.add_doc("doc-other", "Privado.pdf", [])
    res = client.patch(
        "/api/papra/documents/doc-other/tags",
        headers=admin,
        json={"tags": ["colegio"]},
    )
    assert res.status_code == 404

    res = client.patch(
        "/api/papra/documents/doc-other/tags",
        headers=admin,
        json={"tags": ["x" * 49]},
    )
    assert res.status_code == 422


def test_list_tags_and_delete_broadcast(client, admin, papra_fake):
    fake, events = papra_fake
    fake.tags.append(
        {"id": "tag-2", "name": "colegio", "normalizedName": "colegio", "color": "#94a3b8"}
    )
    fake.tags.append(
        {"id": "tag-otro", "name": "privado", "normalizedName": "privado", "color": "#94a3b8"}
    )
    fake.add_doc("doc-visible", "Visible.pdf", ["tag-family", "tag-2"])
    # Un documento sin `family` no debe sugerir su etiqueta en la app.
    fake.add_doc("doc-fuera", "Fuera.pdf", ["tag-otro"])
    res = client.get("/api/papra/tags", headers=admin)
    assert res.status_code == 200
    assert [t["name"] for t in res.json()] == ["colegio", "family"]

    fake.add_doc("doc-9", "Borrar.pdf", ["tag-family"])
    res = client.delete("/api/papra/documents/doc-9", headers=admin)
    assert res.status_code == 200
    assert events[-1] == ("document.deleted", {"id": "doc-9"}, {})


def test_private_study_tags_and_delete_only_notify_owner(
    client, admin, member, papra_fake
):
    from sqlmodel import Session

    from app.database import engine
    from app.models import MedicalStudy

    fake, events = papra_fake
    with Session(engine) as session:
        session.add(
            MedicalStudy(
                member_id=member["id"],
                title="Análisis privado",
                private=True,
                created_by=member["id"],
                papra_id="doc-priv",
            )
        )
        session.commit()
    fake.add_doc("doc-priv", "Analisis.pdf", ["tag-family"])

    # La etiqueta del estudio privado no se sugiere a otro miembro.
    assert client.get("/api/papra/tags", headers=admin).json() == []
    res = client.patch(
        "/api/papra/documents/doc-priv/tags",
        headers=admin,
        json={"tags": ["salud"]},
    )
    assert res.status_code == 404

    res = client.patch(
        "/api/papra/documents/doc-priv/tags",
        headers=member["headers"],
        json={"tags": ["salud"]},
    )
    assert res.status_code == 200
    assert events[-1][0] == "document.updated"
    assert events[-1][2] == {"only_member_id": member["id"]}

    res = client.delete(
        "/api/papra/documents/doc-priv", headers=member["headers"]
    )
    assert res.status_code == 200
    assert events[-1][0] == "document.deleted"
    assert events[-1][2] == {"only_member_id": member["id"]}
