# pCommon.SafeRedirectHandler: urllib copies explicit request headers into redirects. Authorization/Cookie
# must not cross an origin boundary (a Jellyfin cover redirected to another host would otherwise leak its token).
# pCommon itself needs enigma2, so only the handler class is taken out of the source.
import ast
import os
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request

import pytest

SOURCE = os.path.join(os.path.dirname(__file__), "..", "IPTVPlayer", "libs", "pCommon.py")


@pytest.fixture()
def handler_cls():
    with open(SOURCE, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    nodes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SafeRedirectHandler"]
    assert len(nodes) == 1
    namespace = {"HTTPRedirectHandler": HTTPRedirectHandler, "urlparse": urlparse}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), SOURCE, "exec"), namespace)
    return namespace["SafeRedirectHandler"]


def _request():
    return Request("https://media.example/Items/1/Images/Primary", headers={
        "Authorization": "secret", "X-Emby-Authorization": "secret", "Cookie": "session=secret"})


def test_redirect_to_another_origin_strips_credentials(handler_cls):
    newreq = handler_cls().redirect_request(_request(), None, 302, "Found", {}, "https://cdn.example/Items/1/Images/Primary")
    assert "Authorization" not in newreq.headers
    assert "X-Emby-Authorization" not in newreq.headers
    assert "Cookie" not in newreq.unredirected_hdrs


def test_redirect_on_same_origin_keeps_credentials(handler_cls):
    newreq = handler_cls().redirect_request(_request(), None, 302, "Found", {}, "https://media.example/Items/2/Images/Primary")
    assert newreq.headers["Authorization"] == "secret"
    assert newreq.headers["Cookie"] == "session=secret"


def test_scheme_change_is_another_origin(handler_cls):
    newreq = handler_cls().redirect_request(_request(), None, 302, "Found", {}, "http://media.example/Items/1/Images/Primary")
    assert "Authorization" not in newreq.headers
