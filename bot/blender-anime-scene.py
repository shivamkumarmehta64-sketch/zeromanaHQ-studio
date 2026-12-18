"""ZENKURO Blender 5.3 Cel-Shaded 3D Anime Keyframe Generator.
Generates 4 original anime-studio cel-shaded battle plates (1080x1350)
with inverted-hull ink outlines, ShaderToRGB toon shading, and glowing energy arcs.

Usage:
  blender -b -P bot/blender-anime-scene.py -- --out-dir out/blender-test --hero "#22D3EE" --foe "#EF4444"
"""
import argparse
import math
import os
import sys
import bpy
from mathutils import Euler, Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--hero", default="#22D3EE")
    ap.add_argument("--foe", default="#EF4444")
    return ap.parse_args(argv)


def hex_to_rgba(h, a=1.0):
    h = h.lstrip("#")
    if len(h) != 6:
        return (0.13, 0.83, 0.93, a)
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)) + (a,)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_toon_mat(name, base_rgba, shadow_rgba, rim_rgba):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfDiffuse")
    s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = shadow_rgba
    ramp.color_ramp.elements[1].position = 0.36
    ramp.color_ramp.elements[1].color = base_rgba

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.28
    rim_ramp = nt.nodes.new("ShaderNodeValToRGB")
    rim_ramp.color_ramp.interpolation = "CONSTANT"
    rim_ramp.color_ramp.elements[0].position = 0.0
    rim_ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
    rim_ramp.color_ramp.elements[1].position = 0.62
    rim_ramp.color_ramp.elements[1].color = rim_rgba

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "ADD"
    mix.inputs["Factor"].default_value = 0.95

    nt.links.new(bsdf.outputs["BSDF"], s2rgb.inputs["Shader"])
    nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs[6])
    nt.links.new(rim_ramp.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], out.inputs["Surface"])
    return mat


def make_emissive_mat(name, rgba, strength=9.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgba
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def make_ink_mat():
    mat = bpy.data.materials.new("InkOutline")
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.01, 0.01, 0.015, 1.0)
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def add_ink_outline(obj, ink_mat, thickness=0.035):
    obj.data.materials.append(ink_mat)
    mod = obj.modifiers.new("InkHull", "SOLIDIFY")
    mod.thickness = thickness
    mod.offset = -1.0
    mod.use_flip_normals = True
    mod.material_offset = len(obj.data.materials) - 1


def setup_world_and_render(out_res=(1080, 1350)):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = out_res[0]
    sc.render.resolution_y = out_res[1]
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.eevee.taa_render_samples = 16

    w = bpy.data.worlds.new("AnimeWorld")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.018, 0.020, 0.032, 1.0)
        bg.inputs["Strength"].default_value = 1.0

    bpy.ops.object.light_add(type="SUN", location=(5, -5, 8))
    sun = bpy.context.active_object
    sun.data.energy = 3.2
    sun.rotation_euler = Euler((math.radians(52), 0, math.radians(34)))

    bpy.ops.object.camera_add(location=(0, -8.5, 1.8))
    cam = bpy.context.active_object
    sc.camera = cam
    cam.data.lens = 42
    return sc, cam


def aim_camera(cam, target=(0, 0, 1.4), roll_deg=0.0):
    direction = Vector(target) - cam.location
    rot = direction.to_track_quat("-Z", "Y").to_euler()
    rot.rotate_axis("Z", math.radians(roll_deg))
    cam.rotation_euler = rot


def build_scene(hero_col, foe_col):
    ink = make_ink_mat()
    toon_dark = make_toon_mat("ToonDark", (0.12, 0.14, 0.22, 1), (0.03, 0.035, 0.06, 1), hero_col)
    toon_stone = make_toon_mat("ToonStone", (0.18, 0.16, 0.20, 1), (0.05, 0.04, 0.07, 1), foe_col)
    glow_hero = make_emissive_mat("GlowHero", hero_col, 11.0)
    glow_foe = make_emissive_mat("GlowFoe", foe_col, 11.0)
    glow_gold = make_emissive_mat("GlowGold", (1.0, 0.83, 0.0, 1.0), 12.0)

    # Stylized anime warrior silhouette (torso, cloak, head, glowing katana)
    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=0.95, radius2=0.42, depth=2.3, location=(-0.6, 0, 1.15))
    body = bpy.context.active_object
    body.data.materials.append(toon_dark)
    add_ink_outline(body, ink, 0.04)

    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.42, location=(-0.6, 0, 2.55))
    head = bpy.context.active_object
    head.data.materials.append(toon_dark)
    add_ink_outline(head, ink, 0.03)

    # Glowing Hero Katana / Blade
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0.65, -0.3, 1.95))
    blade = bpy.context.active_object
    blade.scale = (0.06, 0.02, 2.1)
    blade.rotation_euler = Euler((math.radians(18), math.radians(-42), 0))
    blade.data.materials.append(glow_hero)

    # Sweeping Slash Crescent
    bpy.ops.mesh.primitive_torus_add(major_radius=2.6, minor_radius=0.055, location=(0, 0, 1.7))
    slash = bpy.context.active_object
    slash.scale = (1.3, 0.8, 1.0)
    slash.rotation_euler = Euler((math.radians(65), math.radians(-28), math.radians(15)))
    slash.data.materials.append(glow_hero)

    # Antagonist Domain Rings & Obsidian Shards
    for i, (r, tilt) in enumerate([(1.9, 25), (2.7, -38), (3.4, 52)]):
        bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=0.04, location=(1.1, 1.8, 2.1))
        ring = bpy.context.active_object
        ring.rotation_euler = Euler((math.radians(tilt), math.radians(i * 35), 0))
        ring.data.materials.append(glow_foe if i % 2 == 0 else glow_gold)

    # Floating shattered monoliths (3D depth)
    pillars = [(-3.2, 2.5, 1.6, 0.5, 3.6, 12), (2.9, 3.1, 2.0, 0.55, 4.2, -16), (-1.8, 5.2, 2.8, 0.7, 5.0, 8), (1.7, -1.6, 0.7, 0.35, 1.4, -22)]
    for x, y, z, rad, h, rotz in pillars:
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z))
        p = bpy.context.active_object
        p.scale = (rad, rad, h)
        p.rotation_euler = Euler((math.radians(8), math.radians(-6), math.radians(rotz)))
        p.data.materials.append(toon_stone)
        add_ink_outline(p, ink, 0.035)


def main():
    args = parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    hero_col = hex_to_rgba(args.hero)
    foe_col = hex_to_rgba(args.foe)

    clear_scene()
    sc, cam = setup_world_and_render((1080, 1350))
    build_scene(hero_col, foe_col)

    shots = [
        ("01-hero-01.png", (-2.2, -5.8, 1.1), (-0.4, 0.0, 1.8), -8.0),
        ("01-hero-02.png", (2.4, -4.6, 2.6), (0.0, 0.4, 1.7), 11.0),
        ("02-foe-01.png", (-1.1, -6.4, 2.3), (1.1, 1.8, 2.1), -6.0),
        ("02-foe-02.png", (0.2, -8.2, 1.5), (0.2, 0.8, 1.8), 7.0),
    ]
    for fname, loc, tgt, roll in shots:
        cam.location = Vector(loc)
        aim_camera(cam, tgt, roll)
        sc.render.filepath = os.path.join(args.out_dir, fname)
        bpy.ops.render.render(write_still=True)
        print("BLENDER PLATE ->", sc.render.filepath)


if __name__ == "__main__":
    main()
