// Run node scripts/build-icons.cjs after editing packages/ui/testos.svg.
// Reuse the SVG renderer installed with the Web client.
const fs = require("node:fs");
const path = require("node:path");
const sharp = require("../apps/web/node_modules/sharp");

const root = path.join(__dirname, "..");
const svg = fs.readFileSync(path.join(root, "packages/ui/testos.svg"));
const sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256];

async function build() {
  const frames = await Promise.all(sizes.map(size =>
    sharp(svg, { density: 288 }).resize(size, size).ensureAlpha().png().toBuffer()
  ));
  // ICO directory with one RGBA PNG per Windows display size.
  const header = Buffer.alloc(6 + 16 * frames.length);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(frames.length, 4);
  let offset = header.length;
  frames.forEach((png, i) => {
    const pos = 6 + i * 16;
    header[pos] = header[pos + 1] = sizes[i] === 256 ? 0 : sizes[i];
    header.writeUInt16LE(1, pos + 4);
    header.writeUInt16LE(32, pos + 6);
    header.writeUInt32LE(png.length, pos + 8);
    header.writeUInt32LE(offset, pos + 12);
    offset += png.length;
  });
  fs.writeFileSync(path.join(root, "apps/web/public/favicon.svg"), svg);
  fs.writeFileSync(path.join(root, "apps/desktop/src-tauri/icons/icon.ico"),
    Buffer.concat([header, ...frames]));
}

build().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
