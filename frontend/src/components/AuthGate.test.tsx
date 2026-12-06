import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthGate } from "@/components/AuthGate";
import { columnKeys } from "@/lib/boardApi";

const response = (status: number, body: unknown = {}) =>
  ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }) as Response;

const emptyBoard = {
  id: "board-1",
  title: "My Board",
  columns: columnKeys.map(
    (column_key, position) => ({
      id: `column-${position}`,
      column_key,
      position,
      title: column_key,
      cards: [],
    })
  ),
};

describe("AuthGate", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("keeps the board hidden when the user has no session", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response(401)));
    render(<AuthGate />);

    expect(await screen.findByRole("heading", { name: "Sign in to your board" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Kanban Studio" })).not.toBeInTheDocument();
  });

  it("shows a sign-in error, then signs in and logs out", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(response(401))
      .mockResolvedValueOnce(response(401))
      .mockResolvedValueOnce(response(200))
      .mockResolvedValueOnce(response(200, emptyBoard))
      .mockResolvedValueOnce(response(200, { history: [] }))
      .mockResolvedValueOnce(response(200));
    vi.stubGlobal("fetch", fetchMock);
    render(<AuthGate />);

    await screen.findByRole("heading", { name: "Sign in to your board" });
    await userEvent.type(screen.getByLabelText("Username"), "user");
    await userEvent.type(screen.getByLabelText("Password"), "incorrect");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid username or password."
    );
    expect(screen.queryByTestId("column-col-backlog")).not.toBeInTheDocument();

    await userEvent.clear(screen.getByLabelText("Password"));
    await userEvent.type(screen.getByLabelText("Password"), "password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Kanban Studio" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Log out" }));
    await waitFor(() =>
      expect(screen.queryByRole("heading", { name: "Kanban Studio" })).not.toBeInTheDocument()
    );
    expect(screen.getByRole("heading", { name: "Sign in to your board" })).toBeInTheDocument();
  });

  it("reports session-check failures and can retry", async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new Error("network unavailable"))
      .mockResolvedValueOnce(response(401));
    vi.stubGlobal("fetch", fetchMock);
    render(<AuthGate />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unable to check your sign-in. Please try again."
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry connection" }));
    expect(await screen.findByRole("heading", { name: "Sign in to your board" })).toBeInTheDocument();
  });
});
