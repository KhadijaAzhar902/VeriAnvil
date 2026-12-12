UNITS = {"s": 1, "m": 60, "h": 3600}


def parse_duration(text):
    number, unit = text[:-1], text[-1:]
    if unit not in UNITS or not number.isdigit():
        raise ValueError("invalid duration: " + repr(text))
    return int(number) * UNITS[unit]
