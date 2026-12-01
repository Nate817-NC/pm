import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { KanbanBoard } from "@/components/KanbanBoard";

type TestCard = {
  id: string;
  column_id: string;
  title: string;
  details: string;
  position: number;
};

const makeBoard = (cards: TestCard[] = []) => ({
  id: "board-1",
  title: "My Board",
  columns: ["backlog", "discovery", "progress", "review", "done"].map(
    (column_key, position) => ({
      id: `column-${column_key}`,
      column_key,
      position,
      title: column_key === "progress" ? "In Progress" : column_key,
      cards: cards
        .filter((card) => card.column_id === `column-${column_key}`)
        .sort((left, right) => left.position - right.position),
    })
  ),
});

const jsonResponse = (body: unknown, status = 200) =>
  ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }) as Response;

const renderBoard = async (fetchMock: ReturnType<typeof vi.fn>) => {
  vi.stubGlobal("fetch", fetchMock);
  render(<KanbanBoard onLogout={() => {}} />);
  await screen.findByTestId("column-backlog");
};

describe("KanbanBoard", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("loads the empty board from the API", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(makeBoard()));
    await renderBoard(fetchMock);

    expect(screen.getAllByTestId(/column-/i)).toHaveLength(5);
    expect(fetchMock).toHaveBeenCalledWith("/api/board", {});
  });

  it("renames a column through the API and refreshes the board", async () => {
    const updatedBoard = makeBoard();
    updatedBoard.columns[0].title = "Planning";
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse({ history: [] }))
      .mockResolvedValueOnce(jsonResponse({ id: "column-backlog", title: "Planning" }))
      .mockResolvedValueOnce(jsonResponse(updatedBoard));
    await renderBoard(fetchMock);

    const input = within(screen.getByTestId("column-backlog")).getByLabelText(
      "Column title"
    );
    await userEvent.clear(input);
    await userEvent.type(input, "Planning");
    fireEvent.blur(input);

    expect(await screen.findByDisplayValue("Planning")).toBeInTheDocument();
    expect(fetchMock.mock.calls[2][1]).toMatchObject({
      method: "PATCH",
      body: JSON.stringify({ title: "Planning" }),
    });
  });

  it("adds a card and only removes it after the API confirms deletion", async () => {
    const createdCard = {
      id: "card-new",
      column_id: "column-backlog",
      title: "New card",
      details: "Notes",
      position: 0,
    };
    const populatedBoard = makeBoard([createdCard]);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse({ history: [] }))
      .mockResolvedValueOnce(jsonResponse(createdCard, 201))
      .mockResolvedValueOnce(jsonResponse(populatedBoard))
      .mockResolvedValueOnce(jsonResponse({ status: "deleted" }))
      .mockResolvedValueOnce(jsonResponse(makeBoard()));
    await renderBoard(fetchMock);

    const column = screen.getByTestId("column-backlog");
    await userEvent.click(within(column).getByRole("button", { name: /add a card/i }));
    await userEvent.type(within(column).getByPlaceholderText("Card title"), "New card");
    await userEvent.type(within(column).getByPlaceholderText("Details"), "Notes");
    await userEvent.click(within(column).getByRole("button", { name: /add card/i }));
    expect(await within(column).findByText("New card")).toBeInTheDocument();

    await userEvent.click(
      within(column).getByRole("button", { name: "Delete New card" })
    );
    expect(await within(column).queryByText("New card")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls[2][1]).toMatchObject({
      method: "POST",
      body: JSON.stringify({ title: "New card", details: "Notes" }),
    });
    expect(fetchMock.mock.calls[4][1]).toMatchObject({ method: "DELETE" });
  });

  it("edits a card only after the backend confirms the change", async () => {
    const original = {
      id: "card-1",
      column_id: "column-backlog",
      title: "Original",
      details: "Details",
      position: 0,
    };
    const updated = { ...original, title: "Updated" };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(makeBoard([original])))
      .mockResolvedValueOnce(jsonResponse({ history: [] }))
      .mockResolvedValueOnce(jsonResponse(updated))
      .mockResolvedValueOnce(jsonResponse(makeBoard([updated])));
    await renderBoard(fetchMock);

    const card = screen.getByTestId("card-card-1");
    await userEvent.click(within(card).getByRole("button", { name: "Edit Original" }));
    await userEvent.clear(within(card).getByLabelText("Card title"));
    await userEvent.type(within(card).getByLabelText("Card title"), "Updated");
    await userEvent.click(within(card).getByRole("button", { name: "Save" }));

    expect(await within(card).findByText("Updated")).toBeInTheDocument();
    expect(fetchMock.mock.calls[2][1]).toMatchObject({
      method: "PATCH",
      body: JSON.stringify({ title: "Updated", details: "Details" }),
    });
  });

  it("serializes writes without discarding another in-progress form", async () => {
    const renamedBoard = makeBoard();
    renamedBoard.columns[0].title = "Planning";
    const createdCard = {
      id: "card-new",
      column_id: "column-backlog",
      title: "Queued card",
      details: "",
      position: 0,
    };
    const finalBoard = makeBoard([createdCard]);
    finalBoard.columns[0].title = "Planning";
    let resolveRename!: (response: Response) => void;
    const renameResponse = new Promise<Response>((resolve) => {
      resolveRename = resolve;
    });
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse({ history: [] }))
      .mockImplementationOnce(() => renameResponse)
      .mockResolvedValueOnce(jsonResponse(renamedBoard))
      .mockResolvedValueOnce(jsonResponse(createdCard, 201))
      .mockResolvedValueOnce(jsonResponse(finalBoard));
    await renderBoard(fetchMock);

    const column = screen.getByTestId("column-backlog");
    const titleInput = within(column).getByLabelText("Column title");
    await userEvent.clear(titleInput);
    await userEvent.type(titleInput, "Planning");
    await userEvent.keyboard("{Enter}");
    await screen.findByText("Saving changes...");

    await userEvent.click(within(column).getByRole("button", { name: /add a card/i }));
    await userEvent.type(within(column).getByPlaceholderText("Card title"), "Queued card");
    await userEvent.click(within(column).getByRole("button", { name: /add card/i }));

    expect(fetchMock).toHaveBeenCalledTimes(3);
    resolveRename(jsonResponse({ id: "column-backlog", title: "Planning" }));

    expect(await within(column).findByText("Queued card")).toBeInTheDocument();
    expect(within(column).getByLabelText("Column title")).toHaveValue("Planning");
    expect(fetchMock).toHaveBeenCalledTimes(6);
  });

  it("shows failed writes, reconciles from the server, and allows retry", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse({ history: [] }))
      .mockResolvedValueOnce(jsonResponse({ detail: "Service unavailable" }, 503))
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse(makeBoard()));
    await renderBoard(fetchMock);

    const column = screen.getByTestId("column-backlog");
    await userEvent.click(within(column).getByRole("button", { name: /add a card/i }));
    await userEvent.type(within(column).getByPlaceholderText("Card title"), "Retry me");
    await userEvent.click(within(column).getByRole("button", { name: /add card/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Service unavailable");
    expect(within(column).getByPlaceholderText("Card title")).toHaveValue("Retry me");
    expect(within(column).queryByText("Retry me")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("column-backlog")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("applies the board returned by AI chat", async () => {
    const aiBoard = makeBoard([
      {
        id: "ai-card",
        column_id: "column-review",
        title: "AI card",
        details: "",
        position: 0,
      },
    ]);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse({ history: [] }))
      .mockResolvedValueOnce(
        jsonResponse({
          message: "Added it.",
          updates_applied: 1,
          board: aiBoard,
          history: [
            { role: "user", content: "Add a card" },
            { role: "assistant", content: "Added it." },
          ],
        })
      );
    await renderBoard(fetchMock);

    await userEvent.type(screen.getByLabelText("Message"), "Add a card");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(
      await within(screen.getByTestId("column-review")).findByText("AI card")
    ).toBeInTheDocument();
    expect(await screen.findByText("Added it.")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("keeps the board usable after AI chat fails", async () => {
    const renamedBoard = makeBoard();
    renamedBoard.columns[0].title = "Planning";
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse({ history: [] }))
      .mockResolvedValueOnce(
        jsonResponse({ detail: "OpenRouter request timed out" }, 504)
      )
      .mockResolvedValueOnce(jsonResponse(makeBoard()))
      .mockResolvedValueOnce(jsonResponse({ id: "column-backlog" }))
      .mockResolvedValueOnce(jsonResponse(renamedBoard));
    await renderBoard(fetchMock);

    await userEvent.type(screen.getByLabelText("Message"), "Add a card");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    const alerts = await screen.findAllByText("OpenRouter request timed out");
    expect(alerts.length).toBeGreaterThan(0);

    const input = within(screen.getByTestId("column-backlog")).getByLabelText(
      "Column title"
    );
    await userEvent.clear(input);
    await userEvent.type(input, "Planning");
    fireEvent.blur(input);
    expect(await screen.findByDisplayValue("Planning")).toBeInTheDocument();
  });
});
