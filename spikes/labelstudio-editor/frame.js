import { mountEditor } from "./mount.js";

const large = new URLSearchParams(location.search).has("large");
const reply = (kind, data) => parent.postMessage({ kind, ...data }, location.origin);
try {
  const editor = await mountEditor(document.getElementById("label-editor"), {
    width: large ? 4000 : 1200, height: large ? 3000 : 900,
  });
  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin || event.source !== parent || event.data?.kind !== "editor-export") return;
    try {
      reply("editor-result", { data: editor.snapshot() });
    } catch (error) {
      reply("editor-error", { error: error.message });
    }
  });
} catch (error) {
  reply("editor-error", { error: error.message });
}
