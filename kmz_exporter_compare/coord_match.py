# -*- coding: utf-8 -*-
"""Layer name pairing for coordinate compare (no QGIS dependency)."""

import re


def keyword_score(left_name, right_name):
    left = (left_name or "").strip().lower()
    right = (right_name or "").strip().lower()
    if not left or not right:
        return 0
    if left == right:
        return 1000 + len(left)
    if len(left) < 2 or len(right) < 2:
        return 0
    if left in right or right in left:
        return 500 + min(len(left), len(right))
    best = 0
    for token in re.split(r"[^\w]+", left, flags=re.UNICODE):
        if len(token) >= 2 and token in right:
            best = max(best, 100 + len(token))
    for token in re.split(r"[^\w]+", right, flags=re.UNICODE):
        if len(token) >= 2 and token in left:
            best = max(best, 100 + len(token))
    return best


def assign_one_to_one(pairs):
    """Pair each side at most once.

    ``pairs`` is a sequence of ``(distance, left, right)``. A negative
    distance is ignored. Mutual nearest pairs are locked first, then the
    remainder is scanned again, so one neighbor cannot hide an added,
    removed, or moved feature when a closer partner exists.
    """
    pending = []
    for item in pairs:
        if not item or len(item) < 3:
            continue
        try:
            dist = float(item[0])
        except (TypeError, ValueError):
            continue
        if dist < 0:
            continue
        pending.append((dist, item[1], item[2]))
    used_left = set()
    used_right = set()
    links = {}
    while pending:
        best_left = {}
        best_right = {}
        for dist, left, right in pending:
            if left in used_left or right in used_right:
                continue
            current = best_left.get(left)
            if current is None or dist < current[0] or (dist == current[0] and right < current[1]):
                best_left[left] = (dist, right)
            current = best_right.get(right)
            if current is None or dist < current[0] or (dist == current[0] and left < current[1]):
                best_right[right] = (dist, left)
        locked = []
        for left, (_dist, right) in best_left.items():
            other = best_right.get(right)
            if other is not None and other[1] == left:
                locked.append((left, right))
                used_right.add(right)
        if not locked:
            break
        for left, right in locked:
            used_left.add(left)
            links[left] = right
    return used_left, used_right, links
