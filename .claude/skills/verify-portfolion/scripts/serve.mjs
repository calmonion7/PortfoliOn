// 빌드한 화면을 주고 /api 와 /health 를 백엔드로 넘긴다. nginx/nginx.conf 의 자리를 대신한다(격리 안에는 nginx 가 없다).
// 사용:  node serve.mjs <포트> <백엔드 포트> <dist 폴더>
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

const [port, api, dir] = process.argv.slice(2), root = path.resolve(dir);
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png", ".json": "application/json", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2" };
http.createServer((req, res) => {
  const { pathname } = new URL(req.url, "http://x");
  if (pathname === "/health" || pathname.startsWith("/api/")) {
    const up = http.request({ host: "127.0.0.1", port: api, path: req.url, method: req.method, headers: req.headers }, (r) => { res.writeHead(r.statusCode, r.headers); r.pipe(res); });
    up.on("error", () => { if (!res.headersSent) res.writeHead(502); res.end(); });
    return req.pipe(up);
  }
  let file = path.join(root, decodeURIComponent(pathname));
  if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(root, "index.html");
  res.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "application/octet-stream" });
  fs.createReadStream(file).pipe(res);
}).listen(Number(port), "127.0.0.1");
