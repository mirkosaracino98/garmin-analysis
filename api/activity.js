const fs = require("fs");
const path = require("path");
const { isAuthenticated, deny } = require("./_auth");

module.exports = (req, res) => {
  if (!isAuthenticated(req)) return deny(res);
  const id = String((req.query && req.query.id) || "");
  if (!/^\d{1,20}$/.test(id)) return res.status(400).json({ error: "id non valido" });
  const file = path.join(process.cwd(), "site_data", "detail", id + ".json");
  if (!fs.existsSync(file)) return res.status(404).json({ error: "attività non trovata" });
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.status(200).send(fs.readFileSync(file));
};
