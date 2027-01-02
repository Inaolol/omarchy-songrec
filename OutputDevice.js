function nodeProps(node) {
  return node && node.ready && node.properties ? node.properties : {}
}

function sinkTextBlob(node, props) {
  return [
    node && node.name,
    node && node.description,
    node && node.nickname,
    node && node.nick,
    props["device.api"],
    props["device.bus"],
    props["device.icon-name"],
    props["device.product.name"],
    props["node.description"],
    props["node.nick"]
  ].map(function(part) {
    return String(part || "")
  }).join(" ").toLowerCase()
}

function isBluetoothSink(node, props, blob) {
  var name = String(node && node.name || "").toLowerCase()
  var api = String(props["device.api"] || "").toLowerCase()
  var bus = String(props["device.bus"] || "").toLowerCase()
  return name.indexOf("bluez_output") === 0
    || name.indexOf("bluez") !== -1
    || api.indexOf("bluez") !== -1
    || bus === "bluetooth"
    || blob.indexOf("bluetooth") !== -1
}

function isHeadphonesSink(port, blob) {
  if (port && port.headphones !== undefined) return !!port.headphones
  return /headphone|headset|earbud|earphone|airpod/.test(blob)
}

function classifyOutput(node, port) {
  if (!node) {
    return port && port.headphones === true ? "headphones" : "speakers"
  }
  var props = nodeProps(node)
  var blob = sinkTextBlob(node, props)
  if (isBluetoothSink(node, props, blob)) return "bluetooth"
  if (isHeadphonesSink(port, blob)) return "headphones"
  return "speakers"
}

function outputIconFor(kind) {
  if (kind === "bluetooth") return "󰂯"
  if (kind === "headphones") return "󰋋"
  return "󰕾"
}

if (typeof module !== "undefined") {
  module.exports = {
    classifyOutput: classifyOutput,
    outputIconFor: outputIconFor
  }
}
