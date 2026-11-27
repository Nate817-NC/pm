import { initialData } from "@/lib/kanban";
import { loadBoard, saveBoard } from "@/lib/kanbanStorage";

describe("kanbanStorage", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("uses the demo board when no saved board exists", () => {
    expect(loadBoard(window.localStorage)).toEqual(initialData);
  });

  it("restores board changes saved in local storage", () => {
    const changedBoard = {
      ...initialData,
      columns: initialData.columns.map((column, index) =>
        index === 0 ? { ...column, title: "Saved Backlog" } : column
      ),
    };

    saveBoard(changedBoard, window.localStorage);

    expect(loadBoard(window.localStorage)).toEqual(changedBoard);
  });

  it("rejects malformed saved data", () => {
    window.localStorage.setItem("pm-kanban-board", JSON.stringify({ columns: [] }));

    expect(() => loadBoard(window.localStorage)).toThrow("Saved board data is invalid.");
  });
});
