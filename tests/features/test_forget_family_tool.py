"""The server's command to remove a family (tools/forget_family.py): the same removal as the staff
pages', so a chatbot that keeps its own records is told too.

    uv run pytest tests/features/test_forget_family_tool.py
"""

import sys
from pathlib import Path

import pytest

from shalamar import plug
from shalamar.store import PlatformStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import forget_family

PHONE = "923001112233"


@pytest.fixture
def tool(tmp_path, monkeypatch):
    """The command on a database of its own with one registered number, and what it is given to load."""
    store = PlatformStore(tmp_path / "triage.db")
    store.enrol(PHONE, "", "hash", "2030-01-01T00:00:00+00:00", "test", programmes={"sample"})
    monkeypatch.setattr(forget_family, "PlatformStore", lambda: store)

    def run(*args, loaded=(), left_out=()):
        monkeypatch.setattr(forget_family.plug, "load", lambda *a, **k: (list(loaded), list(left_out)))
        return forget_family.main(list(args))

    return store, run


class Bot:
    def __init__(self, fails=False):
        self.told, self.fails = [], fails

    def forget(self, phones):
        if self.fails:
            raise RuntimeError("its files are locked")
        self.told.append(phones)


def loaded(bot):
    from standin import SAMPLE

    return [plug.Loaded("sample", SAMPLE, bot)]


def test_shown_first_then_removed_everywhere(check, tool):
    store, run = tool
    bot = Bot()
    check("without --yes", (run("2233", loaded=loaded(bot)), bot.told, store.enrolment(PHONE) is None), (0, [], False))
    check("with --yes", run("2233", "--yes", loaded=loaded(bot)), 0)
    check("the chatbot is told, and the number is gone", (bot.told, store.enrolment(PHONE)), ([[PHONE]], None))


def test_a_chatbot_that_could_not_remove_its_records_is_named(check, tool, capsys):
    _store, run = tool
    check("not a success", run("2233", "--yes", loaded=loaded(Bot(fails=True))), 1)
    check("named", "NOT removed by:" in capsys.readouterr().out, True)


def test_nothing_is_removed_while_a_chatbot_cannot_be_loaded(check, tool):
    store, run = tool
    check("refused", run("2233", "--yes", left_out=[plug.LeftOut("no.such", "not there")]), 1)
    check("still registered", store.enrolment(PHONE) is not None, True)
