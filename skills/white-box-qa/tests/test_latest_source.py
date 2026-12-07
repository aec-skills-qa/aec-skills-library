#!/usr/bin/env python3
"""Self-check do resolver de latest por registry (F3.8 outdated).

`python3 tests/test_latest_source.py`. Rede mockada — zero I/O real.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _latest_source as lat  # noqa: E402


class FakeResponse:
    def __init__(self, body):
        self._b = body if isinstance(body, bytes) else body.encode("utf-8")
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return self._b


class FakeOpener:
    """Devolve um corpo por substring de URL; registra a última URL pedida."""
    def __init__(self, by_substr):
        self.by_substr = by_substr
        self.last_url = None
    def __call__(self, request, timeout=None):
        url = request if isinstance(request, str) else request.full_url
        self.last_url = url
        for sub, body in self.by_substr.items():
            if sub in url:
                return FakeResponse(body)
        raise OSError("404")


def test_npm_latest():
    op = FakeOpener({"registry.npmjs.org": json.dumps({"dist-tags": {"latest": "5.1.0"}})})
    assert lat.latest_of("npm", "left-pad", opener=op) == "5.1.0"


def test_pypi_latest():
    op = FakeOpener({"pypi.org": json.dumps({"info": {"version": "4.2.1"}})})
    assert lat.latest_of("pip", "Django", opener=op) == "4.2.1"


def test_nuget_latest_takes_last_and_lowercases_name():
    op = FakeOpener({"api.nuget.org": json.dumps({"versions": ["12.0.1", "13.0.1"]})})
    assert lat.latest_of("nuget", "Newtonsoft.Json", opener=op) == "13.0.1"
    assert "newtonsoft.json" in op.last_url  # id minúsculo no flat-container


def test_nuget_latest_skips_prerelease():
    op = FakeOpener({"api.nuget.org": json.dumps(
        {"versions": ["12.0.1", "13.0.1", "14.0.0-preview"]})})
    assert lat.latest_of("nuget", "Newtonsoft.Json", opener=op) == "13.0.1"


def test_go_latest_strips_v():
    op = FakeOpener({"proxy.golang.org": json.dumps({"Version": "v1.9.0"})})
    assert lat.latest_of("go", "github.com/a/b", opener=op) == "1.9.0"


def test_network_error_degrades_to_none():
    def boom(request, timeout=None):
        raise OSError("no net")
    assert lat.latest_of("npm", "x", opener=boom) is None


def test_unknown_ecosystem_is_none():
    assert lat.latest_of("cargo", "serde") is None


def test_bad_json_degrades_to_none():
    op = FakeOpener({"registry.npmjs.org": "not-json"})
    assert lat.latest_of("npm", "x", opener=op) is None


def test_wrong_shape_degrades_to_none():
    # top-level array em vez de dict
    op = FakeOpener({"registry.npmjs.org": "[1,2,3]"})
    assert lat.latest_of("npm", "x", opener=op) is None
    # dict válido, mas "dist-tags" é string em vez de dict
    op2 = FakeOpener({"registry.npmjs.org": json.dumps({"dist-tags": "oops"})})
    assert lat.latest_of("npm", "x", opener=op2) is None


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
