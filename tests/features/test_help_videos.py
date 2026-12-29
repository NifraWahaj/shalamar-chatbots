"""Help's videos play only for signed-in staff who may open Help, and only files named as a lesson is.

uv run pytest tests/features/test_help_videos.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from shalamar import accounts, web

PASSWORD = "a-long-test-password"


@pytest.fixture
def portal(phone, tmp_path, monkeypatch):
    videos = tmp_path / "help-videos"
    videos.mkdir()
    (videos / "register-family.mp4").write_bytes(b"video")
    (videos / "register-family.vtt").write_text("WEBVTT\n")
    (videos / "notes.txt").write_text("not a video")
    monkeypatch.setattr(web, "HELP_VIDEOS", videos)
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    accounts.create(phone.store, boss, "dr.help", "Dr Help", ["doctor"], PASSWORD, job_title="medical_officer",
                    works_in=["sample"])  # fmt: skip

    def client(signed_in: bool) -> TestClient:
        c = TestClient(app, follow_redirects=False)
        if signed_in:
            assert c.post("/api/v2/auth/login", json={"username": "dr.help", "password": PASSWORD}).status_code == 200
        return c

    return client


def test_staff_play_a_lesson_video_and_its_captions(check, portal):
    staff = portal(True)
    video = staff.get("/help-videos/register-family.mp4")
    check("the video", (video.status_code, video.headers["content-type"], video.content), (200, "video/mp4", b"video"))
    check("its captions", staff.get("/help-videos/register-family.vtt").headers["content-type"].split(";")[0],
          "text/vtt")  # fmt: skip
    check("Help asks whether it is there", staff.head("/help-videos/register-family.mp4").status_code, 200)


def test_nothing_else_is_served(check, portal):
    staff = portal(True)
    check("a video not added yet", staff.head("/help-videos/codes.mp4").status_code, 404)
    check("another kind of file", staff.get("/help-videos/notes.txt").status_code, 404)
    check("a name that climbs out", staff.get("/help-videos/..%2F..%2Fconfig%2Faccess.yaml").status_code, 404)
    check("signed out", portal(False).get("/help-videos/register-family.mp4").status_code, 404)
