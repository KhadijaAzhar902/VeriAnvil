def parse_port(text):
    if not text.isdigit() or not 1 <= int(text) <= 65535:
        raise ValueError("port must be between 1 and 65535")
    return int(text)
