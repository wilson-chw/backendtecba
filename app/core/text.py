SUSPICIOUS_MOJIBAKE_MARKERS = ("Ã", "Â", "â", "ðŸ")


def looks_like_mojibake(value: str | None) -> bool:
    return bool(value) and any(marker in value for marker in SUSPICIOUS_MOJIBAKE_MARKERS)


def repair_mojibake(value: str | None) -> str | None:
    if value is None or not looks_like_mojibake(value):
        return value

    for source_encoding in ("latin1", "cp1252"):
        try:
            repaired = value.encode(source_encoding).decode("utf-8")
        except UnicodeError:
            continue
        if repaired != value:
            return repaired

    return value
