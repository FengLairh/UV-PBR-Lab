# SPDX-License-Identifier: GPL-3.0-or-later
"""Non-destructive same-topology Blender UV preparation (no texture baking)."""
from collections import defaultdict
from math import floor, isfinite

import bpy


def _enum(value, accepted, label):
    value = str(value).replace("-", "_").upper()
    try:
        return accepted[value]
    except KeyError:
        raise ValueError(f"Unsupported {label}: {value}") from None


def _approved_seams(mesh):
    seams = {tuple(sorted(e.vertices)) for e in mesh.edges if e.use_seam}
    if not seams:
        raise ValueError("No approved seams. Mark seams on the input mesh first, or choose Repack.")
    protected = mesh.attributes.get("UV_PROTECT")
    if protected is None:
        return
    if protected.domain != 'FACE' or protected.data_type != 'BOOLEAN':
        raise ValueError("UV_PROTECT must be a Boolean face attribute.")
    counts = defaultdict(int)
    for face, flag in zip(mesh.polygons, protected.data):
        if flag.value:
            for key in face.edge_keys:
                counts[tuple(sorted(key))] += 1
    conflicts = sum(counts[key] >= 2 for key in seams)
    if conflicts:
        raise ValueError(
            f"{conflicts} approved seam(s) run through the interior of UV_PROTECT. "
            "Move them to an unprotected edge or the region boundary."
        )


def _operator(op, **kwargs):
    if 'FINISHED' not in op(**kwargs):
        raise RuntimeError(f"Blender operator {op.idname()} did not finish.")


def _tile_zero(data, layer):
    """Accept one packed tile only; normalize an active UDIM tile offset."""
    coords = layer.uv
    bounds = [[min(p.vector[i] for p in coords), max(p.vector[i] for p in coords)] for i in (0, 1)]
    if any(not isfinite(x) for p in coords for x in p.vector):
        raise ValueError("UVs contain non-finite coordinates.")
    eps = 1e-6
    shift = []
    for low, high in bounds:
        tile = floor(low + eps)
        if low < tile - eps or high > tile + 1 + eps:
            raise ValueError(f"UV packing crossed tile boundaries (range {low:.6g}..{high:.6g}).")
        shift.append(tile)
    if shift[0] or shift[1]:
        for p in coords:
            p.vector = p.vector.x - shift[0], p.vector.y - shift[1]
    data.calc_loop_triangles()
    for tri in data.loop_triangles:
        a, b, c = (coords[i].vector for i in tri.loops)
        if abs((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)) <= 2e-12:
            raise ValueError(
                "Prepared UVs include a degenerate triangle. "
                "Review geometry, seams or the old UV; no copy was kept."
            )


def prepare_copy(context, profile, mode, margin_fraction):
    """Duplicate the active mesh, then repack/re-unwrap a *new* UV layer.

    profiles: PROP or CHARACTER; CHARACTER disallows any topology/mesh
    operations (this function does no topology work on either profile).
    modes: REPACK or SEAMS; RECHART is an alias for approved-seam unwrap only.
    margin_fraction: relative atlas margin [0, .25), not a mip guarantee.
    Selects the copy on success. Restores prior selection on error.
    """
    profile = _enum(profile, {
        'PROP': 'PROP', 'STATIC': 'PROP', 'SCENE_PROP': 'PROP',
        'CHARACTER': 'CHARACTER', 'CHAR': 'CHARACTER', 'SKINNED': 'CHARACTER',
    }, 'profile')
    mode = _enum(mode, {
        'REPACK': 'REPACK',
        'SEAMS': 'SEAMS', 'SEAM': 'SEAMS', 'RECHART': 'SEAMS',
        'UNWRAP': 'SEAMS', 'APPROVED_SEAMS': 'SEAMS',
    }, 'mode')
    margin = float(margin_fraction)
    if not 0 <= margin < 0.25:
        raise ValueError("Atlas margin must be a fraction from 0 to less than 0.25.")
    source = context.view_layer.objects.active
    if context.mode != 'OBJECT' or source is None or source.type != 'MESH':
        raise ValueError("Select an active mesh in Object Mode.")
    if not source.data.polygons:
        raise ValueError("The source has no faces.")
    original_uv = source.data.uv_layers.active
    if original_uv is None:
        raise ValueError("Select the source material UV layer before preparing a copy.")
    uv_name = original_uv.name
    if uv_name == 'UV_GAME' or uv_name.startswith('UV_GAME.'):
        raise ValueError("Select an original/source UV layer, not a UV_GAME layer.")
    if mode == 'SEAMS':
        _approved_seams(source.data)

    view = context.view_layer
    settings = context.scene.tool_settings
    sync_was_on = settings.use_uv_select_sync
    select_mode = tuple(settings.mesh_select_mode)
    old_selected = list(context.selected_objects)
    candidate = mesh = None
    try:
        candidate = source.copy()
        mesh = source.data.copy()
        candidate.data = mesh
        candidate.name = f"{source.name}_UVprep"
        if source.data.shape_keys is not None and mesh.shape_keys == source.data.shape_keys:
            raise RuntimeError("Blender did not make an independent copy of the shape keys.")
        # Scene master collection is visible in this view layer and not read-only.
        context.scene.collection.objects.link(candidate)
        candidate.hide_viewport = False
        candidate.hide_select = False
        candidate.hide_set(False)
        for obj in old_selected:
            obj.select_set(False)
        candidate.select_set(True)
        view.objects.active = candidate

        dest = mesh.uv_layers.new(name='UV_GAME', do_init=True)
        if dest is None:
            raise ValueError("Cannot add UV_GAME, possibly because the UV layer limit was reached.")
        # Explicit source copy: never guess which existing layer do_init copied.
        src = mesh.uv_layers[uv_name]
        coords = [0.0] * (len(src.uv) * 2)
        src.uv.foreach_get('vector', coords)
        if not all(isfinite(x) for x in coords):
            raise ValueError("The selected source UV layer has non-finite coordinates.")
        dest.uv.foreach_set('vector', coords)
        uv_target = dest.name
        mesh.uv_layers.active = dest
        # Keep active_render on the original. Existing material nodes that read
        # implicit UVs therefore still use their original texture mapping.
        # Parameterize the bind/basis shape, not an actively edited facial
        # expression. Restore the copied object's authored preview selection.
        shape_index = candidate.active_shape_key_index
        if mesh.shape_keys is not None:
            candidate.active_shape_key_index = 0
        settings.use_uv_select_sync = True
        settings.mesh_select_mode = (False, False, True)
        _operator(bpy.ops.object.mode_set, mode='EDIT')
        _operator(bpy.ops.mesh.reveal, select=True)
        _operator(bpy.ops.mesh.select_all, action='SELECT')
        if mode == 'SEAMS':
            _operator(bpy.ops.uv.unwrap, method='ANGLE_BASED', correct_aspect=False,
                      margin_method='FRACTION', margin=margin)
        _operator(bpy.ops.uv.average_islands_scale)
        _operator(bpy.ops.uv.pack_islands, udim_source='ACTIVE_UDIM', rotate=True, pin=False,
                  margin_method='FRACTION', margin=margin)
        _operator(bpy.ops.object.mode_set, mode='OBJECT')
        _tile_zero(mesh, mesh.uv_layers[uv_target])
        if mesh.shape_keys is not None:
            candidate.active_shape_key_index = shape_index

        candidate["uvpbr_source_uv"] = uv_name
        candidate["uvpbr_prepared_uv"] = uv_target
        candidate["uvpbr_profile"] = profile
        candidate["uvpbr_prepare_mode"] = mode
        candidate["uvpbr_status"] = "UV_PREPARED_NOT_BAKED"
        return candidate
    except BaseException:
        try:
            if candidate is not None and view.objects.active == candidate and candidate.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
        finally:
            if candidate is not None:
                bpy.data.objects.remove(candidate, do_unlink=True)
            if mesh is not None and not mesh.users:
                bpy.data.meshes.remove(mesh)
            for obj in old_selected:
                obj.select_set(True)
            view.objects.active = source
        raise
    finally:
        settings.mesh_select_mode = select_mode
        settings.use_uv_select_sync = sync_was_on
