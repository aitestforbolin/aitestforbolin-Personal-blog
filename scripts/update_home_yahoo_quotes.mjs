import {readFile, writeFile} from "node:fs/promises";
import {markets} from "../home-yahoo-markets.mjs";

const output = process.argv[2];
if (!output) throw new Error("Usage: node scripts/update_home_yahoo_quotes.mjs <output>");

const existing = await readFile(output, "utf8").then(JSON.parse).catch(error => {
  if (error.code === "ENOENT") return {};
  throw error;
});
const saved = new Map((existing.quotes || []).map(quote => [quote.symbol, quote]));

async function fetchQuote({symbol, unit}) {
  const url = new URL("https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(symbol));
  url.search = new URLSearchParams({range: "1d", interval: "5m"});
  const response = await fetch(url, {signal: AbortSignal.timeout(10000)});
  if (!response.ok) throw new Error("HTTP " + response.status);
  const payload = await response.json();
  const meta = payload.chart?.result?.[0]?.meta;
  const price = meta?.regularMarketPrice;
  const time = meta?.regularMarketTime * 1000;
  if (meta?.symbol !== symbol || !Number.isFinite(price) || price <= 0 || !Number.isSafeInteger(time) || time <= 0) {
    throw new Error("Missing Yahoo price or quote time");
  }
  const previous = meta.previousClose ?? meta.chartPreviousClose;
  const comparable = Number.isFinite(previous) && previous > 0;
  const change = comparable ? price - previous : null;
  return {
    symbol,
    price,
    time,
    changeBp: unit === "yield" && comparable ? change * 100 : null,
    changePercent: unit !== "yield" && comparable ? change / previous * 100 : null,
  };
}

const results = await Promise.allSettled(markets.map(fetchQuote));
let successes = 0;
for (const [index, result] of results.entries()) {
  const {symbol} = markets[index];
  if (result.status === "rejected") {
    console.warn(symbol + ": " + result.reason.message);
    continue;
  }
  successes += 1;
  if (result.value.time >= (saved.get(symbol)?.time ?? 0)) saved.set(symbol, result.value);
}
if (!successes) throw new Error("Yahoo did not return any quotes");

const quotes = markets.map(({symbol}) => saved.get(symbol)).filter(Boolean);
await writeFile(output, JSON.stringify({source: "Yahoo Finance", quotes}, null, 2) + "\n");
for (const quote of quotes) {
  console.log(quote.symbol, new Date(quote.time).toISOString(), quote.price, quote.changePercent ?? quote.changeBp ?? "change unavailable");
}
