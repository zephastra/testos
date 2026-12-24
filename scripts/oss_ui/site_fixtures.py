"""Disposable service deployment and seed creation only. No browser or verification logic."""

import secrets
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from testos_cli.local_fixture import Fixture, create


def deploy_blog(root):
    """Deploy the upstream tutorial on a new seed with a random test password."""
    from flaskr_trial import BASE, VERSION, unpack

    root.mkdir()
    unpack(root)
    sys.path.insert(0, str(root.parent / "env/Lib/site-packages"))
    sys.path.insert(0, str(root))
    from flaskr import create_app
    from werkzeug.security import generate_password_hash

    password = secrets.token_hex(24)
    seed = root / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript((root / "flaskr/schema.sql").read_text())
        db.executemany(
            "INSERT INTO user VALUES (?,?,?)",
            [(1, "Example", generate_password_hash(password)), (2, "Other", "")],
        )
        db.executemany("INSERT INTO post(id,author_id,title,body) VALUES(?,?,?,?)", BASE)
        db.commit()
    key = create(root, seed, create(root, seed, "")["digest"])["fixture"]
    copy = Fixture(root, key)
    app = create_app(
        dict(TESTING=True, DATABASE=str(copy.work), SECRET_KEY=secrets.token_bytes(32))
    )
    return (
        app,
        copy,
        dict(TESTOS_FIXTURE_USER="Example", TESTOS_FIXTURE_PASSWORD=password),
        VERSION,
    )


def deploy_directory(root):
    """Boot upstream modules on the existing isolated SQLite fixture with CSRF enabled."""
    global urlpatterns
    from django_student import COMMIT, DJANGO, prepare

    copy = Fixture(root, prepare(root))
    sys.path.append(str(root.parent.parent / "w69/env/Lib/site-packages"))
    sys.path.insert(0, str(root))
    import django
    from django.conf import settings
    from django.core.wsgi import get_wsgi_application
    from django.urls import include, path

    assert django.__version__ == DJANGO
    settings.configure(
        SECRET_KEY=secrets.token_hex(32),
        ALLOWED_HOSTS=["127.0.0.1"],
        INSTALLED_APPS=["app"],
        ROOT_URLCONF=__name__,
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": copy.work}},
        MIDDLEWARE=["django.middleware.csrf.CsrfViewMiddleware"],
        TEMPLATES=[dict(BACKEND="django.template.backends.django.DjangoTemplates", APP_DIRS=True)],
    )
    app = get_wsgi_application()
    urlpatterns = [path("student/", include("app.urls"))]
    assert Path(sys.modules["app"].__file__).resolve() == root / "app/__init__.py"
    return app, copy, {}, COMMIT
