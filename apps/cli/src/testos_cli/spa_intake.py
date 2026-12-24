"""Observe a fixture using only its permissions, intended edit and independent baseline."""

import json
from typing import Any

from testos_contracts.spa import CookieLogin, SpaIntake, SpaSetup
from testos_gui.spa import discover

from .project_scan import fingerprint as sha
from .spa import Boundary
from .spa_flow import probe_login
from .spa_setup import fetch_json, login_cookie, match_record, project_sample
from .spa_storage import Row, snapshot


def confirmed_login(scope: SpaIntake, shape: Row) -> CookieLogin:
    login = CookieLogin.model_validate_json(json.dumps(shape))
    if login.path != scope.login_path or login.option != scope.option:
        raise ValueError("Unconfirmed session boundary")
    return login


def inspect_controls(
    browser: Any,
    lab: Any,
    scope: SpaIntake,
    identity: str,
    ev: Row,
) -> tuple[Row, Row]:
    boundary = Boundary(lab.origin, scope, ev)
    shape = probe_login(
        browser,
        lab.origin,
        scope.sign_in,
        scope.reads,
        scope.assets,
        scope.login_path,
        scope.option,
    )
    login = confirmed_login(scope, shape)

    def start(ctx: Any) -> None:
        login_cookie(ctx, lab.origin, login, identity, lab.password, scope.refresh)

    page = boundary.page(browser, start)
    try:
        obs = discover(page, scope)
    finally:
        page.context.close()
    if (
        ev["denied"]
        or ev["gaps"]
        or ev["writes"]
        or dict(method="GET", route=sha(scope.endpoint)) not in ev["requests"]
    ):
        raise ValueError("Unconfirmed discovery or missing application read")
    return obs, shape


def collect(
    browser: Any,
    lab: Any,
    scope: SpaIntake,
    identity: str,
    basic: bool,
    projection: dict[str, list[str]] | None,
    ev: Row,
    *,
    reference: bool = False,
) -> tuple[Row, Row, Row]:
    obs, shape = inspect_controls(browser, lab, scope, identity, ev)
    api = fetch_json(
        lab.origin, scope.endpoint, scope.reads, identity, lab.password, lab.token, basic
    )
    schema, rows = snapshot(lab.sql, scope, projection)
    binding, _, sample = match_record(scope, api, schema, rows)
    acquired = dict(login=shape, sample=sample)
    if reference:
        _, stable = project_sample(sample, binding, schema, rows)
        acquired["preserved"] = sha(stable)
    return obs, binding, acquired


def bind(scope: SpaIntake, facts: Row, obs: Row, proposal: Row, allowed_action: str) -> SpaSetup:
    """Confirm the model-selected control against the operator's click permission."""
    login = confirmed_login(scope, facts["login"])
    buttons = obs["offer"]["buttons"]
    submit = buttons.get(proposal["submit"])
    if (
        submit != allowed_action
        or list(buttons.values()).count(submit) != 1
        or set(obs["proof"]) != set(scope.before)
        or set(proposal["fields"]) != set(scope.changes)
        or any(obs["proof"][k] != v for k, v in proposal["fields"].items())
    ):
        raise ValueError("Review the proposed controls")
    return SpaSetup(
        **scope.model_dump(exclude={"before", "sign_in", "login_path", "option"}),
        login=login,
        submit=submit,
        sample=facts["sample"],
        unchanged=sorted(set(obs["proof"]) - set(scope.changes)),
    )
