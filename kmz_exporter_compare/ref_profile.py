# -*- coding: utf-8 -*-
"""Reference KMZ/KML profiles for the field-match export mode."""

import os
import re
import xml.etree.ElementTree as ET  # nosec B405
from difflib import SequenceMatcher
import typing

if typing.TYPE_CHECKING:
    # For static checks only. At run time _need_qgis() binds these names, because
    # engine.py needs QGIS and this module is also used without it.
    from .engine import (  # noqa: F401
        _get_all_styles_by_id,
        _kml_document_name,
        _kml_find_document,
        _kml_find_folders,
        _kml_find_placemarks,
        _kml_folder_has_nested_container,
        _kml_folder_name,
        _kml_has_geometry,
        _kml_placemark_description_inner_xml,
        _kmz_get_kml_root,
        _shared_style_from_placemark,

    )


def tr(text):
    # The translation catalog loads QGIS, so it is imported only when a message is needed.
    try:
        from .i18n import tr as translate
    except ImportError:
        return text

    return translate(text)

# engine.py needs QGIS. These names are imported on first use so that the
# matching functions in this module keep working in the QGIS-free unit tests.
_ENGINE_NAMES = frozenset((
    "KML_NS",
    "_get_all_styles_by_id",
    "_kml_document_name",
    "_kml_find_document",
    "_kml_find_folders",
    "_kml_find_placemarks",
    "_kml_folder_has_nested_container",
    "_kml_folder_name",
    "_kml_has_geometry",
    "_kml_placemark_description_inner_xml",
    "_kml_placemarks_geom_kind",
    "_kmz_get_kml_root",
    "_placemark_style_url_static",
    "_shared_style_from_placemark",
))


def _need_qgis():
    """Bind the engine helpers. engine.py needs QGIS, so this runs only for reference files."""
    if "_kmz_get_kml_root" in globals():
        return
    from . import engine

    for name in _ENGINE_NAMES:
        globals()[name] = getattr(engine, name)


def __getattr__(name):
    if name in _ENGINE_NAMES:
        from . import engine
        return getattr(engine, name)
    raise AttributeError("module {!r} has no attribute {!r}".format(__name__, name))


_PLACEHOLDER_RE = re.compile(r"\$\[([^\]]+)\]")
_SPLIT_RE = re.compile(r"[^0-9a-zA-Z\u4e00-\u9fff]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# Generic words that mean the same in both languages. They carry little
# information on their own, so field names are compared by what is left of them.
_CONCEPT_WORDS = {
    "name": ("name", "names", "title", "名称", "名字", "名"),
    "code": ("code", "codes", "编码", "代码", "代号"),
    "number": ("number", "num", "no", "编号", "序号", "id", "ids"),
    "type": ("type", "types", "category", "类别", "类型", "分类", "种类"),
    "length": ("length", "len", "长度"),
    "remark": ("remark", "remarks", "memo", "note", "notes", "comment", "comments", "备注", "说明", "注释"),
    "address": ("address", "addr", "地址"),
    "color": ("color", "colour", "颜色"),
    "date": ("date", "日期"),
    "level": ("level", "grade", "等级", "级别"),
}
_CONCEPT_LOOKUP = {word.casefold(): concept for concept, words in _CONCEPT_WORDS.items() for word in words}
_CONCEPT_WORDS_SORTED = sorted(_CONCEPT_LOOKUP, key=len, reverse=True)

# A field pair needs at least this score to be matched automatically.
FIELD_MIN_SCORE = 68
# Best and second best closer than this are equally plausible: leave it to the user.
FIELD_MIN_MARGIN = 5


def _local(el):
    tag = getattr(el, "tag", None)
    if not isinstance(tag, str):
        return ""
    return tag.split("}")[-1] if "}" in tag else tag


def _child_local(parent, name):
    if parent is None:
        return None
    for child in list(parent):
        if _local(child) == name:
            return child
    return None


def _text_of(el):
    return (el.text or "").strip() if el is not None else ""


def _copy_xml(el):
    return ET.fromstring(ET.tostring(el))  # nosec B314


def _schema_fields(doc):
    """schema id -> {field name: displayName} from Document-level Schema elements."""
    out = {}
    if doc is None:
        return out
    for el in doc.iter():
        if _local(el) != "Schema":
            continue
        sid = (el.get("id") or el.get("name") or "").strip()
        if not sid:
            continue
        fields = {}
        for child in el:
            if _local(child) != "SimpleField":
                continue
            name = (child.get("name") or "").strip()
            if not name:
                continue
            display = ""
            for sub in child:
                if _local(sub) == "displayName":
                    display = _text_of(sub)
                    break
            fields[name] = display or name
        out[sid] = fields
    return out


def _extended_fields(pm, schemas):
    """Ordered fields from the first ExtendedData block of a Placemark."""
    ext = None
    for el in pm.iter():
        if _local(el) == "ExtendedData":
            ext = el
            break
    if ext is None:
        return []
    rows = []
    seen = set()

    def add(name, display, kind):
        name = (name or "").strip()
        if not name or name in seen:
            return
        seen.add(name)
        rows.append({
            "name": name,
            "display": (display or name).strip() or name,
            "kind": kind,
        })

    for child in list(ext):
        local = _local(child)
        if local == "Data":
            name = (child.get("name") or "").strip()
            display = ""
            for sub in child:
                if _local(sub) == "displayName":
                    display = _text_of(sub)
                    break
            add(name, display, "data")
        elif local == "SimpleData":
            add(child.get("name"), child.get("name"), "simple")
        elif local == "SchemaData":
            schema_url = (child.get("schemaUrl") or "").strip()
            sid = schema_url[1:] if schema_url.startswith("#") else schema_url
            schema = schemas.get(sid) or {}
            for sub in child:
                if _local(sub) != "SimpleData":
                    continue
                name = (sub.get("name") or "").strip()
                add(name, schema.get(name) or name, "schema")
    return rows


def _description_fields(pm):
    inner = _kml_placemark_description_inner_xml(pm) or ""
    names = []
    for match in _PLACEHOLDER_RE.finditer(inner):
        raw = (match.group(1) or "").strip()
        if raw.startswith("ExtendedData/"):
            raw = raw.split("/", 1)[1]
        if not raw or raw in ("name", "description"):
            continue
        if raw not in names:
            names.append(raw)
    return [{"name": name, "display": name, "kind": "description"} for name in names]


def fields_from_placemark(pm, schemas):
    _need_qgis()
    rows = _extended_fields(pm, schemas)
    if rows:
        return rows
    return _description_fields(pm)


def _style_flags(root, folder, pm, all_styles=None):
    _need_qgis()
    if all_styles is None:
        all_styles = _get_all_styles_by_id(root) if root is not None else {}
    info = _shared_style_from_placemark(pm, all_styles) if pm is not None else {
        "normal_style": None, "highlight_style": None, "stylemap": None,
        "is_stylemap": False, "debug": "",
    }
    normal = info.get("normal_style")
    stylemap = info.get("stylemap")
    flags = {"icon": False, "line": False, "poly": False, "balloon": False,
             "stylemap": bool(stylemap or info.get("is_stylemap")), "inline": False}
    candidates = []
    if normal is not None:
        candidates.append(normal)
    if stylemap is not None:
        candidates.append(stylemap)
    if pm is not None:
        inline = _child_local(pm, "Style")
        if inline is not None:
            candidates.append(inline)
            flags["inline"] = True
    for style_el in candidates:
        for el in style_el.iter():
            local = _local(el)
            if local == "IconStyle":
                flags["icon"] = True
            elif local == "LineStyle":
                flags["line"] = True
            elif local == "PolyStyle":
                flags["poly"] = True
            elif local == "BalloonStyle":
                flags["balloon"] = True
    return flags, normal, stylemap


def _style_id_from_url(text):
    """Style id inside a styleUrl such as '#road' or 'doc.kml#road'. '' when it points elsewhere."""
    raw = (text or "").strip()
    if "#" in raw:
        return raw.rsplit("#", 1)[1].strip()
    return ""


def _balloon_from_style(style_el):
    if style_el is None:
        return None
    for el in style_el.iter():
        if _local(el) == "BalloonStyle":
            try:
                return _copy_xml(el)
            except Exception:
                return None
    return None


def _balloon_by_id(style_id, all_styles, depth=0):
    """BalloonStyle of a shared Style, or of a style behind a StyleMap."""
    if not style_id or depth > 4:
        return None
    el = all_styles.get(style_id)
    if el is None:
        return None
    tag = (el.tag or "").lower() if isinstance(el.tag, str) else ""
    if "stylemap" not in tag:
        return _balloon_from_style(el)
    for pair in el:
        if _local(pair) != "Pair":
            continue
        balloon = _balloon_from_style(_child_local(pair, "Style"))
        if balloon is None:
            ref = _style_id_from_url(_text_of(_child_local(pair, "styleUrl")))
            balloon = _balloon_by_id(ref, all_styles, depth + 1)
        if balloon is not None:
            return balloon
    return None


def resolve_balloon(pm, ancestors, all_styles):
    """The BalloonStyle Google Earth shows for this placemark, or None.

    Checked in Google Earth's order: the placemark's own Style, its styleUrl
    (plain Style or StyleMap), then the Style of each enclosing folder and document.
    """
    if pm is not None:
        balloon = _balloon_from_style(_child_local(pm, "Style"))
        if balloon is not None:
            return balloon
        style_id = _style_id_from_url(_text_of(_child_local(pm, "styleUrl")))
        balloon = _balloon_by_id(style_id, all_styles)
        if balloon is not None:
            return balloon
    for folder in ancestors or ():
        balloon = _balloon_from_style(_child_local(folder, "Style"))
        if balloon is not None:
            return balloon
    return None


def balloon_text(balloon):
    """Text template of a BalloonStyle. None when the style has no <text> element."""
    if balloon is None:
        return None
    text_el = _child_local(balloon, "text")
    if text_el is None:
        return None
    return _text_of(text_el)


def balloon_shows_description(balloon):
    """Google Earth fills in the description only where a balloon has $[description].

    A BalloonStyle without <text> uses the default balloon, which shows it.
    """
    if balloon is None:
        return True
    text_el = _child_local(balloon, "text")
    if text_el is None:
        return True
    return "$[description]" in _text_of(text_el).lower()


def reference_summary_state(descriptions, balloon):
    """(has_summary, reusable_description) for one reference layer.

    has_summary tells whether the reference balloon shows a field table: either a
    table written into the description, or Google Earth's own table of the
    ExtendedData when there is no description at all.
    """
    texts = [text or "" for text in descriptions or ()]
    filled = [text for text in texts if text.strip()]
    shows = balloon_shows_description(balloon)
    has_table = any("<table" in text.lower() for text in filled)
    if filled:
        has_summary = bool(shows and has_table)
    else:
        has_summary = bool(shows)
    template = ""
    if filled and not has_table:
        # Values written into one feature's description would be wrong for every
        # other feature. Reuse the text only when it is a template or the same
        # for every feature.
        if "$[" in filled[0] or (len(filled) > 1 and len(set(filled)) == 1):
            template = filled[0]
    return has_summary, template


def _style_summary_text(flags, balloon=None):
    parts = []
    if flags.get("icon"):
        parts.append(tr("图标"))
    if flags.get("line"):
        parts.append(tr("线"))
    if flags.get("poly"):
        parts.append(tr("面"))
    if balloon is not None or flags.get("balloon"):
        parts.append(tr("气球"))
    if not parts:
        return tr("默认样式")
    return " / ".join(parts)


def _ref_geom_kind(placemarks):
    """点, 线, 面, 混合 or — for the placemarks of one reference folder.

    A LinearRing only bounds a Polygon, so it does not make a layer mixed.
    """
    kinds = set()
    for pm in placemarks or []:
        for el in pm.iter():
            local = _local(el)
            if local == "Point":
                kinds.add("点")
            elif local in ("LineString", "Track"):
                kinds.add("线")
            elif local == "Polygon":
                kinds.add("面")
    if not kinds:
        return "—"
    if len(kinds) > 1:
        return "混合"
    return kinds.pop()


def load_reference(path):
    """Return a JSON-friendly profile plus XML templates for one KMZ/KML."""
    if not path or not os.path.isfile(path):
        raise ValueError(tr("请先选择参考 KMZ/KML。"))
    _need_qgis()
    root, _raw = _kmz_get_kml_root(path)
    if root is None:
        raise ValueError(tr("无法读取参考 KMZ/KML。"))
    doc = _kml_find_document(root)
    if doc is None:
        doc = root
    schemas = _schema_fields(doc)
    all_styles = _get_all_styles_by_id(root)
    layers = []

    def recurse(parent, prefix, ancestors):
        for folder in _kml_find_folders(parent):
            name = _kml_folder_name(folder) or tr("（未命名）")
            path_here = prefix + (name,)
            with_geom = [pm for pm in _kml_find_placemarks(folder) if _kml_has_geometry(pm)]
            is_layer = bool(with_geom) and not _kml_folder_has_nested_container(folder)
            if is_layer:
                template = with_geom[0]
                # Features of one folder share the style, so the first balloon found is theirs.
                balloon = None
                for pm in with_geom[:200]:
                    balloon = resolve_balloon(pm, (folder,) + ancestors, all_styles)
                    if balloon is not None:
                        break
                descriptions = [_kml_placemark_description_inner_xml(pm) or "" for pm in with_geom[:50]]
                has_summary, desc_template = reference_summary_state(descriptions, balloon)
                flags, _normal, _stylemap = _style_flags(root, folder, template, all_styles)
                layers.append({
                    "path": path_here,
                    "name": name,
                    "display": name,
                    "level": len(path_here) - 1,
                    "geom": _ref_geom_kind(with_geom),
                    "count": len(with_geom),
                    "fields": fields_from_placemark(template, schemas),
                    "template": template,
                    "folder": folder,
                    "description": descriptions[0] if descriptions else "",
                    "flags": flags,
                    "style_text": _style_summary_text(flags, balloon),
                    "balloon": balloon,
                    "balloon_text": balloon_text(balloon),
                    "has_summary": has_summary,
                    "desc_template": desc_template,
                })
            recurse(folder, path_here, (folder,) + ancestors)

    recurse(doc, (), ())
    return {
        "path": os.path.abspath(path),
        "root_name": _kml_document_name(root),
        "layers": layers,
    }


def _norm(text):
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(text or "")).casefold()


def _geom_compatible(qgis_geom, ref_geom):
    """Lines go with lines, points with points. Mixed or unknown types go with anything."""
    if not qgis_geom or not ref_geom or qgis_geom in ("—", "混合") or ref_geom in ("—", "混合"):
        return True
    return qgis_geom == ref_geom


def _segments(text):
    return {part.casefold() for part in _SPLIT_RE.split(str(text or "")) if len(part) >= 2}


def layer_name_score(qgis, ref, fuzzy=False):
    """Name evidence only. Same name or path scores 100+, fuzzy likeness 40-80, none 0."""
    qname = qgis.get("name") or ""
    rname = ref.get("name") or ""
    if "/".join(qgis.get("path") or ()) == "/".join(ref.get("path") or ()):
        return 104
    qname_n, rname_n = _norm(qname), _norm(rname)
    if qname_n and qname_n == rname_n:
        return 100
    if not fuzzy or not qname_n or len(qname_n) < 2:
        return 0
    best = 0
    short, long_ = (qname_n, rname_n) if len(qname_n) <= len(rname_n) else (rname_n, qname_n)
    if len(short) >= 2 and short in long_:
        best = 60 + int(20 * len(short) / max(1, len(long_)))
    if _segments(qname) & _segments(rname):
        best = max(best, 52)
    ratio = SequenceMatcher(None, qname_n, rname_n).ratio()
    if ratio >= 0.8:
        best = max(best, int(55 * ratio))
    return best


def _layer_candidates(qgis, ref_layers, fuzzy):
    """[(score, ref)] of reference layers with the right geometry and a close enough name."""
    out = []
    for ref in ref_layers or []:
        if not _geom_compatible(qgis.get("geom"), ref.get("geom")):
            continue
        score = layer_name_score(qgis, ref, fuzzy)
        if score >= (40 if fuzzy else 90):
            out.append((score, ref))
    return out


def auto_match_layer(qgis, ref_layers, fuzzy=False):
    """Best reference layer by name. None when nothing is close enough or two are equally close."""
    scored = _layer_candidates(qgis, ref_layers, fuzzy)
    if not scored:
        return None
    top = max(name for name, _ref in scored)
    close = [ref for name, ref in scored if name >= top - 2]
    if len(close) > 1:
        return None
    return close[0]


def auto_match_layers(qgis_layers, ref_layers, fuzzy=False):
    """Match several QGIS layers to reference layers, one reference layer per QGIS layer.

    The best pair is matched first, so a weak early name cannot take the
    reference layer that a later name matches exactly. qgis_layers is a list of
    {key, name, path, geom}; the result maps each key to its reference layer.
    """
    pairs = []
    for qi, qgis in enumerate(qgis_layers or []):
        for score, ref in _layer_candidates(qgis, ref_layers, fuzzy):
            pairs.append((score, qi, ref))
    pairs.sort(key=lambda pair: (-pair[0], pair[1]))
    matched = {}
    taken = set()
    for score, qi, ref in pairs:
        if qi in matched or id(ref) in taken:
            continue
        rival = [other for s, j, other in pairs
                 if j == qi and other is not ref and s >= score - 2 and id(other) not in taken]
        if rival:
            continue
        matched[qi] = ref
        taken.add(id(ref))
    return {qgis_layers[qi]["key"]: ref for qi, ref in matched.items()}


def _concepts(text):
    """(generic concepts in the name, the name with those words removed)."""
    found = set()
    rest = []
    for token in _SPLIT_RE.split(str(text or "")):
        if not token:
            continue
        key = token.casefold()
        concept = _CONCEPT_LOOKUP.get(key)
        if concept:
            found.add(concept)
            continue
        remaining = token
        if _CJK_RE.search(token):
            for word in _CONCEPT_WORDS_SORTED:
                if word in remaining:
                    found.add(_CONCEPT_LOOKUP[word])
                    remaining = remaining.replace(word, "")
        if remaining:
            rest.append(remaining.casefold())
    return found, _norm(" ".join(rest))


def _similarity(a, b):
    """0..1 likeness of two short names, 0 unless they share a beginning or an end."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    prefix = 0
    while prefix < min(len(a), len(b)) and a[prefix] == b[prefix]:
        prefix += 1
    suffix = 0
    while suffix < min(len(a), len(b)) - prefix and a[-1 - suffix] == b[-1 - suffix]:
        suffix += 1
    if prefix < 2 and suffix < 3:
        return 0.0
    ratio = SequenceMatcher(None, a, b).ratio()
    if len(a) >= 2 and len(b) >= 2:
        grams_a = {a[i:i + 2] for i in range(len(a) - 1)}
        grams_b = {b[i:i + 2] for i in range(len(b) - 1)}
        ratio = max(ratio, 2 * len(grams_a & grams_b) / (len(grams_a) + len(grams_b)))
    if a[0] != b[0]:
        ratio *= 0.6
    return ratio


def _containment_score(a, b):
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) >= 2 and short in long_:
        return 50 + int(30 * len(short) / max(1, len(long_)))
    return 0


def _field_score(qname, rfield):
    """How well one QGIS field fits one reference field. 0 means it does not."""
    rname = rfield.get("name") or ""
    rdisplay = rfield.get("display") or rname
    if qname == rname:
        return 125
    qnorm = _norm(qname)
    if not qnorm:
        return 0
    if qnorm == _norm(rname):
        return 110
    if qnorm == _norm(rdisplay):
        return 105
    best = 0
    q_concepts, q_specific = _concepts(qname)
    for target in dict.fromkeys((rname, rdisplay)):
        tnorm = _norm(target)
        if not tnorm:
            continue
        t_concepts, t_specific = _concepts(target)
        if q_concepts and t_concepts:
            if q_concepts != t_concepts:
                continue
            if q_specific == t_specific:
                best = max(best, 100 if q_specific else 97)
            elif not q_specific or not t_specific:
                other = q_specific or t_specific
                if len(other) <= 2:
                    best = max(best, 82)
            else:
                likeness = _similarity(q_specific, t_specific)
                if min(len(q_specific), len(t_specific)) >= 3 and likeness >= 0.6:
                    best = max(best, int(75 + 20 * likeness))
        elif q_concepts or t_concepts:
            # Only one name has a generic word, such as road against road_name.
            bare = q_specific if q_concepts else t_specific
            full = tnorm if q_concepts else qnorm
            if not bare:
                best = max(best, 50)
            elif bare == full:
                best = max(best, 80)
            else:
                best = max(best, int(60 + 15 * _similarity(bare, full)))
        else:
            likeness = _similarity(qnorm, tnorm)
            if likeness >= 0.6:
                best = max(best, int(45 + 40 * likeness))
            best = max(best, _containment_score(qnorm, tnorm))
    return best


def _best_source(qgis_fields, ref):
    """QGIS field for one reference field. '' when nothing fits or two fit equally well."""
    ranked = sorted(((_field_score(qname, ref), qname) for qname in qgis_fields or []), key=lambda p: (-p[0], p[1]))
    if not ranked or ranked[0][0] < FIELD_MIN_SCORE:
        return "", 0
    if len(ranked) > 1 and ranked[1][0] >= FIELD_MIN_SCORE and ranked[1][0] >= ranked[0][0] - FIELD_MIN_MARGIN:
        return "", 0
    return ranked[0][1], ranked[0][0]


def auto_match_fields(qgis_fields, ref_fields):
    """Return ordered specs: ref fields first (source may be ''), then extra QGIS fields off.

    The best pair of all is matched first and every QGIS field is used once, in
    the same way as the layer matching. The export name of a reference field is
    its own name, so balloon templates such as $[road_name] keep working.
    """
    choices = {}
    pairs = []
    for ri, ref in enumerate(ref_fields or []):
        source, score = _best_source(qgis_fields, ref)
        if source:
            choices[ri] = source
            pairs.append((score, ri, source))
    pairs.sort(key=lambda pair: (-pair[0], pair[1]))
    used = set()
    source_of = {}
    for _score, ri, source in pairs:
        if source in used:
            continue
        used.add(source)
        source_of[ri] = source
    specs = []
    for ri, ref in enumerate(ref_fields or []):
        name = ref.get("name") or ""
        best_name = source_of.get(ri, "")
        specs.append({
            "ref": name,
            "display": ref.get("display") or name,
            "source": best_name,
            "export": name,
            "on": True,
            "missing": not bool(best_name),
        })
    for qname in qgis_fields or []:
        if qname in used:
            continue
        specs.append({
            "ref": "",
            "display": "",
            "source": qname,
            "export": qname,
            "on": False,
            "missing": False,
        })
    return specs


def panel_specs_fields(specs):
    """Normalize KmzExportDialog field specs to the same dict shape."""
    out = []
    for spec in specs or []:
        if not isinstance(spec, dict):
            continue
        src = (spec.get("source") or "").strip()
        if not src:
            continue
        out.append({
            "ref": "",
            "display": "",
            "source": src,
            "export": (spec.get("export") or src).strip() or src,
            "on": bool(spec.get("on", True)),
            "missing": False,
        })
    return out
