import bpy,math
bpy.ops.wm.open_mainfile(filepath='/home/claude/court/work/room.blend')
# strip shader graphs: names only
for m in bpy.data.materials:
    m.node_tree.nodes.clear();n=m.node_tree.nodes;o=n.new('ShaderNodeOutputMaterial');b=n.new('ShaderNodeBsdfPrincipled');m.node_tree.links.new(b.outputs[0],o.inputs[0])
for o in bpy.data.objects:
    if o.name in('shell','furn'):o.data.uv_layers.active=o.data.uv_layers['UVMap'];o.data.uv_layers['UVMap'].active_render=True
bpy.ops.object.select_all(action='SELECT')
bpy.ops.export_scene.gltf(filepath='/home/claude/court/work/room_raw.glb',export_format='GLB',export_yup=True,export_apply=False,export_attributes=False)
