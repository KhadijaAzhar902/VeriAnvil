def discount(price, percent):
    if price < 0:
        raise ValueError("negative price")
    if percent < 0 or percent > 100:
        raise ValueError("bad percent")
    return round(price * (100 - percent) / 100, 2)
