# -*- coding: utf-8 -*-
"""Stage 0 - inventory of the opened Rhino document.

Run inside Rhino on a COPY of the source model:
    Rhino.exe /nosplash /notemplate /runscript="_-Open <copy.3dm> _-RunPythonScript <this>"
with RBR_CFG pointing to a JSON like {"work_dir": "C:/work/aroma"}.

Writes <work_dir>/inventory.json and <work_dir>/inventory_summary.txt.
Use the summary to decide how to group objects into zones (ids, names,
original layer membership). Nothing in the document is modified.
"""
import os
import sys
import codecs
import traceback

import Rhino
import scriptcontext as sc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rbr_rhino_common as C


def main():
    cfg = C.load_json(C.cfg_path())
    work = cfg['work_dir']
    lines = []
    ok = False
    try:
        doc = sc.doc
        layers = [l for l in doc.Layers if not l.IsDeleted]
        layer_by_idx = {}
        layer_rows = []
        counts = {}
        for l in layers:
            layer_by_idx[l.Index] = l
            layer_rows.append({
                'index': l.Index, 'name': l.Name, 'full_path': l.FullPath, 'hex': C.color_to_hex(l.Color),
                'visible': bool(l.IsVisible), 'locked': bool(l.IsLocked),
                'render_material_index': int(l.RenderMaterialIndex), 'parent_index': int(getattr(l, 'ParentLayerIndex', -1) or -1),
            })
        obj_rows = []
        for o in doc.Objects:
            if o.IsDeleted:
                continue
            g = o.Geometry
            lay = layer_by_idx.get(o.Attributes.LayerIndex)
            try:
                bb = g.GetBoundingBox(True)
                bmin = [round(bb.Min.X, 4), round(bb.Min.Y, 4), round(bb.Min.Z, 4)]
                bmax = [round(bb.Max.X, 4), round(bb.Max.Y, 4), round(bb.Max.Z, 4)]
            except Exception:
                bmin = bmax = None
            try:
                rm = o.GetRenderMaterial(True)
                rmn = rm.Name if rm else None
            except Exception:
                rmn = None
            hidden = C.obj_hidden_live(o)
            counts[o.Attributes.LayerIndex] = counts.get(o.Attributes.LayerIndex, 0) + 1
            obj_rows.append({
                'id': str(o.Id), 'short_id': str(o.Id).replace('-', '').lower()[:8],
                'name': o.Attributes.Name or '', 'type': g.GetType().Name,
                'layer_index': int(o.Attributes.LayerIndex),
                'layer': lay.FullPath if lay else None,
                'hidden': hidden, 'mode': str(o.Attributes.Mode),
                'material_source': str(o.Attributes.MaterialSource),
                'render_material': rmn,
                'bbox_min': bmin, 'bbox_max': bmax,
            })
        inv = {
            'doc_name': doc.Name, 'doc_path': doc.Path,
            'object_count': len(obj_rows),
            'visible_count': sum(1 for r in obj_rows if not r['hidden']),
            'hidden_count': sum(1 for r in obj_rows if r['hidden']),
            'layer_count': len(layers),
            'render_materials': [r.Name for r in doc.RenderMaterials],
            'views': [v.ActiveViewport.Name for v in doc.Views],
            'layers': layer_rows, 'objects': obj_rows,
        }
        for l in layer_rows:
            l['objects'] = counts.get(l['index'], 0)
        C.save_json(os.path.join(work, 'inventory.json'), inv)

        # human / LLM friendly summary
        lines.append('DOC %s | %s' % (doc.Name, doc.Path))
        lines.append('objects=%d (visible=%d hidden=%d) layers=%d render_materials=%d' % (
            inv['object_count'], inv['visible_count'], inv['hidden_count'], inv['layer_count'], len(inv['render_materials'])))
        lines.append('')
        lines.append('LAYERS (index | %s | visible | locked | objects | sample object names)' % 'full_path')
        for l in sorted(layer_rows, key=lambda x: x['index']):
            names = [r['name'] for r in obj_rows if r['layer_index'] == l['index'] and r['name']][:4]
            lines.append('  L%-2d %-48s %s vis=%-5s lock=%-5s objs=%-3d names=%s' % (
                l['index'], l['full_path'], l['hex'], l['visible'], l['locked'], l['objects'],
                '; '.join(names) if names else '-'))
        lines.append('')
        lines.append('OBJECTS')
        for r in sorted(obj_rows, key=lambda x: (x['layer_index'], x['name'], x['short_id'])):
            lines.append('  %s %-16s %-14s %s%s%s' % (
                r['short_id'], r['type'][:16], (r['name'] or '-')[:40],
                'HIDDEN ' if r['hidden'] else '       ',
                (r['layer'] or '?'),
                (' bbox=' + str(r['bbox_min']) + '..' + str(r['bbox_max'])) if r['bbox_min'] else ''))
        C.save_text(os.path.join(work, 'inventory_summary.txt'), u'\n'.join(lines))
        C.save_json(os.path.join(work, 'inventory_report.json'), {'ok': True, 'objects': inv['object_count'], 'visible': inv['visible_count'], 'hidden': inv['hidden_count'], 'layers': len(layers)})
        ok = True
    except Exception:
        lines.append(traceback.format_exc())
    C.finish(work, 'rhino_inventory', ok, lines)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        wd = os.path.dirname(C.cfg_path()) if C.cfg_path() else os.getcwd()
        C.finish(wd, 'rhino_inventory', False, [traceback.format_exc()])
