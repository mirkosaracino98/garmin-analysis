// Server locale che emula Vercel (file statici da web/ + funzioni in api/).
// Uso: APP_PASSWORD=prova node scripts/dev-server.js   →  http://localhost:3000
// Nota: in locale il cookie "Secure" funziona solo perché i browser trattano localhost come contesto sicuro.
const http = require("http");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
process.chdir(ROOT);
const PORT = Number(process.env.PORT || 3000);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };

function wrap(res) {
  res.status = (c) => { res.statusCode = c; return res; };
  res.json = (o) => { res.setHeader("Content-Type", "application/json"); res.end(JSON.stringify(o)); };
  res.send = (b) => res.end(b);
  return res;
}

// stessi header di sicurezza di vercel.json, per scoprire in locale eventuali blocchi della CSP
const HEADERS = JSON.parse(fs.readFileSync(path.join(ROOT, "vercel.json"), "utf8")).headers[0].headers;

http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  wrap(res);
  for (const h of HEADERS) res.setHeader(h.key, h.value);
  const m = url.pathname.match(/^\/api\/([a-z]+)$/);
  if (m) {
    const file = path.join(ROOT, "api", m[1] + ".js");
    if (!fs.existsSync(file)) return res.status(404).json({ error: "not found" });
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => {
      try { req.body = body ? JSON.parse(body) : undefined; } catch { req.body = undefined; }
      req.query = Object.fromEntries(url.searchParams);
      Promise.resolve(require(file)(req, res)).catch((e) => { console.error(e); res.status(500).json({ error: "errore" }); });
    });
    return;
  }
  const p = path.join(ROOT, "web", url.pathname === "/" ? "index.html" : path.normalize(url.pathname));
  if (!p.startsWith(path.join(ROOT, "web")) || !fs.existsSync(p)) return res.status(404).end("not found");
  res.setHeader("Content-Type", TYPES[path.extname(p)] || "application/octet-stream");
  fs.createReadStream(p).pipe(res);
}).listen(PORT, () => console.log(`http://localhost:${PORT}`));
