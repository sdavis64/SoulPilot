import assert from "node:assert/strict"
import { snapshot } from "./test_onroad_layout.mjs"
import { editorSnapshot, projectionPayload, withLook } from "../web/js/projection-layout.js"
import { OnroadLayoutPage, validDocument, validSnapshot } from "../web/js/onroad-layout.js"
import { exportLayout, importLayout } from "../web/js/layout-backup.js"

// The two StarPort looks share one saved document, and the editor only ever shows and changes the picked one.
const copy = (value) => JSON.parse(JSON.stringify(value))
const native = snapshot()
const metadata = copy(native.metadata.profiles.large)
for (const widget of Object.values(metadata.widgets)) for (const field of ["bounds", "anchorShift", "expandable"]) delete widget[field]
metadata.widgets.car_exit = { label: "Exit to car", kind: "car_exit", width: 96, height: 96, colors: {}, required: true, frontmost: true,
  opacity: { min: 25, max: 100, default: 75 }, backgroundToggle: true, default: { x: 30, y: 900, enabled: true, opacity: 75, background: false } }
const mzd = (id, label, x, y, width, height, extra = {}) => { metadata.widgets[id] = { label, kind: id, look: "MZD", width, height, colors: {}, note: label, default: { x, y, enabled: true }, ...extra } }
mzd("mzd_pip_left", "Left blind spot camera", 40, 400, 320, 320)
mzd("mzd_panel", "Bottom panel", 30, 850, 1800, 200, { bounds: { x: 30, y: 850, width: 1800, height: 200 } })
mzd("mzd_speed", "Speed and cruise", 66, 50, 405, 251)
mzd("mzd_top", "Directions, temperature, clock", 1300, 56, 450, 600)
mzd("mzd_exit", "Exit to car", 1317, 45, 96, 96, { required: true })
metadata.looks = ["Classic", "MZD"]
const mzdIds = Object.keys(metadata.widgets).filter(id => id.startsWith("mzd_"))
metadata.widgetOrder = [...(metadata.widgetOrder || Object.keys(native.metadata.profiles.large.widgets)), ...mzdIds, "car_exit"]
const widgets = Object.fromEntries(Object.entries(metadata.widgets).map(([id, widget]) => [id,
  { ...widget.default, ...(widget.resizable ? { size: widget.resizable.default } : {}) }]))
const doc = { version: 7, canvas: { width: metadata.width, height: metadata.height }, look: "Classic", speedColor: true, speedAmber: 5, speedRed: 15, widgets }
const raw = { version: 1, document: doc, defaults: copy(doc), metadata, revision: "looks", editable: true, valid: true,
  screen: { width: 800, height: 480, margin_width: 0, margin_height: 0 },
  colors: { palette: native.document.palette, widgetColors: native.document.widgetColors.large, roadColors: {} } }
const data = editorSnapshot(raw)
assert.equal(validSnapshot(data), true)
assert.equal(data.document.look, "Classic")
for (const bad of [{ look: "Tesla" }, { speedColor: 1 }, { speedAmber: 0 }, { speedRed: 31 }, { speedAmber: 5.5 }, { speedAmber: 16 }])
  assert.equal(validDocument({ ...data.document, ...bad }, data.metadata), false, JSON.stringify(bad))
const plain = copy(data.metadata)
delete plain.profiles.large.looks
assert.equal(validDocument({ ...data.document, look: "MZD" }, plain), false, "a screen the look does not fit stays on Classic")
assert.equal(withLook(plain.profiles.large, data.document), plain.profiles.large)

const editor = (source = data) => {
  const vm = { ...OnroadLayoutPage.setup({ mode: "local", projection: true, unauthorized() { } }), projection: true, mode: "local", $emit() { }, $refs: {}, $nextTick() { } }
  for (const [key, getter] of Object.entries(OnroadLayoutPage.computed)) Object.defineProperty(vm, key, { get: () => getter.call(vm) })
  for (const [key, method] of Object.entries(OnroadLayoutPage.methods)) vm[key] = method.bind(vm)
  for (const feed of [vm.artFeed, vm.backdropFeed]) { feed.start = () => { feed.active = true }; feed.update = () => { }; feed.stop = () => { } }
  Object.assign(vm.state, { status: "ready", data: copy(source), profile: "large", selected: "current_speed", draft: copy(source.document) })
  return vm
}
const vm = editor()
assert.deepEqual(vm.projectionLookRow().choices, ["Classic", "MZD"])
assert.ok(vm.widgets.length && vm.widgets.every(widget => !widget.id.startsWith("mzd_")))
assert.equal(vm.layerWidgets[0].id, "car_exit")
const classic = copy(vm.state.draft.layouts.large)

vm.setProjectionLook("MZD")
assert.equal(vm.state.draft.look, "MZD")
assert.deepEqual(vm.widgets.map(widget => widget.id), mzdIds)
assert.equal(vm.layerWidgets[0].id, "mzd_exit")
assert.equal(vm.layerFixed("mzd_exit"), true, "the exit button stays in front")
assert.ok(mzdIds.includes(vm.state.selected), "an off-look widget is not left selected")
assert.equal(vm.previewHidden("current_speed"), true)
assert.equal(vm.previewHidden("mzd_exit"), false)
assert.ok(vm.renderWidgets.every(widget => widget.look === "MZD"))
assert.equal(vm.projectionHasPipWidget, true)

vm.changePosition("mzd_speed", 200, 100)
vm.changePosition("mzd_panel", 30, 400)
assert.deepEqual([vm.layout.mzd_speed.x, vm.layout.mzd_speed.y, vm.layout.mzd_panel.y], [200, 100, 850], "the bottom panel is locked")
vm.setOverLimit("speedAmber", 20)
assert.deepEqual([vm.state.draft.speedAmber, vm.state.draft.speedRed], [20, 20], "red moves up with amber")
vm.setOverLimit("speedRed", 8)
assert.deepEqual([vm.state.draft.speedAmber, vm.state.draft.speedRed], [8, 8])
vm.setOverLimit("speedRed", 31)
assert.equal(vm.state.draft.speedRed, 8)
vm.setSpeedColor("Off")
vm.state.selected = "mzd_top"
vm.setClock24Hour({ target: { checked: true } })
assert.equal(vm.state.draft.clock24Hour, true)
vm.reorderLayer("mzd_speed", "mzd_top")
assert.equal(vm.state.draft.widgetOrder.large.at(-1), "car_exit")
assert.deepEqual(vm.layerWidgets.map(widget => widget.id).slice(0, 2), ["mzd_exit", "mzd_speed"])
assert.equal(validDocument(vm.state.draft, vm.state.data.metadata), true)
const sent = projectionPayload({ document: vm.state.draft }, vm.state.data.metadata).document
assert.deepEqual([sent.look, sent.speedColor, sent.speedAmber, sent.speedRed, sent.widgets.mzd_speed.x], ["MZD", false, 8, 8, 200])
assert.deepEqual(editorSnapshot({ ...raw, document: sent }).document, { ...vm.state.draft }, "saved values come back unchanged")

vm.setProjectionLook("Classic")
for (const [id, placement] of Object.entries(classic)) if (!id.startsWith("mzd_")) assert.deepEqual(vm.layout[id], placement)
assert.equal(vm.layout.mzd_speed.x, 200)
vm.changePosition("driver_monitor", 300, 300)
vm.resetLayout()
assert.deepEqual(vm.layout.driver_monitor, data.defaults.layouts.large.driver_monitor)
assert.equal(vm.layout.mzd_speed.x, 200, "resetting one look leaves the other alone")
assert.equal(validDocument(vm.state.draft, vm.state.data.metadata), true)
vm.undo(); vm.undo(); vm.undo()
assert.equal(vm.state.draft.look, "MZD")
assert.ok(vm.widgets.every(widget => widget.id.startsWith("mzd_")))
vm.resetLayout()
assert.equal(vm.layout.mzd_speed.x, 66)

// Backups carry both looks; one saved before the MZD look existed leaves that layout alone.
const target = copy(data.document)
target.layouts.large.mzd_speed.x = 150
const file = { screen: "projection", document: exportLayout({ ...copy(data.document), look: "MZD", speedAmber: 20, speedRed: 25 }, "projection", data.metadata) }
const loaded = importLayout(target, data.defaults, "projection", data.metadata, file)
assert.deepEqual([loaded.document.look, loaded.document.speedAmber, loaded.document.speedRed, loaded.document.layouts.large.mzd_speed.x], ["MZD", 20, 25, 66])
const older = copy(file)
for (const id of mzdIds) delete older.document.layouts.large[id]
for (const key of ["look", "speedColor", "speedAmber", "speedRed"]) delete older.document[key]
const kept = importLayout(target, data.defaults, "projection", data.metadata, older)
assert.deepEqual(kept.missing, [])
assert.equal(kept.document.layouts.large.mzd_speed.x, 150)
assert.equal(kept.document.layouts.large.mzd_speed.enabled, true)
assert.equal(projectionPayload({ document: kept.document }, data.metadata).document.look, "Classic")
console.log("StarPort looks: separate layouts, locked panel, speed color, reset, undo and backups passed")
process.exit(0)
