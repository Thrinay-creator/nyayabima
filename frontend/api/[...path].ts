export const config = {
  runtime: 'edge',
};

export default async function handler(req: Request): Promise<Response> {
  const backendOrigin = process.env.BACKEND_ORIGIN?.replace(/\/$/, '');
  if (!backendOrigin) {
    return new Response(
      JSON.stringify({ detail: 'Staging proxy misconfigured: BACKEND_ORIGIN is not set.' }),
      {
        status: 503,
        headers: {
          'Content-Type': 'application/json',
          'Cache-Control': 'no-store, no-cache, must-revalidate, private',
        },
      }
    );
  }

  const incomingUrl = new URL(req.url);
  const targetUrl = `${backendOrigin}${incomingUrl.pathname}${incomingUrl.search}`;

  const forwardHeaders = new Headers(req.headers);
  forwardHeaders.delete('host');
  forwardHeaders.delete('connection');
  forwardHeaders.set('x-forwarded-host', incomingUrl.host);
  forwardHeaders.set('x-forwarded-proto', incomingUrl.protocol.replace(':', ''));

  try {
    const upstream = await fetch(targetUrl, {
      method: req.method,
      headers: forwardHeaders,
      body: req.method === 'GET' || req.method === 'HEAD' ? undefined : req.body,
      redirect: 'manual',
    });

    const respHeaders = new Headers();
    upstream.headers.forEach((value, key) => {
      const lower = key.toLowerCase();
      if (
        lower !== 'content-encoding' &&
        lower !== 'transfer-encoding' &&
        lower !== 'connection' &&
        lower !== 'keep-alive' &&
        lower !== 'set-cookie'
      ) {
        respHeaders.set(key, value);
      }
    });

    const setCookies =
      typeof (upstream.headers as unknown as { getSetCookie?: () => string[] }).getSetCookie === 'function'
        ? (upstream.headers as unknown as { getSetCookie: () => string[] }).getSetCookie()
        : upstream.headers.get('set-cookie')
          ? [upstream.headers.get('set-cookie')!]
          : [];
    for (const cookie of setCookies) {
      respHeaders.append('Set-Cookie', cookie);
    }

    respHeaders.set('Cache-Control', 'no-store, no-cache, must-revalidate, private');
    respHeaders.set('Pragma', 'no-cache');

    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: respHeaders,
    });
  } catch {
    return new Response(
      JSON.stringify({ detail: 'Unable to reach NyayaBima backend service. Please retry shortly.' }),
      {
        status: 502,
        headers: {
          'Content-Type': 'application/json',
          'Cache-Control': 'no-store, no-cache, must-revalidate, private',
        },
      }
    );
  }
}
