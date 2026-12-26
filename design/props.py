import bpy,math
W='/home/claude/court/work/';O='/home/claude/court/site/a/'
def exp(objs,f,**k):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=O+f,use_selection=True,export_format='GLB',export_materials=k.get('mats','NONE'),export_image_format='NONE',export_yup=True,export_normals=True,export_texcoords=True,export_attributes=False)
for m,r in (('marble_bust_01',.55),('Chandelier_03',.42),('dining_chair_02',.4),('book_encyclopedia_set_01',.12)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=f'{W}mdl/{m}/{m}.gltf')
    ob=[o for o in bpy.data.objects if o.type=='MESH']
    if m.startswith('book'): ob=ob[:]
    if m.startswith('Chand'):
        # drop the glass drops primitive
        o=ob[0];print([x.name for x in o.data.materials])
    for o in ob:
        md=o.modifiers.new('d','DECIMATE');md.ratio=r
    bpy.ops.object.select_all(action='DESELECT')
    for o in ob:o.select_set(True)
    bpy.context.view_layer.objects.active=ob[0];bpy.ops.object.convert(target='MESH')
    if len(ob)>1:bpy.ops.object.join()
    o=bpy.context.view_layer.objects.active;o.name=m
    o.data.transform(o.matrix_world); o.matrix_world.identity(); o.parent=None
    print(m,len(o.data.polygons),[round(x,2) for x in o.dimensions],[tuple(round(c,2) for c in v) for v in (o.bound_box[0],o.bound_box[6])])
    exp([o],m+'.glb',mats='PLACEHOLDER')
