const { checkPassword, sessionCookie } = require("./_auth");

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") return res.status(405).json({ error: "metodo non consentito" });
  const pw = req.body && req.body.password;
  if (!checkPassword(pw)) {
    await new Promise((r) => setTimeout(r, 800)); // rallenta i tentativi a forza bruta
    return res.status(401).json({ error: "password errata" });
  }
  res.setHeader("Set-Cookie", sessionCookie());
  res.status(204).end();
};
