"""Hinglish and Hindi wording of the command descriptions and notes in services/commands.py.

Key = the English text; value = (Hinglish, Hindi). A test checks that every English text has both.
"""
from __future__ import annotations

TEXT: dict[str, tuple[str, str]] = {
    # descriptions
    "Home page with the day's Panchang and shortcuts": ("Home page: aaj ka Panchang aur shortcuts", "होम पेज: आज का पंचांग और शॉर्टकट"),
    "What each section does; this command list": ("Har hissa kya karta hai; yeh command list", "हर हिस्सा क्या करता है; यह कमांड सूची"),
    "Server, database, index and worker health": ("Server, database, index aur worker ki haalat", "सर्वर, डेटाबेस, इंडेक्स और वर्कर की हालत"),
    "App version, schema version and last test run": ("App version, schema version aur pichhla test", "ऐप वर्ज़न, स्कीमा वर्ज़न और पिछला टेस्ट"),
    "Search the uploaded books with citations": ("Upload ki gayi kitaabon mein khoj, hawale ke saath", "अपलोड की गई किताबों में खोज, हवाले के साथ"),
    "Upload a book or note you have the right to use": ("Apni haq wali kitaab ya note upload karein", "अपने हक़ वाली किताब या नोट अपलोड करें"),
    "Read a file into the library (PDF, DOCX, EPUB, TXT and more)": ("File ko library mein padhein (PDF, DOCX, EPUB, TXT aur aur bhi)",
                                                                     "फ़ाइल को लाइब्रेरी में पढ़ें (PDF, DOCX, EPUB, TXT और भी)"),
    "Add a source from a web page": ("Web page se source jodein", "वेब पेज से स्रोत जोड़ें"),
    "Index a book and, with an AI provider, extract candidate claims for review": (
        "Kitaab ka index banayein; AI provider ho to jaanch ke liye claims nikalein",
        "किताब का इंडेक्स बनाएँ; AI प्रदाता हो तो जाँच के लिए दावे निकालें"),
    "Learn from a YouTube playlist": ("YouTube playlist se seekhna", "YouTube प्लेलिस्ट से सीखना"),
    "Books, passages and index coverage": ("Kitaabein, ansh aur index kitna bana", "किताबें, अंश और इंडेक्स कितना बना"),
    "Entities and links taken from reviewed claims": ("Jaanche gaye claims se bani cheezein aur unke rishte",
                                                      "जाँचे गए दावों से बनी चीज़ें और उनके रिश्ते"),
    "Claims that contradict each other, recorded or found within one school": (
        "Aapas mein takraate claims, darj kiye ya ek hi parampara mein mile",
        "आपस में टकराते दावे, दर्ज किए या एक ही परंपरा में मिले"),
    "Review, accept or reject rules taken from sources": ("Sources se liye niyam jaanchein, maanein ya thukraayein",
                                                          "स्रोतों से लिए नियम जाँचें, मानें या ठुकराएँ"),
    "Add a person with consent": ("Sahmati ke saath vyakti jodein", "सहमति के साथ व्यक्ति जोड़ें"),
    "Add a new version of a person's details": ("Vyakti ki jaankari ka naya version", "व्यक्ति की जानकारी का नया वर्ज़न"),
    "Versions, life events and timeline of a person": ("Vyakti ke versions, jeevan ki ghatnayein aur samay-rekha",
                                                       "व्यक्ति के वर्ज़न, जीवन की घटनाएँ और समय-रेखा"),
    "Download everything stored about a person": ("Vyakti ke baare mein rakhi har cheez download karein",
                                                  "व्यक्ति के बारे में रखी हर चीज़ डाउनलोड करें"),
    "Delete a person and all linked records": ("Vyakti aur usse jude sab record mitaayein", "व्यक्ति और उससे जुड़े सब रिकॉर्ड मिटाएँ"),
    "Birth chart: grahas, bhavas, vargas, dashas, drishti": ("Janm kundali: graha, bhava, varga, dasha, drishti",
                                                             "जन्म कुंडली: ग्रह, भाव, वर्ग, दशा, दृष्टि"),
    "Divisional charts D1 to D60": ("Varga kundaliyan D1 se D60", "वर्ग कुंडलियाँ D1 से D60"),
    "Vimshottari, Yogini and Ashtottari dasha periods": ("Vimshottari, Yogini aur Ashtottari dasha", "विंशोत्तरी, योगिनी और अष्टोत्तरी दशा"),
    "Gochar (transits) over the birth chart and Sade Sati": ("Janm kundali par gochar aur Sade Sati", "जन्म कुंडली पर गोचर और साढ़े साती"),
    "Tithi, vaar, nakshatra, yoga, karana, Rahu Kalam, Choghadiya": ("Tithi, vaar, nakshatra, yoga, karana, Rahu Kalam, Choghadiya",
                                                                    "तिथि, वार, नक्षत्र, योग, करण, राहु काल, चौघड़िया"),
    "Narrow down an uncertain birth time": ("Pakka na ho to janm samay ko sanchit karna", "पक्का न हो तो जन्म समय को सटीक करना"),
    "Palm reading by picture questions": ("Tasveer wale sawaalon se hast rekha", "तस्वीर वाले सवालों से हस्त रेखा"),
    "Samudrika and face reading by picture questions": ("Tasveer wale sawaalon se Samudrika aur chehra", "तस्वीर वाले सवालों से सामुद्रिक और चेहरा"),
    "Vastu check of rooms, entrance and plot": ("Kamron, darwaze aur plot ki Vastu jaanch", "कमरों, दरवाज़े और प्लॉट की वास्तु जाँच"),
    "Name and birth numbers, cycles, Lo Shu grid": ("Naam aur janm ke ank, chakra, Lo Shu grid", "नाम और जन्म के अंक, चक्र, लो शू ग्रिड"),
    "Analysis without seeing the person's identity, judged later": ("Pehchaan dekhe bina vishleshan, baad mein jaanch",
                                                                    "पहचान देखे बिना विश्लेषण, बाद में जाँच"),
    "Several AI agents compare readings": ("Kai AI agent apni readings milaate hain", "कई AI एजेंट अपनी रीडिंग मिलाते हैं"),
    "Register a forecast with a deadline and a probability, then score it": (
        "Samay-seema aur sambhavna ke saath forecast darj karein, phir uska score",
        "समय-सीमा और संभावना के साथ पूर्वानुमान दर्ज करें, फिर उसका स्कोर"),
    "Arithmetic what-if (savings grown under numbers you state)": ("Ganit wala what-if (aapke diye ankon par bachat)",
                                                                   "गणित वाला what-if (आपके दिए अंकों पर बचत)"),
    "Savings arithmetic under numbers you state": ("Aapke diye ankon par bachat ka hisaab", "आपके दिए अंकों पर बचत का हिसाब"),
    "Record what happened for a registered forecast": ("Darj forecast ka asli nateeja likhein", "दर्ज पूर्वानुमान का असली नतीजा लिखें"),
    "Feedback and outcome records": ("Feedback aur nateeje ke record", "फ़ीडबैक और नतीजे के रिकॉर्ड"),
    "Brier scores, personal and group backtests": ("Brier score, apna aur group backtest", "ब्रियर स्कोर, अपना और ग्रुप बैकटेस्ट"),
    "Studies, preregistration, group backtest": ("Adhyayan, pehle se darj yojana, group backtest", "अध्ययन, पहले से दर्ज योजना, ग्रुप बैकटेस्ट"),
    "One report combining every discipline": ("Sab vidyaon ko milakar ek report", "सब विद्याओं को मिलाकर एक रिपोर्ट"),
    "Saved reports in Hinglish, English or Hindi, with CSV export": ("Save ki gayi reports Hinglish, English ya Hindi mein, CSV ke saath",
                                                                     "सेव की गई रिपोर्ट हिंग्लिश, अंग्रेज़ी या हिंदी में, CSV के साथ"),
    "Download the knowledge graph (entities, claims, links)": ("Knowledge graph download karein (cheezein, claims, rishte)",
                                                               "नॉलेज ग्राफ़ डाउनलोड करें (चीज़ें, दावे, रिश्ते)"),
    "Developer workflow": ("Developer ka kaam", "डेवलपर का काम"),
    "Kundali matching (Ashtakoota) for two people": ("Do logon ka Kundali milan (Ashtakoota)", "दो लोगों का कुंडली मिलान (अष्टकूट)"),
    "Lal Kitab houses and stated remedies": ("Lal Kitab ke ghar aur likhe upay", "लाल किताब के घर और लिखे उपाय"),
    "Gemstones named in the texts for each graha": ("Granthon mein har graha ke liye bataye ratna", "ग्रंथों में हर ग्रह के लिए बताए रत्न"),
    "Big Five questionnaire (10 or 50 items)": ("Big Five prashnavali (10 ya 50 sawaal)", "बिग फ़ाइव प्रश्नावली (10 या 50 सवाल)"),
    "Keys, AI policy, switches and backups": ("Keys, AI niyam, switches aur backup", "कुंजियाँ, AI नियम, स्विच और बैकअप"),
    "Ask anything in your own language; the assistant runs the app's calculations": (
        "Apni bhasha mein kuch bhi poochhiye; assistant app ki ganana chalata hai",
        "अपनी भाषा में कुछ भी पूछिए; सहायक ऐप की गणना चलाता है"),
    # notes
    "Needs a Claude key, the 'assistant_chat' purpose and a monthly budget in Setup.": (
        "Setup mein Claude key, 'assistant_chat' ki anumati aur maasik budget chahiye.",
        "सेटअप में Claude कुंजी, 'assistant_chat' की अनुमति और मासिक बजट चाहिए।"),
    "Indexing works without AI; claim extraction needs an AI provider and your spend approval in Setup.": (
        "Index bina AI ke banta hai; claims nikalne ke liye AI provider aur Setup mein aapki kharch ki manzoori chahiye.",
        "इंडेक्स बिना AI के बनता है; दावे निकालने के लिए AI प्रदाता और सेटअप में आपकी ख़र्च की मंज़ूरी चाहिए।"),
    "Not built: playlist and video ingestion need speech-to-text, which needs a model download you have not approved.": (
        "Bana nahi: playlist aur video ke liye awaaz se text chahiye, jiske model download ki manzoori aapne nahi di.",
        "बना नहीं: प्लेलिस्ट और वीडियो के लिए आवाज़ से टेक्स्ट चाहिए, जिसके मॉडल डाउनलोड की मंज़ूरी आपने नहीं दी।"),
    "Nothing is resolved automatically; different schools are listed as alternatives.": (
        "Kuch apne aap tay nahi hota; alag paramparayein vikalp ke roop mein dikhti hain.",
        "कुछ अपने आप तय नहीं होता; अलग परंपराएँ विकल्प के रूप में दिखती हैं।"),
    "Opens the persona page; deletion asks for confirmation there.": (
        "Persona page khulta hai; mitaane se pehle wahan pakka poochha jaata hai.",
        "पर्सोना पेज खुलता है; मिटाने से पहले वहाँ पक्का पूछा जाता है।"),
    "Shows how the chart changes across the stated uncertainty. Fitting the time to dated life events is not built: it needs timing rules from a source text.": (
        "Bataye anishchit samay mein kundali kitni badalti hai, yeh dikhata hai. Ghatnaon se samay milaana bana nahi: iske liye granth ke niyam chahiye.",
        "बताए अनिश्चित समय में कुंडली कितनी बदलती है, यह दिखाता है। घटनाओं से समय मिलाना बना नहीं: इसके लिए ग्रंथ के नियम चाहिए।"),
    "No photo is processed.": ("Koi photo nahi li ya padhi jaati.", "कोई फ़ोटो नहीं ली या पढ़ी जाती।"),
    "Not built: needs the agent registry and AI providers (spec C-01).": (
        "Bana nahi: agent registry aur AI providers chahiye (spec C-01).", "बना नहीं: एजेंट रजिस्ट्री और AI प्रदाता चाहिए (spec C-01)।"),
    "Not built: needs several AI providers and your spend approval (spec C-01).": (
        "Bana nahi: kai AI providers aur aapki kharch ki manzoori chahiye (spec C-01).",
        "बना नहीं: कई AI प्रदाता और आपकी ख़र्च की मंज़ूरी चाहिए (spec C-01)।"),
    "The app records and scores forecasts; it does not make predictions by itself.": (
        "App forecast darj karta aur unka score nikalta hai; khud bhavishyavani nahi karta.",
        "ऐप पूर्वानुमान दर्ज करता और उनका स्कोर निकालता है; ख़ुद भविष्यवाणी नहीं करता।"),
    "Probabilistic simulation is not built: no data justifies any distribution (spec S-02).": (
        "Sambhavna wala simulation bana nahi: kisi distribution ke liye data nahi hai (spec S-02).",
        "संभावना वाला सिमुलेशन बना नहीं: किसी वितरण के लिए डेटा नहीं है (spec S-02)।"),
    "Arithmetic only: no probability and no chart is used.": ("Sirf ganit: na sambhavna, na kundali.", "सिर्फ़ गणित: न संभावना, न कुंडली।"),
    "Stored and counted; nothing is retrained automatically.": ("Rakha aur gina jaata hai; apne aap kuch dobara nahi seekhta.",
                                                                "रखा और गिना जाता है; अपने आप कुछ दोबारा नहीं सीखता।"),
    "No PDF file is made yet; use the browser's print-to-PDF.": ("Abhi PDF file nahi banti; browser ka print-to-PDF use karein.",
                                                                 "अभी PDF फ़ाइल नहीं बनती; ब्राउज़र का print-to-PDF इस्तेमाल करें।"),
    "Runs in the code repository with a developer, not from this page.": (
        "Yeh developer ke saath code repository mein hota hai, is page se nahi.", "यह डेवलपर के साथ कोड रिपॉज़िटरी में होता है, इस पेज से नहीं।"),
    "Switched off. Turn on 'Add sources from web pages' in Setup.": (
        "Band hai. Setup mein 'Add sources from web pages' chalu karein.", "बंद है। सेटअप में 'Add sources from web pages' चालू करें।"),
}


def say(text: str, lang: str) -> str:
    if not text or lang == "en":
        return text
    pair = TEXT.get(text)
    if not pair:
        return text
    return pair[1] if lang == "hi" else pair[0]
