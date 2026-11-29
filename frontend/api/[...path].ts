export const config = { runtime: "edge" };

function fail(message: string, status = 500): Response {
  return new Response(JSON.stringify({ error: { code: "PROXY_FAILED", message, details: {}, request_id: crypto.randomUUID() } }), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

export default async function proxy(request: Request): Promise<Response> {
  const configured = process.env.CONFIG_BACKENDURL;
  if (!configured) return fail("Backend URL is not configured.");

  let backend: URL;
  try {
    backend = new URL(configured);
    if (backend.protocol !== "http:" && backend.protocol !== "https:") throw new Error("invalid protocol");
  } catch {
    return fail("Backend URL is invalid.");
  }

  const target = new URL(request.url);
  target.protocol = backend.protocol;
  target.host = backend.host;
  target.pathname = `${backend.pathname.replace(/\/+$/, "")}${target.pathname}`;

  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("content-length");

  try {
    const body = request.method === "GET" || request.method === "HEAD" ? undefined : await request.arrayBuffer();
    const response = await fetch(target, { method: request.method, headers, body, redirect: "manual", credentials: "omit" });
    const responseHeaders = new Headers(response.headers);
    responseHeaders.set("Cache-Control", "no-store");
    return new Response(response.body, { status: response.status, statusText: response.statusText, headers: responseHeaders });
  } catch {
    return fail("The backend could not be reached.", 502);
  }
}
