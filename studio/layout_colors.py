"""Parse color values accepted by the layout property editors."""
import re


def parse_color(text: str) -> str | None:
    value = text.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value.lower()
    parts = value.split(",")
    if len(parts) != 3:
        return None
    components = []
    for part in parts:
        part = part.strip()
        if re.fullmatch(r"0[xX][0-9a-fA-F]{1,2}", part):
            number = int(part, 16)
        elif re.fullmatch(r"[0-9]{1,3}", part):
            number = int(part, 10)
        else:
            return None
        if number > 255:
            return None
        components.append(number)
    return "#{:02x}{:02x}{:02x}".format(*components)
