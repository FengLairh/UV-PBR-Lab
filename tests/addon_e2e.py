# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs installed add-on API and subprocess workers inside an isolated Blender."""
import bpy, sys, json, os, hashlib
from pathlib import Path
zipfile, reference, root_s=sys.argv[sys.argv.index('--')+1:]
root=Path(root_s);root.mkdir(exist_ok=True,parents=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_install(filepath=zipfile,overwrite=True)
assert bpy.ops.preferences.addon_enable(module='uv_pbr_pipeline')=={'FINISHED'}
import uv_pbr_pipeline as addon
assert bpy.types.Scene.uvpbr_settings and hasattr(bpy.types,'UVPBR_PT_panel')
s=bpy.context.scene.uvpbr_settings
s.output_root=str(root);s.atlas='256';s.padding=4;s.glb_file=reference;s.glb_mode='RECHART'
def job(task,expected=True):
    d,proc=addon.configure_job(bpy.context,task)
    proc.wait(timeout=180)
    ok=addon.finish_job(bpy.context,task,d,proc)
    assert ok==expected,(task,s.status,(d/'errors.log').read_text())
    assert not (d/'input-temporary.blend').exists()
    return d
audit_job=job('IMPORT')
result=audit_job/'output'
assert (result/'game.glb').exists() and json.loads((result/'result.json').read_text())['uv_state']=='no_overlap_above_tolerance'
ref_hash=hashlib.sha256(Path(reference).read_bytes()).hexdigest()
bpy.ops.import_scene.gltf(filepath=reference)
o=bpy.context.object
data=o.data
old=[tuple(x.vector) for x in data.uv_layers.active.uv];oldm=o.data.materials[0]
s.prep_mode='REPACK'
assert bpy.ops.uvpbr.prepare()=={'FINISHED'}
assert bpy.context.object!=o and len(bpy.context.object.data.uv_layers)==2
assert o.data==data and data.materials[0]==oldm and [tuple(x.vector) for x in data.uv_layers.active.uv]==old
prepared=bpy.context.object
aud=job('AUDIT')
assert json.loads((aud/'uv_audit.json').read_text())['outside_tile']==0
s.alpha_mode='MASK'
b=job('BAKE')
assert all((b/'output'/n).is_file() for n in ('game.glb','base_color.png','normal.png','orm.png','emissive.png','result.json','uv_audit.json'))
assert hashlib.sha256(Path(reference).read_bytes()).hexdigest()==ref_hash
assert json.loads((b/'output'/'uv_audit.json').read_text())['overlap_triangle_pairs']==0
# Tiled policy is diagnostic. Skip exact all-stack checks deliberately.
s.audit_profile='TILED';d=job('AUDIT');assert not json.loads((d/'uv_audit.json').read_text())['overlap_evaluated']
# Scene ownership and user-material identity preserved.
assert prepared.data.materials[0]==oldm and bpy.context.object==prepared
# Native character rest material route. The original and the prepared copy retain their rig/key.
bpy.context.view_layer.objects.active=o
bpy.ops.object.select_all(action='DESELECT');o.select_set(True)
bones=bpy.data.armatures.new('TestRigData')
rig=bpy.data.objects.new('TestRig',bones);bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active=rig;rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT');bone=bones.edit_bones.new('test');bone.head=(0,0,0);bone.tail=(0,0,1);bpy.ops.object.mode_set(mode='OBJECT')
rig.select_set(False);bpy.context.view_layer.objects.active=o;o.select_set(True)
weights=o.vertex_groups.new(name='test');weights.add(list(range(len(o.data.vertices))),1,'REPLACE')
mod=o.modifiers.new('Rig','ARMATURE');mod.object=rig
o.shape_key_add(name='Basis')
shape=o.shape_key_add(name='TestPose');shape.data[0].co.x+=.1;shape.value=.25
s.asset_profile='CHARACTER'
assert bpy.ops.uvpbr.prepare()=={'FINISHED'}
c=bpy.context.object
s.audit_profile='UNIQUE'
ch=job('BAKE');cr=json.loads((ch/'output'/'result.json').read_text())
assert cr['material_carrier'] and (ch/'output'/'material_carrier.glb').exists() and not (ch/'output'/'game.glb').exists()
assert bpy.ops.uvpbr.apply_carrier()=={'FINISHED'}
r=bpy.context.object
assert r!=c and r.data.materials[0]!=oldm and c.data.materials[0]==oldm
assert r.modifiers[0].object==rig and len(r.vertex_groups)==1 and r.vertex_groups['test'].weight(0)==1
assert abs(r.data.shape_keys.key_blocks['TestPose'].value-.25)<1e-6
assert r.data.uv_layers['UV_GAME'].active_render and o.data.uv_layers.active.name!='UV_GAME'
assert not c.data.uv_layers['UV_GAME'].active_render
bpy.ops.preferences.addon_disable(module='uv_pbr_pipeline')
assert not hasattr(bpy.types.Scene,'uvpbr_settings')
report={'blender':bpy.app.version_string,'installed_zip':True,'registered_panel':True,'static_file_process':True,
        'character_rest_carrier':True,'character_rig_keys_retained':True,'approved_static_bake':True,'untouched_source':True,'uv_overlap_audit':True,'source_alpha':s.alpha_mode if False else 'MASK',
        'result_paths':[str(b),str(audit_job)],'desktop_visual_clickthrough':False}
(root/'e2e_report.json').write_text(json.dumps(report,indent=2))
print('UVPBR_E2E_OK')
