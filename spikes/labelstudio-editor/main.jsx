import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const params = new URLSearchParams(location.search);
const direct = params.has("direct");
const large = params.has("large");
const dimensions = large ? { width: 4000, height: 3000 } : { width: 1200, height: 900 };
const frameUrl = `/editor.html${large ? "?large" : ""}`;

function download(name, value) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const link = Object.assign(document.createElement("a"), { href: url, download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function App() {
  const frame = useRef(null);
  const root = useRef(null);
  const editor = useRef(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  function receive(data) {
    setResult(data);
    setError("");
  }

  useEffect(() => {
    if (direct) {
      import("./mount.js")
        .then(({ mountEditor }) => mountEditor(root.current, dimensions))
        .then((value) => { editor.current = value; })
        .catch((reason) => setError(reason.message));
      return;
    }
    function onMessage(event) {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow) return;
      if (event.data?.kind === "editor-result") receive(event.data.data);
      if (event.data?.kind === "editor-error") setError(event.data.error);
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  function exportResult() {
    try {
      if (direct) {
        if (!editor.current) throw new Error("편집기가 준비되는 중입니다.");
        receive(editor.current.snapshot());
      } else {
        frame.current.contentWindow.postMessage({ kind: "editor-export" }, location.origin);
      }
    } catch (reason) {
      setError(reason.message);
    }
  }

  return <main className="host">
    <header className="host-header">
      <div>
        <h1>라벨 편집 실험</h1>
        <p id="style-probe">모두비전 호스트 · {dimensions.width} × {dimensions.height} · {direct ? "직접 삽입" : "iframe"}</p>
      </div>
      <nav aria-label="실험 모드">
        <a href={direct ? (large ? "/?large" : "/") : large ? "/?large&direct" : "/?direct"}>{direct ? "iframe" : "직접 삽입"}</a>
        <a href={large ? (direct ? "/?direct" : "/") : direct ? "/?large&direct" : "/?large"}>{large ? "1.08 MP" : "12 MP"}</a>
        <button type="button" onClick={exportResult}>JSON 읽기</button>
      </nav>
    </header>
    {direct ? <div className="editor" ref={root} /> : <iframe className="editor" title="Label Studio" ref={frame} src={frameUrl} />}
    {error && <p role="alert">{error}</p>}
    {result && <section className="results" aria-label="편집 결과">
      <h2>원본 픽셀 좌표</h2>
      <button type="button" onClick={() => download("pixel-annotations.json", result.pixels)}>픽셀 JSON 다운로드</button>
      <button type="button" onClick={() => download("label-studio-results.json", result.raw)}>Label Studio JSON 다운로드</button>
      <pre id="result">{JSON.stringify(result.pixels, (key, value) => key === "rle" ? `[${value.length}바이트 · 다운로드에 포함]` : value, 2)}</pre>
    </section>}
  </main>;
}

createRoot(document.getElementById("root")).render(<App />);
