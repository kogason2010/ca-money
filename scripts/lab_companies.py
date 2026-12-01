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

VERSION = "1"

SEGMENTS = {
    "instruments": {"label": "Instrument makers",
                    "note": "companies that make analytical instruments; payments also cover their parts, consumables and service"},
    "consumables": {"label": "Columns, standards and reagents",
                    "note": "chromatography columns, reference standards and laboratory chemicals"},
    "distributors": {"label": "Lab distributors",
                     "note": "sell all kinds of laboratory supplies, not only for analytical chemistry"},
    "labs": {"label": "Contract labs",
             "note": "testing laboratories paid to run analyses"},
    "clinical": {"label": "Clinical and life science", "default": False,
                 "note": "diagnostics and life-science products, such as newborn-screening supplies; off by default"},
}

# name -> segment, note shown on the site, patterns (matched against the upper-cased vendor name)
COMPANIES: dict[str, dict] = {}


def add(name, segment, patterns, note=""):
    COMPANIES[name] = {"segment": segment, "note": note, "patterns": patterns}


# --- clinical and life science first, so their names don't fall into an instrument maker
add("Revvity", "clinical", [r"^REVVITY", r"^PERKIN ?ELMER (HEALTH|GENETICS)"],
    "Formerly PerkinElmer's life-science and diagnostics business, including newborn screening")
add("Bio-Rad Laboratories", "clinical", [r"^BIO-? ?RAD\b"])
add("Life Technologies (Thermo Fisher)", "clinical", [r"^LIFE TECHNOLOGIES", r"^APPLIED BIOSYSTEMS"],
    "Thermo Fisher's life-science brands")
add("Roche Diagnostics", "clinical", [r"^ROCHE (DIAGNOSTICS|MOLECULAR)"])
add("Abbott", "clinical", [r"^ABBOTT (LAB|MOLECULAR|DIAGNOSTICS|RAPID)"])
add("Beckman Coulter", "clinical", [r"^BECKMAN COULTER"])
add("Qiagen", "clinical", [r"^QIAGEN"])
add("Illumina", "clinical", [r"^ILLUMINA"])
add("Cepheid", "clinical", [r"^CEPHEID"])
add("Hologic", "clinical", [r"^HOLOGIC"])
add("bioMérieux", "clinical", [r"^BIOMERIEUX", r"^BIO MERIEUX"])

# --- instrument makers
add("Agilent Technologies", "instruments", [r"^AGILENT"])
add("Thermo Fisher Scientific", "instruments",
    [r"^THERMO (ELECTRON|SCIENTIFIC|FISHER|ORION|ENVIRONMENTAL|EGS|KEVEX|FINNIGAN|NICOLET|NITON|CRS|ANALYTICAL)",
     r"^THERMOFISHER", r"^DIONEX", r"^NITON"],
    "Includes Thermo Electron, Thermo Scientific, Dionex and Niton; Fisher Scientific is listed with the distributors")
add("Waters", "instruments", [r"^WATERS (TECHNOLOGIES|CORP)"])
add("Shimadzu", "instruments", [r"^SHIMADZU"])
add("PerkinElmer", "instruments", [r"^PERKIN ?ELMER"],
    "PerkinElmer's analytical instrument business (its diagnostics business is now Revvity)")
add("SCIEX", "instruments", [r"^(AB )?SCIEX"])
add("Bruker", "instruments", [r"^BRUKER"])
add("Metrohm", "instruments", [r"^METROHM"])
add("Malvern Panalytical", "instruments", [r"^MALVERN", r"^PANALYTICAL"])
add("Mettler-Toledo", "instruments", [r"^METTLER"])
add("LECO", "instruments", [r"^LECO CORP"])
add("HORIBA", "instruments", [r"^HORIBA"])
add("JEOL", "instruments", [r"^JEOL"])
add("Hitachi High-Tech", "instruments", [r"^HITACHI HIGH"])
add("Teledyne", "instruments", [r"^TELEDYNE (ADVANCED POLLUTION|INSTRUMENTS|TEKMAR|CETAC|LEEMAN|API|ISCO|FLIR)", r"^TEKMAR"],
    "Includes Teledyne API air-pollution analyzers and Teledyne Tekmar, CETAC and Leeman Labs")
add("Anton Paar", "instruments", [r"^ANTON PAAR"])
add("Analytik Jena", "instruments", [r"^ANALYTIK JENA"])
add("Gerstel", "instruments", [r"^GERSTEL"])
add("Markes International", "instruments", [r"^MARKES"])
add("Elementar", "instruments", [r"^ELEMENTAR\b"])
add("CEM", "instruments", [r"^CEM CORP"])
add("Milestone", "instruments", [r"^MILESTONE (INC|SRL|SCIENTIFIC)"])
add("Rigaku", "instruments", [r"^RIGAKU"])
add("Hach", "instruments", [r"^HACH (CO|COMPANY|INC)", r"^LACHAT"])
add("Xylem (YSI, OI Analytical)", "instruments", [r"^YSI\b", r"^O\.? ?I\.? ANALYTICAL", r"^XYLEM"],
    "Includes YSI and OI Analytical")
add("Picarro", "instruments", [r"^PICARRO"])
add("Met One Instruments", "instruments", [r"^MET ONE"])
add("Acoem Ecotech", "instruments", [r"^ECOTECH", r"^ACOEM"])
add("2B Technologies", "instruments", [r"^2B TECH"])
add("Aerodyne Research", "instruments", [r"^AERODYNE"])
add("Sunset Laboratory", "instruments", [r"^SUNSET LAB"])
add("Magee Scientific", "instruments", [r"^MAGEE SCI"])
add("TSI", "instruments", [r"^TSI (INC|INCORPORATED)"])
add("Entech Instruments", "instruments", [r"^ENTECH INSTR"])
add("Ametek (Spectro)", "instruments", [r"^AMETEK", r"^SPECTRO ANALYTICAL"])
add("Biotage", "instruments", [r"^BIOTAGE"])
add("Horizon Technology", "instruments", [r"^HORIZON TECHNOLOGY"])
add("CDS Analytical", "instruments", [r"^CDS ANALYTICAL"])
add("Skalar", "instruments", [r"^SKALAR"])
add("SEAL Analytical", "instruments", [r"^SEAL ANALYTICAL"])

# --- columns, standards and reagents
add("Restek", "consumables", [r"^RESTEK"])
add("Phenomenex", "consumables", [r"^PHENOMENEX"])
add("SPEX CertiPrep", "consumables", [r"^SPEX"])
add("AccuStandard", "consumables", [r"^ACCUSTANDARD", r"^ACCU STANDARD"])
add("Inorganic Ventures", "consumables", [r"^INORGANIC VENTURES"])
add("Cambridge Isotope Laboratories", "consumables", [r"^CAMBRIDGE ISOTOPE"])
add("MilliporeSigma", "consumables", [r"^SIGMA[- ]ALDRICH", r"^MILLIPORE", r"^EMD MILLIPORE", r"^CERILLIANT", r"^SUPELCO"],
    "Includes Sigma-Aldrich, EMD Millipore, Cerilliant and Supelco")
add("Environmental Express", "consumables", [r"^ENVIRONMENTAL EXPRESS"])
add("High-Purity Standards", "consumables", [r"^HIGH[- ]PURITY STANDARDS"])
add("Chem Service", "consumables", [r"^CHEM SERVICE"])
add("LGC Standards", "consumables", [r"^LGC"])
add("Glass Expansion", "consumables", [r"^GLASS EXPANSION"])

# --- lab distributors
add("Fisher Scientific (Thermo Fisher)", "distributors", [r"^FISHER SCIENTIFIC", r"^FISHER HEALTHCARE"],
    "Thermo Fisher's distribution business; sells all kinds of lab supplies")
add("VWR (Avantor)", "distributors", [r"^VWR", r"^AVANTOR"])
add("Cole-Parmer", "distributors", [r"^COLE[- ]?PARMER"])
add("Thomas Scientific", "distributors", [r"^THOMAS SCIENTIFIC"])
add("Spectrum Chemical", "distributors", [r"^SPECTRUM CHEMICAL"])

# --- contract labs
add("Eurofins", "labs", [r"^EUROFINS"])
add("Pace Analytical", "labs", [r"^PACE ANALYTICAL"])
add("EMSL Analytical", "labs", [r"^EMSL"])
add("Babcock Laboratories", "labs", [r"^BABCOCK LAB", r"^E S BABCOCK"])
add("Enthalpy Analytical", "labs", [r"^ENTHALPY"])
add("SGS", "labs", [r"^SGS\b"])
add("Bureau Veritas", "labs", [r"^BUREAU VERITAS"])
add("ALS", "labs", [r"^ALS (ENVIRONMENTAL|GROUP|USA|SERVICES)"])
add("McCampbell Analytical", "labs", [r"^MCCAMPBELL"])
add("Alpha Analytical", "labs", [r"^ALPHA ANALYTICAL"])
add("Weck Laboratories", "labs", [r"^WECK LAB"])
add("BSK Associates", "labs", [r"^BSK (ASSOC|ANALYTICAL)"])
add("FGL Environmental", "labs", [r"^FGL ENV"])
add("Physis Environmental Laboratories", "labs", [r"^PHYSIS"])
add("Monterey Bay Analytical Services", "labs", [r"^MONTEREY BAY ANALYTICAL"])
add("Caltest Analytical Laboratory", "labs", [r"^CALTEST"])
add("Brooks Applied Labs", "labs", [r"^BROOKS APPLIED"])
add("Vista Analytical Laboratory", "labs", [r"^VISTA ANALYTICAL"])
add("Truesdail Laboratories", "labs", [r"^TRUESDAIL"])
add("Twining Laboratories", "labs", [r"^TWINING"])
add("Atmospheric Analysis & Consulting", "labs", [r"^ATMOSPHERIC ANALYSIS"])
add("Forensic Analytical", "labs", [r"^FORENSIC ANALYTICAL"])
add("Dellavalle Laboratory", "labs", [r"^DELLAVALLE"])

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
        self.rules = [(re.compile(p), name) for name, info in companies.items() for p in info["patterns"]]
        self.cache: dict[str, str | None] = {}

    def __call__(self, vendor: str):
        key = vendor.strip().upper()
        if key not in self.cache:
            self.cache[key] = next((name for rx, name in self.rules if rx.search(key)), None)
        return self.cache[key]
