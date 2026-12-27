# -*- coding: utf-8 -*-
"""Stage 2 - build the Blender look-dev / render scene from look.json.

Run either inside a live Blender (BlenderMCP / console):
    blender_mcp.py run blender_build.py look.json
or headless:
    blender -b --factory-startup -P blender_build.py -- look.json

The script wipes the current scene, imports <work_dir>/model.glb (exported by
rhino_zone.py), places/scales the product, rebuilds the M-<zone> materials as
Principled BSDF node trees from recipes, builds the warm tabletop studio
(table, wall, glowing window + sheer curtains, props, mist wisps), lights,
camera and Cycles settings, then saves the .blend.

Config fields are documented in references/config-schema.md.
"""
import bpy
import json
import math
import os
import random
import sys
import time
import traceback
from mathutils import Vector, Matrix

LOG_LINES = []


def log(*a):
    s = ' '.join(str(x) for x in a)
    LOG_LINES.append(s)
    try:
        print(s)
    except Exception:
        pass


def script_args():
    if '--' in sys.argv:
        return sys.argv[sys.argv.index('--') + 1:]
    return sys.argv[1:]


# ------------------------------------------------------------------ colours

def _s2l(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def parse_color(v, alpha=1.0):
    """'#RRGGBB' (sRGB -> linear) | [r,g,b] floats <=1 (linear) | [0..255] (sRGB -> linear)."""
    if v is None:
        return None
    if isinstance(v, str):
        h = v.strip().lstrip('#')
        if len(h) == 8:
            h = h[:6]
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return (_s2l(r), _s2l(g), _s2l(b), alpha)
    v = list(v)
    if max(v[:3]) > 1.0:
        return (_s2l(float(v[0])), _s2l(float(v[1])), _s2l(float(v[2])), alpha)
    return (float(v[0]), float(v[1]), float(v[2]), alpha)


def srgb(r, g, b):
    return (_s2l(r), _s2l(g), _s2l(b), 1.0)


# ------------------------------------------------------------ material helpers

def set_in(bsdf, name, value, quiet=False):
    if name in bsdf.inputs:
        try:
            bsdf.inputs[name].default_value = value
            return True
        except Exception as e:
            if not quiet:
                log('  set_in fail', name, e)
            return False
    if not quiet:
        log('  missing input', name)
    return False


def rebuild_mat(mat, base, metallic=0.0, roughness=0.35, ior=1.45, transmission=0.0,
                sss=0.0, sss_radius=None, sss_scale=0.01, coat=0.0, coat_rough=0.08,
                sheen=0.0, emission=None, emission_strength=0.0, spec=0.5,
                anisotropic=0.0, alpha=1.0, subsurface_anisotropy=0.0):
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial'); out.location = (320, 0)
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled'); bsdf.location = (0, 0)
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    set_in(bsdf, 'Base Color', base)
    set_in(bsdf, 'Metallic', metallic)
    set_in(bsdf, 'Roughness', roughness)
    set_in(bsdf, 'IOR', ior)
    set_in(bsdf, 'Alpha', alpha)
    set_in(bsdf, 'Specular IOR Level', spec)
    set_in(bsdf, 'Transmission Weight', transmission)
    set_in(bsdf, 'Coat Weight', coat)
    set_in(bsdf, 'Coat Roughness', coat_rough)
    set_in(bsdf, 'Sheen Weight', sheen)
    set_in(bsdf, 'Anisotropic', anisotropic)
    if sss > 0:
        set_in(bsdf, 'Subsurface Weight', sss)
        set_in(bsdf, 'Subsurface Radius', sss_radius or (1.0, 0.75, 0.55))
        set_in(bsdf, 'Subsurface Scale', sss_scale)
        set_in(bsdf, 'Subsurface Anisotropy', subsurface_anisotropy)
    if emission is not None:
        set_in(bsdf, 'Emission Color', emission)
        set_in(bsdf, 'Emission Strength', emission_strength)
    return nt, bsdf


def add_noise_bump(mat, bsdf, scale=45.0, strength=0.12, distance=0.0006, rough_var=0.05, detail=3.0):
    nt = mat.node_tree
    tc = nt.nodes.new('ShaderNodeTexCoord'); tc.location = (-700, -150)
    noise = nt.nodes.new('ShaderNodeTexNoise'); noise.location = (-460, -150)
    noise.inputs['Scale'].default_value = scale
    noise.inputs['Detail'].default_value = detail
    noise.inputs['Roughness'].default_value = 0.6
    nt.links.new(tc.outputs['Object'], noise.inputs['Vector'])
    bump = nt.nodes.new('ShaderNodeBump'); bump.location = (-200, -250)
    bump.inputs['Strength'].default_value = strength
    bump.inputs['Distance'].default_value = distance
    nt.links.new(noise.outputs['Fac'], bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    if rough_var:
        mr = nt.nodes.new('ShaderNodeMapRange'); mr.location = (-200, 30)
        mr.inputs['From Min'].default_value = 0.3
        mr.inputs['From Max'].default_value = 0.7
        mr.inputs['To Min'].default_value = max(0.02, bsdf.inputs['Roughness'].default_value - rough_var)
        mr.inputs['To Max'].default_value = min(1.0, bsdf.inputs['Roughness'].default_value + rough_var)
        nt.links.new(noise.outputs['Fac'], mr.inputs['Value'])
        nt.links.new(mr.outputs['Result'], bsdf.inputs['Roughness'])


def add_warm_base_glow(mat, bsdf, z0, z1, color, strength, power=1.6):
    """Amber inner-light gradient in world Z ('seen through' frosted petals)."""
    nt = mat.node_tree
    geo = nt.nodes.new('ShaderNodeNewGeometry'); geo.location = (-860, 320)
    sep = nt.nodes.new('ShaderNodeSeparateXYZ'); sep.location = (-680, 320)
    nt.links.new(geo.outputs['Position'], sep.inputs['Vector'])
    mr = nt.nodes.new('ShaderNodeMapRange'); mr.location = (-500, 320)
    mr.clamp = True
    mr.inputs['From Min'].default_value = z0
    mr.inputs['From Max'].default_value = z1
    mr.inputs['To Min'].default_value = 1.0
    mr.inputs['To Max'].default_value = 0.0
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    pw = nt.nodes.new('ShaderNodeMath'); pw.operation = 'POWER'; pw.location = (-320, 320)
    pw.inputs[1].default_value = power
    nt.links.new(mr.outputs['Result'], pw.inputs[0])
    ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.location = (-140, 320)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = color
    nt.links.new(pw.outputs['Value'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Emission Color'])
    bsdf.inputs['Emission Strength'].default_value = strength


def apply_recipe(mat, r):
    """Apply a look.json material recipe to an imported material."""
    base = parse_color(r.get('base', '#CCCCCC'))
    nt, b = rebuild_mat(
        mat, base,
        metallic=float(r.get('metallic', 0.0)),
        roughness=float(r.get('roughness', 0.4)),
        ior=float(r.get('ior', 1.45)),
        transmission=float(r.get('transmission', 0.0)),
        sss=float(r.get('sss', 0.0)),
        sss_radius=tuple(r['sss_radius']) if r.get('sss_radius') else None,
        sss_scale=float(r.get('sss_scale', 0.01)),
        coat=float(r.get('coat', 0.0)),
        coat_rough=float(r.get('coat_rough', 0.08)),
        sheen=float(r.get('sheen', 0.0)),
        emission=parse_color(r['emission']) if r.get('emission') is not None else None,
        emission_strength=float(r.get('emission_strength', 0.0)),
        spec=float(r.get('spec', 0.5)),
        anisotropic=float(r.get('anisotropic', 0.0)),
        alpha=float(r.get('alpha', 1.0)),
        subsurface_anisotropy=float(r.get('subsurface_anisotropy', 0.0)),
    )
    if r.get('bump'):
        bcfg = r['bump']
        add_noise_bump(mat, b, scale=float(bcfg.get('scale', 45.0)), strength=float(bcfg.get('strength', 0.1)),
                       distance=float(bcfg.get('distance', 0.0005)), rough_var=float(bcfg.get('rough_var', 0.05)),
                       detail=float(bcfg.get('detail', 3.0)))
    if r.get('glow'):
        g = r['glow']
        add_warm_base_glow(mat, b, z0=float(g.get('z0', 0.03)), z1=float(g.get('z1', 0.09)),
                           color=parse_color(g.get('color', [1.0, 0.34, 0.055])), strength=float(g.get('strength', 2.0)),
                           power=float(g.get('power', 1.3)))
    return nt, b


def simple_mat(name, base, metallic=0.0, roughness=0.5, **kw):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    rebuild_mat(mat, base, metallic=metallic, roughness=roughness, **kw)
    return mat


def make_wood_material(name, tint=1.0, rough=0.38):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial'); out.location = (900, 0)
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled'); bsdf.location = (560, 0)
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    tc = nt.nodes.new('ShaderNodeTexCoord'); tc.location = (-1100, 0)
    mp = nt.nodes.new('ShaderNodeMapping'); mp.location = (-900, 0)
    mp.inputs['Scale'].default_value = (0.22, 6.5, 1.0)
    mp.inputs['Rotation'].default_value = (0.0, 0.0, math.radians(5))
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])
    grain = nt.nodes.new('ShaderNodeTexNoise'); grain.location = (-640, 160)
    grain.inputs['Scale'].default_value = 1.5
    grain.inputs['Detail'].default_value = 6.0
    grain.inputs['Roughness'].default_value = 0.62
    grain.inputs['Distortion'].default_value = 1.1
    nt.links.new(mp.outputs['Vector'], grain.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.location = (-380, 160)
    cr = ramp.color_ramp
    cr.elements[0].position = 0.32; cr.elements[0].color = (0.10 * tint, 0.045 * tint, 0.018 * tint, 1)
    cr.elements[1].position = 0.80; cr.elements[1].color = (0.66 * tint, 0.42 * tint, 0.22 * tint, 1)
    e = cr.elements.new(0.48); e.color = (0.29 * tint, 0.145 * tint, 0.060 * tint, 1)
    e = cr.elements.new(0.64); e.color = (0.47 * tint, 0.275 * tint, 0.13 * tint, 1)
    nt.links.new(grain.outputs['Fac'], ramp.inputs['Fac'])
    mpw = nt.nodes.new('ShaderNodeMapping'); mpw.location = (-900, -300)
    mpw.inputs['Scale'].default_value = (0.16, 2.4, 1.0)
    nt.links.new(tc.outputs['Object'], mpw.inputs['Vector'])
    wave = nt.nodes.new('ShaderNodeTexWave'); wave.location = (-640, -120)
    wave.wave_type = 'BANDS'; wave.bands_direction = 'Y'; wave.wave_profile = 'SIN'
    wave.inputs['Scale'].default_value = 2.4
    wave.inputs['Distortion'].default_value = 16.0
    wave.inputs['Detail'].default_value = 4.0
    wave.inputs['Detail Scale'].default_value = 1.1
    wave.inputs['Detail Roughness'].default_value = 0.6
    nt.links.new(mpw.outputs['Vector'], wave.inputs['Vector'])
    wramp = nt.nodes.new('ShaderNodeMapRange'); wramp.location = (-380, -120)
    wramp.inputs['To Min'].default_value = 0.72; wramp.inputs['To Max'].default_value = 1.12
    nt.links.new(wave.outputs['Fac'], wramp.inputs['Value'])
    mix = nt.nodes.new('ShaderNodeMixRGB'); mix.blend_type = 'MULTIPLY'; mix.location = (0, 120)
    mix.inputs['Fac'].default_value = 0.75
    nt.links.new(ramp.outputs['Color'], mix.inputs['Color1'])
    nt.links.new(wramp.outputs['Result'], mix.inputs['Color2'])
    nt.links.new(mix.outputs['Color'], bsdf.inputs['Base Color'])
    set_in(bsdf, 'Roughness', rough)
    set_in(bsdf, 'Specular IOR Level', 0.42)
    set_in(bsdf, 'Coat Weight', 0.06); set_in(bsdf, 'Coat Roughness', 0.28)
    mp3 = nt.nodes.new('ShaderNodeMapping'); mp3.location = (-900, -560)
    mp3.inputs['Scale'].default_value = (0.10, 42.0, 1.0)
    nt.links.new(tc.outputs['Object'], mp3.inputs['Vector'])
    n3 = nt.nodes.new('ShaderNodeTexNoise'); n3.location = (-640, -560)
    n3.inputs['Scale'].default_value = 2.2; n3.inputs['Detail'].default_value = 3.0; n3.inputs['Roughness'].default_value = 0.55
    nt.links.new(mp3.outputs['Vector'], n3.inputs['Vector'])
    bump = nt.nodes.new('ShaderNodeBump'); bump.location = (280, -260)
    bump.inputs['Strength'].default_value = 0.22; bump.inputs['Distance'].default_value = 0.0012
    nt.links.new(n3.outputs['Fac'], bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    mr2 = nt.nodes.new('ShaderNodeMapRange'); mr2.location = (280, 40)
    mr2.inputs['To Min'].default_value = rough - 0.07; mr2.inputs['To Max'].default_value = rough + 0.09
    nt.links.new(grain.outputs['Fac'], mr2.inputs['Value']); nt.links.new(mr2.outputs['Result'], bsdf.inputs['Roughness'])
    return mat


# -------------------------------------------------------------------- objects

COLL = None


def point_at(obj, target, track='-Z', up='Y'):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat(track, up).to_euler()


def ensure_collection(name='SCENE'):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def link_to(obj, coll):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def add_plane(name, size_x, size_y, loc, mat, coll, rot=(0, 0, 0)):
    me = bpy.data.meshes.new(name)
    hx, hy = size_x / 2.0, size_y / 2.0
    me.from_pydata([(-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0)], [], [(0, 1, 2, 3)])
    me.update()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    ob.location = loc; ob.rotation_euler = rot
    ob.data.materials.append(mat)
    return ob


def add_uv(name, radii, loc, mat, coll, rot=(0, 0, 0), segs=24, rings=12):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segs, ring_count=rings, radius=1.0, location=loc)
    ob = bpy.context.active_object; ob.name = name
    link_to(ob, coll)
    ob.scale = radii; ob.rotation_euler = rot
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.materials.append(mat)
    return ob


def add_cyl(name, radius, depth, loc, mat, coll, rot=(0, 0, 0), verts=48, smooth=True):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc)
    ob = bpy.context.active_object; ob.name = name
    link_to(ob, coll)
    ob.rotation_euler = rot
    if smooth:
        for p in ob.data.polygons:
            p.use_smooth = True
    ob.data.materials.append(mat)
    return ob


def add_cube(name, dims, loc, mat, coll, rot=(0, 0, 0), bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    ob = bpy.context.active_object; ob.name = name
    link_to(ob, coll)
    ob.scale = dims; ob.rotation_euler = rot
    if bevel > 0:
        mod = ob.modifiers.new('bevel', 'BEVEL'); mod.width = bevel; mod.segments = 3
    ob.data.materials.append(mat)
    return ob


def add_area(coll, name, loc, target, size, power, color, shape='DISK', size_y=None, spread=None):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.shape = shape
    if shape == 'RECTANGLE':
        ld.size = size
        ld.size_y = size_y or size
    else:
        ld.size = size
    ld.energy = power
    ld.color = color
    if spread is not None:
        try:
            ld.spread = spread
        except Exception:
            pass
    ob = bpy.data.objects.new(name, ld)
    coll.objects.link(ob)
    ob.location = loc
    point_at(ob, target)
    return ob


def add_point(coll, name, loc, power, color, radius=0.02):
    ld = bpy.data.lights.new(name, 'POINT')
    ld.energy = power
    ld.color = color
    ld.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, ld)
    coll.objects.link(ob)
    ob.location = loc
    return ob


def wipe_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for blk in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.images):
        for b in list(blk):
            try:
                blk.remove(b)
            except Exception:
                pass


# -------------------------------------------------------------------- product

def mesh_world_bbox(objs):
    xs, ys, zs = [], [], []
    for o in objs:
        if o.type != 'MESH':
            continue
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            xs.append(w.x); ys.append(w.y); zs.append(w.z)
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def import_product(glb_path, coll, product, log):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=glb_path)
    new_objs = [o for o in bpy.data.objects if o not in before]
    top_level = [o for o in new_objs if o.parent is None]
    meshes = [o for o in new_objs if o.type == 'MESH']
    log('imported %d objects (%d meshes, %d top-level roots) from %s' % (len(new_objs), len(meshes), len(top_level), glb_path))
    root = bpy.data.objects.new('PRODUCT_ROOT', None)
    coll.objects.link(root)
    bpy.context.view_layer.update()
    for o in top_level:
        mw = o.matrix_world.copy()
        o.parent = root
        o.matrix_world = mw
    bpy.context.view_layer.update()
    if product.get('fit_height') is not None:
        (x0, y0, z0), (x1, y1, z1) = mesh_world_bbox(meshes)
        s = float(product['fit_height']) / max(1e-9, (z1 - z0))
        cxy = product.get('center_xy', [0.0, 0.0])
        bottom = float(product.get('bottom_z', 0.0))
        off = [cxy[0] - (x0 + x1) * 0.5 * s, cxy[1] - (y0 + y1) * 0.5 * s, bottom - z0 * s]
    else:
        s = float(product.get('scale', 1.0))
        off = [float(v) for v in product.get('offset', [0.0, 0.0, 0.0])]
    rz = math.radians(float(product.get('rot_z_deg', 0.0)))
    root.scale = (s, s, s)
    root.rotation_euler = (0.0, 0.0, rz)
    root.location = off
    bpy.context.view_layer.update()
    log('product placement: scale=%.6f offset=%s rot_z_deg=%s' % (s, [round(v, 5) for v in off], product.get('rot_z_deg', 0.0)))
    # product bounds after placement (useful for mist outlet / light tuning)
    (bx0, by0, bz0), (bx1, by1, bz1) = mesh_world_bbox(meshes)
    log('product world bbox: x %.4f..%.4f  y %.4f..%.4f  z %.4f..%.4f' % (bx0, bx1, by0, by1, bz0, bz1))
    return root, new_objs, {'min': [bx0, by0, bz0], 'max': [bx1, by1, bz1]}


def apply_nudges(nudges, log):
    if not nudges:
        return
    bpy.context.view_layer.update()
    for n in nudges:
        prefix = n['material']
        tr = Vector(n['translate'])
        moved = 0
        for o in list(bpy.data.objects):
            if o.type != 'MESH':
                continue
            if not any(s.material and s.material.name.split(' ')[0] == prefix for s in o.material_slots):
                continue
            if n.get('min_polys') is not None and len(o.data.polygons) < int(n['min_polys']):
                continue
            zs = [(o.matrix_world @ Vector(c)).z for c in o.bound_box]
            if n.get('min_world_z') is not None and min(zs) <= float(n['min_world_z']):
                continue
            if n.get('max_world_z') is not None and max(zs) >= float(n['max_world_z']):
                continue
            o.matrix_world = Matrix.Translation(tr) @ o.matrix_world
            moved += 1
            log('nudge %s: %s by %s' % (o.name, prefix, tuple(round(v, 5) for v in tr)))
        log('nudge %s -> moved %d object(s)' % (prefix, moved))
    bpy.context.view_layer.update()


# --------------------------------------------------------------------- studio

def build_backdrop_mat():
    mat = bpy.data.materials.get('SCN_BackdropMat')
    if mat is None:
        mat = bpy.data.materials.new('SCN_BackdropMat')
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial'); out.location = (500, 0)
    em = nt.nodes.new('ShaderNodeEmission'); em.location = (260, 0)
    tc = nt.nodes.new('ShaderNodeTexCoord'); tc.location = (-620, 0)
    sep = nt.nodes.new('ShaderNodeSeparateXYZ'); sep.location = (-440, 0)
    ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.location = (-240, 0)
    cr = ramp.color_ramp
    cr.elements[0].position = 0.0; cr.elements[0].color = (0.20, 0.135, 0.09, 1)
    cr.elements[1].position = 1.0; cr.elements[1].color = (0.42, 0.31, 0.22, 1)
    e = cr.elements.new(0.45); e.color = (0.62, 0.48, 0.35, 1)
    e = cr.elements.new(0.78); e.color = (0.86, 0.70, 0.54, 1)
    nt.links.new(tc.outputs['Generated'], sep.inputs['Vector'])
    nt.links.new(sep.outputs['Y'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], em.inputs['Color'])
    em.inputs['Strength'].default_value = 0.8
    nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
    return mat


def build_backdrop(coll):
    """Warm studio backdrop used by shots that face away from the window set."""
    mat = build_backdrop_mat()
    ob = add_plane('SCN_ShotBackdrop', 8.0, 6.0, (0.0, 0.0, 1.05), mat, coll)
    ob.hide_render = True
    return ob


def make_mist_mat(name, strength, density):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial'); out.location = (760, 0)
    mix = nt.nodes.new('ShaderNodeMixShader'); mix.location = (540, 0)
    tr = nt.nodes.new('ShaderNodeBsdfTransparent'); tr.location = (280, 140)
    tl = nt.nodes.new('ShaderNodeBsdfTranslucent'); tl.location = (280, -20)
    tl.inputs['Color'].default_value = (1.0, 0.95, 0.88, 1.0)
    em = nt.nodes.new('ShaderNodeEmission'); em.location = (280, -200)
    em.inputs['Color'].default_value = (1.0, 0.92, 0.82, 1.0); em.inputs['Strength'].default_value = strength
    add = nt.nodes.new('ShaderNodeAddShader'); add.location = (420, -100)
    nt.links.new(tl.outputs['BSDF'], add.inputs[0]); nt.links.new(em.outputs['Emission'], add.inputs[1])
    nt.links.new(tr.outputs['BSDF'], mix.inputs[1]); nt.links.new(add.outputs['Shader'], mix.inputs[2])
    nt.links.new(mix.outputs['Shader'], out.inputs['Surface'])
    tc = nt.nodes.new('ShaderNodeTexCoord'); tc.location = (-900, 0)
    sep = nt.nodes.new('ShaderNodeSeparateXYZ'); sep.location = (-700, 0)
    nt.links.new(tc.outputs['Generated'], sep.inputs['Vector'])
    e_ramp = nt.nodes.new('ShaderNodeValToRGB'); e_ramp.location = (-460, 120)
    e_ramp.color_ramp.interpolation = 'EASE'
    e_ramp.color_ramp.elements[0].position = 0.0; e_ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
    e_ramp.color_ramp.elements[1].position = 0.5; e_ramp.color_ramp.elements[1].color = (1, 1, 1, 1)
    e2 = e_ramp.color_ramp.elements.new(1.0); e2.color = (0, 0, 0, 1)
    nt.links.new(sep.outputs['Y'], e_ramp.inputs['Fac'])
    v_ramp = nt.nodes.new('ShaderNodeValToRGB'); v_ramp.location = (-460, -160)
    v_ramp.color_ramp.interpolation = 'EASE'
    v_ramp.color_ramp.elements[0].position = 0.0; v_ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
    v_ramp.color_ramp.elements[1].position = 0.30; v_ramp.color_ramp.elements[1].color = (1, 1, 1, 1)
    v2 = v_ramp.color_ramp.elements.new(0.70); v2.color = (0.45, 0.45, 0.45, 1)
    v3 = v_ramp.color_ramp.elements.new(1.0); v3.color = (0, 0, 0, 1)
    nt.links.new(sep.outputs['Z'], v_ramp.inputs['Fac'])
    mul = nt.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; mul.location = (0, 0)
    mul2 = nt.nodes.new('ShaderNodeMath'); mul2.operation = 'MULTIPLY'; mul2.location = (180, 0)
    mul2.inputs[1].default_value = density
    nt.links.new(e_ramp.outputs['Color'], mul.inputs[0]); nt.links.new(v_ramp.outputs['Color'], mul.inputs[1])
    nt.links.new(mul.outputs['Value'], mul2.inputs[0]); nt.links.new(mul2.outputs['Value'], mix.inputs['Fac'])
    return mat


def add_wisp(coll, name, mat, height, width0, width1, drift, phase, loc, segs=26, cols=6, swirl=0.006):
    verts = []; faces = []
    for i in range(segs + 1):
        t = i / float(segs)
        z = height * t
        cx = drift * math.sin(t * math.pi * 1.15 + phase) * t + swirl * math.sin(t * 9.0 + phase * 2.0) * t
        w = width0 + (width1 - width0) * (t ** 0.8)
        for j in range(cols + 1):
            u = j / float(cols)
            y = cx + (u - 0.5) * w
            x = -0.5 * swirl * ((u - 0.5) * 2.0) ** 2 * (0.3 + t)
            verts.append((x, y, z))
    for i in range(segs):
        for j in range(cols):
            a = i * (cols + 1) + j
            faces.append((a, a + 1, a + cols + 2, a + cols + 1))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.update()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me); coll.objects.link(ob)
    ob.location = loc; ob.rotation_euler = (0.0, 0.0, math.radians(-14.0))
    me.materials.append(mat)
    try:
        ob.visible_shadow = False
    except Exception:
        pass
    return ob


def build_studio(coll, studio, log):
    """Warm lifestyle tabletop set (table, wall, window glow, sheer curtains, props, mist)."""
    scfg = studio if isinstance(studio, dict) else {}
    backdrop = build_backdrop(coll)
    if scfg.get('enabled', True) is False:
        log('studio disabled: product only')
        return {'backdrop': backdrop}
    parts = {'backdrop': backdrop}

    # ---- table ----
    if scfg.get('table', True):
        table_mat = make_wood_material('SCN_TableWood', tint=float(scfg.get('table_tint', 1.0)), rough=float(scfg.get('table_rough', 0.40)))
        tsize = float(scfg.get('table_size', 7.0))
        parts['table'] = add_plane('SCN_Table', tsize, tsize, (0, 0, float(scfg.get('table_z', -0.0006))), table_mat, coll,
                                   rot=(0, 0, math.radians(float(scfg.get('table_rot_deg', 64.0)))))

    # ---- wall + glowing window ----
    if scfg.get('wall_window', True):
        wall_mat = simple_mat('SCN_Wall', (0.69, 0.58, 0.46, 1), roughness=0.9)
        parts['wall'] = add_plane('SCN_WallPlane', 7.0, 4.0, (-1.72, 0.92, 0.9), wall_mat, coll,
                                  rot=(math.radians(90), 0, math.radians(64)))
        win_mat = bpy.data.materials.get('SCN_Window') or bpy.data.materials.new('SCN_Window')
        win_mat.use_nodes = True
        nt = win_mat.node_tree; nt.nodes.clear()
        out = nt.nodes.new('ShaderNodeOutputMaterial')
        em = nt.nodes.new('ShaderNodeEmission')
        tc = nt.nodes.new('ShaderNodeTexCoord')
        mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (7.0, 0.5, 1.0)
        noise = nt.nodes.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 2.2; noise.inputs['Detail'].default_value = 2.0
        ramp = nt.nodes.new('ShaderNodeValToRGB')
        ramp.color_ramp.elements[0].position = 0.30; ramp.color_ramp.elements[0].color = (0.55, 0.40, 0.26, 1)
        ramp.color_ramp.elements[1].position = 0.68; ramp.color_ramp.elements[1].color = (1.0, 0.84, 0.62, 1)
        nt.links.new(tc.outputs['Object'], mp.inputs['Vector']); nt.links.new(mp.outputs['Vector'], noise.inputs['Vector'])
        nt.links.new(noise.outputs['Fac'], ramp.inputs['Fac'])
        nt.links.new(ramp.outputs['Color'], em.inputs['Color'])
        em.inputs['Strength'].default_value = float(scfg.get('window_strength', 2.2))
        nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
        parts['window'] = add_plane('SCN_WindowGlow', 1.5, 2.2, (-1.93, -0.10, 0.95), win_mat, coll,
                                    rot=(math.radians(90), 0, math.radians(64)))

    # ---- sheer curtains ----
    if scfg.get('curtains', True):
        sheer = bpy.data.materials.get('SCN_Sheer') or bpy.data.materials.new('SCN_Sheer')
        sheer.use_nodes = True
        nt = sheer.node_tree; nt.nodes.clear()
        out = nt.nodes.new('ShaderNodeOutputMaterial'); mix = nt.nodes.new('ShaderNodeMixShader')
        tr = nt.nodes.new('ShaderNodeBsdfTransparent'); tr.inputs['Color'].default_value = (0.96, 0.92, 0.86, 1)
        df = nt.nodes.new('ShaderNodeBsdfDiffuse'); df.inputs['Color'].default_value = (0.95, 0.90, 0.82, 1)
        em2 = nt.nodes.new('ShaderNodeEmission'); em2.inputs['Color'].default_value = (1.0, 0.9, 0.76, 1); em2.inputs['Strength'].default_value = 0.55
        add2 = nt.nodes.new('ShaderNodeAddShader'); nt.links.new(df.outputs['BSDF'], add2.inputs[0]); nt.links.new(em2.outputs['Emission'], add2.inputs[1])
        mix.inputs['Fac'].default_value = 0.42
        nt.links.new(tr.outputs['BSDF'], mix.inputs[1]); nt.links.new(add2.outputs['Shader'], mix.inputs[2])
        nt.links.new(mix.outputs['Shader'], out.inputs['Surface'])
        ncur = int(scfg.get('curtain_strips', 5))
        for i in range(ncur):
            add_plane('PROP_Curtain%d' % i, 0.16, 2.15, (-2.25 + i * 0.15, -0.55 + i * 0.08, 0.95), sheer, coll,
                      rot=(math.radians(90), 0, math.radians(64)))

    # ---- blurred background props ----
    if scfg.get('props', True):
        ceramic = simple_mat('PROP_Ceramic', srgb(232, 222, 206), roughness=0.28, coat=0.4, coat_rough=0.15)
        coffee = simple_mat('PROP_Coffee', srgb(60, 36, 20), roughness=0.25, coat=0.3)
        tray_wood = make_wood_material('PROP_TrayWood', tint=0.72, rough=0.42)
        cover1 = simple_mat('PROP_BookCover1', srgb(214, 203, 184), roughness=0.75)
        cover2 = simple_mat('PROP_BookCover2', srgb(194, 178, 156), roughness=0.75)
        pages = simple_mat('PROP_Pages', srgb(240, 234, 222), roughness=0.85)
        pot_mat = simple_mat('PROP_Pot', srgb(205, 188, 165), roughness=0.7)
        leaf_mat = simple_mat('PROP_Leaf', srgb(52, 92, 44), roughness=0.45, transmission=0.15, sheen=0.2)
        stem_mat = simple_mat('PROP_Stem', srgb(70, 86, 45), roughness=0.6)

        cup_pos = Vector((-0.72, 0.68, 0.0))
        add_cyl('PROP_Tray', 0.125, 0.012, cup_pos + Vector((0, 0, 0.006)), tray_wood, coll, verts=64)
        add_cyl('PROP_Saucer', 0.085, 0.010, cup_pos + Vector((0, 0, 0.017)), ceramic, coll, verts=64)
        add_cyl('PROP_Cup', 0.048, 0.082, cup_pos + Vector((0, 0, 0.062)), ceramic, coll, verts=48)
        bpy.ops.mesh.primitive_torus_add(major_radius=0.030, minor_radius=0.0075, location=cup_pos + Vector((0.058, 0.0, 0.065)),
                                         rotation=(math.radians(90), 0, 0))
        h = bpy.context.active_object; h.name = 'PROP_CupHandle'; link_to(h, coll)
        for p in h.data.polygons:
            p.use_smooth = True
        h.data.materials.append(ceramic)
        add_cyl('PROP_Coffee', 0.041, 0.002, cup_pos + Vector((0, 0, 0.1025)), coffee, coll, verts=48)
        bk = Vector((-0.50, 0.86, 0.0))
        add_cube('PROP_Book1', (0.30, 0.22, 0.032), bk + Vector((0, 0, 0.016)), cover1, coll, rot=(0, 0, math.radians(-14)), bevel=0.003)
        add_cube('PROP_Book1Pages', (0.288, 0.208, 0.022), bk + Vector((0.006, 0.003, 0.016)), pages, coll, rot=(0, 0, math.radians(-14)))
        add_cube('PROP_Book2', (0.25, 0.185, 0.028), bk + Vector((0.008, 0.01, 0.046)), cover2, coll, rot=(0, 0, math.radians(-6)), bevel=0.003)
        add_cube('PROP_Book2Pages', (0.24, 0.175, 0.019), bk + Vector((0.014, 0.014, 0.046)), pages, coll, rot=(0, 0, math.radians(-6)))
        pl = Vector((-0.62, 1.20, 0.0))
        add_cyl('PROP_Pot', 0.065, 0.10, pl + Vector((0, 0, 0.05)), pot_mat, coll, verts=48)
        add_cyl('PROP_Soil', 0.058, 0.006, pl + Vector((0, 0, 0.101)), coffee, coll, verts=32)
        add_cyl('PROP_Stem', 0.006, 0.24, pl + Vector((0, 0, 0.22)), stem_mat, coll, verts=12)
        random.seed(7)
        for i in range(11):
            ang = math.radians(i * 63 + 15)
            hh = 0.16 + (i % 4) * 0.055
            rr = 0.055 + 0.02 * (i % 3)
            c = pl + Vector((math.cos(ang) * rr, math.sin(ang) * rr, hh))
            add_uv('PROP_Leaf%d' % i, (0.010 + 0.003 * (i % 3), 0.060 + 0.012 * (i % 4), 0.003), c, leaf_mat, coll,
                   rot=(math.radians(35 + 20 * (i % 3)), math.radians(random.uniform(-25, 25)), ang), segs=16, rings=8)

    # ---- mist wisps from the outlet ----
    mcfg = scfg.get('mist', True)
    if mcfg:
        mcfg = mcfg if isinstance(mcfg, dict) else {}
        outlet = Vector(mcfg.get('outlet', [0.0, 0.0, 0.0915]))
        mist_a = make_mist_mat('SCN_MistA', strength=1.35, density=0.44)
        mist_b = make_mist_mat('SCN_MistB', strength=1.1, density=0.30)
        add_wisp(coll, 'PROP_Mist1', mist_a, 0.085, 0.005, 0.030, 0.014, 0.2, outlet)
        add_wisp(coll, 'PROP_Mist2', mist_b, 0.115, 0.006, 0.038, -0.022, 1.4, outlet + Vector((-0.004, 0.004, 0.0)), segs=30)
        add_wisp(coll, 'PROP_Mist3', mist_b, 0.070, 0.005, 0.024, 0.016, 2.6, outlet + Vector((0.003, 0.006, 0.0)))
        parts['mist'] = outlet
    return parts


def build_lights(coll, lcfg, log):
    lcfg = lcfg if isinstance(lcfg, dict) else {}
    add_area(coll, 'LIGHT_KeyWindow', (-0.55, 0.36, 0.78), (0, 0, 0.045), 0.55, 10.0, (1.0, 0.84, 0.68), shape='RECTANGLE', size_y=0.75)
    add_area(coll, 'LIGHT_LeftRim', (-0.62, -0.10, 0.42), (0, 0, 0.05), 0.30, 4.8, (1.0, 0.82, 0.65), shape='RECTANGLE', size_y=0.50)
    add_area(coll, 'LIGHT_FrontFill', (0.58, -0.48, 0.36), (0, 0, 0.04), 0.50, 2.2, (1.0, 0.92, 0.83))
    add_area(coll, 'LIGHT_TopSoft', (0.02, 0.02, 0.82), (0, 0, 0.04), 0.65, 3.0, (1.0, 0.94, 0.86))
    add_area(coll, 'LIGHT_BackRim', (0.10, 0.55, 0.30), (0, 0, 0.06), 0.35, 5.0, (1.0, 0.78, 0.58))
    inner = lcfg.get('inner', {'radius': 0.072, 'z': 0.050, 'power': 0.16, 'center_power': 0.22, 'color': [1.0, 0.46, 0.16]})
    if inner:
        col = inner.get('color', [1.0, 0.46, 0.16])
        for i in range(6):
            a = math.radians(i * 60 + 30)
            add_point(coll, 'LIGHT_Inner%d' % i, (math.cos(a) * inner.get('radius', 0.072), math.sin(a) * inner.get('radius', 0.072), inner.get('z', 0.050)),
                      inner.get('power', 0.16), col, 0.012)
        add_point(coll, 'LIGHT_InnerCenter', (0.0, 0.0, inner.get('z', 0.050) - 0.002), inner.get('center_power', 0.22), col, 0.015)
    led = lcfg.get('led', [0.06908, 0.0, 0.017388])
    if led:
        add_point(coll, 'LIGHT_LED', Vector(led), float(lcfg.get('led_power', 0.022)), lcfg.get('led_color', [1.0, 0.46, 0.10]), float(lcfg.get('led_radius', 0.004)))


# --------------------------------------------------------------------- camera

def cam_location(az_deg, el_deg, dist, target):
    az = math.radians(az_deg); el = math.radians(el_deg)
    t = Vector(target)
    return Vector((dist * math.cos(el) * math.cos(az), -dist * math.cos(el) * math.sin(az), t.z + dist * math.sin(el)))


def set_camera(cam, az_deg, el_deg, dist, lens, target):
    loc = cam_location(az_deg, el_deg, dist, target)
    cam.location = loc
    cam.rotation_euler = (Vector(target) - loc).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens
    return loc


def build_camera(coll, ccfg, log):
    target = Vector(ccfg.get('target', [0.0, 0.0, 0.05]))
    focus = bpy.data.objects.new('FOCUS_Target', None); coll.objects.link(focus); focus.location = target
    az = float(ccfg.get('az', 14.0)); el = float(ccfg.get('el', 17.0)); dist = float(ccfg.get('dist', 0.455))
    lens = float(ccfg.get('lens', 55.0))
    cd = bpy.data.cameras.new('CAM_Hero')
    cd.lens = lens
    cd.sensor_width = float(ccfg.get('sensor_width', 36.0))
    cd.clip_start = 0.01; cd.clip_end = 100.0
    cd.dof.use_dof = bool(ccfg.get('dof', True))
    cd.dof.focus_object = focus
    cd.dof.aperture_fstop = float(ccfg.get('fstop', 13.0))
    cam = bpy.data.objects.new('CAM_Hero', cd); coll.objects.link(cam)
    loc = set_camera(cam, az, el, dist, lens, target)
    bpy.context.scene.camera = cam
    log('camera az=%s el=%s dist=%s lens=%s target=%s pos=%s' % (az, el, dist, lens, list(target), [round(v, 4) for v in loc]))
    return cam, focus


# --------------------------------------------------------------------- render

def setup_render(sc, rcfg, log):
    sc.render.engine = rcfg.get('engine', 'CYCLES')
    sc.cycles.device = rcfg.get('device', 'GPU')
    compute = rcfg.get('compute', 'OPTIX')
    try:
        cp = bpy.context.preferences.addons['cycles'].preferences
        cp.compute_device_type = compute
        cp.get_devices()
        for d in cp.devices:
            d.use = (d.type in (compute, 'CUDA', 'HIP', 'ONEAPI', 'METAL'))
        if not any(d.use for d in cp.devices):
            sc.cycles.device = 'CPU'
            log('no GPU device found, falling back to CPU')
    except Exception as e:
        log('GPU setup note: %s -> CPU' % e)
        sc.cycles.device = 'CPU'
    sc.cycles.samples = int(rcfg.get('samples', 192))
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = float(rcfg.get('adaptive_threshold', 0.012))
    sc.cycles.use_denoising = bool(rcfg.get('denoise', True))
    if sc.cycles.use_denoising:
        try:
            sc.cycles.denoiser = rcfg.get('denoiser', 'OPTIX')
        except Exception as e:
            log('denoiser set note:', e)
    sc.cycles.max_bounces = int(rcfg.get('max_bounces', 10))
    sc.cycles.diffuse_bounces = int(rcfg.get('diffuse_bounces', 4))
    sc.cycles.glossy_bounces = int(rcfg.get('glossy_bounces', 5))
    sc.cycles.transmission_bounces = int(rcfg.get('transmission_bounces', 8))
    sc.cycles.transparent_max_bounces = int(rcfg.get('transparent_max_bounces', 12))
    sc.cycles.volume_bounces = int(rcfg.get('volume_bounces', 0))
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = bool(rcfg.get('caustics_refractive', False))
    rx, ry = rcfg.get('resolution', [1536, 1536])
    sc.render.resolution_x = int(rx); sc.render.resolution_y = int(ry); sc.render.resolution_percentage = 100
    sc.render.film_transparent = bool(rcfg.get('film_transparent', False))
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = rcfg.get('color_mode', 'RGB')
    sc.render.image_settings.color_depth = rcfg.get('color_depth', '8')
    sc.view_settings.view_transform = rcfg.get('view_transform', 'AgX')
    sc.view_settings.look = rcfg.get('look', 'AgX - Punchy')
    sc.view_settings.exposure = float(rcfg.get('exposure', -0.12))
    sc.view_settings.gamma = float(rcfg.get('gamma', 1.0))
    log('render: %s %s %s samples=%d threshold=%s res=%dx%d view=%s/%s exp=%s' % (
        sc.render.engine, sc.cycles.device, compute, sc.cycles.samples, sc.cycles.adaptive_threshold, sc.render.resolution_x, sc.render.resolution_y,
        sc.view_settings.view_transform, sc.view_settings.look, sc.view_settings.exposure))


def main():
    global COLL
    args = script_args()
    if not args:
        raise SystemExit('usage: blender_build.py <look.json>')
    look_path = os.path.abspath(args[0])
    with open(look_path, 'r', encoding='utf-8') as f:
        cfg = json.load(f)
    work = cfg['work_dir']
    base = os.path.dirname(look_path)

    def resolve(p):
        if os.path.isabs(p):
            return p
        return os.path.normpath(os.path.join(work, p))

    glb_path = resolve(cfg.get('glb', 'model.glb'))
    blend_path = resolve(cfg.get('blend', 'scene.blend'))
    sc = bpy.context.scene
    log('look config: %s' % look_path)
    log('glb: %s' % glb_path)

    wipe_scene()
    coll = ensure_collection('SCENE')
    COLL = coll

    # ---- product --------------------------------------------------------------
    product = cfg.get('product', {}) or {}
    root, new_objs, pbbox = import_product(glb_path, coll, product, log)
    apply_nudges(cfg.get('nudges') or [], log)

    # ---- materials --------------------------------------------------------------
    mats = {}
    for m in bpy.data.materials:
        if m.name.startswith('M-'):
            mats[m.name.split(' ')[0]] = m
    log('imported product materials: %s' % sorted(mats.keys()))
    recipes = cfg.get('materials', {}) or {}
    for key, r in recipes.items():
        mkey = key if key.startswith('M-') else 'M-' + key
        if mkey not in mats:
            log('WARNING: no imported material for recipe %s' % key)
            continue
        apply_recipe(mats[mkey], r)
        log('material %s <- recipe (%s)' % (mkey, ', '.join(sorted(r.keys()))))

    # ---- studio, lights, camera, world -------------------------------------------
    studio_parts = build_studio(coll, cfg.get('studio', {}), log)
    build_lights(coll, cfg.get('lights', {}), log)
    cam, focus = build_camera(coll, cfg.get('camera', {}) or {}, log)

    wcfg = cfg.get('world', {}) or {}
    w = bpy.data.worlds.get('RBR_World') or bpy.data.worlds.new('RBR_World')
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get('Background')
    if bg is None:
        w.node_tree.nodes.clear()
        bg = w.node_tree.nodes.new('ShaderNodeBackground'); outw = w.node_tree.nodes.new('ShaderNodeOutputWorld')
        w.node_tree.links.new(bg.outputs['Background'], outw.inputs['Surface'])
    wc = wcfg.get('color', [0.78, 0.68, 0.56])
    bg.inputs['Color'].default_value = (float(wc[0]), float(wc[1]), float(wc[2]), 1.0)
    bg.inputs['Strength'].default_value = float(wcfg.get('strength', 0.22))

    # ---- render settings + output path --------------------------------------------
    rcfg = dict(cfg.get('render', {}) or {})
    setup_render(sc, rcfg, log)
    out_png = cfg.get('output_png', 'render.png')
    sc.render.filepath = out_png if (out_png.startswith('//') or os.path.isabs(out_png)) else '//' + out_png

    # ---- save blend -----------------------------------------------------------------
    bdir = os.path.dirname(blend_path)
    if bdir and not os.path.isdir(bdir):
        os.makedirs(bdir)
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    log('saved blend: %s exists=%s bytes=%s' % (blend_path, os.path.exists(blend_path), os.path.getsize(blend_path) if os.path.exists(blend_path) else 0))
    log('objects=%d meshes=%d lights=%d materials=%d' % (
        len(sc.objects), len([o for o in sc.objects if o.type == 'MESH']), len([o for o in sc.objects if o.type == 'LIGHT']), len(bpy.data.materials)))
    report = {
        'ok': True, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'look_config': look_path, 'glb': glb_path, 'blend': blend_path,
        'product_bbox': pbbox, 'output_png': sc.render.filepath,
        'objects': len(sc.objects), 'lights': len([o for o in sc.objects if o.type == 'LIGHT']),
        'product_materials': sorted(mats.keys()), 'recipe_keys': sorted(recipes.keys()),
        'camera': {'name': cam.name, 'location': [round(v, 5) for v in cam.location], 'lens': cam.data.lens, 'target': [round(v, 5) for v in focus.location]},
    }
    with open(os.path.join(work, 'blender_build_report.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open(os.path.join(work, 'blender_build_log.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(LOG_LINES))
    log('BUILD_OK')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        tb = traceback.format_exc()
        log('BUILD_ERROR')
        log(tb)
        try:
            wd = None
            args = script_args()
            if args:
                with open(os.path.abspath(args[0]), 'r', encoding='utf-8') as f:
                    wd = json.load(f).get('work_dir')
            if wd and os.path.isdir(wd):
                with open(os.path.join(wd, 'blender_build_log.txt'), 'w', encoding='utf-8') as f:
                    f.write('\n'.join(LOG_LINES))
        except Exception:
            pass
        raise
