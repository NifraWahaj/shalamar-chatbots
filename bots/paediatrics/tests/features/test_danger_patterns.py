"""Emergencies as families word them, for the Paediatrics chatbot (knowledge/danger_patterns.yaml, read by the
platform's src/shalamar/danger.py) together with the shared words: each wording that must be caught, and beside
it the ones that only look like it.

    uv run pytest tests/features/test_danger_patterns.py
"""

import pytest

from shalamar import danger, emergencies
from shalamar_paediatrics.conversation.steps.emergency import PATTERNS


def _found(words: str) -> bool:
    return emergencies.found(words) or danger.phrase(words, PATTERNS) is not None


DANGER = """
bachay ko saans nahi aa raha | sans nai aa rahi bachi ko | saans ruk gayi hai | bachay nu saah nai aa reha
بال نوں ساہ نئیں آ رہیا | بچے کو سانس نہیں آ رہی | saans lene me bohat mushkil ho rahi hai | بچے کو سانس لینے میں بہت مشکل ہے
bacha hosh me nahi hai | baby is not waking up | she fainted | کڑی بے ہوش ہو گئی اے
my son is having fits | he had a seizure just now | jhatke aa rahe hain | usko dora para hai | daure par rahe hain
mirgi ka dora | بچے کو دورے پڑ رہے ہیں | بچے کو جھٹکے آ رہے ہیں | منڈے نوں دورہ پے گیا اے | munday nu dora pai gaya
bachay ka rang neela ho raha hai | hont neelay ho gaye hain | neela pad gaya hai | ہونٹ نیلے پڑ گئے ہیں
bacha bilkul sust hai aankhen nahi khol raha | baby is floppy and not moving | بچہ آنکھیں نہیں کھول رہا
kuch gale me atak gaya hai | bukhar hai aur jhatke lag rahe hain
bukhar me jhatke | achanak se jhtka lgta hai | hosh nh rehta | گلے میں چابی پھنس گئی | bachay ko jagana mushkil hai | my baby turns blue when she cries | he suddenly turned blue | منہ سے جھاگ آ رہی ہے
she is having fits | not waking up | his lips turned blue
his eyes rolled back | body is stiff and jerking | بچہ جاگ نہیں رہا | aankhen ulat gayi | bacha jaag nahi raha | آنکھیں الٹ گئیں
"""

NOT_DANGER = """
کھانسی کا دورہ پڑ گیا | khansi ka daura para | gale me balgham phansa hua hai | coughing fit | doctor ke daure par gaye | uncle ko dil ka daura para tha
no fits | jhatke nahi lage | dora nahi para | usko jhatke nahi aa rahe | he has never had a seizure | not having fits
he had a fit last year | pichlay saal dora para tha | he is fit and fine | saans theek hai | hosh mein hai theek hai
saans nahi phool rahi | she is wearing a blue shirt | neela sweater | jhatke? | dora the explorer dekh raha hai
naak band hai | bukhar band ho gaya | khansi ruk gayi | is this an emergency? | doodh nahi pi raha | گلا خراب ہے
dast band ho gaye | سانس ٹھیک ہے | جھٹکے نہیں لگے | دورہ نہیں پڑا | gala kharab hai | wo jaag raha hai | uth gaya hai
ulti aa rahi hai | bachay ko ultiyan lag rahi hain | الٹی آ رہی ہے | he rolled over | stiff neck | aankh mein kuch hai
she is fitting into a new dress | he collapsed laughing | no response from the clinic | he has not fainted
"""


def _said(block: str) -> list[str]:
    return [part.strip() for part in block.replace("\n", " | ").split(" | ") if part.strip()]


@pytest.mark.parametrize("words", _said(DANGER))
def test_an_emergency_in_the_familys_words(words):
    assert _found(words)


@pytest.mark.parametrize("words", _said(NOT_DANGER))
def test_denied_past_and_ordinary_words_are_not(words):
    assert not _found(words)


def test_the_words_are_quoted_as_written():
    assert danger.phrase("He has a fever. My SON had a seizure!", PATTERNS) == "My SON had a seizure"
    assert danger.phrase("saaans ruk gayi", PATTERNS) == "saaans ruk gayi"


def test_a_long_message_is_read():
    ordinary = "bachay ko do din se bukhar hai aur khansi bhi hai lekin kha pi raha hai " * 60
    assert danger.phrase(ordinary, PATTERNS) is None
    assert danger.phrase(ordinary + ". usko dora para hai", PATTERNS) == "usko dora para hai"
