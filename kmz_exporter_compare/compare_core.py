# -*- coding: utf-8 -*-
"""Pair features by distance and by name. No QGIS imports, so tests can run it."""

STATUS_ONLY_QGIS = "only_qgis"
STATUS_ONLY_KMZ = "only_kmz"
STATUS_MOVED = "moved"


def layer_field_issues(qgis_by_name, kmz_by_name):
    """Compare layer names and ordered field lists.

    qgis_by_name / kmz_by_name: {name: [field, ...]}.
    Returns a list of issue dicts with keys: kind, layer, detail.
    kind is only_qgis, only_kmz, fields_only_qgis, fields_only_kmz, or field_order.
    """
    issues = []
    qgis_names = {(name or "").strip(): fields for name, fields in (qgis_by_name or {}).items() if (name or "").strip()}
    kmz_names = {(name or "").strip(): fields for name, fields in (kmz_by_name or {}).items() if (name or "").strip()}
    qgis_fold = {name.casefold(): name for name in qgis_names}
    kmz_fold = {name.casefold(): name for name in kmz_names}
    for folded, name in sorted(qgis_fold.items(), key=lambda item: item[1].casefold()):
        if folded not in kmz_fold:
            issues.append({
                "kind": "only_qgis",
                "layer": name,
                "qgis": name,
                "kmz": "",
                "detail": "",
            })
    for folded, name in sorted(kmz_fold.items(), key=lambda item: item[1].casefold()):
        if folded not in qgis_fold:
            issues.append({
                "kind": "only_kmz",
                "layer": name,
                "qgis": "",
                "kmz": name,
                "detail": "",
            })
    for folded in sorted(set(qgis_fold) & set(kmz_fold), key=lambda key: qgis_fold[key].casefold()):
        q_name = qgis_fold[folded]
        k_name = kmz_fold[folded]
        q_fields = list(qgis_names.get(q_name) or [])
        k_fields = list(kmz_names.get(k_name) or [])
        q_set = {item.casefold(): item for item in q_fields if item}
        k_set = {item.casefold(): item for item in k_fields if item}
        only_q = [q_set[key] for key in q_set if key not in k_set]
        only_k = [k_set[key] for key in k_set if key not in q_set]
        if only_q:
            issues.append({
                "kind": "fields_only_qgis",
                "layer": q_name,
                "qgis": q_name,
                "kmz": k_name,
                "detail": ", ".join(only_q),
            })
        if only_k:
            issues.append({
                "kind": "fields_only_kmz",
                "layer": q_name,
                "qgis": q_name,
                "kmz": k_name,
                "detail": ", ".join(only_k),
            })
        shared_q = [name for name in q_fields if name and name.casefold() in k_set]
        shared_k = [name for name in k_fields if name and name.casefold() in q_set]
        shared_q_fold = [name.casefold() for name in shared_q]
        shared_k_fold = [name.casefold() for name in shared_k]
        if shared_q_fold != shared_k_fold and (shared_q or shared_k):
            issues.append({
                "kind": "field_order",
                "layer": q_name,
                "qgis": q_name,
                "kmz": k_name,
                "detail": "QGIS: {0} | KMZ: {1}".format(
                    " → ".join(shared_q) if shared_q else "—",
                    " → ".join(shared_k) if shared_k else "—",
                ),
            })
    return issues


def _fold_path(path):
    out = []
    for part in path or ():
        text = (part or "").strip()
        if text:
            out.append(text.casefold())
    return tuple(out)


def _path_label(path):
    parts = [(part or "").strip() for part in path or () if (part or "").strip()]
    return " / ".join(parts)


def _index_paths(items):
    """First original path wins when two paths differ only by case."""
    folded = {}
    labels = {}
    for path in items or ():
        key = _fold_path(path)
        if not key or key in folded:
            continue
        folded[key] = tuple((part or "").strip() for part in path if (part or "").strip())
        labels[key] = _path_label(folded[key])
    return folded, labels


def layer_path_issues(qgis_groups, qgis_layers, kmz_groups, kmz_layers):
    """Compare layer-tree paths. Container folders that match a QGIS group are silent.

    qgis_layers / kmz_layers map a path tuple to a field list, or None when the
    KMZ folder has no placemarks (an empty layer). Fields that were not written
    into the KMZ are not reported as QGIS-only. Shared fields are still checked
    for order. Same leaf names stay distinct because the path includes groups.
    """
    group_fold, group_label = _index_paths(qgis_groups)
    kmz_group_fold, kmz_group_label = _index_paths(kmz_groups)
    qgis_fold = {}
    qgis_fields = {}
    qgis_label = {}
    for path, fields in (qgis_layers or {}).items():
        key = _fold_path(path)
        if not key or key in qgis_fold:
            continue
        qgis_fold[key] = path
        qgis_fields[key] = list(fields or [])
        qgis_label[key] = _path_label(path)
    kmz_fold = {}
    kmz_fields = {}
    kmz_label = {}
    for path, fields in (kmz_layers or {}).items():
        key = _fold_path(path)
        if not key or key in kmz_fold:
            continue
        kmz_fold[key] = path
        kmz_fields[key] = None if fields is None else list(fields)
        kmz_label[key] = _path_label(path)

    issues = []
    for key in sorted(qgis_fold, key=lambda item: qgis_label[item].casefold()):
        if key in kmz_fold:
            continue
        issues.append({
            "kind": "only_qgis",
            "layer": qgis_label[key],
            "qgis": qgis_label[key],
            "kmz": "",
            "detail": "",
        })
    for key in sorted(kmz_fold, key=lambda item: kmz_label[item].casefold()):
        if key in qgis_fold:
            continue
        issues.append({
            "kind": "only_kmz",
            "layer": kmz_label[key],
            "qgis": "",
            "kmz": kmz_label[key],
            "detail": "",
        })
    for key in sorted(kmz_group_fold, key=lambda item: kmz_group_label[item].casefold()):
        if key in group_fold or key in qgis_fold:
            continue
        issues.append({
            "kind": "only_kmz_group",
            "layer": kmz_group_label[key],
            "qgis": "",
            "kmz": kmz_group_label[key],
            "detail": "",
        })
    for key in sorted(set(qgis_fold) & set(kmz_fold), key=lambda item: qgis_label[item].casefold()):
        left = qgis_fields.get(key) or []
        right = kmz_fields.get(key)
        if right is None:
            continue
        if not right and left:
            issues.append({
                "kind": "kmz_no_fields",
                "layer": qgis_label[key],
                "qgis": qgis_label[key],
                "kmz": kmz_label[key],
                "detail": "",
            })
            continue
        q_set = {item.casefold(): item for item in left if item}
        k_set = {item.casefold(): item for item in right if item}
        only_k = [k_set[name] for name in k_set if name not in q_set]
        if only_k:
            issues.append({
                "kind": "fields_only_kmz",
                "layer": qgis_label[key],
                "qgis": qgis_label[key],
                "kmz": kmz_label[key],
                "detail": ", ".join(only_k),
            })
        shared_q = [name for name in left if name and name.casefold() in k_set]
        shared_k = [name for name in right if name and name.casefold() in q_set]
        if [name.casefold() for name in shared_q] != [name.casefold() for name in shared_k] and (shared_q or shared_k):
            issues.append({
                "kind": "field_order",
                "layer": qgis_label[key],
                "qgis": qgis_label[key],
                "kmz": kmz_label[key],
                "detail": "QGIS: {0} | KMZ: {1}".format(
                    " → ".join(shared_q) if shared_q else "—",
                    " → ".join(shared_k) if shared_k else "—",
                ),
            })
    return issues


def _separated(a, b, tolerance):
    ab = a.get("bbox")
    bb = b.get("bbox")
    if not ab or not bb:
        return False
    return (
        ab[2] + tolerance < bb[0]
        or bb[2] + tolerance < ab[0]
        or ab[3] + tolerance < bb[1]
        or bb[3] + tolerance < ab[1]
    )


def classify(src, dst, tolerance, distance):
    """Split features into only-QGIS, only-KMZ, and same-name-but-moved.

    src and dst items are dicts with id, name, payload, and an optional bbox
    (xmin, ymin, xmax, ymax). distance(payload, payload) returns a number in
    the same unit as tolerance. Empty names are never treated as the same object.
    """
    near_src = set()
    near_dst = set()
    for i, left in enumerate(src):
        for j, right in enumerate(dst):
            if _separated(left, right, tolerance):
                continue
            try:
                gap = distance(left["payload"], right["payload"])
            except Exception:  # nosec B112
                continue
            if gap <= tolerance:
                near_src.add(i)
                near_dst.add(j)

    leftover = {}
    for j, right in enumerate(dst):
        if j in near_dst:
            continue
        name = (right.get("name") or "").strip()
        if not name:
            continue
        leftover.setdefault(name, []).append(j)

    only_src = []
    moved = []
    used_dst = set()
    for i, left in enumerate(src):
        if i in near_src:
            continue
        name = (left.get("name") or "").strip()
        pick = None
        best = None
        for j in leftover.get(name, []):
            if j in used_dst:
                continue
            try:
                gap = distance(left["payload"], dst[j]["payload"])
            except Exception:  # nosec B112
                continue
            if best is None or gap < best:
                best = gap
                pick = j
        if pick is None:
            only_src.append(left)
            continue
        used_dst.add(pick)
        moved.append({
            "src": left,
            "dst": dst[pick],
            "distance": best,
        })

    only_dst = [
        right for j, right in enumerate(dst)
        if j not in near_dst and j not in used_dst
    ]
    return only_src, only_dst, moved
