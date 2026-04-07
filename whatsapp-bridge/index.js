/**
 * whatsapp-bridge/index.js
 *
 * Thin HTTP bridge between whatsapp-web.js and the Python agent.
 *
 * Endpoints:
 *   GET  /health         → { "status": "ok", "ready": bool }
 *   GET  /events         → SSE stream of inbound messages
 *   POST /send           → { "to": "jid", "text": "..." }
 *
 * The Python agent connects to /events and receives one SSE event per
 * inbound WhatsApp message. Auth session is persisted in ./auth_data/.
 */

const { Client, LocalAuth } = require("whatsapp-web.js");
const qrcode = require("qrcode-terminal");
const express = require("express");

const PORT = process.env.BRIDGE_PORT || 3000;

// ── Express setup ────────────────────────────────────────────────────────────

const app = express();
app.use(express.json());

// Keep a list of active SSE response objects
const sseClients = new Set();

let isReady = false;

// ── SSE helpers ───────────────────────────────────────────────────────────────

function sendEvent(data) {
  const payload = `data: ${JSON.stringify(data)}\n\n`;
  for (const res of sseClients) {
    try {
      res.write(payload);
    } catch (_) {
      sseClients.delete(res);
    }
  }
}

// ── Routes ────────────────────────────────────────────────────────────────────

app.get("/health", (req, res) => {
  res.json({ status: "ok", ready: isReady });
});

app.get("/events", (req, res) => {
  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache");
  res.setHeader("Connection", "keep-alive");
  res.setHeader("X-Accel-Buffering", "no");
  res.flushHeaders();

  // Send a heartbeat comment every 30s to keep the connection alive
  const heartbeat = setInterval(() => {
    res.write(": heartbeat\n\n");
  }, 30_000);

  sseClients.add(res);
  console.log(`[bridge] SSE client connected (total: ${sseClients.size})`);

  req.on("close", () => {
    clearInterval(heartbeat);
    sseClients.delete(res);
    console.log(`[bridge] SSE client disconnected (total: ${sseClients.size})`);
  });
});

app.post("/send", async (req, res) => {
  const { to, text } = req.body;
  if (!to || !text) {
    return res.status(400).json({ error: "Missing 'to' or 'text'" });
  }
  if (!isReady) {
    return res.status(503).json({ error: "WhatsApp not ready yet" });
  }
  try {
    await client.sendMessage(to, text);
    res.json({ status: "sent" });
  } catch (err) {
    console.error("[bridge] send error:", err.message);
    res.status(500).json({ error: err.message });
  }
});

// ── WhatsApp client ───────────────────────────────────────────────────────────

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: "./auth_data" }),
  puppeteer: {
    headless: true,
    args: [
      "--no-sandbox",
      "--disable-setuid-sandbox",
      "--disable-dev-shm-usage",
      "--disable-accelerated-2d-canvas",
      "--no-first-run",
      "--no-zygote",
      "--disable-gpu",
    ],
  },
});

client.on("qr", (qr) => {
  console.log("\n[bridge] Scan this QR code with your WhatsApp app:\n");
  qrcode.generate(qr, { small: true });
  console.log("\nWaiting for scan...\n");
});

client.on("authenticated", () => {
  console.log("[bridge] Authenticated. Session saved.");
});

client.on("auth_failure", (msg) => {
  console.error("[bridge] Authentication failed:", msg);
  process.exit(1);
});

client.on("ready", () => {
  isReady = true;
  console.log("[bridge] WhatsApp ready. Listening for messages...");
});

client.on("disconnected", (reason) => {
  isReady = false;
  console.warn("[bridge] Disconnected:", reason);
  // Re-initialise after a short delay
  setTimeout(() => {
    console.log("[bridge] Reinitialising...");
    client.initialize().catch(console.error);
  }, 5_000);
});

client.on("message", async (msg) => {
  // Skip status broadcasts
  if (msg.from === "status@broadcast") return;

  let senderName = msg.from;
  try {
    const contact = await msg.getContact();
    senderName = contact.pushname || contact.name || msg.from;
  } catch (_) {}

  let isGroup = false;
  let chatId = msg.from;
  try {
    const chat = await msg.getChat();
    isGroup = chat.isGroup;
    chatId = chat.id._serialized;
  } catch (_) {}

  const event = {
    id: msg.id._serialized,
    from: msg.from,
    senderName,
    chatId,
    isGroup,
    hasMedia: msg.hasMedia,
    body: msg.body || null,
    timestamp: msg.timestamp, // Unix seconds
    type: msg.type,
  };

  console.log(
    `[bridge] Message from ${senderName} (${msg.from}): ${(msg.body || "[media]").substring(0, 80)}`
  );
  sendEvent(event);
});

// ── Start ─────────────────────────────────────────────────────────────────────

app.listen(PORT, () => {
  console.log(`[bridge] HTTP server listening on port ${PORT}`);
});

client.initialize().catch((err) => {
  console.error("[bridge] Failed to initialise WhatsApp client:", err);
  process.exit(1);
});

// Graceful shutdown
process.on("SIGINT", async () => {
  console.log("\n[bridge] Shutting down...");
  await client.destroy();
  process.exit(0);
});
