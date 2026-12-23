// Designs a drone through the page of a running `bonkbuild serve`, with a picture and a logo, and enters bench results.
// node tests/design_smoke.mjs http://127.0.0.1:8787 picture.png logo.png [screenshot folder]
import { writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { close, js, problems, send, until } from "./chrome.mjs";

const [url, picture, logo, shots] = process.argv.slice(2);
const shot = async (name, width = 1440, height = 900) => {
  if (!shots) return;
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false }); await new Promise((r) => setTimeout(r, 700));
  writeFileSync(join(shots, `${name}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).data, "base64"));
};
const attach = async (id, path) => {
  const { result } = await send("Runtime.evaluate", { expression: `document.getElementById("${id}")` });
  await send("DOM.setFileInputFiles", { files: [resolve(path)], objectId: result.objectId });
};
const type = (id, value, event = "input") => js(`{ const e = document.getElementById(${JSON.stringify(id)}); e.value = ${JSON.stringify(value)}; e.dispatchEvent(new Event("${event}")); }`);
const state = (t) => `document.querySelector(".state")?.textContent === "${t}"`;

let failed = 0;
try {
  await send("Page.navigate", { url });
  await until("the design form is there", `!!document.getElementById("look")`);
  await js(`document.querySelector(".looks button").click()`);
  const weight = await js(`document.querySelector("#numbers div:nth-child(3) dd").textContent`);
  await until("a design without any wishes finishes", `!!document.querySelector(".state")`, 300000);
  await type("look", "faceted, hex vents"); await attach("image", picture); await attach("mark", logo);
  await js(`document.getElementById("tab-design").click(); document.querySelector(".looks button").click()`);
  await until("progress is shown", `document.querySelectorAll(".log li").length > 4`);
  await shot("running");
  await until("a design with a picture and a logo finishes", `!!document.querySelector(".state")`, 300000);
  console.log("     state:", await js(`document.querySelector(".state").textContent`), "| look:", await js(`[...document.querySelectorAll("#designBody .quiet")].find((e) => e.textContent.startsWith("The look"))?.textContent`));
  console.log("     weight before and after:", weight, await js(`document.querySelector("#numbers div:nth-child(3) dd").textContent`));
  await shot("design"); await shot("design_whole", 1440, 5200); await shot("design_phone", 390, 5200);
  await js(`scrollTo(0, 0)`); await shot("top");
  await type("bench-short", "9000", "change");
  await until("a result without a name is refused", `document.querySelector("#designBody [role=alert]").textContent.includes("name")`);
  await type("who", "Ada"); await type("bench-short", "9000", "change");
  await until("a good result is accepted", `document.querySelector(".measured").classList.contains("met")`);
  await type("bench-cable_1", "no", "change");
  await until("a bad result fails the design", state("Failed"));
  if (await js(`!document.querySelector(".sign button").disabled`)) throw new Error("it can be signed although a test failed");
  await js(`[...document.querySelectorAll("#examples button")].find((b) => b.textContent === "Desk arm").click()`);
  await until("a machine without a design says so", `document.getElementById("designBody").textContent.includes("nothing to design")`);
  await js(`[...document.querySelectorAll("#examples button")].find((b) => b.textContent === "Indoor swarm").click()`);
  await until("coming back finds the design again", state("Failed"));
  await js(`[...document.querySelectorAll("#examples button")].find((b) => b.textContent === "Mapping rover").click()`);
  await until("the rover has its own form", `!!document.querySelector(".looks") && document.getElementById("machine").textContent.includes("Romi") && !document.getElementById("mark")`);
  await js(`document.querySelector(".looks button").click()`);
  await until("the rover's design finishes", `!!document.querySelector(".state")`, 600000);
  console.log("     state:", await js(`document.querySelector(".state").textContent + " | " + [...document.querySelectorAll("#designBody .check")].map((e) => e.children[0].textContent + " " + e.children[1].textContent).join("; ")`));
  await js(`scrollTo(0, 0)`); await shot("rover");
  await js(`document.getElementById("goal").value = "Indoor swarm drone under 120 mm, more than 7 min of flight, under $160 each, optical flow and ToF, ESP-NOW, 10 drones. I have a 3D printer"; document.getElementById("go").click()`);
  await until("the printed frame is part of the offer", `document.querySelector(".looks p")?.textContent.includes("frame has to be printed")`);
  await js(`document.querySelector(".looks button").click()`);
  await until("the design with a printed frame finishes", `!!document.querySelector(".state")`, 600000);
  console.log("     state:", await js(`document.querySelector(".state").textContent + " | " + [...document.querySelectorAll("#designBody .check")].map((e) => e.children[0].textContent + " " + e.children[1].textContent).join("; ")`));
  await js(`scrollTo(0, 0)`); await shot("frame"); await shot("frame_whole", 1440, 5600);
  if (problems.length) throw new Error(`the console reported:\n${problems.join("\n")}`);
  console.log("ok   nothing in the console");
} catch (e) { failed = 1; console.error(`FAIL ${e.message}\n${problems.join("\n")}`); }
await close();
process.exit(failed);
