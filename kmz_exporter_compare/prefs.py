# -*- coding: utf-8 -*-
"""Local preferences. They stay on this machine and are not part of a scheme."""

import json

from qgis.PyQt.QtCore import QSettings

GROUP = "KMZExporterCompare"

# key, default, tab id
DEFAULTS = {
    "export.count_popup": True,
    "export.other_bucket": True,
    "export.warn_partial": True,
    "export.show_note": True,
    "export.warn_label": True,
    "refmap.count_popup": True,
    "refmap.other_bucket": True,
    "refmap.warn_unmatched": True,
    "refmap.gpkg_qgz": True,
    "refmap.hide_pk": True,
    "refmap.hide_matched": True,
    "refmap.allow_multi": False,
    "manual.confirm_unmatched": True,
    "auto.confirm_overwrite": True,
    "coords.confirm_clear": True,
    "names.remember_path": True,
    "kedit.confirm_overwrite": True,
    "kedit.confirm_field": True,
}


def pref(key, default=None):
    if default is None:
        default = DEFAULTS.get(key, False)
    store = QSettings()
    store.beginGroup(GROUP)
    value = store.value("pref/" + key, default)
    store.endGroup()
    if isinstance(default, bool):
        if isinstance(value, str):
            return value.strip().lower() not in ("0", "false", "no", "")
        return bool(value)
    return value


def set_pref(key, value):
    store = QSettings()
    store.beginGroup(GROUP)
    store.setValue("pref/" + key, bool(value) if isinstance(DEFAULTS.get(key), bool) else value)
    store.endGroup()


def load_fid(page):
    from .fid_choice import FidSelection

    store = QSettings()
    store.beginGroup(GROUP)
    raw = store.value("fid/" + page, "") or ""
    store.endGroup()
    try:
        data = json.loads(str(raw)) if raw else {}
    except Exception:
        data = {}
    return FidSelection.from_dict(data)


def save_fid(page, selection):
    store = QSettings()
    store.beginGroup(GROUP)
    store.setValue("fid/" + page, json.dumps(selection.to_dict(), ensure_ascii=False))
    store.endGroup()
