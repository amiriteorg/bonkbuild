// Sends http:// visitors to https://. Runs for the page's own address only (see wrangler.jsonc); every other file is served without it.
export default {
  fetch(request, env) {
    const url = new URL(request.url);
    if (url.protocol === "http:" && url.hostname !== "localhost" && url.hostname !== "127.0.0.1") {
      url.protocol = "https:";
      return Response.redirect(url.href, 301);
    }
    return env.ASSETS.fetch(request);
  },
};
