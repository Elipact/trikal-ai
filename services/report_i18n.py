"""Hinglish and Hindi for the fixed text of the combined report (labels, values, notes, themes).

`localize(report, lang)` rewrites a built report in place. Exact phrases come from PHRASES; a few
patterns (dates of periods, house details, Saturn's position) are rebuilt from their parts. Long
rule statements of yogas and Vastu remedies stay in English: they are reference detail for experts.
"""
from __future__ import annotations

import re

# English -> (Hinglish, Hindi)
PHRASES = {
    # labels
    "A thought": ("Ek vichaar", "एक विचार"), "Accuracy": ("Sateekta", "सटीकता"),
    "Antardasha (sub-period)": ("Antardasha (up-kaal)", "अंतर्दशा (उप-काल)"),
    "Birth star (Nakshatra)": ("Janm nakshatra", "जन्म नक्षत्र"), "Fewest points": ("Sabse kam bindu", "सबसे कम बिंदु"),
    "Grahas in debilitation": ("Neech graha", "नीच ग्रह"), "Grahas in exaltation or own sign": ("Ucch ya swagrahi graha", "उच्च या स्वगृही ग्रह"),
    "Its themes in the tradition": ("Parampara mein iske vishay", "परंपरा में इसके विषय"),
    "Karmic debt numbers": ("Karmic rin ank", "कार्मिक ऋण अंक"), "Lagna (rising sign)": ("Lagna (ugti rashi)", "लग्न (उगती राशि)"),
    "Life Path (Bhagyank)": ("Bhagyank", "भाग्यांक"), "Life Path theme": ("Bhagyank ka vishay", "भाग्यांक का विषय"),
    "Lo Shu: missing numbers": ("Lo Shu: gayab ank", "लो शू: ग़ायब अंक"), "Mahadasha (main period)": ("Mahadasha (mukhya kaal)", "महादशा (मुख्य काल)"),
    "Mangal Dosha (from Lagna)": ("Mangal Dosha (Lagna se)", "मंगल दोष (लग्न से)"), "Maturity number": ("Paripakvata ank", "परिपक्वता अंक"),
    "Moolank": ("Moolank", "मूलांक"), "Moon sign (Rashi)": ("Chandra rashi", "चंद्र राशि"), "Most points": ("Sabse zyada bindu", "सबसे ज़्यादा बिंदु"),
    "Name number (Destiny)": ("Naamank", "नामांक"), "Name number": ("Naamank", "नामांक"), "Next step": ("Agla kadam", "अगला क़दम"),
    "Personal year (this year)": ("Personal year (is saal)", "पर्सनल ईयर (इस साल)"), "Personality (consonants)": ("Vyaktitva ank (vyanjan)", "व्यक्तित्व अंक (व्यंजन)"),
    "Saturn from your Moon": ("Chandra se Shani", "चंद्र से शनि"), "Soul Urge (vowels)": ("Antarman ank (swar)", "अंतर्मन अंक (स्वर)"),
    "Sub-period themes": ("Up-kaal ke vishay", "उप-काल के विषय"), "Sun sign (tropical)": ("Surya rashi (Western)", "सूर्य राशि (पश्चिमी)"),
    "Total": ("Kul", "कुल"), "Vastu score": ("Vastu ank", "वास्तु अंक"), "Yogas": ("Yoga", "योग"),
    "plot shape": ("Plot ka aakaar", "प्लॉट का आकार"), "cut corner": ("Kata kona", "कटा कोना"), "extended corner": ("Bahar nikla kona", "बाहर निकला कोना"),
    "lower side": ("Neechi taraf", "नीची तरफ़"), "road side": ("Sadak ki taraf", "सड़क की तरफ़"),
    # values
    "present": ("hai", "है"), "not present": ("nahi hai", "नहीं है"), "not certain": ("pakka nahi", "पक्का नहीं"),
    "dates approximate": ("taareekhein lagbhag", "तारीख़ें लगभग"), "none": ("koi nahi", "कोई नहीं"), "not calculated": ("nahi nikala", "नहीं निकाला"),
    "supported": ("majboot", "मज़बूत"), "mixed": ("mila-jula", "मिला-जुला"), "needs care": ("dhyan dein", "ध्यान दें"),
    "none of the checked yogas": ("jaanche gaye yogon mein se koi nahi", "जाँचे गए योगों में से कोई नहीं"),
    "preferred": ("uttam", "उत्तम"), "acceptable": ("theek", "ठीक"), "discouraged": ("varjit", "वर्जित"),
    "exalted": ("ucch", "उच्च"), "own": ("swagrahi", "स्वगृही"), "moolatrikona": ("moolatrikona", "मूलत्रिकोण"),
    # hints
    "Cancellations not checked": ("Dosh-bhang ke niyam nahi jaanche", "दोष-भंग के नियम नहीं जाँचे"),
    "Common numerology association": ("Ank-shastra ki aam maanyata", "अंक-शास्त्र की आम मान्यता"),
    "Numbers absent from the birth-date grid": ("Janm tithi ke grid mein jo ank nahi hain", "जन्म तिथि के ग्रिड में जो अंक नहीं हैं"),
    "Sign rising in the east at birth": ("Janm ke samay poorv mein ugti rashi", "जन्म के समय पूर्व में उगती राशि"),
    "Needs an exact birth time": ("Pakka janm samay chahiye", "पक्का जन्म समय चाहिए"),
    "The tradition counts these as strong": ("Parampara inhe majboot maanti hai", "परंपरा इन्हें मज़बूत मानती है"),
    "The tradition counts these as weak": ("Parampara inhe kamzor maanti hai", "परंपरा इन्हें कमज़ोर मानती है"),
    "The tradition calls Sade Sati and Dhaiya periods of effort and patience": ("Parampara Sade Sati aur Dhaiya ko mehnat aur dhairya ka samay kehti hai",
                                                                               "परंपरा साढ़े साती और ढैया को मेहनत और धैर्य का समय कहती है"),
    "Used by Western astrology; Vedic astrology uses the sidereal zodiac, about 24 degrees apart": (
        "Western jyotish ki rashi; Vedic jyotish lagbhag 24 ansh alag (nirayan) rashi-chakra use karta hai",
        "पश्चिमी ज्योतिष की राशि; वैदिक ज्योतिष लगभग 24 अंश अलग (निरयण) राशि-चक्र इस्तेमाल करता है"),
    "Implementation intentions roughly double follow-through in research studies": ("Shodh mein 'Agar–To' yojana se kaam poora hone ki sambhavna lagbhag doguni hoti hai",
                                                                                   "शोध में 'अगर–तो' योजना से काम पूरा होने की संभावना लगभग दोगुनी होती है"),
    "Life Path + Destiny, reduced.": ("Bhagyank + Naamank, ek ank tak jodkar.", "भाग्यांक + नामांक, एक अंक तक जोड़कर।"),
    "Personal year = digits of birth day + birth month + current year; month adds the month; day adds the day.": (
        "Personal year = janm din + janm mahina + is saal ke ank; mahine ke liye mahina, din ke liye din jodiye.",
        "पर्सनल ईयर = जन्म दिन + जन्म महीना + इस साल के अंक; महीने के लिए महीना, दिन के लिए दिन जोड़िए।"),
    "13, 14, 16 or 19 met while reducing a core number (a convention of Western numerology books).": (
        "Mukhya ank ko ghataate samay 13, 14, 16 ya 19 aaye (Western ank-shastra ki maanyata).",
        "मुख्य अंक को घटाते समय 13, 14, 16 या 19 आए (पश्चिमी अंक-शास्त्र की मान्यता)।"),
    "the tradition: steady effort": ("parampara: lagataar mehnat", "परंपरा: लगातार मेहनत"),
    "the tradition: patience, discipline, responsibility": ("parampara: dhairya, anushaasan, zimmedaari", "परंपरा: धैर्य, अनुशासन, ज़िम्मेदारी"),
    "Add birth details to see the period it fell in": ("Kaunsi dasha thi, yeh dekhne ke liye janm ki details bhariye", "कौन-सी दशा थी, यह देखने के लिए जन्म की जानकारी भरिए"),
    "below 18: the tradition calls this a weak match": ("18 se kam: parampara ise kamzor milan kehti hai", "18 से कम: परंपरा इसे कमज़ोर मिलान कहती है"),
    "18 to 24: the tradition calls this acceptable": ("18 se 24: parampara ise theek kehti hai", "18 से 24: परंपरा इसे ठीक कहती है"),
    "25 to 32: the tradition calls this good": ("25 se 32: parampara ise achha kehti hai", "25 से 32: परंपरा इसे अच्छा कहती है"),
    "above 32: the tradition calls this very good": ("32 se zyada: parampara ise bahut achha kehti hai", "32 से ज़्यादा: परंपरा इसे बहुत अच्छा कहती है"),
    # Saturn
    "rising (Saturn in the 12th from Moon)": ("shuruaati (Chandra se 12ve Shani)", "शुरुआती (चंद्र से 12वें शनि)"),
    "peak (Saturn in the Moon sign)": ("charam (Chandra ki rashi mein Shani)", "चरम (चंद्र की राशि में शनि)"),
    "setting (Saturn in the 2nd from Moon)": ("antim (Chandra se 2re Shani)", "अंतिम (चंद्र से दूसरे शनि)"),
    "Kantaka / Ardhashtama Shani (Saturn in the 4th from Moon)": ("Kantak / Ardhashtam Shani (Chandra se 4the)", "कंटक / अर्धाष्टम शनि (चंद्र से चौथे)"),
    "Ashtama Shani (Saturn in the 8th from Moon)": ("Ashtam Shani (Chandra se 8ve)", "अष्टम शनि (चंद्र से आठवें)"),
    # graha themes
    "father, authority, vitality, self-respect": ("pita, adhikaar, urja, aatm-samman", "पिता, अधिकार, ऊर्जा, आत्म-सम्मान"),
    "mother, mind, emotions, rest": ("maa, mann, bhaavnayein, aaram", "माँ, मन, भावनाएँ, आराम"),
    "siblings, courage, energy, property": ("bhai-behan, saahas, urja, sampatti", "भाई-बहन, साहस, ऊर्जा, संपत्ति"),
    "speech, learning, trade, friends": ("vaani, padhaai, vyapaar, dost", "वाणी, पढ़ाई, व्यापार, दोस्त"),
    "teachers, wisdom, children, guidance": ("guru, gyaan, santaan, maargdarshan", "गुरु, ज्ञान, संतान, मार्गदर्शन"),
    "spouse, comforts, beauty, harmony": ("jeevansathi, sukh-suvidha, sundarta, mel", "जीवनसाथी, सुख-सुविधा, सुंदरता, मेल"),
    "work, discipline, servants, patience": ("kaam, anushaasan, sevak, dhairya", "काम, अनुशासन, सेवक, धैर्य"),
    "obsession, the unfamiliar, sudden change": ("lagan, anjaani cheezein, achanak badlaav", "लगन, अनजानी चीज़ें, अचानक बदलाव"),
    "detachment, spirituality, letting go": ("vairagya, aadhyatm, chhodna", "वैराग्य, आध्यात्म, छोड़ना"),
    # house themes (both lists)
    "self, body, nature": ("swayam, shareer, swabhav", "स्वयं, शरीर, स्वभाव"), "self and body": ("swayam aur shareer", "स्वयं और शरीर"),
    "money, family, speech": ("dhan, parivaar, vaani", "धन, परिवार, वाणी"), "money and family": ("dhan aur parivaar", "धन और परिवार"),
    "courage, siblings, effort": ("saahas, bhai-behan, prayaas", "साहस, भाई-बहन, प्रयास"), "courage and siblings": ("saahas aur bhai-behan", "साहस और भाई-बहन"),
    "home, mother, comfort": ("ghar, maa, sukh", "घर, माँ, सुख"), "home and mother": ("ghar aur maa", "घर और माँ"),
    "children, learning, creativity": ("santaan, shiksha, rachnatmakta", "संतान, शिक्षा, रचनात्मकता"), "children and learning": ("santaan aur shiksha", "संतान और शिक्षा"),
    "health, work, debts, rivals": ("sehat, kaam, karz, virodhi", "सेहत, काम, क़र्ज़, विरोधी"), "health, work and debts": ("sehat, kaam aur karz", "सेहत, काम और क़र्ज़"),
    "partnership, marriage, trade": ("saajhedari, vivaah, vyapaar", "साझेदारी, विवाह, व्यापार"), "partnership": ("saajhedari", "साझेदारी"),
    "sudden change, research, longevity": ("achanak badlaav, shodh, aayu", "अचानक बदलाव, शोध, आयु"), "sudden change": ("achanak badlaav", "अचानक बदलाव"),
    "fortune, dharma, teachers": ("bhagya, dharm, guru", "भाग्य, धर्म, गुरु"), "fortune and dharma": ("bhagya aur dharm", "भाग्य और धर्म"),
    "career, status, action": ("career, pad, karm", "करियर, पद, कर्म"), "career": ("career", "करियर"),
    "gains, friends, wishes": ("laabh, dost, ichchhayein", "लाभ, दोस्त, इच्छाएँ"), "gains and friends": ("laabh aur dost", "लाभ और दोस्त"),
    "expenses, rest, faraway places": ("kharch, aaram, door ki jagah", "ख़र्च, आराम, दूर की जगह"), "expenses and rest": ("kharch aur aaram", "ख़र्च और आराम"),
    # number themes
    "leadership, independence": ("netritv, swatantrata", "नेतृत्व, स्वतंत्रता"), "cooperation, sensitivity": ("sahyog, samvedansheelta", "सहयोग, संवेदनशीलता"),
    "expression, creativity": ("abhivyakti, rachnatmakta", "अभिव्यक्ति, रचनात्मकता"), "order, hard work": ("vyavastha, mehnat", "व्यवस्था, मेहनत"),
    "change, freedom": ("badlaav, aazaadi", "बदलाव, आज़ादी"), "care, responsibility": ("dekhbhaal, zimmedaari", "देखभाल, ज़िम्मेदारी"),
    "reflection, study": ("chintan, adhyayan", "चिंतन, अध्ययन"), "ambition, material effort": ("mahatvakaanksha, bhautik mehnat", "महत्वाकांक्षा, भौतिक मेहनत"),
    "compassion, completion": ("karuna, poornata", "करुणा, पूर्णता"), "intuition (master number)": ("antarmann ki samajh (master ank)", "अंतर्मन की समझ (मास्टर अंक)"),
    "large-scale building (master number)": ("bade nirmaan (master ank)", "बड़े निर्माण (मास्टर अंक)"),
    "service and teaching (master number)": ("seva aur shikshan (master ank)", "सेवा और शिक्षण (मास्टर अंक)"),
    # Big Five descriptions
    "curiosity, imagination, interest in ideas and art": ("jigyasa, kalpana, vichar aur kala mein ruchi", "जिज्ञासा, कल्पना, विचार और कला में रुचि"),
    "organisation, reliability, planning": ("vyavastha, bharosa, yojana", "व्यवस्था, भरोसा, योजना"),
    "sociability, talkativeness, seeking stimulation": ("milansaari, baatcheet, naye anubhav", "मिलनसारी, बातचीत, नए अनुभव"),
    "warmth, cooperation, consideration for others": ("apnaapan, sahyog, doosron ka khayal", "अपनापन, सहयोग, दूसरों का ख़याल"),
    "tendency to feel stress, worry and low mood (the opposite pole is emotional stability)": (
        "tanaav, chinta aur udaasi mehsoos karne ka jhukaav (doosra chhor bhaavnaatmak sthirta)",
        "तनाव, चिंता और उदासी महसूस करने का झुकाव (दूसरा छोर भावनात्मक स्थिरता)"),
    # matching talk points
    "How each of you likes to set priorities and make decisions.": ("Aap dono praathmiktayein aur faisle kaise lete hain.", "आप दोनों प्राथमिकताएँ और फ़ैसले कैसे लेते हैं।"),
    "Who tends to lead and who follows, and whether that suits you both.": ("Kaun aage chalta hai, kaun saath; kya yeh dono ko theek lagta hai.",
                                                                         "कौन आगे चलता है, कौन साथ; क्या यह दोनों को ठीक लगता है।"),
    "How you support each other in stressful periods.": ("Mushkil samay mein ek-doosre ka saath kaise dete hain.", "मुश्किल समय में एक-दूसरे का साथ कैसे देते हैं।"),
    "Expectations about affection and personal space.": ("Pyaar aur nijee samay ki ummeedein.", "प्यार और निजी समय की उम्मीदें।"),
    "How you talk through disagreements; what helps each of you feel understood.": ("Asahmati par baat kaise karte hain; kisse lagta hai ki samjha gaya.",
                                                                                   "असहमति पर बात कैसे करते हैं; किससे लगता है कि समझा गया।"),
    "Pace and temperament: how each of you reacts when tired or provoked.": ("Raftaar aur mizaaj: thakaan ya gusse mein kaise react karte hain.",
                                                                             "रफ़्तार और मिज़ाज: थकान या ग़ुस्से में कैसे प्रतिक्रिया करते हैं।"),
    "Money, family obligations and plans for a household.": ("Paisa, parivaar ki zimmedaariyan aur ghar ki yojana.", "पैसा, परिवार की ज़िम्मेदारियाँ और घर की योजना।"),
    "Health habits, routines and family health history worth sharing openly.": ("Sehat ki aadatein, dincharya aur parivaar ka sehat itihaas khulkar baatein.",
                                                                                "सेहत की आदतें, दिनचर्या और परिवार का सेहत इतिहास खुलकर बाँटें।"),
    # free practices
    "Watch the sunrise or take morning light for ten minutes.": ("Suryoday dekhiye ya subah das minute dhoop lijiye.", "सूर्योदय देखिए या सुबह दस मिनट धूप लीजिए।"),
    "Keep a calm evening routine and a fixed sleep time.": ("Shaam shaant rakhiye aur sone ka samay tay rakhiye.", "शाम शांत रखिए और सोने का समय तय रखिए।"),
    "Regular exercise.": ("Niyamit vyayaam.", "नियमित व्यायाम।"), "Speak truthfully and kindly.": ("Sach aur pyaar se boliye.", "सच और प्यार से बोलिए।"),
    "Share knowledge freely.": ("Gyaan khulkar baantiye.", "ज्ञान खुलकर बाँटिए।"), "Keep your home clean and pleasant.": ("Ghar saaf aur sukhad rakhiye.", "घर साफ़ और सुखद रखिए।"),
    "Punctuality and hard work.": ("Samay ki paabandi aur mehnat.", "समय की पाबंदी और मेहनत।"),
    "Cut down on screens and gossip.": ("Screen aur gapshap kam kijiye.", "स्क्रीन और गपशप कम कीजिए।"),
    "Daily quiet reflection or meditation.": ("Roz thoda shaant chintan ya dhyan.", "रोज़ थोड़ा शांत चिंतन या ध्यान।"),
    # Vastu plot rules
    "A square or rectangular plot is preferred; irregular and triangular plots are discouraged.": (
        "Chaukor ya aayataakaar plot uttam; tedha-medha ya tikona varjit.", "चौकोर या आयताकार प्लॉट उत्तम; टेढ़ा-मेढ़ा या तिकोना वर्जित।"),
    "A missing (cut) corner is discouraged, the north-east most of all, then the south-west.": (
        "Kata kona varjit, sabse zyada uttar-poorv, phir dakshin-paschim.", "कटा कोना वर्जित, सबसे ज़्यादा उत्तर-पूर्व, फिर दक्षिण-पश्चिम।"),
    "An extension towards the north-east is welcomed; extensions to the south-west, south-east or north-west are discouraged.": (
        "Uttar-poorv ki taraf badhaav achha; dakshin-paschim, dakshin-poorv ya uttar-paschim ki taraf varjit.",
        "उत्तर-पूर्व की तरफ़ बढ़ाव अच्छा; दक्षिण-पश्चिम, दक्षिण-पूर्व या उत्तर-पश्चिम की तरफ़ वर्जित।"),
    "Ground sloping down towards the north or east (water flowing to the north-east) is preferred; sloping down to the south or west is discouraged.": (
        "Zameen uttar ya poorv ki taraf neechi ho (paani uttar-poorv ki or bahe) to uttam; dakshin ya paschim ki taraf neechi varjit.",
        "ज़मीन उत्तर या पूर्व की तरफ़ नीची हो (पानी उत्तर-पूर्व की ओर बहे) तो उत्तम; दक्षिण या पश्चिम की तरफ़ नीची वर्जित।"),
    "Every road side is usable with a well-placed entrance; north and east roads are often called most favourable.": (
        "Sahi jagah darwaza ho to har taraf ki sadak chal jaati hai; uttar aur poorv ki sadak ko aksar sabse shubh kaha jaata hai.",
        "सही जगह दरवाज़ा हो तो हर तरफ़ की सड़क चल जाती है; उत्तर और पूर्व की सड़क को अक्सर सबसे शुभ कहा जाता है।"),
    # notes
    "Sums by a stated convention. Numerology has no agreed standard; the themes are common associations.": (
        "Ek bataye gaye niyam se jod. Ank-shastra ka koi ek maanak nahi; vishay aam maanyatayein hain.",
        "एक बताए गए नियम से जोड़। अंक-शास्त्र का कोई एक मानक नहीं; विषय आम मान्यताएँ हैं।"),
    "Western and Vedic signs differ for most people: both are shown, each by its own system.": (
        "Zyadatar logon ki Western aur Vedic rashi alag hoti hai; dono apne-apne tareeke se dikhayi gayi hain.",
        "ज़्यादातर लोगों की पश्चिमी और वैदिक राशि अलग होती है; दोनों अपने-अपने तरीक़े से दिखाई गई हैं।"),
    "The birth time is treated as exact (to the minute).": ("Janm samay ko minute tak pakka maana gaya hai.", "जन्म समय को मिनट तक पक्का माना गया है।"),
    "Dasha and transit dates are calculated. The themes are what Jyotish associates with each graha; they are not statements that something will happen.": (
        "Dasha aur gochar ki taareekhein ganit se hain. Vishay woh hain jo jyotish har graha se jodta hai; yeh nahi kehte ki kuch hoga.",
        "दशा और गोचर की तारीख़ें गणित से हैं। विषय वे हैं जो ज्योतिष हर ग्रह से जोड़ता है; ये नहीं कहते कि कुछ होगा।"),
    "Dates are calculated; themes come from the tradition. No event is predicted. Your plans and actions shape what happens.": (
        "Taareekhein ganit se, vishay parampara se. Koi ghatna ki bhavishyavani nahi. Jo hota hai, use aapki yojana aur karm banate hain.",
        "तारीख़ें गणित से, विषय परंपरा से। किसी घटना की भविष्यवाणी नहीं। जो होता है, उसे आपकी योजना और कर्म बनाते हैं।"),
    "Each yoga is shown with the exact rule used. Cancellations are not judged; a yoga is a classification, not a promise.": (
        "Har yoga ke saath uska niyam likha hai. Bhang (cancellation) nahi aanka gaya; yoga ek vargikaran hai, vaada nahi.",
        "हर योग के साथ उसका नियम लिखा है। भंग (कैंसलेशन) नहीं आँका गया; योग एक वर्गीकरण है, वादा नहीं।"),
    "Gem pairings are the tradition's. There is no scientific evidence that gems change fortune; the free practices cost nothing.": (
        "Ratna parampara ke hisaab se hain. Ratna se bhagya badalne ka vaigyanik saboot nahi; muft upay ka koi kharch nahi.",
        "रत्न परंपरा के हिसाब से हैं। रत्न से भाग्य बदलने का वैज्ञानिक सबूत नहीं; मुफ़्त उपाय का कोई ख़र्च नहीं।"),
    "Goals are reached by plans and repeated small actions; the calendar periods above are traditional context, not a guarantee.": (
        "Lakshya yojana aur roz ke chhote kadmon se milte hain; upar ke kaal parampara ka sandarbh hain, guarantee nahi.",
        "लक्ष्य योजना और रोज़ के छोटे क़दमों से मिलते हैं; ऊपर के काल परंपरा का संदर्भ हैं, गारंटी नहीं।"),
    "Lal Kitab's own remedies are not reproduced (in copyright); add your copies to the library to see them.": (
        "Lal Kitab ke upay yahan nahi diye (copyright); apni kitaab library mein jodkar dekhiye.",
        "लाल किताब के उपाय यहाँ नहीं दिए (कॉपीराइट); अपनी किताब लाइब्रेरी में जोड़कर देखिए।"),
    "Sarvashtakavarga points per house (total always 337, average about 28). The tradition reads houses above 28 as supported and below 25 as needing effort. House themes are the tradition's.": (
        "Har ghar ke Sarvashtakavarga bindu (kul hamesha 337, ausat lagbhag 28). Parampara 28 se upar ko majboot aur 25 se neeche ko mehnat maangne wala maanti hai.",
        "हर घर के सर्वाष्टकवर्ग बिंदु (कुल हमेशा 337, औसत लगभग 28)। परंपरा 28 से ऊपर को मज़बूत और 25 से नीचे को मेहनत माँगने वाला मानती है।"),
    "This lines up your own events with calculated periods. Matching patterns can be coincidence; many events over many years are needed before any pattern means something.": (
        "Yeh aapki ghatnaon ko dashaon ke saath rakhta hai. Mel sanyog bhi ho sakta hai; kisi pattern ke liye kai saalon ki kai ghatnayein chahiye.",
        "यह आपकी घटनाओं को दशाओं के साथ रखता है। मेल संयोग भी हो सकता है; किसी पैटर्न के लिए कई सालों की कई घटनाएँ चाहिए।"),
    "To test any prediction honestly: write it in the Forecast Registry with a date and a probability, then check it.": (
        "Kisi bhavishyavani ko imaandaari se parakhne ke liye: use taareekh aur sambhavna ke saath Forecast Registry mein likhiye, phir jaanchiye.",
        "किसी भविष्यवाणी को ईमानदारी से परखने के लिए: उसे तारीख़ और संभावना के साथ फ़ोरकास्ट रजिस्टर में लिखिए, फिर जाँचिए।"),
    "Vastu scores are a traditional convention, not a measure of health, wealth or safety. Nothing here asks for demolition; prefer rearranging use, light and airflow.": (
        "Vastu ank parampara ki maanyata hai, sehat, dhan ya suraksha ka maap nahi. Kuch todne ki zaroorat nahi; upyog, roshni aur hawa badliye.",
        "वास्तु अंक परंपरा की मान्यता है, सेहत, धन या सुरक्षा का माप नहीं। कुछ तोड़ने की ज़रूरत नहीं; उपयोग, रोशनी और हवा बदलिए।"),
    "A ten-item self-report gives a rough, momentary picture of broad traits. It is not a diagnosis and says nothing about worth or future. For persistent distress, please talk to a qualified mental-health professional.": (
        "10 sawaal swabhav ki moti, abhi ki tasveer dete hain. Yeh beemari ki jaanch nahi, na kisi ki keemat ya bhavishya batata hai. Lagataar pareshaani ho to yogya mental-health visheshagya se baat kijiye.",
        "10 सवाल स्वभाव की मोटी, अभी की तस्वीर देते हैं। यह बीमारी की जाँच नहीं, न किसी की क़ीमत या भविष्य बताता है। लगातार परेशानी हो तो योग्य मानसिक-स्वास्थ्य विशेषज्ञ से बात कीजिए।"),
    "Guna Milan is a traditional arithmetic on the two birth Moons. It does not measure or predict how a relationship will go; communication, shared values and mutual respect matter far more. Use the 'talk about' points as conversation starters, not verdicts.": (
        "Guna Milan dono janm-Chandra par parampara ka ganit hai. Yeh rishte ka bhavishya nahi naapta; baatcheet, saanjhe moolya aur aapsi samman kahin zyada zaroori hain.",
        "गुण मिलान दोनों जन्म-चंद्र पर परंपरा का गणित है। यह रिश्ते का भविष्य नहीं नापता; बातचीत, साझे मूल्य और आपसी सम्मान कहीं ज़्यादा ज़रूरी हैं।"),
    # habit ideas (Big Five)
    "If I finish dinner, then I will read five pages of something new.": ("Agar main khaana kha loon, to kuch naya paanch panne padhunga/padhungi.",
                                                                          "अगर मैं खाना खा लूँ, तो कुछ नया पाँच पन्ने पढ़ूँगा/पढ़ूँगी।"),
    "If I sit down at my desk, then I will write the day's three tasks first.": ("Agar main kaam par baithoon, to pehle din ke teen kaam likhunga/likhungi.",
                                                                                "अगर मैं काम पर बैठूँ, तो पहले दिन के तीन काम लिखूँगा/लिखूँगी।"),
    "If I have lunch, then I will message one friend.": ("Agar main dopahar ka khaana khaaoon, to ek dost ko sandesh bhejunga/bhejungi.",
                                                         "अगर मैं दोपहर का खाना खाऊँ, तो एक दोस्त को संदेश भेजूँगा/भेजूँगी।"),
    "If someone disagrees with me, then I will repeat their point before answering.": ("Agar koi asahmat ho, to jawab se pehle unki baat dohraunga/dohraungi.",
                                                                                       "अगर कोई असहमत हो, तो जवाब से पहले उनकी बात दोहराऊँगा/दोहराऊँगी।"),
    "If I notice myself worrying, then I will take five slow breaths and write the worry down.": (
        "Agar mujhe chinta ho, to paanch dheemi saansein lunga/lungi aur chinta likh dunga/dungi.",
        "अगर मुझे चिंता हो, तो पाँच धीमी साँसें लूँगा/लूँगी और चिंता लिख दूँगा/दूँगी।"),
    # biases
    "Barnum (Forer) effect": ("Barnum (Forer) prabhav", "बार्नम (फ़ोरर) प्रभाव"), "Confirmation bias": ("Pushti ka jhukaav", "पुष्टि का झुकाव"),
    "Self-fulfilling prophecy": ("Khud poori hone wali bhavishyavani", "ख़ुद पूरी होने वाली भविष्यवाणी"),
    "General statements feel personal. Ask: would this fit most people?": ("Aam baatein apni lagti hain. Poochhiye: kya yeh zyadatar logon par fit nahi baithti?",
                                                                         "आम बातें अपनी लगती हैं। पूछिए: क्या यह ज़्यादातर लोगों पर फ़िट नहीं बैठती?"),
    "We remember the hits and forget the misses. Write a prediction down before the date and check it after.": (
        "Hum sahi nikli baatein yaad rakhte hain, galat bhool jaate hain. Bhavishyavani pehle likhiye, baad mein jaanchiye.",
        "हम सही निकली बातें याद रखते हैं, ग़लत भूल जाते हैं। भविष्यवाणी पहले लिखिए, बाद में जाँचिए।"),
    "Expecting a bad period can make us act in ways that bring it about. Plans and habits are in your hands.": (
        "Bure samay ki ummeed humse aise kaam karwa sakti hai jo use le aayein. Yojana aur aadatein aapke haath mein hain.",
        "बुरे समय की उम्मीद हमसे ऐसे काम करवा सकती है जो उसे ले आएँ। योजना और आदतें आपके हाथ में हैं।"),
}
PATTERNS = [
    (re.compile(r"^(\w+) / (\w+) period begins$"), ("{0} / {1} dasha shuru", "{0} / {1} दशा शुरू")),
    (re.compile(r"^Sade Sati begins \(Saturn near your Moon sign\)$"), ("Sade Sati shuru (Shani aapki Chandra rashi ke paas)", "साढ़े साती शुरू (शनि आपकी चंद्र राशि के पास)")),
    (re.compile(r"^Saturn Dhaiya begins$"), ("Shani ki Dhaiya shuru", "शनि की ढैया शुरू")),
    (re.compile(r"^Period then: (\w+) / (\S+)$"), ("Tab ki dasha: {0} / {1}", "तब की दशा: {0} / {1}")),
    (re.compile(r"^Period at the target date: (\w+) / (\w+) \((.*)\)$"), ("Lakshya ki taareekh par dasha: {0} / {1} ({2})", "लक्ष्य की तारीख़ पर दशा: {0} / {1} ({2})")),
    (re.compile(r"^House (\d+): (\d+)$"), ("Ghar {0}: {1}", "घर {0}: {1}")),
    (re.compile(r"^House (\d+) · (\w+)$"), ("Ghar {0} · {1}", "घर {0} · {1}")),
    (re.compile(r"^House (\d+)$"), ("Ghar {0}", "घर {0}")),
    (re.compile(r"^(.*?)\. Lord (\w+) in house (\d+); in it: (.*)$"), ("{0}. Swami {1} ghar {2} mein; andar: {3}", "{0}। स्वामी {1} घर {2} में; अंदर: {3}")),
    (re.compile(r"^(.*?)\. Lord (\w+) in house (\d+)$"), ("{0}. Swami {1} ghar {2} mein", "{0}। स्वामी {1} घर {2} में")),
    (re.compile(r"^Free first: (.*)$"), ("Pehle muft upay: {0}", "पहले मुफ़्त उपाय: {0}")),
    (re.compile(r"^house (\d+) — Sade Sati \((.*)\)$"), ("ghar {0} — Sade Sati ({1})", "घर {0} — साढ़े साती ({1})")),
    (re.compile(r"^house (\d+) — (.*)$"), ("ghar {0} — {1}", "घर {0} — {1}")),
    (re.compile(r"^house (\d+)$"), ("ghar {0}", "घर {0}")),
    (re.compile(r"^(\w+) — (preferred|acceptable|discouraged)$"), ("{0} — {1}", "{0} — {1}")),
    (re.compile(r"^(.*) \((exalted|own|moolatrikona)\)(.*)$"), ("{0} ({1}){2}", "{0} ({1}){2}")),
    (re.compile(r"^Lagna lord: (\w+)$"), ("Lagna swami: {0}", "लग्न स्वामी: {0}")),
    (re.compile(r"^Moon-sign lord: (\w+)$"), ("Chandra-rashi swami: {0}", "चंद्र-राशि स्वामी: {0}")),
]

# ---- names: Latin in Hinglish, Devanagari in Hindi ---------------------------------------------------------
NAMES_HI = {
    "Surya": "सूर्य", "Chandra": "चंद्र", "Mangala": "मंगल", "Budha": "बुध", "Guru": "गुरु", "Shukra": "शुक्र", "Shani": "शनि",
    "Rahu": "राहु", "Ketu": "केतु",
    "Mesha": "मेष", "Vrishabha": "वृषभ", "Mithuna": "मिथुन", "Karka": "कर्क", "Simha": "सिंह", "Kanya": "कन्या", "Tula": "तुला",
    "Vrishchika": "वृश्चिक", "Dhanu": "धनु", "Makara": "मकर", "Kumbha": "कुंभ", "Meena": "मीन",
    "Aries": "मेष (पश्चिमी)", "Taurus": "वृषभ (पश्चिमी)", "Gemini": "मिथुन (पश्चिमी)", "Cancer": "कर्क (पश्चिमी)", "Leo": "सिंह (पश्चिमी)",
    "Virgo": "कन्या (पश्चिमी)", "Libra": "तुला (पश्चिमी)", "Scorpio": "वृश्चिक (पश्चिमी)", "Sagittarius": "धनु (पश्चिमी)",
    "Capricorn": "मकर (पश्चिमी)", "Aquarius": "कुंभ (पश्चिमी)", "Pisces": "मीन (पश्चिमी)",
    "Ashwini": "अश्विनी", "Bharani": "भरणी", "Krittika": "कृत्तिका", "Rohini": "रोहिणी", "Mrigashira": "मृगशिरा", "Ardra": "आर्द्रा",
    "Punarvasu": "पुनर्वसु", "Pushya": "पुष्य", "Ashlesha": "आश्लेषा", "Magha": "मघा", "Purva Phalguni": "पूर्व फाल्गुनी",
    "Uttara Phalguni": "उत्तर फाल्गुनी", "Hasta": "हस्त", "Chitra": "चित्रा", "Swati": "स्वाति", "Vishakha": "विशाखा", "Anuradha": "अनुराधा",
    "Jyeshtha": "ज्येष्ठा", "Mula": "मूल", "Purva Ashadha": "पूर्वाषाढ़ा", "Uttara Ashadha": "उत्तराषाढ़ा", "Shravana": "श्रवण",
    "Dhanishta": "धनिष्ठा", "Shatabhisha": "शतभिषा", "Purva Bhadrapada": "पूर्व भाद्रपद", "Uttara Bhadrapada": "उत्तर भाद्रपद", "Revati": "रेवती",
    "pada": "पाद",
    "Gajakesari": "गजकेसरी", "Budhaditya": "बुधादित्य", "Chandra-Mangala": "चंद्र-मंगल", "Sunapha": "सुनफा", "Anapha": "अनफा",
    "Durudhara": "दुरुधरा", "Kemadruma": "केमद्रुम", "Adhi": "अधि", "Ruchaka": "रुचक", "Bhadra": "भद्र", "Hamsa": "हंस", "Malavya": "मालव्य",
    "Sasa": "शश", "Pancha Mahapurusha": "पंच महापुरुष", "Raja yoga": "राज योग", "Dhana yoga": "धन योग", "Harsha": "हर्ष", "Sarala": "सरल",
    "Vimala": "विमल", "Viparita Raja": "विपरीत राज", "Neecha Bhanga": "नीच भंग", "Parivartana": "परिवर्तन", "Amala": "अमला",
    "Yogakaraka": "योगकारक",
    "Varna": "वर्ण", "Vashya": "वश्य", "Tara": "तारा", "Yoni": "योनि", "Graha Maitri": "ग्रह मैत्री", "Gana": "गण", "Bhakoot": "भकूट", "Nadi": "नाड़ी",
    "Openness": "नए विचार (Openness)", "Conscientiousness": "अनुशासन (Conscientiousness)", "Extraversion": "मिलनसारी (Extraversion)",
    "Agreeableness": "सहयोग (Agreeableness)", "Neuroticism": "भावुक चिंता (Neuroticism)",
    "Ruby (Manikya)": "माणिक्य", "Pearl (Moti)": "मोती", "Red coral (Moonga)": "मूँगा", "Emerald (Panna)": "पन्ना",
    "Yellow sapphire (Pukhraj)": "पुखराज", "Diamond (Heera)": "हीरा", "Blue sapphire (Neelam)": "नीलम", "Hessonite (Gomed)": "गोमेद",
    "Cat's eye (Lehsunia)": "लहसुनिया", "pythagorean": "पाइथागोरियन", "chaldean": "कैल्डियन",
    "N": "उत्तर", "NE": "उत्तर-पूर्व", "E": "पूर्व", "SE": "दक्षिण-पूर्व", "S": "दक्षिण", "SW": "दक्षिण-पश्चिम", "W": "पश्चिम", "NW": "उत्तर-पश्चिम",
    "C": "मध्य (ब्रह्मस्थान)", "square": "चौकोर", "rectangle": "आयताकार", "irregular": "टेढ़ा-मेढ़ा", "triangular": "तिकोना", "flat": "समतल",
}
ROOMS = {  # room key -> (Hinglish, Hindi)
    "accounts": ("hisaab-kitaab", "हिसाब-किताब"), "bathroom": ("snaan-ghar", "स्नानघर"), "bedroom": ("shayan-kaksh", "शयनकक्ष"),
    "borewell": ("borewell", "बोरवेल"), "cash counter": ("galla", "गल्ला"), "children bedroom": ("bachchon ka kamra", "बच्चों का कमरा"),
    "dining": ("bhojan-kaksh", "भोजन कक्ष"), "display": ("pradarshan", "प्रदर्शन"), "entrance": ("mukhya dwaar", "मुख्य द्वार"),
    "fitting room": ("trial room", "ट्रायल रूम"), "guest room": ("mehmaan kaksh", "मेहमान कक्ष"), "kitchen": ("rasoi", "रसोई"),
    "living": ("baithak", "बैठक"), "master bedroom": ("mukhya shayan-kaksh", "मुख्य शयनकक्ष"), "meeting room": ("baithak kaksh", "बैठक कक्ष"),
    "open area": ("khuli jagah", "खुली जगह"), "open courtyard": ("aangan", "आँगन"), "owner cabin": ("maalik ka cabin", "मालिक का केबिन"),
    "owner seat": ("maalik ki gaddi", "मालिक की गद्दी"), "pantry": ("pantry", "पैंट्री"), "parking": ("parking", "पार्किंग"), "puja": ("puja ghar", "पूजा घर"),
    "reception": ("swagat kaksh", "स्वागत कक्ष"), "septic tank": ("septic tank", "सेप्टिक टैंक"), "server room": ("server kaksh", "सर्वर कक्ष"),
    "staircase": ("seedhiyan", "सीढ़ियाँ"), "storage": ("bhandaar", "भंडार"), "store": ("store", "स्टोर"), "study": ("padhaai kaksh", "पढ़ाई कक्ष"),
    "toilet": ("shauchalay", "शौचालय"), "water tank overhead": ("chhat ki tanki", "छत की टंकी"),
    "water tank underground": ("zameen ki tanki", "ज़मीन की टंकी"), "workstations": ("kaam ki jagah", "काम की जगह"),
}
for _k, (_hg, _hi) in ROOMS.items():
    PHRASES[_k] = (_hg, _hi)
DIRECTION_NAMES = {"North (Uttara)": ("Uttar", "उत्तर"), "North-east (Ishanya)": ("Uttar-poorv (Ishaan)", "उत्तर-पूर्व (ईशान)"),
                   "East (Purva)": ("Poorv", "पूर्व"), "South-east (Agneya)": ("Dakshin-poorv (Agneya)", "दक्षिण-पूर्व (आग्नेय)"),
                   "South (Dakshina)": ("Dakshin", "दक्षिण"), "South-west (Nairritya)": ("Dakshin-paschim (Nairitya)", "दक्षिण-पश्चिम (नैऋत्य)"),
                   "West (Paschima)": ("Paschim", "पश्चिम"), "North-west (Vayavya)": ("Uttar-paschim (Vayavya)", "उत्तर-पश्चिम (वायव्य)"),
                   "Centre (Brahmasthan)": ("Madhya (Brahmasthan)", "मध्य (ब्रह्मस्थान)")}
PHRASES.update(DIRECTION_NAMES)
PHRASES.update({
    "Many traditions, Buddhist teaching among them, stress that everything changes (anicca) and that the present intention and action matter most. Use this report as a mirror for reflection, not as a fixed fate.": (
        "Kai paramparayein, Buddh shiksha bhi, kehti hain ki sab badalta hai (anitya) aur abhi ka iraada aur karm sabse zaroori hai. Is report ko soch-vichar ka aaina maaniye, likha hua bhagya nahi.",
        "कई परंपराएँ, बुद्ध की शिक्षा भी, कहती हैं कि सब बदलता है (अनित्य) और अभी का इरादा और कर्म सबसे ज़रूरी है। इस रिपोर्ट को सोच-विचार का आईना मानिए, लिखा हुआ भाग्य नहीं।"),
    "The Brahmasthan is traditionally kept open: keep the centre clutter-free and well lit.": (
        "Brahmasthan parampara se khula rakha jaata hai: beech ki jagah saaf aur roshan rakhiye.", "ब्रह्मस्थान परंपरा से खुला रखा जाता है: बीच की जगह साफ़ और रोशन रखिए।"),
    "Heavy storage in the north-east is discouraged: move heavy items to south or west walls.": (
        "Uttar-poorv mein bhaari saamaan varjit: bhaari cheezein dakshin ya paschim ki deewar ki or rakhiye.", "उत्तर-पूर्व में भारी सामान वर्जित: भारी चीज़ें दक्षिण या पश्चिम की दीवार की ओर रखिए।"),
    "Keep this room especially clean and dry; no structural change is needed to follow that.": (
        "Is kamre ko khaas taur par saaf aur sookha rakhiye; iske liye todphod ki zaroorat nahi.", "इस कमरे को ख़ास तौर पर साफ़ और सूखा रखिए; इसके लिए तोड़फोड़ की ज़रूरत नहीं।"),
    "Guru in a kendra (1, 4, 7, 10) from the Moon": ("Chandra se kendra (1, 4, 7, 10) mein Guru", "चंद्र से केंद्र (1, 4, 7, 10) में गुरु"),
    "Surya and Budha in the same sign": ("Surya aur Budh ek hi rashi mein", "सूर्य और बुध एक ही राशि में"),
    "Chandra and Mangala in the same sign": ("Chandra aur Mangal ek hi rashi mein", "चंद्र और मंगल एक ही राशि में"),
    "a graha other than Surya, Rahu, Ketu in the 2nd from the Moon": ("Chandra se 2re ghar mein Surya, Rahu, Ketu ke alaava koi graha", "चंद्र से दूसरे घर में सूर्य, राहु, केतु के अलावा कोई ग्रह"),
    "a graha other than Surya, Rahu, Ketu in the 12th from the Moon": ("Chandra se 12ve ghar mein Surya, Rahu, Ketu ke alaava koi graha", "चंद्र से बारहवें घर में सूर्य, राहु, केतु के अलावा कोई ग्रह"),
    "grahas (not Surya, Rahu, Ketu) in both the 2nd and 12th from the Moon": ("Chandra se 2re aur 12ve dono gharon mein graha (Surya, Rahu, Ketu nahi)", "चंद्र से दूसरे और बारहवें दोनों घरों में ग्रह (सूर्य, राहु, केतु नहीं)"),
    "no graha (not Surya, Rahu, Ketu) in the 2nd, 12th or a kendra from the Moon": ("Chandra se 2re, 12ve ya kendra mein koi graha nahi (Surya, Rahu, Ketu chhodkar)", "चंद्र से दूसरे, बारहवें या केंद्र में कोई ग्रह नहीं (सूर्य, राहु, केतु छोड़कर)"),
    "Guru, Shukra and Budha all in the 6th, 7th or 8th from the Moon": ("Guru, Shukra aur Budh teeno Chandra se 6, 7 ya 8ve ghar mein", "गुरु, शुक्र और बुध तीनों चंद्र से 6, 7 या 8वें घर में"),
    "a natural benefic (Guru, Shukra, Budha) in the 10th from the Lagna or the Moon": ("Lagna ya Chandra se 10ve ghar mein shubh graha (Guru, Shukra, Budh)", "लग्न या चंद्र से दसवें घर में शुभ ग्रह (गुरु, शुक्र, बुध)"),
    "Rule of thumb from the classical texts: a house is helped when its lord sits in a kendra (1, 4, 7, 10) or trikona (1, 5, 9), in its own house, or in exaltation, own sign or moolatrikona; when Guru or Shukra occupy or aspect it; and when its Ashtakavarga is 28 or more. It is strained when its lord sits in 6, 8 or 12, is debilitated, when Shani, Mangala, Rahu or Ketu occupy or aspect it, or its Ashtakavarga is under 25. The tone is the larger side; it is a tally, not a prediction.": (
        "Shastron ka moti baat ka niyam: ghar majboot hota hai jab uska swami kendra (1, 4, 7, 10) ya trikona (1, 5, 9) mein, apne ghar mein, ya ucch, swagrahi ya moolatrikona ho; jab Guru ya Shukra wahan baithe ya drishti daalein; aur Ashtakavarga 28 ya zyada ho. Kamzor hota hai jab swami 6, 8 ya 12 mein ya neech ho; jab Shani, Mangal, Rahu ya Ketu wahan baithe ya drishti daalein; ya Ashtakavarga 25 se kam ho. Jo paksh bada, wahi haal; yeh ginti hai, bhavishyavani nahi.",
        "शास्त्रों का मोटी बात का नियम: घर मज़बूत होता है जब उसका स्वामी केंद्र (1, 4, 7, 10) या त्रिकोण (1, 5, 9) में, अपने घर में, या उच्च, स्वगृही या मूलत्रिकोण हो; जब गुरु या शुक्र वहाँ बैठें या दृष्टि डालें; और अष्टकवर्ग 28 या ज़्यादा हो। कमज़ोर होता है जब स्वामी 6, 8 या 12 में या नीच हो; जब शनि, मंगल, राहु या केतु वहाँ बैठें या दृष्टि डालें; या अष्टकवर्ग 25 से कम हो। जो पक्ष बड़ा, वही हाल; यह गिनती है, भविष्यवाणी नहीं।"),
})
PHRASES.update({"Life Path": ("Bhagyank", "भाग्यांक"), "Moolank (day)": ("Moolank (din)", "मूलांक (दिन)"), "Destiny": ("Naamank", "नामांक"),
                "Soul Urge": ("Antarman ank", "अंतर्मन अंक"), "Personality": ("Vyaktitva ank", "व्यक्तित्व अंक")})
PATTERNS += [
    (re.compile(r"^(\d+) \(([^)]*)\), (.*)$"), ("{0} ({1}), {2}", "{0} ({1}), {2}")),
    (re.compile(r"^(\d+) \(([^)]*)\)$"), ("{0} ({1})", "{0} ({1})")),
    (re.compile(r"^(\w+) in its own or exaltation sign and in a kendra from the Lagna$"), ("{0} apni ya ucch rashi mein, aur Lagna se kendra mein", "{0} अपनी या उच्च राशि में, और लग्न से केंद्र में")),
    (re.compile(r"^lord of house (\d+) \((\w+)\) and lord of house (\d+) \((\w+)\) together$"), ("ghar {0} ka swami ({1}) aur ghar {2} ka swami ({3}) saath", "घर {0} का स्वामी ({1}) और घर {2} का स्वामी ({3}) साथ")),
    (re.compile(r"^lord of house (\d+) \((\w+)\) and lord of house (\d+) \((\w+)\) facing each other \(7th\)$"), ("ghar {0} ka swami ({1}) aur ghar {2} ka swami ({3}) aamne-saamne (7ve)", "घर {0} का स्वामी ({1}) और घर {2} का स्वामी ({3}) आमने-सामने (सातवें)")),
    (re.compile(r"^lord of house (\d+) \((\w+)\) and lord of house (\d+) \((\w+)\) sign exchange$"), ("ghar {0} ka swami ({1}) aur ghar {2} ka swami ({3}) rashi-parivartan", "घर {0} का स्वामी ({1}) और घर {2} का स्वामी ({3}) राशि-परिवर्तन")),
    (re.compile(r"^lord of house (\d+) \((\w+)\) in house 6, 8 or 12$"), ("ghar {0} ka swami ({1}) ghar 6, 8 ya 12 mein", "घर {0} का स्वामी ({1}) घर 6, 8 या 12 में")),
    (re.compile(r"^(\w+) is debilitated, and (.*) \(lord of its sign or of its exaltation sign\) is in a kendra from the Lagna or the Moon$"),
     ("{0} neech hai, aur {1} (uski rashi ya ucch rashi ka swami) Lagna ya Chandra se kendra mein", "{0} नीच है, और {1} (उसकी राशि या उच्च राशि का स्वामी) लग्न या चंद्र से केंद्र में")),
    (re.compile(r"^(\w+) and (\w+) are in each other's signs$"), ("{0} aur {1} ek-doosre ki rashi mein", "{0} और {1} एक-दूसरे की राशि में")),
    (re.compile(r"^(\w+) rules both a kendra and a trikona \(houses (.*)\)$"), ("{0} kendra aur trikona dono ka swami (ghar {1})", "{0} केंद्र और त्रिकोण दोनों का स्वामी (घर {1})")),
    (re.compile(r"^Preferred zone: (.*)\. If moving is not possible, use the room lightly for this purpose and keep the preferred zone free for it later\.$"),
     ("Uttam disha: {0}. Badalna sambhav na ho to is kamre ka halka upyog kijiye aur uttam disha baad ke liye khaali rakhiye.",
      "उत्तम दिशा: {0}। बदलना संभव न हो तो इस कमरे का हल्का उपयोग कीजिए और उत्तम दिशा बाद के लिए ख़ाली रखिए।")),
    (re.compile(r"^Write one if-then plan for each goal: 'If <a regular moment>, then I will <one small step>\.'(?: Your answers suggest focusing on (\w+): (.*))?$"),
     ("Har lakshya ke liye ek 'Agar–To' yojana likhiye: 'Agar <roz ka koi pal>, to main <ek chhota kadam> karunga/karungi.' {0}{1}",
      "हर लक्ष्य के लिए एक 'अगर–तो' योजना लिखिए: 'अगर <रोज़ का कोई पल>, तो मैं <एक छोटा क़दम> करूँगा/करूँगी।' {0}{1}")),
    (re.compile(r"^(.+) pada (\d)$"), ("{0} pada {1}", "{0} पाद {1}")),
]


def _names_hi(text: str) -> str:
    if not isinstance(text, str):
        return text
    for k in sorted(NAMES_HI, key=len, reverse=True):
        if len(k) <= 2:
            text = re.sub(rf"(?<![\w-]){re.escape(k)}(?![\w-])", NAMES_HI[k], text)
        else:
            text = re.sub(rf"(?<!\w){re.escape(k)}(?!\w)", NAMES_HI[k], text)
    return text


def t(text, lang: str):
    if lang == "en" or not isinstance(text, str) or not text:
        return text
    i = 0 if lang == "hinglish" else 1
    if text in PHRASES:
        return PHRASES[text][i]
    for rx, tpl in PATTERNS:
        m = rx.match(text)
        if m:
            return tpl[i].format(*(t(g, lang) if g else "" for g in m.groups()))
    if ", " in text and all(part in PHRASES for part in text.split(", ")):
        return ", ".join(PHRASES[p][i] for p in text.split(", "))
    return text


def localize(report: dict, lang: str) -> dict:
    if lang == "en":
        return report
    for sct in report["sections"]:
        sct["note"] = t(sct["note"], lang)
        for f in sct["facts"]:
            f["label"], f["hint"] = t(f["label"], lang), t(f["hint"], lang)
            if isinstance(f["value"], str):
                f["value"] = t(f["value"], lang)
    i = 0 if lang == "hinglish" else 1
    keys = sorted((k for k in PHRASES if len(k) > 6), key=len, reverse=True)
    for c in report["conclusion"]:
        c["text"] = re.sub(r"(\w+) / (\w+) period begins", lambda m: t(m.group(0), lang), c["text"])
        c["text"] = c["text"].replace("Sade Sati begins (Saturn near your Moon sign)", t("Sade Sati begins (Saturn near your Moon sign)", lang))
        c["text"] = c["text"].replace("Saturn Dhaiya begins", t("Saturn Dhaiya begins", lang))
        for k in keys:
            if k in c["text"]:
                c["text"] = c["text"].replace(k, PHRASES[k][i])
        for k in ("exalted", "own", "moolatrikona"):
            c["text"] = c["text"].replace(f"({k})", f"({PHRASES[k][i]})")
    if lang == "hi":
        for sct in report["sections"]:
            for f in sct["facts"]:
                f["label"], f["hint"] = _names_hi(f["label"]), _names_hi(f["hint"])
                if isinstance(f["value"], str):
                    f["value"] = _names_hi(f["value"])
        for c in report["conclusion"]:
            c["text"] = _names_hi(c["text"])
        for sct in report["sections"]:
            for v in sct.get("visuals", []):
                if v["type"] == "houses":
                    for h in v["items"]:
                        h["rashi"], h["lord"] = _names_hi(h["rashi"]), _names_hi(h["lord"])
                elif v["type"] == "chips":
                    v["items"] = [_names_hi(x) for x in v["items"]]
                elif v["type"] in ("bars", "dignity"):
                    for it in v["items"]:
                        it["label"] = _names_hi(it["label"])
                        if v["type"] == "dignity":
                            it["value"] = t(it["value"], lang)
    return report
