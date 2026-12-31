// Vercel serverless proxy for THOR.
// The browser talks to /api/chat on the same Vercel domain. This function
// forwards the request to the real Odin backend and streams the SSE process
// events straight back, so the Odin API key never reaches the browser.
export const config = { runtime: "edge" };

function backendBase() {
  return String(process.env.ODIN_API_URL || "").trim().replace(/\/+$/, "");
}

function backendUrl(path) {
  const base = backendBase();
  if (!base) return "";
  if (base.endsWith("/ask") && path === "/ask") return base;
  if (base.endsWith("/ask") && path === "/health") return base.slice(0, -4) + "/health";
  return base + path;
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

export default async function handler(request) {
  const target = backendUrl(request.method === "GET" ? "/health" : "/ask");
  if (!target) {
    return json({
      error: "ODIN_API_URL is not set on Vercel. Add it in Project Settings > Environment Variables, then redeploy.",
    }, 500);
  }

  const headers = { accept: "text/event-stream, application/json" };
  if (process.env.ODIN_API_KEY) headers.authorization = `Bearer ${process.env.ODIN_API_KEY}`;

  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers: request.method === "GET" ? headers : { ...headers, "content-type": "application/json" },
      body: request.method === "GET" ? undefined : await request.text(),
      // Do not let an intermediary buffer the thinking/status stream.
      cache: "no-store",
    });

    const responseHeaders = new Headers();
    responseHeaders.set("content-type", upstream.headers.get("content-type") || "application/json; charset=utf-8");
    responseHeaders.set("cache-control", "no-store, no-cache, must-revalidate");
    responseHeaders.set("x-accel-buffering", "no");
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch (error) {
    return json({
      error: "THOR backend is unreachable. Keep the Odin PC/server and its tunnel online, then check ODIN_API_URL.",
      detail: String(error && error.message ? error.message : error),
    }, 502);
  }
}
