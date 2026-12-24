"""Companies in the analytical chemistry view, and how vendor names map to them.

Vendor names in Open FI$Cal are the payee names on file ("THERMO ELECTRON N
AMER LLC", "AB SCIEX LLC"). Each company below lists anchored regular
expressions for its names. They were written from a survey of every vendor
name in the files (lab_pipeline.py survey) and checked against unrelated
payees that share words ("WATERSHED ...", "SIX SIGMA US", "ELEMENTAL
CONSTRUCTION"). The first company whose pattern matches wins, so more
specific companies come first. Changing this list changes VERSION, which
makes the next data run re-read every file.
"""
from __future__ import annotations

import re

VERSION = "4"

SEGMENTS = {
    "instruments": {"label": "Instrument makers",
                    "note": "companies that make analytical instruments; payments also cover their parts, consumables, software and service"},
    "consumables": {"label": "Columns, standards and reagents",
                    "note": "chromatography columns, reference standards and laboratory chemicals"},
    "distributors": {"label": "Lab distributors",
                     "note": "sell all kinds of laboratory supplies, not only for analytical chemistry"},
    "labs": {"label": "Contract labs",
             "note": "environmental and analytical testing laboratories paid to run analyses"},
}

# Payees that were looked at and left out, so nobody has to guess whether they
# were missed. Checked before the companies and never counted; the site lists
# them with what the state paid. (label, why, patterns)
EXCLUDED = [
    ("Revvity", "Newborn screening and other diagnostics; formerly PerkinElmer's diagnostics business. Its smaller sales to environmental and food labs can't be separated out.",
     [r"^REVVITY", r"^PERKIN ?ELMER (HEALTH|GENETICS)"]),
    ("Abbott", "Rapid tests and clinical diagnostics", [r"^ABBOTT (LAB|RAPID|MOLECULAR|DIAGNOSTICS|DIABETES)"]),
    ("Bio-Rad Laboratories", "Clinical diagnostics and life science", [r"^BIO-? ?RAD\b"]),
    ("Thermo Fisher life-science brands", "Life Technologies and Applied Biosystems: genetics and life science",
     [r"^LIFE TECHNOLOGIES", r"^APPLIED BIOSYSTEMS", r"^THERMO FISHER SCI(ENTIFIC)? (ONE LAMBDA|BRAHMS)"]),
    ("Illumina", "DNA sequencing", [r"^ILLUMINA (INC|CORP)"]),
    ("Qiagen", "Molecular biology", [r"^QIAGEN"]),
    ("Beckman Coulter", "Clinical diagnostics and life science", [r"^BECKMAN COULTER"]),
    ("Roche Diagnostics", "Clinical diagnostics", [r"^ROCHE (DIAGNOSTICS|MOLECULAR)"]),
    ("Hamilton and Tecan", "Laboratory automation, mostly for clinical and genetics labs", [r"^HAMILTON CO(MPANY)?$", r"^TECAN\b"]),
    ("Eurofins clinical labs", "Clinical testing and diagnostics kits", [r"^EUROFINS (VIRACOR|BIODIAGNOSTICS)"]),
    ("Shimadzu's other businesses", "Medical imaging and aircraft equipment", [r"^SHIMADZU (MEDICAL|PRCSN|PRECISION)"]),
    ("AVL and Sensors Inc", "Engine and vehicle-emissions test systems", [r"^AVL (TEST|NORTH AMER)", r"^SENSORS INC"]),
    ("Teledyne's other businesses", "Thermal cameras, drones and imaging research", [r"^TELEDYNE (FLIR|SCIENTIFIC)"]),
    ("LabVantage and STARLIMS", "Laboratory data-management software", [r"^LABVANTAGE", r"^STARLIMS"]),
    ("Forensic Analytical Consulting", "Building and workplace consulting, separate from the Forensic Analytical laboratories counted here",
     [r"^FORENSIC ANALYTICAL CONSULTING"]),
    ("Bureau Veritas, Twining and Moore Twining", "Mostly building inspection and construction-materials testing",
     [r"^BUREAU VERITAS", r"^(MOORE )?TWINING (INC|ASSOC|LAB)"]),
]
EXCLUDE = [p for _, _, patterns in EXCLUDED for p in patterns]

# name -> segment, note shown on the site, patterns (matched against the upper-cased vendor name)
COMPANIES: dict[str, dict] = {}


def add(name, segment, patterns, note=""):
    COMPANIES[name] = {"segment": segment, "note": note, "patterns": patterns}


# --- instrument makers
add("Agilent Technologies", "instruments", [r"^AGILENT"])
add("Thermo Fisher Scientific", "instruments",
    [r"^THERMO (ELECTRON|SCIENTIFIC|FISHER|ORION|ENVIRONMENTAL|ENV|EGS|KEVEX|FINNIGAN|NICOLET|NITON|CRS|ANALYTICAL)",
     r"^THERMOFISHER", r"^DIONEX\b", r"^NITON\b"],
    "Includes Thermo Electron, Thermo Scientific, Thermo Environmental Instruments, Dionex and Niton; Fisher Scientific is listed with the distributors")
add("Waters", "instruments", [r"^WATERS (TECHNOLOGIES|CORP)"])
# Precision (PRCSN in FI$Cal) is a separate affiliate. See https://spi-inc.com/corporate-information
add("Shimadzu", "instruments", [r"^SHIMADZU (?:SCIENTIFIC|SCI) INSTR"],
    "Shimadzu Scientific Instruments. Excludes Shimadzu Precision Instruments and Shimadzu Medical Systems.")
add("PerkinElmer", "instruments", [r"^PERKIN ?ELMER"],
    "PerkinElmer's analytical instrument business (its diagnostics business is now Revvity)")
add("SCIEX", "instruments", [r"^(AB )?SCIEX"])
add("Bruker", "instruments", [r"^BRUKER"])
add("Metrohm", "instruments", [r"^METROHM"])
add("Malvern Panalytical", "instruments", [r"^MALVERN (INSTRUMENTS|PANALYTICAL)", r"^PANALYTICAL"])
add("Mettler-Toledo", "instruments", [r"^METTLER[- ]TOLEDO"], "Includes Rainin pipettes")
add("LECO", "instruments", [r"^LECO CORP"])
add("HORIBA", "instruments", [r"^HORIBA"],
    "Also makes vehicle-emissions test systems. The Air Resources Board is the main buyer, and the records don't say which kind a payment was for")
add("JEOL", "instruments", [r"^JEOL"])
add("Hitachi High-Tech", "instruments", [r"^HITACHI HIGH"])
add("Teledyne", "instruments", [r"^TELEDYNE (ADVANCED POLLUTION|INSTRUMENTS|TEKMAR|CETAC|LEEMAN|API|ISCO)", r"^TEKMAR"],
    "Includes Teledyne API air-pollution analyzers and Teledyne Tekmar, CETAC and Leeman Labs")
add("Anton Paar", "instruments", [r"^ANTON PAAR"])
add("Analytik Jena", "instruments", [r"^ANALYTIK JENA"])
add("Gerstel", "instruments", [r"^GERSTEL"])
add("Markes International", "instruments", [r"^MARKES"])
add("Elementar", "instruments", [r"^ELEMENTAR\b"])
add("CEM", "instruments", [r"^CEM CORP"])
add("Milestone", "instruments", [r"^MILESTONE (INC|SRL|SCIENTIFIC)"])
add("Rigaku", "instruments", [r"^RIGAKU"])
add("Hach", "instruments", [r"^HACH (CO|COMPANY|INC)", r"^LACHAT (INSTRUMENTS|CORP)"])
add("Xylem (YSI, OI Analytical)", "instruments", [r"^YSI\b", r"^O\.? ?I\.? ANALYTICAL", r"^XYLEM ANALYTICS"],
    "Includes YSI and OI Analytical")
add("Picarro", "instruments", [r"^PICARRO"])
add("Met One Instruments", "instruments", [r"^MET ONE"])
add("Acoem Ecotech", "instruments", [r"^ACOEM", r"^ECOTECH (PTY|INSTRUMENTS)"])
add("2B Technologies", "instruments", [r"^2B TECH"])
add("Aerodyne Research", "instruments", [r"^AERODYNE"])
add("Sunset Laboratory", "instruments", [r"^SUNSET LAB"])
add("Magee Scientific", "instruments", [r"^MAGEE SCI"])
add("TSI", "instruments", [r"^TSI (INC|INCORPORATED)"])
add("Entech Instruments", "instruments", [r"^ENTECH INSTR"])
add("Peak Scientific", "instruments", [r"^PEAK SCIENTIFIC"], "Gas generators for mass spectrometers and chromatographs")
add("AethLabs", "instruments", [r"^AETHLABS"])
add("Wasson-ECE Instrumentation", "instruments", [r"^WASSON[- ]ECE"])
add("Ametek (Spectro)", "instruments", [r"^AMETEK SPECTRO", r"^SPECTRO ANALYTICAL"])
add("Biotage", "instruments", [r"^BIOTAGE"])
add("Horizon Technology", "instruments", [r"^HORIZON TECHNOLOGY"])
add("CDS Analytical", "instruments", [r"^CDS ANALYTICAL"])
add("Skalar", "instruments", [r"^SKALAR"])
add("SEAL Analytical", "instruments", [r"^SEAL ANALYTICAL"])
add("Ambilabs and American Ecotech", "instruments", [r"^AMBILABS", r"^AMERICAN ECOTECH\b"],
    "Air-monitoring instruments and stations; two companies at the same address in Warren, Rhode Island")
add("Measurement Technology Laboratories", "instruments", [r"^MEASUREMENT TECH(NOLOGY)? LAB"],
    "Filters and automated filter weighing for particle measurements")
add("LI-COR", "instruments", [r"^LI-?COR (INC|ENV|BIO)"], "Gas analyzers and plant and environmental sensors")
add("Mirion (Canberra)", "instruments", [r"^MIRION TECH(NOLOGIES)? \(?CANBERRA"], "Radiation spectrometers; Mirion's dosimeter badge service isn't included")
add("Ohio Lumex", "instruments", [r"^OHIO LUMEX"], "Mercury analyzers")
add("ECO PHYSICS", "instruments", [r"^ECO PHYSICS"], "Nitrogen oxide analyzers")
add("In-Situ", "instruments", [r"^IN-SITU INC"], "Water-quality and water-level instruments")
add("SailBri Cooper", "instruments", [r"^SAILBRI"], "Air-particle metals monitors")
add("Ionicon", "instruments", [r"^IONICON"])
add("PAC (Petroleum Analyzer Company)", "instruments", [r"^PETROLEUM ANALYZER"])
add("BUCHI", "instruments", [r"^BUCHI CORP"])
add("VICI Valco", "instruments", [r"^VICI (METRONICS|VALCO|PRECISION)", r"^VALCO INSTR"], "Valves, fittings and calibration devices for chromatography")
add("Hanna Instruments", "instruments", [r"^HANNA INSTR"])
add("AADCO Instruments", "instruments", [r"^AADCO"], "Pure-air generators for gas analyzers")
add("JASCO", "instruments", [r"^JASCO (INC|PRODUCTS|CORP)"])
add("Pickering Laboratories", "instruments", [r"^PICKERING LAB"], "Post-column systems and reagents for HPLC")
add("Droplet Measurement Technologies", "instruments", [r"^DROPLET MEASUREMENT"])
add("Verder Scientific", "instruments", [r"^VERDER SCI"])
add("Elemental Scientific", "instruments", [r"^ELEMENTAL SCIENTIFIC"])
add("SCION Instruments", "instruments", [r"^SCION INSTR"])
add("Full Spectrum", "instruments", [r"^FULL SPECTRUM (GROUP|ANALYTICS)"], "Independent service for chromatographs and mass spectrometers of every brand; not a manufacturer")

# --- columns, standards and reagents
add("Restek", "consumables", [r"^RESTEK"])
add("Phenomenex", "consumables", [r"^PHENOMENEX"])
add("SPEX CertiPrep", "consumables", [r"^SPEX (CERTIPREP|SAMPLEPREP|INDUSTRIES)"])
add("AccuStandard", "consumables", [r"^ACCUSTANDARD", r"^ACCU STANDARD"])
add("Inorganic Ventures", "consumables", [r"^INORGANIC VENTURES"])
add("Cambridge Isotope Laboratories", "consumables", [r"^CAMBRIDGE ISOTOPE"])
add("MilliporeSigma", "consumables", [r"^SIGMA[- ]ALDRICH", r"^MILLIPORE", r"^EMD MILLIPORE", r"^CERILLIANT", r"^SUPELCO"],
    "Includes Sigma-Aldrich, EMD Millipore, Cerilliant and Supelco")
add("Environmental Express", "consumables", [r"^ENVIRONMENTAL EXPRESS"])
add("High-Purity Standards", "consumables", [r"^HIGH[- ]PURITY STANDARDS"])
add("Chem Service", "consumables", [r"^CHEM SERVICE"])
add("LGC Standards", "consumables", [r"^LGC STANDARDS"])
add("Glass Expansion", "consumables", [r"^GLASS EXPANSION"])
add("Wellington Laboratories", "consumables", [r"^WELLINGTON LAB"], "Reference standards for PFAS, dioxins and similar compounds")

add("UCT", "consumables", [r"^UCT (LLC|INC)", r"^UNITED CHEMICAL TECH"], "Sample-preparation cartridges")
add("Mac-Mod Analytical", "consumables", [r"^MAC-MOD"])
add("Phenova", "consumables", [r"^PHENOVA"])
add("Trajan Scientific", "consumables", [r"^TRAJAN SCI"])
add("Analytics-Shop", "consumables", [r"^ANALYTICS SHOP"])
add("Cayman Chemical", "consumables", [r"^CAYMAN CHEM"])
add("Lipomed", "consumables", [r"^LIPOMED"])
add("Absolute Standards", "consumables", [r"^ABSOLUTE STANDARDS"])

# --- lab distributors
add("Fisher Scientific (Thermo Fisher)", "distributors", [r"^FISHER SCIENTIFIC", r"^FISHER HEALTHCARE"],
    "Thermo Fisher's distribution business; sells all kinds of lab supplies")
add("VWR (Avantor)", "distributors", [r"^VWR", r"^AVANTOR"])
add("Cole-Parmer", "distributors", [r"^COLE[- ]?PARMER"])
add("Thomas Scientific", "distributors", [r"^THOMAS SCIENTIFIC"],
    "Sells all kinds of lab supplies; most of the total was paid by the Department of General Services")
add("Spectrum Chemical", "distributors", [r"^SPECTRUM CHEMICAL"])
add("Government Scientific Source", "distributors", [r"^GOVERNMENT SCIENTIFIC SOURCE"])
add("USA Scientific", "distributors", [r"^USA SCIENTIFIC"])
add("Mandel Scientific", "distributors", [r"^MANDEL SCI"])
add("Laboratory Equipment Company", "distributors", [r"^LABORATORY EQUIPMENT CO(MPANY)?$"],
    "General lab equipment, such as cold storage, safety cabinets and sterilizers")
add("CP Lab Safety", "distributors", [r"^(CA|CALIFORNIA) PACIFIC LAB(ORATORY)?\b"], "California Pacific Laboratory. Lab safety products and general supplies")

# --- contract labs
add("Eurofins", "labs", [r"^EUROFINS"])
add("Pace Analytical", "labs", [r"^PACE ANALYTICAL"])
add("EMSL Analytical", "labs", [r"^EMSL\b"])
add("Babcock Laboratories", "labs", [r"^BABCOCK LAB", r"^E S BABCOCK"])
add("Enthalpy Analytical", "labs", [r"^ENTHALPY"])
add("SGS", "labs", [r"^SGS (NORTH AMERICA|AXYS|GALSON)"])
add("ALS", "labs", [r"^ALS (ENVIRONMENTAL|GROUP|USA|SERVICES)"])
add("McCampbell Analytical", "labs", [r"^MCCAMPBELL"])
add("Alpha Analytical", "labs", [r"^ALPHA ANALYTICAL"])
add("Weck Laboratories", "labs", [r"^WECK LAB"])
add("BSK Associates", "labs", [r"^BSK (ASSOC|ANALYTICAL)"],
    "An engineering firm with its own analytical laboratories; the records don't separate the two")
add("FGL Environmental", "labs", [r"^FGL ENV", r"^FRUIT GROWERS LAB"], "Includes Fruit Growers Laboratory")
add("Physis Environmental Laboratories", "labs", [r"^PHYSIS"])
add("Monterey Bay Analytical Services", "labs", [r"^MONTEREY BAY ANALYTICAL"])
add("Caltest Analytical Laboratory", "labs", [r"^CALTEST"])
add("Brooks Applied Labs", "labs", [r"^BROOKS APPLIED"])
add("Vista Analytical Laboratory", "labs", [r"^VISTA ANALYTICAL"])
add("Truesdail Laboratories", "labs", [r"^TRUESDAIL"])
add("Atmospheric Analysis & Consulting", "labs", [r"^ATMOSPHERIC ANALYSIS"])
add("Dellavalle Laboratory", "labs", [r"^DELLAVALLE"])
add("Delta Environmental Laboratories", "labs", [r"^DELTA ENVIR(ONMENTAL)? LAB"])
add("CEL Analytical", "labs", [r"^CEL ANALYTICAL"])
add("TestAmerica", "labs", [r"^TESTAMERICA LAB", r"^TEST ?AMERICA"], "Part of Eurofins since the end of October 2018")
add("Accurate Analytical Testing", "labs", [r"^ACCURATE ANALYTICAL T"], "Lead testing")
add("Forensic Analytical laboratories", "labs", [r"^FORENSIC ANALYTICAL (LAB|CRIME|SCI)"], "Asbestos, workplace and crime labs; the separate consulting firm isn't included")
add("Basic Laboratory", "labs", [r"^BASIC LABORATORY"])
add("Ajwa Analytical Laboratories", "labs", [r"^AJWA ANALYTICAL"])
add("Microbac Laboratories", "labs", [r"^MICROBAC LAB"])
add("Abalone Coast Analytical", "labs", [r"^ABALONE COAST ANAL"])
add("Clinical Laboratory of San Bernardino", "labs", [r"^CLINICAL LAB(ORATORY)? OF SAN BERN"], "Despite the name, a drinking-water and environmental testing lab")
add("Brelje & Race Laboratories", "labs", [r"^BRELJE & RACE LAB"])
add("California Laboratory Services", "labs", [r"^(CA|CALIFORNIA) LABORATORY SERVICES"])
add("BC Laboratories", "labs", [r"^BC LABORATORIES"])
add("Excelchem", "labs", [r"^EXCELCHEM"])
add("American Environmental Testing Laboratory", "labs", [r"^AMERICAN ENVIRONMENTAL TESTING"])
add("EnviroMatrix Analytical", "labs", [r"^ENVIROMATRIX ANAL"])
add("D-TEK Analytical", "labs", [r"^D-TEK ANALYTICAL"])
add("Zalco Laboratories", "labs", [r"^ZALCO LAB"])
add("Cerco Analytical", "labs", [r"^CERCO ANAL"])
add("Montrose Air Quality Services", "labs", [r"^MONTROSE AIR QUALITY"], "Air emissions source testing")

ORDER = {name: i for i, name in enumerate(COMPANIES)}

# Broad net for the survey only (never used to count money).
SURVEY_HINT = (
    r"LAB|SCIENTIF|ANALYT|CHROMA|SPECTR|INSTRUMENT|ISOTOPE|AGILENT|THERMO|WATERS|SHIMADZU|PERKIN|REVVITY|BRUKER|"
    r"SCIEX|METROHM|MALVERN|PANALYTICAL|MILLIPORE|SIGMA|FISHER|VWR|AVANTOR|LECO|HORIBA|JEOL|HITACHI|TELEDYNE|RESTEK|"
    r"PHENOMENEX|SPEX|MILESTONE|\bCEM\b|HACH|MERCK|BIO-RAD|BIO RAD|BIORAD|ANTON PAAR|ELEMENTAR|GERSTEL|MARKES|RIGAKU|AMETEK|"
    r"PICARRO|ILLUMINA|QIAGEN|ROCHE|ABBOTT|BECKMAN|DANAHER|MET ONE|ECOTECH|2B TECH|AEROSOL|\bTSI\b|\bYSI\b|XYLEM|"
    r"CERILLIANT|ACCUSTANDARD|INORGANIC VENTURES|EUROFINS|PACE ANALYTICAL|BABCOCK|ENTHALPY|MONTROSE|TESTAMERICA|"
    r"\bSGS\b|BUREAU VERITAS|\bALS\b|MCCAMPBELL|EMSL|MASS SPEC|DIONEX|JASCO|OHAUS|METTLER|SARTORIUS|EPPENDORF|"
    r"COLE.PARMER|GILSON|HAMILTON|CETAC|TEKMAR|ENTECH|SUPELCO|LIFE TECH|APPLIED BIOSYSTEMS|BRANSON|OXFORD INSTR|"
    r"ZEISS|NIKON INSTR|OLYMPUS|LEICA|FEI |MICROMERITICS|QUANTACHROME|NETZSCH|\bTA INSTR|LUMEX|SKALAR|SEAL ANALYTICAL|"
    r"ASTRO|NOVA ANALYTICS|PALL |WHATMAN|CYTIVA|GE HEALTH|BIOTAGE|HORIZON TECH|FMS INC|CDS ANALYTICAL|"
    r"ULTRA SCIENTIFIC|HIGH-PURITY|HIGH PURITY|ENVIRONMENTAL EXPRESS|GLASS EXPANSION|"
    r"ARL |NITON|PARR INSTR|CHEMTRACE|CHEM TRACE|WILDCO|FONDRIEST|GEOTECH|GRAINGER"
)


class Matcher:
    """Vendor name -> company name (or None). Results are cached per name."""

    def __init__(self, companies: dict | None = None):
        companies = companies if companies is not None else COMPANIES
        self.exclude = [(re.compile(p), label) for label, _, patterns in EXCLUDED for p in patterns]
        self.rules = [(re.compile(p), name) for name, info in companies.items() for p in info["patterns"]]
        self.cache: dict[str, str | None] = {}
        self.left_out: dict[str, str | None] = {}

    def __call__(self, vendor: str):
        key = vendor.strip().upper()
        if key not in self.cache:
            if self.excluded(key):
                self.cache[key] = None
            else:
                self.cache[key] = next((name for rx, name in self.rules if rx.search(key)), None)
        return self.cache[key]

    def excluded(self, vendor: str):
        """The label a payee was deliberately left out under, or None."""
        key = vendor.strip().upper()
        if key not in self.left_out:
            self.left_out[key] = next((label for rx, label in self.exclude if rx.search(key)), None)
        return self.left_out[key]
