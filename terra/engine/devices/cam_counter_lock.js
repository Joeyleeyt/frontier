// 'cam_counter_lock' (camtext): camera-only device — the motion lives in engine/camera.js (Rig: MOVES / kicks / locks); this module
// only exists so the page loads the beat quietly. Fields: see devices/README_camtext.md.
export function create() { return { update() {}, dispose() {} }; }
