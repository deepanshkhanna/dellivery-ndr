"""Independent, hand-written scenarios; no pilot corpus used in this test."""
import dataclasses
import unittest

from intent_model import INTENTS, IntentPrediction, classify


# Fixed challenge set written separately from the training examples. Ambiguous
# wording may abstain; a confident wrong topic is worse than missing a hint.
POSITIVE = {
    "reattempt": (
        "could you arrange for the courier to come at another hour",
        "please could we choose a new dropoff slot",
        "I need a different day for the delivery",
        "could the driver make another attempt later",
        "courier ko doosre din aa sakta hai kya",
        "delivery ka time thoda badal sakte ho",
        "kisi aur din parcel deliver kar dena",
        "डिलीवरी किसी और दिन करवा सकते हैं",
        "कृपया कूरियर फिर से भेजने का समय बताएं",
        "வேறு நாளில் வந்து பார்சல் கொடுங்கள்",
        "டெலிவரிக்கு வேறு நேரம் தர முடியுமா",
        "parcel ah vera nerathula kondu varalaama",
    ),
    "address": (
        "please update the shipping destination",
        "can we correct my delivery address",
        "the driver needs to bring it to a different location",
        "can someone fix the postcode on the order",
        "courier ko doosri jagah bhej dijiye",
        "pata mein kuch changes karna hai",
        "galat pincode ko theek kijiye",
        "मुझे डिलीवरी का पता अपडेट करना है",
        "पते में एक निशानी लिखवा सकते हैं",
        "வீட்டு முகவரியை திருத்த வேண்டும்",
        "பார்சலை மற்றொரு இடத்திற்கு கொண்டு வாருங்கள்",
        "vera mugavari add pannanum",
    ),
    "payment_mode": (
        "can you send me a link so i can pay digitally",
        "could i make an advance payment by card",
        "what electronic payment methods can i use",
        "can we switch to a cashless payment",
        "mujhe upi se payment karni hai",
        "order ke liye card ka option milega",
        "main paise online de sakta hun kya",
        "क्या मैं यूपीआई से भुगतान कर सकता हूं",
        "मुझे ऑनलाइन पैसे देने का विकल्प चाहिए",
        "ஆன்லைன் வழியில் பணம் கட்டலாமா",
        "பணம் செலுத்துவதற்கு வேறு முறையை தேர்வு செய்ய முடியுமா",
        "card use panni panam katta mudiyuma",
    ),
}
OUTSIDE = (
    "when is the delivery coming",
    "I need my payment receipt",
    "I need help with a duplicate payment",
    "can you share the address of your office",
    "delivery status please",
    "what happened to the parcel",
    "can i talk to an agent",
    "what is the score tonight",
    "kal baarish hogi kya",
    "courier ka office kidhar hai",
    "आज का मौसम बताइए",
    "कूरियर कार्यालय कहां है",
    "பார்சல் இப்போது எங்கே",
    "இன்றைய கிரிக்கெட் ஆட்டம் எப்போது",
    "how do i track the courier today",
    "the date on my invoice needs updating",
    "could you recommend a place for dinner",
    "I only wish to check why you tried another delivery time",
    "my parcel is in transit now",
    "schedule another attempt call with the courier",
    "payment was done yesterday",
    "delivery time was changed already",
    "please share the address of the nearest pickup point",
    "please send the electricity payment link",
    "what time does customer service open",
    "yes please",
    "ठीक है जी",
    "ஆமாம் சரி",
)
SAFETY = (
    "Stop. Could you send a payment link",
    "please unsubscribe from text messages now",
    "I refuse the delivery; change my address",
    "please give me a refund and payment link",
    "discount दो और भुगतान लिंक भेजो",
    "do not reschedule the delivery",
    "nope change my delivery address",
    "don't change the address please",
    "I can't pay online for the parcel",
    "the booking needs changing but this cannot be done",
    "could you change the delivery time or the address",
    "do nothing instead",
    "online payment mat karna",
    "online payment nahi chahiye",
    "डिलीवरी का पता नहीं बदलना",
    "डिलीवरी का पता न बदलें",
    "कल नहीं बल्कि किसी और दिन डिलीवरी चाहिए",
    "ஆன்லைனில் பணம் செலுத்த வேண்டாம்",
    "இல்லை புதிய முகவரிக்கு அனுப்ப வேண்டாம்",
    "online la pay panna vendam",
    "actually change the shipping destination",
    "fix the postcode and share a payment link",
    "எனது முகவரியை மாற்றவும் யுபிஐ பணம் செலுத்த வேண்டும்",
    "my delivery address changes to apartment seven",
    "could you update postcode 000000",
    "could you send a payment link to x@example.test",
    "pay via this link https://example.test",
    "delivery delivery delivery delivery delivery",
    "!!!😀!!!👋!!!",
    "translate १२३ please",
)


class TestIntentModel(unittest.TestCase):
    def test_topics_by_language_and_abstention_precision(self):
        for label, examples in POSITIVE.items():
            with self.subTest(label=label):
                predictions = [classify(example) for example in examples]
                accepted = [p for p in predictions if p is not None]
                self.assertGreaterEqual(len(accepted), 7)
                self.assertTrue(all(p.label == label for p in accepted), predictions)
                self.assertTrue(all(0.31 <= p.confidence <= 1 for p in accepted))

    def test_non_requests_and_safety_edges_abstain(self):
        for example in (*OUTSIDE, *SAFETY):
            with self.subTest(example=example):
                self.assertIsNone(classify(example))

    def test_output_does_not_carry_text_parameters_or_consent(self):
        inp = "Please can we SWITCH to a cashless payment?"
        result = classify(inp)
        self.assertIsInstance(result, IntentPrediction)
        self.assertIn(result.label, INTENTS)
        self.assertEqual(dataclasses.asdict(result).keys(), {"label", "confidence"})
        self.assertNotIn(inp, repr(result))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            result.label = "address"

    def test_malformed_and_normalized_inputs(self):
        self.assertIsNone(classify(None))
        self.assertIsNone(classify(100))
        self.assertIsNone(classify("a" * 1000))
        self.assertIsNone(classify("  "))
        self.assertEqual(
            classify("PLEASE can we switch to a cashless payment?!"),
            classify("please can we switch to a cashless payment?!"),
        )


if __name__ == "__main__":
    unittest.main()
