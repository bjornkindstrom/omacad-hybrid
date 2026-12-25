"""Roughly what a print weighs and how much filament it takes, without a slicer."""
import math

DENSITY = 1.24            # PLA, g/cm³
FILAMENT = 1.75           # mm
SHELL = 0.85              # mm of solid plastic behind every surface: two lines of wall, or some layers of top and bottom
INFILL = 0.15
ASSUMED = f"PLA, {SHELL:g} mm walls, {INFILL:.0%} infill, no supports or waste"


def printed_volume(volume: float, area: float) -> float:
    """mm³ of plastic in a body: its skin is solid and the rest is infill. A thin wall is all skin."""
    skin = min(volume, area * SHELL)
    return skin + (volume - skin) * INFILL


def grams(plastic_mm3: float) -> float:
    return plastic_mm3 / 1000.0 * DENSITY


def metres(plastic_mm3: float) -> float:
    return plastic_mm3 / (math.pi * (FILAMENT / 2.0) ** 2) / 1000.0


def describe(solids) -> str:
    """"≈ 23 g, 7.7 m" for some bodies' solids together."""
    plastic = sum(printed_volume(s.volume(), s.surface_area()) for s in solids)
    weight = grams(plastic)
    return f"≈ {weight:.{0 if weight >= 10 else 1}f} g, {metres(plastic):.1f} m"
