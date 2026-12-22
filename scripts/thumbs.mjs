// Draws the small pictures of the example machines, from the same 3D models the page shows: node scripts/thumbs.mjs http://127.0.0.1:8787
// Needs `bonkbuild serve` running there. Run it again when web/examples.json, the looks or the parts change.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { close, js, send, until } from "../tests/chrome.mjs";

const out = new URL("../web/examples/", import.meta.url), list = JSON.parse(readFileSync(new URL("../web/examples.json", import.meta.url)));
mkdirSync(out, { recursive: true });
await send("Emulation.setDeviceMetricsOverride", { width: 900, height: 700, deviceScaleFactor: 2, mobile: false });
await send("Page.navigate", { url: process.argv[2] }); await new Promise((r) => setTimeout(r, 800));
await until("the page", `/Ready/.test(document.getElementById("status")?.textContent)`);
for (const { label, goal } of list) {
  const name = label.toLowerCase().replaceAll(" ", "-");
  const picture = await js(`(async () => {
    const { View } = await import("./view3d.js"), { call } = await import("./engine.js");
    const r = await call({ op: "solve", goal: ${JSON.stringify(goal)}, exclude: [] }), { model } = await call({ op: "model", spec: r.spec, key: r.builds[0].key });
    const c = document.createElement("canvas"); c.style.cssText = "position:fixed;left:0;top:0;width:96px;height:84px;z-index:99"; document.body.append(c);
    const v = new View(c, { plain: true }); await v.show(model); v.settling = 0; v.k = 0; v.place(); v.renderer.render(v.scene, v.camera);
    const url = c.toDataURL("image/webp", 0.9); v.renderer.dispose(); v.renderer.forceContextLoss(); c.remove(); return url; })()`);
  writeFileSync(new URL(`${name}.webp`, out), Buffer.from(picture.split(",")[1], "base64")); console.log(name);
}
await close(); process.exit(0);
