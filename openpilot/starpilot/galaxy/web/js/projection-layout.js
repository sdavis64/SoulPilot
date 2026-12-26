// Translate the independent AA placement document into the existing editor model.
const clone = (value) => JSON.parse(JSON.stringify(value))
// Text below the Android Auto lead line, matching projection_layout.LEAD_INFO_CHOICES.
export const LEAD_INFO = ["Off", "Distance", "Speed", "Relative speed"]
// The road camera on the car screen, matching projection_layout.CAMERA_VIEW_CHOICES.
export const CAMERA_VIEWS = ["Same as comma", "Auto", "Standard", "Wide"]
// How the road video is dimmed on the car screen, matching projection_video.CHOICES.
export const VIDEO_LOOKS = ["Vignette", "Off"]
// The two looks, matching projection_mzd.LOOKS. Each keeps its own widgets in the one saved layout.
export const CLASSIC = "Classic", MZD = "MZD"
// mph over the limit at which the MZD speed turns amber, then red, matching projection_mzd.OVER_LIMIT_RANGE.
export const OVER_LIMIT = { min: 1, max: 30, amber: 5, red: 15 }
const overLimit = (value, fallback) => Number.isInteger(value) && value >= OVER_LIMIT.min && value <= OVER_LIMIT.max ? value : fallback
const mzdFields = (value) => ({ look: value.look === MZD ? MZD : CLASSIC, speedColor: value.speedColor !== false,
  speedAmber: overLimit(value.speedAmber, OVER_LIMIT.amber), speedRed: overLimit(value.speedRed, OVER_LIMIT.red) })

export const lookOf = (widget) => widget?.look === MZD ? MZD : CLASSIC

// Only the picked look's widgets show. Its exit button is always in front, like the Classic one.
export function withLook(profile, document) {
  if (!profile?.looks) return profile
  const look = document?.look === MZD ? MZD : CLASSIC
  return { ...profile, widgets: Object.fromEntries(Object.entries(profile.widgets).map(([id, widget]) => [id,
    lookOf(widget) !== look ? { ...widget, hidden: true } : widget.kind === "mzd_exit" ? { ...widget, frontmost: true } : widget])) }
}

// projection_onroad draws the SoulPilot name image, 30 px high, at (width - 216, height - 88).
export const PROJECTION_WORDMARK = { right: 216, bottom: 88, width: 176, height: 30 }

export function editorSnapshot(raw) {
  if (!raw || raw.version !== 1 || !raw.screen || !raw.metadata || !raw.document || !raw.defaults)
    throw new Error(raw?.reason || "Connect Android Auto once to obtain the actual screen.")
  const colors = raw.colors
  const document = (value) => {
    if (![4, 5, 6, 7].includes(value.version) || value.canvas?.width !== raw.metadata.width || value.canvas?.height !== raw.metadata.height)
      throw new Error("The saved StarPort layout does not match its screen. Reload before editing.")
    return { version: 8, clock24Hour: value.clock24Hour === true, largeUiGammaTrial: value.largeUiGammaTrial === true, blindSpotBorder: value.blindSpotBorder === true, signalBorder: value.signalBorder === true, blindSpotCamera: value.blindSpotCamera === true, hidePersonalityAlerts: value.hidePersonalityAlerts === true, wheelPedalFeedback: value.wheelPedalFeedback === true, leadIndicator: value.leadIndicator === true, mapNorthUp: value.mapNorthUp === true, leadInfo: LEAD_INFO.includes(value.leadInfo) ? value.leadInfo : "Off", cameraView: CAMERA_VIEWS.includes(value.cameraView) ? value.cameraView : CAMERA_VIEWS[0], videoLook: VIDEO_LOOKS.includes(value.videoLook) ? value.videoLook : VIDEO_LOOKS[0], ...mzdFields(value), speedSources: value.speedSources === true, speedSourcesCard: value.speedSourcesCard === true, speedAlign: ["center", "right"].includes(value.speedAlign) ? value.speedAlign : "left", showMaxSpeed: value.showMaxSpeed !== false, hideCurrentSpeed: value.hideCurrentSpeed === true, ...(value.widgetOrder ? { widgetOrder: { large: clone(value.widgetOrder) } } : {}), palette: clone(colors.palette), layouts: { large: clone(value.widgets) },
      widgetColors: { large: clone(colors.widgetColors) }, roadColors: { large: clone(colors.roadColors) } }
  }
  return { ...raw, projection: true, activeProfile: "large", document: document(raw.document), defaults: document(raw.defaults),
    metadata: { projection: true, profiles: { large: clone(raw.metadata) },
      paletteFields: Object.entries(colors.palette).map(([id, value]) => ({ id, label: id, default: value })),
      roadColorFields: [{ id: "path", label: "Path", default: "#30FF9CFF" },
        { id: "pathEdge", label: "Path edges", default: "#00FF40FF" }, { id: "laneLines", label: "Lane lines", default: "#FFFFFFFF" }] } }
}

export function projectionPayload(body, metadata) {
  return { revision: body.revision, document: { version: 7,
    canvas: { width: metadata.profiles.large.width, height: metadata.profiles.large.height },
    clock24Hour: body.document.clock24Hour === true,
    largeUiGammaTrial: body.document.largeUiGammaTrial === true,
    blindSpotBorder: body.document.blindSpotBorder === true,
    signalBorder: body.document.signalBorder === true,
    blindSpotCamera: body.document.blindSpotCamera === true,
    hidePersonalityAlerts: body.document.hidePersonalityAlerts === true,
    wheelPedalFeedback: body.document.wheelPedalFeedback === true,
    leadIndicator: body.document.leadIndicator === true,
    mapNorthUp: body.document.mapNorthUp === true,
    leadInfo: LEAD_INFO.includes(body.document.leadInfo) ? body.document.leadInfo : "Off",
    cameraView: CAMERA_VIEWS.includes(body.document.cameraView) ? body.document.cameraView : CAMERA_VIEWS[0],
    videoLook: VIDEO_LOOKS.includes(body.document.videoLook) ? body.document.videoLook : VIDEO_LOOKS[0],
    ...mzdFields(body.document),
    speedSources: body.document.speedSources === true,
    speedSourcesCard: body.document.speedSourcesCard === true,
    speedAlign: ["center", "right"].includes(body.document.speedAlign) ? body.document.speedAlign : "left",
    showMaxSpeed: body.document.showMaxSpeed !== false,
    hideCurrentSpeed: body.document.hideCurrentSpeed === true,
    ...(body.document.widgetOrder?.large ? { widgetOrder: clone(body.document.widgetOrder.large) } : {}),
    widgets: clone(body.document.layouts.large) } }
}
