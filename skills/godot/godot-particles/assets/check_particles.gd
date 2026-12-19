# Headless check for the setup mistakes that make Godot 4.8 particles invisible or wrong:
# no process material or draw mesh, colours the 3D material ignores, trails or flipbooks that
# cannot work, broken sub-emitters and features the Compatibility renderer lacks. It also warns
# about visibility boxes that are likely too small and collisions with nothing to hit.
# Needs no GPU, so it cannot judge how an effect looks: it reads the nodes and materials.
#
# Run from the project folder (the scene after "--" defaults to the main scene):
#   godot --headless --path . --script /abs/path/to/check_particles.gd -- res://fx/hit.tscn
# Add --strict to fail on warnings too.
# Exit code 0 means no problems and 1 means problems were found (listed on stderr).
extends SceneTree

const DEFAULT_RECT := Rect2(-100, -100, 200, 200)
const DEFAULT_AABB := AABB(Vector3(-4, -4, -4), Vector3(8, 8, 8))

var problems := PackedStringArray()
var warnings := PackedStringArray()


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var strict := args.has("--strict")
	args.erase("--strict")
	var path: String = args[0] if args.size() > 0 else ProjectSettings.get_setting(
			"application/run/main_scene", "")
	var packed := load(path) as PackedScene if path != "" else null
	if packed == null:
		push_error("cannot load scene '%s'; pass one after --" % path)
		quit(1)
		return
	var scene := packed.instantiate()
	root.add_child(scene)
	var compatibility: bool = ProjectSettings.get_setting(
			"rendering/renderer/rendering_method", "forward_plus") == "gl_compatibility"

	var emitters: Array[Node] = []
	for type in ["GPUParticles2D", "GPUParticles3D", "CPUParticles2D", "CPUParticles3D"]:
		emitters.append_array(scene.find_children("*", type, true, false))
	if scene.is_class("GPUParticles2D") or scene.is_class("GPUParticles3D") \
			or scene.is_class("CPUParticles2D") or scene.is_class("CPUParticles3D"):
		emitters.push_front(scene)
	var has_occluder := not scene.find_children("*", "LightOccluder2D", true, false).is_empty()
	var has_collider := not scene.find_children("*", "GPUParticlesCollision3D", true, false).is_empty()

	for node in emitters:
		var label := "%s (%s)" % [scene.get_path_to(node), node.get_class()]
		var is_gpu := node is GPUParticles2D or node is GPUParticles3D
		var is_3d := node is GPUParticles3D or node is CPUParticles3D
		var ppm: ParticleProcessMaterial = node.process_material as ParticleProcessMaterial \
				if is_gpu else null
		if is_gpu and node.process_material == null:
			problems.append("%s emits nothing: assign a ParticleProcessMaterial to process_material"
					% label)
		if is_3d:
			_check_3d_drawing(node, label, ppm)
		elif ppm and (ppm.anim_speed_max > 0.0 or ppm.anim_offset_max > 0.0):
			var canvas := node.material as CanvasItemMaterial
			if canvas == null or not canvas.particles_animation:
				problems.append("%s sets anim_speed/anim_offset but its material is not a"
						% label + " CanvasItemMaterial with particles_animation on, so the"
						+ " flipbook does not animate")
		if is_gpu:
			_check_sub_emitter(node, label, ppm)
			if compatibility and node.trail_enabled:
				problems.append("%s uses trails, which the Compatibility renderer does not draw"
						% label)
		if ppm:
			if ppm.collision_mode != ParticleProcessMaterial.COLLISION_DISABLED:
				if not is_3d and not has_occluder:
					warnings.append("%s collides, but 2D particles only hit LightOccluder2D nodes"
							% label + " and this scene has none")
				elif is_3d and not has_collider:
					warnings.append("%s collides, but 3D particles only hit GPUParticlesCollision3D"
							% label + " nodes and this scene has none")
			_check_visibility(node, label, ppm, is_3d)
		if is_3d and not is_gpu and node.mesh == null:
			problems.append("%s draws nothing: assign a mesh, such as a QuadMesh" % label)

	if compatibility and not scene.find_children("*", "GPUParticlesCollisionSDF3D", true,
			false).is_empty():
		problems.append("GPUParticlesCollisionSDF3D is not supported by the Compatibility renderer")
	for problem in problems:
		push_error(problem)
	for warning in warnings:
		print("WARNING: ", warning)
	print("particle problems: %d, warnings: %d (emitters: %d)" % [
			problems.size(), warnings.size(), emitters.size()])
	var failed := problems.size() > 0 or (strict and warnings.size() > 0)
	quit(1 if failed else 0)


func _check_3d_drawing(node: Node, label: String, ppm: ParticleProcessMaterial) -> void:
	var mesh: Mesh = node.draw_pass_1 if node is GPUParticles3D else node.mesh
	if node is GPUParticles3D and mesh == null:
		problems.append("%s draws nothing: draw_pass_1 needs a mesh, such as a QuadMesh" % label)
		return
	var material := node.material_override as BaseMaterial3D
	if material == null and mesh != null and mesh.get_surface_count() > 0:
		material = mesh.surface_get_material(0) as BaseMaterial3D
	if material == null:
		return
	var tinted := false
	if node is GPUParticles3D and ppm:
		tinted = ppm.color != Color.WHITE or ppm.color_ramp != null or ppm.color_initial_ramp != null
	elif node is CPUParticles3D:
		tinted = node.color != Color.WHITE or node.color_ramp != null \
				or node.color_initial_ramp != null
	if tinted and not material.vertex_color_use_as_albedo:
		problems.append("%s sets a colour or colour ramp, but its material has Vertex Color >"
				% label + " Use As Albedo off, so the colours are ignored")
	if ppm and (ppm.anim_speed_max > 0.0 or ppm.anim_offset_max > 0.0) \
			and material.billboard_mode != BaseMaterial3D.BILLBOARD_PARTICLES:
		problems.append("%s sets anim_speed/anim_offset, but the material's billboard mode is not"
				% label + " Particle Billboard, so the flipbook does not animate")
	if node is GPUParticles3D and node.trail_enabled:
		if not material.use_particle_trails:
			problems.append("%s has trail_enabled, but its material has Use Particle Trails off,"
					% label + " so the trail has no effect")
		if not (mesh is RibbonTrailMesh or mesh is TubeTrailMesh) and node.draw_skin == null:
			warnings.append("%s has trail_enabled; trails need a RibbonTrailMesh or TubeTrailMesh"
					% label + " (or a skinned mesh with draw_skin)")


func _check_sub_emitter(node: Node, label: String, ppm: ParticleProcessMaterial) -> void:
	var path: NodePath = node.sub_emitter
	var mode := ppm.sub_emitter_mode if ppm else ParticleProcessMaterial.SUB_EMITTER_DISABLED
	if path.is_empty():
		if mode != ParticleProcessMaterial.SUB_EMITTER_DISABLED:
			problems.append("%s sets sub_emitter_mode but has no sub_emitter node" % label)
		return
	var target := node.get_node_or_null(path)
	if target == null:
		problems.append("%s: sub_emitter %s does not exist" % [label, path])
		return
	var same_kind := (node is GPUParticles2D and target is GPUParticles2D) \
			or (node is GPUParticles3D and target is GPUParticles3D)
	if not same_kind or target == node:
		problems.append("%s: sub_emitter must be another %s" % [label, node.get_class()])
		return
	if mode == ParticleProcessMaterial.SUB_EMITTER_DISABLED:
		problems.append("%s has a sub_emitter but sub_emitter_mode is Disabled, so it never spawns"
				% label)
		return
	var counts := {
		ParticleProcessMaterial.SUB_EMITTER_AT_END: ppm.sub_emitter_amount_at_end,
		ParticleProcessMaterial.SUB_EMITTER_AT_COLLISION: ppm.sub_emitter_amount_at_collision,
		ParticleProcessMaterial.SUB_EMITTER_AT_START: ppm.sub_emitter_amount_at_start,
	}
	if counts.has(mode) and counts[mode] > target.amount:
		warnings.append("%s asks for %d sub-particles per particle but %s has amount %d; the rest"
				% [label, counts[mode], target.name, target.amount]
				+ " are skipped until old ones expire")


# Rough reach of a particle: launch speed for one lifetime plus gravity, from the emitter.
func _check_visibility(node: Node, label: String, ppm: ParticleProcessMaterial,
		is_3d: bool) -> void:
	if node is CPUParticles2D or node is CPUParticles3D:
		return  # CPU particles have no fixed culling box to outgrow
	var t: float = node.lifetime
	var g := Vector2(ppm.gravity.x, ppm.gravity.y).length() if not is_3d else ppm.gravity.length()
	var reach := ppm.initial_velocity_max * t + 0.5 * g * t * t
	var half: float
	var default_box: bool
	if is_3d:
		half = node.visibility_aabb.size[node.visibility_aabb.get_shortest_axis_index()] / 2.0
		default_box = node.visibility_aabb == DEFAULT_AABB
	else:
		half = minf(node.visibility_rect.size.x, node.visibility_rect.size.y) / 2.0
		default_box = node.visibility_rect == DEFAULT_RECT
	if reach > half * 1.5:
		warnings.append("%s: particles can travel about %.0f units but the visibility %s is %s"
				% [label, reach, "AABB" if is_3d else "rect",
				"still the default" if default_box else "smaller"]
				+ "; they vanish when it leaves the screen. Use Generate Visibility %s"
				% ("AABB" if is_3d else "Rect"))
