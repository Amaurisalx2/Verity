import io
import json
import zipfile

import httpx

from sei.config import load_config
from sei.ingest.fetch import fetch_resources
from sei.models.source import Identifier


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return buf.getvalue()


def _client(routes):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        r = routes.get(str(req.url))
        return r(req) if callable(r) else (r or httpx.Response(404))

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def ident(kind, value):
    return Identifier(type=kind, value=value, where="data-availability")


def test_a_cited_zenodo_record_is_downloaded_and_a_zip_is_unpacked(tmp_path):
    rec = {"files": [{"key": "results.csv", "size": 8, "links": {"self": "https://zenodo.org/api/records/123/files/results.csv/content"}},
                     {"key": "figure.png", "size": 3, "links": {"self": "https://zenodo.org/api/records/123/files/figure.png/content"}},
                     {"key": "code.zip", "size": 100, "links": {"self": "https://zenodo.org/api/records/123/files/code.zip/content"}}]}
    client, seen = _client({
        "https://zenodo.org/api/records/123": httpx.Response(200, json=rec),
        "https://zenodo.org/api/records/123/files/results.csv/content": httpx.Response(200, content=b"a,b\n1,2\n"),
        "https://zenodo.org/api/records/123/files/code.zip/content": httpx.Response(200, content=_zip({"run.py": "print(1)"})),
    })
    rep = fetch_resources([ident("zenodo", "123")], tmp_path / "f", load_config(), want_data=True, want_code=True, client=client)
    assert (tmp_path / "f" / "zenodo_123" / "results.csv").read_text() == "a,b\n1,2\n"
    assert (tmp_path / "f" / "zenodo_123" / "code.zip.d" / "run.py").is_file() and not (tmp_path / "f" / "zenodo_123" / "code.zip").exists()
    assert not any("figure.png" in u for u in seen)  # images are not data or code
    assert not rep.skipped and {f.path.split("/")[-1] for f in rep.files} == {"results.csv", "code.zip"}


def test_a_github_repository_is_fetched_only_when_code_is_missing(tmp_path):
    client, seen = _client({"https://api.github.com/repos/lab/analysis/zipball": httpx.Response(200, content=_zip({"lab-analysis-abc/main.R": "x <- 1"}))})
    off = fetch_resources([ident("github", "github.com/lab/analysis")], tmp_path / "a", load_config(), want_data=True, want_code=False, client=client)
    assert off.files == [] and seen == []
    on = fetch_resources([ident("github", "github.com/lab/analysis")], tmp_path / "b", load_config(), want_data=False, want_code=True, client=client)
    assert on.files and list((tmp_path / "b").rglob("main.R"))


def test_redirects_off_the_allowed_hosts_are_refused_and_reported(tmp_path):
    client, seen = _client({"https://api.github.com/repos/lab/x/zipball": httpx.Response(302, headers={"location": "https://evil.example/x.zip"})})
    rep = fetch_resources([ident("github", "github.com/lab/x")], tmp_path, load_config(), want_data=False, want_code=True, client=client)
    assert rep.files == [] and "not on the list" in rep.skipped[0][1] and not any("evil" in u for u in seen)


def test_oversized_records_and_unsupported_repositories_are_reported_not_hidden(tmp_path):
    cfg = load_config()
    cfg.fetch.max_total_bytes = 10
    rec = {"files": [{"key": "big.csv", "size": 999, "links": {"self": "https://zenodo.org/api/records/9/files/big.csv/content"}}]}
    client, _ = _client({"https://zenodo.org/api/records/9": httpx.Response(200, json=rec)})
    rep = fetch_resources([ident("zenodo", "9"), ident("geo", "GSE12345")], tmp_path, cfg, want_data=True, want_code=True, client=client)
    reasons = " | ".join(r for _, r in rep.skipped)
    assert rep.files == [] and "larger than" in reasons and "GSE12345" in " ".join(w for w, _ in rep.skipped)
    assert any("was not fetched" in n for n in rep.notes)


def test_a_network_failure_is_a_note_not_an_error(tmp_path):
    def boom(req):
        raise httpx.ConnectError("down", request=req)

    rep = fetch_resources([ident("figshare", "10.6084/m9.figshare.55555.v1")], tmp_path, load_config(), want_data=True, want_code=False,
                          client=httpx.Client(transport=httpx.MockTransport(boom)))
    assert rep.files == [] and "down" in rep.skipped[0][1]
