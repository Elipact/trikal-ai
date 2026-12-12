"""Hinglish and Hindi for the Matching, Vastu and Numerology results (same approach as report_i18n)."""
from __future__ import annotations

import re

from services.report_i18n import NAMES_HI, PATTERNS, PHRASES, _names_hi, t

PHRASES.update({
    # Matching: what each koota looks at
    "temperament and outlook, by the Moon sign's varna": ("swabhav aur nazariya, Chandra rashi ke varna se", "स्वभाव और नज़रिया, चंद्र राशि के वर्ण से"),
    "mutual attraction and influence between the two Moon signs": ("dono Chandra rashiyon ka aapsi aakarshan aur prabhav", "दोनों चंद्र राशियों का आपसी आकर्षण और प्रभाव"),
    "the birth stars counted from each other: wellbeing in the tradition's terms": ("ek-doosre se gine janm nakshatra: parampara mein kushalta", "एक-दूसरे से गिने जन्म नक्षत्र: परंपरा में कुशलता"),
    "the nakshatra animal pairs: physical and instinctive compatibility in the tradition's terms": ("nakshatra ke jaanwar-jode: parampara mein shaaririk aur sahaj mel", "नक्षत्र के जानवर-जोड़े: परंपरा में शारीरिक और सहज मेल"),
    "friendship of the two Moon-sign lords: mental wavelength": ("dono Chandra-rashi swamiyon ki mitrata: mann ka mel", "दोनों चंद्र-राशि स्वामियों की मित्रता: मन का मेल"),
    "temperament group of the birth stars (Deva, Manushya, Rakshasa)": ("janm nakshatra ka swabhav-varg (Deva, Manushya, Rakshasa)", "जन्म नक्षत्र का स्वभाव-वर्ग (देव, मनुष्य, राक्षस)"),
    "the distance between the two Moon signs: the tradition links it to family welfare": ("dono Chandra rashiyon ki doori: parampara ise parivaar ki bhalaai se jodti hai", "दोनों चंद्र राशियों की दूरी: परंपरा इसे परिवार की भलाई से जोड़ती है"),
    "the nadi of the birth stars: the tradition gives it the most weight": ("janm nakshatra ki nadi: parampara ise sabse zyada mahatva deti hai", "जन्म नक्षत्र की नाड़ी: परंपरा इसे सबसे ज़्यादा महत्व देती है"),
    "neither sign is vashya to the other": ("koi rashi doosri ke vash mein nahi", "कोई राशि दूसरी के वश में नहीं"),
    "Exceptions that cancel Nadi or Bhakoot dosha (for example the same rashi lord)": ("Nadi ya Bhakoot dosha kaatne wale apvaad (jaise ek hi rashi swami)", "नाड़ी या भकूट दोष काटने वाले अपवाद (जैसे एक ही राशि स्वामी)"),
    "Mangal Dosha of each chart (see each Kundali)": ("dono ka Mangal Dosha (apni-apni Kundali dekhiye)", "दोनों का मंगल दोष (अपनी-अपनी कुंडली देखिए)"),
    "same sign": ("ek hi rashi", "एक ही राशि"), "same lord": ("ek hi rashi-swami", "एक ही राशि-स्वामी"),
    "mutual": ("dono ek-doosre ke vash mein", "दोनों एक-दूसरे के वश में"), "one-sided": ("ek taraf vash", "एक तरफ़ वश"),
    "favourable": ("shubh", "शुभ"), "unfavourable": ("ashubh", "अशुभ"), "friend": ("mitra", "मित्र"), "enemy": ("shatru", "शत्रु"), "neutral": ("sam", "सम"),
    "Dashakoota (South Indian) matching": ("Dashakoota (Dakshin Bharatiya) milan", "दशकूट (दक्षिण भारतीय) मिलान"),
    # Vastu
    "Put the hob where you face east while cooking if you can, near a window or an exhaust fan; cross-ventilation clears heat and smoke.": (
        "Ho sake to chulha aisa rakhiye ki pakaate samay mukh poorv ki or ho, khidki ya exhaust ke paas; aar-paar hawa garmi aur dhuan nikaalti hai.",
        "हो सके तो चूल्हा ऐसा रखिए कि पकाते समय मुख पूर्व की ओर हो, खिड़की या एग्ज़ॉस्ट के पास; आर-पार हवा गर्मी और धुआँ निकालती है।"),
    "Keep the door closed and an exhaust fan running; a window on an outside wall keeps the room dry.": (
        "Darwaza band aur exhaust chalu rakhiye; bahar ki deewar par khidki kamra sookha rakhti hai.", "दरवाज़ा बंद और एग्ज़ॉस्ट चालू रखिए; बाहर की दीवार पर खिड़की कमरा सूखा रखती है।"),
    "An outside window or an exhaust fan prevents damp and mould.": ("Bahar ki khidki ya exhaust seelan aur phaphoond rokta hai.", "बाहर की खिड़की या एग्ज़ॉस्ट सीलन और फफूँद रोकता है।"),
    "Thick walls on the south and west keep the room cooler in the afternoon in most of India.": (
        "Dakshin aur paschim ki moti deewarein Bharat ke zyadatar hisson mein dopahar ko kamra thanda rakhti hain.", "दक्षिण और पश्चिम की मोटी दीवारें भारत के ज़्यादातर हिस्सों में दोपहर को कमरा ठंडा रखती हैं।"),
    "Darkness and a quiet wall matter most for sleep; keep screens out of reach of the bed.": (
        "Neend ke liye andhera aur shaant deewar sabse zaroori; screen bistar se door rakhiye.", "नींद के लिए अँधेरा और शांत दीवार सबसे ज़रूरी; स्क्रीन बिस्तर से दूर रखिए।"),
    "Morning light from the east or north light is steady and glare-free for reading.": (
        "Poorv ki subah ki roshni ya uttar ki roshni padhaai ke liye sthir aur bina chamak ki hoti hai.", "पूर्व की सुबह की रोशनी या उत्तर की रोशनी पढ़ाई के लिए स्थिर और बिना चमक की होती है।"),
    "A clean, quiet corner with daylight; avoid sharing a wall with a toilet.": (
        "Saaf, shaant kona jahan din ki roshni aaye; shauchalay ke saath saanjhi deewar se bachiye.", "साफ़, शांत कोना जहाँ दिन की रोशनी आए; शौचालय के साथ साझी दीवार से बचिए।"),
    "Place desks at right angles to windows to avoid glare on screens; keep walkways at least 90 cm wide.": (
        "Screen par chamak se bachne ke liye mez khidki se samkon par rakhiye; raasta kam se kam 90 cm chauda rakhiye.", "स्क्रीन पर चमक से बचने के लिए मेज़ खिड़की से समकोण पर रखिए; रास्ता कम से कम 90 सेमी चौड़ा रखिए।"),
    "North and east windows give daylight without harsh afternoon heat.": ("Uttar aur poorv ki khidkiyan dopahar ki tez garmi ke bina roshni deti hain.", "उत्तर और पूर्व की खिड़कियाँ दोपहर की तेज़ गर्मी के बिना रोशनी देती हैं।"),
    "Good lighting and a clear, uncluttered path at the door.": ("Darwaze par achhi roshni aur saaf, khula raasta.", "दरवाज़े पर अच्छी रोशनी और साफ़, खुला रास्ता।"),
    "Equipment needs cooling and airflow; avoid rooms that take the afternoon sun.": ("Machinon ko thandak aur hawa chahiye; dopahar ki dhoop wale kamre se bachiye.", "मशीनों को ठंडक और हवा चाहिए; दोपहर की धूप वाले कमरे से बचिए।"),
    "The centre is traditionally left open or light.": ("Beech ki jagah parampara se khuli ya halki rakhi jaati hai.", "बीच की जगह परंपरा से खुली या हल्की रखी जाती है।"),
    "The centre is open, as the tradition prefers.": ("Beech ki jagah khuli hai, jaisa parampara chahti hai.", "बीच की जगह खुली है, जैसा परंपरा चाहती है।"),
    "Openings on opposite walls give cross-ventilation; in most of India the prevailing breezes come from the south-west in summer.": (
        "Aamne-saamne ki deewaron par khidkiyan aar-paar hawa deti hain; garmi mein Bharat ke zyadatar hisson mein hawa dakshin-paschim se aati hai.",
        "आमने-सामने की दीवारों पर खिड़कियाँ आर-पार हवा देती हैं; गर्मी में भारत के ज़्यादातर हिस्सों में हवा दक्षिण-पश्चिम से आती है।"),
    "East and north windows bring daylight with less heat; shade west windows against afternoon sun.": (
        "Poorv aur uttar ki khidkiyan kam garmi ke saath roshni laati hain; paschim ki khidkiyon ko dopahar ki dhoop se chhaya dijiye.",
        "पूर्व और उत्तर की खिड़कियाँ कम गर्मी के साथ रोशनी लाती हैं; पश्चिम की खिड़कियों को दोपहर की धूप से छाया दीजिए।"),
    "These are building-science points and hold whatever the Vastu score.": ("Yeh bhavan-vigyan ki baatein hain; Vastu ank kuch bhi ho, yeh laagu hoti hain.", "ये भवन-विज्ञान की बातें हैं; वास्तु अंक कुछ भी हो, ये लागू होती हैं।"),
    "Jala (water)": ("Jal", "जल"), "Vayu (air)": ("Vayu", "वायु"), "Agni (fire)": ("Agni", "अग्नि"), "Prithvi (earth)": ("Prithvi", "पृथ्वी"),
    "Akasha (space)": ("Aakaash", "आकाश"), "Vayu-Agni boundary, morning sun": ("Vayu-Agni ki seema, subah ka suraj", "वायु-अग्नि की सीमा, सुबह का सूरज"),
    "Agni-Prithvi": ("Agni-Prithvi", "अग्नि-पृथ्वी"), "Jala-Vayu, evening sun": ("Jal-Vayu, shaam ka suraj", "जल-वायु, शाम का सूरज"),
    # Numerology
    "These are sums by a stated convention. Numerology has no agreed standard; the meanings shown with the numbers are the tradition's, not proven.": (
        "Yeh ek bataye niyam se jod hain. Ank-shastra ka koi ek maanak nahi; ankon ke saath diye arth parampara ke hain, saabit nahi.",
        "ये एक बताए नियम से जोड़ हैं। अंक-शास्त्र का कोई एक मानक नहीं; अंकों के साथ दिए अर्थ परंपरा के हैं, साबित नहीं।"),
})
NAMES_HI.update({"Brahmin": "ब्राह्मण", "Kshatriya": "क्षत्रिय", "Vaishya": "वैश्य", "Shudra": "शूद्र", "Deva": "देव", "Manushya": "मनुष्य",
                 "Rakshasa": "राक्षस", "Adi": "आदि", "Madhya": "मध्य", "Antya": "अंत्य", "Horse": "घोड़ा", "Elephant": "हाथी", "Sheep": "भेड़",
                 "Serpent": "सर्प", "Dog": "कुत्ता", "Cat": "बिल्ली", "Rat": "चूहा", "Cow": "गाय", "Buffalo": "भैंस", "Tiger": "बाघ", "Deer": "हिरण",
                 "Monkey": "बंदर", "Mongoose": "नेवला", "Lion": "शेर", "Kubera": "कुबेर", "Ishana": "ईशान", "Indra / Surya": "इंद्र / सूर्य",
                 "Agni": "अग्नि", "Yama": "यम", "Nirriti": "नैऋति", "Varuna": "वरुण", "Vayu": "वायु", "Brahma": "ब्रह्मा"})
ANIMALS_HG = {"Horse": "ghoda", "Elephant": "haathi", "Sheep": "bhed", "Serpent": "saanp", "Dog": "kutta", "Cat": "billi", "Rat": "chooha",
              "Cow": "gaay", "Buffalo": "bhains", "Tiger": "baagh", "Deer": "hiran", "Monkey": "bandar", "Mongoose": "nevla", "Lion": "sher"}
TAB_PATTERNS = [
    (re.compile(r"^bride (\w+), groom (\w+)( \((Nadi dosha)\))?$"), ("kanya {0}, var {1}{2}", "कन्या {0}, वर {1}{2}")),
    (re.compile(r"^bride to groom: (\d+) \((\w+)\); groom to bride: (\d+) \((\w+)\)$"), ("kanya se var: {0} ({1}); var se kanya: {2} ({3})", "कन्या से वर: {0} ({1}); वर से कन्या: {2} ({3})")),
    (re.compile(r"^(\w+) sees (\w+) as (friend|enemy|neutral); (\w+) sees (\w+) as (friend|enemy|neutral)$"),
     ("{0} {1} ko {2} maanta hai; {3} {4} ko {5} maanta hai", "{0} {1} को {2} मानता है; {3} {4} को {5} मानता है")),
    (re.compile(r"^signs (\d+)/(\d+) from each other( \(Bhakoot dosha\))?$"), ("rashiyan ek-doosre se {0}/{1}{2}", "राशियाँ एक-दूसरे से {0}/{1}{2}")),
    (re.compile(r"^(\w+) and (\w+)$"), ("{0} aur {1}", "{0} और {1}")),
]
PATTERNS.extend(TAB_PATTERNS)
PHRASES[" (Nadi dosha)"] = (" (Nadi dosha)", " (नाड़ी दोष)")
PHRASES[" (Bhakoot dosha)"] = (" (Bhakoot dosha)", " (भकूट दोष)")


def _tx(text, lang):
    out = t(text, lang)
    if lang == "hinglish" and isinstance(out, str):
        for en, hg in ANIMALS_HG.items():
            out = re.sub(rf"(?<!\w){en}(?!\w)", hg, out)
    return _names_hi(out) if lang == "hi" else out


def localize_matching(m: dict, lang: str) -> dict:
    if lang == "en":
        return m
    m["band"] = _tx(m["band"], lang)
    for k in m["kootas"]:
        for f in ("detail", "looks_at", "talk_about"):
            k[f] = _tx(k[f], lang)
        if lang == "hi":
            k["koota"] = _names_hi(k["koota"])
    if lang == "hi":
        m["doshas"] = [_names_hi(d) for d in m["doshas"]]
    m["not_evaluated"] = [_tx(x, lang) for x in m.get("not_evaluated", [])]
    if "boundary" in m:
        m["boundary"] = _tx(m["boundary"], lang)
    return m


def localize_vastu(v: dict, lang: str) -> dict:
    if lang == "en":
        return v
    for r in v["rooms"]:
        r["room_label"] = _tx(r["room"].replace("_", " "), lang)
        r["verdict"] = _tx(r["verdict"], lang)
        r["zone"] = {"name": _tx(r["zone"]["name"], lang), "deity": _tx(r["zone"]["deity"], lang), "element": _tx(r["zone"]["element"], lang)}
        r["no_demolition_remedies"] = [_tx(x, lang) for x in r["no_demolition_remedies"]]
        if r.get("practical"):
            r["practical"] = _tx(r["practical"], lang)
    for x in v.get("site", []):
        x["answer_label"] = _tx(x["answer"], lang)
        x["check_label"] = _tx(x["check"].replace("_", " "), lang)
        x["verdict"], x["rule"] = _tx(x["verdict"], lang), _tx(x["rule"], lang)
    tattva = {"Akasha": ("Aakaash", "आकाश"), "Vayu": ("Vayu", "वायु"), "Agni": ("Agni", "अग्नि"), "Jala": ("Jal", "जल"), "Prithvi": ("Prithvi", "पृथ्वी")}
    for name, el_ in v.get("pancha_tattva", {}).items():
        el_["room_labels"] = [_tx(r.replace("_", " "), lang) for r in el_["rooms"]]
        el_["label"] = tattva.get(name, (name, name))[0 if lang == "hinglish" else 1]
    v["brahmasthan"]["note"] = _tx(v["brahmasthan"]["note"], lang)
    v["daylight_airflow"] = [_tx(x, lang) for x in v["daylight_airflow"]]
    v["boundary"] = _tx(v["boundary"], lang)
    return v


def localize_numerology(n: dict, lang: str) -> dict:
    if lang != "en":
        n["evidence_note"] = _tx(n["evidence_note"], lang)
    return n


def room_labels(rooms) -> dict:
    """{room_key: {"en": .., "hinglish": .., "hi": ..}} for the room pickers."""
    out = {}
    for r in rooms:
        en = r.replace("_", " ")
        out[r] = {"en": en, "hinglish": t(en, "hinglish"), "hi": t(en, "hi")}
    return out
