# SPDX-License-Identifier: GPL-3.0-or-later
bl_info = {
    "name": "UV PBR Lab",
    "author": "UV PBR Lab Contributors",
    "version": (0, 3, 0),
    "blender": (4, 3, 0),
    "location": "3D View > Sidebar > UV PBR",
    "description": "Non-destructive UV preparation, overlap inspection and isolated PBR bake",
    "category": "UV",
}
import bpy
import bmesh
import json
import hashlib
import struct
import math
import os
import subprocess
import tempfile
from pathlib import Path
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

PKG = Path(__file__).resolve().parent
JOBS = {}

def active_mesh(context):
    obj = context.active_object
    if obj is None or obj.type != 'MESH' or context.mode != 'OBJECT':
        raise ValueError("Select one active mesh in Object Mode")
    return obj

def save_mapping(obj, path, uv_name=None, atlas_px=1024):
    mesh=obj.data
    layer=mesh.uv_layers.get(uv_name) if uv_name else mesh.uv_layers.active
    if layer is None:
        raise ValueError("Active mesh has no UV layer")
    mesh.calc_loop_triangles()
    if len(mesh.loop_triangles)>250_000:
        raise ValueError("Interactive audit supports up to 250,000 triangles; audit a production proxy")
    tris=[]
    for tri in mesh.loop_triangles:
        coords=[list(layer.data[i].uv) for i in tri.loops]
        if not all(math.isfinite(x) and abs(x)<=16 for q in coords for x in q):
            raise ValueError("Non-finite UV or UV outside audit bounds; check tiled/UDIM layout")
        tris.append({"new":coords,"v":list(tri.vertices),"face":tri.polygon_index,"area3d":tri.area})
    if not tris:
        raise ValueError("Mesh has no triangles")
    path.write_text(json.dumps({"atlas_px":atlas_px,"uv":layer.name,"triangles":tris}),encoding="utf-8")

def work_dir(s):
    root = Path(bpy.path.abspath(s.output_root)).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("Select an existing absolute output folder")
    return Path(tempfile.mkdtemp(prefix="uvpbr_",dir=root))


def signature(obj):
    mesh=obj.data
    uv=mesh.uv_layers.get('UV_GAME')
    if uv is None:raise ValueError("Missing UV_GAME")
    h=hashlib.sha256()
    h.update(struct.pack('<III',len(mesh.vertices),len(mesh.loops),len(mesh.polygons)))
    for v in mesh.vertices:h.update(struct.pack('<fff',*v.co))
    old=mesh.uv_layers.get(obj.get('uvpbr_source_uv',''))
    if not old:raise ValueError("Missing original UV")
    for l,q,p in zip(mesh.loops,uv.uv,old.uv):h.update(struct.pack('<Iffff',l.vertex_index,*q.vector,*p.vector))
    for poly in mesh.polygons:h.update(struct.pack('<II',poly.loop_start,poly.loop_total))
    return h.hexdigest()

def material_carrier_snapshot(obj, lib, alpha_mode, alpha_cutoff, allow_character):
    o=obj.copy()
    mesh=obj.data.copy()
    o.data=mesh
    try:
        o['uvpbr_alpha_mode']=alpha_mode;o['uvpbr_alpha_cutoff']=alpha_cutoff
        o['uvpbr_bake_fingerprint']=signature(obj)
        if allow_character:
            if any(mod.type!='ARMATURE' for mod in o.modifiers):
                raise ValueError("Character rest bake supports Armature only; apply other geometry heuristics on a reviewed copy")
            o.modifiers.clear(); o.parent=None
            o.animation_data_clear()
            if o.data.shape_keys:o.shape_key_clear()
        bpy.data.libraries.write(str(lib),{o},path_remap='ABSOLUTE')
        return o.name
    finally:
        bpy.data.objects.remove(o,do_unlink=True)
        if not mesh.users:bpy.data.meshes.remove(mesh)

def launch(script,args,stdout,stderr):
    cmd=[bpy.app.binary_path,"--background","--factory-startup","--disable-autoexec","--threads","4",
         "--python-exit-code","1","--python",str(script),"--",*[str(a) for a in args]]
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    with open(stdout,'wb') as out, open(stderr,'wb') as err:
        return subprocess.Popen(cmd,stdout=out,stderr=err,stdin=subprocess.DEVNULL,creationflags=flags,shell=False)

def configure_job(context, task):
    s=context.scene.uvpbr_settings
    job=work_dir(s)
    try:
        if task=='AUDIT':
            mode=s.audit_profile.lower()
            obj=active_mesh(context)
            save_mapping(obj,job/'uv_input.json',atlas_px=int(s.atlas))
            proc=launch(PKG/'overlap.py',[job/'uv_input.json',job/'uv_audit.json',mode],job/'process.log',job/'errors.log')
            return job,proc
        if task=='IMPORT':
            source=Path(bpy.path.abspath(s.glb_file))
            if not source.is_file() or source.suffix.lower()!='.glb':
                raise ValueError("Choose an existing .glb file")
            mode=s.glb_mode.lower()
            args=['--input',source,'--mode',mode]
            if mode=='rechart' and s.proxy:
                args+=['--merge-vertices','--decimate-to',s.target_triangles]
                if s.voxel: args+=['--voxel-relative',.003]
        elif task=='BAKE':
            obj=active_mesh(context)
            character=s.asset_profile=='CHARACTER'
            if not character and (obj.parent or obj.modifiers or obj.data.shape_keys or obj.vertex_groups):
                raise ValueError("This is a rig/modified mesh; use Character for a rest-pose material bake")
            if character and not obj.get('uvpbr_profile')=='CHARACTER':
                raise ValueError("Prepare a Character UV Copy first")
            if not obj.get('uvpbr_source_uv') or not obj.data.uv_layers.get('UV_GAME'):
                raise ValueError("Run Prepare UV Copy before baking")
            if len(obj.data.materials)!=1 or obj.data.materials[0] is None:
                raise ValueError("PBR bake needs one UV-based Principled material")
            mode='approved'
            # Snapshot only the selected object and its data/dependencies. No save of the scene.
            lib=job/'input-temporary.blend'
            name=material_carrier_snapshot(obj,lib,s.alpha_mode,s.alpha_cutoff,character)
            args=['--approved-blend',lib,'--approved-object',name,'--mode',mode]
            if character:args+=['--material-carrier']
            (job/'input_reference.json').write_text(json.dumps({'mesh_fingerprint':signature(obj),'character_rest':character}),encoding='utf-8')
        else: raise ValueError("Unknown job type")
        size=int(s.atlas); padding=s.padding
        if padding>size//16: raise ValueError("Padding exceeds one sixteenth of atlas size")
        proc=launch(PKG/'worker.py',[*args,'--out',job/'output','--size',size,'--padding',padding],job/'process.log',job/'errors.log')
        return job,proc
    except Exception:
        (job/'input-temporary.blend').unlink(missing_ok=True)
        raise

def finish_job(context,task,job,proc):
    (job/'input-temporary.blend').unlink(missing_ok=True)
    s=context.scene.uvpbr_settings;s.last_folder=str(job)
    if proc.returncode!=0:
        cut=(job/'errors.log').read_text(errors='replace').strip().splitlines()
        msg=next((x for x in reversed(cut) if 'Error:' in x and not x.startswith("Error: script failed")),None)
        if not msg: msg="Worker failed; read errors.log"
        s.status=msg[:170]
        return False
    if task=='AUDIT':
        data=json.loads((job/'uv_audit.json').read_text(encoding='utf-8'))
        s.status=f"UV audit: {data['degenerate']} zero-area | {data['outside_tile']} out of tile"
        s.status+=(f" | {data['overlap_triangle_pairs']} overlap pairs" if data['overlap_evaluated'] else ' | overlap skipped')
        if data['layout_policy']!='unique': s.status+=" (layout policy requires review)"
    else:
        out=job/'output'
        if not ((out/'game.glb').is_file() or (out/'material_carrier.glb').is_file()) or not (out/'result.json').is_file():
            s.status="Worker exited without a complete output";return False
        result=json.loads((out/'result.json').read_text(encoding='utf-8'))
        s.status="Candidate exported: "+result['uv_state']+"; inspect target-engine mip"
    return True

class UVPBR_Settings(bpy.types.PropertyGroup):
    asset_profile: EnumProperty(name="Asset",items=[('PROP','Static prop','No rig change'),('CHARACTER','Character','Preserve mesh, weights, armature and shapes; rest-pose material transfer')])
    prep_mode: EnumProperty(name="UV preparation",items=[('SEAMS','Unwrap marked seams','Author edges in Edit Mode first'),('REPACK','Repack active UV','Preserve existing islands; does not fix overlaps')])
    audit_profile: EnumProperty(name="UV layout policy",items=[('UNIQUE','Unique 0–1 / lightmap','Overlaps and out-of-tile are errors for dedicated bake targets'),('TILED','Tiled / trim / intentional stacks','Findings are diagnostic; review intentional reuse')])
    atlas: EnumProperty(name="Atlas",items=[(x,x+" px","") for x in ('256','512','1024','2048','4096')],default='1024')
    padding: IntProperty(name="Bake padding (px)",default=8,min=2,max=64)
    alpha_mode: EnumProperty(name="Surface alpha",items=[('OPAQUE','Opaque',''),('MASK','Mask',''),('BLEND','Blend','')])
    alpha_cutoff: FloatProperty(name="Alpha cutoff",default=.5,min=0,max=1)
    output_root: StringProperty(name="Output folder",subtype='DIR_PATH',default=tempfile.gettempdir())
    glb_file: StringProperty(name="Static source GLB",subtype='FILE_PATH')
    glb_mode: EnumProperty(name="GLB mode",items=[('REPACK','Repack','Repack current UV'),('RECHART','Rechart','Generate new charts; inspect before production')])
    proxy: BoolProperty(name="Experimental static proxy",default=False)
    voxel: BoolProperty(name="Voxel rebuild .003",default=False,description="Solid static mesh only; can destroy thin features")
    target_triangles: IntProperty(name="Proxy triangle target",default=16000,min=500,max=250000)
    last_folder: StringProperty(name="Last job folder",subtype='DIR_PATH')
    status: StringProperty(name="Status",default="Ready")

class UVPBR_OT_prepare(bpy.types.Operator):
    bl_idname='uvpbr.prepare';bl_label='Prepare UV Copy';bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        from .prepare import prepare_copy
        s=context.scene.uvpbr_settings
        try:
            obj=prepare_copy(context,s.asset_profile,s.prep_mode,(s.padding+2)/int(s.atlas))
            s.status=f"Prepared {obj.name}; original mesh unchanged"
            self.report({'INFO'},s.status);return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'},str(e));return {'CANCELLED'}

class UVPBR_OT_job(bpy.types.Operator):
    bl_idname='uvpbr.run_job';bl_label='Run UV / PBR Task'
    task: EnumProperty(items=[('AUDIT','Audit UV',''),('IMPORT','Process static GLB',''),('BAKE','Bake prepared mesh','')])
    def execute(self,context):
        if JOBS:
            self.report({'ERROR'},'A UV PBR job is already running');return {'CANCELLED'}
        s=context.scene.uvpbr_settings
        try:
            self._job,self._proc=configure_job(context,self.task)
            self._timer=context.window_manager.event_timer_add(.35,window=context.window)
            JOBS[self._proc.pid]=self
            s.last_folder=str(self._job);s.status="Running in background (Esc to cancel)"
            context.window_manager.modal_handler_add(self);return {'RUNNING_MODAL'}
        except Exception as e:
            if hasattr(self,'_proc'):
                self._proc.terminate(); self._proc.wait()
                (self._job/'input-temporary.blend').unlink(missing_ok=True)
            self.report({'ERROR'},str(e));return {'CANCELLED'}
    def complete(self,context):
        context.window_manager.event_timer_remove(self._timer)
        JOBS.pop(self._proc.pid,None)
    def modal(self,context,event):
        if event.type=='ESC':
            self.cancel(context);return {'CANCELLED'}
        if event.type!='TIMER':return {'PASS_THROUGH'}
        if self._proc.poll() is None:return {'PASS_THROUGH'}
        self.complete(context)
        try:
            ok=finish_job(context,self.task,self._job,self._proc)
            self.report({'INFO'} if ok else {'ERROR'},context.scene.uvpbr_settings.status)
            return {'FINISHED'} if ok else {'CANCELLED'}
        except Exception as exc:
            self.report({'ERROR'},str(exc));return {'CANCELLED'}
    def cancel(self,context):
        if self._proc.poll() is None:
            self._proc.terminate()
            try:self._proc.wait(timeout=.7)
            except subprocess.TimeoutExpired:self._proc.kill();self._proc.wait()
        self.complete(context)
        (self._job/'input-temporary.blend').unlink(missing_ok=True)
        context.scene.uvpbr_settings.status="Cancelled; partial files are not candidates"


class UVPBR_OT_region(bpy.types.Operator):
    bl_idname='uvpbr.protect_region';bl_label='Protect Selected Faces';bl_options={'REGISTER','UNDO'}
    protect: BoolProperty(default=True)
    boundary: BoolProperty(default=True)
    @classmethod
    def poll(cls,context):
        return context.mode=='EDIT_MESH' and context.active_object and context.active_object.type=='MESH' and len(context.objects_in_mode)==1
    def execute(self,context):
        obj=context.active_object
        if obj.data.users!=1 or not obj.get('uvpbr_source_uv'):
            self.report({'ERROR'},'Protect regions only on a UVprep copy; original is read-only here');return {'CANCELLED'}
        bm=bmesh.from_edit_mesh(obj.data)
        faces=[f for f in bm.faces if f.select and not f.hide]
        if not faces:
            self.report({'ERROR'},'Select faces first');return {'CANCELLED'}
        # Mesh Boolean FACE attributes are represented by BMesh integer layers
        # on supported versions; commit via Object Mode to use the public API.
        bm.faces.ensure_lookup_table(); ids={f.index for f in faces}
        boundaries={tuple(sorted((e.verts[0].index,e.verts[1].index))) for f in faces for e in f.edges
                    if len(e.link_faces)==1 or any(g.index not in ids for g in e.link_faces)}
        bpy.ops.object.mode_set(mode='OBJECT')
        try:
            attr=obj.data.attributes.get('UV_PROTECT')
            if attr and (attr.domain!='FACE' or attr.data_type!='BOOLEAN'):
                self.report({'ERROR'},'UV_PROTECT must be Boolean Face Domain');return {'CANCELLED'}
            if attr is None:attr=obj.data.attributes.new('UV_PROTECT','BOOLEAN','FACE')
            for i in ids:attr.data[i].value=self.protect
            if self.protect and self.boundary:
                for edge in obj.data.edges:
                    if tuple(sorted(edge.vertices)) in boundaries:edge.use_seam=True
        finally:
            bpy.ops.object.mode_set(mode='EDIT')
        self.report({'INFO'},f'{len(ids)} face(s) updated; run Rebuild UV Copy to apply seams')
        return {'FINISHED'}

class UVPBR_OT_rebuild(bpy.types.Operator):
    bl_idname='uvpbr.rebuild';bl_label='Rebuild UV Copy From Source UV';bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        from .prepare import prepare_copy
        s=context.scene.uvpbr_settings
        try:
            obj=active_mesh(context); old=obj.data.uv_layers.get(obj.get('uvpbr_source_uv',''))
            if old is None:raise ValueError('Select a prepared UV copy')
            prev=obj.data.uv_layers.active
            try:
                obj.data.uv_layers.active=old
                cand=prepare_copy(context,s.asset_profile,'SEAMS',(s.padding+2)/int(s.atlas))
            finally:
                if prev:obj.data.uv_layers.active=prev
            # prepare_copy allows a numbered layer when a previous working layer
            # exists. Keep it as history without blocking approved-artifact bake.
            if cand.data.uv_layers.active.name!='UV_GAME':
                prior=cand.data.uv_layers.get('UV_GAME')
                if prior:prior.name='UV_GAME_PREVIOUS'
                cand.data.uv_layers.active.name='UV_GAME'
            s.status='Prepared a new candidate from marked seams'
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'},str(exc));return {'CANCELLED'}


class UVPBR_OT_apply(bpy.types.Operator):
    bl_idname='uvpbr.apply_carrier';bl_label='Apply Last Rest Bake to Character Copy';bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        born=set();candidate=None;newmesh=None
        obj=None;previous=list(context.selected_objects);previous_active=context.view_layer.objects.active
        try:
            obj=active_mesh(context);s=context.scene.uvpbr_settings
            if not obj.get('uvpbr_profile')=='CHARACTER':
                raise ValueError("Select the prepared Character copy")
            job=Path(s.last_folder);result=json.loads((job/'output'/'result.json').read_text())
            ref=json.loads((job/'input_reference.json').read_text())
            if not ref.get('character_rest') or result.get('mesh_fingerprint')!=signature(obj) or ref.get('mesh_fingerprint')!=signature(obj):
                raise ValueError("Last result does not match this character and its approved UV; bake it again")
            before=set(bpy.data.objects)
            try:
                bpy.ops.import_scene.gltf(filepath=str(job/'output'/'material_carrier.glb'))
            finally:
                born=set(bpy.data.objects)-before
            carrier=next((x for x in born if x.type=='MESH'),None)
            if not carrier or len(carrier.data.materials)!=1:raise ValueError("Invalid baked material carrier")
            material=carrier.data.materials[0]
            for node in material.node_tree.nodes:
                if node.type in {'UVMAP','NORMAL_MAP'}:node.uv_map='UV_GAME'
            candidate=obj.copy();newmesh=obj.data.copy();candidate.data=newmesh
            candidate.name=obj.name+'_PBR'
            context.scene.collection.objects.link(candidate)
            newmesh.materials[0]=material
            newmesh.uv_layers.active=newmesh.uv_layers['UV_GAME'];newmesh.uv_layers['UV_GAME'].active_render=True
            candidate['uvpbr_status']='REST_MATERIAL_APPLIED_REVIEW_ANIMATION'
        except Exception as exc:
            if candidate is not None:bpy.data.objects.remove(candidate,do_unlink=True);candidate=None
            if newmesh and not newmesh.users:bpy.data.meshes.remove(newmesh)
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        finally:
            for item in born:
                data=item.data if item.type=='MESH' else None
                bpy.data.objects.remove(item,do_unlink=True)
                if data and not data.users:bpy.data.meshes.remove(data)
            if candidate is None:
                for o in previous:
                    if o.name in context.view_layer.objects:o.select_set(True)
                if previous_active and previous_active.name in context.view_layer.objects:context.view_layer.objects.active=previous_active
        bpy.ops.object.select_all(action='DESELECT');candidate.select_set(True);context.view_layer.objects.active=candidate
        context.scene.uvpbr_settings.status="Rigged copy with baked material; review extreme poses and seams"
        return {'FINISHED'}

class UVPBR_OT_showfolder(bpy.types.Operator):
    bl_idname='uvpbr.open_output';bl_label='Open Last Output Folder'
    def execute(self,context):
        folder=context.scene.uvpbr_settings.last_folder
        if not folder or not Path(folder).is_dir():return {'CANCELLED'}
        bpy.ops.wm.path_open(filepath=folder);return {'FINISHED'}

class UVPBR_PT_panel(bpy.types.Panel):
    bl_idname='UVPBR_PT_panel';bl_label='UV PBR Lab';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='UV PBR'
    def draw(self,context):
        ui=self.layout;s=context.scene.uvpbr_settings
        col=ui.box();col.label(text='1. Prepare a non-destructive copy')
        col.prop(s,'asset_profile');col.prop(s,'prep_mode');col.operator('uvpbr.prepare',icon='UV')
        if context.mode=='EDIT_MESH' and context.active_object and context.active_object.get('uvpbr_source_uv'):
            col.operator('uvpbr.protect_region',text='Protect Faces + Mark Boundary')
            op=col.operator('uvpbr.protect_region',text='Clear Face Protection');op.protect=False;op.boundary=False
        elif context.active_object and context.active_object.get('uvpbr_source_uv'):
            col.operator('uvpbr.rebuild')
        col.prop(s,'audit_profile');col.operator('uvpbr.run_job',text='Audit Active UV',icon='CHECKMARK').task='AUDIT'
        box=ui.box();box.label(text='2. Static PBR round-trip')
        box.prop(s,'output_root');row=box.row(align=True);row.prop(s,'atlas');row.prop(s,'padding')
        row=box.row(align=True);row.prop(s,'alpha_mode')
        if s.alpha_mode=='MASK':row.prop(s,'alpha_cutoff')
        box.operator('uvpbr.run_job',text=('Bake Character Rest Material' if s.asset_profile=='CHARACTER' else 'Bake Prepared Prop'),icon='RENDER_STILL').task='BAKE'
        if s.asset_profile=='CHARACTER':
            box.operator('uvpbr.apply_carrier')
        glb=box.box();glb.prop(s,'glb_file');glb.prop(s,'glb_mode')
        if s.glb_mode=='RECHART':
            glb.prop(s,'proxy')
            if s.proxy:glb.prop(s,'target_triangles');glb.prop(s,'voxel')
        glb.operator('uvpbr.run_job',text='Process Static GLB',icon='EXPORT').task='IMPORT'
        ui.label(text=s.status)
        ui.operator('uvpbr.open_output',icon='FILE_FOLDER')

CLASSES=(UVPBR_Settings,UVPBR_OT_prepare,UVPBR_OT_job,UVPBR_OT_region,UVPBR_OT_rebuild,UVPBR_OT_apply,UVPBR_OT_showfolder,UVPBR_PT_panel)
def register():
    for c in CLASSES:bpy.utils.register_class(c)
    bpy.types.Scene.uvpbr_settings=PointerProperty(type=UVPBR_Settings)
def unregister():
    for op in list(JOBS.values()):
        try: op.cancel(bpy.context)
        except Exception: pass
    del bpy.types.Scene.uvpbr_settings
    for c in reversed(CLASSES):bpy.utils.unregister_class(c)
