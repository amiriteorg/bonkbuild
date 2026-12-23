// Sends http:// visitors to https://, and serves the newest lists of parts. Runs for the page's own address and /library/ only (see wrangler.jsonc).
const NEWEST = "https://raw.githubusercontent.com/amiriteorg/bonkbuild/library/library/";
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.protocol === "http:" && url.hostname !== "localhost" && url.hostname !== "127.0.0.1") {
      url.protocol = "https:";
      return Response.redirect(url.href, 301);
    }
    const list = url.pathname.match(/^\/library\/([a-z]+\.jsonl)$/);
    if (list) { // the weekly job writes these. If GitHub doesn't answer, the lists of the last release do
      const r = await fetch(NEWEST + list[1], { cf: { cacheTtl: 21600, cacheEverything: true } }).catch(() => null);
      if (r?.ok) return new Response(r.body, { headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "public, max-age=21600", "X-Content-Type-Options": "nosniff" } });
    }
    return env.ASSETS.fetch(request);
  },
};
