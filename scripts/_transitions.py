"""Shared transition specifications for the HTML stage and editable PowerPoint."""
from xml.etree import ElementTree as ET

# Direction is the direction of travel of the wipe edge, in Office notation.
# Keep a little more room for full-bleed photos and quiet section openers.
_ANNUAL = {
    "swiss": ("r", 214), "consult": ("fade", 166), "keynote": ("fade", 192),
    "blue": ("l", 244), "linen": ("fade", 208), "finance": ("u", 228),
}
_STUDY = {
    "ice-fog": ("fade", 178), "mint-glass": ("fade", 190),
    "deep-aurora": ("fade", 198), "titanium": ("r", 210),
    "amber": ("u", 228), "cobalt": ("fade", 156), "orchid": ("fade", 200),
    "rose": ("fade", 206), "aurora-silk": ("d", 264),
}


def edition_lead(book, number):
    """Advance the entrance sequence without changing the spacing within a group."""
    if book == "coast":
        # Text-only spreads have no camera move to carry the first half second.
        return 470 if number in (3, 5) else 0
    if book == "dial":
        return 90 if number in (1, 2, 4) else 120
    return 65 if book == "clay" else 0


def sample_transition(profile, number):
    if profile == "clay":
        return "fade", 220 if number in (1, 5, 6, 8) else 182
    if profile == "dial":
        return ("l", 274) if number in (1, 2, 4) else ("fade", 158)
    if profile == "coast":
        return "fade", 345 if number in (1, 8) else 216
    family, _, key = profile.partition("/")
    if family == "annual":
        kind, ms = _ANNUAL[key]
        return kind, ms if number in (1, 3, 10, 14) else max(150, ms - 18)
    if family == "study":
        kind, ms = _STUDY[key]
        return kind, ms if number in (1, 3, 8) else max(150, ms - 12)
    raise ValueError("未知样稿动效 " + profile)


def transition_xml(kind, ms):
    if not ms:
        return ""
    effects = {"fade": "<p:fade/>", "push": '<p:push dir="l"/>'}
    if kind in ("l", "r", "u", "d"):
        effect = f'<p:wipe dir="{kind}"/>'
    else:
        effect = effects[kind]
    return ('<p:transition xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            f'mc:Ignorable="p14" spd="{"fast" if ms<500 else "med"}" p14:dur="{ms}">'
            + effect + '</p:transition>')


def sample_transition_xml(profile, number):
    # Preserve the prefix referenced by mc:Ignorable on ElementTree round trips.
    ET.register_namespace("p14", "http://schemas.microsoft.com/office/powerpoint/2010/main")
    ET.register_namespace("mc", "http://schemas.openxmlformats.org/markup-compatibility/2006")
    return transition_xml(*sample_transition(profile, number))
