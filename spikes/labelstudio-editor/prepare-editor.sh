#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
tag=1.23.2
revision=df96d79183156e556d91825d15fa7721f1145e1a

mkdir -p .upstream
if [[ ! -f .upstream/revision || $(cat .upstream/revision) != "$revision" ]]; then
  curl --fail --location --retry 2 "https://codeload.github.com/HumanSignal/label-studio/tar.gz/$revision" |
    tar xz -C .upstream --strip-components=1
  printf '%s\n' "$revision" > .upstream/revision
fi

(
  cd .upstream/web
  export CYPRESS_INSTALL_BINARY=0
  export NX_DAEMON=false
  yarn_command=(npx --yes --package=yarn@1.22.22 -- yarn)
  "${yarn_command[@]}" install --frozen-lockfile --network-timeout 120000
  NODE_ENV=production MODE=standalone "${yarn_command[@]}" nx run editor:build:production
)

output=.upstream/web/dist/libs/editor
destination=public/label-studio
mkdir -p "$destination/licenses"
find "$output" -maxdepth 1 -type f \( -name '*.js' -o -name '*.css' -o -name '*.txt' \
  -o -name '*.svg' -o -name '*.ttf' -o -name '*.woff*' -o -name '*.wasm' -o -name '*.png' \) \
  -exec cp {} "$destination/" \;
if [[ -d "$output/assets" ]]; then
  cp -R "$output/assets" "$destination/"
fi
cp .upstream/LICENSE "$destination/licenses/LICENSE"
cp .upstream/NOTICE "$destination/licenses/NOTICE"
cp .upstream/web/libs/editor/LICENSE "$destination/licenses/EDITOR-LICENSE"
cp .upstream/web/node_modules/@humansignal/audio-file-decoder/LICENSE "$destination/licenses/AUDIO-DECODER-LICENSE"
cp licenses/Figtree-OFL.txt "$destination/licenses/"
for package in react react-dom scheduler @thi.ng/rle-pack @thi.ng/bitstream @thi.ng/errors; do
  cp "node_modules/$package/LICENSE" "$destination/licenses/HOST-${package##*/}-LICENSE"
done
printf 'Label Studio %s (%s)\n' "$tag" "$revision" > "$destination/licenses/VERSION"
