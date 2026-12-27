import { NextRequest, NextResponse } from "next/server";

const AUTH_COOKIE = "auth_token";
const IS_DEVELOPMENT = process.env.NODE_ENV === "development";

// Only decides which page to show. The pages contain no data, and the API checks on
// every request whether the session is really valid.
function hasToken(request: NextRequest): boolean {
  return Boolean(request.cookies.get(AUTH_COOKIE)?.value);
}

function redirect(request: NextRequest, pathname: string): NextResponse {
  return NextResponse.redirect(new URL(pathname, request.url));
}

// Normally the API has the same origin as the page. In development it can be another one.
function apiOrigin(): string {
  const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL || "";
  return /^https?:\/\//.test(baseUrl) ? new URL(baseUrl).origin : "";
}

function contentSecurityPolicy(nonce: string): string {
  const api = apiOrigin();
  return [
    "default-src 'none'",
    // Next.js puts small scripts into the page. Each needs the nonce of this answer, so a
    // script that somebody managed to inject does not run. The development server needs eval.
    `script-src 'self' 'nonce-${nonce}'${IS_DEVELOPMENT ? " 'unsafe-eval'" : ""}`,
    `style-src 'self'${IS_DEVELOPMENT ? " 'unsafe-inline'" : ""}`,
    "font-src 'self'",
    `img-src 'self' ${api}`,
    `connect-src 'self' ${api}${IS_DEVELOPMENT ? " ws:" : ""}`,
    // hls.js feeds the video from memory and works in a background thread, both as blob:.
    "media-src 'self' blob:",
    "worker-src 'self' blob:",
    "form-action 'self'",
    "base-uri 'none'",
    "frame-ancestors 'none'"
  ]
    .map((directive) => directive.trim())
    .join("; ");
}

export function proxy(request: NextRequest): NextResponse {
  const pathname = request.nextUrl.pathname;
  const loggedIn = hasToken(request);

  const protectedRoute = pathname.startsWith("/dashboard") || pathname.startsWith("/cameras");

  if (pathname === "/") {
    return redirect(request, loggedIn ? "/dashboard" : "/login");
  }

  if (pathname === "/login" && loggedIn) {
    return redirect(request, "/dashboard");
  }

  if (protectedRoute && !loggedIn) {
    return redirect(request, "/login");
  }

  const policy = contentSecurityPolicy(crypto.randomUUID());
  // Next.js reads the nonce from the request header and adds it to its own scripts.
  const headers = new Headers(request.headers);
  headers.set("Content-Security-Policy", policy);

  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

export const config = {
  // Every page, also the one for unknown addresses, but no static files.
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"]
};
