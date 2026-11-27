import type { Card } from "@/lib/kanban";

const STORAGE_KEY = "pm-kanban-board";
const columnKeys = ["backlog", "discovery", "progress", "review", "done"];

type LegacyColumn = {
  id: string;
  title: string;
  cardIds: string[];
};

export type LegacyBoardData = {
  columns: LegacyColumn[];
  cards: Record<string, Card>;
};

export type LegacyBoardImport = {
  columns: {
    column_key: string;
    title: string;
    cards: Card[];
  }[];
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isLegacyBoard = (value: unknown): value is LegacyBoardData => {
  if (!isRecord(value)) return false;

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

export const loadLegacyBoard = (storage: Storage): LegacyBoardData | null => {
  const serializedBoard = storage.getItem(STORAGE_KEY);
  if (serializedBoard === null) return null;

  const board: unknown = JSON.parse(serializedBoard);
  if (!isLegacyBoard(board)) {
    throw new Error("Saved browser board data is invalid.");
  }
  return board;
};

export const toLegacyBoardImport = (
  board: LegacyBoardData
): LegacyBoardImport => {
  if (board.columns.length !== columnKeys.length) {
    throw new Error("Saved browser board does not have five fixed columns.");
  }

  const seenCards = new Set<string>();
  const columns = board.columns.map((column, index) => ({
    column_key: columnKeys[index],
    title: column.title,
    cards: column.cardIds.map((id) => {
      if (seenCards.has(id)) {
        throw new Error("Saved browser board contains duplicate card entries.");
      }
      seenCards.add(id);
      return board.cards[id];
    }),
  }));
  if (seenCards.size !== Object.keys(board.cards).length) {
    throw new Error("Saved browser board contains unassigned cards.");
  }

  return { columns };
};

export const clearLegacyBoard = (storage: Storage): void => {
  storage.removeItem(STORAGE_KEY);
};
