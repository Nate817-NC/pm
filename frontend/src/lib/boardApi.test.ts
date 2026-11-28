import {
  BoardApiError,
  createCard,
  deleteCard,
  editCard,
  getBoard,
  importLegacyBoard,
  moveCard,
  parseBoardResponse,
  renameColumn,
  getChatHistory,
  sendChatMessage,
} from "@/lib/boardApi";

const makeResponse = (body: unknown, status = 200) =>
  ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }) as Response;

const emptyBoardResponse = () => ({
  id: "board-1",
  title: "My Board",
  columns: ["backlog", "discovery", "progress", "review", "done"].map(
    (column_key, position) => ({
      id: `column-${position}`,
      column_key,
      position,
      title: column_key,
      cards: [] as {
        id: string;
        column_id: string;
        title: string;
        details: string;
        position: number;
      }[],
    })
  ),
});

describe("boardApi", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("maps an empty and populated response to the board view model", () => {
    const empty = parseBoardResponse(emptyBoardResponse());
    expect(empty.columns).toHaveLength(5);
    expect(empty.cards).toEqual({});

    const response = emptyBoardResponse();
    response.columns[0].cards.push({
      id: "card-1",
      column_id: "column-0",
      title: "Mapped card",
      details: "Ordered card",
      position: 0,
    });
    const board = parseBoardResponse(response);

    expect(board.columns[0]).toEqual({
      id: "column-0",
      key: "backlog",
      title: "backlog",
      cardIds: ["card-1"],
    });
    expect(board.cards["card-1"]).toEqual({
      id: "card-1",
      title: "Mapped card",
      details: "Ordered card",
    });
  });

  it("rejects malformed or out-of-order board responses", () => {
    const response = emptyBoardResponse();
    response.columns.reverse();

    expect(() => parseBoardResponse(response)).toThrow(
      "The server returned an invalid board."
    );
    expect(() => parseBoardResponse({ columns: [] })).toThrow(
      "The server returned an invalid board."
    );
  });

  it("uses the board endpoints and request payloads for all mutations", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(makeResponse(emptyBoardResponse()));
    vi.stubGlobal("fetch", fetchMock);

    await getBoard();
    await renameColumn("column-1", "Research");
    await createCard("column-2", "New card", "Details");
    await editCard("card-1", "Edited", "Updated details");
    await deleteCard("card-1");
    await moveCard("card-1", "column-3", 2);
    await importLegacyBoard({
      columns: [
        { column_key: "backlog", title: "Backlog", cards: [] },
        { column_key: "discovery", title: "Discovery", cards: [] },
        { column_key: "progress", title: "Progress", cards: [] },
        { column_key: "review", title: "Review", cards: [] },
        { column_key: "done", title: "Done", cards: [] },
      ],
    });

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/board",
      "/api/board/columns/column-1",
      "/api/board/columns/column-2/cards",
      "/api/board/cards/card-1",
      "/api/board/cards/card-1",
      "/api/board/cards/card-1/position",
      "/api/board/import",
    ]);
    expect(fetchMock.mock.calls[1][1]).toMatchObject({
      method: "PATCH",
      body: JSON.stringify({ title: "Research" }),
    });
    expect(fetchMock.mock.calls[2][1]).toMatchObject({
      method: "POST",
      body: JSON.stringify({ title: "New card", details: "Details" }),
    });
    expect(fetchMock.mock.calls[3][1]).toMatchObject({
      method: "PATCH",
      body: JSON.stringify({ title: "Edited", details: "Updated details" }),
    });
    expect(fetchMock.mock.calls[4][1]).toMatchObject({ method: "DELETE" });
    expect(fetchMock.mock.calls[5][1]).toMatchObject({
      method: "PUT",
      body: JSON.stringify({ column_id: "column-3", position: 2 }),
    });
  });

  it("surfaces API errors and network failures", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(makeResponse({ detail: "Board not found" }, 404))
      .mockRejectedValueOnce(new Error("network unavailable"));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getBoard()).rejects.toMatchObject({
      message: "Board not found",
      status: 404,
    } satisfies Partial<BoardApiError>);
    await expect(getBoard()).rejects.toThrow("network unavailable");
  });

  it("loads history and maps structured AI chat responses", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        makeResponse({
          history: [{ role: "user", content: "Hello" }, { role: "assistant", content: "Hi" }],
        })
      )
      .mockResolvedValueOnce(
        makeResponse({
          message: "Created the card",
          updates_applied: 1,
          board: emptyBoardResponse(),
          history: [{ role: "user", content: "Create a card" }, { role: "assistant", content: "Created the card" }],
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getChatHistory()).resolves.toEqual([
      { role: "user", content: "Hello" },
      { role: "assistant", content: "Hi" },
    ]);
    await expect(sendChatMessage("Create a card")).resolves.toMatchObject({
      message: "Created the card",
      updatesApplied: 1,
      history: [
        { role: "user", content: "Create a card" },
        { role: "assistant", content: "Created the card" },
      ],
    });
    expect(fetchMock.mock.calls[1][1]).toMatchObject({
      method: "POST",
      body: JSON.stringify({ message: "Create a card" }),
    });
  });
});
