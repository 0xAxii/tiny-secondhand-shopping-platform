(function () {
  "use strict";
  const container = document.querySelector("[data-poll-url]");
  if (!(container instanceof HTMLElement)) return;
  const pollUrl = container.dataset.pollUrl;
  if (!pollUrl) return;
  let timer = 0;
  const refresh = async () => {
    if (document.hidden) return;
    const atBottom = container.scrollTop + container.clientHeight >= container.scrollHeight - 32;
    const pageY = window.scrollY;
    const pageAtBottom = window.innerHeight + pageY >= document.documentElement.scrollHeight - 32;
    const response = await fetch(pollUrl, { headers: { Accept: "text/html" } });
    if (!response.ok) return;
    const html = await response.text();
    const parsed = new DOMParser().parseFromString(html, "text/html");
    container.replaceChildren(...parsed.body.childNodes);
    if (atBottom) container.scrollTop = container.scrollHeight;
    if (!pageAtBottom) window.scrollTo(0, pageY);
  };
  const schedule = () => {
    window.clearTimeout(timer);
    if (!document.hidden) timer = window.setTimeout(async () => { await refresh(); schedule(); }, 3000);
  };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { void refresh(); schedule(); } else window.clearTimeout(timer); });
  schedule();
}());
