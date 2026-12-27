"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";

import { ApiError, getMe, login } from "@/lib/api";
import { setAuthToken } from "@/lib/auth";

export default function LoginForm() {
  const router = useRouter();
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [staySignedIn, setStaySignedIn] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setError(null);
    setLoading(true);

    try {
      const tokenResponse = await login({ username, password, stay_signed_in: staySignedIn });
      setAuthToken(tokenResponse.access_token, { staySignedIn });
      await getMe();
      router.replace("/dashboard");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Login failed. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="login-form" onSubmit={handleSubmit}>
      <div className="field">
        <label htmlFor="username">Username</label>
        <input
          id="username"
          className="input"
          type="text"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          required
          autoComplete="username"
          placeholder="admin"
        />
      </div>

      <div className="field">
        <label htmlFor="password">Password</label>
        <input
          id="password"
          className="input"
          type="password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
          autoComplete="current-password"
          placeholder="Enter your password"
        />
      </div>

      <label className="checkbox-row compact">
        <input
          type="checkbox"
          checked={staySignedIn}
          onChange={(event) => setStaySignedIn(event.target.checked)}
        />
        <span>
          Stay signed in
          <small>Keep login across browser restarts on this trusted device.</small>
        </span>
      </label>

      {error ? <p className="error-banner" role="alert">{error}</p> : null}

      <button className="button lg block" type="submit" disabled={loading}>
        {loading ? "Signing in..." : "Sign in"}
      </button>

      <p className="auth-footer-note">
        By default, sign-in is session-only and expires when your browser closes.
      </p>
    </form>
  );
}
