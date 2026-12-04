import { decode, encode } from "@thi.ng/rle-pack";

export const labels = {
  rectanglelabels: "상자 결함",
  polygonlabels: "다각형 결함",
  brushlabels: "마스크 결함",
};

const tags = { rectanglelabels: "box", polygonlabels: "polygon", brushlabels: "mask" };
const bytes = (json) => new TextEncoder().encode(JSON.stringify(json)).length;

export function fixture(width, height) {
  const x = (fraction) => Math.round(width * fraction);
  const y = (fraction) => Math.round(height * fraction);
  const mask = new Uint8Array(width * height * 4);
  for (let row = y(0.66); row < y(0.70); row++) {
    mask.fill(255, (row * width + x(0.55)) * 4, (row * width + x(0.63)) * 4);
  }
  return {
    width, height,
    regions: [
      { id: "seed-box", type: "rectanglelabels", label: labels.rectanglelabels,
        x: x(0.16), y: y(0.23), width: x(0.14), height: y(0.17), rotation: 0 },
      { id: "seed-poly", type: "polygonlabels", label: labels.polygonlabels,
        points: [[x(0.47), y(0.23)], [x(0.62), y(0.28)], [x(0.52), y(0.44)]] },
      { id: "seed-mask", type: "brushlabels", label: labels.brushlabels, rle: Array.from(encode(mask, mask.length)) },
    ],
  };
}

export function toLabelStudio({ width, height, regions }) {
  return regions.map((region) => {
    const { id, type, label } = region;
    const value = { [type]: [label] };
    if (type === "rectanglelabels") {
      Object.assign(value, {
        x: region.x * 100 / width, y: region.y * 100 / height,
        width: region.width * 100 / width, height: region.height * 100 / height, rotation: region.rotation,
      });
    } else if (type === "polygonlabels") {
      value.points = region.points.map(([x, y]) => [x * 100 / width, y * 100 / height]);
    } else {
      Object.assign(value, { format: "rle", rle: region.rle });
    }
    return {
      id, type, origin: "manual", from_name: tags[type], to_name: "image",
      original_width: width, original_height: height, image_rotation: 0, value,
    };
  });
}

export function toPixels(results, width, height) {
  const regions = results.map(({ id, type, value, original_width, original_height, image_rotation }) => {
    if (original_width !== width || original_height !== height || image_rotation !== 0) {
      throw new Error(`지원하지 않는 이미지 크기 또는 회전: ${id}`);
    }
    const x = (pct) => pct * width / 100;
    const y = (pct) => pct * height / 100;
    const common = { id, type, label: value[type][0] };
    if (type === "rectanglelabels") {
      return { ...common, x: x(value.x), y: y(value.y), width: x(value.width), height: y(value.height),
        rotation: value.rotation };
    }
    if (type === "polygonlabels") {
      return { ...common, points: value.points.map(([px, py]) => [x(px), y(py)]) };
    }
    if (type !== "brushlabels" || value.format !== "rle") throw new Error(`지원하지 않는 영역: ${type}`);
    const rle = Array.from(value.rle);
    const rgba = decode(Uint8Array.from(rle));
    if (rgba.length !== width * height * 4) throw new Error(`마스크 크기 불일치: ${id}`);
    let nonzeroAlphaPixels = 0;
    const bounds = [width, height, -1, -1];
    for (let pixel = 0; pixel < width * height; pixel++) {
      if (rgba[pixel * 4 + 3] === 0) continue;
      nonzeroAlphaPixels++;
      const column = pixel % width;
      const row = Math.floor(pixel / width);
      bounds[0] = Math.min(bounds[0], column);
      bounds[1] = Math.min(bounds[1], row);
      bounds[2] = Math.max(bounds[2], column);
      bounds[3] = Math.max(bounds[3], row);
    }
    return { ...common, format: "ls-rle-rgba", rle, rleBytes: rle.length, rleJsonBytes: bytes(rle),
      decodedRgbaBytes: rgba.length, nonzeroAlphaPixels, inclusiveBounds: nonzeroAlphaPixels ? bounds : null };
  });
  return { width, height, regions };
}
