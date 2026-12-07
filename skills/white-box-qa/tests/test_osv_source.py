#!/usr/bin/env python3
"""Self-check do normalizador OSV (F3.8). `python3 tests/test_osv_source.py`."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _osv_source as osv  # noqa: E402


class FakeResponse:
    """Fake de urlopen: devolve um corpo JSON fixo, suporta context manager."""
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
    def read(self):
        return self._body


class FakeOpener:
    """Registra a request e responde com um payload pré-carregado."""
    def __init__(self, payload):
        self.payload = payload
        self.last_request = None
    def __call__(self, request, timeout=None):
        self.last_request = request
        return FakeResponse(self.payload)


_GHSA = {
    "id": "GHSA-xxxx", "summary": "RCE in foo",
    "severity": [{"type": "CVSS_V3",
                  "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}],
    "affected": [{"ranges": [{"events": [{"fixed": "1.2.3"}]}]}],
    "database_specific": {"severity": "CRITICAL", "cwe_ids": ["CWE-94"]},
    "references": [{"url": "https://example/advisory"}],
}


def test_normalize_extracts_fields():
    v = osv.normalize_vuln(_GHSA)
    assert v["id"] == "GHSA-xxxx"
    assert v["cvss_vector"].startswith("CVSS:3.1/")
    assert v["severity_text"] == "CRITICAL"
    assert v["cwe"] == "CWE-94"
    assert v["fixed"] == "1.2.3"
    assert v["references"] == ["https://example/advisory"]


def test_normalize_without_cvss_is_none_not_fake():
    v = osv.normalize_vuln({"id": "X", "database_specific": {"severity": "HIGH"}})
    assert v["cvss_vector"] is None
    assert v["cvss_score"] is None
    assert v["severity_text"] == "HIGH"


def test_query_api_posts_package_and_version():
    opener = FakeOpener({"vulns": [_GHSA]})
    out = osv.query_api("npm", "foo", "1.0.0", opener=opener)
    body = json.loads(opener.last_request.data.decode("utf-8"))
    assert body["package"]["ecosystem"] == "npm"
    assert body["package"]["name"] == "foo"
    assert body["version"] == "1.0.0"
    assert out and out[0]["id"] == "GHSA-xxxx"


def test_query_api_network_error_degrades_to_empty():
    def boom(request, timeout=None):
        raise OSError("no network")
    assert osv.query_api("npm", "foo", "1.0.0", opener=boom) == []


def test_query_snapshot_reads_per_package_dump(tmp_path=None):
    import tempfile
    root = Path(tempfile.mkdtemp())
    eco = root / "npm"
    eco.mkdir()
    (eco / "foo.json").write_text(json.dumps({"vulns": [_GHSA]}), encoding="utf-8")
    out = osv.query_snapshot("npm", "foo", "1.0.0", str(root))
    assert out and out[0]["severity_text"] == "CRITICAL"


def test_query_snapshot_missing_is_empty():
    assert osv.query_snapshot("npm", "absent", "1.0.0", "/no/such/dir") == []


def test_query_api_non_dict_body_degrades_to_empty():
    """Body is a list (not dict) — should degrade, not raise."""
    opener = FakeOpener([1, 2, 3])
    assert osv.query_api("npm", "foo", "1.0.0", opener=opener) == []


def test_query_api_vulns_with_non_dict_entry_skips():
    """Vulns array has non-dict entry — should skip it, not raise."""
    opener = FakeOpener({"vulns": ["not-a-dict", _GHSA]})
    out = osv.query_api("npm", "foo", "1.0.0", opener=opener)
    assert len(out) == 1
    assert out[0]["id"] == "GHSA-xxxx"


def test_query_snapshot_non_dict_json_degrades_to_empty():
    """Snapshot file contains a list (not dict) — should degrade, not raise."""
    import tempfile
    root = Path(tempfile.mkdtemp())
    eco = root / "npm"
    eco.mkdir()
    (eco / "foo.json").write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    assert osv.query_snapshot("npm", "foo", "1.0.0", str(root)) == []


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
