# -*- coding: utf-8 -*-
"""Which layers write a FID field. Default is none.

Turning the switch off clears every tick. Turning it on again also starts
from none, so the export count goes back to 0.
"""


class FidSelection(object):
    def __init__(self, enabled=False, checked=None):
        self.enabled = bool(enabled)
        self.checked = set(checked or ())

    def set_enabled(self, on):
        """Off clears the ticks. On, when it was off, also starts from none."""
        on = bool(on)
        if on == self.enabled:
            if not on:
                self.checked.clear()
            return
        self.enabled = on
        self.checked.clear()

    def set_layer(self, layer_id, on):
        if not self.enabled or not layer_id:
            return
        if on:
            self.checked.add(layer_id)
        else:
            self.checked.discard(layer_id)

    def exports(self, layer_id):
        return bool(self.enabled and layer_id in self.checked)

    def exported_ids(self):
        if not self.enabled:
            return set()
        return set(self.checked)

    def summary(self, layer_ids):
        """(layers that can carry FID, layers that will write it)."""
        ids = [layer_id for layer_id in (layer_ids or []) if layer_id]
        chosen = sum(1 for layer_id in ids if self.exports(layer_id))
        return len(ids), chosen

    def prune(self, layer_ids):
        live = set(layer_id for layer_id in (layer_ids or []) if layer_id)
        self.checked &= live

    def to_dict(self):
        return {"enabled": bool(self.enabled), "ids": sorted(self.checked)}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            return cls()
        return cls(bool(data.get("enabled")), data.get("ids") or [])


def fid_field_name(names):
    """The layer field named FID, or '' when the layer has none."""
    for name in names or ():
        text = str(name or "").strip()
        if text.casefold() == "fid":
            return text
    return ""


def _column_is_fid(src, exp):
    return (src or "") == "__fid__" or (src or "").casefold() == "fid" or (exp or "").casefold() == "fid"


def apply_fid_columns(columns, existing, enabled, mode="id"):
    """Keep, drop, or add the FID column.

    mode 'field' writes the layer's own FID field and never a second id column.
    mode 'id' still appends the synthetic feature id when the layer has no FID column.
    """
    columns = list(columns or [])
    if mode == "field":
        kept = [(src, exp) for src, exp in columns if not _column_is_fid(src, exp)]
        if existing and enabled:
            kept.append((existing, existing))
        return kept
    if enabled and not any(_column_is_fid(src, exp) for src, exp in columns):
        return columns + [("__fid__", "FID")]
    return columns


def ref_display_path(path, name=""):
    """Layer name first, then parent folders toward the root.

    A folder A that holds layer B is shown as B / A, so the layer name stays
    visible when the list is narrow.
    """
    parts = [str(part).strip() for part in (path or ()) if str(part).strip()]
    if not parts and str(name or "").strip():
        parts = [str(name).strip()]
    return " / ".join(reversed(parts))
