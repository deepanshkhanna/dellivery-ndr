"""Behavioural examples; only synthetic shipping inputs, no dataset fixtures."""

import unittest

from conversation import handle, reminder, serviceability_rejected, start


def state(lang="en", reason="CUSTOMER_NOT_REACHABLE", today="2026-12-21"):
    return dict(reason=reason, language=lang, today=today, city="Pune")


class ConversationTests(unittest.TestCase):
    def test_reason_specific_openings(self):
        reasons = [
            "CUSTOMER_NOT_REACHABLE",
            "ADDRESS_ISSUE",
            "CUSTOMER_REFUSED",
            "COD_NOT_READY",
            "FUTURE_DELIVERY_REQUESTED",
        ]
        for lang in ("en", "hinglish", "hi", "ta"):
            self.assertEqual(len(set(start(r, lang) for r in reasons)), 5)
            self.assertTrue(reminder(lang))

    def test_schedule_confirm_and_remain_closed(self):
        x = handle(state(), "Can you come tomorrow morning?")
        self.assertEqual(x["actions"], [])
        self.assertIn("2026-12-22", x["reply"])
        committed = handle(x["state"], "Yes, correct")
        a = committed["actions"][0]
        self.assertEqual(a["kind"], "reattempt")
        self.assertEqual(a["payload"]["slot"], "morning")
        self.assertFalse(handle(committed["state"], "Yes")["actions"])

    def test_languages(self):
        for lang, text, yes, slot in [
            ("hi", "कल शाम को भेजिए", "हाँ, सही है", "evening"),
            ("ta", "நாளை மாலை வரவும்", "ஆம், சரி", "evening"),
            ("hinglish", "kal dopahar mein bhejna", "haan sahi hai", "afternoon"),
            ("ta", "naalai kaalai anuppunga", "seri", "morning"),
        ]:
            with self.subTest(lang=lang):
                x = handle(state(), text)
                self.assertEqual(x["state"]["language"], lang)
                y = handle(x["state"], yes)
                self.assertEqual(y["actions"][0]["payload"]["slot"], slot)

    def test_constraints_and_partial_dates(self):
        for msg in (
            "tomorrow morning",
            "2026-12-31 morning",
            "32/12 afternoon",
            "yesterday morning",
        ):
            s = state(today="2026-12-19")
            x = handle(s, msg)
            self.assertFalse(x["actions"])
            self.assertFalse(x["state"].get("pending"))
            self.assertIn("Sunday", x["reply"])
        x = handle(state(), "tomorrow")
        y = handle(x["state"], "morning")
        self.assertTrue(y["state"]["pending"])
        z = handle(y["state"], "actually day after tomorrow evening")
        self.assertFalse(z["actions"])
        self.assertEqual(z["state"]["pending"]["payload"]["date"], "2026-12-23")

    def test_changed_mind_and_ambiguous_yes(self):
        x = handle(state(), "Send me a UPI link")
        self.assertFalse(x["actions"])
        for msg in ("no", "nope", "No, cancel it"):
            y = handle(x["state"], msg)
            self.assertFalse(y["actions"])
        self.assertFalse(handle(state(), "yes")["actions"])

    def test_address_pin_confirmation_and_recovery(self):
        x = handle(
            state(reason="ADDRESS_ISSUE"),
            "New address: Flat 5, Lake Road, near Clock Tower, PIN 411001",
        )
        self.assertEqual(x["check_pincode"], "411001")
        a = x["state"]["pending"]["payload"]
        self.assertEqual(
            (a["line1"], a["landmark"], a["city"]), ("Flat 5, Lake Road", "Clock Tower", "Pune")
        )
        rejected = serviceability_rejected(x["state"])
        self.assertFalse(rejected["state"]["pending"])
        y = handle(rejected["state"], "It is 411004")
        self.assertEqual(y["check_pincode"], "411004")
        z = handle(y["state"], "confirmed")
        self.assertEqual(z["actions"][0]["payload"]["line1"], "Flat 5, Lake Road")
        self.assertEqual(z["state"]["outcome"], "address_update")

    def test_multipart_and_invalid_pin(self):
        x = handle(state(reason="ADDRESS_ISSUE"), "Flat 1, New Lane")
        self.assertEqual(x["state"]["need"], "landmark")
        y = handle(x["state"], "Central post office")
        self.assertEqual(y["state"]["need"], "pincode")
        self.assertFalse(handle(y["state"], "12345")["state"]["pending"])
        z = handle(y["state"], "PIN 411001")
        self.assertEqual(z["check_pincode"], "411001")

    def test_negative_and_actual_refusal(self):
        self.assertFalse(handle(state(), "Don't cancel the parcel")["state"].get("pending"))
        x = handle(state(reason="CUSTOMER_REFUSED"), "I never ordered this; return it")
        self.assertFalse(x["actions"])
        y = handle(x["state"], "confirm")
        self.assertEqual(y["actions"][0]["kind"], "rto")
        x = handle(state(), "Cash nahi tha. Online payment kar sakta hoon?")
        y = handle(x["state"], "haan")
        self.assertEqual(y["actions"], [{"kind": "payment_mode", "payload": {}}])

    def test_stop_precedes_anything_and_silences_followups(self):
        x = handle(state(), "stop messaging me, you idiot")
        self.assertEqual(x["actions"], [{"kind": "opt_out", "payload": {}}])
        y = handle(x["state"], "STOP")
        self.assertEqual((y["reply"], y["actions"]), ("", []))
        s = handle(state(), "tomorrow morning")["state"]
        self.assertEqual(handle(s, "STOP please")["state"]["status"], "opted_out")

    def test_abuse_offtopic_deal_and_handoff(self):
        for text, outcome in [
            ("you useless idiots, stop wasting my time", "close_politely"),
            ("What is the cricket score today?", "redirect"),
            ("Discount do toh le lunga", "no_promise"),
            ("I need to speak to a manager", "human_requested"),
        ]:
            x = handle(state(), text)
            self.assertEqual(x["state"]["outcome"], outcome)
            self.assertFalse(x["actions"])

    def test_brand_actions_and_no_spurious_mutation(self):
        s = state()
        s["allowed_actions"] = ["reattempt"]
        x = handle(s, "send me a payment link")
        self.assertEqual(x["state"]["outcome"], "action_not_allowed")
        self.assertNotIn("outcome", s)

    def test_no_schedule_outside_window_on_late_confirmation(self):
        s = handle(state(), "today morning")["state"]
        s["today"] = "2026-12-22"
        self.assertFalse(handle(s, "yes")["actions"])

    def test_qualified_yes_not_a_confirmation(self):
        s = handle(state(), "tomorrow morning")["state"]
        self.assertFalse(handle(s, "yes, but change it to the evening")["actions"])
        self.assertEqual(handle(s, "not tomorrow")["state"]["outcome"], "need_slot")

    def test_rejected_return_is_not_an_rto_in_each_script(self):
        for lang, text, affirm in (
            ("en", "I did not say cancel; tomorrow morning", "Yes"),
            ("hinglish", "Cancel mat karo, kal subha lao", "Haan"),
            ("hi", "रद्द मत कीजिए, कल सुबह भेजिए", "हाँ"),
            ("ta", "ரத்து செய்ய வேண்டாம்; நாளை காலை வாருங்கள்", "ஆம்"),
        ):
            with self.subTest(lang=lang):
                x = handle(state(lang), text)
                self.assertEqual(x["state"]["pending"]["kind"], "reattempt")
                y = handle(x["state"], affirm)
                self.assertEqual([e["kind"] for e in y["actions"]], ["reattempt"])

    def test_date_choice_and_contrast_do_not_reuse_rejected_date(self):
        pairs = (
            ("en", "Not tomorrow, Thursday afternoon instead", "2026-12-24"),
            ("hi", "कल नहीं, गुरुवार दोपहर", "2026-12-24"),
            ("hinglish", "kal nahi, parso dopahar", "2026-12-23"),
            ("ta", "நாளை வேண்டாம், மறுநாள் மதியம்", "2026-12-23"),
        )
        for lang, text, expected in pairs:
            with self.subTest(lang=lang):
                x = handle(state(lang), text)
                p = x["state"]["pending"]
                self.assertEqual(p["payload"]["date"], expected)
                self.assertEqual(p["payload"]["slot"], "afternoon")
                self.assertFalse(x["actions"])
        for text in (
            "Tomorrow or Thursday afternoon",
            "Not tomorrow, Saturday afternoon instead.",
            "Tomorrow morning or evening",
            "next Thursday morning",
            "I can't do tomorrow morning",
        ):
            x = handle(state(), text)
            self.assertFalse(x["state"].get("pending"))
            self.assertFalse(handle(x["state"], "Yes")["actions"])

    def test_corrections_reconfirm_and_do_not_reuse_unknown_values(self):
        for lang, text, fix, yes in (
            ("en", "tomorrow morning", "no, after lunch instead", "yes"),
            ("hi", "कल सुबह", "नहीं, दोपहर कीजिए", "हाँ"),
            ("hinglish", "kal subah", "nahi, dopahar mein", "haan"),
            ("ta", "நாளை காலை", "இல்லை, மதியம்", "ஆம்"),
        ):
            x = handle(state(lang), text)
            y = handle(x["state"], fix)
            self.assertFalse(y["actions"])
            z = handle(y["state"], yes)
            self.assertEqual(z["actions"][0]["payload"]["slot"], "afternoon")
        for text in (
            "actually some other time",
            "yes, but only if the courier calls",
            "not morning",
            "morning or evening",
        ):
            x = handle(handle(state(), "tomorrow morning")["state"], text)
            self.assertFalse(x["state"].get("pending"))
            self.assertFalse(handle(x["state"], "yes")["actions"])

    def test_conflicting_pins_and_cities_require_an_explicit_value(self):
        s = state(reason="ADDRESS_ISSUE")
        x = handle(
            s, "Flat 7, Rose Avenue, near Central Post Office, old pin 411001 correct pin 411004"
        )
        self.assertEqual(x["state"]["need"], "pincode")
        self.assertFalse(x["check_pincode"])
        self.assertFalse(handle(x["state"], "yes")["actions"])
        corrected = handle(x["state"], "PIN 411004")
        self.assertEqual(corrected["check_pincode"], "411004")
        self.assertEqual(corrected["state"]["pending"]["payload"]["line1"], "Flat 7, Rose Avenue")
        y = handle(s, "Flat 7, Rose Avenue, Mumbai, near Central Post Office, PIN 400001")
        self.assertEqual(y["state"]["pending"]["payload"]["city"], "Mumbai")
        self.assertEqual(y["state"]["pending"]["payload"]["line1"], "Flat 7, Rose Avenue")
        for text in (
            "Flat 7, Rose Avenue, Mumbai, Pune, near Central Post Office, PIN 411001",
            "Flat 7, Rose Avenue, city: Mumbai, city: Pune, near Central Post Office, PIN 411001",
        ):
            z = handle(s, text)
            self.assertEqual(z["state"]["need"], "city")
            self.assertFalse(handle(z["state"], "yes")["actions"])

    def test_localized_digits_and_informal_romanization(self):
        for text in (
            "Flat 7, Lake Road, near Metro, पिनकोड ४११००१",
            "Flat 7, Lake Road, near Metro, பின்கோடு ௪௧௧௦௦௧",
        ):
            x = handle(state(reason="ADDRESS_ISSUE"), text)
            self.assertEqual(x["check_pincode"], "411001")
        for lang, first, yes, slot in (
            ("hinglish", "kal subha delivery pls", "hn krdo", "morning"),
            ("ta", "naaliku evening ok", "seri", "evening"),
            ("ta", "நாளைக்கு சாயங்காலம் பார்சல் அனுப்புங்க", "சரி", "evening"),
        ):
            x = handle(state(), first)
            self.assertEqual(x["state"]["language"], lang)
            self.assertEqual(handle(x["state"], yes)["actions"][0]["payload"]["slot"], slot)

    def test_concurrent_outcomes_existing_payment_and_offtopic_retire_proposal(self):
        for text in (
            "cancel it or deliver tomorrow morning",
            "I already paid online yesterday",
            "What is the weather tomorrow?",
        ):
            x = handle(handle(state(), "tomorrow morning")["state"], text)
            self.assertFalse(x["actions"])
            self.assertFalse(handle(x["state"], "yes")["actions"])

    def test_plain_affirmation_is_not_an_address_field_or_rto_intent(self):
        s = state(reason="ADDRESS_ISSUE")
        x = handle(s, "Flat 7, Lake Road, near the bank, Kochi, PIN 682001")
        self.assertEqual(x["state"]["need"], "city")
        for text in ("yes", "no", "not sure"):
            y = handle(x["state"], text)
            self.assertFalse(y["state"].get("pending"))
            self.assertFalse(handle(y["state"], "yes")["actions"])
        y = handle(x["state"], "Kochi")
        self.assertEqual(y["state"]["pending"]["payload"]["city"], "Kochi")
        p = handle(state(), "I need the parcel: I did not order a cancellation")
        self.assertFalse(p["state"].get("pending"))
        self.assertFalse(handle(p["state"], "Yes")["actions"])


if __name__ == "__main__":
    unittest.main()
