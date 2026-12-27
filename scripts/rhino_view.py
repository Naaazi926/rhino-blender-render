# -*- coding: utf-8 -*-
"""Stage 1b - save the hero viewport, verify, and capture preview PNGs.

Run inside Rhino opened on a COPY of the finished, colour-coded .3dm:
    Rhino.exe /nosplash /notemplate /runscript="_-Open <copy.3dm> _-RunPythonScript <this>"
with RBR_CFG pointing to a views.json (see templates/views.example.json).

What it does:
  1. for each entry in "previews": sets display mode / camera / target / lens,
     captures the viewport with Rhino.Display.ViewCapture at the requested size,
     writes <work_dir>/<name>.png (ASCII path; the pipeline copies it to "out");
  2. applies the "hero" view (Shaded by default, grid/axes off), makes the hero zone
     layer current and saves the document to <work_dir>/views_out.3dm;
  3. verifies views_out.3dm against source_3dm (ids, CRCs, hidden objects, zone counts);
  4. writes views_report.json, rhino_view_log.txt, rhino_view_done.txt.
"""
import os
import sys
import time
import shutil
import traceback

import Rhino
import scriptcontext as sc
import rhinoscriptsyntax as rs
import System.Drawing  # noqa: E402  (needed by capture())

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rbr_rhino_common as C


def set_view(doc, mode, cam, tgt, lens, grid=False, axes=False):
    v = doc.Views.ActiveView
    vp = v.ActiveViewport
    vname = vp.Name
    rs.ViewDisplayMode(vname, mode)
    ok = rs.ViewCameraTarget(vname, cam, tgt)
    rs.ViewCameraLens(vname, lens)
    vp.ConstructionGridVisible = bool(grid)
    vp.ConstructionAxesVisible = bool(axes)
    vp.DisplayMode = Rhino.Display.DisplayModeDescription.FindByName(mode)
    doc.Views.Redraw()
    Rhino.RhinoApp.Wait()
    return 'mode=%s cam=%s target=%s lens=%.1f cam_tgt_ok=%s' % (
        vp.DisplayMode.EnglishName, vp.CameraLocation, vp.CameraTarget, vp.Camera35mmLensLength, ok)


def capture(doc, path, w, h, settle):
    time.sleep(float(settle))
    doc.Views.Redraw()
    Rhino.RhinoApp.Wait()
    vc = Rhino.Display.ViewCapture()
    vc.Width = int(w)
    vc.Height = int(h)
    vc.ScaleScreenItems = False
    vc.DrawGrid = False
    vc.DrawAxes = False
    vc.DrawGridAxes = False
    vc.TransparentBackground = False
    bmp = vc.CaptureToBitmap(doc.Views.ActiveView)
    if bmp is None:
        return False, 'CaptureToBitmap returned None'
    if os.path.exists(path):
        os.remove(path)
    bmp.Save(path, System.Drawing.Imaging.ImageFormat.Png)
    bmp.Dispose()
    return True, 'size=%d' % os.path.getsize(path)


def main():
    cfg_path = C.cfg_path()
    cfg = C.load_json(cfg_path)
    work = cfg['work_dir']
    lines = []
    ok = False
    report = {'script': 'rhino_view', 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'config': cfg_path, 'previews': [], 'ok': False}
    try:
        doc = sc.doc
        lines.append('doc=%s path=%s' % (doc.Name, doc.Path))
        lines.append('objects=%d layers=%d renderMaterials=%d' % (doc.Objects.Count, doc.Layers.Count, doc.RenderMaterials.Count))

        # ---- previews ----------------------------------------------------------------
        for p in cfg.get('previews', []):
            name = p['name']
            png = os.path.join(work, name + '.png')
            entry = {'name': name, 'work_png': png, 'out': p.get('out'), 'ok': False}
            try:
                lines.append('preview %s: %s' % (name, set_view(doc, p.get('display_mode', 'Shaded'), p['camera'], p['target'], float(p.get('lens', 45.0)), p.get('grid', False), p.get('axes', False))))
                captured, info = capture(doc, png, p.get('width', 1600), p.get('height', 800), p.get('settle', 0.8))
                entry.update({'ok': captured, 'info': info, 'bytes': os.path.getsize(png) if (captured and os.path.exists(png)) else 0})
                lines.append('  captured=%s %s' % (captured, info))
                if captured and p.get('out'):
                    # deliver copy (may be a non-ASCII path): copy the ASCII work PNG there
                    out_png = p['out'].replace('\\', '/')
                    od = os.path.dirname(out_png)
                    if od and not os.path.isdir(od):
                        os.makedirs(od)
                    if os.path.exists(out_png):
                        os.remove(out_png)
                    shutil.copyfile(png, out_png)
                    entry['copied_to'] = out_png
                    lines.append('  copied -> %s (%d bytes)' % (out_png, os.path.getsize(out_png)))
            except Exception:
                entry['error'] = traceback.format_exc()
                lines.append('  preview %s ERROR: %s' % (name, entry['error']))
            report['previews'].append(entry)

        # ---- hero view + save ----------------------------------------------------------
        saved_ok = True
        if cfg.get('save_view', True) and cfg.get('hero'):
            hero = cfg['hero']
            lines.append('hero view: ' + set_view(doc, hero.get('display_mode', 'Shaded'), hero['camera'], hero['target'], float(hero.get('lens', 45.0)), hero.get('grid', False), hero.get('axes', False)))
            ck = hero.get('current_layer_key')
            if ck:
                for l in doc.Layers:
                    if (not l.IsDeleted) and (l.Name == ck or l.Name.startswith(ck + u' ')):
                        doc.Layers.SetCurrentLayerIndex(l.Index, True)
                        lines.append('current layer -> ' + l.FullPath)
                        break
            try:
                rs.UnselectAllObjects()
            except Exception:
                pass
            doc.Views.Redraw()
            Rhino.RhinoApp.Wait()
            vp = doc.Views.ActiveView.ActiveViewport
            report['saved_view'] = {
                'display_mode': vp.DisplayMode.EnglishName, 'camera': [vp.CameraLocation.X, vp.CameraLocation.Y, vp.CameraLocation.Z],
                'target': [vp.CameraTarget.X, vp.CameraTarget.Y, vp.CameraTarget.Z], 'lens': vp.Camera35mmLensLength,
                'grid': bool(vp.ConstructionGridVisible), 'axes': bool(vp.ConstructionAxesVisible),
            }
            out_path = os.path.join(work, cfg.get('out_3dm_name', 'views_out.3dm'))
            wrote = C.write_3dm(doc, out_path)
            lines.append('Write3dmFile -> %s exists=%s size=%s' % (wrote, os.path.exists(out_path), os.path.getsize(out_path) if os.path.exists(out_path) else 0))
            report['work_3dm'] = out_path
            if not wrote or not os.path.exists(out_path):
                saved_ok = False
                raise RuntimeError('writing %s failed' % out_path)

            # ---- verify -----------------------------------------------------------------
            if cfg.get('verify', True):
                zones_cfg = None
                zc = cfg.get('zones_config')
                if zc:
                    if not os.path.isabs(zc):
                        zc = os.path.join(os.path.dirname(os.path.abspath(cfg_path)), zc)
                    if os.path.exists(zc):
                        zones_cfg = C.load_json(zc)
                    else:
                        lines.append('warning: zones_config not found: ' + zc)
                v = C.verify_3dm(cfg['source_3dm'], out_path, zones_cfg)
                lines += C.verify_lines(v)
                report['verify'] = v
                if not v['ok']:
                    saved_ok = False
                # read back the saved view to prove it persisted
                try:
                    f = Rhino.FileIO.File3dm.Read(out_path)
                    views = []
                    for vi in f.Views:
                        vpi = vi.Viewport
                        views.append({'camera': [round(vpi.CameraLocation.X, 3), round(vpi.CameraLocation.Y, 3), round(vpi.CameraLocation.Z, 3)], 'lens': vpi.Camera35mmLensLength})
                    report['saved_views_in_file'] = views
                    lines.append('views in saved file: %s' % views)
                except Exception as e:
                    lines.append('read-back views note: %s' % e)

            # deliver copy of the verified .3dm (may be a non-ASCII path), only when checks passed
            if cfg.get('final_3dm') and saved_ok:
                final_path = cfg['final_3dm'].replace('\\', '/')
                fd = os.path.dirname(final_path)
                if fd and not os.path.isdir(fd):
                    os.makedirs(fd)
                if os.path.exists(final_path):
                    os.remove(final_path)
                shutil.copyfile(out_path, final_path)
                report['final_3dm'] = final_path
                lines.append('copied final 3dm -> %s (%d bytes)' % (final_path, os.path.getsize(final_path)))
        ok = bool(saved_ok) and all(e['ok'] for e in report['previews']) if report['previews'] else bool(saved_ok)
    except Exception:
        lines.append(traceback.format_exc())
    report['ok'] = ok
    try:
        C.save_json(os.path.join(work, 'views_report.json'), report)
    except Exception:
        pass
    C.finish(work, 'rhino_view', ok, lines)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        try:
            wd = C.load_json(C.cfg_path()).get('work_dir', os.getcwd())
        except Exception:
            wd = os.getcwd()
        C.finish(wd, 'rhino_view', False, [traceback.format_exc()])
