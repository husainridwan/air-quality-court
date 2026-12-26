import bpy,math,sys,numpy as np,time
bpy.ops.wm.open_mainfile(filepath='/home/claude/court/work/room.blend')
S=bpy.context.scene; S.render.engine='CYCLES'; S.cycles.device='CPU'; S.cycles.samples=int(sys.argv[1]); S.cycles.max_bounces=6; S.cycles.diffuse_bounces=5; S.cycles.use_adaptive_sampling=False; S.cycles.sample_clamp_indirect=4
b=bpy.data.objects
for o in b:
    if o.name.startswith(('glass','gavel','block')): o.hide_render=True
# moving parts cast no baked shadow
for n in ('s_base','s_beam','s_pan'): b[n].hide_render=True
def area(loc,rot,sx,sy,e):
    l=bpy.data.lights.new('a','AREA');l.shape='RECTANGLE';l.size=sx;l.size_y=sy;l.energy=e;o=bpy.data.objects.new('a',l);o.location=loc;o.rotation_euler=rot;bpy.context.collection.objects.link(o);return o
def sun(d,e):
    from mathutils import Vector
    l=bpy.data.lights.new('s','SUN');l.energy=e;l.angle=math.radians(3);o=bpy.data.objects.new('s',l);o.rotation_euler=Vector(d).to_track_quat('-Z','Y').to_euler();bpy.context.collection.objects.link(o);return o
L=[area((-7.95,y,5.4),(0,-math.radians(66),0),3.0,2.4,900) for y in (-9.4,-3.9,1.6)]+[area((-1.15,9.7,6.6),(-math.radians(62),0,0),2.3,1.8,260)]+[sun((.62,.16,-.55),3.2)]
R=[area((7.95,y,5.4),(0,math.radians(66),0),3.0,2.4,900) for y in (-9.4,-3.9,1.6)]+[area((1.15,9.7,6.6),(-math.radians(62),0,0),2.3,1.8,260)]+[sun((-.62,.16,-.55),3.2)]
W=[]
for x,y in ((-3.1,-1.2),(3.1,-1.2),(-3.1,-9.4),(3.1,-9.4),(0,6.9)):
    l=bpy.data.lights.new('c','POINT');l.energy=330 if y<6 else 60;l.shadow_soft_size=.45;o=bpy.data.objects.new('c',l);o.location=(x,y,6.0 if y<6 else 3.9);bpy.context.collection.objects.link(o);W.append(o)
sets={'L':L,'R':R,'W':W}
S.render.bake.use_pass_direct=True;S.render.bake.use_pass_indirect=True;S.render.bake.use_pass_color=False;S.render.bake.margin=6
for ob,size in [q for q in (('shell',1024),('furn',2048)) if q[0]==sys.argv[2]]:
    o=b[ob]; o.data.uv_layers.active=o.data.uv_layers['LM']
    out={}
    for k,ls in sets.items():
        for kk,l2 in sets.items():
            for l in l2:l.hide_render=(kk!=k)
        im=bpy.data.images.new(ob+k,size,size,float_buffer=True,alpha=True)
        for m in o.data.materials:
            nt=m.node_tree;n=nt.nodes.get('BK') or nt.nodes.new('ShaderNodeTexImage');n.name='BK';n.image=im;nt.nodes.active=n
            for q in nt.nodes:q.select=(q==n)
        bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
        t=time.time();bpy.ops.object.bake(type='DIFFUSE');a=np.empty(size*size*4,np.float32);im.pixels.foreach_get(a);a=a.reshape(size,size,4)
        out[k]=a[...,:3]@np.array([.2126,.7152,.0722],np.float32);out['A']=a[...,3]
        print(ob,k,round(time.time()-t),'s mean',out[k].mean(),'p99',np.percentile(out[k],99),flush=True)
        np.savez('/home/claude/court/work/lm_%s.npz'%ob,**out)
