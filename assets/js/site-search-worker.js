let pages = [];
const latestRequests = new Map();

self.addEventListener("message", async event => {
  const message = event.data || {};

  if (message.type === "init") {
    try {
      const response = await fetch(message.indexUrl, { cache: "no-cache" });
      if (!response.ok) throw new Error("Search index not found");
      const index = await response.json();
      pages = index.map(page => {
        page.title = page.title || page.url || "";
        page.url = page.url || "";
        page.text = page.text || "";
        page.titleLower = page.title.toLowerCase();
        return page;
      });
      self.postMessage({ type: "ready" });
    } catch (error) {
      self.postMessage({ type: "error", message: error.message });
    }
    return;
  }

  if (message.type === "cancel") {
    latestRequests.set(message.resultsId, message.requestId);
    return;
  }
  if (message.type !== "search") return;

  latestRequests.set(message.resultsId, message.requestId);
  const words = String(message.query || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches = [];

  for (let index = 0; index < pages.length; index += 1) {
    if (index && index % 64 === 0) {
      await new Promise(resolve => setTimeout(resolve, 0));
      if (latestRequests.get(message.resultsId) !== message.requestId) return;
    }
    const page = pages[index];
    const textLower = page.text.toLowerCase();
    let score = 0;
    words.forEach(word => {
      if (page.titleLower.includes(word)) score += 10;
      if (textLower.includes(word)) score += 1;
    });

    if (score > 0) matches.push({ page, score });
  }

  if (latestRequests.get(message.resultsId) !== message.requestId) return;

  matches.sort((a, b) => b.score - a.score || a.page.title.localeCompare(b.page.title));
  self.postMessage({
    type: "results",
    requestId: message.requestId,
    resultsId: message.resultsId,
    words,
    matches: matches.slice(0, 12).map(({ page }) => ({
      title: page.title,
      url: page.url,
      excerpt: makeSearchExcerpt(page, words)
    }))
  });
});

function makeSearchExcerpt(page, words) {
  const text = page.text.replace(/\s+/g, " ").trim();
  const textLower = text.toLowerCase();
  const foundAt = words
    .map(word => textLower.indexOf(word))
    .filter(index => index >= 0)
    .sort((a, b) => a - b)[0];
  const start = Math.max(0, (foundAt || 0) - 55);
  const excerpt = text.slice(start, start + 150);
  return (start > 0 ? "..." : "") + excerpt + (start + 150 < text.length ? "..." : "");
}
