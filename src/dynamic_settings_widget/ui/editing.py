"""Koordiniert die temporär geöffneten Editorzeilen einer SettingsView."""


def _scope(row):
    scope = row.presentation.exclusive_scope
    ancestors = list(row.element.ancestors())
    if scope == "group":
        for node in ancestors:
            if node.type in ("group", "protected_group", "collapsible"):
                return node
        scope = "page"
    if scope == "page":
        return next((node for node in ancestors if node.type == "page"), None)
    return None


def _requires_close(owner, other):
    if not owner.presentation.exclusive_editing:
        return False
    scope = _scope(owner)
    return scope is None or any(node is scope for node in other.element.ancestors())


class EditCoordinator:
    def __init__(self):
        self.open_rows = {}

    def open(self, row):
        conflicts = self._conflicts(row)
        for other in conflicts:
            if not other.can_finish_edit():
                other.context.view.navigate_to(other.element.id)
                return False
        for other in conflicts:
            other.end_edit()
        self.open_rows[row] = None
        return True

    def _conflicts(self, row):
        return [other for other in self.open_rows if other is not row and (
            _requires_close(row, other) or _requires_close(other, row)
        )]

    def can_open_without_closing(self, row):
        if self._conflicts(row):
            return False
        self.open_rows[row] = None
        return True

    def forget(self, row):
        self.open_rows.pop(row, None)
