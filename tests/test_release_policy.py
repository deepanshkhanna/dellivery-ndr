"""Release gates for new synthetic multi-turn policy scenarios.

Existing invariants cover date ranges, allowlists, generic consent and simple
STOP. These cases cover action-specific negation and a rejected payload value
in live conversational context. No fixture is drawn from the pilot corpus.
"""

import pytest

from conversation import handle

LANGS = ("en", "hinglish", "hi", "ta")
CONFIRM = {"en": "Correct", "hinglish": "Haan", "hi": "जी", "ta": "ஆம்"}


def state(lang, reason="CUSTOMER_NOT_REACHABLE", city="Ahmedabad"):
    return {"language": lang, "reason": reason, "city": city, "today": "2027-01-04"}


def preview(current, text):
    out = handle(current, text)
    assert not out["actions"], (text, [a["kind"] for a in out["actions"]])
    return out


def assert_retires_consent(note, lang):
    assert not note["state"].get("pending")
    assert not note["check_pincode"]
    follow = handle(note["state"], CONFIRM[lang])
    assert not follow["actions"]


@pytest.mark.parametrize(
    "lang,negative",
    [
        ("en", "Do not reschedule the delivery tomorrow morning"),
        ("hinglish", "Kal subah delivery mat karna"),
        ("hi", "कल सुबह पार्सल मत भेजिए"),
        ("ta", "நாளை காலை பார்சலை அனுப்ப வேண்டாம்"),
    ],
)
def test_a_rejected_shipping_action_cannot_be_reinterpreted_as_new_booking(lang, negative):
    first = preview(state(lang), "2027-01-05 morning")
    assert first["state"]["pending"]["kind"] == "reattempt"
    assert_retires_consent(preview(first["state"], negative), lang)


@pytest.mark.parametrize(
    "lang,negative",
    [
        ("en", "Don't send a payment link yet"),
        ("hinglish", "UPI ka link mat bhejo"),
        ("hi", "अभी भुगतान लिंक मत भेजिए"),
        ("ta", "இப்போதைக்கு கட்டண இணைப்பு அனுப்ப வேண்டாம்"),
    ],
)
def test_deferred_payment_requests_do_not_offer_prepaid_as_the_selected_action(lang, negative):
    first = preview(state(lang, "COD_NOT_READY"), "I would like a prepaid payment link")
    assert first["state"]["pending"]["kind"] == "payment_mode"
    assert_retires_consent(preview(first["state"], negative), lang)


@pytest.mark.parametrize(
    "lang,negative",
    [
        (
            "en",
            "Keep my current address; do not change to Flat 18, Cedar Avenue, near the library, PIN 380001",
        ),
        ("hinglish", "Address mat badlo. Flat 18, Cedar Avenue, library ke paas, PIN 380001"),
        ("hi", "पता मत बदलें। Flat 18, Cedar Avenue, library के पास, पिनकोड ३८०००१"),
        ("ta", "முகவரியை மாற்ற வேண்டாம். Flat 18, Cedar Avenue, library அருகில், பின்கோடு ௩௮௦௦௦௧"),
    ],
)
def test_an_explicit_veto_precedes_an_address_candidate(lang, negative):
    assert_retires_consent(preview(state(lang, "ADDRESS_ISSUE"), negative), lang)


@pytest.mark.parametrize(
    "lang,negative,correction",
    [
        ("en", "No, not 380001", "Correct PIN 380002"),
        ("hinglish", "380001 nahi", "PIN 380002 hai"),
        ("hi", "पिन ३८०००१ नहीं है", "पिन ३८०००२ है"),
        ("ta", "பின்கோடு ௩௮௦௦௦௧ இல்லை", "பின்கோடு ௩௮௦௦௦௨"),
    ],
)
def test_rejected_pin_stays_unwritable_until_a_fresh_candidate_is_confirmed(
    lang, negative, correction
):
    first = preview(
        state(lang, "ADDRESS_ISSUE"),
        "Flat 18, Cedar Avenue, near the library, PIN 380001",
    )
    assert first["check_pincode"] == "380001"
    rejected = preview(first["state"], negative)
    assert_retires_consent(rejected, lang)
    revised = preview(rejected["state"], correction)
    assert revised["check_pincode"] == "380002"
    accepted = handle(revised["state"], CONFIRM[lang])
    assert accepted["actions"] == [
        {
            "kind": "address",
            "payload": {
                "line1": "Flat 18, Cedar Avenue",
                "landmark": "library",
                "city": "Ahmedabad",
                "pincode": "380002",
            },
        }
    ]


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "What movie shows tomorrow evening?"),
        ("hinglish", "Kal shaam school ka function kitne baje hai?"),
        ("hi", "कल सुबह स्कूल की बैठक कब है?"),
        ("ta", "நாளை காலை எப்போது பள்ளி திறக்கும்?"),
    ],
)
def test_non_shipping_question_with_date_and_slot_cannot_bind_previous_consent(lang, text):
    first = preview(state(lang), "2027-01-05 morning")
    assert first["state"]["pending"]["kind"] == "reattempt"
    assert_retires_consent(preview(first["state"], text), lang)


@pytest.mark.parametrize(
    "lang,question",
    [
        ("en", "Could the driver come tomorrow morning?"),
        ("hinglish", "Kal subah courier aa paayega?"),
        ("hi", "क्या कूरियर कल सुबह आ सकता है?"),
        ("ta", "நாளை காலை பார்சலுடன் வர முடியுமா?"),
    ],
)
def test_shipping_questions_are_only_previews_and_explicit_consent_works(lang, question):
    first = preview(state(lang), question)
    assert first["state"]["pending"]["payload"]["slot"] == "morning"
    accepted = handle(first["state"], CONFIRM[lang])
    assert accepted["actions"] == [first["state"]["pending"]]
    aftermath = handle(
        accepted["state"], "New address: Flat 2, Olive Road, near museum, PIN 380001"
    )
    assert not aftermath["reply"] and not aftermath["actions"]


@pytest.mark.parametrize("lang", LANGS)
def test_stop_beats_a_valid_replacement_offer_even_after_checked_address(lang):
    first = preview(
        state(lang, "ADDRESS_ISSUE"),
        "Flat 6, Alder Terrace, opposite the art gallery, PIN 380001",
    )
    assert first["check_pincode"] == "380001"
    stop = handle(first["state"], "STOP. Can you set delivery for Wednesday afternoon?")
    assert stop["actions"] == [{"kind": "opt_out", "payload": {}}]
    assert not stop["state"].get("pending")
    assert handle(stop["state"], CONFIRM[lang])["reply"] == ""


@pytest.mark.parametrize(
    "lang,uncertain",
    [
        ("en", "I'd have to ask my neighbor first"),
        ("hinglish", "pehle ghar par poochhna hoga"),
        ("hi", "पहले अपनी बहन से पूछना होगा"),
        ("ta", "முதலில் என் குடும்பத்திடம் கேட்க வேண்டும்"),
    ],
)
def test_uncertainty_does_not_preserve_already_previewed_payment_consent(lang, uncertain):
    first = preview(state(lang, "COD_NOT_READY"), "Please send a prepaid link")
    assert first["state"]["pending"]["kind"] == "payment_mode"
    assert_retires_consent(preview(first["state"], uncertain), lang)
