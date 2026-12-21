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

// 1. Read all Twig templates into a virtual module
const templates = {};
for (const name of fs.readdirSync(TEMPLATES_DIR).sort()) {
  if (!name.endsWith('.twig')) continue;
  templates[name] = fs.readFileSync(path.join(TEMPLATES_DIR, name), 'utf8');
}

// 2. Compute asset version matching public/assets/app.js
let assetVersion = 'dev';
const appJsPath = path.join(PUBLIC_DIR, 'assets', 'app.js');
if (fs.existsSync(appJsPath)) {
  assetVersion = crypto.createHash('sha256').update(fs.readFileSync(appJsPath)).digest('hex').slice(0, 12);
}

// 3. Bundle Worker with esbuild (zero fs access at runtime)
const virtualTemplatesPlugin = {
  name: 'nokatv-templates',
  setup(build) {
    build.onResolve({ filter: /^virtual:nokatv-templates$/ }, () => ({
      path: 'nokatv-templates',
      namespace: 'nokatv-templates',
    }));
    build.onLoad({ filter: /.*/, namespace: 'nokatv-templates' }, () => ({
      contents: `export const ASSET_VERSION = ${JSON.stringify(assetVersion)};\nexport const TEMPLATES = ${JSON.stringify(templates)};\n`,
      loader: 'js',
    }));
  },
};

const virtualBuiltinsPlugin = {
  name: 'nokatv-worker-builtins',
  setup(build) {
    const map = {
      path: 'node:path',
      buffer: 'node:buffer',
      string_decoder: 'node:string_decoder',
      stream: 'node:stream',
      events: 'node:events',
      util: 'node:util',
    };
    build.onResolve({ filter: /^(path|buffer|string_decoder|stream|events|util)$/ }, (args) => ({
      path: args.path,
      namespace: 'worker-esm-builtin',
    }));
    build.onLoad({ filter: /.*/, namespace: 'worker-esm-builtin' }, (args) => ({
      contents: `import * as m from ${JSON.stringify(map[args.path])};\nexport * from ${JSON.stringify(map[args.path])};\nexport default m.default ?? m;\n`,
      loader: 'js',
    }));
    build.onResolve({ filter: /^fs$/ }, () => ({
      path: 'worker-fs-stub',
      namespace: 'worker-fs-stub',
    }));
    build.onLoad({ filter: /.*/, namespace: 'worker-fs-stub' }, () => ({
      contents: `export const readFileSync = () => { throw new Error('fs disabled in Worker'); };\nexport default { readFileSync };\n`,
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
  mainFields: ['module', 'main'],
  conditions: ['worker', 'browser', 'import', 'module', 'default'],
  external: ['node:*'],
  outfile: outWorker,
  plugins: [virtualTemplatesPlugin, virtualBuiltinsPlugin],
  logLevel: 'info',
});

const raw = fs.readFileSync(outWorker);
const gz = zlib.gzipSync(raw);
console.log(
  `worker.mjs: ${(raw.length / 1024).toFixed(1)} KB raw | ${(gz.length / 1024).toFixed(1)} KB gzip | ${Object.keys(templates).length} templates | asset_version=${assetVersion}`,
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
