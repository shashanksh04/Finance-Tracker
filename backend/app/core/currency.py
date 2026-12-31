CURRENCY_SYMBOLS = {
    "USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥",
    "CAD": "C$", "AUD": "A$", "SGD": "S$", "CHF": "Fr", "CNY": "¥",
}


def currency_symbol(code: str) -> str:
    """What to write in front of an amount: the symbol, or the code when it has none here."""
    return CURRENCY_SYMBOLS.get(code, f"{code} ")


def get_currency_code(user) -> str:
    return (user.settings or {}).get("currency", "USD") if user else "USD"
