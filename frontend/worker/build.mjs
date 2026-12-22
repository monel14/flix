import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import zlib from 'node:zlib';
import esbuild from 'esbuild';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FRONTEND_DIR = path.resolve(__dirname, '..');
const TEMPLATES_DIR = path.join(FRONTEND_DIR, 'templates');
const PUBLIC_DIR = path.join(FRONTEND_DIR, 'public');
const OUT_DIR = path.join(FRONTEND_DIR, '.worker-build');
const OUT_ASSETS = path.join(OUT_DIR, 'assets');

fs.rmSync(OUT_DIR, { recursive: true, force: true });
fs.mkdirSync(OUT_ASSETS, { recursive: true });

// 1. Compute asset version matching public/assets/app.js
let assetVersion = 'dev';
const appJsPath = path.join(PUBLIC_DIR, 'assets', 'app.js');
if (fs.existsSync(appJsPath)) {
  assetVersion = crypto.createHash('sha256').update(fs.readFileSync(appJsPath)).digest('hex').slice(0, 12);
}

// 2. Bundle pure-JS Worker with esbuild (zero Twing / zero fs / zero node builtins)
const virtualVersionPlugin = {
  name: 'nokatv-version',
  setup(build) {
    build.onResolve({ filter: /^virtual:nokatv-version$/ }, () => ({
      path: 'nokatv-version',
      namespace: 'nokatv-version',
    }));
    build.onLoad({ filter: /.*/, namespace: 'nokatv-version' }, () => ({
      contents: `export const ASSET_VERSION = ${JSON.stringify(assetVersion)};\n`,
      loader: 'js',
    }));
  },
};

const outWorker = path.join(OUT_DIR, 'worker.mjs');
await esbuild.build({
  entryPoints: [path.join(__dirname, 'entry.mjs')],
  bundle: true,
  minify: true,
  format: 'esm',
  platform: 'browser',
  target: 'es2022',
  outfile: outWorker,
  plugins: [virtualVersionPlugin],
  logLevel: 'info',
});

const raw = fs.readFileSync(outWorker);
const gz = zlib.gzipSync(raw);
console.log(
  `worker.mjs: ${(raw.length / 1024).toFixed(1)} KB raw | ${(gz.length / 1024).toFixed(1)} KB gzip | pure JS | asset_version=${assetVersion}`,
);

// 4. Copy public static assets (excluding PHP entrypoints)
for (const entry of ['assets', 'static', 'robots.txt']) {
  const src = path.join(PUBLIC_DIR, entry);
  const dst = path.join(OUT_ASSETS, entry);
  if (fs.existsSync(src)) {
    fs.cpSync(src, dst, { recursive: true });
  }
}
console.log(`Static assets copied to ${OUT_ASSETS}`);
