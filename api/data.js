const fs = require("fs");
const path = require("path");
const { isAuthenticated, deny } = require("./_auth");

module.exports = (req, res) => {
  if (!isAuthenticated(req)) return deny(res);
  const file = path.join(process.cwd(), "site_data", "dashboard.json");
  if (!fs.existsSync(file)) return res.status(503).json({ error: "dati non ancora pubblicati" });
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.status(200).send(fs.readFileSync(file));
};
