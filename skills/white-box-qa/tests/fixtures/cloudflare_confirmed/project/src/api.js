const db = require("./db");

function getUser(req, res) {
  const rows = db.query("SELECT * FROM users WHERE id = " + req.params.id);
  res.json(rows);
}

module.exports = { getUser };
