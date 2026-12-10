"""Ratna Shastra next to mineralogy: the nine traditional planetary gems (navaratna) with what the
stones are physically, and zero-cost practices for each graha.

Physical values are standard reference ranges (mineral species, chemical formula, Mohs hardness,
refractive index, specific gravity). The pairing of gems with grahas is the tradition's; there is no
scientific evidence that wearing a gem changes events in a person's life. Treated, synthetic and
imitation stones are common: a laboratory report is the only reliable identification.
"""
from __future__ import annotations

GEMS = [
    {"graha": "Surya", "gem": "Ruby (Manikya)", "mineral": "Corundum", "formula": "Al2O3", "mohs": "9",
     "refractive_index": "1.762-1.770", "specific_gravity": "about 4.00", "colour_cause": "chromium",
     "common_treatments": "heat; lead-glass filling of fractures", "imitations": "red glass, garnet, synthetic corundum"},
    {"graha": "Chandra", "gem": "Pearl (Moti)", "mineral": "Organic: aragonite and calcite with conchiolin",
     "formula": "CaCO3 (with protein)", "mohs": "2.5-4.5", "refractive_index": "about 1.53-1.69",
     "specific_gravity": "about 2.66-2.78", "colour_cause": "nacre structure and pigments",
     "common_treatments": "bleaching, dyeing; most pearls sold are cultured", "imitations": "coated glass or shell beads"},
    {"graha": "Mangala", "gem": "Red coral (Moonga)", "mineral": "Organic: calcite (precious coral)", "formula": "CaCO3",
     "mohs": "3-4", "refractive_index": "about 1.486-1.658", "specific_gravity": "about 2.65",
     "colour_cause": "carotenoid pigments", "common_treatments": "dyeing, filling",
     "imitations": "dyed bone, glass, plastic", "note": "Several precious coral species are protected; check legal sourcing."},
    {"graha": "Budha", "gem": "Emerald (Panna)", "mineral": "Beryl", "formula": "Be3Al2Si6O18", "mohs": "7.5-8",
     "refractive_index": "1.577-1.583", "specific_gravity": "about 2.72", "colour_cause": "chromium and/or vanadium",
     "common_treatments": "oil or resin filling of fractures", "imitations": "green glass, synthetic emerald"},
    {"graha": "Guru", "gem": "Yellow sapphire (Pukhraj)", "mineral": "Corundum", "formula": "Al2O3", "mohs": "9",
     "refractive_index": "1.762-1.770", "specific_gravity": "about 4.00", "colour_cause": "iron; colour centres",
     "common_treatments": "heat, beryllium diffusion", "imitations": "citrine, yellow glass, synthetic corundum"},
    {"graha": "Shukra", "gem": "Diamond (Heera)", "mineral": "Diamond", "formula": "C", "mohs": "10",
     "refractive_index": "2.417", "specific_gravity": "about 3.52", "colour_cause": "colourless; nitrogen gives yellow",
     "common_treatments": "laser drilling, fracture filling, HPHT", "imitations": "cubic zirconia, moissanite, lab-grown diamond"},
    {"graha": "Shani", "gem": "Blue sapphire (Neelam)", "mineral": "Corundum", "formula": "Al2O3", "mohs": "9",
     "refractive_index": "1.762-1.770", "specific_gravity": "about 4.00", "colour_cause": "iron and titanium",
     "common_treatments": "heat, diffusion", "imitations": "blue glass, iolite, synthetic corundum"},
    {"graha": "Rahu", "gem": "Hessonite (Gomed)", "mineral": "Grossular garnet", "formula": "Ca3Al2(SiO4)3", "mohs": "6.5-7.5",
     "refractive_index": "about 1.73-1.76", "specific_gravity": "about 3.6-3.7", "colour_cause": "iron and manganese",
     "common_treatments": "rarely treated", "imitations": "glass, zircon"},
    {"graha": "Ketu", "gem": "Cat's eye (Lehsunia)", "mineral": "Chrysoberyl", "formula": "BeAl2O4", "mohs": "8.5",
     "refractive_index": "1.746-1.755", "specific_gravity": "about 3.71-3.75",
     "colour_cause": "parallel needle inclusions give the cat's-eye band", "common_treatments": "irradiation (rare)",
     "imitations": "fibre-optic glass, quartz cat's eye"},
]
ZERO_COST = {
    "Surya": ["Watch the sunrise or take morning light for ten minutes.", "Respect and help your father or elders."],
    "Chandra": ["Keep a calm evening routine and a fixed sleep time.", "Give water to someone thirsty; spend time with your mother."],
    "Mangala": ["Regular exercise.", "Help a sibling or a neighbour with a physical task."],
    "Budha": ["Speak truthfully and kindly.", "Teach a child to read or count."],
    "Guru": ["Share knowledge freely.", "Show gratitude to teachers."],
    "Shukra": ["Keep your home clean and pleasant.", "Treat your partner and women in the family with respect."],
    "Shani": ["Punctuality and hard work.", "Help workers, the elderly or people in need with your time."],
    "Rahu": ["Cut down on screens and gossip.", "Keep honest accounts."],
    "Ketu": ["Daily quiet reflection or meditation.", "Care for animals; give away what you do not use."],
}


def catalogue(zero_cost_first: bool = False) -> dict:
    rows = [{**g, "zero_cost_practices": ZERO_COST[g["graha"]]} for g in GEMS]
    return {
        "category": "REFERENCE", "gems": rows, "zero_cost_first": zero_cost_first,
        "zero_cost_note": "Free practices: discipline, service and charity of time. In the tradition, daana (giving) and "
                          "conduct are themselves remedies; these cost nothing and carry no risk.",
        "science_note": "Mineral identity, hardness, refractive index and specific gravity are measurable facts. There is no "
                        "scientific evidence that a gem changes a person's fortune or health.",
        "buying_note": "If you buy a gem, ask for a report from an independent gemmological laboratory stating the species, "
                       "whether it is natural or synthetic, and any treatment. Do not stop medical treatment for any remedy.",
    }
