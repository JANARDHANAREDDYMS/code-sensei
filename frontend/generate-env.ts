const fs = require("fs");
const path = require("path");
const dotenv = require("dotenv");

dotenv.config({ path: path.join(__dirname, ".env") });

const envContent = "window.env = " + JSON.stringify({
  CLIENT_ID: process.env.CLIENT_ID || "",
  AUTHORITY: process.env.AUTHORITY || "",
  REDIRECT_URL: process.env.REDIRECT_URL || "",
  SOCKET_URL: process.env.SOCKET_URL || "",
  HTTP_URL: process.env.HTTP_URL || "",
  AGENT_API_URL: process.env.AGENT_API_URL || "",
}) + ";";

const publicPath = path.join(__dirname, "lib/react-app/public");
fs.mkdirSync(publicPath, { recursive: true });
fs.writeFileSync(path.join(publicPath, "env.js"), envContent, "utf8");
const distPath = path.join(__dirname, "lib/react-app/dist");
if (fs.existsSync(distPath)) fs.writeFileSync(path.join(distPath, "env.js"), envContent, "utf8");
