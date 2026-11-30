import re


def replaceHashes(filename: str) -> str:
    return re.sub(r"#+", lambda match: f"%0{len(match[0])}d", filename)
