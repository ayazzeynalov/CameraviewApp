import type { Metadata } from "next";
import localFont from "next/font/local";
import type { ReactNode } from "react";

import "./globals.css";

// Kept in the repository so that the build does not depend on Google Fonts.
const manrope = localFont({
  src: "./fonts/Manrope-Variable.woff2",
  weight: "200 800",
  variable: "--font-sans",
  display: "swap"
});

export const metadata: Metadata = {
  title: "Home Camera Monitor",
  description: "Personal home camera monitoring dashboard"
};

// Pages that are built in advance cannot contain the nonce from proxy.ts, and the
// Content-Security-Policy would block their scripts.
export const dynamic = "force-dynamic";

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className={manrope.variable}>{children}</body>
    </html>
  );
}
