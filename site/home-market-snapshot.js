import {markets} from "./home-yahoo-markets.mjs";

const root = document.querySelector("[data-market-snapshot]");
const grid = root.querySelector("[data-market-snapshot-grid]");
const status = root.querySelector("[data-market-snapshot-status]");
const latestQuotesUrl = "https://update-home-yahoo-quotes.sth9z8wwrp.workers.dev";
const streamUrl = "wss://streamer.finance.yahoo.com/?version=2";
const cards = new Map();
const quotes = new Map();
const quoteTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
let connected = false;

function sourceLabel(source) {
  return source === "cnbc" ? "CNBC" : "Yahoo Finance";
}

const sourceSummary = [...new Set(markets.map(({source}) => sourceLabel(source)))].join(" / ");

grid.replaceChildren(...markets.map(({symbol, name, unit, source, href}) => {
  const link = document.createElement("a");
  link.className = "market-quote-card";
  link.href = href || ("https://finance.yahoo.com/quote/" + encodeURIComponent(symbol) + "/");
  link.target = "_blank";
  link.rel = "noreferrer";
  link.innerHTML = '<span class="market-quote-primary"><span class="market-quote-heading"><strong></strong><small></small></span>' +
    '<span class="market-quote-value">—</span></span><span class="market-quote-change is-flat">查看报价</span>';
  link.querySelector("strong").textContent = name;
  const detail = link.querySelector("small");
  detail.textContent = symbol;
  cards.set(symbol, {
    unit,
    source: source || "yahoo",
    detail,
    value: link.querySelector(".market-quote-value"),
    change: link.querySelector(".market-quote-change"),
  });
  return link;
}));
root.setAttribute("aria-busy", "false");

function updateStatus() {
  const connection = connected ? "推送已连接" : "正在连接推送";
  status.textContent = sourceSummary + " · " + connection + " · " + quotes.size + "/" + markets.length + " 项有报价";
}

function showQuote(quote, streamed = false) {
  const card = cards.get(quote.symbol);
  if (!card || !Number.isFinite(quote.price) || quote.price <= 0 ||
      !Number.isSafeInteger(quote.time) || quote.time <= 0 || quote.time > 8.64e15) return;
  const previous = quotes.get(quote.symbol);
  if (previous && (quote.time < previous.time || (quote.time === previous.time && (!streamed || previous.streamed)))) return;
  quotes.set(quote.symbol, {time: quote.time, streamed});

  const isYield = card.unit === "yield";
  const digits = isYield ? 3 : 2;
  const formatted = quote.price.toLocaleString("en-US", {minimumFractionDigits: digits, maximumFractionDigits: digits});
  card.value.textContent = (card.unit === "USD" ? "$" : "") + formatted + (isYield ? "%" : "");
  card.detail.textContent = quote.symbol + " · " + quoteTime.format(quote.time);
  const label = sourceLabel(card.source);
  card.detail.title = (streamed ? label + " 推送" : label + " 最新可用报价") + " · 北京时间";
  const change = isYield ? quote.changeBp : quote.changePercent;
  card.change.textContent = Number.isFinite(change)
    ? (change > 0 ? "+" : "") + change.toFixed(isYield ? 1 : 2) + (isYield ? " bp" : "%")
    : "—";
  const direction = change > 0 ? "up" : change < 0 ? "down" : "flat";
  card.change.className = "market-quote-change is-" + direction;
}

async function loadAvailableQuotes() {
  try {
    const cacheWindow = Math.floor(Date.now() / 60000);
    const response = await fetch(latestQuotesUrl + "?v=" + cacheWindow, {signal: AbortSignal.timeout(10000)});
    if (!response.ok) throw new Error("Yahoo quote data unavailable");
    const {quotes: available} = await response.json();
    for (const quote of available) showQuote(quote);
  } catch {
    // Continue displaying any quotes already received from Yahoo.
  }
  updateStatus();
}

function decodePrice(message) {
  const envelope = JSON.parse(message);
  if (envelope.type !== "pricing" || typeof envelope.message !== "string") return null;
  const bytes = Uint8Array.from(atob(envelope.message), character => character.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  const quote = {};
  let offset = 0;

  function varint() {
    let value = 0n;
    for (let shift = 0n; shift < 70n && offset < bytes.length; shift += 7n) {
      const byte = bytes[offset++];
      value |= BigInt(byte & 0x7f) << shift;
      if (!(byte & 0x80)) return value;
    }
    throw new Error("Invalid Yahoo quote");
  }

  while (offset < bytes.length) {
    const tag = Number(varint());
    const field = tag >>> 3;
    switch (tag & 7) {
      case 0: {
        const value = varint();
        if (field === 3) quote.time = Number((value >> 1n) ^ -(value & 1n));
        break;
      }
      case 1:
        offset += 8;
        break;
      case 2: {
        const length = Number(varint());
        if (field === 1) quote.symbol = new TextDecoder().decode(bytes.subarray(offset, offset + length));
        offset += length;
        break;
      }
      case 5:
        if (field === 2) quote.price = Number(view.getFloat32(offset, true).toPrecision(7));
        if (field === 8) quote.changePercent = view.getFloat32(offset, true);
        if (field === 12) quote.changeBp = view.getFloat32(offset, true) * 100;
        offset += 4;
        break;
      default:
        throw new Error("Unsupported Yahoo quote field");
    }
    if (offset > bytes.length) throw new Error("Truncated Yahoo quote");
  }
  return quote;
}

let retryDelay = 3000;
function connect() {
  const socket = new WebSocket(streamUrl);
  const timeout = window.setTimeout(() => socket.close(), 12000);
  let heartbeat;
  const yahooSymbols = markets.filter(({source}) => source !== "cnbc").map(({symbol}) => symbol);
  const subscribe = () => socket.send(JSON.stringify({subscribe: yahooSymbols}));
  socket.addEventListener("open", () => {
    window.clearTimeout(timeout);
    connected = true;
    retryDelay = 3000;
    subscribe();
    heartbeat = window.setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) subscribe();
    }, 15000);
    updateStatus();
  });
  socket.addEventListener("message", ({data}) => {
    try {
      const quote = decodePrice(data);
      if (quote) showQuote(quote, true);
    } catch {
      return;
    }
    updateStatus();
  });
  socket.addEventListener("close", () => {
    window.clearTimeout(timeout);
    window.clearInterval(heartbeat);
    connected = false;
    updateStatus();
    window.setTimeout(connect, retryDelay);
    retryDelay = Math.min(retryDelay * 2, 60000);
  });
}

updateStatus();
loadAvailableQuotes();
window.setInterval(() => {
  if (!document.hidden) loadAvailableQuotes();
}, 60000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) loadAvailableQuotes();
});
connect();
