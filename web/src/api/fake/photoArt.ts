/**
 * 자리표시 사진: 부품(볼트·너트·와셔·브래킷)을 무채색 사진처럼 SVG로 그린다 (그림자, 금속 음영, 잡음).
 * 시험용이라 이 파일은 가짜 어댑터 안에만 있다. 불량은 사진 안의 사실(긁힘·찍힘·균열·녹)로 그리고,
 * 표시 상자는 결과 화면에서 사진 위에 따로 덧그린다. 이 파일은 다른 모듈을 가져오지 않는다.
 */

export type PartKind = 'bolt' | 'nut' | 'washer' | 'plate';

export interface PlateDefect {
  t: '긁힘' | '찍힘';
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PhotoSpec {
  kind: PartKind;
  defect?: string;
  seed: number;
  defects?: PlateDefect[];
}

export function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Rng = () => number;

const DEFS = `<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#D2D2D0"/><stop offset="1" stop-color="#A8A8A6"/></linearGradient>
<linearGradient id="rod" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#6F6F6E"/><stop offset=".35" stop-color="#E4E4E3"/><stop offset=".7" stop-color="#A3A3A2"/><stop offset="1" stop-color="#5E5E5D"/></linearGradient>
<radialGradient id="metal" cx="50%" cy="50%" r="50%" fx="36%" fy="30%"><stop offset="0" stop-color="#F1F1F0"/><stop offset=".45" stop-color="#B9B9B8"/><stop offset=".85" stop-color="#7C7C7B"/><stop offset="1" stop-color="#5C5C5B"/></radialGradient>
<radialGradient id="hole" cx="50%" cy="50%" r="50%" fx="60%" fy="62%"><stop offset="0" stop-color="#9C9C9A"/><stop offset=".8" stop-color="#6E6E6D"/><stop offset="1" stop-color="#3E3E3D"/></radialGradient>
<radialGradient id="dent" cx="50%" cy="50%" r="50%" fx="62%" fy="64%"><stop offset="0" stop-color="#4A4A49" stop-opacity=".8"/><stop offset=".7" stop-color="#6A6A69" stop-opacity=".4"/><stop offset="1" stop-color="#8A8A89" stop-opacity="0"/></radialGradient>
<filter id="blur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="2.2"/></filter>
<filter id="grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".95" numOctaves="2" seed="3"/><feColorMatrix type="saturate" values="0"/><feComponentTransfer><feFuncA type="table" tableValues="0 .16"/></feComponentTransfer></filter>
</defs>`;

const STK = '#3A3A39';

export function photoSvg(p: PhotoSpec, label?: string): string {
  const r = rng(p.seed);
  const tone = Math.round(r() * 14 - 7); // 사진마다 밝기를 조금씩 다르게
  let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" ${
    label ? `role="img" aria-label="${label}"` : ''
  } preserveAspectRatio="xMidYMid slice">${DEFS}`;
  s += `<rect width="100" height="100" fill="url(#bg)"/>`;
  if (tone > 0)
    s += `<rect width="100" height="100" fill="#fff" opacity="${(tone / 100).toFixed(2)}"/>`;
  else s += `<rect width="100" height="100" fill="#000" opacity="${(-tone / 100).toFixed(2)}"/>`;
  s += `<path d="M0 ${70 + r() * 10} Q50 ${60 + r() * 10} 100 ${72 + r() * 8} V100 H0Z" fill="#000" opacity=".05"/>`;
  s += partSvg(p, r);
  s += `<rect width="100" height="100" filter="url(#grain)"/>`;
  return s + '</svg>';
}

export function partSvg(p: PhotoSpec, r: Rng): string {
  if (p.kind === 'bolt') return bolt(p.defect ?? '', r);
  if (p.kind === 'nut') return nut(p.defect ?? '', r);
  if (p.kind === 'washer') return washer(p.defect ?? '', r);
  return plate(p.defects ?? []);
}

export function photoDataUrl(p: PhotoSpec): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(photoSvg(p))}`;
}

function rotWrap(r: Rng, inner: string, spread = 50): string {
  const rot = Math.round(r() * spread - spread / 2);
  const dx = +(r() * 10 - 5).toFixed(1);
  const dy = +(r() * 8 - 4).toFixed(1);
  return `<ellipse cx="${55 + dx}" cy="${86 + dy}" rx="20" ry="5" fill="#000" opacity=".28" filter="url(#blur)"/><g transform="translate(${dx} ${dy}) rotate(${rot} 50 52)">${inner}</g>`;
}

function bolt(d: string, r: Rng): string {
  let g = `<path d="M35 14 h30 l2 5 v10 h-34 v-10 z" fill="url(#metal)" stroke="${STK}" stroke-width="1.2" stroke-linejoin="round"/>`;
  g += `<rect x="37" y="16" width="7" height="12" fill="#F4F4F3" opacity=".45"/><line x1="45" y1="15" x2="45" y2="29" stroke="${STK}" stroke-width=".7" opacity=".5"/><line x1="56" y1="15" x2="56" y2="29" stroke="${STK}" stroke-width=".7" opacity=".5"/>`;
  if (d === 'chip')
    g += `<path d="M58 13 L68 13 L68 24 Z" fill="#B4B4B2"/><path d="M58 14 L60 18 L64 19 L67 24" fill="none" stroke="${STK}" stroke-width="1"/>`;
  g += `<path d="M43 29 h14 v51 l-3 6 h-8 l-3 -6 z" fill="url(#rod)" stroke="${STK}" stroke-width="1.2" stroke-linejoin="round"/>`;
  for (let y = 38; y <= 80; y += 4) {
    if (d === 'thread' && y > 52 && y < 68) continue;
    g += `<path d="M43.6 ${y} L56.4 ${y - 3}" stroke="#4A4A49" stroke-width=".9" opacity=".8"/>`;
  }
  if (d === 'thread')
    g += `<path d="M43.6 53 h12.8 v14 h-12.8 z" fill="#8F8F8E"/><path d="M43.6 53 l2 2 l-2 2 l2 3 l-2 2 l2 3 M56.4 53 l-2 3 l2 2 l-2 3 l2 3" fill="none" stroke="#2E2E2D" stroke-width=".8"/>`;
  if (d === 'scratch')
    g += `<path d="M44 40 L56 62" stroke="#F4F4F3" stroke-width="2"/><path d="M44.8 40.4 L56.6 62.3" stroke="#2A2A29" stroke-width="1.1"/>`;
  if (d === 'fine')
    g += `<path d="M47 44 L54 55" stroke="#F4F4F3" stroke-width=".8" opacity=".9"/><path d="M47.4 44.4 L54.3 55.2" stroke="#4A4A49" stroke-width=".4"/>`;
  if (d === 'rust')
    g += `<circle cx="49" cy="64" r="5.5" fill="#4F4F4E" opacity=".75"/><circle cx="54" cy="70" r="3.6" fill="#3A3A39" opacity=".8"/><circle cx="45.5" cy="71" r="3" fill="#5F5F5E" opacity=".75"/><circle cx="53" cy="58" r="2.2" fill="#444443"/>`;
  if (d === 'crack')
    g += `<path d="M51 14 l-2.5 4 l3.5 3 l-3 4 l2.5 4 l-1 4" fill="none" stroke="#161616" stroke-width="1.8"/>`;
  if (d === 'shadow') g += `<ellipse cx="50" cy="76" rx="6" ry="4" fill="#000" opacity=".3"/>`;
  return rotWrap(r, g);
}

function hexPts(cx: number, cy: number, R: number): string {
  const a: string[] = [];
  for (let i = 0; i < 6; i++) {
    const t = (Math.PI / 3) * i;
    a.push(`${(cx + R * Math.cos(t)).toFixed(1)},${(cy + R * Math.sin(t)).toFixed(1)}`);
  }
  return a.join(' ');
}

function nut(d: string, r: Rng): string {
  let g = `<polygon points="${hexPts(50, 50, 29)}" fill="url(#metal)" stroke="${STK}" stroke-width="1.3" stroke-linejoin="round"/>`;
  g += `<polygon points="${hexPts(50, 50, 22)}" fill="#fff" opacity=".12"/><path d="M36 30 L50 25 L63 30" fill="none" stroke="#F4F4F3" stroke-width="1.8" opacity=".8"/>`;
  g += `<circle cx="50" cy="50" r="14" fill="url(#hole)" stroke="${STK}" stroke-width="1.2"/><circle cx="50" cy="50" r="11" fill="none" stroke="#9A9A99" stroke-width=".8" stroke-dasharray="2 1.6"/>`;
  if (d === 'chip')
    g += `<path d="M71 39 L80 50 L72 60 Z" fill="#B4B4B2"/><path d="M72 41 l2 4 l-2 3 l3 2 l-3 6 l1 3" fill="none" stroke="${STK}" stroke-width="1"/>`;
  if (d === 'crack')
    g += `<path d="M64 50 l4 -2 l3 3 l4 -1 l3 2" fill="none" stroke="#161616" stroke-width="1.3"/>`;
  if (d === 'rust')
    g += `<circle cx="38" cy="62" r="4.5" fill="#4F4F4E" opacity=".7"/><circle cx="44" cy="68" r="2.4" fill="#3A3A39"/><circle cx="33" cy="56" r="2" fill="#5F5F5E"/>`;
  return rotWrap(r, g, 60);
}

function washer(d: string, r: Rng): string {
  let g = `<circle cx="50" cy="50" r="28" fill="url(#metal)" stroke="${STK}" stroke-width="1.3"/><path d="M30 40 A24 24 0 0 1 58 25" fill="none" stroke="#F4F4F3" stroke-width="2.6" opacity=".8"/>`;
  g += `<circle cx="50" cy="50" r="12" fill="url(#hole)" stroke="${STK}" stroke-width="1.2"/>`;
  if (d === 'crack')
    g += `<path d="M62 50 l4 -2 l3 3 l4 -1" fill="none" stroke="#161616" stroke-width="1.3"/>`;
  if (d === 'rust')
    g += `<circle cx="40" cy="66" r="4" fill="#4F4F4E" opacity=".7"/><circle cx="47" cy="71" r="2.2" fill="#3A3A39"/>`;
  return rotWrap(r, g, 30);
}

function plate(defects: PlateDefect[]): string {
  let g = `<ellipse cx="54" cy="84" rx="38" ry="5" fill="#000" opacity=".26" filter="url(#blur)"/>`;
  g += `<rect x="12" y="22" width="76" height="56" rx="6" fill="url(#metal)" stroke="${STK}" stroke-width="1.3"/>`;
  g += `<rect x="15" y="25" width="70" height="7" rx="3" fill="#fff" opacity=".28"/>`;
  for (const [x, y] of [
    [22, 32],
    [78, 32],
    [22, 68],
    [78, 68],
  ] as const)
    g += `<circle cx="${x}" cy="${y}" r="4.2" fill="url(#hole)" stroke="${STK}" stroke-width="1"/>`;
  g += `<rect x="38" y="46" width="24" height="8" rx="4" fill="url(#hole)" stroke="${STK}" stroke-width="1"/>`;
  for (const df of defects) {
    const cx = df.x + df.w / 2;
    const cy = df.y + df.h / 2;
    if (df.t === '긁힘')
      g += `<path d="M${df.x + 1} ${df.y + df.h - 1} L${df.x + df.w - 1} ${df.y + 1}" stroke="#F4F4F3" stroke-width="1.3"/><path d="M${df.x + 1.5} ${df.y + df.h - 0.5} L${df.x + df.w - 0.5} ${df.y + 1.5}" stroke="#2A2A29" stroke-width=".8"/>`;
    else
      g += `<ellipse cx="${cx}" cy="${cy}" rx="${df.w / 2 + 1}" ry="${df.h / 2 + 1}" fill="url(#dent)"/><path d="M${cx - df.w / 2 + 1} ${cy + 1} A${df.w / 2} ${df.h / 2} 0 0 0 ${cx + df.w / 2 - 1} ${cy + 1}" fill="none" stroke="#F4F4F3" stroke-width=".7" opacity=".8"/>`;
  }
  return g;
}
