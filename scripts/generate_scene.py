#!/usr/bin/env python3
"""Generate the 9:16 vertical Blender scene for Cosmic Scale HQ.

Theme: "Cosmic Scale Comparison: Continuous Zoom-Out"
Edition: Tadabbur alam reflection for Islamic channel "alvdeen"
Specs: 1080x1920, 24 FPS, 45s = 1080 frames, Blender EEVEE Next, AgX High Contrast.

Run inside Blender:
    blender --background --python scripts/generate_scene.py -- \
        --output-blend output/cosmic_scale.blend \
        --textures-dir assets/textures
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import bpy
    import bmesh
    from mathutils import Euler, Vector
except ImportError as exc:
    raise SystemExit(
        "This script must be run inside Blender:\n"
        "  blender --background --python scripts/generate_scene.py -- [options]"
    ) from exc


FPS = 24
DURATION_SECONDS = 45
TOTAL_FRAMES = FPS * DURATION_SECONDS  # 1080 frames
RES_X = 1080
RES_Y = 1920

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_TEXTURES_DIR = ROOT_DIR / "assets" / "textures"
DEFAULT_OUTPUT_BLEND = ROOT_DIR / "output" / "cosmic_scale.blend"


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def clear_scene() -> None:
    """Reset the Blender scene to a clean empty state."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def sec_to_frame(seconds: float) -> int:
    """Convert timestamp in seconds to 1-indexed Blender frame number."""
    return max(1, min(TOTAL_FRAMES, int(round(seconds * FPS)) + 1))


def set_socket(node: bpy.types.Node, names: Tuple[str, ...], value: object) -> None:
    """Safely assign a shader node input across Blender 3.x / 4.x / 5.x names."""
    for name in names:
        sock = node.inputs.get(name)
        if sock is not None:
            sock.default_value = value
            return


def get_socket(node: bpy.types.Node, names: Tuple[str, ...]) -> Optional[bpy.types.NodeSocket]:
    """Return the first matching input socket on a node."""
    for name in names:
        sock = node.inputs.get(name)
        if sock is not None:
            return sock
    return None


def make_collection(name: str, parent: Optional[bpy.types.Collection] = None) -> bpy.types.Collection:
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_to_collection(obj: bpy.types.Object, col: bpy.types.Collection) -> None:
    for existing in list(obj.users_collection):
        existing.objects.unlink(obj)
    col.objects.link(obj)


def make_empty(name: str, col: bpy.types.Collection, parent: Optional[bpy.types.Object] = None) -> bpy.types.Object:
    empty = bpy.data.objects.new(name, None)
    empty.empty_display_size = 0.5
    col.objects.link(empty)
    if parent is not None:
        empty.parent = parent
    return empty


def load_texture_image(textures_dir: Path, filename: str, non_color: bool = False) -> Optional[bpy.types.Image]:
    """Load an image texture if present and readable; return None for procedural fallback."""
    path = textures_dir / filename
    if not path.is_file() or path.stat().st_size < 4096:
        return None
    try:
        img = bpy.data.images.load(str(path), check_existing=True)
        img.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
        return img
    except Exception as exc:
        print(f"[generate_scene] [WARN] Failed to load texture {path}: {exc}")
        return None


def set_bezier_auto(action: Optional[bpy.types.Action]) -> None:
    """Smooth out all keyframes on an action with auto-clamped Bezier handles."""
    if action is None:
        return
    fcurves = getattr(action, "fcurves", None)
    if fcurves is None:
        # Blender 5+ layered actions compatibility
        return
    for fc in fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "BEZIER"
            kp.handle_left_type = "AUTO_CLAMPED"
            kp.handle_right_type = "AUTO_CLAMPED"


def keyframe_scale(obj: bpy.types.Object, keyframes: List[Tuple[float, float]]) -> None:
    """Insert uniform scale keyframes from a list of (seconds, scale_value)."""
    for sec, val in keyframes:
        frame = sec_to_frame(sec)
        s = max(1e-6, val)
        obj.scale = (s, s, s)
        obj.keyframe_insert(data_path="scale", frame=frame)
    if obj.animation_data and obj.animation_data.action:
        set_bezier_auto(obj.animation_data.action)


def keyframe_visibility(obj: bpy.types.Object, start_sec: float, end_sec: float) -> None:
    """Keep an object subtree hidden outside its active time window to avoid clutter/clipping."""
    f_start = sec_to_frame(start_sec)
    f_end = sec_to_frame(end_sec)

    # Always key all descendants too
    targets = [obj] + list(obj.children_recursive)
    for target in targets:
        if f_start > 1:
            target.hide_render = True
            target.hide_viewport = True
            target.keyframe_insert(data_path="hide_render", frame=1)
            target.keyframe_insert(data_path="hide_viewport", frame=1)
            target.keyframe_insert(data_path="hide_render", frame=max(1, f_start - 1))
            target.keyframe_insert(data_path="hide_viewport", frame=max(1, f_start - 1))

        target.hide_render = False
        target.hide_viewport = False
        target.keyframe_insert(data_path="hide_render", frame=f_start)
        target.keyframe_insert(data_path="hide_viewport", frame=f_start)
        target.keyframe_insert(data_path="hide_render", frame=f_end)
        target.keyframe_insert(data_path="hide_viewport", frame=f_end)

        if f_end < TOTAL_FRAMES:
            target.hide_render = True
            target.hide_viewport = True
            target.keyframe_insert(data_path="hide_render", frame=min(TOTAL_FRAMES, f_end + 1))
            target.keyframe_insert(data_path="hide_viewport", frame=min(TOTAL_FRAMES, f_end + 1))


def set_material_blend(mat: bpy.types.Material, mode: str = "BLEND") -> None:
    """Configure transparency mode across Blender 4.1 / 4.2 EEVEE Next / 5.x."""
    if hasattr(mat, "blend_method"):
        try:
            mat.blend_method = mode
        except Exception:
            pass
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED" if mode == "BLEND" else "DITHERED"
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Render & color management setup
# ---------------------------------------------------------------------------

def configure_render_settings(scene: bpy.types.Scene, samples: int = 48) -> None:
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = TOTAL_FRAMES
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"

    # Prefer EEVEE Next (Blender 4.2+); fallback cleanly if engine identifier differs
    available_engines = {
        e.identifier
        for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items
    }
    if "BLENDER_EEVEE_NEXT" in available_engines:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in available_engines:
        scene.render.engine = "BLENDER_EEVEE"
    else:
        scene.render.engine = "CYCLES"

    if hasattr(scene, "eevee"):
        eevee = scene.eevee
        for attr, val in (
            ("taa_render_samples", samples),
            ("taa_samples", max(8, samples // 3)),
            ("use_raytracing", True),
            ("use_bloom", False),  # Avoid white blowout; controlled emission + AgX
            ("volumetric_tile_size", "4"),
            ("volumetric_samples", 48),
            ("use_gtao", True),
        ):
            if hasattr(eevee, attr):
                try:
                    setattr(eevee, attr, val)
                except Exception:
                    pass

    # Color management: AgX (High Contrast) with controlled exposure
    view_settings = scene.view_settings
    try:
        view_settings.view_transform = "AgX"
    except Exception:
        try:
            view_settings.view_transform = "Filmic"
        except Exception:
            pass

    for look_name in ("AgX - High Contrast", "High Contrast", "None"):
        try:
            view_settings.look = look_name
            break
        except Exception:
            continue

    view_settings.exposure = -0.35
    view_settings.gamma = 1.0


def configure_world(scene: bpy.types.Scene) -> None:
    """Create a deep space starfield world background with subtle blue-black depth."""
    world = bpy.data.worlds.new("CosmicWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.85

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    voronoi = nt.nodes.new("ShaderNodeTexVoronoi")
    voronoi.inputs["Scale"].default_value = 260.0

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.95, 0.96, 1.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.032
    ramp.color_ramp.elements[1].color = (0.002, 0.003, 0.008, 1.0)

    # Subtle variation in deep-space hue
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.0
    noise.inputs["Detail"].default_value = 3.0

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["Factor"].default_value = 0.15
    mix.inputs["B"].default_value = (0.008, 0.014, 0.035, 1.0)

    nt.links.new(tex_coord.outputs["Generated"], voronoi.inputs["Vector"])
    nt.links.new(tex_coord.outputs["Generated"], noise.inputs["Vector"])
    nt.links.new(voronoi.outputs["Distance"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["A"])
    nt.links.new(mix.outputs["Result"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


# ---------------------------------------------------------------------------
# Layer 1: Glass marble on dark wood balcony table (0-4s, 0,02 m)
# ---------------------------------------------------------------------------

def build_layer_marble(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_01_marble", col, parent)

    # Glass marble (Principled BSDF Transmission 1.0, IOR 1.5, Roughness 0.02)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=1.0, location=(0.0, 0.0, 1.0))
    marble = bpy.context.active_object
    marble.name = "HeroGlassMarble"
    bpy.ops.object.shade_smooth()
    link_to_collection(marble, col)
    marble.parent = layer

    mat_glass = bpy.data.materials.new("Mat_GlassMarble")
    mat_glass.use_nodes = True
    nt = mat_glass.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_socket(bsdf, ("Base Color",), (0.86, 0.93, 1.0, 1.0))
    set_socket(bsdf, ("Transmission Weight", "Transmission"), 1.0)
    set_socket(bsdf, ("IOR",), 1.5)
    set_socket(bsdf, ("Roughness",), 0.02)
    set_socket(bsdf, ("Coat Weight", "Clearcoat"), 0.5)
    set_socket(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.01)
    set_material_blend(mat_glass, "BLEND")
    marble.data.materials.append(mat_glass)

    # Subtle glowing swirl core inside the marble (connects visually to the cosmos!)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.48, location=(0.0, 0.0, 1.0))
    core = bpy.context.active_object
    core.name = "MarbleCosmicCore"
    bpy.ops.object.shade_smooth()
    link_to_collection(core, col)
    core.parent = layer

    mat_core = bpy.data.materials.new("Mat_MarbleCore")
    mat_core.use_nodes = True
    cnt = mat_core.node_tree
    cnt.nodes.clear()
    c_out = cnt.nodes.new("ShaderNodeOutputMaterial")
    c_em = cnt.nodes.new("ShaderNodeEmission")
    c_em.inputs["Strength"].default_value = 2.2
    c_noise = cnt.nodes.new("ShaderNodeTexNoise")
    c_noise.inputs["Scale"].default_value = 6.5
    c_noise.inputs["Detail"].default_value = 6.0
    c_noise.inputs["Distortion"].default_value = 1.8
    c_ramp = cnt.nodes.new("ShaderNodeValToRGB")
    c_ramp.color_ramp.elements[0].position = 0.25
    c_ramp.color_ramp.elements[0].color = (0.04, 0.14, 0.45, 1.0)
    c_ramp.color_ramp.elements[1].position = 0.72
    c_ramp.color_ramp.elements[1].color = (0.85, 0.68, 0.36, 1.0)
    cnt.links.new(c_noise.outputs["Fac"], c_ramp.inputs["Fac"])
    cnt.links.new(c_ramp.outputs["Color"], c_em.inputs["Color"])
    cnt.links.new(c_em.outputs["Emission"], c_out.inputs["Surface"])
    core.data.materials.append(mat_core)

    # Dark weathered wood balcony table
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.25))
    table = bpy.context.active_object
    table.name = "BalconyWoodTable"
    table.scale = (14.0, 9.0, 0.5)
    link_to_collection(table, col)
    table.parent = layer

    mat_wood = bpy.data.materials.new("Mat_DarkWood")
    mat_wood.use_nodes = True
    wnt = mat_wood.node_tree
    w_bsdf = wnt.nodes.get("Principled BSDF")
    w_tc = wnt.nodes.new("ShaderNodeTexCoord")
    w_map = wnt.nodes.new("ShaderNodeMapping")
    w_map.inputs["Scale"].default_value = (1.5, 14.0, 1.0)
    w_noise = wnt.nodes.new("ShaderNodeTexNoise")
    w_noise.inputs["Scale"].default_value = 9.0
    w_noise.inputs["Detail"].default_value = 8.0
    w_noise.inputs["Roughness"].default_value = 0.6
    w_ramp = wnt.nodes.new("ShaderNodeValToRGB")
    w_ramp.color_ramp.elements[0].position = 0.25
    w_ramp.color_ramp.elements[0].color = (0.032, 0.019, 0.012, 1.0)
    w_ramp.color_ramp.elements[1].position = 0.8
    w_ramp.color_ramp.elements[1].color = (0.095, 0.058, 0.036, 1.0)
    wnt.links.new(w_tc.outputs["Object"], w_map.inputs["Vector"])
    wnt.links.new(w_map.outputs["Vector"], w_noise.inputs["Vector"])
    wnt.links.new(w_noise.outputs["Fac"], w_ramp.inputs["Fac"])
    wnt.links.new(w_ramp.outputs["Color"], w_bsdf.inputs["Base Color"])
    set_socket(w_bsdf, ("Roughness",), 0.36)
    table.data.materials.append(mat_wood)

    # Warm balcony rim key light for glossy glass speculars
    key_data = bpy.data.lights.new("MarbleKeyLight", type="AREA")
    key_data.energy = 140.0
    key_data.color = (1.0, 0.88, 0.72)
    key_data.size = 3.2
    key_obj = bpy.data.objects.new("MarbleKeyLight", key_data)
    key_obj.location = (3.6, -2.8, 3.8)
    key_obj.rotation_euler = (math.radians(52), 0.0, math.radians(40))
    link_to_collection(key_obj, col)
    key_obj.parent = layer

    # Cool moonlit rim light for edge contrast
    rim_data = bpy.data.lights.new("MarbleRimLight", type="AREA")
    rim_data.energy = 90.0
    rim_data.color = (0.55, 0.76, 1.0)
    rim_data.size = 4.0
    rim_obj = bpy.data.objects.new("MarbleRimLight", rim_data)
    rim_obj.location = (-3.4, 3.2, 2.8)
    rim_obj.rotation_euler = (math.radians(-48), 0.0, math.radians(-135))
    link_to_collection(rim_obj, col)
    rim_obj.parent = layer

    # Subtle distant balcony bokeh points
    rng = random.Random(42)
    mat_bokeh = bpy.data.materials.new("Mat_WarmBokeh")
    mat_bokeh.use_nodes = True
    b_bsdf = mat_bokeh.node_tree.nodes.get("Principled BSDF")
    set_socket(b_bsdf, ("Base Color",), (1.0, 0.78, 0.45, 1.0))
    set_socket(b_bsdf, ("Emission Color", "Emission"), (1.0, 0.75, 0.4, 1.0))
    set_socket(b_bsdf, ("Emission Strength",), 5.0)
    for i in range(18):
        x = rng.uniform(-9.0, 9.0)
        y = rng.uniform(5.5, 13.0)
        z = rng.uniform(-0.8, 3.8)
        r = rng.uniform(0.08, 0.22)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=r, location=(x, y, z))
        orb = bpy.context.active_object
        orb.name = f"BokehOrb_{i:02d}"
        orb.data.materials.append(mat_bokeh)
        link_to_collection(orb, col)
        orb.parent = layer

    # Exponential zoom-out timing
    keyframe_scale(layer, [
        (0.0, 1.0),
        (3.8, 0.92),
        (5.2, 0.22),
        (7.5, 0.015),
        (9.5, 0.001),
    ])
    keyframe_visibility(layer, 0.0, 9.8)
    return layer


# ---------------------------------------------------------------------------
# Layer 2: Glass skyscraper rooftop & night city blocks (4-9s, 120 m)
# ---------------------------------------------------------------------------

def build_layer_city(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_02_city", col, parent)

    # Hero skyscraper beneath the balcony
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -7.5))
    hero_tower = bpy.context.active_object
    hero_tower.name = "HeroSkyscraper"
    hero_tower.scale = (3.4, 3.4, 15.0)
    link_to_collection(hero_tower, col)
    hero_tower.parent = layer

    # Shared procedural warm-window building shader
    mat_tower = bpy.data.materials.new("Mat_CityBuilding")
    mat_tower.use_nodes = True
    nt = mat_tower.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_socket(bsdf, ("Base Color",), (0.018, 0.024, 0.038, 1.0))
    set_socket(bsdf, ("Metallic",), 0.72)
    set_socket(bsdf, ("Roughness",), 0.22)

    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Scale"].default_value = 9.0
    brick.inputs["Mortar Size"].default_value = 0.22
    brick.inputs["Mortar Smooth"].default_value = 0.05
    brick.inputs["Brick Width"].default_value = 0.35
    brick.inputs["Row Height"].default_value = 0.22
    brick.inputs["Color1"].default_value = (1.0, 0.72, 0.35, 1.0)
    brick.inputs["Color2"].default_value = (0.95, 0.85, 0.65, 1.0)
    brick.inputs["Mortar"].default_value = (0.01, 0.015, 0.025, 1.0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 18.0
    mask_ramp = nt.nodes.new("ShaderNodeValToRGB")
    mask_ramp.color_ramp.elements[0].position = 0.48
    mask_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    mask_ramp.color_ramp.elements[1].position = 0.56
    mask_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    mix_em = nt.nodes.new("ShaderNodeMix")
    mix_em.data_type = "RGBA"
    mix_em.blend_type = "MULTIPLY"
    mix_em.inputs["Factor"].default_value = 1.0

    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mask_ramp.inputs["Fac"])
    nt.links.new(brick.outputs["Color"], mix_em.inputs["A"])
    nt.links.new(mask_ramp.outputs["Color"], mix_em.inputs["B"])

    em_sock = get_socket(bsdf, ("Emission Color", "Emission"))
    if em_sock is not None:
        nt.links.new(mix_em.outputs["Result"], em_sock)
    set_socket(bsdf, ("Emission Strength",), 2.4)
    hero_tower.data.materials.append(mat_tower)

    # Rooftop glass parapet rim
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.25))
    parapet = bpy.context.active_object
    parapet.name = "RooftopParapet"
    parapet.scale = (3.55, 3.55, 0.5)
    link_to_collection(parapet, col)
    parapet.parent = layer
    parapet.data.materials.append(mat_tower)

    # Procedural city block grid combined into a single mesh for speed
    bm = bmesh.new()
    rng = random.Random(120)
    for gx in range(-6, 7):
        for gy in range(-6, 7):
            if abs(gx) <= 1 and abs(gy) <= 1:
                continue  # Leave space around hero tower
            if rng.random() < 0.22:
                continue
            bx = gx * 4.4 + rng.uniform(-0.5, 0.5)
            by = gy * 4.4 + rng.uniform(-0.5, 0.5)
            bw = rng.uniform(1.6, 3.0)
            bd = rng.uniform(1.6, 3.0)
            bh = rng.uniform(3.0, 12.5)
            mat_loc = (
                (1.0, 0.0, 0.0, bx),
                (0.0, 1.0, 0.0, by),
                (0.0, 0.0, 1.0, -15.0 + bh * 0.5),
                (0.0, 0.0, 0.0, 1.0),
            )
            bmesh.ops.create_cube(bm, size=1.0, matrix=mat_loc)
            # Scale vertices of the last 8 verts (the newly created cube)
            for v in bm.verts[-8:]:
                v.co.x = bx + (v.co.x - bx) * bw
                v.co.y = by + (v.co.y - by) * bd
                v.co.z = -15.0 + (v.co.z - (-15.0)) * bh

    city_mesh = bpy.data.meshes.new("CityBlocksMesh")
    bm.to_mesh(city_mesh)
    bm.free()
    city_obj = bpy.data.objects.new("CityBlocks", city_mesh)
    city_obj.data.materials.append(mat_tower)
    link_to_collection(city_obj, col)
    city_obj.parent = layer

    # City ground plane with subtle street light lines
    bpy.ops.mesh.primitive_plane_add(size=70.0, location=(0.0, 0.0, -15.0))
    ground = bpy.context.active_object
    ground.name = "CityGroundGrid"
    link_to_collection(ground, col)
    ground.parent = layer

    mat_ground = bpy.data.materials.new("Mat_CityGround")
    mat_ground.use_nodes = True
    gnt = mat_ground.node_tree
    g_bsdf = gnt.nodes.get("Principled BSDF")
    set_socket(g_bsdf, ("Base Color",), (0.008, 0.01, 0.018, 1.0))
    set_socket(g_bsdf, ("Roughness",), 0.7)
    g_brick = gnt.nodes.new("ShaderNodeTexBrick")
    g_brick.offset = 0.0
    g_brick.inputs["Scale"].default_value = 12.0
    g_brick.inputs["Mortar Size"].default_value = 0.08
    g_brick.inputs["Color1"].default_value = (0.01, 0.012, 0.02, 1.0)
    g_brick.inputs["Color2"].default_value = (0.01, 0.012, 0.02, 1.0)
    g_brick.inputs["Mortar"].default_value = (1.0, 0.68, 0.28, 1.0)
    g_em = get_socket(g_bsdf, ("Emission Color", "Emission"))
    if g_em is not None:
        gnt.links.new(g_brick.outputs["Color"], g_em)
    set_socket(g_bsdf, ("Emission Strength",), 1.6)
    ground.data.materials.append(mat_ground)

    keyframe_scale(layer, [
        (3.5, 4.2),
        (4.8, 1.15),
        (8.6, 0.36),
        (11.5, 0.045),
        (14.0, 0.003),
    ])
    keyframe_visibility(layer, 3.4, 14.2)
    return layer


# ---------------------------------------------------------------------------
# Layer 3: Coastline, thin clouds & atmospheric curvature (9-15s, 100 km)
# ---------------------------------------------------------------------------

def build_layer_atmosphere(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_03_atmosphere", col, parent)

    # Curved planetary horizon cap so atmospheric limb appears by t=11s
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=18.0, location=(0.0, 0.0, -18.2))
    horizon = bpy.context.active_object
    horizon.name = "CurvedCoastHorizon"
    bpy.ops.object.shade_smooth()
    link_to_collection(horizon, col)
    horizon.parent = layer

    mat_coast = bpy.data.materials.new("Mat_CoastlineNight")
    mat_coast.use_nodes = True
    nt = mat_coast.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.2
    noise.inputs["Detail"].default_value = 8.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.44
    ramp.color_ramp.elements[0].color = (0.006, 0.018, 0.042, 1.0)  # Deep ocean
    ramp.color_ramp.elements[1].position = 0.56
    ramp.color_ramp.elements[1].color = (0.028, 0.032, 0.028, 1.0)  # Night coast
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    set_socket(bsdf, ("Roughness",), 0.45)

    # Subtle coastal city lights
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 34.0
    em_ramp = nt.nodes.new("ShaderNodeValToRGB")
    em_ramp.color_ramp.elements[0].position = 0.0
    em_ramp.color_ramp.elements[0].color = (1.0, 0.72, 0.34, 1.0)
    em_ramp.color_ramp.elements[1].position = 0.14
    em_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    nt.links.new(vor.outputs["Distance"], em_ramp.inputs["Fac"])
    em_sock = get_socket(bsdf, ("Emission Color", "Emission"))
    if em_sock is not None:
        nt.links.new(em_ramp.outputs["Color"], em_sock)
    set_socket(bsdf, ("Emission Strength",), 1.4)
    horizon.data.materials.append(mat_coast)

    # Thin translucent cloud shell (kept deliberately wispy so blue rim shines through at t=11s)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=18.28, location=(0.0, 0.0, -18.2))
    clouds = bpy.context.active_object
    clouds.name = "ThinCloudLayer"
    bpy.ops.object.shade_smooth()
    link_to_collection(clouds, col)
    clouds.parent = layer

    mat_cloud = bpy.data.materials.new("Mat_ThinClouds")
    mat_cloud.use_nodes = True
    set_material_blend(mat_cloud, "BLEND")
    cnt = mat_cloud.node_tree
    c_bsdf = cnt.nodes.get("Principled BSDF")
    set_socket(c_bsdf, ("Base Color",), (0.85, 0.90, 0.98, 1.0))
    set_socket(c_bsdf, ("Roughness",), 0.9)
    c_noise = cnt.nodes.new("ShaderNodeTexNoise")
    c_noise.inputs["Scale"].default_value = 9.0
    c_noise.inputs["Detail"].default_value = 7.0
    c_noise.inputs["Roughness"].default_value = 0.62
    c_ramp = cnt.nodes.new("ShaderNodeValToRGB")
    c_ramp.color_ramp.elements[0].position = 0.56
    c_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    c_ramp.color_ramp.elements[1].position = 0.80
    c_ramp.color_ramp.elements[1].color = (0.34, 0.34, 0.34, 1.0)  # Max 34% opacity!
    cnt.links.new(c_noise.outputs["Fac"], c_ramp.inputs["Fac"])
    alpha_sock = get_socket(c_bsdf, ("Alpha",))
    if alpha_sock is not None:
        cnt.links.new(c_ramp.outputs["Color"], alpha_sock)
    clouds.data.materials.append(mat_cloud)

    # Blue atmospheric limb curvature (Fresnel glow shell)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=18.95, location=(0.0, 0.0, -18.2))
    atmo = bpy.context.active_object
    atmo.name = "AtmosphereRimHorizon"
    bpy.ops.object.shade_smooth()
    link_to_collection(atmo, col)
    atmo.parent = layer
    atmo.data.materials.append(_make_atmosphere_material("Mat_AtmosphereLimb", strength=3.4))

    keyframe_scale(layer, [
        (8.6, 3.8),
        (10.8, 1.25),
        (13.5, 0.55),
        (16.0, 0.14),
    ])
    keyframe_visibility(layer, 8.5, 16.5)
    return layer


def _make_atmosphere_material(name: str, strength: float = 3.2) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    set_material_blend(mat, "BLEND")
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.16, 0.52, 1.0, 1.0)
    em.inputs["Strength"].default_value = strength

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.28
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.88
    ramp.color_ramp.elements[1].color = (0.85, 0.85, 0.85, 1.0)

    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Layer 4: Full Earth + night lights + terminator + Moon (15-22s, 12.742 km)
# ---------------------------------------------------------------------------

def build_layer_earth(
    parent: bpy.types.Object,
    col: bpy.types.Collection,
    textures_dir: Path,
) -> bpy.types.Object:
    layer = make_empty("layer_04_earth", col, parent)

    img_albedo = load_texture_image(textures_dir, "earth_albedo_2k.jpg", non_color=False)
    img_clouds = load_texture_image(textures_dir, "earth_clouds_2k.jpg", non_color=False)
    img_night = load_texture_image(textures_dir, "earth_night_2k.jpg", non_color=False)
    img_normal = load_texture_image(textures_dir, "earth_normal_2k.tif", non_color=True)
    img_moon = load_texture_image(textures_dir, "moon_albedo_2k.jpg", non_color=False)

    # Earth sphere
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=3.0, location=(0.0, 0.0, 0.0))
    earth = bpy.context.active_object
    earth.name = "PlanetEarth"
    bpy.ops.object.shade_smooth()
    link_to_collection(earth, col)
    earth.parent = layer

    mat_earth = bpy.data.materials.new("Mat_Earth")
    mat_earth.use_nodes = True
    nt = mat_earth.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_socket(bsdf, ("Roughness",), 0.52)

    if img_albedo is not None:
        tex_albedo = nt.nodes.new("ShaderNodeTexImage")
        tex_albedo.image = img_albedo
        nt.links.new(tex_albedo.outputs["Color"], bsdf.inputs["Base Color"])
        print("[generate_scene] Earth albedo texture loaded.")
    else:
        print("[generate_scene] Earth albedo missing -> using procedural fallback.")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 3.8
        noise.inputs["Detail"].default_value = 10.0
        noise.inputs["Roughness"].default_value = 0.6
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.45
        ramp.color_ramp.elements[0].color = (0.015, 0.075, 0.24, 1.0)
        ramp.color_ramp.elements[1].position = 0.56
        ramp.color_ramp.elements[1].color = (0.08, 0.20, 0.09, 1.0)
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    if img_normal is not None:
        tex_norm = nt.nodes.new("ShaderNodeTexImage")
        tex_norm.image = img_normal
        norm_map = nt.nodes.new("ShaderNodeNormalMap")
        norm_map.inputs["Strength"].default_value = 0.45
        nt.links.new(tex_norm.outputs["Color"], norm_map.inputs["Color"])
        nt.links.new(norm_map.outputs["Normal"], bsdf.inputs["Normal"])

    # Night city lights masked to the shadow side of the twilight terminator
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    dot_sun = nt.nodes.new("ShaderNodeVectorMath")
    dot_sun.operation = "DOT_PRODUCT"
    sun_dir = Vector((0.82, -0.45, 0.35)).normalized()
    dot_sun.inputs[1].default_value = (sun_dir.x, sun_dir.y, sun_dir.z)

    night_mask = nt.nodes.new("ShaderNodeValToRGB")
    night_mask.color_ramp.elements[0].position = 0.32
    night_mask.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    night_mask.color_ramp.elements[1].position = 0.55
    night_mask.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)

    map_range = nt.nodes.new("ShaderNodeMapRange")
    map_range.inputs["From Min"].default_value = -1.0
    map_range.inputs["From Max"].default_value = 1.0
    nt.links.new(geom.outputs["Normal"], dot_sun.inputs[0])
    nt.links.new(dot_sun.outputs["Value"], map_range.inputs["Value"])
    nt.links.new(map_range.outputs["Result"], night_mask.inputs["Fac"])

    mix_lights = nt.nodes.new("ShaderNodeMix")
    mix_lights.data_type = "RGBA"
    mix_lights.blend_type = "MULTIPLY"
    mix_lights.inputs["Factor"].default_value = 1.0

    if img_night is not None:
        tex_night = nt.nodes.new("ShaderNodeTexImage")
        tex_night.image = img_night
        nt.links.new(tex_night.outputs["Color"], mix_lights.inputs["A"])
        print("[generate_scene] Earth night city lights texture loaded.")
    else:
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.inputs["Scale"].default_value = 28.0
        n_ramp = nt.nodes.new("ShaderNodeValToRGB")
        n_ramp.color_ramp.elements[0].position = 0.0
        n_ramp.color_ramp.elements[0].color = (1.0, 0.72, 0.36, 1.0)
        n_ramp.color_ramp.elements[1].position = 0.12
        n_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        nt.links.new(vor.outputs["Distance"], n_ramp.inputs["Fac"])
        nt.links.new(n_ramp.outputs["Color"], mix_lights.inputs["A"])

    nt.links.new(night_mask.outputs["Color"], mix_lights.inputs["B"])
    em_sock = get_socket(bsdf, ("Emission Color", "Emission"))
    if em_sock is not None:
        nt.links.new(mix_lights.outputs["Result"], em_sock)
    set_socket(bsdf, ("Emission Strength",), 1.9)
    earth.data.materials.append(mat_earth)

    # Gentle Earth rotation
    earth.rotation_euler = (math.radians(12.0), math.radians(-14.0), 0.0)
    earth.keyframe_insert(data_path="rotation_euler", frame=sec_to_frame(14.5))
    earth.rotation_euler = (math.radians(12.0), math.radians(-14.0), math.radians(28.0))
    earth.keyframe_insert(data_path="rotation_euler", frame=sec_to_frame(23.0))

    # Earth clouds shell (thin & translucent)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=72, ring_count=36, radius=3.06, location=(0.0, 0.0, 0.0))
    e_clouds = bpy.context.active_object
    e_clouds.name = "EarthClouds"
    bpy.ops.object.shade_smooth()
    link_to_collection(e_clouds, col)
    e_clouds.parent = layer

    mat_ecloud = bpy.data.materials.new("Mat_EarthClouds")
    mat_ecloud.use_nodes = True
    set_material_blend(mat_ecloud, "BLEND")
    ecnt = mat_ecloud.node_tree
    ec_bsdf = ecnt.nodes.get("Principled BSDF")
    set_socket(ec_bsdf, ("Base Color",), (0.92, 0.95, 1.0, 1.0))
    ec_alpha = get_socket(ec_bsdf, ("Alpha",))
    if img_clouds is not None:
        tex_cloud = ecnt.nodes.new("ShaderNodeTexImage")
        tex_cloud.image = img_clouds
        ec_mult = ecnt.nodes.new("ShaderNodeMath")
        ec_mult.operation = "MULTIPLY"
        ec_mult.inputs[1].default_value = 0.52
        ecnt.links.new(tex_cloud.outputs["Color"], ec_mult.inputs[0])
        if ec_alpha is not None:
            ecnt.links.new(ec_mult.outputs["Value"], ec_alpha)
        print("[generate_scene] Earth cloud texture loaded.")
    else:
        cn = ecnt.nodes.new("ShaderNodeTexNoise")
        cn.inputs["Scale"].default_value = 6.0
        cn.inputs["Detail"].default_value = 7.0
        cr = ecnt.nodes.new("ShaderNodeValToRGB")
        cr.color_ramp.elements[0].position = 0.55
        cr.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        cr.color_ramp.elements[1].position = 0.80
        cr.color_ramp.elements[1].color = (0.42, 0.42, 0.42, 1.0)
        ecnt.links.new(cn.outputs["Fac"], cr.inputs["Fac"])
        if ec_alpha is not None:
            ecnt.links.new(cr.outputs["Color"], ec_alpha)
    e_clouds.data.materials.append(mat_ecloud)

    # Blue Fresnel atmosphere shell
    bpy.ops.mesh.primitive_uv_sphere_add(segments=72, ring_count=36, radius=3.18, location=(0.0, 0.0, 0.0))
    e_atmo = bpy.context.active_object
    e_atmo.name = "EarthAtmosphere"
    bpy.ops.object.shade_smooth()
    link_to_collection(e_atmo, col)
    e_atmo.parent = layer
    e_atmo.data.materials.append(_make_atmosphere_material("Mat_EarthAtmosphere", strength=2.8))

    # Moon
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.82, location=(4.8, 3.2, 1.9))
    moon = bpy.context.active_object
    moon.name = "EarthMoon"
    bpy.ops.object.shade_smooth()
    link_to_collection(moon, col)
    moon.parent = layer

    mat_moon = bpy.data.materials.new("Mat_Moon")
    mat_moon.use_nodes = True
    mnt = mat_moon.node_tree
    m_bsdf = mnt.nodes.get("Principled BSDF")
    set_socket(m_bsdf, ("Roughness",), 0.92)
    if img_moon is not None:
        tex_moon = mnt.nodes.new("ShaderNodeTexImage")
        tex_moon.image = img_moon
        mnt.links.new(tex_moon.outputs["Color"], m_bsdf.inputs["Base Color"])
    else:
        mn = mnt.nodes.new("ShaderNodeTexNoise")
        mn.inputs["Scale"].default_value = 9.0
        mn.inputs["Detail"].default_value = 8.0
        mr = mnt.nodes.new("ShaderNodeValToRGB")
        mr.color_ramp.elements[0].position = 0.25
        mr.color_ramp.elements[0].color = (0.28, 0.28, 0.30, 1.0)
        mr.color_ramp.elements[1].position = 0.78
        mr.color_ramp.elements[1].color = (0.64, 0.64, 0.67, 1.0)
        mnt.links.new(mn.outputs["Fac"], mr.inputs["Fac"])
        mnt.links.new(mr.outputs["Color"], m_bsdf.inputs["Base Color"])
    moon.data.materials.append(mat_moon)

    # Strong directional Sun light creating crisp twilight terminator
    sun_data = bpy.data.lights.new("EarthTerminatorSun", type="SUN")
    sun_data.energy = 3.8
    sun_data.color = (1.0, 0.95, 0.88)
    sun_obj = bpy.data.objects.new("EarthTerminatorSun", sun_data)
    sun_obj.rotation_euler = (math.radians(68), math.radians(15), math.radians(-58))
    link_to_collection(sun_obj, col)
    sun_obj.parent = layer

    keyframe_scale(layer, [
        (13.8, 3.2),
        (16.0, 1.05),
        (20.5, 0.68),
        (23.8, 0.04),
    ])
    keyframe_visibility(layer, 13.6, 24.0)
    return layer


# ---------------------------------------------------------------------------
# Layer 5: The Sun & inner planet orbit rings (22-29s, 1,39 Jt km)
# ---------------------------------------------------------------------------

def build_layer_sun(
    parent: bpy.types.Object,
    col: bpy.types.Collection,
    textures_dir: Path,
) -> bpy.types.Object:
    layer = make_empty("layer_05_sun", col, parent)
    img_sun = load_texture_image(textures_dir, "sun_albedo_2k.jpg", non_color=False)

    # Sun sphere with controlled plasma emission (no blowout white sphere)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=84, ring_count=42, radius=2.6, location=(0.0, 0.0, 0.0))
    sun = bpy.context.active_object
    sun.name = "HeroSun"
    bpy.ops.object.shade_smooth()
    link_to_collection(sun, col)
    sun.parent = layer

    mat_sun = bpy.data.materials.new("Mat_SunPlasma")
    mat_sun.use_nodes = True
    nt = mat_sun.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 3.2  # Controlled under AgX High Contrast

    if img_sun is not None:
        tex_sun = nt.nodes.new("ShaderNodeTexImage")
        tex_sun.image = img_sun
        nt.links.new(tex_sun.outputs["Color"], em.inputs["Color"])
    else:
        n1 = nt.nodes.new("ShaderNodeTexNoise")
        n1.inputs["Scale"].default_value = 7.5
        n1.inputs["Detail"].default_value = 10.0
        n1.inputs["Distortion"].default_value = 1.6
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.25
        ramp.color_ramp.elements[0].color = (0.48, 0.11, 0.01, 1.0)
        e_mid = ramp.color_ramp.elements.new(0.55)
        e_mid.color = (0.95, 0.42, 0.04, 1.0)
        ramp.color_ramp.elements[-1].position = 0.85
        ramp.color_ramp.elements[-1].color = (1.0, 0.82, 0.34, 1.0)
        nt.links.new(n1.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], em.inputs["Color"])

    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    sun.data.materials.append(mat_sun)

    # Inner planet orbit rings (Mercury, Venus, Earth, Mars)
    orbit_specs = [
        ("Orbit_Mercury", 3.6, 0.016, 0.09, (0.65, 0.62, 0.58, 1.0), 0.7),
        ("Orbit_Venus", 4.7, 0.018, 0.13, (0.90, 0.76, 0.52, 1.0), 2.1),
        ("Orbit_Earth", 6.0, 0.022, 0.14, (0.28, 0.60, 1.0, 1.0), 3.6),
        ("Orbit_Mars", 7.3, 0.018, 0.11, (0.88, 0.38, 0.24, 1.0), 5.0),
    ]
    mat_ring = bpy.data.materials.new("Mat_OrbitRing")
    mat_ring.use_nodes = True
    r_nt = mat_ring.node_tree
    r_nt.nodes.clear()
    r_out = r_nt.nodes.new("ShaderNodeOutputMaterial")
    r_em = r_nt.nodes.new("ShaderNodeEmission")
    r_em.inputs["Color"].default_value = (0.48, 0.68, 1.0, 1.0)
    r_em.inputs["Strength"].default_value = 1.6
    r_nt.links.new(r_em.outputs["Emission"], r_out.inputs["Surface"])

    for name, major_r, minor_r, planet_r, color, angle in orbit_specs:
        bpy.ops.mesh.primitive_torus_add(
            major_segments=96,
            minor_segments=12,
            major_radius=major_r,
            minor_radius=minor_r,
            location=(0.0, 0.0, 0.0),
        )
        ring = bpy.context.active_object
        ring.name = name
        ring.rotation_euler = (math.radians(8.0), 0.0, 0.0)
        ring.data.materials.append(mat_ring)
        link_to_collection(ring, col)
        ring.parent = layer

        px = major_r * math.cos(angle)
        py = major_r * math.sin(angle)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=planet_r, location=(px, py, 0.0))
        planet = bpy.context.active_object
        planet.name = name.replace("Orbit_", "Planet_")
        bpy.ops.object.shade_smooth()
        p_mat = bpy.data.materials.new(f"Mat_{planet.name}")
        p_mat.use_nodes = True
        p_bsdf = p_mat.node_tree.nodes.get("Principled BSDF")
        set_socket(p_bsdf, ("Base Color",), color)
        set_socket(p_bsdf, ("Emission Color", "Emission"), color)
        set_socket(p_bsdf, ("Emission Strength",), 0.9)
        planet.data.materials.append(p_mat)
        link_to_collection(planet, col)
        planet.parent = ring

    keyframe_scale(layer, [
        (21.5, 4.4),
        (23.5, 1.15),
        (28.0, 0.58),
        (30.8, 0.06),
    ])
    keyframe_visibility(layer, 21.4, 31.0)
    return layer


# ---------------------------------------------------------------------------
# Layer 6: Solar System shrinking into dim volumetric nebula (29-36s, 12 Miliar km)
# ---------------------------------------------------------------------------

def build_layer_nebula(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_06_nebula", col, parent)

    # Stacked translucent volumetric wisps (lightweight on EEVEE Next T4 GPUs)
    mat_neb = bpy.data.materials.new("Mat_DimNebula")
    mat_neb.use_nodes = True
    set_material_blend(mat_neb, "BLEND")
    nt = mat_neb.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (0.14, 0.24, 0.48, 1.0)
    vol.inputs["Emission Color"].default_value = (0.18, 0.26, 0.52, 1.0)
    vol.inputs["Emission Strength"].default_value = 0.22

    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.6
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Distortion"].default_value = 1.2
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.48
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = (0.18, 0.18, 0.18, 1.0)

    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], vol.inputs["Density"])
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])

    for idx, (radius, scale_vec) in enumerate(
        [
            (7.0, (1.3, 1.1, 0.65)),
            (5.2, (1.0, 1.25, 0.8)),
            (3.4, (1.2, 0.9, 0.7)),
        ]
    ):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=radius, location=(0.0, 0.0, 0.0))
        shell = bpy.context.active_object
        shell.name = f"NebulaCloud_{idx:02d}"
        shell.scale = scale_vec
        shell.data.materials.append(mat_neb)
        link_to_collection(shell, col)
        shell.parent = layer

    # Faint central Solar System point inside the nebula
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.14, location=(0.0, 0.0, 0.0))
    dot = bpy.context.active_object
    dot.name = "DistantSunPinpoint"
    mat_dot = bpy.data.materials.new("Mat_DistantSun")
    mat_dot.use_nodes = True
    d_nt = mat_dot.node_tree
    d_nt.nodes.clear()
    d_out = d_nt.nodes.new("ShaderNodeOutputMaterial")
    d_em = d_nt.nodes.new("ShaderNodeEmission")
    d_em.inputs["Color"].default_value = (1.0, 0.85, 0.58, 1.0)
    d_em.inputs["Strength"].default_value = 4.5
    d_nt.links.new(d_em.outputs["Emission"], d_out.inputs["Surface"])
    dot.data.materials.append(mat_dot)
    link_to_collection(dot, col)
    dot.parent = layer

    keyframe_scale(layer, [
        (28.5, 3.6),
        (30.8, 1.1),
        (35.0, 0.62),
        (37.6, 0.07),
    ])
    keyframe_visibility(layer, 28.4, 37.8)
    return layer


# ---------------------------------------------------------------------------
# Layer 7: 3D Spiral Milky Way -> Cosmic Web (36-45s, 100.000 ly -> ∞)
# ---------------------------------------------------------------------------

def _create_star_cluster_mesh(
    name: str,
    positions: List[Tuple[float, float, float]],
    star_size: float,
) -> bpy.types.Mesh:
    """Create a single lightweight mesh of octahedron/tetrahedron stars for fast GPU rendering."""
    bm = bmesh.new()
    for x, y, z in positions:
        v0 = bm.verts.new((x + star_size, y, z))
        v1 = bm.verts.new((x - star_size, y, z))
        v2 = bm.verts.new((x, y + star_size, z))
        v3 = bm.verts.new((x, y - star_size, z))
        v4 = bm.verts.new((x, y, z + star_size))
        v5 = bm.verts.new((x, y, z - star_size))
        bm.faces.new((v0, v2, v4))
        bm.faces.new((v2, v1, v4))
        bm.faces.new((v1, v3, v4))
        bm.faces.new((v3, v0, v4))
        bm.faces.new((v2, v0, v5))
        bm.faces.new((v1, v2, v5))
        bm.faces.new((v3, v1, v5))
        bm.faces.new((v0, v3, v5))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _make_emission_material(name: str, color: Tuple[float, float, float, float], strength: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def build_layer_galaxy_web(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_07_galaxy_web", col, parent)
    galaxy_root = make_empty("MilkyWayRoot", col, layer)

    rng = random.Random(2026)
    warm_core_pts: List[Tuple[float, float, float]] = []
    cool_arm_pts: List[Tuple[float, float, float]] = []

    # Logarithmic 4-arm spiral Milky Way (1800 fast 3D star points)
    num_arms = 4
    for i in range(1800):
        u = rng.random()
        if u < 0.28:
            # Galactic bulge / warm core
            r = abs(rng.gauss(0.0, 0.95))
            theta = rng.uniform(0.0, math.tau)
            z = rng.gauss(0.0, 0.24)
            warm_core_pts.append((r * math.cos(theta), r * math.sin(theta), z))
        else:
            arm = i % num_arms
            r = (rng.random() ** 0.72) * 8.2 + 0.55
            base_angle = (arm * math.tau / num_arms) + r * 0.62
            spread = rng.gauss(0.0, 0.28 + r * 0.03)
            theta = base_angle + spread
            z = rng.gauss(0.0, 0.14 + 0.04 * (1.0 - r / 8.8))
            cool_arm_pts.append((r * math.cos(theta), r * math.sin(theta), z))

    core_mesh = _create_star_cluster_mesh("MilkyWayCoreStars", warm_core_pts, star_size=0.048)
    core_obj = bpy.data.objects.new("MilkyWayCoreStars", core_mesh)
    core_obj.data.materials.append(_make_emission_material("Mat_GalaxyCore", (1.0, 0.78, 0.44, 1.0), 3.4))
    link_to_collection(core_obj, col)
    core_obj.parent = galaxy_root

    arm_mesh = _create_star_cluster_mesh("MilkyWayArmStars", cool_arm_pts, star_size=0.036)
    arm_obj = bpy.data.objects.new("MilkyWayArmStars", arm_mesh)
    arm_obj.data.materials.append(_make_emission_material("Mat_GalaxyArms", (0.52, 0.74, 1.0, 1.0), 2.5))
    link_to_collection(arm_obj, col)
    arm_obj.parent = galaxy_root

    # Subtle glowing galactic core haze
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.95, location=(0.0, 0.0, 0.0))
    bulge = bpy.context.active_object
    bulge.name = "GalacticBulgeGlow"
    bulge.scale = (1.0, 1.0, 0.42)
    bulge.data.materials.append(_make_emission_material("Mat_BulgeGlow", (1.0, 0.80, 0.48, 1.0), 1.8))
    link_to_collection(bulge, col)
    bulge.parent = galaxy_root

    galaxy_root.rotation_euler = (math.radians(34.0), math.radians(-12.0), 0.0)
    galaxy_root.keyframe_insert(data_path="rotation_euler", frame=sec_to_frame(35.0))
    galaxy_root.rotation_euler = (math.radians(42.0), math.radians(-10.0), math.radians(38.0))
    galaxy_root.keyframe_insert(data_path="rotation_euler", frame=TOTAL_FRAMES)

    # Cosmic Web: distant galaxy clusters & faint interconnecting filaments
    web_root = make_empty("CosmicWebRoot", col, layer)
    cluster_nodes: List[Vector] = []
    for _ in range(95):
        v = Vector((
            rng.uniform(-22.0, 22.0),
            rng.uniform(-22.0, 22.0),
            rng.uniform(-22.0, 22.0),
        ))
        if v.length < 7.5:
            v = v.normalized() * rng.uniform(8.0, 21.0)
        cluster_nodes.append(v)

    node_pts = [(v.x, v.y, v.z) for v in cluster_nodes]
    web_mesh = _create_star_cluster_mesh("CosmicWebNodes", node_pts, star_size=0.16)
    web_obj = bpy.data.objects.new("CosmicWebNodes", web_mesh)
    web_obj.data.materials.append(_make_emission_material("Mat_CosmicWebNode", (0.76, 0.84, 1.0, 1.0), 2.4))
    link_to_collection(web_obj, col)
    web_obj.parent = web_root

    # Connect nearby cluster nodes with thin glowing filament curves
    curve_data = bpy.data.curves.new("CosmicWebFilaments", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = 0.025
    curve_data.bevel_resolution = 1

    edge_count = 0
    for i, a in enumerate(cluster_nodes):
        for b in cluster_nodes[i + 1 :]:
            if (a - b).length < 9.5:
                spline = curve_data.splines.new("POLY")
                spline.points.add(1)
                spline.points[0].co = (a.x, a.y, a.z, 1.0)
                spline.points[1].co = (b.x, b.y, b.z, 1.0)
                edge_count += 1
                if edge_count >= 140:
                    break
        if edge_count >= 140:
            break

    fil_obj = bpy.data.objects.new("CosmicWebFilaments", curve_data)
    fil_obj.data.materials.append(_make_emission_material("Mat_CosmicFilament", (0.28, 0.44, 0.82, 1.0), 0.72))
    link_to_collection(fil_obj, col)
    fil_obj.parent = web_root

    keyframe_scale(layer, [
        (35.0, 2.8),
        (37.6, 1.05),
        (40.5, 0.56),
        (43.5, 0.30),
        (45.0, 0.24),
    ])
    keyframe_visibility(layer, 34.8, 45.0)
    return layer


# ---------------------------------------------------------------------------
# Camera & world-root exponential scaling rig
# ---------------------------------------------------------------------------

def build_camera_and_root(scene: bpy.types.Scene, col: bpy.types.Collection) -> Tuple[bpy.types.Object, bpy.types.Object]:
    universe_root = make_empty("universe_root", col)

    # Gentle continuous world-scale motion anchoring all 7 concentric layers
    keyframe_scale(universe_root, [
        (0.0, 1.0),
        (4.0, 0.96),
        (9.0, 0.88),
        (15.0, 0.82),
        (22.0, 0.78),
        (29.0, 0.74),
        (36.0, 0.70),
        (45.0, 0.66),
    ])

    cam_data = bpy.data.cameras.new("MainCamera")
    cam_data.lens = 38.0
    cam_data.clip_start = 0.01
    cam_data.clip_end = 5000.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = 4.6
    cam_data.dof.aperture_fstop = 1.8

    cam_obj = bpy.data.objects.new("MainCamera", cam_data)
    link_to_collection(cam_obj, col)
    scene.camera = cam_obj

    # Track camera to origin for rock-solid vertical framing
    target = make_empty("CameraTarget", col)
    target.location = (0.0, 0.0, 0.8)
    target.keyframe_insert(data_path="location", frame=sec_to_frame(0.0))
    target.location = (0.0, 0.0, 0.0)
    target.keyframe_insert(data_path="location", frame=sec_to_frame(6.0))
    target.keyframe_insert(data_path="location", frame=TOTAL_FRAMES)

    constraint = cam_obj.constraints.new(type="TRACK_TO")
    constraint.target = target
    constraint.track_axis = "TRACK_NEGATIVE_Z"
    constraint.up_axis = "UP_Y"

    # Camera pullback path (comfortable float32 working distance: 4.4 -> 18.0)
    cam_keyframes = [
        (0.0, (0.0, -4.4, 2.05), 1.8),
        (4.0, (0.0, -5.6, 2.6), 2.4),
        (7.5, (0.0, -10.5, 6.2), 8.0),
        (11.0, (0.0, -12.5, 6.8), 16.0),
        (15.5, (0.0, -12.0, 2.4), 16.0),
        (22.5, (0.0, -14.8, 3.8), 16.0),
        (29.5, (0.0, -13.5, 4.5), 16.0),
        (36.5, (0.0, -15.5, 6.8), 16.0),
        (43.5, (0.0, -19.0, 9.0), 16.0),
        (45.0, (0.0, -19.5, 9.4), 16.0),
    ]
    for sec, loc, fstop in cam_keyframes:
        frame = sec_to_frame(sec)
        cam_obj.location = loc
        cam_obj.keyframe_insert(data_path="location", frame=frame)
        cam_data.dof.aperture_fstop = fstop
        cam_data.dof.keyframe_insert(data_path="aperture_fstop", frame=frame)

    if cam_obj.animation_data and cam_obj.animation_data.action:
        set_bezier_auto(cam_obj.animation_data.action)

    return universe_root, cam_obj


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def build_scene(textures_dir: Path, output_blend: Optional[Path] = None, samples: int = 48) -> None:
    clear_scene()
    scene = bpy.context.scene
    configure_render_settings(scene, samples=samples)
    configure_world(scene)

    main_col = make_collection("CosmicScaleHQ")
    universe_root, _ = build_camera_and_root(scene, main_col)

    build_layer_marble(universe_root, make_collection("01_Marble", main_col))
    build_layer_city(universe_root, make_collection("02_City", main_col))
    build_layer_atmosphere(universe_root, make_collection("03_Atmosphere", main_col))
    build_layer_earth(universe_root, make_collection("04_Earth", main_col), textures_dir)
    build_layer_sun(universe_root, make_collection("05_Sun", main_col), textures_dir)
    build_layer_nebula(universe_root, make_collection("06_Nebula", main_col))
    build_layer_galaxy_web(universe_root, make_collection("07_GalaxyWeb", main_col))

    scene.frame_set(1)

    if output_blend is not None:
        output_blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(output_blend))
        print(f"[generate_scene] Saved Blender scene: {output_blend}")


def parse_args(argv: List[str]) -> argparse.Namespace:
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Build Cosmic Scale HQ 9:16 Blender scene.")
    parser.add_argument(
        "--textures-dir",
        type=Path,
        default=DEFAULT_TEXTURES_DIR,
        help="Folder containing NASA/Solar System Scope textures.",
    )
    parser.add_argument(
        "--output-blend",
        type=Path,
        default=DEFAULT_OUTPUT_BLEND,
        help="Output .blend path (default: output/cosmic_scale.blend).",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=48,
        help="EEVEE Next render samples (default: 48).",
    )
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args(sys.argv)
    build_scene(
        textures_dir=args.textures_dir,
        output_blend=args.output_blend,
        samples=args.samples,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
