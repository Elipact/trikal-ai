"""Zones of the palm and the face for the interactive diagrams, with what each tradition names there,
where the owner's library can be searched for it, and the scientific boundary.

No reading of a person is produced. Each zone says what the tradition discusses and offers a library
search (Cheiro, Benham, Brihat Samhita and any other books the owner has added).
"""
from __future__ import annotations

PALM = [
    {"id": "jupiter", "name": "Mount of Jupiter (Guru parvat)", "kind": "mount", "x": 62, "y": 118,
     "tradition": "Below the index finger. Palmistry books associate it with ambition, leadership and pride.",
     "search": "mount of Jupiter", "subject": "palmistry"},
    {"id": "saturn", "name": "Mount of Saturn (Shani parvat)", "kind": "mount", "x": 100, "y": 108,
     "tradition": "Below the middle finger. Associated in palmistry books with seriousness and caution.",
     "search": "mount of Saturn", "subject": "palmistry"},
    {"id": "apollo", "name": "Mount of Apollo / Sun (Surya parvat)", "kind": "mount", "x": 136, "y": 112,
     "tradition": "Below the ring finger. Associated with art, success and reputation.",
     "search": "mount of the Sun Apollo", "subject": "palmistry"},
    {"id": "mercury", "name": "Mount of Mercury (Budha parvat)", "kind": "mount", "x": 168, "y": 128,
     "tradition": "Below the little finger. Associated with commerce, science and speech.",
     "search": "mount of Mercury", "subject": "palmistry"},
    {"id": "venus", "name": "Mount of Venus (Shukra parvat)", "kind": "mount", "x": 70, "y": 250,
     "tradition": "The ball of the thumb, enclosed by the life line. Associated with warmth and affection.",
     "search": "mount of Venus", "subject": "palmistry"},
    {"id": "luna", "name": "Mount of the Moon / Luna (Chandra parvat)", "kind": "mount", "x": 160, "y": 250,
     "tradition": "Edge of the palm opposite the thumb. Associated with imagination.",
     "search": "mount of the Moon Luna", "subject": "palmistry"},
    {"id": "heart", "name": "Heart line (Hridaya rekha)", "kind": "line", "path": "M178 150 Q130 140 70 150",
     "tradition": "The upper transverse crease. Palmistry books read it for emotional life.",
     "search": "line of heart", "subject": "palmistry"},
    {"id": "head", "name": "Head line (Mastishka rekha)", "kind": "line", "path": "M64 168 Q115 180 170 200",
     "tradition": "The middle transverse crease. Palmistry books read it for the mind and reasoning.",
     "search": "line of head", "subject": "palmistry"},
    {"id": "life", "name": "Life line (Jeevan rekha)", "kind": "line", "path": "M64 168 Q60 230 100 290",
     "tradition": "Curves around the thumb mount. Palmistry books read it for vitality.",
     "search": "line of life", "subject": "palmistry"},
    {"id": "fate", "name": "Fate line (Bhagya rekha)", "kind": "line", "path": "M112 290 Q110 220 104 140",
     "tradition": "Runs up the centre of the palm towards the middle finger; often faint or absent.",
     "search": "line of fate", "subject": "palmistry"},
]
PALM_BOUNDARY = ("Palm creases form before birth and are shaped mostly by how the hand flexes. Studies have not found that the "
                 "length of the life line predicts how long someone lives, and palm lines do not measure health. Some crease "
                 "patterns (for example a single transverse crease) are noted by doctors as one clue among many in certain "
                 "genetic conditions; that is medicine, not palmistry, and needs a doctor. Read the tradition as cultural "
                 "knowledge, not as a forecast.")

FACE = [
    {"id": "lalata", "name": "Lalata (forehead)", "x": 120, "y": 70,
     "tradition": "Brihat Samhita's chapters on the marks of men and women (Purusha-lakshana, ch. 68 in Iyer's numbering) "
                  "describe foreheads among many other features.",
     "search": "forehead", "title": "Brihat Samhita"},
    {"id": "bhru_madhya", "name": "Bhru-madhya (between the brows)", "x": 120, "y": 112,
     "tradition": "The brow axis; classical lakshana texts describe the brows and their meeting point.",
     "search": "eyebrows", "title": "Brihat Samhita"},
    {"id": "nasika", "name": "Nasika (nose and nasal bridge)", "x": 120, "y": 150,
     "tradition": "Lakshana texts describe the shape of the nose among the features they list.",
     "search": "nose", "title": "Brihat Samhita"},
    {"id": "hanuka", "name": "Hanuka (jaw and chin)", "x": 120, "y": 215,
     "tradition": "The jaw and chin appear in the same lists of bodily marks.",
     "search": "chin jaw", "title": "Brihat Samhita"},
]
FACE_BOUNDARY = ("Physiognomy, judging character or fate from the face, is not supported by evidence: research finds no reliable "
                 "link between face shape and personality, and first-impression judgements from faces are often wrong and "
                 "biased. Classical Samudrika texts are shown as historical and cultural sources. Nothing here judges a person.")
PHOTO_NOTE = ("Optional photo: it is shown only in this browser tab, is never uploaded or stored, and disappears when you "
              "close the tab. It is not analysed by any program.")


def zones() -> dict:
    return {"palm": PALM, "palm_boundary": PALM_BOUNDARY, "face": FACE, "face_boundary": FACE_BOUNDARY,
            "photo_note": PHOTO_NOTE, "category": "TRADITION AND BOUNDARIES"}
