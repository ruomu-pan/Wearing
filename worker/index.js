export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const isApiHost = url.hostname === "api.wearing.de5.net";
    const isApi = url.pathname === "/api" || url.pathname.startsWith("/api/");
    const isUpload = url.pathname.startsWith("/uploads/");
    const upstreamPath = url.pathname === "/api/health" ? "/health" : url.pathname;

    if (isApiHost || isApi || isUpload) {
      if (!env.BACKEND_ORIGIN) {
        return new Response(
          JSON.stringify({ detail: "BACKEND_ORIGIN is not configured" }),
          { status: 503, headers: { "content-type": "application/json" } },
        );
      }
      const target = new URL(upstreamPath + url.search, env.BACKEND_ORIGIN);
      const headers = new Headers(request.headers);
      headers.set("host", new URL(env.BACKEND_ORIGIN).host);
      try {
        return await fetch(
          new Request(target, {
            method: request.method,
            headers,
            body: ["GET", "HEAD"].includes(request.method) ? undefined : request.body,
            redirect: "manual",
          }),
        );
      } catch (error) {
        return new Response(
          JSON.stringify({
            detail: "Backend unavailable",
            error: String(error),
          }),
          { status: 502, headers: { "content-type": "application/json" } },
        );
      }
    }

    return env.ASSETS.fetch(request);
  },
};
