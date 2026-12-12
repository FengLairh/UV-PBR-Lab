# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender headless UV + PBR migration. See README for the supported input contract."""
import argparse, bpy, json, math, sys, hashlib, os, re
from pathlib import Path
import numpy as np
from mathutils import Vector

p=argparse.ArgumentParser()
p.add_argument('--input', type=Path)
p.add_argument('--approved-blend', type=Path, help='Temporary library from the add-on; use artist-approved UV_GAME')
p.add_argument('--approved-object')
p.add_argument('--material-carrier',action='store_true')
p.add_argument('--fixture', action='store_true')
p.add_argument('--out', type=Path, required=True)
p.add_argument('--size', type=int, default=1024, choices=[256,512,1024,2048,4096])
p.add_argument('--padding', type=int, default=8)
p.add_argument('--decimate-to',type=int,help='Experimental static proxy; use --mode rechart')
p.add_argument('--voxel-relative',type=float,default=0,help='Experimental: reconstruct noisy static solid proxy before decimation')
p.add_argument('--weld-relative',type=float,default=0,help='Experimental proxy-only merge distance relative to longest local axis')
p.add_argument('--chart-angle',type=float,default=62,help='Smart Project angle in degrees (1 to 89)')
p.add_argument('--merge-vertices',action='store_true',help='Opt-in glTF import vertex merging; can change connectivity')
p.add_argument('--ray-near',type=float,default=.004,help='Cage extrusion as longest world-space dimension fraction')
p.add_argument('--ray-limit',type=float,default=.025,help='Max ray distance as longest world-space dimension fraction')
p.add_argument('--chart-method',choices=['smart','six_axis'],default='smart')
p.add_argument('--mode', choices=['repack','rechart','approved'],default='repack')
a=p.parse_args(sys.argv[sys.argv.index('--')+1:])
assert sum(map(bool,(a.input,a.fixture,a.approved_blend)))==1, 'Specify exactly one input mode'
assert bool(a.approved_blend)==(a.mode=='approved')
assert not a.material_carrier or a.approved_blend
assert 2<=a.padding<=a.size//16
assert not a.voxel_relative or (a.decimate_to and 0<a.voxel_relative<=.02 and not a.weld_relative)
assert 1<=a.chart_angle<=89 and (a.weld_relative==0 or (a.decimate_to and 0<a.weld_relative<=.001))
assert not a.decimate_to or (a.input and a.mode=='rechart' and a.decimate_to>=500 and 0<a.ray_near<a.ray_limit<=.25)
a.out.mkdir(parents=True,exist_ok=True)
assert not any(a.out.iterdir()), 'Output folder must be empty'
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=4
scene.view_settings.view_transform='Standard'
OLD='UV_SOURCE';NEW='UV_GAME'

def image(name,size=a.size,linear=True):
    i=bpy.data.images.new(name,width=size,height=size,alpha=True,float_buffer=True)
    i.colorspace_settings.name='Non-Color' if linear else 'Linear Rec.709'
    return i

def mat(name):
    m=bpy.data.materials.new(name);m.use_nodes=True
    return m,m.node_tree,m.node_tree.nodes.get('Principled BSDF')

def pixels(i):
    v=np.empty(i.size[0]*i.size[1]*4,dtype=np.float32);i.pixels.foreach_get(v)
    return v.reshape((-1,4))

def save(i,name,colors=False):
    # Save explicit display-encoded color to integer PNG; data stays linear.
    f=pixels(i).copy();f=np.clip(f,0,1)
    if colors:
        x=f[:,:3].copy(); f[:,:3]=np.where(x<=.0031308,x*12.92,1.055*np.power(x,1/2.4)-.055)
    j=bpy.data.images.new(name+'-png',width=i.size[0],height=i.size[1],alpha=True)
    j.colorspace_settings.name='Non-Color'
    j.pixels.foreach_set(f.ravel());j.file_format='PNG';j.filepath_raw=str(a.out/(name+'.png'))
    j.save();bpy.data.images.remove(j)
    k=bpy.data.images.load(str(a.out/(name+'.png')),check_existing=False)
    k.colorspace_settings.name='sRGB' if colors else 'Non-Color'
    k.pack()
    return k

def rgba(name,r,g,b,alpha):
    i=image(name); f=np.column_stack([r,g,b,alpha]).astype(np.float32);i.pixels.foreach_set(f.ravel());return i

def uvnode(t,name):
    n=t.nodes.new('ShaderNodeUVMap');n.uv_map=name;return n

def tex(t,i,uv):
    n=t.nodes.new('ShaderNodeTexImage');n.image=i;t.links.new(uv.outputs[0],n.inputs[0]);return n

def occ(t):
    return next((n.inputs.get('Occlusion') for n in t.nodes if n.type=='GROUP' and n.node_tree and n.node_tree.name.startswith('glTF Material Output') and n.inputs.get('Occlusion') is not None),None)

def fixture():
    bpy.ops.mesh.primitive_cube_add(size=2)
    o=bpy.context.object;o.name='SyntheticCube'
    bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.subdivide(number_cuts=1);bpy.ops.object.mode_set(mode='OBJECT')
    m=o.data;layer=m.uv_layers[0];layer.name=OLD
    # Keep intentionally small uneven, rotated UV islands in separate atlas cells.
    for f in m.polygons:
        c=f.index;u=.018+c%6/6;v=.025+c//6/4;w=.073+.009*(c%5);h=.11+.013*(c%7)
        for k,l in enumerate(f.loop_indices):
            layer.data[l].uv=((u,v),(u+w,v),(u+w,v+h),(u,v+h))[(k+c)%4]
    sm,t,b=mat('source_fixture')
    o.data.materials.append(sm);uv=uvnode(t,OLD)
    n=128;x,y=np.meshgrid((np.arange(n)+.5)/n,(np.arange(n)+.5)/n)
    def src(name,fn):
        i=image(name,n,linear=True);vals=np.stack(fn(x,y),axis=-1).astype(np.float32);i.pixels.foreach_set(vals.ravel());return tex(t,i,uv)
    one=np.ones_like(x);zero=one*0
    for label,fn in {
      'Base Color':lambda x,y:(.1+.7*x,.15+.55*y,.25+0*x,one),
      'Metallic':lambda x,y:(.11+.74*x,)*3+(one,),
      'Roughness':lambda x,y:(.16+.65*y,)*3+(one,),
      'Alpha':lambda x,y:(.33+.58*x,)*3+(one,),
      'Emission Color':lambda x,y:(.07+.25*x,.08+.2*y,zero,one),
    }.items():
        t.links.new(src(label,fn).outputs['Color'],b.inputs[label])
    b.inputs['Emission Strength'].default_value=.5
    nm=t.nodes.new('ShaderNodeNormalMap');nm.uv_map=OLD
    t.links.new(src('normal',lambda x,y:(.66*one,.59*one,.965*one,one)).outputs['Color'],nm.inputs['Color'])
    t.links.new(nm.outputs[0],b.inputs['Normal'])
    add_ao(t,src('occlusion',lambda x,y:(.22+.63*y,)*3+(one,)).outputs['Color'])
    return o

def add_ao(t,s):
    g=bpy.data.node_groups.get('glTF Material Output')
    if not g:
        g=bpy.data.node_groups.new('glTF Material Output','ShaderNodeTree')
        g.interface.new_socket(name='Occlusion',in_out='INPUT',socket_type='NodeSocketFloat')
    n=t.nodes.new('ShaderNodeGroup');n.node_tree=g;t.links.new(s,n.inputs['Occlusion'])

if a.fixture: o=fixture(); mode='MASK'
elif a.approved_blend:
    with bpy.data.libraries.load(str(a.approved_blend),link=False) as (src,dst):
        assert a.approved_object in src.objects, 'Prepared object not found'
        dst.objects=[a.approved_object]
    o=dst.objects[0];scene.collection.objects.link(o)
    assert o.type=='MESH' and not o.parent and not o.modifiers and not o.data.shape_keys, 'Approved PBR mode accepts static objects only'
    assert len(o.data.materials)==1 and o.data.materials[0] is not None, 'Exactly one material required'
    old_name=o.get('uvpbr_source_uv','')
    assert old_name and old_name!=NEW and o.data.uv_layers.get(old_name) and o.data.uv_layers.get(NEW), 'Prepare the object first'
    old_material=o.data.materials[0]
    assert old_material.use_nodes, 'Use a Principled node material'
    mode=o.get('uvpbr_alpha_mode','OPAQUE')
    assert mode in {'MASK','OPAQUE','BLEND'}
    glmat={'alphaMode':mode,'alphaCutoff':float(o.get('uvpbr_alpha_cutoff',.5)),'doubleSided':not old_material.use_backface_culling}
    data=a.approved_blend.read_bytes()
else:
    assert a.input.suffix.lower()=='.glb', 'Only static metallic-roughness GLB input supported'
    data=a.input.read_bytes()
    assert data[:4]==b'glTF' and data[4:8]==b'\x02\x00\x00\x00', 'Invalid GLB2'
    size=int.from_bytes(data[12:16],'little');j=json.loads(data[20:20+size])
    assert not j.get('extensionsUsed') and not j.get('animations') and not j.get('skins'), 'Extensions, rigs, animation not supported'
    assert sum(len(x.get('primitives',[])) for x in j['meshes'])==1,'One static mesh/primitive only'
    prim=j['meshes'][0]['primitives'][0]
    assert prim.get('mode',4)==4 and not prim.get('targets') and set(prim['attributes']) <= {'POSITION','NORMAL','TANGENT','TEXCOORD_0'},'Requires plain triangle mesh and only TEXCOORD_0; no vertex colors/morphs'
    assert 'TEXCOORD_0' in prim['attributes'],'No source UV'
    assert len(j.get('materials',[]))==1 and prim.get('material')==0,'One explicit material required'
    glmat=j['materials'][0]; mode=glmat.get('alphaMode','OPAQUE')
    assert glmat.get('occlusionTexture',{}).get('strength',1)==1, 'Non-default AO strength unsupported in v0.1'
    assert mode in {'MASK','OPAQUE','BLEND'}
    bpy.ops.import_scene.gltf(filepath=str(a.input),merge_vertices=a.merge_vertices)
    meshes=[ob for ob in scene.objects if ob.type=='MESH'];assert len(meshes)==1
    o=meshes[0];assert o.parent is None and not o.modifiers, 'Hierarchy/modifiers unsupported'
source=o;mesh=o.data
mesh.calc_loop_triangles(); source_triangles=len(mesh.loop_triangles)
assert source_triangles<=3000000,'Input exceeds preview worker safety limit'
if not a.approved_blend: assert len(mesh.uv_layers)==1
if a.approved_blend:
    assert not mesh.uv_layers.get(OLD) or old_name==OLD,'UV_SOURCE name is reserved'
    mesh.uv_layers[old_name].name=OLD
else: mesh.uv_layers[0].name=OLD
sm=mesh.materials[0];t=sm.node_tree;b=next(n for n in t.nodes if n.type=='BSDF_PRINCIPLED')
output=next(n for n in t.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output)
assert output.inputs['Surface'].links and output.inputs['Surface'].links[0].from_node==b,'Unsupported source shader'
if a.approved_blend:
    allowed={'OUTPUT_MATERIAL','BSDF_PRINCIPLED','UVMAP','TEX_IMAGE','NORMAL_MAP','SEPARATE_COLOR','RGB','VALUE','MATH','MIX_RGB','GROUP','FRAME'}
    assert all(n.type in allowed for n in t.nodes),'Approved bake supports simple UV texture/Principled graphs only'
    assert all(n.type!='GROUP' or (n.node_tree and n.node_tree.name.startswith('glTF Material Output')) for n in t.nodes),'Unsupported custom shader group'
    assert all(n.type!='UVMAP' or n.uv_map in ('',old_name) for n in t.nodes),'Material must only sample the original UV set'
    for prop,default in [('Transmission Weight',0),('Coat Weight',0),('Sheen Weight',0),('Subsurface Weight',0),('Anisotropic',0)]:
        sock=b.inputs.get(prop)
        assert not sock or (not sock.is_linked and abs(sock.default_value-default)<1e-6),f'Unsupported PBR extension channel: {prop}'
# Blender's glTF importer often wraps raw MASK alpha as 1 - less_than(alpha, cutoff).
# Unwrap only this recognized presentation pattern before resampling, not arbitrary shader math.
if mode=='MASK' and b.inputs['Alpha'].is_linked:
    gate=b.inputs['Alpha'].links[0].from_node
    if gate.type=='MATH' and gate.operation=='SUBTRACT' and not gate.inputs[0].is_linked and abs(gate.inputs[0].default_value-1)<1e-6 and gate.inputs[1].is_linked:
        lt=gate.inputs[1].links[0].from_node
        if lt.type=='MATH' and lt.operation=='LESS_THAN' and lt.inputs[0].is_linked and not lt.inputs[1].is_linked and abs(lt.inputs[1].default_value-(.5 if a.fixture else glmat.get('alphaCutoff',.5)))<1e-6:
            t.links.new(lt.inputs[0].links[0].from_socket,b.inputs['Alpha'])
srcuv=uvnode(t,OLD)
for n in list(t.nodes):
    if n.type=='TEX_IMAGE':
        if a.approved_blend:
            assert n.image and n.image.source in {'FILE','GENERATED'},'Only packed, generated or existing static image textures supported'
            if n.image.source=='FILE' and not n.image.packed_file:
                raw=bpy.path.abspath(n.image.filepath,library=n.image.library)
                assert os.path.isfile(raw),f'Missing source texture: {n.image.name}'
        if not n.inputs['Vector'].is_linked:t.links.new(srcuv.outputs[0],n.inputs['Vector'])
    if a.approved_blend and n.type=='UVMAP' and n.uv_map in ('',old_name):n.uv_map=OLD
    if n.type=='NORMAL_MAP':
        assert n.space=='TANGENT';n.uv_map=OLD
bpy.ops.object.select_all(action='DESELECT')
o.select_set(True);bpy.context.view_layer.objects.active=o
target_tree=t
if a.decimate_to:
    assert source_triangles>a.decimate_to
    o=source.copy();o.data=source.data.copy();o.name='GameProxy';scene.collection.objects.link(o)
    source.select_set(False);o.select_set(True);bpy.context.view_layer.objects.active=o
    if a.voxel_relative:
        local_extent=max(max(o.bound_box[i][axis] for i in range(8))-min(o.bound_box[i][axis] for i in range(8)) for axis in range(3))
        o.data.remesh_voxel_size=a.voxel_relative*local_extent
        bpy.ops.object.voxel_remesh()
        for f in o.data.polygons: f.use_smooth=True
        if not o.data.uv_layers.get(OLD): o.data.uv_layers.new(name=OLD)
    if a.weld_relative:
        local_diagonal=max(max(o.bound_box[i][axis] for i in range(8))-min(o.bound_box[i][axis] for i in range(8)) for axis in range(3))
        bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.remove_doubles(threshold=a.weld_relative*local_diagonal)
        bpy.ops.object.mode_set(mode='OBJECT')
    o.data.calc_loop_triangles()
    mod=o.modifiers.new('ProxyBudget','DECIMATE');mod.ratio=min(1,a.decimate_to/len(o.data.loop_triangles));mod.use_collapse_triangulate=True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    mesh=o.data
    target_mat,target_tree,_=mat('BakeReceiver');mesh.materials[0]=target_mat
ray_scale=max(o.dimensions)
bake_opts=dict(use_selected_to_active=bool(a.decimate_to),cage_extrusion=a.ray_near*ray_scale,max_ray_distance=a.ray_limit*ray_scale)
assert all(math.isfinite(q) for uv in mesh.uv_layers[OLD].data for q in uv.uv)
if not a.approved_blend: mesh.uv_layers.new(name=NEW,do_init=True)
mesh.uv_layers.active=mesh.uv_layers[NEW];mesh.uv_layers[NEW].active_render=True
scene.tool_settings.use_uv_select_sync=a.mode=='repack'
def six_axis_charts(m):
    # Separate edge-connected components by dominant signed face axis.
    # This is a hard-surface baseline, not semantic recognition or a character unwrap.
    f=m.polygons
    project_axis=[(max(range(3),key=lambda i:abs(poly.normal[i])),0) for poly in f]
    labels=[(i,1 if poly.normal[i]>=0 else -1) for poly,(i,_) in zip(f,project_axis)]
    adj=[[] for _ in f]; e={}
    for poly in f:
        for edge in poly.edge_keys: e.setdefault(edge,[]).append(poly.index)
    for edge,faces in e.items():
        if len(faces)==2 and labels[faces[0]]==labels[faces[1]]:
            x,y=faces;adj[x].append(y);adj[y].append(x)
    uv=m.uv_layers[NEW];seen=set();count=0; span=max(o.dimensions)*2+1
    for start in range(len(f)):
        if start in seen:continue
        queue=[start]; seen.add(start); axis,sign=labels[start]
        u,v=(axis+1)%3,(axis+2)%3
        # Offset before packing so touching edges across projection groups stay distinct.
        uoff=(count%64)*span; voff=(count//64)*span; count+=1
        for fid in queue:
            for nid in adj[fid]:
                if nid not in seen:seen.add(nid);queue.append(nid)
            for li in f[fid].loop_indices:
                point=m.vertices[m.loops[li].vertex_index].co
                uv.data[li].uv=(point[u]*sign+uoff,point[v]+voff)
    print('SIX_AXIS_PRE_PACK_CHARTS',count,flush=True)

if a.mode=='rechart' and a.chart_method=='six_axis':
    six_axis_charts(mesh); scene.tool_settings.use_uv_select_sync=True
if not a.approved_blend:
    bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT')
    if a.mode=='rechart' and a.chart_method=='smart': bpy.ops.uv.smart_project(angle_limit=math.radians(a.chart_angle),island_margin=0)
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(udim_source='ACTIVE_UDIM',rotate=True,margin_method='FRACTION',margin=(a.padding+2)/a.size)
    bpy.ops.object.mode_set(mode='OBJECT')
mesh.calc_loop_triangles()

def area(poly):
    u,v,w=map(Vector,poly);return (v-u).cross(w-u)/2

def corners(tr,name): return [list(mesh.uv_layers[name].data[k].uv) for k in tr.loops]
pairs=[{'old':corners(tr,OLD),'new':corners(tr,NEW),'face':tr.polygon_index,'area3d':tr.area,'p':[list(mesh.vertices[k].co) for k in tr.vertices],'v':list(tr.vertices)} for tr in mesh.loop_triangles]
coords=[x for z in pairs for xy in z['new'] for x in xy]
assert all(-1e-6<=x<=1+1e-6 for x in coords),f'Output UV outside atlas: min={min(coords)} max={max(coords)}'
assert all(abs(area(z['new']))>1e-10 for z in pairs),'Degenerate output UV; try --mode rechart'
approved_audit=None
if a.approved_blend:
    assert len(pairs)<=60_000,'Approved bake currently needs a low mesh (60,000 triangles max) for overlap preflight'
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from overlap import audit
    approved_audit=audit({'atlas_px':a.size,'triangles':pairs},'unique')
    (a.out/'uv_audit.json').write_text(json.dumps(approved_audit,indent=2),encoding='utf-8')
    assert not approved_audit['overlap_triangle_pairs'], 'Prepared UV has overlap; edit islands and audit before PBR bake'


def bake(label,socket=None,kind='EMIT',scale_socket=None):
    i=image(label);target=target_tree.nodes.new('ShaderNodeTexImage');target.image=i;target_tree.nodes.active=target
    if a.decimate_to:source.select_set(True)
    surface=output.inputs['Surface'];t.links.new(b.outputs[0],surface)
    em=None;mult=None
    if kind=='EMIT':
        em=t.nodes.new('ShaderNodeEmission')
        if socket is not None:
            if socket.is_linked: t.links.new(socket.links[0].from_socket,em.inputs['Color'])
            else:
                val=socket.default_value
                em.inputs['Color'].default_value=list(val) if hasattr(val,'__len__') else (val,val,val,1)
        else:em.inputs['Color'].default_value=(1,1,1,1)
        if scale_socket is not None:
            if scale_socket.is_linked:t.links.new(scale_socket.links[0].from_socket,em.inputs['Strength'])
            else:em.inputs['Strength'].default_value=scale_socket.default_value
        t.links.new(em.outputs[0],surface)
    assert 'FINISHED' in bpy.ops.object.bake(type=kind,uv_layer=NEW,margin=a.padding,margin_type='EXTEND',normal_space='TANGENT',**bake_opts)
    t.links.new(b.outputs[0],surface)
    if em:t.nodes.remove(em)
    target_tree.nodes.remove(target)
    if a.decimate_to:source.select_set(False)
    return i

if a.decimate_to: save(bake('projection_hit'),'projection_hit')
base=bake('base',b.inputs['Base Color'])
alpha=bake('alpha',b.inputs['Alpha']) if mode!='OPAQUE' else None
metal=bake('metal',b.inputs['Metallic']);rough=bake('rough',b.inputs['Roughness'])
oc=bake('occlusion',occ(t));normal=bake('normal',kind='NORMAL') if b.inputs['Normal'].is_linked else None
es=b.inputs['Emission Strength'];ec=b.inputs['Emission Color']
em=bake('emission',ec,scale_socket=es) if (es.is_linked or es.default_value>0) and (ec.is_linked or max(ec.default_value[:3])>0) else None
arr=pixels(base); n=len(arr); white=np.ones(n,np.float32)
color=save(rgba('base_rgba',arr[:,0],arr[:,1],arr[:,2],pixels(alpha)[:,0] if alpha else white),'base_color',True)
orm=save(rgba('orm',pixels(oc)[:,0],pixels(rough)[:,0],pixels(metal)[:,0],white),'orm')
nmimg=save(normal,'normal') if normal else None
eimg=save(em,'emissive',True) if em else None
if em and np.max(pixels(em)[:,:3])>1.0001:
    raise RuntimeError('HDR emissive not supported in v0.1; refusing to export a clipped material')
for layer in list(mesh.uv_layers):
    if layer.name!=NEW:mesh.uv_layers.remove(layer)
mesh.uv_layers.active=mesh.uv_layers[NEW]
dm,dt,db=mat('GamePBR'); mesh.materials[0]=dm
uv=uvnode(dt,NEW);ct=tex(dt,color,uv);dt.links.new(ct.outputs['Color'],db.inputs['Base Color'])
if mode!='OPAQUE':
    dt.links.new(ct.outputs['Alpha'],db.inputs['Alpha'])
    if mode=='MASK':
        cutoff=.5 if a.fixture else glmat.get('alphaCutoff',.5)
        node=dt.nodes.new('ShaderNodeMath');node.operation='GREATER_THAN';node.inputs[1].default_value=cutoff
        dt.links.new(ct.outputs['Alpha'],node.inputs[0]);dt.links.new(node.outputs[0],db.inputs['Alpha'])
    dm.surface_render_method='DITHERED' if mode=='MASK' else 'BLENDED'
dm.use_backface_culling=not (True if a.fixture else glmat.get('doubleSided',False))
ot=tex(dt,orm,uv);sep=dt.nodes.new('ShaderNodeSeparateColor');dt.links.new(ot.outputs['Color'],sep.inputs[0])
dt.links.new(sep.outputs['Green'],db.inputs['Roughness']);dt.links.new(sep.outputs['Blue'],db.inputs['Metallic']);add_ao(dt,sep.outputs['Red'])
if nmimg:
    nt=tex(dt,nmimg,uv);node=dt.nodes.new('ShaderNodeNormalMap');node.uv_map=NEW
    dt.links.new(nt.outputs['Color'],node.inputs['Color']);dt.links.new(node.outputs[0],db.inputs['Normal'])
if eimg:
    dt.links.new(tex(dt,eimg,uv).outputs['Color'],db.inputs['Emission Color']);db.inputs['Emission Strength'].default_value=1
g=a.out/('material_carrier.glb' if a.material_carrier else 'game.glb')
bpy.ops.export_scene.gltf(filepath=str(g),export_format='GLB',use_selection=True,export_tangents=True,export_animations=False,export_skins=False,export_morph=False)
blob=g.read_bytes();sz=int.from_bytes(blob[12:16],'little');gd=json.loads(blob[20:20+sz]);gm=gd['materials'][0]
assert gm.get('alphaMode','OPAQUE')==mode,gm
if mode=='MASK': assert abs(gm.get('alphaCutoff',.5)-cutoff)<1e-5,gm
assert gm.get('doubleSided',False)==(True if a.fixture else glmat.get('doubleSided',False)),gm
assert gm['occlusionTexture']['index']==gm['pbrMetallicRoughness']['metallicRoughnessTexture']['index'],gm
if normal:assert 'TANGENT' in gd['meshes'][0]['primitives'][0]['attributes']
summary={'fixture':a.fixture,'mesh_triangles':len(pairs),'atlas_px':a.size,'padding_bake_px':a.padding,'mode':a.mode,
  'uv_area_sum_old':sum(abs(area(z['old'])) for z in pairs),'uv_area_sum_new':sum(abs(area(z['new'])) for z in pairs),
  'blender':bpy.app.version_string,'material':gm,'triangles':pairs,
  'source_triangles':source_triangles,'proxy_weld_relative':a.weld_relative,'proxy_voxel_relative':a.voxel_relative,'chart_angle':a.chart_angle,'chart_method':a.chart_method,'projection':bool(a.decimate_to),
  'ray_near_fraction':a.ray_near if a.decimate_to else None,'ray_limit_fraction':a.ray_limit if a.decimate_to else None,
  'source_dimensions':list(source.dimensions),'output_dimensions':list(o.dimensions),'merged_vertices_on_import':a.merge_vertices,
  'source_sha256':None if a.fixture else hashlib.sha256(data).hexdigest()}
(a.out/'mapping.json').write_text(json.dumps(summary),encoding='utf-8')
audit_state='skipped_above_60000_triangles'
if len(pairs)<=60_000:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from overlap import audit
    report=approved_audit if approved_audit is not None else audit(summary,'unique')
    (a.out/'uv_audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    audit_state='review_overlaps' if report['overlap_triangle_pairs'] else 'no_overlap_above_tolerance'
(a.out/'result.json').write_text(json.dumps({'state':'candidate_review_required','uv_state':audit_state,'mesh_triangles':len(pairs),'mode':a.mode,'source_triangles':source_triangles,'render_validation':'not_run','mesh_fingerprint':o.get('uvpbr_bake_fingerprint'),'material_carrier':a.material_carrier}),encoding='utf-8')
print('UV_PBR_BAKE_OK',len(pairs),gm)
