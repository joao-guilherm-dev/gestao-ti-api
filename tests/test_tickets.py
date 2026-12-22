from datetime import timedelta

import pytest

from app.models import Ticket, utcnow

NOVO = {"title": "Notebook não liga", "description": "Tela preta desde cedo", "priority": "alta"}


@pytest.fixture
def ticket(client, usuario):
    r = client.post("/tickets", json=NOVO, headers=usuario["headers"])
    assert r.status_code == 201, r.text
    return r.json()


def mover(client, headers, tid, status, **extra):
    return client.post(f"/tickets/{tid}/status", json={"status": status, **extra}, headers=headers)


def voltar_no_tempo(app, tid, **horas):
    """Atrasa os campos de data do chamado em N horas, simulando a passagem do tempo."""
    with app.state.session_factory() as db:
        t = db.get(Ticket, tid)
        for campo, h in horas.items():
            setattr(t, campo, getattr(t, campo) - timedelta(hours=h))
        db.commit()


def test_sla_dates_come_from_priority(ticket, app):
    with app.state.session_factory() as db:
        t = db.get(Ticket, ticket["id"])
        assert t.response_due - t.created_at == timedelta(hours=4)
        assert t.resolution_due - t.created_at == timedelta(hours=8)
    assert ticket["created_at"].endswith("Z")
    assert ticket["resolution_breached"] is False


def test_user_only_sees_own_tickets(client, ticket, tecnico, create_user):
    from tests.conftest import bearer, token_for

    create_user("curioso")
    outro = bearer(token_for(client, "curioso", "Senha1234"))
    assert client.get("/tickets", headers=outro).json()["total"] == 0
    for path in ("", "/comments"):
        assert client.get(f"/tickets/{ticket['id']}{path}", headers=outro).status_code == 404
    assert client.get("/tickets", headers=tecnico).json()["total"] == 1


def test_open_on_behalf_is_staff_only(client, usuario, tecnico):
    pedido = {**NOVO, "requester_id": 1}
    assert client.post("/tickets", json=pedido, headers=usuario["headers"]).status_code == 403
    pedido["requester_id"] = usuario["id"]
    r = client.post("/tickets", json=pedido, headers=tecnico)
    assert r.json()["requester_id"] == usuario["id"]


def test_full_flow_and_history(client, ticket, tecnico, usuario):
    tid = ticket["id"]
    r = mover(client, tecnico, tid, "em_andamento").json()
    assert r["assignee_id"] and r["first_response_at"]
    assert mover(client, usuario["headers"], tid, "resolvido").status_code == 403
    r = mover(client, tecnico, tid, "resolvido", comment="Fonte trocada").json()
    assert r["resolved_at"]
    assert mover(client, usuario["headers"], tid, "fechado").json()["status"] == "fechado"
    assert mover(client, tecnico, tid, "em_andamento").status_code == 409
    eventos = client.get(f"/tickets/{tid}/history", headers=tecnico).json()
    status = [e["new"] for e in eventos if e["field"] == "status"]
    assert status == ["aberto", "em_andamento", "resolvido", "fechado"]
    assert client.get(f"/tickets/{tid}/history", headers=usuario["headers"]).status_code == 403


def test_waiting_pauses_the_clock_and_requester_reply_resumes(
    client, app, ticket, tecnico, usuario
):
    tid = ticket["id"]
    antes = ticket["resolution_due"]
    assert mover(client, tecnico, tid, "aguardando").json()["sla_paused"] is True
    voltar_no_tempo(app, tid, clock_stopped_at=5)
    client.post(f"/tickets/{tid}/comments", json={"body": "Segue"}, headers=usuario["headers"])
    with app.state.session_factory() as db:
        t = db.get(Ticket, tid)
        assert t.status == "em_andamento" and t.clock_stopped_at is None
        assert 5 * 3600 <= t.paused_seconds < 5 * 3600 + 60
        assert t.resolution_due.isoformat() + "Z" > antes


def test_closing_late_does_not_erase_a_breach(client, app, ticket, tecnico):
    tid = ticket["id"]
    voltar_no_tempo(app, tid, created_at=30, response_due=30, resolution_due=30)
    assert client.get("/tickets?overdue=true", headers=tecnico).json()["total"] == 1
    r = mover(client, tecnico, tid, "resolvido").json()
    assert r["resolution_breached"] and r["response_breached"]
    voltar_no_tempo(app, tid, clock_stopped_at=1)
    due = r["resolution_due"]
    r = mover(client, tecnico, tid, "fechado").json()
    assert r["resolution_breached"] and r["resolution_due"] == due
    assert client.get("/tickets?overdue=true", headers=tecnico).json()["total"] == 0


def test_reopen_discounts_time_spent_resolved(client, app, ticket, tecnico, usuario):
    tid = ticket["id"]
    mover(client, tecnico, tid, "resolvido")
    voltar_no_tempo(app, tid, clock_stopped_at=48)
    r = mover(client, usuario["headers"], tid, "em_andamento").json()
    assert r["status"] == "em_andamento" and r["resolved_at"] is None
    assert r["resolution_breached"] is False


def test_priority_change_recalculates_sla(client, app, ticket, tecnico):
    r = client.patch(f"/tickets/{ticket['id']}", json={"priority": "critica"}, headers=tecnico)
    assert r.json()["resolution_due"] < ticket["resolution_due"]


def test_assignee_must_be_staff(client, ticket, tecnico, usuario):
    url = f"/tickets/{ticket['id']}"
    r = client.patch(url, json={"assignee_id": usuario["id"]}, headers=tecnico)
    assert r.status_code == 400
    r = client.patch(url, json={"assignee_id": 1}, headers=usuario["headers"])
    assert r.status_code == 403


def test_internal_comments_are_hidden_from_requester(client, ticket, tecnico, usuario):
    url = f"/tickets/{ticket['id']}/comments"
    nota = {"body": "Usuário derrubou café", "internal": True}
    assert client.post(url, json=nota, headers=tecnico).status_code == 201
    assert client.post(url, json=nota, headers=usuario["headers"]).status_code == 403
    assert client.get(url, headers=usuario["headers"]).json() == []
    assert len(client.get(url, headers=tecnico).json()) == 1
    # Nota interna não conta como primeira resposta.
    t = client.get(f"/tickets/{ticket['id']}", headers=tecnico).json()
    assert t["first_response_at"] is None


def test_search_treats_wildcards_literally(client, ticket, tecnico):
    assert client.get("/tickets", params={"q": "NOTEBOOK"}, headers=tecnico).json()["total"] == 1
    assert client.get("/tickets", params={"q": "%"}, headers=tecnico).json()["total"] == 0


def test_dashboard(client, app, ticket, tecnico, usuario):
    assert client.get("/dashboard", headers=usuario["headers"]).status_code == 403
    d = client.get("/dashboard", headers=tecnico).json()
    assert d["tickets_by_status"] == {"aberto": 1} and d["sla_compliance_30d"] is None
    assert d["open_by_technician"] == {"sem responsável": 1}
    voltar_no_tempo(app, ticket["id"], created_at=2)
    mover(client, tecnico, ticket["id"], "resolvido")
    d = client.get("/dashboard", headers=tecnico).json()
    assert d["resolved_30d"] == 1 and d["sla_compliance_30d"] == 100.0
    assert d["avg_resolution_hours_30d"] == 2.0


def test_user_with_tickets_cannot_be_deleted(client, admin, usuario, ticket):
    assert client.delete(f"/users/{usuario['id']}", headers=admin).status_code == 409


def test_requires_login(client):
    for path in ("/tickets", "/assets", "/dashboard", "/users"):
        assert client.get(path).status_code == 401
    assert utcnow().tzinfo is None
