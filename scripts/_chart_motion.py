"""Shared timeline for SVG marks and native PowerPoint chart builds."""
from dataclasses import dataclass
from _theme_direction import DIRECTIONS


@dataclass(frozen=True)
class Cue:
    start: int
    duration: int
    effect: str

    @property
    def end(self):
        return self.start + self.duration

    def attrs(self, kind, group, travel=0):
        return (f'data-anim="chart-{kind}" data-chart-group="{group}" '
                f'data-anim-delay="{self.start}" data-anim-dur="{self.duration}" '
                f'data-travel="{travel}"')


def chart_cues(mode, key, count, duration, series_count=2):
    if duration == 0:
        return []
    pace = {"swiss": .91, "consult": 1, "deep-aurora": 1.12,
            "light-trails":1.08, "avant-collage":.8, "sunset-story":1.3, "liquid-chrome":.96}.get(key, 1)
    direction=DIRECTIONS.get(key)
    if direction:
        pace=direction.tempo
    pace *= min(1.18, max(.84, (duration/460)**.4))
    def cue(start, length, effect):
        return Cue(round(start*pace), round(length*pace), effect)
    if mode == "trend":
        # Both years travel at the same speed. The reference series leads.
        lead = {"swiss": 300, "consult": 550, "deep-aurora": 215}.get(key, 360)
        if direction:
            lead=direction.series_delay
        return [cue(170+j*lead, 960, "wipe(right)") for j in range(series_count)]
    if mode in ("comparison","diverging"):
        gap=direction.stagger if direction else 260
        return [cue(190+i*gap, 535, "wipe(up)") for i in range(count)]
    if mode == "bridge":
        return [cue(160+i*365, 315, "wipe(up)") for i in range(count-1)] + [
            cue(240+(count-1)*365, 450, "box(out)" if key=="deep-aurora" else "wipe(up)")]
    return []


def point_cue(cue, index, count):
    return Cue(cue.start+round(cue.duration*index/(count-1)), 155, "fade")


def segment_cue(cue, index, count):
    start = point_cue(cue,index,count).start
    return Cue(start, point_cue(cue,index+1,count).start-start, "wipe(right)")
