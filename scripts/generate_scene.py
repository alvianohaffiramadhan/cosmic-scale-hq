#!/usr/bin/env python3
"""Generate the semi-photorealistic 9:16 Blender scene for Cosmic Scale HQ.

Theme: "Cosmic Scale Comparison: Continuous Zoom-Out"
Edition: Tadabbur alam reflection for Islamic channel "alvdeen"
Specs: 1080x1920, 24 FPS, 45s = 1080 frames, Blender 4.2 EEVEE Next,
       AgX (Medium High Contrast), Compositor Fog Glow.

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
from typing import List, Optional, Tuple

try:
    import bpy
    import bmesh
    from mathutils import Vector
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
    """Safely assign a shader node input across Blender 4.x / 5.x names."""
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
    """Keep an object subtree hidden outside its active time window to prevent clipping/overlap."""
    f_start = sec_to_frame(start_sec)
    f_end = sec_to_frame(end_sec)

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
    """Configure transparency mode safely for Blender 4.2 EEVEE Next."""
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED" if mode == "BLEND" else "DITHERED"
        except Exception:
            pass
    if hasattr(mat, "use_backface_culling"):
        try:
            mat.use_backface_culling = False
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Render, color management & compositor setup (Blender 4.2 EEVEE Next)
# ---------------------------------------------------------------------------

def configure_render_settings(scene: bpy.types.Scene, samples: int = 32) -> None:
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = TOTAL_FRAMES
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"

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

    # Blender 4.2 EEVEE Next settings ONLY (no deprecated use_bloom / use_gtao)
    if hasattr(scene, "eevee"):
        eevee = scene.eevee
        for attr, val in (
            ("taa_render_samples", samples),
            ("taa_samples", max(8, samples // 2)),
            ("use_raytracing", True),
            ("use_shadows", True),
            ("volumetric_tile_size", "8"),
            ("volumetric_samples", 16),
            ("use_volumetric_lights", False),
        ):
            if hasattr(eevee, attr):
                try:
                    setattr(eevee, attr, val)
                except Exception:
                    pass

    # Color Management: AgX with "AgX - Medium High Contrast"
    view_settings = scene.view_settings
    try:
        view_settings.view_transform = "AgX"
    except Exception:
        try:
            view_settings.view_transform = "Filmic"
        except Exception:
            pass

    for look_name in ("AgX - Medium High Contrast", "AgX - High Contrast", "None"):
        try:
            view_settings.look = look_name
            break
        except Exception:
            continue

    view_settings.exposure = -0.18
    view_settings.gamma = 1.0


def configure_compositor(scene: bpy.types.Scene) -> None:
    """Use Compositor Glare (FOG_GLOW) for organic bloom instead of deprecated use_bloom."""
    scene.use_nodes = True
    nt = getattr(scene, "node_tree", None)
    if nt is None:
        return
    nt.nodes.clear()

    rl = nt.nodes.new("CompositorNodeRLayers")
    rl.location = (-300, 0)

    glare = nt.nodes.new("CompositorNodeGlare")
    glare.location = (50, 0)
    for attr, val in (
        ("glare_type", "FOG_GLOW"),
        ("quality", "MEDIUM"),
        ("threshold", 1.15),
        ("size", 7),
        ("mix", -0.35),
    ):
        if hasattr(glare, attr):
            try:
                setattr(glare, attr, val)
            except Exception:
                pass

    comp = nt.nodes.new("CompositorNodeComposite")
    comp.location = (380, 0)

    nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
    nt.links.new(glare.outputs["Image"], comp.inputs["Image"])


def configure_world(scene: bpy.types.Scene) -> None:
    """Animated world environment:
    - t=0..4s: subtle studio/twilight vertical gradient so the glass marble refracts & glints.
    - t=8s+: deep crisp space black with sharp pinpoint stars.
    """
    world = bpy.data.worlds.new("CosmicWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0

    # --- Studio / twilight gradient for macro glass marble ---
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    grad_ramp = nt.nodes.new("ShaderNodeValToRGB")
    grad_ramp.color_ramp.elements[0].position = 0.0
    grad_ramp.color_ramp.elements[0].color = (0.015, 0.022, 0.042, 1.0)
    mid_el = grad_ramp.color_ramp.elements.new(0.45)
    mid_el.color = (0.055, 0.088, 0.145, 1.0)
    grad_ramp.color_ramp.elements[-1].position = 0.92
    grad_ramp.color_ramp.elements[-1].color = (0.010, 0.016, 0.032, 1.0)

    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], grad_ramp.inputs["Fac"])

    # --- Sharp crisp starfield for space scenes ---
    vor_big = nt.nodes.new("ShaderNodeTexVoronoi")
    vor_big.inputs["Scale"].default_value = 240.0
    ramp_big = nt.nodes.new("ShaderNodeValToRGB")
    ramp_big.color_ramp.elements[0].position = 0.0
    ramp_big.color_ramp.elements[0].color = (1.0, 0.97, 0.92, 1.0)
    ramp_big.color_ramp.elements[1].position = 0.026
    ramp_big.color_ramp.elements[1].color = (0.0008, 0.0012, 0.0028, 1.0)

    vor_small = nt.nodes.new("ShaderNodeTexVoronoi")
    vor_small.inputs["Scale"].default_value = 520.0
    ramp_small = nt.nodes.new("ShaderNodeValToRGB")
    ramp_small.color_ramp.elements[0].position = 0.0
    ramp_small.color_ramp.elements[0].color = (0.65, 0.78, 1.0, 1.0)
    ramp_small.color_ramp.elements[1].position = 0.020
    ramp_small.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)

    add_stars = nt.nodes.new("ShaderNodeMix")
    add_stars.data_type = "RGBA"
    add_stars.blend_type = "ADD"
    add_stars.inputs["Factor"].default_value = 1.0

    nt.links.new(tc.outputs["Generated"], vor_big.inputs["Vector"])
    nt.links.new(tc.outputs["Generated"], vor_small.inputs["Vector"])
    nt.links.new(vor_big.outputs["Distance"], ramp_big.inputs["Fac"])
    nt.links.new(vor_small.outputs["Distance"], ramp_small.inputs["Fac"])
    nt.links.new(ramp_big.outputs["Color"], add_stars.inputs["A"])
    nt.links.new(ramp_small.outputs["Color"], add_stars.inputs["B"])

    # Mix between studio gradient (0.0) and crisp deep space stars (1.0)
    mix_env = nt.nodes.new("ShaderNodeMix")
    mix_env.data_type = "RGBA"
    mix_env.blend_type = "MIX"
    nt.links.new(grad_ramp.outputs["Color"], mix_env.inputs["A"])
    nt.links.new(add_stars.outputs["Result"], mix_env.inputs["B"])
    nt.links.new(mix_env.outputs["Result"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Animate gradient -> deep space cleanly
    fac_sock = mix_env.inputs["Factor"]
    for sec, fac in ((0.0, 0.0), (3.8, 0.08), (7.5, 0.65), (10.5, 1.0), (45.0, 1.0)):
        fac_sock.default_value = fac
        fac_sock.keyframe_insert(data_path="default_value", frame=sec_to_frame(sec))


# ---------------------------------------------------------------------------
# Layer 1: Glass marble macro studio shot on dark wood (0-4s, 0,02 m)
# ---------------------------------------------------------------------------

def build_layer_marble(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_01_marble", col, parent)

    # Glass marble with realistic refraction + subtle micro-roughness/bump
    bpy.ops.mesh.primitive_uv_sphere_add(segments=72, ring_count=36, radius=1.0, location=(0.0, 0.0, 1.0))
    marble = bpy.context.active_object
    marble.name = "HeroGlassMarble"
    bpy.ops.object.shade_smooth()
    link_to_collection(marble, col)
    marble.parent = layer

    mat_glass = bpy.data.materials.new("Mat_GlassMarble")
    mat_glass.use_nodes = True
    set_material_blend(mat_glass, "BLEND")
    nt = mat_glass.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_socket(bsdf, ("Base Color",), (0.89, 0.94, 1.0, 1.0))
    set_socket(bsdf, ("Transmission Weight", "Transmission"), 1.0)
    set_socket(bsdf, ("IOR",), 1.52)
    set_socket(bsdf, ("Coat Weight", "Clearcoat"), 0.85)
    set_socket(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.015)

    # Subtle micro-surface texture for photorealistic macro feel
    tc = nt.nodes.new("ShaderNodeTexCoord")
    micro_noise = nt.nodes.new("ShaderNodeTexNoise")
    micro_noise.inputs["Scale"].default_value = 32.0
    micro_noise.inputs["Detail"].default_value = 8.0
    micro_noise.inputs["Roughness"].default_value = 0.55

    rough_map = nt.nodes.new("ShaderNodeMapRange")
    rough_map.inputs["From Min"].default_value = 0.25
    rough_map.inputs["From Max"].default_value = 0.75
    rough_map.inputs["To Min"].default_value = 0.012
    rough_map.inputs["To Max"].default_value = 0.042

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.035
    bump.inputs["Distance"].default_value = 0.005

    nt.links.new(tc.outputs["Object"], micro_noise.inputs["Vector"])
    nt.links.new(micro_noise.outputs["Fac"], rough_map.inputs["Value"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(micro_noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    marble.data.materials.append(mat_glass)

    # Delicate luminous swirl core inside the marble (foreshadowing cosmic theme)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=36, ring_count=18, radius=0.46, location=(0.0, 0.0, 1.0))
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
    c_em.inputs["Strength"].default_value = 2.6
    c_noise = cnt.nodes.new("ShaderNodeTexNoise")
    c_noise.inputs["Scale"].default_value = 5.5
    c_noise.inputs["Detail"].default_value = 8.0
    c_noise.inputs["Distortion"].default_value = 2.4
    c_ramp = cnt.nodes.new("ShaderNodeValToRGB")
    c_ramp.color_ramp.elements[0].position = 0.28
    c_ramp.color_ramp.elements[0].color = (0.04, 0.16, 0.52, 1.0)
    c_mid = c_ramp.color_ramp.elements.new(0.55)
    c_mid.color = (0.28, 0.52, 0.88, 1.0)
    c_ramp.color_ramp.elements[-1].position = 0.78
    c_ramp.color_ramp.elements[-1].color = (1.0, 0.82, 0.48, 1.0)
    cnt.links.new(c_noise.outputs["Fac"], c_ramp.inputs["Fac"])
    cnt.links.new(c_ramp.outputs["Color"], c_em.inputs["Color"])
    cnt.links.new(c_em.outputs["Emission"], c_out.inputs["Surface"])
    core.data.materials.append(mat_core)

    # Dark walnut wood table with micro grain bump & realistic specular sheen
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.25))
    table = bpy.context.active_object
    table.name = "BalconyWoodTable"
    table.scale = (16.0, 11.0, 0.5)
    link_to_collection(table, col)
    table.parent = layer

    mat_wood = bpy.data.materials.new("Mat_DarkWood")
    mat_wood.use_nodes = True
    wnt = mat_wood.node_tree
    w_bsdf = wnt.nodes.get("Principled BSDF")
    w_tc = wnt.nodes.new("ShaderNodeTexCoord")
    w_map = wnt.nodes.new("ShaderNodeMapping")
    w_map.inputs["Scale"].default_value = (1.4, 15.0, 1.0)
    w_noise = wnt.nodes.new("ShaderNodeTexNoise")
    w_noise.inputs["Scale"].default_value = 11.0
    w_noise.inputs["Detail"].default_value = 10.0
    w_noise.inputs["Roughness"].default_value = 0.65
    w_ramp = wnt.nodes.new("ShaderNodeValToRGB")
    w_ramp.color_ramp.elements[0].position = 0.25
    w_ramp.color_ramp.elements[0].color = (0.042, 0.025, 0.015, 1.0)
    w_ramp.color_ramp.elements[1].position = 0.78
    w_ramp.color_ramp.elements[1].color = (0.14, 0.082, 0.048, 1.0)

    w_rough = wnt.nodes.new("ShaderNodeMapRange")
    w_rough.inputs["To Min"].default_value = 0.24
    w_rough.inputs["To Max"].default_value = 0.52

    w_bump = wnt.nodes.new("ShaderNodeBump")
    w_bump.inputs["Strength"].default_value = 0.16
    w_bump.inputs["Distance"].default_value = 0.015

    wnt.links.new(w_tc.outputs["Object"], w_map.inputs["Vector"])
    wnt.links.new(w_map.outputs["Vector"], w_noise.inputs["Vector"])
    wnt.links.new(w_noise.outputs["Fac"], w_ramp.inputs["Fac"])
    wnt.links.new(w_ramp.outputs["Color"], w_bsdf.inputs["Base Color"])
    wnt.links.new(w_noise.outputs["Fac"], w_rough.inputs["Value"])
    wnt.links.new(w_rough.outputs["Result"], w_bsdf.inputs["Roughness"])
    wnt.links.new(w_noise.outputs["Fac"], w_bump.inputs["Height"])
    wnt.links.new(w_bump.outputs["Normal"], w_bsdf.inputs["Normal"])
    table.data.materials.append(mat_wood)

    # Studio-style Key Light (warm side-front curved specular on marble + soft table shadow)
    key_data = bpy.data.lights.new("MarbleKeyLight", type="AREA")
    key_data.shape = "RECTANGLE"
    key_data.size = 2.6
    key_data.size_y = 4.2
    key_data.energy = 260.0
    key_data.color = (1.0, 0.90, 0.76)
    key_obj = bpy.data.objects.new("MarbleKeyLight", key_data)
    key_obj.location = (3.8, -2.5, 3.2)
    key_obj.rotation_euler = (math.radians(56), 0.0, math.radians(52))
    link_to_collection(key_obj, col)
    key_obj.parent = layer

    # Studio Rim Light (crisp cool edge light separating glass silhouette)
    rim_data = bpy.data.lights.new("MarbleRimLight", type="AREA")
    rim_data.shape = "RECTANGLE"
    rim_data.size = 1.8
    rim_data.size_y = 4.8
    rim_data.energy = 190.0
    rim_data.color = (0.58, 0.80, 1.0)
    rim_obj = bpy.data.objects.new("MarbleRimLight", rim_data)
    rim_obj.location = (-3.6, 2.8, 2.6)
    rim_obj.rotation_euler = (math.radians(-48), 0.0, math.radians(-128))
    link_to_collection(rim_obj, col)
    rim_obj.parent = layer

    # Soft Top Fill Light (keeps table grain and glass base grounded)
    fill_data = bpy.data.lights.new("MarbleFillLight", type="AREA")
    fill_data.size = 6.0
    fill_data.energy = 55.0
    fill_data.color = (0.72, 0.82, 1.0)
    fill_obj = bpy.data.objects.new("MarbleFillLight", fill_data)
    fill_obj.location = (-2.2, -3.4, 4.8)
    fill_obj.rotation_euler = (math.radians(32), 0.0, math.radians(-28))
    link_to_collection(fill_obj, col)
    fill_obj.parent = layer

    # Subtle distant balcony bokeh points
    rng = random.Random(42)
    mat_bokeh = bpy.data.materials.new("Mat_WarmBokeh")
    mat_bokeh.use_nodes = True
    b_bsdf = mat_bokeh.node_tree.nodes.get("Principled BSDF")
    set_socket(b_bsdf, ("Base Color",), (1.0, 0.82, 0.50, 1.0))
    set_socket(b_bsdf, ("Emission Color", "Emission"), (1.0, 0.78, 0.44, 1.0))
    set_socket(b_bsdf, ("Emission Strength",), 4.5)
    for i in range(16):
        x = rng.uniform(-8.5, 8.5)
        y = rng.uniform(5.8, 12.5)
        z = rng.uniform(-0.4, 3.6)
        r = rng.uniform(0.08, 0.20)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=r, location=(x, y, z))
        orb = bpy.context.active_object
        orb.name = f"BokehOrb_{i:02d}"
        orb.data.materials.append(mat_bokeh)
        link_to_collection(orb, col)
        orb.parent = layer

    keyframe_scale(layer, [
        (0.0, 1.0),
        (3.8, 0.90),
        (5.2, 0.20),
        (7.5, 0.012),
        (9.2, 0.001),
    ])
    keyframe_visibility(layer, 0.0, 9.4)
    return layer


# ---------------------------------------------------------------------------
# Layer 2: PBR Architectural Glass Skyscraper & Night City (4-9.5s, 120 m)
# ---------------------------------------------------------------------------

def _make_architectural_glass_material() -> bpy.types.Material:
    """Realistic PBR glass curtain-wall shader with subtle metallic variation,
    sky reflection tint, and sparse warm interior window lights (Noise + Voronoi).
    """
    mat = bpy.data.materials.new("Mat_ArchitecturalGlass")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_socket(bsdf, ("Base Color",), (0.012, 0.020, 0.036, 1.0))
    set_socket(bsdf, ("Coat Weight", "Clearcoat"), 0.78)
    set_socket(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.07)

    tc = nt.nodes.new("ShaderNodeTexCoord")

    # Dense fine mullion grid so facades read as sleek glass, not checkerboard
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Scale"].default_value = 34.0
    brick.inputs["Mortar Size"].default_value = 0.04
    brick.inputs["Mortar Smooth"].default_value = 0.015
    brick.inputs["Brick Width"].default_value = 0.32
    brick.inputs["Row Height"].default_value = 0.16
    brick.inputs["Color1"].default_value = (0.95, 0.95, 0.95, 1.0)
    brick.inputs["Color2"].default_value = (0.55, 0.55, 0.55, 1.0)
    brick.inputs["Mortar"].default_value = (0.0, 0.0, 0.0, 1.0)

    # Metallic / roughness variation across facade panels
    var_noise = nt.nodes.new("ShaderNodeTexNoise")
    var_noise.inputs["Scale"].default_value = 7.5
    var_noise.inputs["Detail"].default_value = 4.0
    metal_map = nt.nodes.new("ShaderNodeMapRange")
    metal_map.inputs["To Min"].default_value = 0.62
    metal_map.inputs["To Max"].default_value = 0.90
    rough_map = nt.nodes.new("ShaderNodeMapRange")
    rough_map.inputs["To Min"].default_value = 0.08
    rough_map.inputs["To Max"].default_value = 0.24

    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], var_noise.inputs["Vector"])
    nt.links.new(var_noise.outputs["Fac"], metal_map.inputs["Value"])
    nt.links.new(var_noise.outputs["Fac"], rough_map.inputs["Value"])
    nt.links.new(metal_map.outputs["Result"], bsdf.inputs["Metallic"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    # Subtle facade panel bump
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.10
    bump.inputs["Distance"].default_value = 0.015
    nt.links.new(brick.outputs["Color"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Small, dense warm interior city window pinpoints (Voronoi + Noise masked by mullions)
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 68.0
    vor.inputs["Randomness"].default_value = 0.90

    win_noise = nt.nodes.new("ShaderNodeTexNoise")
    win_noise.inputs["Scale"].default_value = 38.0
    win_noise.inputs["Detail"].default_value = 4.0

    win_mask_ramp = nt.nodes.new("ShaderNodeValToRGB")
    win_mask_ramp.color_ramp.elements[0].position = 0.54
    win_mask_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    win_mask_ramp.color_ramp.elements[1].position = 0.64
    win_mask_ramp.color_ramp.elements[1].color = (0.85, 0.85, 0.85, 1.0)

    warm_ramp = nt.nodes.new("ShaderNodeValToRGB")
    warm_ramp.color_ramp.elements[0].position = 0.0
    warm_ramp.color_ramp.elements[0].color = (1.0, 0.72, 0.36, 1.0)
    warm_ramp.color_ramp.elements[1].position = 0.32
    warm_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)

    mult1 = nt.nodes.new("ShaderNodeMix")
    mult1.data_type = "RGBA"
    mult1.blend_type = "MULTIPLY"
    mult1.inputs["Factor"].default_value = 1.0

    mult2 = nt.nodes.new("ShaderNodeMix")
    mult2.data_type = "RGBA"
    mult2.blend_type = "MULTIPLY"
    mult2.inputs["Factor"].default_value = 1.0

    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], win_noise.inputs["Vector"])
    nt.links.new(win_noise.outputs["Fac"], win_mask_ramp.inputs["Fac"])
    nt.links.new(vor.outputs["Distance"], warm_ramp.inputs["Fac"])
    nt.links.new(warm_ramp.outputs["Color"], mult1.inputs["A"])
    nt.links.new(win_mask_ramp.outputs["Color"], mult1.inputs["B"])
    nt.links.new(mult1.outputs["Result"], mult2.inputs["A"])
    nt.links.new(brick.outputs["Color"], mult2.inputs["B"])

    em_sock = get_socket(bsdf, ("Emission Color", "Emission"))
    if em_sock is not None:
        nt.links.new(mult2.outputs["Result"], em_sock)
    set_socket(bsdf, ("Emission Strength",), 1.15)
    return mat


def build_layer_city(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_02_city", col, parent)
    mat_tower = _make_architectural_glass_material()

    # Hero skyscraper beneath the balcony
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -7.2))
    hero_tower = bpy.context.active_object
    hero_tower.name = "HeroSkyscraper"
    hero_tower.scale = (3.2, 3.2, 14.4)
    link_to_collection(hero_tower, col)
    hero_tower.parent = layer
    hero_tower.data.materials.append(mat_tower)

    # Subtle glass parapet rim around roof
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.22))
    parapet = bpy.context.active_object
    parapet.name = "RooftopParapet"
    parapet.scale = (3.35, 3.35, 0.44)
    link_to_collection(parapet, col)
    parapet.parent = layer
    parapet.data.materials.append(mat_tower)

    # Procedural city block skyline kept compact & well below horizon plane
    bm = bmesh.new()
    rng = random.Random(120)
    for gx in range(-6, 7):
        for gy in range(-6, 7):
            if abs(gx) <= 1 and abs(gy) <= 1:
                continue
            if rng.random() < 0.24:
                continue
            dist = math.hypot(gx, gy)
            if dist > 6.8:
                continue
            bx = gx * 4.2 + rng.uniform(-0.45, 0.45)
            by = gy * 4.2 + rng.uniform(-0.45, 0.45)
            bw = rng.uniform(1.4, 2.7)
            bd = rng.uniform(1.4, 2.7)
            # Taper building heights gently outward so skyline reads naturally
            max_h = max(3.5, 11.8 - dist * 1.1)
            bh = rng.uniform(2.5, max_h)
            mat_loc = (
                (1.0, 0.0, 0.0, bx),
                (0.0, 1.0, 0.0, by),
                (0.0, 0.0, 1.0, -14.4 + bh * 0.5),
                (0.0, 0.0, 0.0, 1.0),
            )
            bmesh.ops.create_cube(bm, size=1.0, matrix=mat_loc)
            for v in bm.verts[-8:]:
                v.co.x = bx + (v.co.x - bx) * bw
                v.co.y = by + (v.co.y - by) * bd
                v.co.z = -14.4 + (v.co.z - (-14.4)) * bh

    city_mesh = bpy.data.meshes.new("CityBlocksMesh")
    bm.to_mesh(city_mesh)
    bm.free()
    city_obj = bpy.data.objects.new("CityBlocks", city_mesh)
    city_obj.data.materials.append(mat_tower)
    link_to_collection(city_obj, col)
    city_obj.parent = layer

    # Dark asphalt ground with subtle warm street avenues
    bpy.ops.mesh.primitive_plane_add(size=62.0, location=(0.0, 0.0, -14.4))
    ground = bpy.context.active_object
    ground.name = "CityGroundGrid"
    link_to_collection(ground, col)
    ground.parent = layer

    mat_ground = bpy.data.materials.new("Mat_CityGround")
    mat_ground.use_nodes = True
    gnt = mat_ground.node_tree
    g_bsdf = gnt.nodes.get("Principled BSDF")
    set_socket(g_bsdf, ("Base Color",), (0.005, 0.007, 0.012, 1.0))
    set_socket(g_bsdf, ("Roughness",), 0.72)
    g_brick = gnt.nodes.new("ShaderNodeTexBrick")
    g_brick.offset = 0.0
    g_brick.inputs["Scale"].default_value = 28.0
    g_brick.inputs["Mortar Size"].default_value = 0.025
    g_brick.inputs["Color1"].default_value = (0.003, 0.004, 0.008, 1.0)
    g_brick.inputs["Color2"].default_value = (0.003, 0.004, 0.008, 1.0)
    g_brick.inputs["Mortar"].default_value = (0.62, 0.42, 0.18, 1.0)
    g_em = get_socket(g_bsdf, ("Emission Color", "Emission"))
    if g_em is not None:
        gnt.links.new(g_brick.outputs["Color"], g_em)
    set_socket(g_bsdf, ("Emission Strength",), 0.55)
    ground.data.materials.append(mat_ground)

    # Soft cool moonlight so architectural glass catches sky reflection
    city_light_data = bpy.data.lights.new("CitySkyLight", type="SUN")
    city_light_data.energy = 1.4
    city_light_data.color = (0.58, 0.74, 1.0)
    city_light_obj = bpy.data.objects.new("CitySkyLight", city_light_data)
    city_light_obj.rotation_euler = (math.radians(42), math.radians(-18), math.radians(32))
    link_to_collection(city_light_obj, col)
    city_light_obj.parent = layer

    # Shrink and hide cleanly BEFORE t=11s so zero cubes ever clip Earth's horizon!
    keyframe_scale(layer, [
        (3.5, 3.6),
        (4.8, 1.05),
        (8.4, 0.34),
        (9.8, 0.045),
        (10.3, 0.004),
    ])
    keyframe_visibility(layer, 3.4, 10.4)
    return layer


# ---------------------------------------------------------------------------
# Layer 3: Coastline, thin clouds & atmospheric horizon haze (9-15s, 100 km)
# ---------------------------------------------------------------------------

def _make_atmosphere_material(name: str, color: Tuple[float, float, float, float], strength: float = 2.6, blend_weight: float = 0.28) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    set_material_blend(mat, "BLEND")
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = blend_weight
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.42
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.92
    ramp.color_ramp.elements[1].color = (0.78, 0.78, 0.78, 1.0)

    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_layer_atmosphere(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_03_atmosphere", col, parent)

    # Curved Earth surface cap positioned so atmospheric horizon sits beautifully in upper-mid 9:16 frame
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=18.0, location=(0.0, 0.0, -18.4))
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
    noise.inputs["Scale"].default_value = 3.8
    noise.inputs["Detail"].default_value = 9.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.44
    ramp.color_ramp.elements[0].color = (0.008, 0.024, 0.062, 1.0)  # Deep ocean
    ramp.color_ramp.elements[1].position = 0.56
    ramp.color_ramp.elements[1].color = (0.032, 0.044, 0.036, 1.0)  # Night coast
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    set_socket(bsdf, ("Roughness",), 0.38)

    # Delicate coastal city light clusters
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 38.0
    em_ramp = nt.nodes.new("ShaderNodeValToRGB")
    em_ramp.color_ramp.elements[0].position = 0.0
    em_ramp.color_ramp.elements[0].color = (1.0, 0.72, 0.34, 1.0)
    em_ramp.color_ramp.elements[1].position = 0.11
    em_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    nt.links.new(vor.outputs["Distance"], em_ramp.inputs["Fac"])
    em_sock = get_socket(bsdf, ("Emission Color", "Emission"))
    if em_sock is not None:
        nt.links.new(em_ramp.outputs["Color"], em_sock)
    set_socket(bsdf, ("Emission Strength",), 1.35)
    horizon.data.materials.append(mat_coast)

    # Thin wispy clouds
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=18.24, location=(0.0, 0.0, -18.4))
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
    set_socket(c_bsdf, ("Base Color",), (0.86, 0.92, 1.0, 1.0))
    set_socket(c_bsdf, ("Roughness",), 0.92)
    c_noise = cnt.nodes.new("ShaderNodeTexNoise")
    c_noise.inputs["Scale"].default_value = 9.5
    c_noise.inputs["Detail"].default_value = 8.0
    c_noise.inputs["Roughness"].default_value = 0.6
    c_ramp = cnt.nodes.new("ShaderNodeValToRGB")
    c_ramp.color_ramp.elements[0].position = 0.56
    c_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    c_ramp.color_ramp.elements[1].position = 0.80
    c_ramp.color_ramp.elements[1].color = (0.30, 0.30, 0.30, 1.0)
    cnt.links.new(c_noise.outputs["Fac"], c_ramp.inputs["Fac"])
    alpha_sock = get_socket(c_bsdf, ("Alpha",))
    if alpha_sock is not None:
        cnt.links.new(c_ramp.outputs["Color"], alpha_sock)
    clouds.data.materials.append(mat_cloud)

    # Soft blue atmospheric limb curvature + subtle outer scattering haze
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=18.85, location=(0.0, 0.0, -18.4))
    atmo = bpy.context.active_object
    atmo.name = "AtmosphereRimHorizon"
    bpy.ops.object.shade_smooth()
    link_to_collection(atmo, col)
    atmo.parent = layer
    atmo.data.materials.append(
        _make_atmosphere_material("Mat_AtmosphereLimb", (0.20, 0.58, 1.0, 1.0), strength=2.9, blend_weight=0.30)
    )

    bpy.ops.mesh.primitive_uv_sphere_add(segments=72, ring_count=36, radius=19.65, location=(0.0, 0.0, -18.4))
    haze = bpy.context.active_object
    haze.name = "AtmosphereOuterHaze"
    bpy.ops.object.shade_smooth()
    link_to_collection(haze, col)
    haze.parent = layer
    haze.data.materials.append(
        _make_atmosphere_material("Mat_AtmosphereOuterHaze", (0.14, 0.44, 0.96, 1.0), strength=1.1, blend_weight=0.18)
    )

    # Subtle grazing sunlight to catch clouds and ocean curvature
    h_sun_data = bpy.data.lights.new("HorizonSunLight", type="SUN")
    h_sun_data.energy = 2.6
    h_sun_data.color = (0.94, 0.96, 1.0)
    h_sun_obj = bpy.data.objects.new("HorizonSunLight", h_sun_data)
    h_sun_obj.rotation_euler = (math.radians(62), math.radians(12), math.radians(32))
    link_to_collection(h_sun_obj, col)
    h_sun_obj.parent = layer

    keyframe_scale(layer, [
        (8.8, 3.4),
        (10.8, 1.18),
        (13.5, 0.52),
        (15.6, 0.14),
    ])
    keyframe_visibility(layer, 8.7, 15.8)
    return layer


# ---------------------------------------------------------------------------
# Layer 4: Full Earth (3/4 front-side lighting) + Moon (15-22s, 12.742 km)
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
    img_spec = load_texture_image(textures_dir, "earth_specular_2k.tif", non_color=True)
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
        noise.inputs["Roughness"].default_value = 0.62
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.44
        ramp.color_ramp.elements[0].color = (0.018, 0.095, 0.28, 1.0)
        ramp.color_ramp.elements[1].position = 0.56
        ramp.color_ramp.elements[1].color = (0.10, 0.24, 0.11, 1.0)
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    # Ocean specular glint vs matte continents
    if img_spec is not None:
        tex_spec = nt.nodes.new("ShaderNodeTexImage")
        tex_spec.image = img_spec
        rough_map = nt.nodes.new("ShaderNodeMapRange")
        rough_map.inputs["To Min"].default_value = 0.78  # Matte land
        rough_map.inputs["To Max"].default_value = 0.24  # Reflective ocean
        nt.links.new(tex_spec.outputs["Color"], rough_map.inputs["Value"])
        nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        set_socket(bsdf, ("Roughness",), 0.42)
    set_socket(bsdf, ("Specular IOR Level", "Specular"), 0.55)

    # Normal / bump detail
    if img_normal is not None:
        tex_norm = nt.nodes.new("ShaderNodeTexImage")
        tex_norm.image = img_normal
        norm_map = nt.nodes.new("ShaderNodeNormalMap")
        norm_map.inputs["Strength"].default_value = 0.55
        nt.links.new(tex_norm.outputs["Color"], norm_map.inputs["Color"])
        nt.links.new(norm_map.outputs["Normal"], bsdf.inputs["Normal"])

    # Sun direction vector matching 3/4 FRONT-SIDE lighting (camera is at -Y looking +Y)
    sun_dir = Vector((0.68, -0.66, 0.32)).normalized()

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    dot_sun = nt.nodes.new("ShaderNodeVectorMath")
    dot_sun.operation = "DOT_PRODUCT"
    dot_sun.inputs[1].default_value = (sun_dir.x, sun_dir.y, sun_dir.z)

    night_mask = nt.nodes.new("ShaderNodeValToRGB")
    night_mask.color_ramp.elements[0].position = 0.34
    night_mask.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    night_mask.color_ramp.elements[1].position = 0.54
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
        vor.inputs["Scale"].default_value = 32.0
        n_ramp = nt.nodes.new("ShaderNodeValToRGB")
        n_ramp.color_ramp.elements[0].position = 0.0
        n_ramp.color_ramp.elements[0].color = (1.0, 0.72, 0.36, 1.0)
        n_ramp.color_ramp.elements[1].position = 0.11
        n_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        nt.links.new(vor.outputs["Distance"], n_ramp.inputs["Fac"])
        nt.links.new(n_ramp.outputs["Color"], mix_lights.inputs["A"])

    nt.links.new(night_mask.outputs["Color"], mix_lights.inputs["B"])
    em_sock = get_socket(bsdf, ("Emission Color", "Emission"))
    if em_sock is not None:
        nt.links.new(mix_lights.outputs["Result"], em_sock)
    set_socket(bsdf, ("Emission Strength",), 1.65)
    earth.data.materials.append(mat_earth)

    # Gentle Earth rotation
    earth.rotation_euler = (math.radians(14.0), math.radians(-12.0), math.radians(18.0))
    earth.keyframe_insert(data_path="rotation_euler", frame=sec_to_frame(14.5))
    earth.rotation_euler = (math.radians(14.0), math.radians(-12.0), math.radians(46.0))
    earth.keyframe_insert(data_path="rotation_euler", frame=sec_to_frame(23.0))

    # Earth clouds shell
    bpy.ops.mesh.primitive_uv_sphere_add(segments=72, ring_count=36, radius=3.05, location=(0.0, 0.0, 0.0))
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
    set_socket(ec_bsdf, ("Base Color",), (0.94, 0.96, 1.0, 1.0))
    ec_alpha = get_socket(ec_bsdf, ("Alpha",))
    if img_clouds is not None:
        tex_cloud = ecnt.nodes.new("ShaderNodeTexImage")
        tex_cloud.image = img_clouds
        ec_mult = ecnt.nodes.new("ShaderNodeMath")
        ec_mult.operation = "MULTIPLY"
        ec_mult.inputs[1].default_value = 0.56
        ecnt.links.new(tex_cloud.outputs["Color"], ec_mult.inputs[0])
        if ec_alpha is not None:
            ecnt.links.new(ec_mult.outputs["Value"], ec_alpha)
        print("[generate_scene] Earth cloud texture loaded.")
    else:
        cn = ecnt.nodes.new("ShaderNodeTexNoise")
        cn.inputs["Scale"].default_value = 6.2
        cn.inputs["Detail"].default_value = 8.0
        cr = ecnt.nodes.new("ShaderNodeValToRGB")
        cr.color_ramp.elements[0].position = 0.55
        cr.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        cr.color_ramp.elements[1].position = 0.80
        cr.color_ramp.elements[1].color = (0.44, 0.44, 0.44, 1.0)
        ecnt.links.new(cn.outputs["Fac"], cr.inputs["Fac"])
        if ec_alpha is not None:
            ecnt.links.new(cr.outputs["Color"], ec_alpha)
    e_clouds.data.materials.append(mat_ecloud)

    # Soft blue Fresnel outer atmosphere shell (delicate rim, not a thick ring)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=72, ring_count=36, radius=3.16, location=(0.0, 0.0, 0.0))
    e_atmo = bpy.context.active_object
    e_atmo.name = "EarthAtmosphere"
    bpy.ops.object.shade_smooth()
    link_to_collection(e_atmo, col)
    e_atmo.parent = layer
    e_atmo.data.materials.append(
        _make_atmosphere_material("Mat_EarthAtmosphere", (0.20, 0.58, 1.0, 1.0), strength=2.2, blend_weight=0.25)
    )

    # Moon framed cleanly in upper-right safe zone
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.72, location=(4.2, 2.2, 2.2))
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
        mr.color_ramp.elements[0].color = (0.30, 0.30, 0.32, 1.0)
        mr.color_ramp.elements[1].position = 0.78
        mr.color_ramp.elements[1].color = (0.68, 0.68, 0.70, 1.0)
        mnt.links.new(mn.outputs["Fac"], mr.inputs["Fac"])
        mnt.links.new(mr.outputs["Color"], m_bsdf.inputs["Base Color"])
    moon.data.materials.append(mat_moon)

    # 3/4 FRONT-SIDE Sun Light so continents, oceans & clouds are vividly lit!
    # Local -Z axis of a Blender SUN light points along travel direction (-sun_dir).
    sun_data = bpy.data.lights.new("EarthTerminatorSun", type="SUN")
    sun_data.energy = 4.2
    sun_data.color = (1.0, 0.96, 0.90)
    sun_obj = bpy.data.objects.new("EarthTerminatorSun", sun_data)
    sun_obj.rotation_euler = (-sun_dir).to_track_quat("-Z", "Y").to_euler()
    link_to_collection(sun_obj, col)
    sun_obj.parent = layer

    # Very subtle space-bounce fill so the dark crescent never crushes to pure black
    earth_fill = bpy.data.lights.new("EarthSubtleFill", type="AREA")
    earth_fill.energy = 18.0
    earth_fill.size = 12.0
    earth_fill.color = (0.45, 0.65, 1.0)
    earth_fill_obj = bpy.data.objects.new("EarthSubtleFill", earth_fill)
    earth_fill_obj.location = (-8.0, -5.0, -2.0)
    earth_fill_obj.rotation_euler = Vector((8.0, 5.0, 2.0)).to_track_quat("-Z", "Y").to_euler()
    link_to_collection(earth_fill_obj, col)
    earth_fill_obj.parent = layer

    keyframe_scale(layer, [
        (13.8, 3.1),
        (16.0, 1.02),
        (20.5, 0.66),
        (23.6, 0.04),
    ])
    keyframe_visibility(layer, 13.6, 23.8)
    return layer


# ---------------------------------------------------------------------------
# Layer 5: Sun with Organic Corona & Inner Orbits (22-29s, 1,39 Jt km)
# ---------------------------------------------------------------------------

def _make_corona_material() -> bpy.types.Material:
    """Organic irregular solar corona shader using Noise-modulated Fresnel falloff."""
    mat = bpy.data.materials.new("Mat_SunCorona")
    mat.use_nodes = True
    set_material_blend(mat, "BLEND")
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.56, 0.16, 1.0)
    em.inputs["Strength"].default_value = 2.0

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.42

    # Invert Facing so glow fades organically away from center rim
    f_ramp = nt.nodes.new("ShaderNodeValToRGB")
    f_ramp.color_ramp.elements[0].position = 0.08
    f_ramp.color_ramp.elements[0].color = (0.72, 0.72, 0.72, 1.0)
    f_ramp.color_ramp.elements[1].position = 0.76
    f_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)

    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.8
    noise.inputs["Detail"].default_value = 7.0
    noise.inputs["Distortion"].default_value = 1.4

    n_map = nt.nodes.new("ShaderNodeMapRange")
    n_map.inputs["From Min"].default_value = 0.25
    n_map.inputs["From Max"].default_value = 0.80
    n_map.inputs["To Min"].default_value = 0.22
    n_map.inputs["To Max"].default_value = 1.0

    mult = nt.nodes.new("ShaderNodeMath")
    mult.operation = "MULTIPLY"

    nt.links.new(lw.outputs["Facing"], f_ramp.inputs["Fac"])
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], n_map.inputs["Value"])
    nt.links.new(f_ramp.outputs["Color"], mult.inputs[0])
    nt.links.new(n_map.outputs["Result"], mult.inputs[1])
    nt.links.new(mult.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_layer_sun(
    parent: bpy.types.Object,
    col: bpy.types.Collection,
    textures_dir: Path,
) -> bpy.types.Object:
    layer = make_empty("layer_05_sun", col, parent)
    img_sun = load_texture_image(textures_dir, "sun_albedo_2k.jpg", non_color=False)

    # Sun photosphere
    bpy.ops.mesh.primitive_uv_sphere_add(segments=84, ring_count=42, radius=2.55, location=(0.0, 0.0, 0.0))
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
    em.inputs["Strength"].default_value = 3.0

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
        ramp.color_ramp.elements[0].color = (0.50, 0.12, 0.01, 1.0)
        e_mid = ramp.color_ramp.elements.new(0.55)
        e_mid.color = (0.95, 0.44, 0.05, 1.0)
        ramp.color_ramp.elements[-1].position = 0.85
        ramp.color_ramp.elements[-1].color = (1.0, 0.84, 0.36, 1.0)
        nt.links.new(n1.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], em.inputs["Color"])

    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    sun.data.materials.append(mat_sun)

    # Organic translucent corona shell (softly glows via Compositor Fog Glow)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=3.35, location=(0.0, 0.0, 0.0))
    corona = bpy.context.active_object
    corona.name = "SunOrganicCorona"
    bpy.ops.object.shade_smooth()
    link_to_collection(corona, col)
    corona.parent = layer
    corona.data.materials.append(_make_corona_material())

    # Delicate inner planet orbit rings (Mercury, Venus, Earth, Mars)
    orbit_specs = [
        ("Orbit_Mercury", 3.8, 0.010, 0.08, (0.68, 0.65, 0.60, 1.0), 0.7),
        ("Orbit_Venus", 4.9, 0.011, 0.12, (0.92, 0.78, 0.54, 1.0), 2.1),
        ("Orbit_Earth", 6.2, 0.014, 0.14, (0.30, 0.62, 1.0, 1.0), 3.6),
        ("Orbit_Mars", 7.6, 0.011, 0.11, (0.90, 0.40, 0.26, 1.0), 5.0),
    ]
    mat_ring = _make_emission_material("Mat_OrbitRing", (0.50, 0.70, 1.0, 1.0), 0.95)

    for name, major_r, minor_r, planet_r, color, angle in orbit_specs:
        bpy.ops.mesh.primitive_torus_add(
            major_segments=96,
            minor_segments=10,
            major_radius=major_r,
            minor_radius=minor_r,
            location=(0.0, 0.0, 0.0),
        )
        ring = bpy.context.active_object
        ring.name = name
        ring.rotation_euler = (math.radians(10.0), 0.0, 0.0)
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
        set_socket(p_bsdf, ("Emission Strength",), 1.0)
        planet.data.materials.append(p_mat)
        link_to_collection(planet, col)
        planet.parent = ring

    keyframe_scale(layer, [
        (21.5, 4.2),
        (23.5, 1.12),
        (28.0, 0.56),
        (30.4, 0.06),
    ])
    keyframe_visibility(layer, 21.4, 30.6)
    return layer


# ---------------------------------------------------------------------------
# Layer 6: Clean Deep-Space Solar System & Outer Orbits (29-36s, 12 Miliar km)
# (NO volumetric fog box! Deep crisp space + sharp stars + elegant thin orbits)
# ---------------------------------------------------------------------------

def build_layer_solar_system(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_06_solar_system", col, parent)

    # Crisp luminous Sun pinpoint at center
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.22, location=(0.0, 0.0, 0.0))
    dot = bpy.context.active_object
    dot.name = "DistantSunPinpoint"
    bpy.ops.object.shade_smooth()
    dot.data.materials.append(_make_emission_material("Mat_DistantSun", (1.0, 0.86, 0.58, 1.0), 5.0))
    link_to_collection(dot, col)
    dot.parent = layer

    # Thin outer Solar System orbit rings (Jupiter, Saturn, Uranus, Neptune, Kuiper hint)
    outer_specs = [
        ("Outer_Jupiter", 1.85, 0.008, 0.09, (0.86, 0.72, 0.56, 1.0), 0.9),
        ("Outer_Saturn", 2.95, 0.008, 0.08, (0.90, 0.82, 0.62, 1.0), 2.4),
        ("Outer_Uranus", 4.10, 0.007, 0.06, (0.60, 0.84, 0.92, 1.0), 4.1),
        ("Outer_Neptune", 5.25, 0.007, 0.06, (0.34, 0.54, 0.98, 1.0), 5.5),
    ]
    mat_outer_ring = _make_emission_material("Mat_OuterOrbitRing", (0.42, 0.62, 0.96, 1.0), 0.78)

    for name, major_r, minor_r, planet_r, color, angle in outer_specs:
        bpy.ops.mesh.primitive_torus_add(
            major_segments=120,
            minor_segments=8,
            major_radius=major_r,
            minor_radius=minor_r,
            location=(0.0, 0.0, 0.0),
        )
        ring = bpy.context.active_object
        ring.name = name
        ring.rotation_euler = (math.radians(18.0), math.radians(-6.0), 0.0)
        ring.data.materials.append(mat_outer_ring)
        link_to_collection(ring, col)
        ring.parent = layer

        px = major_r * math.cos(angle)
        py = major_r * math.sin(angle)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=18, ring_count=10, radius=planet_r, location=(px, py, 0.0))
        planet = bpy.context.active_object
        planet.name = name.replace("Outer_", "OuterPlanet_")
        bpy.ops.object.shade_smooth()
        planet.data.materials.append(_make_emission_material(f"Mat_{planet.name}", color, 1.35))
        link_to_collection(planet, col)
        planet.parent = ring

    # Subtle pinpoint Kuiper belt / surrounding starfield dust (sharp tiny stars, zero fog!)
    rng = random.Random(33)
    kuiper_pts: List[Tuple[float, float, float]] = []
    for _ in range(420):
        r = rng.uniform(5.9, 8.2)
        theta = rng.uniform(0.0, math.tau)
        z = rng.gauss(0.0, 0.22)
        kuiper_pts.append((r * math.cos(theta), r * math.sin(theta), z))
    kuiper_mesh = _create_star_cluster_mesh("KuiperBeltPoints", kuiper_pts, star_size=0.018)
    kuiper_obj = bpy.data.objects.new("KuiperBeltPoints", kuiper_mesh)
    kuiper_obj.rotation_euler = (math.radians(18.0), math.radians(-6.0), 0.0)
    kuiper_obj.data.materials.append(_make_emission_material("Mat_KuiperDust", (0.72, 0.80, 0.96, 1.0), 1.4))
    link_to_collection(kuiper_obj, col)
    kuiper_obj.parent = layer

    keyframe_scale(layer, [
        (28.6, 3.2),
        (30.6, 1.15),
        (34.8, 0.72),
        (37.4, 0.06),
    ])
    keyframe_visibility(layer, 28.5, 37.6)
    return layer


# ---------------------------------------------------------------------------
# Layer 7: Layered Spiral Milky Way & Soft Organic Cosmic Web (36-45s)
# ---------------------------------------------------------------------------

def _create_star_cluster_mesh(
    name: str,
    positions: List[Tuple[float, float, float]],
    star_size: float,
) -> bpy.types.Mesh:
    """Create a single lightweight mesh of octahedron stars for crisp GPU/CPU rendering."""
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


def _make_spiral_galaxy_disc_material(name: str, strength: float = 2.4) -> bpy.types.Material:
    """Rich layered procedural spiral galaxy disc shader (warm golden core -> blue/violet arms)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    set_material_blend(mat, "BLEND")
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength

    tc = nt.nodes.new("ShaderNodeTexCoord")
    vec_rot = nt.nodes.new("ShaderNodeVectorRotate")
    vec_rot.rotation_type = "Z_AXIS"

    sep_rad = nt.nodes.new("ShaderNodeVectorMath")
    sep_rad.operation = "LENGTH"

    # Twist angle increases with radius to form smooth logarithmic spiral arms
    twist_mult = nt.nodes.new("ShaderNodeMath")
    twist_mult.operation = "MULTIPLY"
    twist_mult.inputs[1].default_value = 4.6

    noise_swirl = nt.nodes.new("ShaderNodeTexNoise")
    noise_swirl.inputs["Scale"].default_value = 3.2
    noise_swirl.inputs["Detail"].default_value = 9.0
    noise_swirl.inputs["Roughness"].default_value = 0.62
    noise_swirl.inputs["Distortion"].default_value = 1.1

    nt.links.new(tc.outputs["Object"], sep_rad.inputs[0])
    nt.links.new(sep_rad.outputs["Value"], twist_mult.inputs[0])
    nt.links.new(tc.outputs["Object"], vec_rot.inputs["Vector"])
    nt.links.new(twist_mult.outputs["Value"], vec_rot.inputs["Angle"])
    nt.links.new(vec_rot.outputs["Vector"], noise_swirl.inputs["Vector"])

    # Color ramp: warm gold-cream galactic core -> amber dust -> cool blue/violet outer arms
    col_ramp = nt.nodes.new("ShaderNodeValToRGB")
    col_ramp.color_ramp.elements[0].position = 0.0
    col_ramp.color_ramp.elements[0].color = (1.0, 0.88, 0.64, 1.0)
    e1 = col_ramp.color_ramp.elements.new(0.24)
    e1.color = (0.95, 0.64, 0.34, 1.0)
    e2 = col_ramp.color_ramp.elements.new(0.54)
    e2.color = (0.34, 0.56, 0.98, 1.0)
    col_ramp.color_ramp.elements[-1].position = 0.85
    col_ramp.color_ramp.elements[-1].color = (0.28, 0.18, 0.56, 1.0)
    nt.links.new(sep_rad.outputs["Value"], col_ramp.inputs["Fac"])

    # Radial feather falloff so disc edge vanishes smoothly into black space
    rad_fall = nt.nodes.new("ShaderNodeValToRGB")
    rad_fall.color_ramp.elements[0].position = 0.02
    rad_fall.color_ramp.elements[0].color = (0.92, 0.92, 0.92, 1.0)
    r_mid = rad_fall.color_ramp.elements.new(0.45)
    r_mid.color = (0.48, 0.48, 0.48, 1.0)
    rad_fall.color_ramp.elements[-1].position = 0.96
    rad_fall.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep_rad.outputs["Value"], rad_fall.inputs["Fac"])

    # Spiral arm density contrast from swirled noise
    arm_ramp = nt.nodes.new("ShaderNodeValToRGB")
    arm_ramp.color_ramp.elements[0].position = 0.34
    arm_ramp.color_ramp.elements[0].color = (0.08, 0.08, 0.08, 1.0)
    arm_ramp.color_ramp.elements[1].position = 0.72
    arm_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(noise_swirl.outputs["Fac"], arm_ramp.inputs["Fac"])

    alpha_mult = nt.nodes.new("ShaderNodeMath")
    alpha_mult.operation = "MULTIPLY"
    nt.links.new(rad_fall.outputs["Color"], alpha_mult.inputs[0])
    nt.links.new(arm_ramp.outputs["Color"], alpha_mult.inputs[1])

    nt.links.new(col_ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(alpha_mult.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def _make_cosmic_web_sheet_material(name: str) -> bpy.types.Material:
    """Soft organic filament web shader using noise-warped Voronoi edges (zero rigid wireframes)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    set_material_blend(mat, "BLEND")
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 0.55

    tc = nt.nodes.new("ShaderNodeTexCoord")
    warp = nt.nodes.new("ShaderNodeTexNoise")
    warp.inputs["Scale"].default_value = 2.6
    warp.inputs["Detail"].default_value = 5.0

    mix_vec = nt.nodes.new("ShaderNodeMix")
    mix_vec.data_type = "VECTOR"
    mix_vec.inputs["Factor"].default_value = 0.24
    nt.links.new(tc.outputs["Object"], warp.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], mix_vec.inputs["A"])
    nt.links.new(warp.outputs["Color"], mix_vec.inputs["B"])

    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 3.2
    nt.links.new(mix_vec.outputs["Result"], vor.inputs["Vector"])

    # Delicate gossamer glow along curved Voronoi ridges (~65% softer)
    fil_ramp = nt.nodes.new("ShaderNodeValToRGB")
    fil_ramp.color_ramp.elements[0].position = 0.0
    fil_ramp.color_ramp.elements[0].color = (0.20, 0.20, 0.20, 1.0)
    fil_ramp.color_ramp.elements[1].position = 0.11
    fil_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(vor.outputs["Distance"], fil_ramp.inputs["Fac"])

    # Radial vignette fade
    rad = nt.nodes.new("ShaderNodeVectorMath")
    rad.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], rad.inputs[0])
    vig = nt.nodes.new("ShaderNodeValToRGB")
    vig.color_ramp.elements[0].position = 0.15
    vig.color_ramp.elements[0].color = (0.95, 0.95, 0.95, 1.0)
    vig.color_ramp.elements[1].position = 0.95
    vig.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(rad.outputs["Value"], vig.inputs["Fac"])

    alpha_mult = nt.nodes.new("ShaderNodeMath")
    alpha_mult.operation = "MULTIPLY"
    nt.links.new(fil_ramp.outputs["Color"], alpha_mult.inputs[0])
    nt.links.new(vig.outputs["Color"], alpha_mult.inputs[1])

    # Deep blue-violet edge gradient so filaments recede behind the warm core and stars
    col_ramp = nt.nodes.new("ShaderNodeValToRGB")
    col_ramp.color_ramp.elements[0].position = 0.0
    col_ramp.color_ramp.elements[0].color = (0.76, 0.62, 0.42, 1.0)  # Subtle muted warm core
    col_mid = col_ramp.color_ramp.elements.new(0.05)
    col_mid.color = (0.14, 0.24, 0.56, 1.0)  # Deep indigo-blue
    col_ramp.color_ramp.elements[-1].position = 0.14
    col_ramp.color_ramp.elements[-1].color = (0.08, 0.06, 0.24, 1.0)  # Dark blue-violet edge
    nt.links.new(vor.outputs["Distance"], col_ramp.inputs["Fac"])

    nt.links.new(col_ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(alpha_mult.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_layer_galaxy_web(parent: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    layer = make_empty("layer_07_galaxy_web", col, parent)
    galaxy_root = make_empty("MilkyWayRoot", col, layer)

    # Stacked feathered spiral nebula discs for rich volumetric galaxy depth (fast!)
    disc_mat = _make_spiral_galaxy_disc_material("Mat_MilkyWayDisc", strength=2.6)
    for idx, (z_off, scale_xy) in enumerate(((-0.18, 9.2), (0.0, 9.8), (0.18, 8.8))):
        bpy.ops.mesh.primitive_plane_add(size=2.0, location=(0.0, 0.0, z_off))
        disc = bpy.context.active_object
        disc.name = f"MilkyWayNebulaDisc_{idx:02d}"
        disc.scale = (scale_xy, scale_xy, 1.0)
        disc.rotation_euler = (0.0, 0.0, idx * 0.18)
        disc.data.materials.append(disc_mat)
        link_to_collection(disc, col)
        disc.parent = galaxy_root

    # 3D star particle clouds (warm golden bulge + cool blue/violet spiral arms)
    rng = random.Random(2026)
    warm_core_pts: List[Tuple[float, float, float]] = []
    cool_arm_pts: List[Tuple[float, float, float]] = []
    violet_pts: List[Tuple[float, float, float]] = []

    num_arms = 4
    for i in range(2200):
        u = rng.random()
        if u < 0.30:
            r = abs(rng.gauss(0.0, 1.15))
            theta = rng.uniform(0.0, math.tau)
            z = rng.gauss(0.0, 0.28)
            warm_core_pts.append((r * math.cos(theta), r * math.sin(theta), z))
        elif u < 0.80:
            arm = i % num_arms
            r = (rng.random() ** 0.72) * 8.6 + 0.55
            theta = (arm * math.tau / num_arms) + r * 0.58 + rng.gauss(0.0, 0.30 + r * 0.035)
            z = rng.gauss(0.0, 0.16)
            cool_arm_pts.append((r * math.cos(theta), r * math.sin(theta), z))
        else:
            arm = i % num_arms
            r = (rng.random() ** 0.78) * 7.8 + 1.2
            theta = (arm * math.tau / num_arms) + r * 0.58 + rng.gauss(0.0, 0.42)
            z = rng.gauss(0.0, 0.22)
            violet_pts.append((r * math.cos(theta), r * math.sin(theta), z))

    core_obj = bpy.data.objects.new(
        "MilkyWayCoreStars", _create_star_cluster_mesh("MilkyWayCoreStars", warm_core_pts, 0.038)
    )
    core_obj.data.materials.append(_make_emission_material("Mat_GalaxyCore", (1.0, 0.82, 0.50, 1.0), 3.6))
    link_to_collection(core_obj, col)
    core_obj.parent = galaxy_root

    arm_obj = bpy.data.objects.new(
        "MilkyWayArmStars", _create_star_cluster_mesh("MilkyWayArmStars", cool_arm_pts, 0.028)
    )
    arm_obj.data.materials.append(_make_emission_material("Mat_GalaxyArms", (0.58, 0.78, 1.0, 1.0), 2.8))
    link_to_collection(arm_obj, col)
    arm_obj.parent = galaxy_root

    violet_obj = bpy.data.objects.new(
        "MilkyWayVioletStars", _create_star_cluster_mesh("MilkyWayVioletStars", violet_pts, 0.032)
    )
    violet_obj.data.materials.append(_make_emission_material("Mat_GalaxyViolet", (0.72, 0.52, 1.0, 1.0), 2.2))
    link_to_collection(violet_obj, col)
    violet_obj.parent = galaxy_root

    galaxy_root.rotation_euler = (math.radians(32.0), math.radians(-10.0), 0.0)
    galaxy_root.keyframe_insert(data_path="rotation_euler", frame=sec_to_frame(35.0))
    galaxy_root.rotation_euler = (math.radians(40.0), math.radians(-8.0), math.radians(32.0))
    galaxy_root.keyframe_insert(data_path="rotation_euler", frame=TOTAL_FRAMES)

    # Organic Cosmic Web (t=41..45s): soft noise-warped translucent nebula sheets + distant galaxy clusters
    web_root = make_empty("CosmicWebRoot", col, layer)
    web_mat = _make_cosmic_web_sheet_material("Mat_CosmicWebOrganic")
    for idx, (rot_x, rot_y, rot_z, scale_val) in enumerate((
        (0.0, 0.0, 0.0, 26.0),
        (math.radians(24.0), math.radians(14.0), math.radians(38.0), 28.0),
        (math.radians(-18.0), math.radians(-12.0), math.radians(74.0), 25.0),
    )):
        bpy.ops.mesh.primitive_plane_add(size=2.0, location=(0.0, 0.0, 0.0))
        sheet = bpy.context.active_object
        sheet.name = f"CosmicWebSheet_{idx:02d}"
        sheet.scale = (scale_val, scale_val, 1.0)
        sheet.rotation_euler = (rot_x, rot_y, rot_z)
        sheet.data.materials.append(web_mat)
        link_to_collection(sheet, col)
        sheet.parent = web_root

    # Soft distant galaxy cluster speckles (varied positions, zero wireframe lines!)
    cluster_pts: List[Tuple[float, float, float]] = []
    for _ in range(320):
        v = Vector((
            rng.uniform(-24.0, 24.0),
            rng.uniform(-24.0, 24.0),
            rng.uniform(-20.0, 20.0),
        ))
        if v.length < 7.0:
            v = v.normalized() * rng.uniform(7.5, 22.0)
        cluster_pts.append((v.x, v.y, v.z))
    cluster_obj = bpy.data.objects.new(
        "CosmicWebClusters", _create_star_cluster_mesh("CosmicWebClusters", cluster_pts, 0.095)
    )
    cluster_obj.data.materials.append(_make_emission_material("Mat_CosmicClusterDot", (0.94, 0.86, 0.72, 1.0), 2.2))
    link_to_collection(cluster_obj, col)
    cluster_obj.parent = web_root

    keyframe_scale(layer, [
        (35.0, 2.5),
        (37.6, 1.02),
        (40.5, 0.56),
        (43.5, 0.30),
        (45.0, 0.24),
    ])
    keyframe_visibility(layer, 34.8, 45.0)
    return layer


# ---------------------------------------------------------------------------
# Camera with Dynamic Clip Planes & World-Root Rig
# ---------------------------------------------------------------------------

def build_camera_and_root(scene: bpy.types.Scene, col: bpy.types.Collection) -> Tuple[bpy.types.Object, bpy.types.Object]:
    universe_root = make_empty("universe_root", col)

    keyframe_scale(universe_root, [
        (0.0, 1.0),
        (4.0, 0.96),
        (9.0, 0.90),
        (15.0, 0.84),
        (22.0, 0.80),
        (29.0, 0.76),
        (36.0, 0.72),
        (45.0, 0.68),
    ])

    cam_data = bpy.data.cameras.new("MainCamera")
    cam_data.lens = 38.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 150.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = 4.6
    cam_data.dof.aperture_fstop = 1.8

    cam_obj = bpy.data.objects.new("MainCamera", cam_data)
    link_to_collection(cam_obj, col)
    scene.camera = cam_obj

    target = make_empty("CameraTarget", col)
    target.location = (0.0, 0.0, 0.92)
    target.keyframe_insert(data_path="location", frame=sec_to_frame(0.0))
    target.location = (0.0, 0.0, 0.15)
    target.keyframe_insert(data_path="location", frame=sec_to_frame(6.0))
    target.location = (0.0, 0.0, 0.0)
    target.keyframe_insert(data_path="location", frame=sec_to_frame(14.0))
    target.keyframe_insert(data_path="location", frame=TOTAL_FRAMES)

    constraint = cam_obj.constraints.new(type="TRACK_TO")
    constraint.target = target
    constraint.track_axis = "TRACK_NEGATIVE_Z"
    constraint.up_axis = "UP_Y"

    # (sec, loc, fstop, clip_start, clip_end) — dynamic clip planes prevent z-fighting
    cam_keyframes = [
        (0.0, (0.0, -4.3, 1.95), 1.8, 0.05, 120.0),
        (4.0, (0.0, -5.5, 2.55), 2.4, 0.08, 180.0),
        (7.5, (0.0, -10.8, 6.2), 8.0, 0.25, 320.0),
        (11.0, (0.0, -13.0, 7.2), 16.0, 0.4, 500.0),
        (15.5, (0.0, -11.8, 1.8), 16.0, 0.4, 500.0),
        (22.5, (0.0, -14.6, 3.6), 16.0, 0.5, 600.0),
        (29.5, (0.0, -13.2, 4.8), 16.0, 0.5, 600.0),
        (36.5, (0.0, -14.8, 7.2), 16.0, 0.5, 800.0),
        (43.5, (0.0, -18.2, 9.6), 16.0, 0.6, 1200.0),
        (45.0, (0.0, -18.8, 10.0), 16.0, 0.6, 1200.0),
    ]
    for sec, loc, fstop, c_start, c_end in cam_keyframes:
        frame = sec_to_frame(sec)
        cam_obj.location = loc
        cam_obj.keyframe_insert(data_path="location", frame=frame)
        cam_data.dof.aperture_fstop = fstop
        cam_data.dof.keyframe_insert(data_path="aperture_fstop", frame=frame)
        cam_data.clip_start = c_start
        cam_data.clip_end = c_end
        cam_data.keyframe_insert(data_path="clip_start", frame=frame)
        cam_data.keyframe_insert(data_path="clip_end", frame=frame)

    if cam_obj.animation_data and cam_obj.animation_data.action:
        set_bezier_auto(cam_obj.animation_data.action)

    return universe_root, cam_obj


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def build_scene(textures_dir: Path, output_blend: Optional[Path] = None, samples: int = 32) -> None:
    clear_scene()
    scene = bpy.context.scene
    configure_render_settings(scene, samples=samples)
    configure_compositor(scene)
    configure_world(scene)

    main_col = make_collection("CosmicScaleHQ")
    universe_root, _ = build_camera_and_root(scene, main_col)

    build_layer_marble(universe_root, make_collection("01_Marble", main_col))
    build_layer_city(universe_root, make_collection("02_City", main_col))
    build_layer_atmosphere(universe_root, make_collection("03_Atmosphere", main_col))
    build_layer_earth(universe_root, make_collection("04_Earth", main_col), textures_dir)
    build_layer_sun(universe_root, make_collection("05_Sun", main_col), textures_dir)
    build_layer_solar_system(universe_root, make_collection("06_SolarSystem", main_col))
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

    parser = argparse.ArgumentParser(description="Build semi-photorealistic Cosmic Scale HQ 9:16 Blender scene.")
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
        default=32,
        help="EEVEE Next render samples (default: 32 for fast Kaggle preview).",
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
