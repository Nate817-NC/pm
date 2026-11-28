import type { BoardData, Card, Column } from "@/lib/kanban";
import type { LegacyBoardImport } from "@/lib/kanbanStorage";

const columnKeys = ["backlog", "discovery", "progress", "review", "done"] as const;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

export class BoardApiError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message);
  }
}

export type ChatMessage = {
  role: "user" | "assistant";
  content: string;
};

export type AIChatResult = {
  message: string;
  updatesApplied: number;
  board: BoardData;
  history: ChatMessage[];
};

const errorMessage = async (response: Response): Promise<string> => {
  try {
    const body: unknown = await response.json();
    if (isRecord(body) && typeof body.detail === "string") {
      return body.detail;
    }
  } catch {
    return `Request failed (${response.status}).`;
  }
  return `Request failed (${response.status}).`;
};

const request = async (
  path: string,
  method?: string,
  body?: unknown
): Promise<unknown> => {
  const response = await fetch(path, {
    ...(method ? { method } : {}),
    ...(body === undefined
      ? {}
      : {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
  });
  if (!response.ok) {
    throw new BoardApiError(
      await errorMessage(response),
      response.status
    );
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
};

const parseChatMessages = (value: unknown): ChatMessage[] => {
  if (!Array.isArray(value)) {
    throw new Error("The server returned invalid conversation history.");
  }
  return value.map((message) => {
    if (
      !isRecord(message) ||
      (message.role !== "user" && message.role !== "assistant") ||
      typeof message.content !== "string"
    ) {
      throw new Error("The server returned invalid conversation history.");
    }
    return { role: message.role, content: message.content };
  });
};

export const getChatHistory = async (): Promise<ChatMessage[]> => {
  const value = await request("/api/ai/chat/history");
  if (!isRecord(value) || !("history" in value)) {
    throw new Error("The server returned invalid conversation history.");
  }
  return parseChatMessages(value.history);
};

export const sendChatMessage = async (
  message: string
): Promise<AIChatResult> => {
  const value = await request("/api/ai/chat", "POST", { message });
  if (
    !isRecord(value) ||
    typeof value.message !== "string" ||
    typeof value.updates_applied !== "number" ||
    !("board" in value)
  ) {
    throw new Error("The server returned an invalid AI response.");
  }
  return {
    message: value.message,
    updatesApplied: value.updates_applied,
    board: parseBoardResponse(value.board),
    history: parseChatMessages(value.history),
  };
};

export const parseBoardResponse = (value: unknown): BoardData => {
  if (
    !isRecord(value) ||
    typeof value.id !== "string" ||
    typeof value.title !== "string" ||
    !Array.isArray(value.columns) ||
    value.columns.length !== columnKeys.length
  ) {
    throw new Error("The server returned an invalid board.");
  }

  const cards: Record<string, Card> = {};
  const columns: Column[] = [];
  const columnIds = new Set<string>();

  for (const [index, rawColumn] of value.columns.entries()) {
    if (
      !isRecord(rawColumn) ||
      typeof rawColumn.id !== "string" ||
      columnIds.has(rawColumn.id) ||
      typeof rawColumn.column_key !== "string" ||
      rawColumn.column_key !== columnKeys[index] ||
      rawColumn.position !== index ||
      typeof rawColumn.title !== "string" ||
      !Array.isArray(rawColumn.cards)
    ) {
      throw new Error("The server returned an invalid board.");
    }
    columnIds.add(rawColumn.id);

    const cardIds: string[] = [];
    for (const [position, rawCard] of rawColumn.cards.entries()) {
      if (
        !isRecord(rawCard) ||
        typeof rawCard.id !== "string" ||
        rawCard.column_id !== rawColumn.id ||
        typeof rawCard.title !== "string" ||
        typeof rawCard.details !== "string" ||
        rawCard.position !== position ||
        Object.hasOwn(cards, rawCard.id)
      ) {
        throw new Error("The server returned an invalid board.");
      }

      const card: Card = {
        id: rawCard.id,
        title: rawCard.title,
        details: rawCard.details,
      };
      cards[card.id] = card;
      cardIds.push(card.id);
    }

    columns.push({
      id: rawColumn.id,
      key: rawColumn.column_key,
      title: rawColumn.title,
      cardIds,
    });
  }

  return { columns, cards };
};

export const getBoard = async (): Promise<BoardData> =>
  parseBoardResponse(await request("/api/board"));

export const renameColumn = async (
  columnId: string,
  title: string
): Promise<void> => {
  await request(`/api/board/columns/${encodeURIComponent(columnId)}`, "PATCH", {
    title,
  });
};

export const createCard = async (
  columnId: string,
  title: string,
  details: string
): Promise<void> => {
  await request(
    `/api/board/columns/${encodeURIComponent(columnId)}/cards`,
    "POST",
    { title, details }
  );
};

export const editCard = async (
  cardId: string,
  title: string,
  details: string
): Promise<void> => {
  await request(`/api/board/cards/${encodeURIComponent(cardId)}`, "PATCH", {
    title,
    details,
  });
};

export const deleteCard = async (cardId: string): Promise<void> => {
  await request(`/api/board/cards/${encodeURIComponent(cardId)}`, "DELETE");
};

export const moveCard = async (
  cardId: string,
  columnId: string,
  position: number
): Promise<void> => {
  await request(
    `/api/board/cards/${encodeURIComponent(cardId)}/position`,
    "PUT",
    { column_id: columnId, position }
  );
};

export const importLegacyBoard = async (
  board: LegacyBoardImport
): Promise<void> => {
  await request("/api/board/import", "POST", board);
};
