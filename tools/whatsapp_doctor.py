"""
Check the Meta side of the WhatsApp setup, one link at a time.

    python3 tools/whatsapp_doctor.py

Reads credentials from the environment (or .env). Prints what works, what
does not, and what the failure actually means - Meta's errors are terse and
several different problems produce the same message.

Nothing here changes anything. It only reads.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

V = "v27.0"
ROOT = Path(__file__).resolve().parent.parent


def load_env() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get(path: str, token: str):
    req = urllib.request.Request(
        f"https://graph.facebook.com/{V}/{path}",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        return json.load(urllib.request.urlopen(req, timeout=20)), None  # noqa: S310 - Meta's fixed https address
    except urllib.error.HTTPError as exc:
        try:
            return None, json.load(exc)
        except Exception:
            return None, {"error": {"message": f"HTTP {exc.code}"}}
    except OSError as exc:
        return None, {"error": {"message": str(exc)}}


def line(ok, label, detail=""):
    mark = "OK  " if ok else "FAIL"
    print(f"  [{mark}] {label}")
    if detail:
        for d in str(detail).split("\n"):
            print(f"         {d}")


def main() -> int:
    load_env()
    token = os.environ.get("WHATSAPP_TOKEN", "")
    phone_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
    waba_id = os.environ.get("WHATSAPP_WABA_ID", "")

    print("\nWhatsApp setup check\n" + "-" * 60)

    if not token:
        line(
            False,
            "Access token found",
            "WHATSAPP_TOKEN is not set in the environment or .env.\n"
            "Everything below depends on it, so nothing else can be checked.",
        )
        return 1
    line(True, f"Access token found ({len(token)} chars, ends ...{token[-6:]})")

    # 1. Is the token valid at all?
    me, err = get("me", token)
    if err:
        line(False, "Token is accepted by Meta", err.get("error", {}).get("message"))
        print("\n  The token itself is rejected. Generate a fresh one:")
        print("  Meta app -> WhatsApp -> API Setup -> Generate access token\n")
        return 1
    line(True, "Token is accepted by Meta", f"identity: {me.get('name', me.get('id'))}")

    # 2. Can it see the phone number it is supposed to send from?
    if phone_id:
        num, err = get(f"{phone_id}?fields=display_phone_number,verified_name,quality_rating", token)
        if err:
            line(False, f"Phone number {phone_id} readable", err.get("error", {}).get("message"))
        else:
            line(True, "Phone number readable", f"{num.get('display_phone_number')}  ({num.get('verified_name', '')})")
    else:
        line(False, "Phone number id set", "WHATSAPP_PHONE_NUMBER_ID is not set")

    # 3. Which WhatsApp Business Accounts can this token reach?
    #    Real inbound messages route via the WABA, so the app must be
    #    subscribed to it. This is separate from the app-level webhook and
    #    is the usual reason dashboard tests arrive but real messages do not.
    found_wabas = []
    biz, err = get("me/businesses?fields=id,name", token)
    if err:
        line(
            False,
            "Business portfolios readable",
            err.get("error", {}).get("message") + "\n(token probably lacks business_management scope)",
        )
    else:
        for b in biz.get("data", []):
            owned, _e2 = get(f"{b['id']}/owned_whatsapp_business_accounts?fields=id,name", token)
            if owned:
                for w in owned.get("data", []):
                    found_wabas.append(w)
        line(
            True,
            "Business portfolios readable",
            f"{len(biz.get('data', []))} portfolio(s), {len(found_wabas)} WhatsApp Business Account(s)",
        )
        for w in found_wabas:
            print(f"         WABA {w['id']}  {w.get('name', '')}")

    # 4. Subscription check on whichever WABA we know about
    targets = [waba_id] if waba_id else [w["id"] for w in found_wabas]
    if not targets:
        line(
            False,
            "WABA identified",
            "Could not determine a WhatsApp Business Account id.\nSet WHATSAPP_WABA_ID in .env to check it directly.",
        )
        return 1

    # The app the token was made in: another app subscribed to the same account does not reach us.
    ours, _err = get("app", token)
    app_id = (ours or {}).get("id", "")

    for wid in targets:
        subs, err = get(f"{wid}/subscribed_apps", token)
        if err:
            msg = err.get("error", {}).get("message", "")
            line(False, f"App subscribed to WABA {wid}", msg)
            if "valid app ID" in msg or "does not exist" in msg:
                print("         The token cannot manage this WABA. That usually means")
                print("         it lacks whatsapp_business_management scope, or it was")
                print("         issued for a different business than this WABA.")
        else:
            apps = [a.get("whatsapp_business_api_data", {}) for a in subs.get("data", [])]
            names = ", ".join(a.get("name", a.get("id", "?")) for a in apps)
            if any(a.get("id") == app_id for a in apps) or (apps and not app_id):
                line(True, f"App subscribed to WABA {wid}", names)
            else:
                line(
                    False,
                    f"App subscribed to WABA {wid}",
                    f"This token's app is not subscribed (subscribed: {names or 'none'}).\n"
                    "Real inbound messages have nowhere to go,\n"
                    "which is why dashboard test webhooks arrive but real ones do not.\n"
                    f"Fix:  curl -X POST 'https://graph.facebook.com/{V}/{wid}/subscribed_apps' \\\n"
                    f'        -H "Authorization: Bearer $WHATSAPP_TOKEN"',
                )

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
