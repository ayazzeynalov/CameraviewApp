import { NextRequest, NextResponse } from "next/server";

const AUTH_COOKIE = "auth_token";

function hasToken(request: NextRequest): boolean {
  return Boolean(request.cookies.get(AUTH_COOKIE)?.value);
}

function redirect(request: NextRequest, pathname: string): NextResponse {
  return NextResponse.redirect(new URL(pathname, request.url));
}

export function middleware(request: NextRequest): NextResponse {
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

  return NextResponse.next();
}

export const config = {
  matcher: ["/", "/login", "/dashboard/:path*", "/cameras/:path*"]
};
