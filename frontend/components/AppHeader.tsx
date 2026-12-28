"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { logout } from "@/lib/api";

type AppHeaderProps = {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  showLogout?: boolean;
};

type HeaderLink = {
  href: string;
  label: string;
  active: boolean;
};

function useNavLinks(pathname: string): HeaderLink[] {
  return [
    {
      href: "/dashboard",
      label: "Dashboard",
      active: pathname.startsWith("/dashboard") || (pathname.startsWith("/cameras/") && pathname !== "/cameras/new")
    },
    {
      href: "/cameras/new",
      label: "Add Camera",
      active: pathname === "/cameras/new"
    }
  ];
}

export default function AppHeader({ title, subtitle, actions, showLogout = true }: AppHeaderProps) {
  const router = useRouter();
  const pathname = usePathname();
  const navLinks = useNavLinks(pathname);
  const [logoutFailed, setLogoutFailed] = useState(false);

  async function handleLogout(): Promise<void> {
    try {
      await logout();
      router.replace("/login");
    } catch {
      // Still signed in, so do not pretend otherwise.
      setLogoutFailed(true);
    }
  }

  return (
    <header className="header">
      <div className="header-shell">
        <div className="header-main">
          <div className="header-branding">
            <Link href="/dashboard" className="brand-link">
              <span className="brand-mark" aria-hidden="true" />
              <div>
                <p className="brand-eyebrow">Home Security</p>
                <h1 className="brand-title">{title}</h1>
              </div>
            </Link>
            {subtitle ? <p className="brand-subtitle">{subtitle}</p> : null}
          </div>

          <div className="header-actions">
            {actions}
            {showLogout ? (
              <button type="button" className="button ghost" onClick={() => void handleLogout()}>
                {logoutFailed ? "Logout failed, try again" : "Logout"}
              </button>
            ) : null}
          </div>
        </div>

        <nav className="header-nav" aria-label="Main navigation">
          {navLinks.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              className={`header-nav-link ${link.active ? "active" : ""}`}
              aria-current={link.active ? "page" : undefined}
            >
              {link.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}
