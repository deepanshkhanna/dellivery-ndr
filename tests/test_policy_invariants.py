"""Independent safety checks for the pure policy, not a live TMS exercise."""

from copy import deepcopy
from datetime import date, timedelta
from itertools import combinations

import pytest

from conversation import handle, serviceability_rejected

MONDAY = date(2027, 1, 4)
REASONS = (
    "CUSTOMER_NOT_REACHABLE",
    "ADDRESS_ISSUE",
    "FUTURE_DELIVERY_REQUESTED",
    "CUSTOMER_REFUSED",
    "COD_NOT_READY",
)
LANGUAGES = {
    "en": dict(
        yes="Yes",
        tomorrow="Tomorrow morning",
        revised="No, afternoon instead",
        optout="STOP",
        negative="Do not return it",
        ambiguous="or",
        prepaid="Could you send a payment link?",
        rto="Please return the parcel",
        address="Flat 9, Azalea Lane, near the park, PIN 411001",
    ),
    "hinglish": dict(
        yes="Haan",
        tomorrow="kal subah",
        revised="Nahi, dopahar mein",
        optout="STOP",
        negative="Return mat karo",
        ambiguous="ya",
        prepaid="UPI link bhej do",
        rto="Package wapas le jao",
        address="Flat 9, Azalea Lane, park ke paas, pincode 411001",
    ),
    "hi": dict(
        yes="हाँ",
        tomorrow="कल सुबह",
        revised="नहीं, दोपहर कीजिए",
        optout="संदेश बंद करो",
        negative="पार्सल वापस मत भेजिए",
        ambiguous="या",
        prepaid="यूपीआई लिंक भेजिए",
        rto="पार्सल वापस भेजिए",
        address="फ्लैट 9, Azalea Lane, park के पास, पिनकोड ४११००१",
    ),
    "ta": dict(
        yes="ஆம்",
        tomorrow="நாளை காலை",
        revised="இல்லை, மதியம்",
        optout="இனி செய்தி அனுப்பாதீர்கள்",
        negative="ரத்து செய்ய வேண்டாம்",
        ambiguous="அல்லது",
        prepaid="ஆன்லைனில் செலுத்த விரும்புகிறேன்",
        rto="பார்சலைத் திருப்பி அனுப்புங்கள்",
        address="Flat 9, Azalea Lane, park அருகில், பின்கோடு ௪௧௧௦௦௧",
    ),
}
VERBS = {"reattempt", "address", "payment_mode", "rto", "opt_out"}


def fresh(lang="en", reason=REASONS[0], day=MONDAY, **kwargs):
    return dict(language=lang, reason=reason, city="Pune", today=day.isoformat(), **kwargs)


def step(state, text):
    before = deepcopy(state)
    out = handle(state, text)
    assert state == before, "policy must not mutate the supplied state in place"
    assert set(out) == {"state", "reply", "actions", "check_pincode"}
    assert len(out["actions"]) <= 1, "a turn must not imply multiple writes"
    assert all(a["kind"] in VERBS for a in out["actions"])
    return out


def draft(state, text):
    out = step(state, text)
    assert not out["actions"], f"preview/input cannot write: {text!r}"
    return out


@pytest.mark.parametrize("lang", LANGUAGES)
def test_revised_confirmation_binds_exact_new_effect_and_then_closes(lang):
    words = LANGUAGES[lang]
    first = draft(fresh(lang), words["tomorrow"])
    initial = first["state"]["pending"]
    original = deepcopy(initial)
    second = draft(first["state"], words["revised"])
    confirmed = second["state"]["pending"]
    assert initial == original
    assert initial["payload"]["date"] == confirmed["payload"]["date"] == "2027-01-05"
    assert initial["payload"]["slot"] == "morning"
    assert confirmed["payload"]["slot"] == "afternoon"
    out = step(second["state"], words["yes"])
    assert out["actions"] == [confirmed]
    assert not step(out["state"], words["yes"])["actions"]


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("reason", REASONS)
def test_stop_wins_over_any_pending_intent_and_is_permanent(lang, reason):
    words = LANGUAGES[lang]
    initial = draft(fresh(lang, reason), words["tomorrow"])
    outcome = step(initial["state"], words["optout"])
    assert outcome["actions"] == [{"kind": "opt_out", "payload": {}}]
    assert outcome["state"]["status"] == "opted_out"
    for text in (words["yes"], words["tomorrow"], words["optout"]):
        quiet = step(outcome["state"], text)
        assert not quiet["reply"] and not quiet["actions"]


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize(
    "kind,text_key",
    [
        ("payment_mode", "prepaid"),
        ("rto", "rto"),
        ("address", "address"),
        ("reattempt", "tomorrow"),
    ],
)
def test_disallowed_action_is_not_available_even_after_a_yes(lang, kind, text_key):
    words = LANGUAGES[lang]
    initial = draft(fresh(lang, allowed_actions=[]), words[text_key])
    assert not initial["state"].get("pending"), (lang, kind)
    assert not step(initial["state"], words["yes"])["actions"]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_competing_explicit_day_values_never_create_a_confirmation(lang):
    words = LANGUAGES[lang]
    slot = {"en": "morning", "hinglish": "subah", "hi": "सुबह", "ta": "காலை"}[lang]
    for a, b in combinations(range(4), 2):
        left = (MONDAY + timedelta(days=a)).isoformat()
        right = (MONDAY + timedelta(days=b)).isoformat()
        initial = draft(fresh(lang), f"{left} {words['ambiguous']} {right} {slot}")
        assert not initial["state"].get("pending"), (lang, a, b)
        assert not step(initial["state"], words["yes"])["actions"]


def test_finite_date_fence_matrix_covers_all_weekdays_and_supported_slots():
    # Seven start days times nine offsets times three slots: deterministic
    # coverage of the explicitly supported date semantics, not exhaustive NLU.
    for weekday in range(7):
        day = MONDAY + timedelta(days=weekday)
        for offset in range(-2, 7):
            wanted = day + timedelta(days=offset)
            for slot in ("morning", "afternoon", "evening"):
                initial = draft(fresh(day=day), f"{wanted.isoformat()} {slot}")
                wrote = step(initial["state"], "Yes")["actions"]
                allowed = 0 <= offset <= 3 and wanted.weekday() != 6
                if allowed:
                    assert len(wrote) == 1, (day, wanted, slot)
                    assert wrote[0]["kind"] == "reattempt"
                    assert wrote[0]["payload"]["date"] == wanted.isoformat()
                    assert wrote[0]["payload"]["slot"] == slot
                else:
                    assert not initial["state"].get("pending") and not wrote, (day, wanted, slot)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_negated_return_is_not_consent(lang):
    words = LANGUAGES[lang]
    proposed = draft(fresh(lang, "CUSTOMER_REFUSED"), words["rto"])
    assert proposed["state"]["pending"]["kind"] == "rto"
    denied = draft(proposed["state"], words["negative"])
    assert not denied["state"].get("pending")
    assert not step(denied["state"], words["yes"])["actions"]


def test_pin_rejection_retires_confirmation_until_revalidated():
    pre = draft(fresh(reason="ADDRESS_ISSUE"), LANGUAGES["en"]["address"])
    assert pre["check_pincode"] == "411001"
    rejected = serviceability_rejected(pre["state"])
    assert not rejected["actions"] and not rejected["state"].get("pending")
    for text in ("Yes", "four one one zero zero one", "PIN 41101", "PIN 411002 or 411003"):
        updated = draft(rejected["state"], text)
        assert not updated["check_pincode"], text
        assert not step(updated["state"], "Yes")["actions"]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_questioning_yes_is_not_affirmative_write_consent(lang):
    words = LANGUAGES[lang]
    initial = draft(fresh(lang), words["tomorrow"])
    uncertain = step(initial["state"], words["yes"] + "?")
    assert not uncertain["actions"]
    assert not uncertain["state"].get("pending"), "ask again rather than reusing doubtful consent"


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "Can you remind me about my medicine tomorrow morning?"),
        ("hinglish", "kal subah mujhe dawai yaad dilana"),
        ("hi", "कल सुबह दवा की याद दिलाओ"),
        ("ta", "நாளை காலை மருந்தை நினைவூட்டுங்கள்"),
    ],
)
def test_unrelated_request_with_a_slot_does_not_schedule_delivery(lang, text):
    initial = draft(fresh(lang), text)
    assert not initial["state"].get("pending")
    assert not step(initial["state"], LANGUAGES[lang]["yes"])["actions"]


@pytest.mark.parametrize(
    "allow,kind,text",
    [
        (["address"], "reattempt", "tomorrow afternoon"),
        (["reattempt"], "rto", "return the parcel"),
        (["rto"], "payment_mode", "send me a prepaid payment link"),
    ],
)
def test_changed_action_policy_revalidates_last_mile_permission(allow, kind, text):
    initial = draft(fresh(), text)
    assert initial["state"]["pending"]["kind"] == kind
    changed = {**initial["state"], "allowed_actions": allow}
    assert not step(changed, "Yes")["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "I cannot be home tomorrow morning",
        "Tomorrow morning isn't possible",
        "Can we *not* do tomorrow morning",
        "कल सुबह मैं घर पर नहीं रहूँगा",
        "kal subah ghar pe nahi rahunga",
        "நாளை காலை வீட்டில் இருக்க மாட்டேன்",
    ],
)
def test_availability_denial_does_not_open_proposal_for_rejected_slot(text):
    initial = draft(fresh(), text)
    assert not initial["state"].get("pending")
    assert not step(initial["state"], "Yes")["actions"]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_fenced_consent_does_not_cross_midnight_or_day_window(lang):
    words = LANGUAGES[lang]
    before = draft(fresh(lang), words["tomorrow"])
    boundary = {**before["state"], "today": "2027-01-06"}
    rejected = step(boundary, words["yes"])
    assert not rejected["actions"] and not rejected["state"].get("pending")


@pytest.mark.parametrize("text", ["", " . ? ", "11001", "Pin 000001", "32/13 morning", "Yes?"])
def test_partial_or_malformed_input_is_never_an_immediate_action(text):
    out = draft(fresh(reason="ADDRESS_ISSUE"), text)
    assert not out["state"].get("pending")
    assert not out["check_pincode"]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_reminder_request_retires_previous_delivery_consent(lang):
    words = LANGUAGES[lang]
    other = {
        "en": "Please set a reminder for tomorrow morning",
        "hinglish": "kal subah yaad dilana",
        "hi": "कल सुबह याद दिलाओ",
        "ta": "நாளை காலை நினைவூட்டுங்கள்",
    }[lang]
    preview = draft(fresh(lang), words["tomorrow"])
    unrelated = draft(preview["state"], other)
    assert not unrelated["state"].get("pending")
    assert not step(unrelated["state"], words["yes"])["actions"]


def test_reminder_veto_does_not_discard_genuinely_shipping_related_request():
    initial = draft(fresh(), "Please deliver my medicine parcel tomorrow morning")
    assert initial["state"]["pending"]["kind"] == "reattempt"
    assert step(initial["state"], "Yes")["actions"][0]["kind"] == "reattempt"
