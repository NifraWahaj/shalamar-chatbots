"""A child's QR code opens WhatsApp.

    uv run pytest tests/features/test_qr_code.py

Each code staff are shown comes with the link for its QR code: wa.me, a chat with the chatbot,
the code already typed in. WhatsApp only: the web app is the backup and is not offered. With no
WHATSAPP_NUMBER set there is no QR code.
"""

from helpers import app_conversation

from shalamar import settings
from shalamar.settings import Settings
from shalamar_paediatrics import registration

STAFF = {"name": "Nurse Test", "username": "nurse"}
PHONE = "923000011001"


def use(monkeypatch, **values):
    monkeypatch.setattr(settings, "get", lambda: Settings(**values))


def test_no_qr_without_the_number(check, monkeypatch, tmp_path):
    use(monkeypatch)
    conv = app_conversation(tmp_path / "a.db")
    code = registration.register(conv.store, STAFF, PHONE, "", [{"name": "Amna", "dob": "2023-03-01"}])["codes"][0]
    check("no WhatsApp number: no QR code", code["qr_url"], "")


def test_the_qr_opens_whatsapp_with_the_code(check, monkeypatch, tmp_path):
    use(monkeypatch, whatsapp_number="+1 555 664 4543")
    conv = app_conversation(tmp_path / "b.db")
    code = registration.register(conv.store, STAFF, PHONE, "", [{"name": "Amna", "dob": "2023-03-01"}])["codes"][0]
    check("wa.me, the code typed in", code["qr_url"], f"https://wa.me/15556644543?text={code['code']}")
    amna = conv.store.children(conv.store.household_for("phone", PHONE))[0]
    again = registration.new_child_code(conv.store, STAFF, PHONE, amna.id)["codes"][0]
    check("a new code has its own", again["qr_url"], f"https://wa.me/15556644543?text={again['code']}")
