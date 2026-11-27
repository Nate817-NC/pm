import {
  clearLegacyBoard,
  loadLegacyBoard,
  toLegacyBoardImport,
} from "@/lib/kanbanStorage";

const legacyBoard = {
  columns: [
    { id: "col-backlog", title: "Backlog", cardIds: ["card-1"] },
    { id: "col-discovery", title: "Discovery", cardIds: [] },
    { id: "col-progress", title: "In Progress", cardIds: [] },
    { id: "col-review", title: "Review", cardIds: [] },
    { id: "col-done", title: "Done", cardIds: [] },
  ],
  cards: {
    "card-1": {
      id: "card-1",
      title: "Saved card",
      details: "Keep this during migration.",
    },
  },
};

describe("legacy browser board migration", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("returns no board when no legacy data is saved", () => {
    expect(loadLegacyBoard(window.localStorage)).toBeNull();
  });

  it("maps legacy columns and card order to the import request", () => {
    window.localStorage.setItem("pm-kanban-board", JSON.stringify(legacyBoard));
    const saved = loadLegacyBoard(window.localStorage);
    if (!saved) throw new Error("Expected legacy board data.");

    expect(saved).toEqual(legacyBoard);
    expect(toLegacyBoardImport(saved)).toEqual({
      columns: [
        {
          column_key: "backlog",
          title: "Backlog",
          cards: [legacyBoard.cards["card-1"]],
        },
        { column_key: "discovery", title: "Discovery", cards: [] },
        { column_key: "progress", title: "In Progress", cards: [] },
        { column_key: "review", title: "Review", cards: [] },
        { column_key: "done", title: "Done", cards: [] },
      ],
    });
  });

  it("rejects malformed or structurally incomplete legacy boards", () => {
    window.localStorage.setItem("pm-kanban-board", JSON.stringify({ columns: [] }));
    expect(() => loadLegacyBoard(window.localStorage)).toThrow(
      "Saved browser board data is invalid."
    );

    expect(() =>
      toLegacyBoardImport({ ...legacyBoard, columns: legacyBoard.columns.slice(0, 4) })
    ).toThrow("Saved browser board does not have five fixed columns.");
  });

  it("clears legacy data only after migration is complete", () => {
    window.localStorage.setItem("pm-kanban-board", JSON.stringify(legacyBoard));

    clearLegacyBoard(window.localStorage);

    expect(window.localStorage.getItem("pm-kanban-board")).toBeNull();
  });
});
