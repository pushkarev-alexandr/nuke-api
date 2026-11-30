import nuke


def findNextNodeName(name: str) -> str:
    number = 1
    while nuke.toNode(f"{name}{number}") is not None:
        number += 1
    return f"{name}{number}"
