import { initialData, type BoardData } from "@/lib/kanban";

const STORAGE_KEY = "pm-kanban-board";

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isBoardData = (value: unknown): value is BoardData => {
  if (!isRecord(value)) {
    return false;
  }

  const { columns, cards } = value;
  if (!Array.isArray(columns) || !isRecord(cards)) return false;

  const cardsAreValid = Object.entries(cards).every(
    ([id, card]) =>
      isRecord(card) &&
      card.id === id &&
      typeof card.title === "string" &&
      typeof card.details === "string"
  );
  const columnsAreValid = columns.every(
    (column) =>
      isRecord(column) &&
      typeof column.id === "string" &&
      typeof column.title === "string" &&
      Array.isArray(column.cardIds) &&
      column.cardIds.every(
        (id) => typeof id === "string" && Object.hasOwn(cards, id)
      )
  );

  return cardsAreValid && columnsAreValid;
};

export const loadBoard = (storage: Storage): BoardData => {
  const serializedBoard = storage.getItem(STORAGE_KEY);
  if (serializedBoard === null) return initialData;

  const board: unknown = JSON.parse(serializedBoard);
  if (!isBoardData(board)) {
    throw new Error("Saved board data is invalid.");
  }
  return board;
};

export const saveBoard = (board: BoardData, storage: Storage): void => {
  storage.setItem(STORAGE_KEY, JSON.stringify(board));
};
