# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import bpy
import runpy

p=runpy.run_path(str(Path(__file__).resolve().parents[1] / 'uv_pbr_pipeline' / 'prepare.py'))
prepare=p['prepare_copy']
bpy.ops.mesh.primitive_cube_add()
o=bpy.context.object
m=o.data
m.uv_layers[0].name='Authored'
aux=m.uv_layers.new(name='Aux')
m.uv_layers.active=m.uv_layers['Authored']
m.uv_layers['Authored'].active_render=True
o.shape_key_add(name='Basis')
shape=o.shape_key_add(name='TestMove')
shape.data[0].co.z+=.125
shape.value=.25
o.active_shape_key_index=1
vg=o.vertex_groups.new(name='TestGroup')
vg.add([0],.75,'REPLACE')
arm=bpy.data.armatures.new('TestRig')
rig=bpy.data.objects.new('TestRig',arm)
bpy.context.scene.collection.objects.link(rig)
mod=o.modifiers.new('Skin','ARMATURE');mod.object=rig
for e in m.edges:e.use_seam=True
def uv_snapshot(mesh):
 return tuple((l.name,l.active_render,tuple(tuple(x.vector) for x in l.uv)) for l in mesh.uv_layers)
snap=uv_snapshot(m)
c=prepare(bpy.context,'CHARACTER','SEAMS',.01)
assert c.data!=m and c.data.shape_keys!=m.shape_keys
assert c.modifiers[0].object==rig and abs(c.vertex_groups[0].weight(0)-.75)<.0001
assert abs(c.data.shape_keys.key_blocks['TestMove'].data[0].co.z-shape.data[0].co.z)<.0001
assert c.data.shape_keys.key_blocks['TestMove'].value==shape.value
assert o.active_shape_key_index==c.active_shape_key_index==1
assert c.data.uv_layers.active.name=='UV_GAME'
assert c.data.uv_layers['Authored'].active_render
assert uv_snapshot(c.data)[:2]==snap==uv_snapshot(m)
assert c['uvpbr_source_uv']=='Authored'
assert c['uvpbr_status']=='UV_PREPARED_NOT_BAKED'
num=len(bpy.data.objects)
try:prepare(bpy.context,'CHARACTER','REPACK',.01)
except ValueError as e:assert 'source UV layer' in str(e),str(e)
else:raise AssertionError('prepared input should reject')
assert len(bpy.data.objects)==num and bpy.context.object==c
c.select_set(False);o.select_set(True);rig.select_set(True)
bpy.context.view_layer.objects.active=o
f=o.data.attributes.new('UV_PROTECT','BOOLEAN','FACE')
for flag in f.data:flag.value=True
try:prepare(bpy.context,'CHARACTER','SEAMS',.01)
except ValueError as e:assert 'UV_PROTECT' in str(e)
else:raise AssertionError('protected cut must reject')
assert len(bpy.data.objects)==num and bpy.context.object==o and rig.select_get()
f.data[0].value=False
for v in o.data.uv_layers['Authored'].uv:v.vector=(.25,.25)
try:prepare(bpy.context,'PROP','REPACK',.01)
except ValueError as e:assert 'degenerate triangle' in str(e)
else:raise AssertionError('degenerate UV must reject')
assert len(bpy.data.objects)==num and bpy.context.object==o and rig.select_get()
print('UV_PREPARE_OK: shape keys, rig, weights, original UV lanes, unbaked status, early and late rollback')
