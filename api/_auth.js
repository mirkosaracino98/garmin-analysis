// Autenticazione minimale: password in APP_PASSWORD, sessione in un cookie HttpOnly firmato (HMAC).
const crypto = require("crypto");

const COOKIE = "ga_session";
const MAX_AGE_S = 30 * 24 * 3600;

function secret() {
  const pw = process.env.APP_PASSWORD;
  if (!pw) throw new Error("APP_PASSWORD non configurata");
  // la chiave di firma dipende dalla password: cambiandola si invalidano tutte le sessioni
  return crypto.createHash("sha256").update("garmin-analysis:" + pw).digest();
}

function sign(exp) {
  return crypto.createHmac("sha256", secret()).update(String(exp)).digest("base64url");
}

function safeEqual(a, b) {
  const ha = crypto.createHash("sha256").update(String(a)).digest();
  const hb = crypto.createHash("sha256").update(String(b)).digest();
  return crypto.timingSafeEqual(ha, hb);
}

function checkPassword(pw) {
  return typeof pw === "string" && pw.length > 0 && safeEqual(pw, process.env.APP_PASSWORD || "");
}

function sessionCookie() {
  const exp = Math.floor(Date.now() / 1000) + MAX_AGE_S;
  return `${COOKIE}=${exp}.${sign(exp)}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${MAX_AGE_S}`;
}

function clearCookie() {
  return `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0`;
}

function isAuthenticated(req) {
  const raw = req.headers.cookie || "";
  const m = raw.split(/;\s*/).find((c) => c.startsWith(COOKIE + "="));
  if (!m) return false;
  const [exp, sig] = m.slice(COOKIE.length + 1).split(".");
  if (!exp || !sig || !/^\d+$/.test(exp) || Number(exp) < Date.now() / 1000) return false;
  return safeEqual(sig, sign(exp));
}

function deny(res) {
  res.setHeader("Cache-Control", "no-store");
  res.status(401).json({ error: "non autenticato" });
}

module.exports = { checkPassword, sessionCookie, clearCookie, isAuthenticated, deny };
