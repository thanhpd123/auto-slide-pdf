import json
import time

import pytest
from fastapi.testclient import TestClient

from autoslide.ai.fake import FakeLLM
from autoslide.web.app import create_app
from autoslide.web.jobs import JobStore


def _store(tmp_path, **kw):
    made = []

    def factory(ai, api_key):
        made.append((ai, api_key))
        return FakeLLM([])  # mọi slide dùng luật dự phòng

    kw.setdefault("free_available", True)
    store = JobStore(tmp_path / "jobs", factory, **kw)
    return store, made


def _post(client, old_deck_path, template_path, *, ai="free", key=None, options=None, src_name="cu.pptx"):
    headers = {"X-Api-Key": key} if key else {}
    return client.post("/api/jobs", headers=headers, data={
        "ai": ai, "options": json.dumps(options or {"add_images": False}),
    }, files={
        "source": (src_name, old_deck_path.read_bytes()),
        "template": ("mau.pptx", template_path.read_bytes()),
    })


def _wait(client, job_id, timeout=240):
    end = time.time() + timeout
    while time.time() < end:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("xong", "loi"):
            return j
        time.sleep(0.3)
    raise AssertionError("job không xong")


def test_job_runs_and_files_download(tmp_path, old_deck_path, template_path):
    store, made = _store(tmp_path)
    client = TestClient(create_app(store))
    r = _post(client, old_deck_path, template_path)
    assert r.status_code == 200
    j = _wait(client, r.json()["id"])
    assert j["status"] == "xong", j
    assert j["steps"] and j["steps"][-1] == "Xong."
    res = j["result"]
    assert res["text_ok"] is True
    assert res["previews"], "cần ảnh xem trước"
    assert "BÁO CÁO" in res["report"]
    f = client.get(res["pptx"])
    assert f.status_code == 200 and f.content[:2] == b"PK"
    assert client.get(res["previews"][0]).headers["content-type"] == "image/png"
    assert made == [("free", None)]
    assert res["name"] == "cu"


def test_files_outside_job_dir_are_refused(tmp_path, old_deck_path, template_path):
    store, _ = _store(tmp_path)
    client = TestClient(create_app(store))
    job_id = _post(client, old_deck_path, template_path).json()["id"]
    _wait(client, job_id)
    (tmp_path / "jobs" / "secret.txt").write_text("x")
    for bad in ("../secret.txt", "..%2Fsecret.txt", "%2e%2e/secret.txt"):
        assert client.get(f"/api/jobs/{job_id}/files/{bad}").status_code == 404
    assert client.get("/api/jobs/khong-co/files/a.png").status_code == 404


def test_free_limit_per_ip(tmp_path, old_deck_path, template_path):
    store, _ = _store(tmp_path, free_per_day=1)
    client = TestClient(create_app(store))
    assert _post(client, old_deck_path, template_path).status_code == 200
    r = _post(client, old_deck_path, template_path)
    assert r.status_code == 429
    assert "miễn phí" in r.json()["detail"]
    # dùng key riêng thì không bị giới hạn
    assert _post(client, old_deck_path, template_path, ai="claude", key="sk-test").status_code == 200


def test_own_key_required_and_never_written(tmp_path, old_deck_path, template_path):
    store, made = _store(tmp_path)
    client = TestClient(create_app(store))
    assert _post(client, old_deck_path, template_path, ai="claude").status_code == 400
    r = _post(client, old_deck_path, template_path, ai="claude", key="sk-ant-SECRET-123")
    j = _wait(client, r.json()["id"])
    assert ("claude", "sk-ant-SECRET-123") in made
    assert "SECRET" not in json.dumps(j)
    for p in (tmp_path / "jobs").rglob("*"):
        if p.is_file() and p.suffix in (".txt", ".json", ".html", ".log"):
            assert "SECRET" not in p.read_text(encoding="utf-8", errors="ignore"), p


def test_bad_inputs_get_vietnamese_errors(tmp_path, old_deck_path, template_path):
    store, _ = _store(tmp_path)
    client = TestClient(create_app(store))
    r = _post(client, old_deck_path, template_path, src_name="cu.pdf")
    assert r.status_code == 400 and ".pptx" in r.json()["detail"]
    r = client.post("/api/jobs", data={"ai": "free", "options": "{}"}, files={
        "source": ("cu.pptx", b"not a zip"), "template": ("mau.pptx", template_path.read_bytes())})
    j = _wait(client, r.json()["id"])
    assert j["status"] == "loi" and "Không đọc được" in j["error"]


def test_free_unavailable_without_server_key(tmp_path, old_deck_path, template_path):
    store, _ = _store(tmp_path, free_available=False)
    client = TestClient(create_app(store))
    assert client.get("/api/config").json()["free_available"] is False
    assert _post(client, old_deck_path, template_path).status_code == 503


def test_old_jobs_are_deleted(tmp_path, old_deck_path, template_path):
    now = [1000.0]
    store, _ = _store(tmp_path, ttl_hours=1, clock=lambda: now[0])
    client = TestClient(create_app(store))
    job_id = _post(client, old_deck_path, template_path).json()["id"]
    _wait(client, job_id)
    assert (tmp_path / "jobs" / job_id).exists()
    now[0] += 3601
    store.cleanup()
    assert not (tmp_path / "jobs" / job_id).exists()
    assert client.get(f"/api/jobs/{job_id}").status_code == 404
