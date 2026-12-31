const TARGET_HOST = "gift-bot-production-024004d3.up.railway.app";

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const targetUrl = new URL(url.pathname + url.search, `https://${TARGET_HOST}`);

    const headers = new Headers(request.headers);
    headers.set("Host", TARGET_HOST);
    headers.set("X-Forwarded-Host", url.host);
    headers.set("X-Forwarded-Proto", "https");

    const tgInitData = request.headers.get("X-Telegram-Init-Data");
    if (tgInitData) {
      headers.set("X-Telegram-Init-Data", tgInitData);
    }

    const init = {
      method: request.method,
      headers,
      redirect: "manual",
    };

    if (request.method !== "GET" && request.method !== "HEAD") {
      init.body = request.body;
    }

    const response = await fetch(targetUrl.toString(), init);

    const newHeaders = new Headers(response.headers);
    newHeaders.delete("content-security-policy");

    return new Response(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers: newHeaders,
    });
  },
};
