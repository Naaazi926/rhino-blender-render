# -*- coding: utf-8 -*-
"""Stage 1 - colour-code a Rhino model by render zone.

Run inside Rhino on a COPY of the source model (never on the original):
    Rhino.exe /nosplash /notemplate /runscript="_-Open <copy.3dm> _-RunPythonScript <this>"
with RBR_CFG pointing to a zones.json (see templates/zones.example.json).

What it does, in one pass:
  1. snapshots every object (id, type, geometry CRC, hidden state, original layer);
  2. matches objects to zones (by original layer index / layer name / object name / ids);
     aborts before touching the document if anything is unmatched or ambiguous;
  3. creates the parent + zone layers (in config order) and a hidden-reference layer;
  4. creates one basic render material per zone (M-<key> ...) and assigns it to every
     visible object as an object-level material (MaterialFromObject);
  5. moves the originally hidden objects to the hidden-reference layer (kept hidden,
     layer hidden + locked, MaterialFromLayer);
  6. deletes the now-empty original layers, sets the current layer;
  7. writes zones_out.3dm (ASCII work_dir) and optionally exports model.glb;
  8. verifies the written file against source_3dm: ids, geometry types, CRCs,
     hidden state and zone counts -> report.json;
  9. writes rhino_zone_log.txt + rhino_zone_done.txt.
"""
import os
import sys
import re
import time
import traceback
from collections import Counter

import Rhino
import scriptcontext as sc
import rhinoscriptsyntax as rs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rbr_rhino_common as C


def _norm(s):
    return (s or u'').strip().lower()


def _unique(seq):
    seen = set()
    out = []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _find_hits(zone_def, visible, id_map, log):
    """Return the visible objects matched by a zone definition (OR of all rules)."""
    m = zone_def.get('match') or {}
    key = zone_def['key']
    hits = []
    ids = m.get('ids') or []
    for raw in ids:
        tok = str(raw).replace('-', '').lower()
        found = None
        if tok in id_map:
            found = id_map[tok]
        elif len(tok) >= 8:
            cands = [s for s in visible if s['sid'].startswith(tok)]
            if len(cands) == 1:
                found = cands[0]
            elif len(cands) > 1:
                raise RuntimeError('id prefix %s for zone %s is ambiguous (%d matches)' % (raw, key, len(cands)))
        if found is None:
            raise RuntimeError('zone %s: object id %s not found among visible objects' % (key, raw))
        hits.append(found)
    lidx = m.get('layer_indices') or []
    if lidx:
        want = set(int(x) for x in lidx)
        hits += [s for s in visible if s['layer_index'] in want]
    lnames = m.get('layer_names_contains') or []
    if lnames:
        needles = [_norm(x) for x in lnames]
        hits += [s for s in visible if any(n in _norm(s['layer_full']) for n in needles)]
    ncontains = m.get('name_contains') or []
    if ncontains:
        needles = [_norm(x) for x in ncontains]
        hits += [s for s in visible if any(n in _norm(s['name']) for n in needles)]
    regexes = m.get('name_regex') or []
    for pat in regexes:
        rx = re.compile(pat, re.IGNORECASE)
        hits += [s for s in visible if rx.search(s['name'] or u'')]
    return _unique(hits)


def main():
    cfg_path = C.cfg_path()
    cfg = C.load_json(cfg_path)
    work = cfg['work_dir']
    lines = []
    ok = False
    report = {'script': 'rhino_zone', 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'config': cfg_path, 'ok': False}
    try:
        doc = sc.doc
        out_path = os.path.join(work, cfg.get('out_3dm_name', 'zones_out.3dm'))
        glb_path = os.path.join(work, cfg.get('glb_name', 'model.glb'))
        hidden_ref = cfg.get('hidden_reference') or {'key': '99', 'name': u'99 hidden reference', 'hex': '#8C8C8C', 'visible': False, 'locked': True}
        zone_defs = [ld for ld in cfg.get('layers', []) if ld.get('match')]
        lines.append('doc=%s path=%s' % (doc.Name, doc.Path))

        # ---- snapshot (before any modification) -----------------------------------
        layers_before = {}
        for l in doc.Layers:
            if not l.IsDeleted:
                layers_before[l.Index] = l.FullPath
        objs = [o for o in doc.Objects if not o.IsDeleted]
        snap = []
        for o in objs:
            geom = o.Geometry
            snap.append({
                'obj': o, 'id': str(o.Id), 'sid': str(o.Id).replace('-', '').lower(),
                'name': o.Attributes.Name or u'', 'type': geom.GetType().Name, 'crc': C.crc_str(geom),
                'hidden': C.obj_hidden_live(o), 'layer_index': int(o.Attributes.LayerIndex),
                'layer_full': layers_before.get(o.Attributes.LayerIndex) or u'',
            })
        visible = [s for s in snap if not s['hidden']]
        hidden = [s for s in snap if s['hidden']]
        id_map = dict((s['sid'], s) for s in snap)
        lines.append('snapshot: %d objects (%d visible, %d hidden), %d original layers' % (
            len(snap), len(visible), len(hidden), len(layers_before)))

        # ---- match visible objects to zones (no mutation yet) ----------------------
        assigned = {}
        hits_by_key = {}
        for zd in zone_defs:
            key = zd['key']
            hits = _find_hits(zd, visible, id_map, lines)
            hits_by_key[key] = hits
            for s in hits:
                prev = assigned.get(s['sid'])
                if prev is not None and prev != key:
                    raise RuntimeError('object %s (%s) matched both %s and %s' % (s['sid'][:8], s['name'], prev, key))
                assigned[s['sid']] = key
        unmatched = [s for s in visible if s['sid'] not in assigned]
        if unmatched and cfg.get('strict', True):
            sample = ', '.join('%s/%s/L%s' % (s['sid'][:8], s['name'] or '?', s['layer_index']) for s in unmatched[:12])
            raise RuntimeError('%d visible object(s) matched no zone: %s%s' % (
                len(unmatched), sample, ' ...' if len(unmatched) > 12 else ''))
        if unmatched:
            lines.append('WARNING strict=false: %d unmatched visible objects stay on their original layers' % len(unmatched))
        for zd in zone_defs:
            key = zd['key']
            n = len(hits_by_key[key])
            lines.append('zone %-4s matched %3d objects%s' % (key, n, (' (expect %d)' % zd['expect']) if zd.get('expect') is not None else ''))
            if zd.get('expect') is not None and n != int(zd['expect']):
                raise RuntimeError('zone %s matched %d objects but expect=%d' % (key, n, int(zd['expect'])))

        # ---- create layers in config order -----------------------------------------
        layer_info = {}
        for ld in cfg.get('layers', []):
            key = ld['key']
            col = C.hex_to_color(ld['hex'])
            lay = Rhino.DocObjects.Layer.GetDefaultLayerProperties()
            lay.Name = ld['name']
            lay.Color = col
            lay.PlotColor = col
            lay.PlotWeight = 0.13
            lay.IsVisible = True
            lay.IsLocked = False
            if ld.get('parent'):
                if ld['parent'] not in layer_info:
                    raise RuntimeError('layer %s refers to unknown parent %s' % (key, ld['parent']))
                lay.ParentLayerId = layer_info[ld['parent']]['id']
            idx = doc.Layers.Add(lay)
            if idx < 0:
                raise RuntimeError('failed to add layer: ' + ld['name'])
            real = doc.Layers[idx]
            layer_info[key] = {'index': idx, 'id': real.Id, 'name': ld['name'], 'hex': ld['hex'], 'color': col, 'def': ld}

        # hidden-reference layer (created last so it sits at the bottom of the tree)
        href_col = C.hex_to_color(hidden_ref.get('hex', '#8C8C8C'))
        hlay = Rhino.DocObjects.Layer.GetDefaultLayerProperties()
        hlay.Name = hidden_ref['name']
        hlay.Color = href_col
        hlay.PlotColor = href_col
        hlay.PlotWeight = 0.13
        hlay.IsVisible = True
        hlay.IsLocked = False
        hidx = doc.Layers.Add(hlay)
        if hidx < 0:
            raise RuntimeError('failed to add hidden-reference layer')
        hidden_key = hidden_ref.get('key', '99')
        layer_info[hidden_key] = {'index': hidx, 'id': doc.Layers[hidx].Id, 'name': hidden_ref['name'], 'hex': hidden_ref.get('hex', '#8C8C8C'), 'color': href_col, 'def': hidden_ref}
        lines.append('created %d layers (incl. hidden-reference layer idx=%d)' % (len(layer_info), hidx))

        # make a new layer current before old layers are deleted
        cur_key = cfg.get('current_layer')
        if cur_key and cur_key in layer_info:
            doc.Layers.SetCurrentLayerIndex(layer_info[cur_key]['index'], True)

        # ---- create render materials ------------------------------------------------
        rms = {}
        for ld in cfg.get('layers', []):
            key = ld['key']
            mdef = dict(ld.get('material') or {})
            is_zone = bool(ld.get('match'))
            if not mdef and not is_zone:
                continue  # parent layer -> no material
            col = C.hex_to_color(mdef.get('diffuse') or ld['hex'])
            mname = mdef.get('name')
            if not mname:
                rest = ld['name'][len(key):].strip(u' -｜·') or key
                mname = u'M-%s %s' % (key, rest)
            exist_idx = -1
            for i, r in enumerate(doc.RenderMaterials):
                if r.Name == mname:
                    exist_idx = i
                    break
            if exist_idx >= 0:
                ridx = exist_idx
                lines.append('material %s reused idx=%d' % (mname, ridx))
            else:
                mat = Rhino.DocObjects.Material()
                mat.Name = mname
                mat.DiffuseColor = col
                try:
                    mat.ToPhysicallyBased()
                    pb = mat.PhysicallyBased
                    pb.BaseColor = Rhino.Display.Color4f(col.R / 255.0, col.G / 255.0, col.B / 255.0, 1.0)
                    pb.Metallic = float(mdef.get('metallic', 0.0))
                    pb.Roughness = float(mdef.get('roughness', 0.5))
                    pb.Specular = float(mdef.get('specular', 0.5))
                    pb.Opacity = float(mdef.get('opacity', 1.0))
                    em = mdef.get('emission')
                    if em:
                        pb.Emission = Rhino.Display.Color4f(float(em[0]), float(em[1]), float(em[2]), 1.0)
                except Exception as e:
                    lines.append('  pbr note %s: %s (diffuse colour is still set)' % (key, e))
                rm = Rhino.Render.RenderMaterial.CreateBasicMaterial(mat, doc)
                before = doc.RenderMaterials.Count
                added = doc.RenderMaterials.Add(rm)
                after = doc.RenderMaterials.Count
                if (not added) or after != before + 1:
                    raise RuntimeError('could not add render material %s (count %d -> %d)' % (mname, before, after))
                ridx = after - 1
                lines.append('material %s created idx=%d' % (mname, ridx))
            rms[key] = {'idx': ridx, 'name': mname, 'rm': doc.RenderMaterials[ridx]}
            layer_info[key]['def'] = dict(ld, _material_name=mname)

        # ---- assign attributes (layers + object-level materials) ----------------------
        from System.Drawing import Color as _C  # noqa
        from Rhino.DocObjects import ObjectColorSource, ObjectPlotColorSource, ObjectMaterialSource
        for s in snap:
            o = s['obj']
            a = o.Attributes.Duplicate()
            if s['hidden']:
                info = layer_info[hidden_key]
                a.LayerIndex = info['index']
                a.ColorSource = ObjectColorSource.ColorFromLayer
                a.PlotColorSource = ObjectPlotColorSource.PlotColorFromLayer
                a.ObjectColor = info['color']
                a.PlotColor = info['color']
                a.MaterialSource = ObjectMaterialSource.MaterialFromLayer
                okm = doc.Objects.ModifyAttributes(o.Id, a, True)
                if not okm:
                    raise RuntimeError('ModifyAttributes failed for hidden object %s' % s['sid'][:8])
                continue
            key = assigned.get(s['sid'])
            if key is None:
                continue  # strict=false unmatched: leave untouched on its original layer
            info = layer_info[key]
            a.LayerIndex = info['index']
            a.ColorSource = ObjectColorSource.ColorFromLayer
            a.PlotColorSource = ObjectPlotColorSource.PlotColorFromLayer
            a.ObjectColor = info['color']
            a.PlotColor = info['color']
            if key in rms:
                a.MaterialSource = ObjectMaterialSource.MaterialFromObject
                a.RenderMaterial = rms[key]['rm']
            else:
                a.MaterialSource = ObjectMaterialSource.MaterialFromLayer
            okm = doc.Objects.ModifyAttributes(o.Id, a, True)
            if not okm:
                raise RuntimeError('ModifyAttributes failed for object %s (%s)' % (s['sid'][:8], s['name']))
        lines.append('assigned %d visible objects (object-level materials: %d), moved %d hidden objects to [%s]' % (
            len(assigned), sum(1 for s in visible if s['sid'] in assigned), len(hidden), layer_info[hidden_key]['name']))

        # layer render-material indices stay -1: visible objects carry object-level materials
        for key, info in layer_info.items():
            lay = doc.Layers[info['index']]
            if lay.RenderMaterialIndex != -1:
                lay.RenderMaterialIndex = -1
                doc.Layers.Modify(lay, info['index'], True)

        # ---- delete old, now-empty layers (deepest first, retry passes) ----------------
        new_ids = set(info['id'] for info in layer_info.values())
        deleted = []
        for _ in range(16):
            old = [l for l in doc.Layers if (not l.IsDeleted) and (l.Id not in new_ids)]
            if not old:
                break
            old.sort(key=lambda l: len(l.FullPath.split('::')), reverse=True)
            progressed = False
            for l in old:
                if doc.Layers.Delete(l.Index, True):
                    deleted.append(l.FullPath)
                    progressed = True
            if not progressed:
                break
        remaining_old = [l.FullPath for l in doc.Layers if (not l.IsDeleted) and (l.Id not in new_ids)]
        lines.append('deleted %d old layers; remaining old layers: %s' % (len(deleted), remaining_old or 'none'))
        if remaining_old and cfg.get('strict', True):
            raise RuntimeError('could not delete old layers (do they still hold objects?): %s' % remaining_old)

        # ---- hide + lock the hidden-reference layer ----------------------------------
        lay = doc.Layers[hidx]
        lay.IsVisible = bool(hidden_ref.get('visible', False))
        lay.IsLocked = bool(hidden_ref.get('locked', True))
        lay.IsExpanded = False
        doc.Layers.Modify(lay, hidx, True)

        try:
            rs.UnselectAllObjects()
        except Exception:
            pass
        doc.Views.Redraw()
        Rhino.RhinoApp.Wait()

        # ---- write .3dm -------------------------------------------------------------
        wrote = C.write_3dm(doc, out_path)
        lines.append('Write3dmFile -> %s exists=%s size=%s' % (
            wrote, os.path.exists(out_path), os.path.getsize(out_path) if os.path.exists(out_path) else 0))
        if not wrote or not os.path.exists(out_path):
            raise RuntimeError('writing %s failed' % out_path)

        # ---- export GLB ---------------------------------------------------------------
        glb_info = {'enabled': bool(cfg.get('export_glb', True))}
        if glb_info['enabled']:
            t0 = time.time()
            gok = C.export_glb(glb_path, doc)
            glb_info.update({'ok': gok, 'path': glb_path, 'bytes': os.path.getsize(glb_path) if gok else 0, 'seconds': round(time.time() - t0, 1)})
            lines.append('GLB export -> %s ok=%s bytes=%s' % (glb_path, gok, glb_info['bytes']))
            if not gok:
                raise RuntimeError('GLB export failed: %s' % glb_path)

        # ---- verify against the untouched source --------------------------------------
        v = C.verify_3dm(cfg['source_3dm'], out_path, cfg)
        lines += C.verify_lines(v)
        report.update({
            'work_3dm': out_path, 'source_3dm': cfg['source_3dm'], 'glb': glb_info, 'verify': v,
            'zones': v.get('zone_counts', {}), 'hidden_reference': {
                'key': hidden_key, 'layer': layer_info[hidden_key]['name'], 'objects': len(hidden)},
            'counts': {'objects': len(snap), 'visible': len(visible), 'hidden': len(hidden), 'layers': len(layer_info)},
            'ok': bool(v['ok']),
        })
        ok = report['ok']
        if not ok:
            lines.append('VERIFY FAILED: ' + '; '.join(v['problems']))
    except Exception:
        lines.append(traceback.format_exc())
        report['error'] = lines[-1]
    report['ok'] = ok
    try:
        C.save_json(os.path.join(work, 'report.json'), report)
    except Exception:
        pass
    C.finish(work, 'rhino_zone', ok, lines)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        try:
            wd = C.load_json(C.cfg_path()).get('work_dir', os.getcwd())
        except Exception:
            wd = os.getcwd()
        C.finish(wd, 'rhino_zone', False, [traceback.format_exc()])
