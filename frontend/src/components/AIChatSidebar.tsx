"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  BoardApiError,
  getChatHistory,
  type ChatMessage,
  type AIChatResult,
} from "@/lib/boardApi";

type AIChatSidebarProps = {
  onSend: (message: string) => Promise<AIChatResult>;
};

export const AIChatSidebar = ({ onSend }: AIChatSidebarProps) => {
  const [history, setHistory] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryMessage, setRetryMessage] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    void getChatHistory()
      .then((messages) => {
        if (active) setHistory(messages);
      })
      .catch((historyError) => {
        if (active) {
          setError(
            historyError instanceof BoardApiError
              ? historyError.message
              : "Unable to load conversation history."
          );
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (typeof bottomRef.current?.scrollIntoView === "function") {
      bottomRef.current.scrollIntoView({ block: "nearest" });
    }
  }, [history, pending]);

  const send = async (message: string, addToHistory = true) => {
    if (pending) return;
    setPending(true);
    setError(null);
    setRetryMessage(null);
    if (addToHistory) {
      setHistory((current) => [...current, { role: "user", content: message }]);
    }
    try {
      const result = await onSend(message);
      setHistory(result.history);
      setDraft("");
    } catch (sendError) {
      setRetryMessage(message);
      setError(
        sendError instanceof BoardApiError
          ? sendError.message
          : "Unable to reach the AI service. Please try again."
      );
    } finally {
      setPending(false);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const message = draft.trim();
    if (!message || pending) return;
    void send(message);
  };

  const handleRetry = () => {
    if (!retryMessage || pending) return;
    void send(retryMessage, false);
  };

  return (
    <aside
      aria-label="AI assistant"
      className="flex min-h-[420px] flex-col overflow-hidden rounded-[28px] border border-[var(--stroke)] bg-white/90 shadow-[var(--shadow)] xl:h-full xl:min-h-0"
    >
      <header className="border-b border-[var(--stroke)] px-5 py-4">
        <p className="text-xs font-semibold uppercase tracking-[0.25em] text-[var(--gray-text)]">
          AI Assistant
        </p>
        <p className="mt-1 text-sm text-[var(--navy-dark)]">
          Ask to create or change board cards
        </p>
      </header>

      <div className="flex-1 space-y-3 overflow-y-auto px-4 py-4" aria-live="polite">
        {history.length === 0 && !pending && (
          <p className="rounded-2xl bg-[var(--surface)] px-4 py-3 text-sm text-[var(--gray-text)]">
            Start with a request like &quot;Create a backlog card for design review.&quot;
          </p>
        )}
        {history.map((message, index) => (
          <div
            key={`${message.role}-${index}`}
            className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-6 ${
              message.role === "user"
                ? "ml-auto bg-[var(--primary-blue)] text-white"
                : "mr-auto bg-[var(--surface)] text-[var(--navy-dark)]"
            }`}
          >
            {message.content}
          </div>
        ))}
        {pending && (
          <p role="status" className="mr-auto rounded-2xl bg-[var(--surface)] px-4 py-3 text-sm text-[var(--gray-text)]">
            Thinking...
          </p>
        )}
        <div ref={bottomRef} />
      </div>

      {error && (
        <div className="border-t border-[var(--stroke)] px-4 py-3">
          <p role="alert" className="text-sm text-[var(--secondary-purple)]">
            {error}
          </p>
          {retryMessage && (
            <button
              type="button"
              onClick={handleRetry}
              disabled={pending}
              className="mt-2 text-sm font-semibold text-[var(--primary-blue)] underline disabled:opacity-60"
            >
              Retry
            </button>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="border-t border-[var(--stroke)] p-4">
        <label className="sr-only" htmlFor="ai-chat-message">
          Message
        </label>
        <textarea
          id="ai-chat-message"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          disabled={pending}
          rows={3}
          placeholder="Ask the AI..."
          className="w-full resize-none rounded-2xl border border-[var(--stroke)] bg-white px-4 py-3 text-sm text-[var(--navy-dark)] outline-none focus:border-[var(--primary-blue)] disabled:opacity-60"
        />
        <button
          type="submit"
          disabled={pending || draft.trim().length === 0}
          className="mt-3 w-full rounded-full bg-[var(--secondary-purple)] px-5 py-3 text-sm font-semibold text-white transition hover:brightness-110 disabled:opacity-60"
        >
          {pending ? "Sending..." : "Send"}
        </button>
      </form>
    </aside>
  );
};
