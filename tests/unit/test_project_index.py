from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from testos_contracts.project_index import ProjectSummary
from testos_storage import project_index as index
from testos_storage.models import ProjectModel, ProjectSummaryModel


@pytest.fixture
def data(monkeypatch):
    monkeypatch.setenv("TESTOS_RLS_ENABLED", "false")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    ProjectModel.__table__.create(engine)
    ProjectSummaryModel.__table__.create(engine)
    monkeypatch.setattr(index, "SessionLocal", sessionmaker(engine))
    with index.SessionLocal.begin() as db:
        for tenant in ("red", "blue"):
            for identifier in ("a1", "a2"):
                db.add(
                    ProjectModel(tenant_id=tenant, id=identifier, workspace_id="home", name="Same")
                )
    yield ProjectSummary(
        project_id="a1",
        run_id=uuid4(),
        task_id=uuid4(),
        digest="1" * 64,
        state="blocked",
        steps=2,
        blocked=1,
        created_at=datetime.now(UTC),
    ).model_dump(mode="json")
    engine.dispose()


def test_separation_and_original(data):
    assert index.publish_summary("red", "actor", data)
    assert not index.publish_summary("red", "actor", data)
    assert not index.summaries("blue", "a1")
    assert not index.summaries("red", "a2")
    assert index.publish_summary("blue", "actor", data)
    with pytest.raises(ValueError):
        index.publish_summary("red", "actor", dict(data, project_id="a2"))
    with pytest.raises(KeyError):
        index.publish_summary("unknown", "actor", data)
    assert index.summaries("red", "a1") == [dict(data, source="client", created_by="actor")]


def test_archive_retains_results(data):
    index.publish_summary("red", "actor", data)
    index.update_project("red", "a1", "New", "SUSPENDED")
    with pytest.raises(ValueError):
        index.publish_summary("red", "other", data)
    assert index.summaries("red", "a1")
    assert index.publish_summary("blue", "other", data)
    index.update_project("red", "a1", "New", "ACTIVE")
    assert index.publish_summary("red", "other", data)


@pytest.mark.parametrize(
    "extra",
    [
        {"steps": 0},
        {"blocked": 3},
        {"state": "done"},
        {"state": "PASS"},
        {"url": "http://localhost/"},
        {"digest": "abc"},
        {"run_id": "example"},
    ],
)
def test_reject_non_summary_fields(data, extra):
    with pytest.raises(ValidationError):
        ProjectSummary.model_validate({**data, **extra})


def test_project_summary_migration_roundtrip():
    import runpy
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect

    root = Path(__file__).resolve().parents[2]
    migration = runpy.run_path(str(root / "migrations/versions/0010_project_summaries.py"))
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        ProjectModel.__table__.create(connection)
        before = inspect(connection).get_table_names()
        with Operations.context(MigrationContext.configure(connection)):
            migration["upgrade"]()
            assert inspect(connection).get_pk_constraint("project_summaries")[
                "constrained_columns"
            ] == ["tenant_id", "created_by", "run_id"]
            migration["downgrade"]()
            assert inspect(connection).get_table_names() == before
    engine.dispose()


def test_summary_routes_with_isolated_tenants(data, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from testos_api import admin
    from testos_contracts import AccessContext, PrincipalKind

    app = FastAPI()
    app.include_router(admin.router)
    events = []
    monkeypatch.setattr(admin, "append_audit_event", events.append)
    tenant, role = "red", "viewer"

    def actor():
        return AccessContext(
            tenant_id=tenant, principal_id="trial", principal_kind=PrincipalKind.HUMAN, roles={role}
        )

    app.dependency_overrides[admin.get_access_context] = actor
    route = "/project-summaries"
    query = route + "?project_id=a1"
    edit = {"name": "New", "status": "SUSPENDED"}
    with TestClient(app) as client:
        assert client.post(route, json=data).status_code == 403
        assert client.patch("/projects/a1", json=edit).status_code == 403
        role = "owner"
        assert client.post(route, json={**data, "body": "excluded"}).status_code == 422
        assert client.post(route, json=data).json() == {"created": True}
        assert client.post(route, json=data).json() == {"created": False}
        assert client.post(route, json={**data, "steps": 4}).status_code == 409
        assert client.patch("/projects/a1", json=edit).is_success
        assert client.post(route, json={**data, "run_id": str(uuid4())}).status_code == 409
        role = "viewer"
        assert client.get(query).json() == [dict(data, source="client", created_by="trial")]
        tenant = "blue"
        assert client.get(query).json() == []
        assert client.get(route + "?project_id=unknown").status_code == 404
    assert any(e.action == "project.summary.shared" for e in events)
    assert any(e.action == "project.updated" for e in events)
