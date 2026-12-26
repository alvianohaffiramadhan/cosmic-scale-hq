"""Reusable proven visual presets for Blender 4.2 (EEVEE Next) cosmic & macro scenes.

Extracted from the verified QC renders of Cosmic Scale HQ so future projects
can import these exact color-management, compositor, and lighting parameters.
"""

from __future__ import annotations

from typing import Any, Dict

# Color management (AgX Medium High Contrast, balanced highlights)
AGX_CONFIG: Dict[str, Any] = {
    "view_transform": "AgX",
    "look": "AgX - Medium High Contrast",
    "look_fallbacks": ("AgX - High Contrast", "None"),
    "exposure": -0.18,
    "gamma": 1.0,
}

# Blender 4.2 EEVEE Next safe render settings (no deprecated use_bloom / use_gtao)
EEVEE_NEXT_CONFIG: Dict[str, Any] = {
    "engine": "BLENDER_EEVEE_NEXT",
    "taa_render_samples": 32,
    "taa_samples": 16,
    "use_raytracing": True,
    "use_shadows": True,
    "volumetric_tile_size": "8",
    "volumetric_samples": 16,
    "use_volumetric_lights": False,
}

# Compositor Glare (Fog Glow) replacing legacy EEVEE Bloom
COMPOSITOR_GLARE_CONFIG: Dict[str, Any] = {
    "glare_type": "FOG_GLOW",
    "quality": "MEDIUM",
    "threshold": 1.15,
    "size": 7,
    "mix": -0.35,
}

# Studio macro lighting rig verified on HeroGlassMarble (t=02s)
MARBLE_STUDIO_LIGHTS: Dict[str, Dict[str, Any]] = {
    "key": {
        "name": "MarbleKeyLight",
        "type": "AREA",
        "shape": "RECTANGLE",
        "size": 2.6,
        "size_y": 4.2,
        "energy": 260.0,
        "color": (1.0, 0.90, 0.76),
        "location": (3.8, -2.5, 3.2),
        "rotation_deg": (56.0, 0.0, 52.0),
    },
    "rim": {
        "name": "MarbleRimLight",
        "type": "AREA",
        "shape": "RECTANGLE",
        "size": 1.8,
        "size_y": 4.8,
        "energy": 190.0,
        "color": (0.58, 0.80, 1.0),
        "location": (-3.6, 2.8, 2.6),
        "rotation_deg": (-48.0, 0.0, -128.0),
    },
    "fill": {
        "name": "MarbleFillLight",
        "type": "AREA",
        "size": 6.0,
        "energy": 55.0,
        "color": (0.72, 0.82, 1.0),
        "location": (-2.2, -3.4, 4.8),
        "rotation_deg": (32.0, 0.0, -28.0),
    },
}

MARBLE_MATERIAL_CONFIG: Dict[str, Any] = {
    "base_color": (0.89, 0.94, 1.0, 1.0),
    "transmission_weight": 1.0,
    "ior": 1.52,
    "coat_weight": 0.85,
    "coat_roughness": 0.015,
    "roughness_range": (0.012, 0.042),
    "micro_bump_strength": 0.035,
    "micro_bump_distance": 0.005,
    "dof_fstop_macro": 1.8,
}

# 3/4 front-side Sun lighting verified on Earth (t=18s)
EARTH_LIGHTING_CONFIG: Dict[str, Any] = {
    "sun_direction": (0.68, -0.66, 0.32),  # Normalize before use; camera sits at -Y looking +Y
    "sun_energy": 4.2,
    "sun_color": (1.0, 0.96, 0.90),
    "subtle_fill_energy": 18.0,
    "subtle_fill_size": 12.0,
    "subtle_fill_color": (0.45, 0.65, 1.0),
    "subtle_fill_location": (-8.0, -5.0, -2.0),
    "atmosphere_color": (0.20, 0.58, 1.0, 1.0),
    "atmosphere_strength": 2.2,
    "atmosphere_blend_weight": 0.25,
    "ocean_roughness": 0.24,
    "land_roughness": 0.78,
}

# Refined dark architectural glass city shader (t=06s)
CITY_GLASS_CONFIG: Dict[str, Any] = {
    "base_color": (0.012, 0.020, 0.036, 1.0),
    "mullion_scale": 34.0,
    "mullion_mortar_size": 0.04,
    "voronoi_window_scale": 68.0,
    "emission_strength": 1.15,
    "ground_street_scale": 28.0,
    "ground_mortar_size": 0.025,
    "ground_emission_strength": 0.55,
}

# Refined delicate cosmic web Voronoi filament shader (t=40s-44s)
COSMIC_WEB_CONFIG: Dict[str, Any] = {
    "emission_strength": 0.55,
    "filament_peak_opacity": 0.20,
    "filament_crest_width": 0.11,
    "core_warm_color": (0.76, 0.62, 0.42, 1.0),
    "mid_indigo_color": (0.14, 0.24, 0.56, 1.0),
    "edge_violet_color": (0.08, 0.06, 0.24, 1.0),
}


def apply_agx_color_management(scene: Any) -> None:
    """Apply the verified AgX Medium High Contrast look to a Blender scene."""
    view_settings = scene.view_settings
    try:
        view_settings.view_transform = AGX_CONFIG["view_transform"]
    except Exception:
        pass
    for look_name in (AGX_CONFIG["look"], *AGX_CONFIG["look_fallbacks"]):
        try:
            view_settings.look = look_name
            break
        except Exception:
            continue
    view_settings.exposure = AGX_CONFIG["exposure"]
    view_settings.gamma = AGX_CONFIG["gamma"]


def apply_compositor_fog_glow(scene: Any) -> None:
    """Configure Compositor Glare (FOG_GLOW) for Blender 4.2 EEVEE Next."""
    scene.use_nodes = True
    nt = getattr(scene, "node_tree", None)
    if nt is None:
        return
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    glare = nt.nodes.new("CompositorNodeGlare")
    comp = nt.nodes.new("CompositorNodeComposite")
    for attr, val in COMPOSITOR_GLARE_CONFIG.items():
        if hasattr(glare, attr):
            try:
                setattr(glare, attr, val)
            except Exception:
                pass
    nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
    nt.links.new(glare.outputs["Image"], comp.inputs["Image"])
