"""
Talk to the WhatsApp bot from your terminal, with no Meta account.

    python3 tools/fake_whatsapp.py
    python3 tools/fake_whatsapp.py --from 923009999999   # be a different number

WHY THIS WORKS WITHOUT META

A WhatsApp message reaching your bot is nothing more than an HTTP POST that
Meta sends to your server, in a documented shape. Nothing about receiving
one is secret or proprietary - so this script builds that exact POST itself
and hands it to the real adapter code.

What it exercises: everything you wrote. Parsing Meta's envelope, ignoring
delivery receipts, the duplicate check, the conversation, the rules, and the
formatting of the reply into WhatsApp messages.

What it does NOT exercise: Meta actually delivering to a phone. That is the
half that needs a token, and it is one HTTP call at the very end.

So this proves the logic is right. It does not prove the account is set up.
"""

import argparse
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

import os

# A development tool, so the enrolment gate is off here. The real
# adapter has it on unless REQUIRE_ENROLMENT=0 is set.
os.environ.setdefault("REQUIRE_ENROLMENT", "0")

from shalamar import whatsapp
from shalamar.store import PlatformStore


def envelope(sender: str, text: str) -> dict:
    """Exactly the shape Meta POSTs to a webhook for a text message."""
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "0",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "TEST"},
                            "contacts": [{"wa_id": sender, "profile": {"name": "Test"}}],
                            "messages": [
                                {
                                    "from": sender,
                                    "id": "wamid." + uuid.uuid4().hex,
                                    "timestamp": "0",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="sender", default="923001234567", help="the phone number you are pretending to be")
    args = ap.parse_args()

    # Show replies here instead of shipping them to Meta.
    def show(to: str, body: dict, store=None) -> bool:
        if body.get("type") == "text":
            for line in body["text"]["body"].split("\n"):
                print(f"   bot | {line}" if line.strip() else "   bot |")
        else:
            block = body.get("interactive", {})
            print(f"   bot | {block.get('body', {}).get('text', '')}")
            action = block.get("action", {})
            options = action.get("buttons") or [r for sec in action.get("sections", []) for r in sec.get("rows", [])]
            for opt in options:
                row = opt.get("reply", opt)
                print(f"   bot |   [{row['id']}] {row['title']}")
        return True

    whatsapp.send = show  # prints instead of sending; always "went"
    router = whatsapp.make_router(PlatformStore())  # the chatbots CHATBOTS lists

    print(f"Pretending to be {args.sender}. Type a message, or 'quit'.")
    print("Replies below are exactly what WhatsApp would show.\n")

    while True:
        try:
            text = input("  you > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if text.lower() in {"quit", "exit"}:
            return
        if not text:
            continue
        for message in whatsapp.messages_in(envelope(args.sender, text)):
            whatsapp.handle_message(router, message)
        print()


if __name__ == "__main__":
    main()
