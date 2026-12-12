def tags(text):
    return list({w for w in text.split() if w.startswith("#")})
