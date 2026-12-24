"""Labelled sentence pairs: (tender requirement, sentence from a proposal, does it answer it?).

TUNING_PAIRS choose the match threshold. TEST_PAIRS are kept separate and only used to
measure accuracy. We wrote these by hand, so this is a small check, not a benchmark.
"""

TUNING_PAIRS = [
    ("Use bitumen grade VG-30 for the road surface", "The surface will be laid with VG-30 grade bitumen.", True),
    ("Install LED street lights every 30 metres", "LED street lights will be fixed at 30 metre spacing.", True),
    ("Provide a two year maintenance period", "We offer free maintenance for two years after handover.", True),
    ("Test drinking water quality every week", "Water quality will be tested weekly in our laboratory.", True),
    ("Encrypt all citizen data", "Citizen data is protected with AES encryption.", True),
    ("Build storm water drains on both sides", "Storm water drains will be constructed along both sides.", True),
    ("Appoint a qualified site safety officer", "A certified safety officer will be on site every day.", True),
    ("Supply 11 kV transformers", "We will supply and test the 11 kV transformers.", True),
    ("Lay HDPE pipes of 200 mm diameter", "HDPE pipes with a diameter of 200 mm will be laid.", True),
    ("Train office staff to use the software", "Our team will hold software training for all office staff.", True),
    ("Use bitumen grade VG-30 for the road surface", "Our company was founded in 1998 in Pune.", False),
    ("Install LED street lights every 30 metres", "The report will be submitted in English and Hindi.", False),
    ("Provide a two year maintenance period", "Bricks will be bought from local suppliers.", False),
    ("Test drinking water quality every week", "Payment should be released within thirty days.", False),
    ("Encrypt all citizen data", "The boundary wall will be painted in two coats.", False),
    ("Build storm water drains on both sides", "The mobile app supports three languages.", False),
    ("Appoint a qualified site safety officer", "Transformers will be delivered by truck.", False),
    ("Supply 11 kV transformers", "We have won several awards for good design.", False),
    ("Lay HDPE pipes of 200 mm diameter", "Staff will wear uniforms and carry identity cards.", False),
    ("Train office staff to use the software", "Concrete will be cured for fourteen days.", False),
]

TEST_PAIRS = [
    ("Use M30 grade concrete for the foundation", "The foundation will be cast in M30 grade concrete.", True),
    ("Provide solar panels on the roof", "Rooftop solar panels of 50 kW will be provided.", True),
    ("Complete a soil test before digging", "Soil testing will be finished before any excavation.", True),
    ("Keep a daily backup of the database", "The database is backed up every day to a second site.", True),
    ("Install fire alarms on every floor", "Every floor will have fire alarms and extinguishers.", True),
    ("Plant trees along the road", "We will plant 400 trees along both edges of the road.", True),
    ("Provide a 24 hour help desk", "A help desk will be staffed 24 hours a day.", True),
    ("Repair leaking joints in the pipeline", "All leaking pipeline joints will be repaired first.", True),
    ("Use fire resistant electrical cables", "Electrical cables will be of the fire resistant type.", True),
    ("Build a ramp for wheelchair users", "Disabled visitors can enter using a sloped entrance.", True),
    ("Use M30 grade concrete for the foundation", "Our software is tested by an outside team.", False),
    ("Provide solar panels on the roof", "Weekly meetings will be held with the engineer.", False),
    ("Complete a soil test before digging", "The website will work on all browsers.", False),
    ("Keep a daily backup of the database", "Tiles will be laid with a slope of one percent.", False),
    ("Install fire alarms on every floor", "We have twelve branch offices in the state.", False),
    ("Plant trees along the road", "Invoices will be sent at the end of each month.", False),
    ("Provide a 24 hour help desk", "Steel bars will be stored above the ground.", False),
    ("Repair leaking joints in the pipeline", "Our engineers hold degrees from good colleges.", False),
    ("Use fire resistant electrical cables", "The road will be closed at night for safety.", False),
    ("Build a ramp for wheelchair users", "Cement will be tested for strength.", False),
]
