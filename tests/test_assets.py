import pytest

NOTE = {"tag": "nb-001", "name": "Dell Latitude 5440", "type": "notebook"}


@pytest.fixture
def asset(client, tecnico):
    r = client.post("/assets", json=NOTE, headers=tecnico)
    assert r.status_code == 201, r.text
    return r.json()


def mover(client, headers, aid, **body):
    return client.post(f"/assets/{aid}/move", json=body, headers=headers)


def test_create_normalizes_tag_and_rejects_duplicates(client, asset, tecnico, usuario):
    assert asset["tag"] == "NB-001" and asset["status"] == "em_estoque"
    assert client.post("/assets", json=NOTE, headers=tecnico).status_code == 409
    assert client.post("/assets", json=NOTE, headers=usuario["headers"]).status_code == 403


def test_deliver_and_return(client, asset, tecnico, usuario):
    aid = asset["id"]
    assert mover(client, tecnico, aid, status="em_uso").status_code == 400
    assert mover(client, tecnico, aid, status="em_estoque", user_id=1).status_code == 400
    assert client.get("/assets", headers=usuario["headers"]).json()["total"] == 0
    r = mover(client, tecnico, aid, status="em_uso", user_id=usuario["id"])
    assert r.json()["assigned_to_id"] == usuario["id"]
    assert client.get("/assets", headers=usuario["headers"]).json()["total"] == 1
    assert mover(client, tecnico, aid, status="em_estoque").json()["assigned_to_id"] is None


def test_written_off_is_final(client, asset, tecnico):
    assert mover(client, tecnico, asset["id"], status="baixado").status_code == 200
    assert mover(client, tecnico, asset["id"], status="em_estoque").status_code == 409


def test_user_can_only_link_own_asset_to_ticket(client, asset, tecnico, usuario, admin):
    pedido = {"title": "Tela piscando", "description": "Pisca muito", "asset_id": asset["id"]}
    assert client.post("/tickets", json=pedido, headers=usuario["headers"]).status_code == 404
    mover(client, tecnico, asset["id"], status="em_uso", user_id=usuario["id"])
    assert client.post("/tickets", json=pedido, headers=usuario["headers"]).status_code == 201
    assert client.delete(f"/assets/{asset['id']}", headers=admin).status_code == 409


def test_update_filters_and_delete(client, asset, tecnico, admin):
    url = f"/assets/{asset['id']}"
    r = client.patch(url, json={"location": "Sala 3"}, headers=tecnico)
    assert r.json()["location"] == "Sala 3" and r.json()["name"] == NOTE["name"]
    assert client.get("/assets?q=latitude&type=notebook", headers=tecnico).json()["total"] == 1
    assert client.get("/assets?status=em_uso", headers=tecnico).json()["total"] == 0
    assert client.delete(url, headers=tecnico).status_code == 403
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get(url, headers=tecnico).status_code == 404
