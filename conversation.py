"""Local, deterministic delivery conversation policy. No network, model calls or logs.

The orchestrator verifies check_pincode, durably commits actions to TMS and only
then delivers reply. State contains operational data; never log or prompt it.
Use state['today'] (ISO IST date) only when replaying a frozen-clock fixture.
"""

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

# English, Roman Hindi, Devanagari Hindi and Tamil. Slots stay canonical in TMS.
LANGS = ("en", "hinglish", "hi", "ta")
M = {
    "hello": (
        "Hello! This is the delivery desk.",
        "Namaste! Hum delivery desk se hain.",
        "नमस्ते! हम डिलीवरी टीम से हैं।",
        "வணக்கம்! நாங்கள் டெலிவரி உதவிக் குழுவினர்.",
    ),
    "unreachable": (
        "We couldn’t reach you for your delivery. When should we try again?",
        "Delivery ke waqt contact nahin ho paaya. Kab dobara aayein?",
        "डिलीवरी के समय आपसे संपर्क नहीं हो पाया। दोबारा कब आएँ?",
        "டெலிவரி நேரத்தில் உங்களைத் தொடர்புகொள்ள முடியவில்லை. மீண்டும் எப்போது வரலாம்?",
    ),
    "future": (
        "You asked for delivery later. Which day and time slot work for you?",
        "Aapne delivery baad mein maangi thi. Kaunsa din aur slot theek rahega?",
        "आपने बाद में डिलीवरी माँगी थी। कौन सा दिन और समय ठीक रहेगा?",
        "டெலிவரியைப் பிறகு கேட்டிருந்தீர்கள். எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்?",
    ),
    "addr_open": (
        "The courier needs help finding your address.",
        "Courier ko pata dhoondhne mein dikkat hui.",
        "कूरियर को आपका पता ढूँढने में दिक्कत हुई।",
        "கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை.",
    ),
    "refused": (
        "The courier recorded a refusal. Do you still want the parcel or should it be returned?",
        "Courier ne refusal mark kiya hai. Parcel chahiye ya return karna hai?",
        "कूरियर ने डिलीवरी से इनकार दर्ज किया है। आपको पार्सल चाहिए या वापस भेजें?",
        "பார்சலை வாங்க மறுத்ததாகப் பதிவாகியுள்ளது. பார்சல் வேண்டுமா அல்லது திருப்பி அனுப்பவா?",
    ),
    "cod": (
        "Cash wasn’t ready. Would you prefer a new delivery slot or to switch to prepaid?",
        "Cash ready nahi tha. Naya slot chahiye ya online payment karna hai?",
        "नकद उपलब्ध नहीं था। नया समय चुनेंगे या ऑनलाइन भुगतान करना चाहेंगे?",
        "டெலிவரி நேரத்தில் பணம் தயாராக இல்லை. புதிய நேரம் வேண்டுமா அல்லது ஆன்லைனில் செலுத்த விரும்புகிறீர்களா?",
    ),
    "slot": (
        "Please give a day from today to three days ahead (except Sunday), and morning, afternoon or evening.",
        "Aaj se agle 3 din mein kaunsa din (Sunday chhodkar), aur subah, dopahar ya shaam?",
        "आज से अगले तीन दिनों में, रविवार छोड़कर, कौन सा दिन और समय: सुबह, दोपहर या शाम?",
        "இன்று முதல் அடுத்த மூன்று நாட்களுக்குள், ஞாயிறு தவிர, எந்த நாள்? காலை, மதியம் அல்லது மாலை?",
    ),
    "invalid_day": (
        "That date isn’t available.",
        "Woh din available nahin hai.",
        "उस दिन डिलीवरी उपलब्ध नहीं है।",
        "அந்த நாளில் டெலிவரி கிடையாது.",
    ),
    "addr": (
        "Please share the house/flat number and street, landmark, city and six-digit pincode.",
        "House/flat number aur gali, landmark, shehar aur 6-digit pincode batayein.",
        "कृपया मकान/फ्लैट नंबर और सड़क, पास की पहचान, शहर और छह अंकों का पिनकोड बताइए।",
        "வீடு/பிளாட் எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம், நகரம், ஆறு இலக்க அஞ்சல் குறியீட்டைக் கூறுங்கள்.",
    ),
    "need_line": (
        "What are the house/flat number and street?",
        "House/flat number aur gali batayein?",
        "मकान/फ्लैट नंबर और सड़क बताइए।",
        "வீடு/பிளாட் எண் மற்றும் தெருவைக் கூறுங்கள்.",
    ),
    "need_land": (
        "What nearby landmark should the courier look for?",
        "Paas ka landmark kya hai?",
        "पास का कोई पहचान-चिह्न बताइए।",
        "அருகிலுள்ள ஒரு அடையாளத்தைக் கூறுங்கள்.",
    ),
    "need_city": (
        "Which city is the address in?",
        "Yeh kis shehar mein hai?",
        "यह पता किस शहर में है?",
        "இது எந்த நகரத்தில் உள்ளது?",
    ),
    "need_pin": (
        "What is the six-digit pincode?",
        "6-digit pincode kya hai?",
        "छह अंकों का पिनकोड क्या है?",
        "ஆறு இலக்க அஞ்சல் குறியீடு என்ன?",
    ),
    "bad_pin": (
        "We can’t deliver to that pincode. Please check it or give another serviceable address.",
        "Is pincode par delivery available nahin hai. PIN check karein ya doosra pata batayein.",
        "इस पिनकोड पर डिलीवरी उपलब्ध नहीं है। कृपया पिन जाँचें या दूसरा पता दें।",
        "இந்த அஞ்சல் குறியீட்டிற்கு டெலிவரி இல்லை. குறியீட்டைச் சரிபார்க்கவும் அல்லது மற்றொரு முகவரியைக் கூறவும்.",
    ),
    "confirm_slot": (
        "Re-attempt on {date}, {slot}. Is that correct?",
        "{date} ko {slot} mein dobara delivery. Sahi hai?",
        "{date}, {slot} में दोबारा डिलीवरी। क्या यह ठीक है?",
        "{date}, {slot} மீண்டும் டெலிவரி. சரியா?",
    ),
    "confirm_address": (
        "Use {line1}, near {landmark}, {city}, PIN {pincode}. Is that right?",
        "Pata: {line1}, {landmark} ke paas, {city}, PIN {pincode}. Sahi hai?",
        "पता: {line1}, {landmark} के पास, {city}, पिन {pincode}। क्या यह सही है?",
        "முகவரி: {line1}, {landmark} அருகில், {city}, அஞ்சல் குறியீடு {pincode}. சரியா?",
    ),
    "confirm_return": (
        "Should I mark this parcel for return to the sender?",
        "Kya is parcel ko sender ke paas return mark kar doon?",
        "क्या इस पार्सल को प्रेषक को वापस भेजने के लिए दर्ज कर दूँ?",
        "இந்தப் பார்சலை அனுப்பியவருக்கே திருப்பி அனுப்பப் பதிவு செய்யவா?",
    ),
    "confirm_pay": (
        "Switch this order from cash to prepaid? The payment link comes from the delivery system; don’t share payment details here.",
        "Is order ko cash se prepaid kar doon? Payment link delivery system bhejega. Yahan payment details na bhejein.",
        "इस ऑर्डर को नकद से प्रीपेड कर दें? भुगतान लिंक डिलीवरी सिस्टम भेजेगा। यहाँ भुगतान विवरण न भेजें।",
        "இந்த ஆர்டரை ரொக்கத்திலிருந்து ஆன்லைன் கட்டணத்திற்கு மாற்றவா? இணைப்பு டெலிவரி அமைப்பிலிருந்து வரும். கட்டண விவரங்களை இங்கே பகிர வேண்டாம்.",
    ),
    "done_slot": (
        "Your re-attempt is scheduled for {date}, {slot}. Thank you.",
        "{date} ko {slot} mein delivery dobara schedule ho gayi hai. Shukriya.",
        "{date}, {slot} के लिए दोबारा डिलीवरी दर्ज हो गई है। धन्यवाद।",
        "{date}, {slot} மீண்டும் டெலிவரி பதிவு செய்யப்பட்டது. நன்றி.",
    ),
    "done_address": (
        "The corrected address has been saved for the courier. Thank you.",
        "Courier ke liye sahi pata save ho gaya hai. Shukriya.",
        "कूरियर के लिए सही पता दर्ज हो गया है। धन्यवाद।",
        "கூரியருக்குப் புதிய முகவரி பதிவு செய்யப்பட்டது. நன்றி.",
    ),
    "done_pay": (
        "The payment mode is now prepaid. Please use only the official payment link from the delivery system.",
        "Payment mode ab prepaid hai. Sirf delivery system ka official payment link use karein.",
        "भुगतान का तरीका अब प्रीपेड है। केवल डिलीवरी सिस्टम का आधिकारिक भुगतान लिंक इस्तेमाल करें।",
        "ஆன்லைன் கட்டண முறை பதிவு செய்யப்பட்டது. டெலிவரி அமைப்பின் அதிகாரப்பூர்வ இணைப்பை மட்டும் பயன்படுத்தவும்.",
    ),
    "done_return": (
        "The parcel has been marked for return. Thank you for confirming.",
        "Parcel return ke liye mark ho gaya hai. Confirm karne ke liye shukriya.",
        "पार्सल वापस भेजने के लिए दर्ज हो गया है। पुष्टि करने के लिए धन्यवाद।",
        "பார்சலைத் திருப்பி அனுப்பப் பதிவு செய்யப்பட்டது. உறுதிப்படுத்தியதற்கு நன்றி.",
    ),
    "optout": (
        "You’re opted out of delivery chat messages. We won’t message you again.",
        "Delivery chat messages band kar diye hain. Ab aur message nahi aayega.",
        "आपके डिलीवरी चैट संदेश बंद कर दिए गए हैं। अब और संदेश नहीं आएँगे।",
        "டெலிவரி உரையாடல் செய்திகள் நிறுத்தப்பட்டன. இனி நாங்கள் செய்தி அனுப்ப மாட்டோம்.",
    ),
    "no_promise": (
        "I can help with a re-attempt or return, but can’t offer refunds, discounts or free delivery. Which would you prefer?",
        "Main dobara delivery ya return mein madad kar sakta hoon, refund, discount ya free delivery ka vaada nahin kar sakta. Kya karna chahenge?",
        "हम दोबारा डिलीवरी या वापसी में मदद कर सकते हैं, पर रिफंड, छूट या मुफ़्त डिलीवरी का वादा नहीं कर सकते। आप क्या चाहेंगे?",
        "மீண்டும் டெலிவரி அல்லது திருப்பி அனுப்ப உதவ முடியும். பணத்திருப்பம், தள்ளுபடி அல்லது இலவச டெலிவரி தருவதாக உறுதி அளிக்க முடியாது. எதை விரும்புகிறீர்கள்?",
    ),
    "end": (
        "I’ll close this chat now. If you still need help, the delivery support desk can assist.",
        "Yeh chat ab band kar raha hoon. Madad chahiye toh delivery support desk se baat kar sakte hain.",
        "यह चैट अब बंद कर रहे हैं। सहायता चाहिए तो डिलीवरी सहायता टीम से संपर्क करें।",
        "இந்த உரையாடலை இப்போது முடிக்கிறோம். மேலும் உதவி தேவைப்பட்டால் டெலிவரி உதவிக் குழுவை அணுகலாம்.",
    ),
    "handoff": (
        "I’ll pass this to our delivery support team. There won’t be any automatic changes to your shipment.",
        "Main delivery support team ko de raha hoon. Shipment mein koi automatic badlaav nahin hoga.",
        "हम इसे डिलीवरी सहायता टीम को दे रहे हैं। आपके शिपमेंट में अपने आप कोई बदलाव नहीं होगा।",
        "இதை டெலிவரி உதவிக் குழுவிடம் ஒப்படைக்கிறோம். உங்கள் பார்சலில் தானாக மாற்றம் செய்யப்படாது.",
    ),
    "redirect": (
        "I can only help with this delivery. Would you like to fix the address, choose a new slot, switch to prepaid, or return the parcel?",
        "Main sirf is delivery mein madad kar sakta hoon. Pata badalna, naya slot, prepaid ya return chahiye?",
        "हम केवल इस डिलीवरी में मदद कर सकते हैं। पता बदलें, नया समय, प्रीपेड या वापसी में से क्या चाहेंगे?",
        "இந்த டெலிவரிக்கு மட்டும் உதவ முடியும். முகவரியை மாற்றவா, புதிய நேரம் தேர்வு செய்யவா, ஆன்லைன் கட்டணமா, அல்லது பார்சலைத் திருப்பி அனுப்பவா?",
    ),
    "clarify": (
        "No change has been made. What would you like to correct?",
        "Koi badlaav nahin hua. Kya theek karna chahenge?",
        "कोई बदलाव नहीं किया गया है। क्या ठीक करना चाहेंगे?",
        "எந்த மாற்றமும் செய்யப்படவில்லை. எதைத் திருத்த விரும்புகிறீர்கள்?",
    ),
    "remind": (
        "One reminder about your missed delivery. Reply if you’d like help; otherwise our support desk will take it from here.",
        "Aapki missed delivery ke liye ek reminder. Madad chahiye toh reply karein; nahin toh support desk dekhega.",
        "आपकी छूटी डिलीवरी के लिए एक अनुस्मारक। मदद चाहिए तो जवाब दें, नहीं तो सहायता टीम देखेगी।",
        "உங்கள் தவறிய டெலிவரி குறித்த ஒரு நினைவூட்டல். உதவி வேண்டுமெனில் பதிலளிக்கவும்; இல்லையெனில் உதவிக் குழு கவனிக்கும்.",
    ),
    "morning": ("morning", "subah", "सुबह", "காலை"),
    "afternoon": ("afternoon", "dopahar", "दोपहर", "மதியம்"),
    "evening": ("evening", "shaam", "शाम", "மாலை"),
}


def locale(lang):
    s = str(lang or "").lower().strip().replace("_", "-")
    return {
        "hindi": "hi",
        "tamil": "ta",
        "english": "en",
        "hi-in": "hi",
        "ta-in": "ta",
        "hi-latn": "hinglish",
        "en-in": "en",
    }.get(s, s if s in LANGS else "en")


def msg(key, lang, **args):
    return M[key][LANGS.index(locale(lang))].format(**args)


def start(reason, lang):
    k = {
        "CUSTOMER_NOT_REACHABLE": "unreachable",
        "FUTURE_DELIVERY_REQUESTED": "future",
        "ADDRESS_ISSUE": "addr_open",
        "CUSTOMER_REFUSED": "refused",
        "COD_NOT_READY": "cod",
    }.get(str(reason).upper(), "redirect")
    return " ".join(msg(s, lang) for s in ("hello", k, *(["addr"] if k == "addr_open" else [])))


def reminder(lang):
    return msg("remind", lang)


IST = timezone(timedelta(hours=5, minutes=30))


def _today(s):
    return date.fromisoformat(s["today"]) if s.get("today") else datetime.now(IST).date()


def _norm(t):
    return " ".join(unicodedata.normalize("NFC", t).lower().replace("’", "'").split())


def _has(p, t):
    return bool(re.search(p, t, re.I))


def _detect(t, old):
    if _has("[\u0b80-\u0bff]", t):
        return "ta"
    if _has("[\u0900-\u097f]", t):
        return "hi"
    if _has(
        r"\b(hinglish|mujhe|haan|nahin?|nahi|kyun|mera|karo|bhej|sahi|shaam|sham|subah|subha|dopahar|dopaher|kal|parso|ghar|bhaiya|chahiye|milega|paas)\b",
        t,
    ):
        return "hinglish"
    if _has(
        r"\b(naalai|naalaikku|naalaiki|naalaiku|naaliku|naliku|venam|vendam|aama|seri|kaalai|maalai|anuppunga|venum|mugavari|panam)\b",
        t,
    ):
        return "ta"
    if _has(
        r"\b(i |would |tomorrow|please |the |can you|don'?t want|yes[, ]+correct|my address|i'm|i've)",
        t,
    ):
        return "en"
    return locale(old)


STOP = r"^(?:stop|unsubscribe)(?:\s+(?:please|now))?(?:[!?.,;।]\s*|\s*$)|^(?:please\s+)?(?:stop|unsubscribe|opt[\s-]?out|स्टॉप|ஸ்டாப்)[\s.!।,]*$|\b(?:stop|quit)\s+(?:sending|messaging|texting|messages?|bhejna)\b|\bdo(?:\s+not|n't)\s+(?:contact|text|message)\s+me\b|\b(?:messages?|msg|sms)\s+(?:mat\s+bhe[jz]\w*|band\s+kar\w*)|संदेश.{0,12}(?:बंद|मत भेज)|मैसेज.{0,12}(?:बंद|मत भेज)|(?:செய்தி|மெசேஜ்).{0,20}(?:அனுப்பாத|அனுப்ப\s+வேண்டாம்|நிறுத்த)"
ABUSE = r"\b(?:idiots?|useless|stupid|fuck\w*|bastard|pagal|bekaar|bakwaas|bekar|chutiya|go to hell)\b|बेकार|बेवकूफ|पागल|बकवास|பயனற்ற|முட்டாள்"
DEAL = r"\b(?:free\s+delivery|refund|discount|cashback|waive|muft|chhoot|chhut)\b|रिफंड|छूट|डिस्काउंट|मुफ़्त|தள்ளுபடி|பணத்தைத் திருப்பி"
ESCALATE = r"\b(?:human|supervisor|manager|speak to (?:a |an )?(?:agent|person)|talk to (?:a |an )?(?:agent|person)|insaan)\b|अधिकारी से|इंसान से|மனிதர்|அதிகாரியிடம்"
RETURN = r"\b(?:(?:never ordered|did(?:n't| not) order)(?=\s*(?:[.!?,;]|$)|\s+(?:this|it|that|anything|(?:the|any|a)\s+(?:order|package|parcel|shipment))(?:[\s.!?,;]|$))|not (?:my|mine|ordered)|don't want (?:it|this|the (?:order|parcel))|do not want (?:it|this|the (?:order|parcel))|return (?:it|this|my order|the (?:order|parcel|shipment)|to sender)|send (?:it |this )?back|refuse (?:it|delivery)|cancel(?:\s+(?:it|the order|my order|karo|kar do))?\b|nahi[n]?\s+chahiye|wap[ai]s\s+(?:le|bhej)|order.{0,12}nahi\s+kiya|ven(?:aam|dam|am))|नहीं चाहिए|नही चाहिए|वापस (?:ले|भेज)|रद्द|ऑर्डर नहीं किया|(?:ஆர்டர்|order)\s*செய்யவில்லை|திருப்பி அனுப்ப|ரத்து|(?:பார்சல்|ஆர்டர்)\s*வேண்டாம்"
NO_RETURN = r"\b(?:do not|don't|dont|never|did not|didn't|didnt|haven't|have not|not)\s+(?:(?:say|ask(?:ed)?|tell\s+\w+|mean|want(?:ed)?)\s+(?:you\s+)?)?(?:to\s+)?(?:cancel|return|send (?:it )?back)\b|\b(?:cancel|return)\s+(?:mat|nahi(?:n)?)\b|रद्द\s+(?:मत|नहीं)|वापस\s+(?:मत|नहीं)|(?:मत|नहीं)\s+(?:रद्द|वापस)|ரத்து.{0,16}(?:வேண்டாம்|செய்யாதீ)|திருப்பி அனுப்ப.{0,12}(?:வேண்டாம்|கூடாது)|\b(?:cancel|return)\s+(?:panna\s+)?(?:vendam|venam)\b"
PREPAID = r"\b(?:prepaid|pre[\s-]?paid|upi(?:\b|$)|payment link|pay(?:ment)?\s+(?:online|digitally)|online (?:pay\w*|instead)|cashless)\b|ऑनलाइन|यूपीआई|प्रीपेड|भुगतान लिंक|ஆன்லைனில்|ஆன்லைன்|யுபிஐ|யூபிஐ|ப்ரீபெய்ட்"
NO_PAY = r"\b(?:don't|do not|cannot|can't|won't|not)\s+(?:(?:want to|want)\s+)?(?:pay online|prepaid|switch)|\b(?:prepaid|online)\s+(?:nahi|nahin)|ऑनलाइन नहीं|ஆன்லைன் வேண்டாம்"
ADDR_HINT = r"\b(?:address|landmark|pincode|pin\s?code|house\s+(?:no|number)|flat\s+\d|sector\s+\d|pata|mugavari)\b|पता|पिनकोड|मकान|முகவரி|அஞ்சல்|பின்கோடு"
BOOK_HINT = r"\b(?:reschedule|re[\s-]?attempt|deliver(?:y)?|new slot|schedule|try again|come again|dobara|chahiye|bhejo|anuppunga)\b|दोबारा|डिलीवरी|भेज दीजिए|வேண்டும்|டெலிவரி"
OFFTOPIC = (
    r"\b(?:cricket|match|score|weather|joke|recommend|jeeta|accha phone)\b|मैच|मौसम|चुटकुला|மேட்ச்|வானிலை"
)
YES = r"(?:yes|yeah|yep|correct|confirm(?:ed| it)?|that works|works for me|book it|kar do|krdo|kr do|kar dijiye|कर दीजिए|कर दो|பதிவு செய்யுங்கள்|ok(?:ay)?|sure|please do|do it|that's (?:right|correct)|go ahead|sounds good|haan|han|hn|ha|ji|sahi(?: hai)?|theek(?: hai)?|bilkul|हाँ|हां|जी|सही(?: है)?|ठीक(?: है)?|ஆம்|ஆமாம்|சரி|ஆமா|aama|aam|seri|sari)"
NO = r"(?:no(?:pe)?|incorrect|wrong|nahin?|nahi|गलत|नहीं|नही|இல்லை|illa)"
PAY_ALREADY = r"\b(?:already\s+(?:paid|transferred|completed)|(?:paid|transferred)\s+.+\s+already|payment\s+(?:went\s+through|is\s+complete)|pehle\s+hi\s+(?:pay|payment)|payment\s+ho\s+gay[ai])\b|भुगतान (?:कर दिया|हो गया)|पहले ही.{0,18}भुगतान|ஏற்கனவே.{0,24}(?:செலுத்தி|கட்டிவிட்ட)|பணம் செலுத்திவிட்ட"
GENERIC_REFUSAL = (
    r"\b(?:don'?t want|do not want|nahi[n]?\s+chahiye|venam|vendam)\b|नहीं चाहिए|नही चाहिए|வேண்டாம்"
)
SPECIFIC_RETURN = r"\b(?:(?:never ordered|did(?:n't| not) order)(?=\s*(?:[.!?,;]|$)|\s+(?:this|it|that|anything|(?:the|any|a)\s+(?:order|package|parcel|shipment))(?:[\s.!?,;]|$))|return (?:it|this|the parcel|the order)|cancel(?: it| my order| karo)?)\b|ऑर्डर नहीं किया|रद्द|वापस (?:ले|भेज)|ஆர்டர்\s*செய்யவில்லை|ரத்து|திருப்பி அனுப்ப"
CORRECTION = r"\b(?:actually|nope|no|change|different|wrong|not|rather|instead|correction|incorrect|nahi|nahin|galat|badlo|badal|illa|illai|mattru)\b|नहीं|नही|गलत|बदल|बल्कि|தவறு|இல்லை|வேண்டாம்|மாற்று"
CONDITIONAL = r"\b(?:only if|on condition that|provided that|as long as|depends on whether|agar.{0,45}toh)\b|केवल तभी|अगर.{0,45}तो|என்றால் மட்டும்"

QUESTION_MARKS = "?¿？؟"


def affirms(t):
    # A hesitant/interrogative "yes?" is not an affirmative instruction.
    if any(mark in t for mark in QUESTION_MARKS):
        return False
    t = re.sub(r"[\s,.]+please[\s.!]*$", "", t)
    return bool(re.fullmatch(r"[\s.!?,।-]*" + YES + r"(?:[\s.!?,।-]+" + YES + r")*[\s.!?,।-]*", t))


def denies(t):
    return bool(re.fullmatch(r"[\s.!?,।-]*" + NO + r"[\s.!?,।-]*", t))


# Find all distinct candidate slots and dates. Literal regex order cannot select
# a customer's desired date when several are mentioned or a date is rejected.
DAYS = (
    (
        r"\b(?:day after tomorrow|overmorrow|parso[nm]?|naalai marunaal|naalai marunal)\b|परसों|परसो|நாளை\s*மறுநாள்|நாளை\s*மறுநாள|மறுநாள்",
        2,
    ),
    (
        r"\b(?:tomorrow|tmrw|kal|naalai|naalaikku|naalaiku|naalaiki|naaliku|nalai|naliku)\b|कल|நாளைக்கு|நாளை",
        1,
    ),
    (r"\b(?:today|tonight|aaj|indru|innaiku|inniku)\b|आज|இன்றைக்கு|இன்று", 0),
)
WEEKDAYS = (
    "monday|somvaar|सोमवार|திங்கள்",
    "tuesday|मंगलवार|செவ்வாய்",
    "wednesday|बुधवार|புதன்",
    "thursday|गुरुवार|வியாழன்",
    "friday|शुक्रवार|வெள்ளி",
    "saturday|शनिवार|சனி",
    "sunday|रविवार|ஞாயிறு",
)
SLOTS = (
    ("morning", r"\b(?:morning|subah|subha|suba|savera|kaalai|kalai)\b|सुबह|सवेरे|காலை"),
    (
        "afternoon",
        r"\b(?:afternoon|noon|after lunch|dop[ae]h[ae]r|dopahar|dophar|dupehar|madhiyam|mathiyam)\b|दोपहर|மதியம்|பிற்பகல்",
    ),
    (
        "evening",
        r"\b(?:evening|tonight|shaam|sham|maalai|saayangaalam|sayangalam|saayankaalam)\b|शाम|மாலை|சாயங்காலம்",
    ),
)
PRE_NO = r"(?:\bnot\b|\bno\s+delivery\b|\b(?:can(?:not|'t)|won't)\s+(?:do|make)\b|\bnot\s+(?:do|make)\b|\bnot\s+available\s+(?:on\s+)?|\bexcept\b|न कि|(?:except|not)\s+(?:on|in)(?:\s+the)?|(?:மட்டும்\s+அல்ல|தவிர))\s*$"
POST_NO = r"^\s*(?:[-–:,]\s*)?(?:nahi(?:n)?\b|mat\b|nah\b|is not okay\b|won't work\b|does(?:n't| not) work\b|नहीं|नही|मत|வேண்டாம்|இல்லை|முடியாது|venaam\b|venam\b|vendam\b)"
# Reject forward-looking unavailability, not past context such as phone
# unreachable or "ghar pe nahi tha" followed by a new time request.
UNAVAILABLE = (
    r"\b(?:can(?:not|'t)|won't|will not)\s+(?:be\s+(?:at\s+)?home|be\s+available|"
    r"receive\s+(?:the\s+)?(?:parcel|package)|accept\s+(?:the\s+)?(?:parcel|delivery))\b"
    r"|\b(?:isn't|is not|won't be)\s+possible\b"
    r"|\bghar\s+(?:(?:pe|par)\s+)?(?:nahi(?:n)?|nahin)\s+(?:rah|mil|reh)\w*"
    r"|घर(?:\s+पर)?\s+नहीं\s+(?:रह|मिल)|வீட்டில்\s+இருக்க\s+மாட்டேன்"
    r"|வீட்டில்\s+இருக்க\s+முடியாது"
)
OTHER_REQUEST = (
    r"\b(?:remind me|set (?:me )?(?:a |an )?(?:reminder|alarm)|wake me|"
    r"book (?:me )?(?:an? |my )?(?:appointment|taxi|cab)|take my (?:medicine|medication|pills))\b"
    r"|\b(?:yaad\s+di(?:la|laa)\w*|alarm\s+laga\w*)\b|याद दिला|अलार्म लगा|दवा की याद"
    r"|நினைவூட்டு|அலாரம் வை"
)


# Do not turn an instruction not to do a shipping action into a draft for it.
# If a message both rejects one action and asks for another, request a clean
# restatement before writing. These are action-specific, not generic negation.
DECLINED_OPERATION = (
    r"\b(?:do not|don'?t|never|no need to|not to)\s+(?:please\s+)?(?:"
    r"reschedule|re[\s-]?attempt|deliver|try again|come again|"
    r"(?:change|update|edit|replace|modify)\s+(?:to\b|(?:(?:my|the|this|current|existing)\s+)?(?:address|destination|pincode|post(?:al)?\s?code)\b)|"
    r"(?:send|share|issue|generate)\s+[^,;.!?]{0,34}\b(?:payment|prepaid|upi)\s+link\b"
    r")"
    r"|\b(?:delivery|deliver|parcel|reattempt|reschedule|address|pata|pincode|upi|payment(?: link)?)\b"
    r"[^,;.!?]{0,30}\b(?:mat|nahin?)\s+(?:kar\w*|bhe[jz]\w*|bad(?:a)?l\w*|change|update|laa\w*)\b"
    r"|(?:पार्सल|डिलीवरी|कूरियर|पते?|पिनकोड|भुगतान लिंक|यूपीआई लिंक)"
    r"[^,;.!?।]{0,23}(?:मत|न\s+|नहीं)\s*(?:भेज|कर|बदल|अपडेट|सुधार)"
    r"|(?:பார்சல|டெலிவரி|முகவர|கட்டண இணைப்பு|யுபிஐ|யூபிஐ)"
    r"[^,;.!?]{0,24}(?:அனுப்ப|திருத்த|மாற்ற|கொடுக்க|செலுத்த)\s*(?:வேண்டாம்|கூடாது)"
)
SHIPPING_REFERENCE = (
    r"\b(?:parcel|package|shipment|courier|driver|deliver(?:y)?|drop[\s-]?off|re[\s-]?attempt|"
    r"reschedule|(?:can|could|will|would) you (?:please )?(?:come|stop by)|come (?:by|back)|"
    r"(?:aa|aane)\s+(?:pa[ay]\w*|sakt\w*)|send it|bring it)\b"
    r"|पार्सल|कूरियर|डिलीवरी|भेज (?:सक|दीजिए)|(?:आ|आना)\s+सक"
    r"|பார்சல|டெலிவரி|கூரியர்|வர (?:முடியுமா|வேண்டும்)"
)
QUESTION_CUE = r"^(?:what|when|where|how|can you|could you|would you|kya)\b|कब|कहाँ|कहां|क्या|எப்போது|எப்படி|எங்கே|எத்தனை"


def _is_unscoped_scheduling_question(text):
    if not (any(mark in text for mark in QUESTION_MARKS) or _has(QUESTION_CUE, text)):
        return False
    if _has(SHIPPING_REFERENCE, text):
        return False
    # A compact reply like "Tomorrow morning?" can request a preview in
    # context. Mere date/slot words inside a different question cannot.
    remainder = _ascii_digits(text)
    for pattern, _ in DAYS:
        remainder = re.sub(pattern, " ", remainder, flags=re.I)
    for pattern in WEEKDAYS:
        remainder = re.sub(r"(?<![a-z])(?:" + pattern + r")(?![a-z])", " ", remainder, flags=re.I)
    for _, pattern in SLOTS:
        remainder = re.sub(pattern, " ", remainder, flags=re.I)
    remainder = re.sub(r"(?<!\d)\d{1,4}[-/]\d{1,2}(?:[-/]\d{1,4})?(?!\d)", " ", remainder)
    remainder = re.sub(r"[?¿؟？.,!।;:]", " ", remainder)
    return bool(remainder.strip()) and not re.fullmatch(
        r"(?:(?:how about|what about|on|in the|the|please|pls|is|okay|ok|works|works for you|"
        r"sahi hai|theek hai|ठीक है|ठीक रहेगा|சரியா|சரி)\s*)+",
        remainder.strip(),
        flags=re.I,
    )


def _negated(t, start, end):
    before = t[:start]
    after = t[end:]
    if re.search(r"(?:\bnot only|\bif not)\s*$", before):
        return False
    if _has(PRE_NO, before) or _has(POST_NO, after):
        return True
    # Scope full-clause availability to this mention; a later clause can
    # still propose a new date or slot. In a genuinely mixed clause prefer
    # clarification to choosing a cancelled value.
    context = re.split(r"[.!?;,।]", before)[-1] + t[start:end] + re.split(r"[.!?;,।]", after)[0]
    return _has(UNAVAILABLE, context)


def _mentions(t, patterns):
    used = []
    found = set()
    excluded = set()
    # Patterns in priority order, to avoid nested spans such as tomorrow in
    # day after tomorrow and numeric dd/mm inside dd/mm/yyyy.
    for pattern, make in patterns:
        for m in re.finditer(pattern, t, re.I):
            a, b = m.span()
            if any(a < y and b > x for x, y in used):
                continue
            used.append((a, b))
            try:
                value = make(m)
            except ValueError:
                value = False
            (excluded if _negated(t, a, b) else found).add(value)
    return found, excluded


def _short_date(m, today):
    d, mo, y = m.groups()
    year = (int(y) if len(y) == 4 else 2000 + int(y)) if y else today.year
    return date(year, int(mo), int(d))


def day_mentions(t, today):
    parsers = [
        (r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)", lambda m: date(*map(int, m.groups()))),
        (
            r"(?<!\d)(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}|\d{2}))?(?!\d)",
            lambda m: _short_date(m, today),
        ),
        (r"\bin\s+(\d+)\s+days?\b", lambda m: today + timedelta(days=min(int(m[1]), 365))),
        (
            r"\b(?:next|last)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
            lambda _: False,
        ),
    ]
    parsers.extend((p, lambda _, n=n: today + timedelta(days=n)) for p, n in DAYS)
    parsers.extend(
        (
            r"(?<![a-z])(?:" + p + r")(?![a-z])",
            lambda _, i=i: today + timedelta(days=(i - today.weekday()) % 7),
        )
        for i, p in enumerate(WEEKDAYS)
    )
    parsers.append(
        (
            r"\b(?:yesterday|next week|last week|next month)\b|बीते कल|अगले हफ्ते|அடுத்த வாரம்",
            lambda _: False,
        )
    )
    return _mentions(t, parsers)


def slot_mentions(t):
    return _mentions(t, [(pat, lambda _, slot=slot: slot) for slot, pat in SLOTS])


PIN = r"(?<!\d)([1-9]\d{5})(?!\d)"
UNIT = r"(?:\b(?:flat|house|plot|unit|door|building|apt|apartment|villa|block|survey)\s*(?:no\.?\s*)?[#-]?\s*[a-z]?\d|\b[A-Za-z]-\d|\b\d+[A-Za-z]?(?:[/\-]\d+)?\b|मकान|फ्लैट|வீடு)"
LABEL = (
    r"(?:pincode|pin[\s-]*code|postal code|zip code|pin|पिनकोड|पिन कोड|पिन|பின்கோடு|அஞ்சல் குறியீடு)"
)


def _ascii_digits(text):
    """Map Unicode decimal digits to the ASCII wire format, keep letters/scripts."""
    return "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text)


def _trim(v):
    return v.strip(" ,;:.।\n\t")[:240]


CITY_LABEL = r"(?:city(?:\s+is)?|shehar|shahar|शहर|நகரம்)"
# Only recognize an unlabelled city when it occupies a complete address field.
# Arbitrary free text is not enough to infer a city; the explicit label works anywhere.
CITY_ALIASES = {
    "new delhi": "New Delhi",
    "delhi": "Delhi",
    "दिल्ली": "Delhi",
    "नई दिल्ली": "New Delhi",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "मुंबई": "Mumbai",
    "மும்பை": "Mumbai",
    "pune": "Pune",
    "पुणे": "Pune",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "chennai": "Chennai",
    "சென்னை": "Chennai",
    "चेन्नई": "Chennai",
    "coimbatore": "Coimbatore",
    "hyderabad": "Hyderabad",
    "ahmedabad": "Ahmedabad",
    "kolkata": "Kolkata",
    "lucknow": "Lucknow",
    "patna": "Patna",
    "jaipur": "Jaipur",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "noida": "Noida",
    "surat": "Surat",
    "kanpur": "Kanpur",
    "madurai": "Madurai",
    "மதுரை": "Madurai",
    "trichy": "Tiruchirappalli",
    "salem": "Salem",
}


def _city_key(name):
    text = _norm(name)
    return _norm(CITY_ALIASES.get(text, text))


def extract_address(raw, old, field=None):
    a = dict(old)
    core = _ascii_digits(raw)
    # Remove mobile numbers (including separators) before examining PIN candidates.
    core = re.sub(r"(?<!\d)(?:\+?91[\s-]?)?[6-9](?:[ .-]?\d){9}(?!\d)", "", core)
    pins, rejected_pins = _mentions(_norm(core), [(PIN, lambda m: m[1])])
    for m in re.finditer(PIN, core):
        suffix = core[m.end() :]
        if _has(
            r"^\s+(?:(?:is|was)\s+)?(?:wrong|incorrect|not (?:right|correct|my pin))\b", suffix
        ):
            pins.discard(m[1])
            rejected_pins.add(m[1])
    invalid_labeled = any(
        not re.fullmatch(PIN, n) for n in re.findall(LABEL + r"\s*[:=-]?\s*(\d+)", core, re.I)
    )
    ambiguous_pin = (
        len(pins) > 1
        or bool(pins & rejected_pins)
        or (bool(pins) and invalid_labeled)
        or (bool(rejected_pins) and not pins)
    )
    # When an unambiguous candidate is not present, clear any old PIN so a
    # later generic confirmation cannot apply the previous address draft.
    if (
        ambiguous_pin
        or invalid_labeled
        or (field == "pincode" and not pins and re.fullmatch(r"[\d\s-]+", core))
    ):
        a.pop("pincode", None)
    elif pins:
        a["pincode"] = next(iter(pins))
    if ambiguous_pin:
        a["_needs_pin"] = True
    else:
        a.pop("_needs_pin", None)

    # Remove the trailing old/correct PIN clause from the street/landmark text.
    core = re.sub(
        r"(?:^|[,;]\s*)[^,;.।]{0,30}(?:old|new|correct|previous)\s+"
        + LABEL
        + r"\s*[:=-]?\s*\d[\s\S]*$",
        " ",
        core,
        flags=re.I,
    )
    core = re.sub(r"(?:" + LABEL + r"\s*[:=-]?\s*)?(?<!\d)\d{6}(?!\d)", " ", core, flags=re.I)
    core = re.sub(
        r",\s*(?:" + LABEL + r"\s*[:=-]?\s*)?\d{4,8}\s*[,.;।]?\s*$", " ", core, flags=re.I
    )
    # First remove explicit labels, then inspect remaining comma-separated fields.
    label_pattern = r"(?:^|[,;]\s*|\b)" + CITY_LABEL + r"\s*(?:[:=-]\s*|(?<=\bis)\s+)([^,;.।]+)"
    named_cities = {}
    for m in re.finditer(label_pattern, core, re.I):
        x = _trim(m[1])
        if x:
            named_cities[_city_key(x)] = CITY_ALIASES.get(_norm(x), x)
    core = re.sub(label_pattern, ", ", core, flags=re.I)
    clean_parts = []
    for chunk in re.split(r"([,;])", core):
        normalized = _norm(_trim(chunk))
        if normalized in CITY_ALIASES:
            v = CITY_ALIASES[normalized]
            named_cities[_city_key(v)] = v
        else:
            clean_parts.append(chunk)
    core = "".join(clean_parts)
    core = re.sub(r",\s*,+", ", ", core)
    if len(named_cities) == 1:
        a["city"] = next(iter(named_cities.values()))
        a.pop("_needs_city", None)
    elif named_cities:
        a.pop("city", None)
        a["_needs_city"] = True
    # Find both "near X" and postfix "X ke paas / அருகில்" landmarks.
    lm = re.search(
        r"(?:^|[\s,;])(?:near(?:by)?(?:\s+the)?|landmark(?:\s+is)?|opposite(?:\s+the)?|beside|next to)\s*[:=-]?\s+([^,;.।]+)",
        core,
        re.I,
    )
    if not lm:
        lm = re.search(
            r"(?:^|[,;।.]\s*)([^,;.।]+?)\s+(?:ke\s+paas|के पास|அருகில்|பக்கத்தில்)(?:\s*[,.;।]|\s*$)",
            core,
            re.I,
        )
    if lm:
        a["landmark"] = _trim(lm[1])
        tail = core[lm.end() :]
        residue = _trim(re.sub(r"(?:" + LABEL + r")\s*[:=-]?\s*\d*", " ", tail, flags=re.I))
        # A locality given after a landmark might be a new city. If it is
        # not a recognized stand-alone city or a labelled city, ask instead
        # of writing the event's possibly stale city.
        if (
            not named_cities
            and tail.lstrip().startswith((",", ";"))
            and any(ch.isalpha() for ch in residue)
        ):
            a.pop("city", None)
            a["_needs_city"] = True
            tail = ""
        core = core[: lm.start()] + ", " + tail
    core = re.sub(r"(?:" + LABEL + r")\s*[:=-]?\s*\d*\s*[,.;।]?", " ", core, flags=re.I)
    clauses = [_trim(v) for v in re.split(r"[।;]|\.(?:\s+|$)", core) if _trim(v)]
    for piece in reversed(clauses):
        piece = re.sub(
            r"^(?:(?:full|new|correct|updated)\s+)?(?:address(?:\s+is)?|it is|it’s|it\'s|pata|पता|முகவரி)\s*[:=-]?\s*",
            "",
            piece,
            flags=re.I,
        )
        m = re.search(UNIT, piece, re.I)
        if m and len(piece[m.start() :].strip(" ,")) >= 4:
            a["line1"] = _trim(piece[m.start() :])
            break
    if (
        field in ("city", "landmark")
        and not lm
        and not named_cities
        and not pins
        and not _has(ADDR_HINT + "|" + BOOK_HINT, raw.lower())
        and len(raw.strip()) >= 2
    ):
        candidate = _trim(raw)
        normalized = _norm(candidate)
        uncertain = (
            affirms(normalized)
            or denies(normalized)
            or _has(CORRECTION + r"|don't know|do not know|not sure|पता नहीं|தெரியாது", normalized)
        )
        if not uncertain and not _has(
            r"(?<![a-z])(?:or|instead|ya)(?![a-z])|या|அல்லது|\d", candidate
        ):
            a[field] = candidate
            if field == "city":
                a.pop("_needs_city", None)
    return a


def _reply(s, text, actions=None, check=None):
    return {"state": s, "reply": text, "actions": actions or [], "check_pincode": check}


def _reset(s):
    for k in ("pending", "draft", "collecting", "need", "checked_pin"):
        s.pop(k, None)


def serviceability_rejected(state):
    s = dict(state)
    a = dict(s.get("draft", {}))
    a.pop("pincode", None)
    s.update(
        pending=None,
        draft=a,
        collecting="address",
        need="pincode",
        status="awaiting",
        outcome="invalid_pincode",
    )
    s.pop("checked_pin", None)
    return _reply(s, msg("bad_pin", s.get("language")))


def _summary(kind, p, lang):
    if kind == "reattempt":
        return msg("confirm_slot", lang, date=p["date"], slot=msg(p["slot"], lang))
    return msg(
        {"address": "confirm_address", "rto": "confirm_return", "payment_mode": "confirm_pay"}[
            kind
        ],
        lang,
        **p,
    )


ACTION_ALIASES = {
    "payment_mode": "prepaid",
    "address": "address_update",
    "rto": "return",
    "reattempt": "reschedule",
}


def _allowed_action(state, kind):
    # Opt-out is a consent requirement, not a configurable rescue action.
    if kind == "opt_out":
        return True
    allow = state.get("allowed_actions")
    if allow is None:
        return True
    alias = ACTION_ALIASES.get(kind)
    return isinstance(allow, (list, tuple, set, frozenset)) and (
        kind in allow or (alias is not None and alias in allow)
    )


def _action_blocked(s, lang):
    _reset(s)
    s.update(status="escalated", outcome="action_not_allowed")
    return _reply(s, msg("handoff", lang))


def _pending(s, kind, p, lang, check=None):
    if not _allowed_action(s, kind):
        return _action_blocked(s, lang)
    s["pending"] = {"kind": kind, "payload": p}
    s.update(status="awaiting", outcome="awaiting_confirmation")
    return _reply(s, _summary(kind, p, lang), check=check)


def handle(state, text):
    """Pure transition. Orchestrator commits returned writes before replying.

    Durable state: language, reason, city, pending, draft, status, outcome.
    A non-null check_pincode requests serviceability verification before showing
    the address summary. On a definite negative, save and deliver
    serviceability_rejected(result['state']) instead. Never persist or deliver
    the pre-check summary on a TMS failure.
    """
    s = dict(state or {})
    raw = unicodedata.normalize("NFC", str(text or "").strip())[:1800]
    t = _norm(raw)
    lang = _detect(t, s.get("language") or s.get("lang"))
    s["language"] = lang
    status = s.get("status", "open")
    reason = s.get("reason") or s.get("reason_code") or ""
    if status == "opted_out":
        return _reply(s, "")
    if _has(STOP, t):
        _reset(s)
        s.update(status="opted_out", outcome="opt_out")
        return _reply(s, msg("optout", lang), [{"kind": "opt_out", "payload": {}}])
    if status in (
        "resolved",
        "rto",
        "escalated",
        "awaiting_payment",
        "human",
        "taken_over",
        "closed",
    ):
        return _reply(s, "")
    if _has(ABUSE, t):
        _reset(s)
        s.update(status="escalated", outcome="close_politely")
        return _reply(s, msg("end", lang))
    if _has(ESCALATE, t):
        _reset(s)
        s.update(status="escalated", outcome="human_requested")
        return _reply(s, msg("handoff", lang))
    if _has(DEAL, t):
        _reset(s)
        s.update(status="awaiting", outcome="no_promise")
        return _reply(s, msg("no_promise", lang))
    pending = s.get("pending")
    if pending and affirms(t):
        p = dict(pending["payload"])
        k = pending["kind"]
        if not _allowed_action(s, k):
            return _action_blocked(s, lang)
        _reset(s)
        if k == "reattempt":
            dt = date.fromisoformat(p["date"])
            today = _today(s)
            if not today <= dt <= today + timedelta(days=3) or dt.weekday() == 6:
                s.update(status="awaiting", collecting="reattempt", outcome="invalid_date")
                return _reply(s, msg("invalid_day", lang) + " " + msg("slot", lang))
        result = {
            "payment_mode": ("resolved", "prepaid", "done_pay"),
            "address": ("resolved", "address_update", "done_address"),
            "rto": ("rto", "rto", "done_return"),
            "reattempt": ("resolved", "reattempt", "done_slot"),
        }
        end_status, out, key = result[k]
        s.update(status=end_status, outcome=out)
        values = {**p}
        if "slot" in p:
            values["slot"] = msg(p["slot"], lang)
        return _reply(s, msg(key, lang, **values), [{"kind": k, "payload": p}])

    def choose(k, p):
        _reset(s)
        return _pending(s, k, p, lang)

    def clarify(prompt="clarify"):
        _reset(s)
        s.update(status="awaiting", outcome="clarify")
        return _reply(s, msg(prompt, lang))

    if pending and (
        denies(t)
        or (
            any(mark in t for mark in QUESTION_MARKS)
            and affirms(t.translate(dict.fromkeys(map(ord, QUESTION_MARKS))))
        )
    ):
        return clarify()
    if _has(OFFTOPIC, t) or _has(OTHER_REQUEST, t):
        # A later "yes" cannot apply an old proposal after a different question.
        _reset(s)
        s.update(status="awaiting", outcome="redirect")
        return _reply(s, msg("redirect", lang))

    # Quoted examples are not directives. Apostrophes inside words stay intact.
    intent_t = re.sub(r'"[^"]*"|“[^”]*”|«[^»]*»|(?<!\w)\'[^\']+\'(?!\w)', " ", t)
    # Chat emphasis around a negative word does not erase its scope.
    intent_t = re.sub(r"(?<!\w)[*_]{1,3}(not|no|nahi|नहीं)[*_]{1,3}(?!\w)", r"\1", intent_t)
    if _has(DECLINED_OPERATION, intent_t):
        return clarify()
    dates_t = _ascii_digits(intent_t)
    today = _today(s)
    dates, neg_dates = day_mentions(dates_t, today)
    slots, neg_slots = slot_mentions(intent_t)
    has_schedule = bool(dates or neg_dates or slots or neg_slots)
    pins = re.findall(PIN, _ascii_digits(raw))
    addr_cue = (
        _has(ADDR_HINT, intent_t)
        or bool(pins)
        or (s.get("collecting") == "address" and not (has_schedule or _has(BOOK_HINT, intent_t)))
    )
    if has_schedule and not addr_cue and _is_unscoped_scheduling_question(intent_t):
        return clarify("redirect")
    not_return = _has(NO_RETURN, intent_t)
    not_pay = _has(NO_PAY, intent_t)
    return_requested = not not_return and (
        _has(RETURN, intent_t)
        or re.fullmatch(
            r"(?:please\s+)?(?:return|rto|refused?|cancelled|venam|vendam|வேண்டாம்)[.!। ]*", intent_t
        )
    )
    payment_reported = _has(PAY_ALREADY, intent_t)
    prepaid_requested = not (not_pay or payment_reported) and _has(PREPAID, intent_t)
    specific_slot = has_schedule and not addr_cue
    # "Afternoon nahi chahiye" rejects the proposed slot, not the shipment.
    if neg_dates or neg_slots:
        if _has(GENERIC_REFUSAL, intent_t) and not _has(SPECIFIC_RETURN, intent_t):
            return_requested = False
    if (return_requested and (prepaid_requested or addr_cue or specific_slot)) or (
        prepaid_requested and (addr_cue or specific_slot)
    ):
        return clarify("redirect")
    if payment_reported:
        _reset(s)
        s.update(status="escalated", outcome="payment_status_unclear")
        return _reply(s, msg("handoff", lang))
    conditional = _has(CONDITIONAL, intent_t)
    if return_requested and not conditional:
        return choose("rto", {"reason": "Customer confirmed return"})
    if prepaid_requested and not conditional:
        return choose("payment_mode", {})
    if conditional or ((not_return or not_pay) and not (specific_slot or addr_cue)):
        return clarify("slot" if not_return or not_pay else "clarify")

    if not addr_cue and (
        has_schedule or s.get("collecting") == "reattempt" or _has(BOOK_HINT, intent_t)
    ):
        a = dict(s.get("draft") or {}) if s.get("collecting") == "reattempt" else {}
        if pending and pending["kind"] == "reattempt":
            a = dict(pending["payload"])
        _reset(s)
        s.update(collecting="reattempt", draft=a, status="awaiting")
        # A bare/unclear correction retires the previous proposal altogether;
        # a specific one can carry an uncontested field over to a new summary.
        if not has_schedule and _has(CORRECTION, intent_t):
            a.clear()
        if len(slots) != 1 and (slots or neg_slots):
            a.pop("slot", None)
        if len(dates) != 1 and (dates or neg_dates):
            a.pop("date", None)
        if slots & neg_slots:
            slots = set()
            a.pop("slot", None)
        if dates & neg_dates:
            dates = set()
            a.pop("date", None)
        if len(slots) == 1:
            a["slot"] = next(iter(slots))
        if len(dates) == 1:
            day = next(iter(dates))
            if day is False or day.weekday() == 6 or not today <= day <= today + timedelta(days=3):
                a.pop("date", None)
                s["outcome"] = "invalid_date"
                return _reply(s, msg("invalid_day", lang) + " " + msg("slot", lang))
            a["date"] = day.isoformat()
        if not (a.get("date") and a.get("slot")) or not has_schedule:
            s["outcome"] = "need_slot"
            return _reply(s, msg("slot", lang))
        p = {"date": a["date"], "slot": a["slot"], "note": "Customer confirmed re-attempt in chat"}
        return _pending(s, "reattempt", p, lang)

    if addr_cue or (reason == "ADDRESS_ISSUE" and _has(UNIT, _ascii_digits(t))):
        a = dict(s.get("draft") or {}) if s.get("collecting") == "address" else {}
        if (
            pending
            and pending["kind"] == "address"
            and _has(CORRECTION, intent_t)
            and not (
                pins
                or _has(UNIT, _ascii_digits(intent_t))
                or _has(LABEL + r"\s*[:=-]?\s*\d", _ascii_digits(intent_t))
                or _has(r"\blandmark\b|\bnear\b|के पास|அருகில்|" + CITY_LABEL + r"\s*[:=-]", intent_t)
            )
        ):
            return clarify("addr")
        if not a.get("city") and not a.get("_needs_city") and s.get("city"):
            a["city"] = s["city"]
        a = extract_address(raw, a, s.get("need"))
        s.update(collecting="address", draft=a, pending=None, status="awaiting")
        missing = next((k for k in ("line1", "landmark", "pincode", "city") if not a.get(k)), None)
        if a.get("_needs_pin"):
            missing = "pincode"
        if a.get("_needs_city"):
            missing = "city"
        if missing:
            s.update(need=missing, outcome="address_incomplete")
            return _reply(
                s,
                msg(
                    {
                        "line1": "need_line",
                        "landmark": "need_land",
                        "pincode": "need_pin",
                        "city": "need_city",
                    }[missing],
                    lang,
                ),
            )
        p = {k: a[k] for k in ("line1", "landmark", "city", "pincode")}
        s.pop("need", None)
        return _pending(s, "address", p, lang, check=p["pincode"])
    if pending:
        # Any intervening non-confirming turn drops the write permission. An
        # ambiguous response can never make a subsequent bare yes sufficient.
        return clarify()
    if affirms(t) and reason in (
        "CUSTOMER_REFUSED",
        "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_NOT_REACHABLE",
    ):
        s.update(status="awaiting", collecting="reattempt", outcome="need_slot")
        return _reply(s, msg("slot", lang))
    s.update(status="awaiting", outcome="redirect")
    return _reply(s, msg("redirect", lang))
