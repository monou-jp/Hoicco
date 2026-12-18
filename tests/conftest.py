# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_tmp = tempfile.mkdtemp(prefix="hoicco-test-")
os.environ["HOICCO_DATA_DIR"] = _tmp
os.environ["HOICCO_DEMO"] = "1"
os.environ["HOICCO_CONFIG"] = os.path.join(_tmp, "none.py")

import pytest  # noqa: E402
from webtest import TestApp  # noqa: E402

from hoicco.app import create_app  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return TestApp(create_app())


def login(app, login_id):
    app.reset()
    r = app.get("/login")
    form = [f for f in r.forms.values() if (f.action or "").endswith("/login")][0]
    form["login_id"] = login_id
    form["password"] = "demo1234"
    r = form.submit()
    assert r.status_int == 303, r.text[:500]
    return r.follow()
