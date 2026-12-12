"""Plain-language readings "as the tradition says", in English, Hinglish and Hindi.

- Palmistry (Hast Rekha) and Samudrika (face): the person looks at their own hand or face and picks
  what they see. The answers map to the associations commonly given in palmistry and Samudrika
  books (e.g. Cheiro and Benham for the hand, Brihat Samhita ch. 68 for the body). The wording is
  our own summary. Nothing frightening is said: palm lines are not read for lifespan, illness or
  death.
- Numerology: the planet that Indian numerology books link with each number, a few keywords, and
  the day and colour they commonly give.
- Jyotish: keywords for each rashi, and the deity, symbol and lord of each nakshatra.

Scientific studies have not shown that hand lines, face shape, numbers or signs predict character
or events. Every reading says so and is labelled as the tradition's view.
"""
from __future__ import annotations

LANGS = ("en", "hinglish", "hi")


def T(en: str, hg: str, hi: str) -> dict:
    return {"en": en, "hinglish": hg, "hi": hi}


def pick(t: dict, lang: str) -> str:
    return t.get(lang) or t["hinglish"]


BOUNDARY = T("This is what the tradition says. Scientific studies have not found that it predicts character or the future. "
             "Use it for fun and reflection, not for decisions.",
             "Yeh parampara ki baat hai. Vigyan ki jaanch mein yeh swabhav ya bhavishya batane wala nahi paaya gaya. "
             "Ise mazay aur soch-vichar ke liye lijiye, faislon ke liye nahi.",
             "यह परंपरा की बात है। विज्ञान की जाँच में यह स्वभाव या भविष्य बताने वाला नहीं पाया गया। "
             "इसे मज़े और सोच-विचार के लिए लीजिए, फ़ैसलों के लिए नहीं।")

# ---- Palmistry ------------------------------------------------------------------------------------
# Each question: id, zone on the palm diagram, emoji, question, options (id, emoji, label, reading)
PALM = [
    {"id": "shape", "zone": None, "icon": "✋",
     "q": T("Look at your palm and fingers. Which is closest?", "Apni hatheli aur ungliyan dekhiye. Kaunsa sabse milta hai?",
            "अपनी हथेली और उँगलियाँ देखिए। कौन-सा सबसे मिलता है?"),
     "options": [
         ("earth", "🟫", T("Square palm, short fingers", "Chaukor hatheli, chhoti ungliyan", "चौकोर हथेली, छोटी उँगलियाँ"),
          T("Earth hand: practical, steady and hard-working; likes doing things with the hands.",
            "Prithvi haath: vyavaharik, tika hua aur mehnati; haathon se kaam karna pasand.",
            "पृथ्वी हाथ: व्यावहारिक, टिका हुआ और मेहनती; हाथों से काम करना पसंद।")),
         ("air", "💨", T("Square palm, long fingers", "Chaukor hatheli, lambi ungliyan", "चौकोर हथेली, लंबी उँगलियाँ"),
          T("Air hand: curious, talkative and quick to learn; enjoys ideas and people.",
            "Vayu haath: jigyasu, baatooni aur jaldi seekhne wala; vichar aur log pasand.",
            "वायु हाथ: जिज्ञासु, बातूनी और जल्दी सीखने वाला; विचार और लोग पसंद।")),
         ("fire", "🔥", T("Long palm, short fingers", "Lambi hatheli, chhoti ungliyan", "लंबी हथेली, छोटी उँगलियाँ"),
          T("Fire hand: energetic, bold and quick to act; likes to lead.",
            "Agni haath: josh bhara, himmati aur jaldi kaam karne wala; aage rehna pasand.",
            "अग्नि हाथ: जोश भरा, हिम्मती और जल्दी काम करने वाला; आगे रहना पसंद।")),
         ("water", "💧", T("Long palm, long fingers", "Lambi hatheli, lambi ungliyan", "लंबी हथेली, लंबी उँगलियाँ"),
          T("Water hand: sensitive, imaginative and caring; feels things deeply.",
            "Jal haath: komal, kalpanasheel aur dhyan rakhne wala; baatein gehraai se mehsoos karta hai.",
            "जल हाथ: कोमल, कल्पनाशील और ध्यान रखने वाला; बातें गहराई से महसूस करता है।"))]},
    {"id": "heart", "zone": "heart", "icon": "❤️",
     "q": T("Heart line (the top line): where does it end?", "Hridaya rekha (sabse upar wali): kahan khatam hoti hai?",
            "हृदय रेखा (सबसे ऊपर वाली): कहाँ ख़त्म होती है?"),
     "options": [
         ("jupiter", "☝️", T("Under the first finger", "Pehli ungli (tarjani) ke neeche", "पहली उँगली (तर्जनी) के नीचे"),
          T("Gives love with high ideals; loyal and hopes for a lot from loved ones.",
            "Pyaar mein oonche aadarsh; wafadaar, aur apno se bahut ummeed rakhta hai.",
            "प्यार में ऊँचे आदर्श; वफ़ादार, और अपनों से बहुत उम्मीद रखता है।")),
         ("between", "✌️", T("Between the first and middle finger", "Pehli aur beech wali ungli ke beech", "पहली और बीच वाली उँगली के बीच"),
          T("Balanced and caring in love; gives and takes in equal measure.",
            "Pyaar mein santulit aur khayal rakhne wala; dena-lena barabar.",
            "प्यार में संतुलित और ख़याल रखने वाला; देना-लेना बराबर।")),
         ("saturn", "⬆️", T("Under the middle finger", "Beech wali ungli ke neeche", "बीच वाली उँगली के नीचे"),
          T("Practical in love; shows care by doing things more than by words.",
            "Pyaar mein vyavaharik; shabdon se zyada kaam se khayal dikhata hai.",
            "प्यार में व्यावहारिक; शब्दों से ज़्यादा काम से ख़याल दिखाता है।")),
         ("straight", "➖", T("Goes straight across the palm", "Seedhi poori hatheli ke paar", "सीधी पूरी हथेली के पार"),
          T("Keeps feelings private; calm and steady with those close.",
            "Bhaavnayein mann mein rakhta hai; apno ke saath shaant aur tika hua.",
            "भावनाएँ मन में रखता है; अपनों के साथ शांत और टिका हुआ।"))]},
    {"id": "head", "zone": "head", "icon": "🧠",
     "q": T("Head line (the middle line): how does it run?", "Mastishka rekha (beech wali): kaisi chalti hai?",
            "मस्तिष्क रेखा (बीच वाली): कैसी चलती है?"),
     "options": [
         ("straight", "➡️", T("Straight across", "Seedhi", "सीधी"),
          T("Thinks logically and practically; likes facts and clear plans.",
            "Tark se aur vyavaharik sochta hai; tathya aur saaf yojana pasand.",
            "तर्क से और व्यावहारिक सोचता है; तथ्य और साफ़ योजना पसंद।")),
         ("curved", "↘️", T("Curves down", "Neeche ki taraf mudti hai", "नीचे की तरफ़ मुड़ती है"),
          T("Imaginative and creative; good with stories, art and new ideas.",
            "Kalpanasheel aur rachnatmak; kahani, kala aur naye vicharon mein achha.",
            "कल्पनाशील और रचनात्मक; कहानी, कला और नए विचारों में अच्छा।")),
         ("short", "⏹️", T("Short, ends in the middle", "Chhoti, beech mein khatam", "छोटी, बीच में ख़त्म"),
          T("Decides quickly and likes to get to the point.",
            "Jaldi faisla leta hai aur seedhi baat pasand karta hai.",
            "जल्दी फ़ैसला लेता है और सीधी बात पसंद करता है।"))]},
    {"id": "start", "zone": "life", "icon": "🔗",
     "q": T("Where the head line and life line begin (near the thumb): are they joined?",
            "Angoothe ke paas, mastishka aur jeevan rekha shuru mein judi hain?",
            "अँगूठे के पास, मस्तिष्क और जीवन रेखा शुरू में जुड़ी हैं?"),
     "options": [
         ("joined", "🔗", T("Joined", "Judi hui", "जुड़ी हुई"),
          T("Careful and thoughtful before acting; values family advice.",
            "Kaam se pehle soch-samajh kar chalta hai; parivaar ki salah ko maanta hai.",
            "काम से पहले सोच-समझकर चलता है; परिवार की सलाह को मानता है।")),
         ("apart", "↔️", T("Apart", "Alag", "अलग"),
          T("Independent and adventurous; likes to make own choices early.",
            "Swatantra aur saahasi; apne faisle khud lena pasand.",
            "स्वतंत्र और साहसी; अपने फ़ैसले ख़ुद लेना पसंद।"))]},
    {"id": "life", "zone": "life", "icon": "🌿",
     "q": T("Life line (around the thumb): how wide is its curve?", "Jeevan rekha (angoothe ke charon or): uska ghumaav kitna chauda hai?",
            "जीवन रेखा (अँगूठे के चारों ओर): उसका घुमाव कितना चौड़ा है?"),
     "options": [
         ("wide", "🌕", T("Wide, far from the thumb", "Chauda, angoothe se door", "चौड़ा, अँगूठे से दूर"),
          T("Lively and outgoing; enjoys activity and people. (Length does not show how long anyone lives.)",
            "Zindadil aur milansaar; kaam aur logon mein khush. (Lambaai se umr ka pata nahi chalta.)",
            "ज़िंदादिल और मिलनसार; काम और लोगों में ख़ुश। (लंबाई से उम्र का पता नहीं चलता।)")),
         ("close", "🌙", T("Close to the thumb", "Angoothe ke paas", "अँगूठे के पास"),
          T("Saves energy and likes calm surroundings. (Length does not show how long anyone lives.)",
            "Urja bachakar chalta hai aur shaant mahaul pasand. (Lambaai se umr ka pata nahi chalta.)",
            "ऊर्जा बचाकर चलता है और शांत माहौल पसंद। (लंबाई से उम्र का पता नहीं चलता।)"))]},
    {"id": "fate", "zone": "fate", "icon": "🧭",
     "q": T("Fate line (up the middle of the palm): what do you see?", "Bhagya rekha (hatheli ke beech upar ki or): kya dikhta hai?",
            "भाग्य रेखा (हथेली के बीच ऊपर की ओर): क्या दिखता है?"),
     "options": [
         ("deep", "📏", T("Clear and deep", "Saaf aur gehri", "साफ़ और गहरी"),
          T("Likes a steady path and clear goals in work.", "Kaam mein tika hua raasta aur saaf lakshya pasand.",
            "काम में टिका हुआ रास्ता और साफ़ लक्ष्य पसंद।")),
         ("broken", "〰️", T("Faint or broken", "Halki ya tooti", "हल्की या टूटी"),
          T("Open to change; may try several kinds of work.", "Badlaav ke liye taiyaar; kai tarah ke kaam aazma sakta hai.",
            "बदलाव के लिए तैयार; कई तरह के काम आज़मा सकता है।")),
         ("none", "⬜", T("Not there", "Nahi hai", "नहीं है"),
          T("Makes own path; many people have no fate line, and that is normal.",
            "Apna raasta khud banata hai; bahut logon mein yeh rekha nahi hoti, yeh saamaanya hai.",
            "अपना रास्ता ख़ुद बनाता है; बहुत लोगों में यह रेखा नहीं होती, यह सामान्य है।"))]},
    {"id": "thumb", "zone": "venus", "icon": "👍",
     "q": T("Your thumb: bend it back gently. Is it stiff or flexible?", "Angootha dheere se peeche modiye. Sakht hai ya lachila?",
            "अँगूठा धीरे से पीछे मोड़िए। सख़्त है या लचीला?"),
     "options": [
         ("firm", "🪨", T("Stiff, hardly bends", "Sakht, kam mudta hai", "सख़्त, कम मुड़ता है"),
          T("Strong will; sticks to decisions.", "Pakka iraada; faisle par tika rehta hai.", "पक्का इरादा; फ़ैसले पर टिका रहता है।")),
         ("flexible", "🌾", T("Flexible, bends back easily", "Lachila, aasaani se mudta hai", "लचीला, आसानी से मुड़ता है"),
          T("Easy-going and adjusts well to people and places.", "Sahaj aur logon-jagahon ke saath aasaani se ghul-mil jaata hai.",
            "सहज और लोगों-जगहों के साथ आसानी से घुल-मिल जाता है।"))]},
    {"id": "venus", "zone": "venus", "icon": "💗",
     "q": T("The soft pad below the thumb: is it full or flat?", "Angoothe ke neeche ka gaddedar hissa: bhara hua hai ya sapaat?",
            "अँगूठे के नीचे का गद्देदार हिस्सा: भरा हुआ है या सपाट?"),
     "options": [
         ("full", "🍑", T("Full and soft", "Bhara aur naram", "भरा और नरम"),
          T("Warm, affectionate and enjoys life, music and good food.", "Garmjoshi bhara, pyaar karne wala; sangeet aur achhe khaane ka shauk.",
            "गर्मजोशी भरा, प्यार करने वाला; संगीत और अच्छे खाने का शौक़।")),
         ("flat", "📄", T("Flat", "Sapaat", "सपाट"),
          T("Calm and simple in tastes; shows love quietly.", "Shaant aur saade shauk; pyaar chupchaap dikhata hai.",
            "शांत और सादे शौक़; प्यार चुपचाप दिखाता है।"))]},
]

PALM += [
    {"id": "fingers", "zone": "apollo", "icon": "☝️",
     "q": T("Hold your fingers together: is the first finger shorter or longer than the ring finger?",
            "Ungliyan milaiye: pehli ungli (tarjani) anamika se chhoti hai ya lambi?",
            "उँगलियाँ मिलाइए: पहली उँगली (तर्जनी) अनामिका से छोटी है या लंबी?"),
     "options": [
         ("ring_longer", "💍", T("Ring finger longer", "Anamika lambi", "अनामिका लंबी"),
          T("Likes challenges and taking a chance; enjoys being noticed for skill.", "Chunauti aur jokhim pasand; hunar ke liye pehchaan pasand.",
            "चुनौती और जोखिम पसंद; हुनर के लिए पहचान पसंद।")),
         ("equal", "🟰", T("About equal", "Lagbhag barabar", "लगभग बराबर"),
          T("Balanced between caution and boldness.", "Saavdhaani aur himmat ke beech santulan.", "सावधानी और हिम्मत के बीच संतुलन।")),
         ("index_longer", "☝️", T("First finger longer", "Tarjani lambi", "तर्जनी लंबी"),
          T("Self-confident and likes to guide others.", "Aatmavishvaasi aur doosron ko raah dikhana pasand.", "आत्मविश्वासी और दूसरों को राह दिखाना पसंद।"))]},
    {"id": "sun", "zone": "apollo", "icon": "🌞",
     "q": T("Sun line (a line rising to the ring finger): do you see one?", "Surya rekha (anamika ki taraf jaati rekha): dikhti hai?",
            "सूर्य रेखा (अनामिका की तरफ़ जाती रेखा): दिखती है?"),
     "options": [
         ("clear", "🌞", T("Yes, clear", "Haan, saaf", "हाँ, साफ़"),
          T("Wants recognition for creative work and tends to enjoy success in public.", "Rachnatmak kaam ki pehchaan chahta hai; logon ke beech safalta pasand.",
            "रचनात्मक काम की पहचान चाहता है; लोगों के बीच सफलता पसंद।")),
         ("none", "⬜", T("No", "Nahi", "नहीं"),
          T("Many hands have no sun line; it says nothing bad.", "Bahut haathon mein Surya rekha nahi hoti; isme kuch bura nahi.",
            "बहुत हाथों में सूर्य रेखा नहीं होती; इसमें कुछ बुरा नहीं।"))]},
    {"id": "mount", "zone": "jupiter", "icon": "⛰️",
     "q": T("Which pad under the fingers looks fullest?", "Ungliyon ke neeche ka kaunsa ubhaar sabse bhara dikhta hai?",
            "उँगलियों के नीचे का कौन-सा उभार सबसे भरा दिखता है?"),
     "options": [
         ("jupiter", "🪔", T("Under the first finger (Guru)", "Tarjani ke neeche (Guru)", "तर्जनी के नीचे (गुरु)"),
          T("Ambition and the wish to lead.", "Mahatvakaanksha aur aage badhkar netritv ki ichchha.", "महत्वाकांक्षा और आगे बढ़कर नेतृत्व की इच्छा।")),
         ("saturn", "⚖️", T("Under the middle finger (Shani)", "Beech wali ungli ke neeche (Shani)", "बीच वाली उँगली के नीचे (शनि)"),
          T("Seriousness, patience and liking for quiet study.", "Gambhirta, dhairya aur shaant padhaai pasand.", "गंभीरता, धैर्य और शांत पढ़ाई पसंद।")),
         ("apollo", "🎨", T("Under the ring finger (Surya)", "Anamika ke neeche (Surya)", "अनामिका के नीचे (सूर्य)"),
          T("Love of art, beauty and being seen.", "Kala, sundarta aur pehchaan ka shauk.", "कला, सुंदरता और पहचान का शौक़।")),
         ("mercury", "💬", T("Under the little finger (Budh)", "Chhoti ungli ke neeche (Budh)", "छोटी उँगली के नीचे (बुध)"),
          T("Good with words, trade and quick thinking.", "Baaton, vyapaar aur tez soch mein achha.", "बातों, व्यापार और तेज़ सोच में अच्छा।"))]},
]

# ---- Samudrika (face) -------------------------------------------------------------------------------
FACE = [
    {"id": "shape", "icon": "🙂", "q": T("Look in a mirror. Your face shape is closest to…", "Aaina dekhiye. Chehre ka aakaar kiske jaisa hai?",
                                         "आईना देखिए। चेहरे का आकार किसके जैसा है?"),
     "options": [
         ("round", "⚪", T("Round", "Gol", "गोल"), T("Friendly and warm; makes people feel at home.", "Milansaar aur garmjoshi bhara; logon ko apnaapan deta hai.",
                                                   "मिलनसार और गर्मजोशी भरा; लोगों को अपनापन देता है।")),
         ("square", "⬛", T("Square", "Chaukor", "चौकोर"), T("Steady and firm; dependable in hard times.", "Tika hua aur pakka; mushkil samay mein bharosemand.",
                                                         "टिका हुआ और पक्का; मुश्किल समय में भरोसेमंद।")),
         ("long", "⬭", T("Long / oval", "Lamba / ande jaisa", "लंबा / अंडाकार"), T("Thoughtful and balanced; thinks before speaking.",
                                                                              "Vichaarsheel aur santulit; bolne se pehle sochta hai.", "विचारशील और संतुलित; बोलने से पहले सोचता है।")),
         ("heart", "💛", T("Heart (wide forehead, narrow chin)", "Dil jaisa (chauda maatha, patli thodi)", "दिल जैसा (चौड़ा माथा, पतली ठोड़ी)"),
          T("Creative and full of ideas.", "Rachnatmak aur vicharon se bhara.", "रचनात्मक और विचारों से भरा।"))]},
    {"id": "forehead", "icon": "🧑", "q": T("Your forehead is…", "Aapka maatha…", "आपका माथा…"),
     "options": [
         ("broad", "↔️", T("Broad / high", "Chauda / ooncha", "चौड़ा / ऊँचा"), T("A planner who thinks ahead.", "Aage ki sochne wala, yojana banane wala.",
                                                                          "आगे की सोचने वाला, योजना बनाने वाला।")),
         ("narrow", "↕️", T("Narrow / low", "Patla / neecha", "पतला / नीचा"), T("Practical; prefers to act rather than talk.", "Vyavaharik; baat se zyada kaam pasand.",
                                                                           "व्यावहारिक; बात से ज़्यादा काम पसंद।"))]},
    {"id": "eyes", "icon": "👁️", "q": T("Your eyes are…", "Aapki aankhein…", "आपकी आँखें…"),
     "options": [
         ("large", "👀", T("Large", "Badi", "बड़ी"), T("Expressive and open with feelings.", "Bhaavnayein khulkar dikhane wala.", "भावनाएँ खुलकर दिखाने वाला।")),
         ("small", "🔍", T("Small", "Chhoti", "छोटी"), T("Focused and observant; notices details.", "Dhyan dene wala; chhoti baatein bhi dekh leta hai.",
                                                       "ध्यान देने वाला; छोटी बातें भी देख लेता है।"))]},
    {"id": "brows", "icon": "〰️", "q": T("Your eyebrows are…", "Aapki bhauhein…", "आपकी भौंहें…"),
     "options": [
         ("thick", "🖌️", T("Thick", "Ghani", "घनी"), T("Determined and direct.", "Pakke iraade wala aur seedhi baat karne wala.", "पक्के इरादे वाला और सीधी बात करने वाला।")),
         ("thin", "✏️", T("Thin", "Patli", "पतली"), T("Gentle and sensitive.", "Komal aur samvedansheel.", "कोमल और संवेदनशील।"))]},
    {"id": "nose", "icon": "👃", "q": T("Your nose is…", "Aapki naak…", "आपकी नाक…"),
     "options": [
         ("long", "📐", T("Long and straight", "Lambi aur seedhi", "लंबी और सीधी"), T("Confident and principled.", "Aatmavishvaasi aur usoolon wala.",
                                                                                "आत्मविश्वासी और उसूलों वाला।")),
         ("short", "🔘", T("Short", "Chhoti", "छोटी"), T("Friendly and easy to talk to.", "Dostana aur baat karne mein aasaan.", "दोस्ताना और बात करने में आसान।")),
         ("broad", "🫶", T("Broad", "Chaudi", "चौड़ी"), T("Generous and hard-working.", "Dildaar aur mehnati.", "दिलदार और मेहनती।"))]},
    {"id": "lips", "icon": "👄", "q": T("Your lips are…", "Aapke honth…", "आपके होंठ…"),
     "options": [
         ("full", "💋", T("Full", "Bhare hue", "भरे हुए"), T("Warm and expressive.", "Garmjoshi bhara aur khulkar bolne wala.", "गर्मजोशी भरा और खुलकर बोलने वाला।")),
         ("thin", "➖", T("Thin", "Patle", "पतले"), T("Careful with words and precise.", "Shabd soch-samajh kar bolta hai.", "शब्द सोच-समझकर बोलता है।"))]},
    {"id": "chin", "icon": "🗿", "q": T("Your chin is…", "Aapki thodi…", "आपकी ठोड़ी…"),
     "options": [
         ("strong", "🟦", T("Broad / strong", "Chaudi / mazboot", "चौड़ी / मज़बूत"), T("Persistent; does not give up easily.", "Dhun ka pakka; aasaani se haar nahi maanta.",
                                                                                      "धुन का पक्का; आसानी से हार नहीं मानता।")),
         ("small", "🔺", T("Small / pointed", "Chhoti / nukeeli", "छोटी / नुकीली"), T("Imaginative and quick-minded.", "Kalpanasheel aur tez dimaag.",
                                                                                     "कल्पनाशील और तेज़ दिमाग़।"))]},
]


def questions(kind: str, lang: str) -> list[dict]:
    src = PALM if kind == "palm" else FACE
    return [{"id": q["id"], "icon": q["icon"], "zone": q.get("zone"), "question": pick(q["q"], lang),
             "options": [{"id": oid, "icon": ic, "label": pick(lab, lang)} for oid, ic, lab, _ in q["options"]]} for q in src]


def reading(kind: str, answers: dict, lang: str) -> dict:
    src = PALM if kind == "palm" else FACE
    out = []
    for q in src:
        a = answers.get(q["id"])
        if a is None:
            continue
        opt = next((o for o in q["options"] if o[0] == a), None)
        if opt is None:
            raise ValueError(f"Unknown answer {a!r} for {q['id']!r}")
        out.append({"id": q["id"], "icon": q["icon"], "zone": q.get("zone"), "you_chose": pick(opt[2], lang), "chosen_icon": opt[1],
                    "reading": pick(opt[3], lang)})
    unknown = set(answers) - {q["id"] for q in src}
    if unknown:
        raise ValueError(f"Unknown question(s): {sorted(unknown)}")
    return {"kind": kind, "answered": len(out), "total": len(src), "readings": out, "boundary": pick(BOUNDARY, lang),
            "category": "TRADITION"}


# ---- Numerology ------------------------------------------------------------------------------------------
NUMBERS = {
    1: ("Surya", "☀️", T("leader, independent, confident", "neta, swatantra, aatmavishvaasi", "नेता, स्वतंत्र, आत्मविश्वासी"),
        T("Sunday", "Ravivaar", "रविवार"), T("gold, orange", "sunehra, narangi", "सुनहरा, नारंगी")),
    2: ("Chandra", "🌙", T("gentle, caring, imaginative", "komal, khayal rakhne wala, kalpanasheel", "कोमल, ख़याल रखने वाला, कल्पनाशील"),
        T("Monday", "Somvaar", "सोमवार"), T("white, cream", "safed, kreem", "सफ़ेद, क्रीम")),
    3: ("Guru", "🪔", T("wise, teaching, hopeful", "gyaani, sikhaane wala, aashavaadi", "ज्ञानी, सिखाने वाला, आशावादी"),
        T("Thursday", "Guruvaar", "गुरुवार"), T("yellow", "peela", "पीला")),
    4: ("Rahu", "🌀", T("hard-working, unusual ideas, organised", "mehnati, alag soch, vyavasthit", "मेहनती, अलग सोच, व्यवस्थित"),
        T("Saturday", "Shanivaar", "शनिवार"), T("blue, grey", "neela, sleti", "नीला, स्लेटी")),
    5: ("Budha", "💬", T("quick, talkative, business-minded", "tez, baatooni, vyapaari soch", "तेज़, बातूनी, व्यापारी सोच"),
        T("Wednesday", "Budhvaar", "बुधवार"), T("green", "hara", "हरा")),
    6: ("Shukra", "🌸", T("loving, artistic, likes beauty and comfort", "pyaar bhara, kalaakaar, sundarta aur aaram pasand",
                         "प्यार भरा, कलाकार, सुंदरता और आराम पसंद"), T("Friday", "Shukravaar", "शुक्रवार"),
        T("white, pink", "safed, gulabi", "सफ़ेद, गुलाबी")),
    7: ("Ketu", "🕯️", T("deep thinker, spiritual, private", "gehri soch, aadhyatmik, akela rehna pasand", "गहरी सोच, आध्यात्मिक, अकेले रहना पसंद"),
        T("Monday", "Somvaar", "सोमवार"), T("light green, white", "halka hara, safed", "हल्का हरा, सफ़ेद")),
    8: ("Shani", "⚖️", T("patient, disciplined, slow but sure", "dhairyavaan, anushaasit, dheere par pakka", "धैर्यवान, अनुशासित, धीरे पर पक्का"),
        T("Saturday", "Shanivaar", "शनिवार"), T("dark blue, black", "gehra neela, kaala", "गहरा नीला, काला")),
    9: ("Mangala", "🔥", T("brave, energetic, helps others", "bahadur, josh bhara, doosron ki madad karne wala", "बहादुर, जोश भरा, दूसरों की मदद करने वाला"),
        T("Tuesday", "Mangalvaar", "मंगलवार"), T("red", "laal", "लाल")),
}


def number_meaning(n: int, lang: str) -> dict:
    planet, icon, words, day, colour = NUMBERS[n]
    return {"number": n, "planet": planet, "icon": icon, "keywords": pick(words, lang), "day": pick(day, lang),
            "colour": pick(colour, lang), "category": "TRADITION",
            "source": "Planet, day and colour as commonly given in Indian (Chaldean-style) numerology books."}


# ---- Jyotish -------------------------------------------------------------------------------------------------
RASHI = {
    "Mesha": ("♈", T("bold, quick, a starter", "himmati, tez, shuruaat karne wala", "हिम्मती, तेज़, शुरुआत करने वाला")),
    "Vrishabha": ("♉", T("steady, patient, loves comfort", "tika hua, dhairyavaan, aaram pasand", "टिका हुआ, धैर्यवान, आराम पसंद")),
    "Mithuna": ("♊", T("curious, talkative, quick learner", "jigyasu, baatooni, jaldi seekhne wala", "जिज्ञासु, बातूनी, जल्दी सीखने वाला")),
    "Karka": ("♋", T("caring, emotional, loves home", "khayal rakhne wala, bhaavuk, ghar pasand", "ख़याल रखने वाला, भावुक, घर पसंद")),
    "Simha": ("♌", T("proud, generous, a natural leader", "swabhimaani, dildaar, janmjaat neta", "स्वाभिमानी, दिलदार, जन्मजात नेता")),
    "Kanya": ("♍", T("careful, helpful, likes order", "saavdhaan, madadgaar, vyavastha pasand", "सावधान, मददगार, व्यवस्था पसंद")),
    "Tula": ("♎", T("fair, friendly, seeks balance", "nyaay-pasand, dostana, santulan chahne wala", "न्याय-पसंद, दोस्ताना, संतुलन चाहने वाला")),
    "Vrishchika": ("♏", T("deep, determined, private", "gehra, pakke iraade wala, raaz rakhne wala", "गहरा, पक्के इरादे वाला, राज़ रखने वाला")),
    "Dhanu": ("♐", T("optimistic, honest, loves learning and travel", "aashavaadi, imaandaar, gyaan aur yatra pasand",
                     "आशावादी, ईमानदार, ज्ञान और यात्रा पसंद")),
    "Makara": ("♑", T("disciplined, ambitious, responsible", "anushaasit, mahatvakaankshi, zimmedaar", "अनुशासित, महत्वाकांक्षी, ज़िम्मेदार")),
    "Kumbha": ("♒", T("independent, thoughtful, helps society", "swatantra, vichaarsheel, samaaj ki madad", "स्वतंत्र, विचारशील, समाज की मदद")),
    "Meena": ("♓", T("kind, imaginative, spiritual", "dayaalu, kalpanasheel, aadhyatmik", "दयालु, कल्पनाशील, आध्यात्मिक")),
}
NAKSHATRA = {  # deity, symbol
    "Ashwini": ("Ashwini Kumaras", "🐴"), "Bharani": ("Yama", "🏺"), "Krittika": ("Agni", "🔥"), "Rohini": ("Prajapati (Brahma)", "🛞"),
    "Mrigashira": ("Soma", "🦌"), "Ardra": ("Rudra", "💧"), "Punarvasu": ("Aditi", "🏹"), "Pushya": ("Brihaspati", "🌼"),
    "Ashlesha": ("Nagas", "🐍"), "Magha": ("Pitris", "👑"), "Purva Phalguni": ("Bhaga", "🛏️"), "Uttara Phalguni": ("Aryaman", "🛏️"),
    "Hasta": ("Savitar", "✋"), "Chitra": ("Tvashtar (Vishvakarma)", "💎"), "Swati": ("Vayu", "🌱"), "Vishakha": ("Indra and Agni", "⛩️"),
    "Anuradha": ("Mitra", "🪷"), "Jyeshtha": ("Indra", "☂️"), "Mula": ("Nirriti", "🌿"), "Purva Ashadha": ("Apas", "🪭"),
    "Uttara Ashadha": ("Vishvedevas", "🐘"), "Shravana": ("Vishnu", "👂"), "Dhanishta": ("Vasus", "🥁"), "Shatabhisha": ("Varuna", "⭕"),
    "Purva Bhadrapada": ("Aja Ekapada", "⚔️"), "Uttara Bhadrapada": ("Ahir Budhnya", "🐍"), "Revati": ("Pushan", "🐟"),
}
LAGNA_NOTE = T("Lagna shows how you meet the world; the Moon sign shows the mind and feelings (tradition).",
               "Lagna batata hai aap duniya se kaise milte hain; Chandra rashi mann aur bhaavnaon ko (parampara).",
               "लग्न बताता है आप दुनिया से कैसे मिलते हैं; चंद्र राशि मन और भावनाओं को (परंपरा)।")


def kundali_meaning(lagna: str | None, rashi: str | None, nakshatra: str | None, lang: str) -> dict:
    out = {"category": "TRADITION", "note": pick(LAGNA_NOTE, lang), "boundary": pick(BOUNDARY, lang)}
    for key, val in (("lagna", lagna), ("rashi", rashi)):
        if val:
            if val not in RASHI:
                raise ValueError(f"Unknown rashi {val!r}")
            out[key] = {"name": val, "icon": RASHI[val][0], "keywords": pick(RASHI[val][1], lang)}
    if nakshatra:
        if nakshatra not in NAKSHATRA:
            raise ValueError(f"Unknown nakshatra {nakshatra!r}")
        from astrology_engine.constants import NAKSHATRAS, VIMSHOTTARI
        lord = VIMSHOTTARI[NAKSHATRAS.index(nakshatra) % 9][0]
        out["nakshatra"] = {"name": nakshatra, "deity": NAKSHATRA[nakshatra][0], "icon": NAKSHATRA[nakshatra][1], "lord": lord}
    return out


# ---- Psychology (Big Five) in plain words -------------------------------------------------------------------
TRAITS = {
    "Openness": ("🎨", T("Openness", "Naye vichaar", "नए विचार"),
                 T("likes the familiar and the practical", "jaani-pehchaani aur kaam ki cheezein pasand", "जानी-पहचानी और काम की चीज़ें पसंद"),
                 T("loves new ideas, art and learning", "naye vichaar, kala aur seekhna pasand", "नए विचार, कला और सीखना पसंद")),
    "Conscientiousness": ("📋", T("Conscientiousness", "Anushaasan", "अनुशासन"),
                          T("flexible; a simple plan or reminder helps", "lachila; chhoti yojana ya yaad-dihaani madad karegi",
                            "लचीला; छोटी योजना या याद-दिहानी मदद करेगी"),
                          T("organised and finishes what is started", "vyavasthit, shuru kiya kaam poora karta hai", "व्यवस्थित, शुरू किया काम पूरा करता है")),
    "Extraversion": ("🎉", T("Extraversion", "Milansaari", "मिलनसारी"),
                     T("recharges in quiet time", "shaant samay mein taazgi paata hai", "शांत समय में ताज़गी पाता है"),
                     T("gets energy from people", "logon ke beech urja paata hai", "लोगों के बीच ऊर्जा पाता है")),
    "Agreeableness": ("🤝", T("Agreeableness", "Sahyog", "सहयोग"),
                      T("direct and speaks their mind", "seedha aur mann ki baat kehne wala", "सीधा और मन की बात कहने वाला"),
                      T("kind and cooperative", "dayaalu aur saath dene wala", "दयालु और साथ देने वाला")),
    "Neuroticism": ("🌧️", T("Emotional sensitivity", "Bhaavuk chinta", "भावुक चिंता"),
                    T("stays calm under pressure", "dabaav mein bhi shaant rehta hai", "दबाव में भी शांत रहता है"),
                    T("feels worry and stress strongly; rest and talking help", "chinta aur tanaav zyada mehsoos karta hai; aaram aur baat karna madad karta hai",
                      "चिंता और तनाव ज़्यादा महसूस करता है; आराम और बात करना मदद करता है")),
}
MIDDLE = T("in the middle: a bit of both", "beech mein: dono thoda-thoda", "बीच में: दोनों थोड़ा-थोड़ा")


def mind_plain(means: dict, lang: str) -> list[dict]:
    out = []
    for trait, m in means.items():
        if trait not in TRAITS:
            raise ValueError(f"Unknown trait {trait!r}")
        icon, name, low, high = TRAITS[trait]
        level = "low" if m < 2.5 else "high" if m > 3.5 else "middle"
        text = pick(low if level == "low" else high if level == "high" else MIDDLE, lang)
        out.append({"trait": trait, "icon": icon, "name": pick(name, lang), "mean": m, "level": level, "text": text})
    return out
