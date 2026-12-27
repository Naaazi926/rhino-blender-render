# -*- coding: utf-8 -*-
"""Shared helpers for the Rhino-side scripts of the rhino-blender-render skill.

Runs inside Rhino (IronPython 2.7 or Python 3 via _-RunPythonScript).
Every script reads the path of its JSON config from the RBR_CFG env var,
works in an ASCII-only work_dir, and writes <stem>_log.txt + <stem>_done.txt.
"""
import os
import sys
import time
import codecs
import json
import traceback
from collections import Counter

import Rhino
import System.Drawing as SD
from System.Drawing import Color


# --------------------------------------------------------------------------- io

def cfg_path():
    p = os.environ.get('RBR_CFG', '')
    if not p:
        raise RuntimeError('RBR_CFG env var is not set (path to a JSON config)')
    return p


def load_json(path):
    with codecs.open(path, 'r', 'utf-8') as f:
        return json.loads(f.read())


def save_json(path, obj):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with codecs.open(path, 'w', 'utf-8') as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2))


def save_text(path, text):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with codecs.open(path, 'w', 'utf-8') as f:
        f.write(text)


def finish(work_dir, stem, ok, lines):
    """Write <stem>_log.txt and <stem>_done.txt ('OK' or 'ERR: ...')."""
    if not os.path.isdir(work_dir):
        os.makedirs(work_dir)
    save_text(os.path.join(work_dir, stem + '_log.txt'), u'\n'.join(lines))
    if ok:
        save_text(os.path.join(work_dir, stem + '_done.txt'), u'OK')
    else:
        tail = u' | '.join(lines[-4:]) if lines else u'unknown error'
        tail = tail.replace(u'\r', u' ').replace(u'\n', u' ')
        save_text(os.path.join(work_dir, stem + '_done.txt'), u'ERR: ' + tail[:700])
    try:
        Rhino.RhinoApp.WriteLine(stem.upper() + '_DONE ok=' + str(bool(ok)))
    except Exception:
        pass


# ------------------------------------------------------------------------ color

def hex_to_color(h):
    h = h.strip().lstrip('#')
    return Color.FromArgb(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def color_to_hex(c):
    return '#%02X%02X%02X' % (c.R, c.G, c.B)


def crc_str(geom):
    try:
        return str(geom.DataCRC(0))
    except Exception:
        return 'NA:' + geom.GetType().Name


def obj_hidden_live(o):
    """True when a live RhinoObject is hidden (works for objects hidden in the source file)."""
    try:
        if bool(o.IsHidden):
            return True
    except Exception:
        pass
    try:
        return str(o.Attributes.Mode) == 'Hidden'
    except Exception:
        return False


# ----------------------------------------------------------------------- verify

def verify_3dm(source_path, out_path, zones_cfg=None):
    """Compare a written .3dm with the untouched source file.

    Checks that every object kept its id, geometry type and geometry CRC, that
    originally hidden objects are still hidden (and live on the hidden-reference
    layer when zones_cfg is given), and summarises layers / materials.
    """
    res = {'source': source_path, 'output': out_path, 'ok': False, 'checks': {}, 'problems': []}
    f0 = Rhino.FileIO.File3dm.Read(source_path)
    f1 = Rhino.FileIO.File3dm.Read(out_path)
    if f0 is None:
        raise RuntimeError('cannot read source 3dm: ' + source_path)
    if f1 is None:
        raise RuntimeError('cannot read output 3dm: ' + out_path)

    def info(f):
        d = {}
        for o in f.Objects:
            g = o.Geometry
            d[str(o.Attributes.ObjectId)] = {
                'type': g.GetType().Name,
                'crc': crc_str(g),
                'mode': str(o.Attributes.Mode),
                'layer': o.Attributes.LayerIndex,
                'name': o.Attributes.Name or '',
            }
        return d

    d0 = info(f0)
    d1 = info(f1)
    only_src = sorted(set(d0) - set(d1))
    only_out = sorted(set(d1) - set(d0))
    type_diffs = [k for k in set(d0) & set(d1) if d0[k]['type'] != d1[k]['type']]
    crc_diffs = [k for k in set(d0) & set(d1) if d0[k]['crc'] != d1[k]['crc']]
    src_hidden = [k for k, v in d0.items() if v['mode'] == 'Hidden']
    out_hidden = [k for k, v in d1.items() if v['mode'] == 'Hidden']

    layers1 = sorted([l for l in f1.Layers if not l.IsDeleted], key=lambda x: x.Index)
    layer_by_idx = {}
    cnt = Counter(o.Attributes.LayerIndex for o in f1.Objects)
    layer_rows = []
    for l in layers1:
        layer_by_idx[l.Index] = l
        layer_rows.append({
            'index': l.Index, 'name': l.Name, 'full_path': l.FullPath, 'hex': color_to_hex(l.Color),
            'visible': bool(l.IsVisible), 'locked': bool(l.IsLocked),
            'render_material_index': int(l.RenderMaterialIndex), 'objects': cnt.get(l.Index, 0),
        })
    rm_names = [r.Name for r in f1.RenderMaterials]
    mat_src = Counter(str(o.Attributes.MaterialSource) for o in f1.Objects)

    checks = {
        'objects_src': len(d0), 'objects_out': len(d1),
        'ids_equal': len(only_src) == 0 and len(only_out) == 0,
        'only_src': len(only_src), 'only_out': len(only_out),
        'geometry_type_diffs': len(type_diffs), 'geometry_crc_diffs': len(crc_diffs),
        'crc_diff_samples': crc_diffs[:5],
        'src_hidden': len(src_hidden), 'out_hidden': len(out_hidden),
        'hidden_still_hidden': sum(1 for k in src_hidden if k in d1 and d1[k]['mode'] == 'Hidden'),
        'layers_out': len(layers1),
        'views_out': len(list(f1.Views)),
        'groups_out': len(list(f1.AllGroups)) if hasattr(f1, 'AllGroups') else None,
        'render_materials': rm_names,
        'material_source': dict(mat_src),
    }
    problems = []
    if only_src or only_out:
        problems.append('object id sets differ (missing=%d extra=%d)' % (len(only_src), len(only_out)))
    if type_diffs:
        problems.append('%d geometry type differences' % len(type_diffs))
    if crc_diffs:
        problems.append('%d geometry CRC differences' % len(crc_diffs))
    if checks['hidden_still_hidden'] != len(src_hidden):
        problems.append('some originally hidden objects are no longer hidden')

    zone_counts = {}
    if zones_cfg:
        href = zones_cfg.get('hidden_reference') or {}
        ref_layer = None
        for l in layers1:
            if l.Name == href.get('name'):
                ref_layer = l
                break
        if ref_layer is not None:
            ok_hidden_layer = sum(1 for k in src_hidden if k in d1 and d1[k]['layer'] == ref_layer.Index)
            checks['hidden_on_ref_layer'] = ok_hidden_layer
            if ok_hidden_layer != len(src_hidden):
                problems.append('%d hidden objects are not on the hidden-reference layer' % (len(src_hidden) - ok_hidden_layer))
            checks['ref_layer'] = {'name': ref_layer.Name, 'visible': bool(ref_layer.IsVisible), 'locked': bool(ref_layer.IsLocked)}
            if href.get('visible') is False and ref_layer.IsVisible:
                problems.append('hidden-reference layer is visible')
            if href.get('locked', True) and not ref_layer.IsLocked:
                problems.append('hidden-reference layer is not locked')
        # zone counts from layer names
        zone_expect = []
        for ld in zones_cfg.get('layers', []):
            if not ld.get('match'):
                continue
            lay = next((l for l in layers1 if l.Name == ld['name']), None)
            n = cnt.get(lay.Index, 0) if lay is not None else 0
            zone_counts[ld['key']] = n
            exp = ld.get('expect')
            if exp is not None and n != exp:
                problems.append('zone %s has %d objects, expected %d' % (ld['key'], n, exp))
            zone_expect.append({'key': ld['key'], 'count': n, 'expect': exp})
        checks['zones'] = zone_expect

    res.update({'checks': checks, 'problems': problems, 'layers': layer_rows, 'zone_counts': zone_counts})
    res['ok'] = len(problems) == 0
    return res


def verify_lines(v):
    c = v['checks']
    out = []
    out.append('verify ok=%s | src objs=%d out objs=%d | ids_equal=%s only_src=%d only_out=%d' % (
        v['ok'], c['objects_src'], c['objects_out'], c['ids_equal'], c['only_src'], c['only_out']))
    out.append('geometry type diffs=%d ; geometry CRC diffs=%d' % (c['geometry_type_diffs'], c['geometry_crc_diffs']))
    out.append('src hidden=%d -> still hidden=%d%s' % (
        c['src_hidden'], c['hidden_still_hidden'],
        (' on ref layer=%d' % c.get('hidden_on_ref_layer')) if 'hidden_on_ref_layer' in c else ''))
    out.append('layers=%d views=%d groups=%s | material source=%s' % (
        c['layers_out'], c['views_out'], c['groups_out'], c['material_source']))
    for l in v['layers']:
        out.append('  L%-2d %-52s %s vis=%s lock=%s objs=%d' % (
            l['index'], l['full_path'], l['hex'], l['visible'], l['locked'], l['objects']))
    out.append('render materials (%d): %s' % (len(c['render_materials']), ', '.join(c['render_materials'])))
    for p in v['problems']:
        out.append('PROBLEM: ' + p)
    return out


# ------------------------------------------------------------------- rhino misc

def write_3dm(doc, path, options_cls=None):
    if os.path.exists(path):
        os.remove(path)
    opt = Rhino.FileIO.FileWriteOptions()
    for k, val in [('SuppressDialogBoxes', True), ('UpdateDocumentPath', False), ('IncludePreviewImage', True),
                   ('WriteSelectedObjectsOnly', False), ('WriteGeometryOnly', False)]:
        try:
            setattr(opt, k, val)
        except Exception:
            pass
    return bool(doc.Write3dmFile(path, opt))


def export_glb(path, doc):
    if os.path.exists(path):
        os.remove(path)
    opts = Rhino.FileIO.FileGltfWriteOptions()
    settings = [('MapZToY', True), ('ExportMaterials', True), ('CullBackfaces', False),
                ('UseDisplayColorForUnsetMaterials', True), ('UseRenderMeshes', True),
                ('ExportTextureCoordinates', False), ('ExportVertexNormals', True),
                ('ExportOpenMeshes', True), ('ExportVertexColors', False),
                ('UseDracoCompression', False), ('ExportLayers', True)]
    for k, v in settings:
        try:
            setattr(opts, k, v)
        except Exception:
            pass
    ok = Rhino.FileIO.FileGltf.Write(path, doc, opts)
    return bool(ok) and os.path.exists(path)
