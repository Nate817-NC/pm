import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AIChatSidebar } from "@/components/AIChatSidebar";
import type { AIChatResult } from "@/lib/boardApi";

const chatResult = (history: AIChatResult["history"]): AIChatResult => ({
  message: "Done",
  updatesApplied: 0,
  board: { columns: [], cards: {} },
  history,
});

describe("AIChatSidebar", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders persisted history and sends a message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          history: [{ role: "assistant", content: "Welcome" }],
        }),
      })
    );
    const onSend = vi.fn().mockResolvedValue(
      chatResult([
        { role: "user", content: "Hello" },
        { role: "assistant", content: "Welcome back" },
      ])
    );
    render(<AIChatSidebar onSend={onSend} />);

    expect(await screen.findByText("Welcome")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Message"), "Hello");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Welcome back")).toBeInTheDocument();
    expect(onSend).toHaveBeenCalledWith("Hello");
  });

  it("shows an error and retries without duplicating the user message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ history: [] }),
      })
    );
    const onSend = vi
      .fn()
      .mockRejectedValueOnce(new Error("service unavailable"))
      .mockResolvedValueOnce(
        chatResult([
          { role: "user", content: "Try again" },
          { role: "assistant", content: "Recovered" },
        ])
      );
    render(<AIChatSidebar onSend={onSend} />);

    await userEvent.type(screen.getByLabelText("Message"), "Try again");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unable to reach the AI service"
    );
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Recovered")).toBeInTheDocument();
    expect(onSend).toHaveBeenNthCalledWith(1, "Try again");
    expect(onSend).toHaveBeenNthCalledWith(2, "Try again");
    expect(screen.getAllByText("Try again")).toHaveLength(1);
  });

  it("prevents duplicate sends while pending", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ history: [] }),
      })
    );
    let resolveSend!: (result: AIChatResult) => void;
    const onSend = vi.fn().mockImplementation(
      () =>
        new Promise<AIChatResult>((resolve) => {
          resolveSend = resolve;
        })
    );
    render(<AIChatSidebar onSend={onSend} />);

    await userEvent.type(screen.getByLabelText("Message"), "Only once");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(screen.getByRole("button", { name: "Sending..." })).toBeDisabled();
    expect(onSend).toHaveBeenCalledTimes(1);
    await act(async () => {
      resolveSend(
        chatResult([
          { role: "user", content: "Only once" },
          { role: "assistant", content: "Done" },
        ])
      );
    });
  });
});
