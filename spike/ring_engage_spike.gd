extends SceneTree
# かみ合いスパイク（ヘッドレス実行）
# 目的：リングを金具の上から下ろし、持ち上げたときにかみ合って台座が持ち上がるかを、
#       横方向のずれ量を変えて複数回測る。
# 単位：メートル。物理は Godot 既定の物理エンジン。

const SEG := 20            # トーラスを凸カプセルで近似する分割数
const RING_R := 0.07       # リングの半径
const RING_TUBE := 0.004   # リングの線の太さ（半径）
const HOOK_R := 0.025      # 金具の輪の半径
const HOOK_TUBE := 0.004   # 金具の線の太さ
const RING_MASS := 0.05
const PLATE_MASS := 0.2
const PHYS_TICKS := 120

const ANCHOR_START_Y := 1.0   # 吊り点の初期高さ（リング上端）
const ANCHOR_LOW_Y := 0.55    # 下降の到達高さ（リング上端）
const ANCHOR_LIFT_Y := 0.95   # 上昇の到達高さ

const OFFSETS := [-0.03, -0.015, 0.0, 0.015, 0.03]  # 横方向のずれ（m）
const REPEATS := 1
# 金具の輪の平面： "XY"（リングと同じ平面）/ "YZ"（リングと直交）
const HOOK_PLANES := ["XY", "YZ"]

var world: Node3D
var ring: RigidBody3D
var anchor: AnimatableBody3D
var plate: RigidBody3D
var hook_center_world := Vector3.ZERO
var offset_x := 0.0
var step := 0
var frame := 0
var results: Array = []
var run_queue: Array = []
var hook_plane := "XY"
var plate_back_z := -0.05
var plate_back_rest_y := 0.0

func _initialize() -> void:
	for p in HOOK_PLANES:
		for o in OFFSETS:
			for r in REPEATS:
				run_queue.append({"plane": p, "offset": o})
	_start_next_run()

func _start_next_run() -> void:
	if world != null:
		world.queue_free()
		world = null
	if run_queue.is_empty():
		_print_summary()
		quit()
		return
	var job: Dictionary = run_queue.pop_front()
	hook_plane = job["plane"]
	offset_x = job["offset"]
	_build_scene()
	step = 0
	frame = 0

func _build_scene() -> void:
	world = Node3D.new()
	root.add_child(world)

	# 台座（手前の支点で回転する板）
	var pivot := StaticBody3D.new()
	pivot.position = Vector3(0, 0.5, 0.06)
	world.add_child(pivot)
	var pivot_shape := CollisionShape3D.new()
	var pivot_box := BoxShape3D.new()
	pivot_box.size = Vector3(0.02, 0.02, 0.02)
	pivot_shape.shape = pivot_box
	pivot.add_child(pivot_shape)

	plate = RigidBody3D.new()
	plate.mass = PLATE_MASS
	plate.position = Vector3(0, 0.5, 0)
	world.add_child(plate)
	var plate_shape := CollisionShape3D.new()
	var plate_box := BoxShape3D.new()
	plate_box.size = Vector3(0.3, 0.01, 0.12)
	plate_shape.shape = plate_box
	plate.add_child(plate_shape)
	# 金具（輪）を台座の上に立てる。台座の原点からの相対位置
	_add_torus_shapes(plate, Vector3(0, 0.03, 0), HOOK_R, HOOK_TUBE, hook_plane)

	# 台座の手前の支点（ヒンジ）。ヒンジ軸は X 方向
	var hinge := HingeJoint3D.new()
	hinge.transform = Transform3D(Basis(Vector3(0, 0, 1), -PI / 2.0), Vector3(0, 0.5, 0.06))
	world.add_child(hinge)
	hinge.node_a = hinge.get_path_to(plate)
	hinge.node_b = hinge.get_path_to(pivot)

	# 奥側を支えるレール（静止）
	var rail := StaticBody3D.new()
	rail.position = Vector3(0, 0.4875, -0.05)
	world.add_child(rail)
	var rail_shape := CollisionShape3D.new()
	var rail_box := BoxShape3D.new()
	rail_box.size = Vector3(0.3, 0.015, 0.02)
	rail_shape.shape = rail_box
	rail.add_child(rail_shape)
	plate_back_rest_y = 0.5

	# リング（トーラス）
	ring = RigidBody3D.new()
	ring.mass = RING_MASS
	ring.continuous_cd = true
	ring.position = Vector3(offset_x, ANCHOR_START_Y - RING_R, 0)
	world.add_child(ring)
	_add_torus_shapes(ring, Vector3.ZERO, RING_R, RING_TUBE, "XY")

	# 吊り点（チェーンの下端に相当）
	anchor = AnimatableBody3D.new()
	anchor.sync_to_physics = true
	anchor.position = Vector3(offset_x, ANCHOR_START_Y, 0)
	world.add_child(anchor)
	var anchor_shape := CollisionShape3D.new()
	var anchor_sphere := SphereShape3D.new()
	anchor_sphere.radius = 0.005
	anchor_shape.shape = anchor_sphere
	anchor.add_child(anchor_shape)

	var pin := PinJoint3D.new()
	pin.position = Vector3(offset_x, ANCHOR_START_Y, 0)
	world.add_child(pin)
	pin.node_a = pin.get_path_to(anchor)
	pin.node_b = pin.get_path_to(ring)

	hook_center_world = plate.global_position + Vector3(0, 0.03, 0)

func _add_torus_shapes(obj: Node3D, offset: Vector3, R: float, tube: float, plane: String) -> void:
	# plane が "XY" なら XY 平面、"YZ" なら YZ 平面に輪を置く
	var u := Vector3(1, 0, 0)
	var v := Vector3(0, 1, 0) if plane == "XY" else Vector3(0, 0, 1)
	var seg_len := 2.0 * R * sin(PI / SEG)
	for i in SEG:
		var a := TAU * (i + 0.5) / SEG
		var pos := offset + u * (R * cos(a)) + v * (R * sin(a))
		var t := -u * sin(a) + v * cos(a)
		var cs := CollisionShape3D.new()
		var cap := CapsuleShape3D.new()
		cap.radius = tube
		cap.height = seg_len + 2.0 * tube
		cs.shape = cap
		cs.transform = Transform3D(Basis(Quaternion(Vector3.UP, t)), pos)
		obj.add_child(cs)

var min_dist := 99.0
var max_back := -99.0
var min_ring_y := 99.0

func _physics_process(_delta: float) -> bool:
	if world == null:
		return false
	frame += 1
	if ring.is_inside_tree():
		min_dist = min(min_dist, ring.global_position.distance_to(hook_center_world))
		min_ring_y = min(min_ring_y, ring.global_position.y)
		var b := (plate.global_transform * Vector3(0, 0, plate_back_z)).y - 0.5
		max_back = max(max_back, b)
	var t := 0.0
	# 段階：0 待機 / 1 下降 / 2 保持 / 3 上昇 / 4 保持
	if step == 0:
		anchor.position.y = ANCHOR_START_Y
		if frame >= 60:
			step = 1
			frame = 0
	elif step == 1:
		t = float(frame) / 120.0
		anchor.position.y = lerp(ANCHOR_START_Y, ANCHOR_LOW_Y, clamp(t, 0.0, 1.0))
		if frame >= 120:
			step = 2
			frame = 0
	elif step == 2:
		if frame >= 60:
			step = 3
			frame = 0
	elif step == 3:
		t = float(frame) / 120.0
		anchor.position.y = lerp(ANCHOR_LOW_Y, ANCHOR_LIFT_Y, clamp(t, 0.0, 1.0))
		if frame >= 120:
			step = 4
			frame = 0
	elif step == 4:
		if frame >= 60:
			_record_result()
			_start_next_run()
	return false

func _record_result() -> void:
	# 台座の奥側の持ち上がり量（m）
	var back_world := plate.global_transform * Vector3(0, 0, plate_back_z)
	var back_lift := back_world.y - (plate_back_rest_y + 0.0)
	# リングと金具の距離
	var dist := ring.global_position.distance_to(hook_center_world)
	var engaged := back_lift > 0.02 and dist < 0.12
	results.append({
		"offset": offset_x,
		"back_lift_m": snapped(back_lift, 0.0001),
		"ring_hook_dist_m": snapped(dist, 0.0001),
		"engaged": engaged,
	})
	print("plane=%s offset=%.3f back_lift=%.4f max_back=%.4f min_dist=%.4f min_ring_y=%.4f ring_hook_dist=%.4f engaged=%s" % [hook_plane, offset_x, back_lift, max_back, min_dist, min_ring_y, dist, str(engaged)])
	min_dist = 99.0
	max_back = -99.0
	min_ring_y = 99.0

func _print_summary() -> void:
	var ok := 0
	for r in results:
		if r["engaged"]:
			ok += 1
	print("SUMMARY runs=%d engaged=%d" % [results.size(), ok])
