"""Art direction for the automatic report renderer. Positions use the 1920 × 1080 stage."""
from typing import NamedTuple


class Direction(NamedTuple):
    opening: str
    metric: str
    sequence: str
    table: str
    chart: str
    closing: str
    entrance: str
    tempo: float
    transition: int
    series_delay: int
    stagger: int


DIRECTIONS = {
    "swiss":       Direction("grid", "cut", "index", "left", "left", "rail", "wipe(right)", .89, 265, 290, 175),
    "consult":     Direction("steps", "brief", "brief", "right", "right", "list", "wipe(down)", 1, 325, 545, 300),
    "keynote":     Direction("stage", "center", "center", "center", "center", "center", "box(out)", 1.12, 455, 230, 135),
    "blue":        Direction("horizon", "band", "ladder", "banner", "split", "list", "wipe(up)", .99, 315, 410, 255),
    "linen":       Direction("sun", "margin", "margin", "left", "left", "diary", "fade", 1.16, 480, 490, 320),
    "finance":     Direction("fan", "brief", "panels", "strip", "right", "split", "wipe(right)", .95, 305, 480, 230),
    "ice-fog":     Direction("planes", "margin", "ladder", "right", "split", "list", "wipe(up)", 1.05, 370, 315, 250),
    "mint-glass":  Direction("glass", "panel", "panels", "inset", "left", "split", "box(out)", 1.02, 385, 270, 210),
    "deep-aurora": Direction("orbit", "center", "center", "center", "center", "center", "fade", 1.1, 430, 215, 165),
    "titanium":    Direction("alloy", "cut", "index", "strip", "left", "rail", "wipe(down)", .87, 240, 375, 190),
    "amber":       Direction("beam", "panel", "ladder", "left", "right", "diary", "wipe(right)", 1.04, 345, 530, 330),
    "cobalt":      Direction("fold", "band", "panels", "banner", "split", "rail", "wipe(up)", .92, 275, 345, 200),
    "orchid":      Direction("petals", "panel", "ladder", "inset", "right", "center", "box(out)", 1.08, 405, 245, 185),
    "rose":        Direction("arch", "margin", "margin", "right", "left", "diary", "fade", 1.14, 465, 450, 270),
    "aurora-silk": Direction("silk", "center", "panels", "center", "center", "split", "fade", 1.19, 505, 260, 150),
}
