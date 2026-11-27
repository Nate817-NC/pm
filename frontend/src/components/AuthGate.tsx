"use client";

import { useEffect, useState, type FormEvent } from "react";
import { KanbanBoard } from "@/components/KanbanBoard";

type AuthStatus = "checking" | "signed-out" | "signed-in" | "error";

export const AuthGate = () => {
  const [status, setStatus] = useState<AuthStatus>("checking");
  const [message, setMessage] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const checkSession = async () => {
    setStatus("checking");
    setMessage("");
    try {
      const response = await fetch("/api/auth/me");
      setStatus(response.ok ? "signed-in" : "signed-out");
    } catch {
      setStatus("error");
      setMessage("Unable to check your sign-in. Please try again.");
    }
  };

  useEffect(() => {
    void checkSession();
  }, []);

  const handleLogin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setIsSubmitting(true);
    setMessage("");

    const formData = new FormData(event.currentTarget);
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: formData.get("username"),
          password: formData.get("password"),
        }),
      });

      if (!response.ok) {
        setMessage(
          response.status === 401
            ? "Invalid username or password."
            : "Unable to sign in. Please try again."
        );
        return;
      }

      setStatus("signed-in");
    } catch {
      setMessage("Unable to sign in. Please check the server and try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleLogout = async () => {
    setMessage("");
    try {
      const response = await fetch("/api/auth/logout", { method: "POST" });
      if (!response.ok) {
        setMessage("Unable to log out. Please try again.");
        return;
      }
      setStatus("signed-out");
    } catch {
      setMessage("Unable to log out. Please check the server and try again.");
    }
  };

  if (status === "checking") {
    return (
      <main className="grid min-h-screen place-items-center px-6 text-sm text-[var(--gray-text)]" role="status">
        Checking sign-in...
      </main>
    );
  }

  if (status === "signed-in") {
    return <KanbanBoard onLogout={handleLogout} />;
  }

  return (
    <main className="relative grid min-h-screen place-items-center overflow-hidden px-6 py-12">
      <div className="pointer-events-none absolute left-0 top-0 h-[420px] w-[420px] -translate-x-1/3 -translate-y-1/3 rounded-full bg-[radial-gradient(circle,_rgba(32,157,215,0.25)_0%,_rgba(32,157,215,0.05)_55%,_transparent_70%)]" />
      <section className="relative w-full max-w-md rounded-[32px] border border-[var(--stroke)] bg-white/90 p-8 shadow-[var(--shadow)]">
        <p className="text-xs font-semibold uppercase tracking-[0.3em] text-[var(--gray-text)]">
          Project Management MVP
        </p>
        <h1 className="mt-3 font-display text-3xl font-semibold text-[var(--navy-dark)]">
          Sign in to your board
        </h1>
        <p className="mt-3 text-sm leading-6 text-[var(--gray-text)]">
          Enter your account details to continue to Kanban Studio.
        </p>
        <form onSubmit={handleLogin} className="mt-8 space-y-4">
          <label className="block text-sm font-semibold text-[var(--navy-dark)]">
            Username
            <input
              name="username"
              autoComplete="username"
              required
              className="mt-2 w-full rounded-xl border border-[var(--stroke)] bg-white px-4 py-3 text-sm font-normal outline-none focus:border-[var(--primary-blue)]"
            />
          </label>
          <label className="block text-sm font-semibold text-[var(--navy-dark)]">
            Password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
              className="mt-2 w-full rounded-xl border border-[var(--stroke)] bg-white px-4 py-3 text-sm font-normal outline-none focus:border-[var(--primary-blue)]"
            />
          </label>
          {message && (
            <p role="alert" className="text-sm font-medium text-[var(--secondary-purple)]">
              {message}
            </p>
          )}
          {status === "error" && (
            <button
              type="button"
              onClick={() => void checkSession()}
              className="text-sm font-semibold text-[var(--primary-blue)] underline"
            >
              Retry connection
            </button>
          )}
          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-full bg-[var(--secondary-purple)] px-5 py-3 text-sm font-semibold text-white transition hover:brightness-110 disabled:opacity-60"
          >
            {isSubmitting ? "Signing in..." : "Sign in"}
          </button>
        </form>
      </section>
    </main>
  );
};
