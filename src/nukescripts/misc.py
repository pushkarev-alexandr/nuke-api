import nuke


def clear_selection_recursive(group: nuke.Group | None = None) -> None:
    current = nuke.root() if group is None else group
    for node in current.selectedNodes():
        node.setSelected(False)
    for node in current.nodes():
        if isinstance(node, nuke.Group):
            clear_selection_recursive(node)
