import { fixture, labels, toLabelStudio, toPixels } from "./annotations.js";

const config = `<View>
  <Image name="image" value="$image" zoom="true" zoomControl="true" />
  <RectangleLabels name="box" toName="image"><Label value="${labels.rectanglelabels}" background="#ef5e42" hotkey="1" /></RectangleLabels>
  <PolygonLabels name="polygon" toName="image"><Label value="${labels.polygonlabels}" background="#41a66b" hotkey="2" /></PolygonLabels>
  <BrushLabels name="mask" toName="image"><Label value="${labels.brushlabels}" background="#2c8df0" hotkey="3" /></BrushLabels>
</View>`;

async function loadEditor() {
  // Label Studio Community enables this flag in stale_feature_flags.py.
  // Keep imported brush masks at natural size during serialization.
  window.APP_SETTINGS = {
    feature_flags: { fflag_feat_front_lsdv_4583_multi_image_segmentation_short: true },
  };
  const folder = new URL("/label-studio/", location.origin);
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = new URL("main.css", folder);
  document.head.append(css);
  const script = document.createElement("script");
  script.type = "module";
  script.src = new URL("main.js", folder);
  await new Promise((resolve, reject) => {
    script.onload = resolve;
    script.onerror = () => reject(new Error("편집기 파일을 찾지 못했습니다. npm run prepare-editor를 실행하세요."));
    document.head.append(script);
  });
}

export async function mountEditor(root, { width, height }) {
  await loadEditor();
  const ls = new window.LabelStudio(root, {
    config,
    interfaces: ["panel", "side-column"],
    instanceOptions: { reactVersion: "v18" },
    task: {
      id: 1,
      data: { image: `/sample-${width}.jpg` },
      annotations: [{ id: 1, result: toLabelStudio(fixture(width, height)) }],
      predictions: [],
    },
  });
  function snapshot() {
    const selected = ls.store?.annotationStore?.selected;
    if (!selected) throw new Error("편집기가 준비되는 중입니다.");
    const raw = selected.serializeAnnotation();
    return { raw, pixels: toPixels(raw, width, height) };
  }
  return { snapshot };
}
