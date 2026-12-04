"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  closestCorners,
  pointerWithin,
  type CollisionDetection,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { sortableKeyboardCoordinates } from "@dnd-kit/sortable";
import { KanbanColumn } from "@/components/KanbanColumn";
import { KanbanCardPreview } from "@/components/KanbanCardPreview";
import { AIChatSidebar } from "@/components/AIChatSidebar";
import { moveCard as moveCardInColumns, type BoardData } from "@/lib/kanban";
import {
  BoardApiError,
  createCard,
  deleteCard,
  editCard,
  getBoard,
  importLegacyBoard,
  moveCard,
  renameColumn,
  sendChatMessage,
  type AIChatResult,
} from "@/lib/boardApi";
import {
  clearLegacyBoard,
  loadLegacyBoard,
  toLegacyBoardImport,
} from "@/lib/kanbanStorage";

type BoardMutation = (board: BoardData) => Promise<void>;

const requestError = (error: unknown): string =>
  error instanceof BoardApiError
    ? error.message
    : "Unable to reach the board service. Please try again.";

const hasCards = (board: BoardData): boolean =>
  Object.keys(board.cards).length > 0;

const pointerFirstCollision: CollisionDetection = (args) => {
  const pointerCollisions = pointerWithin(args);
  return pointerCollisions.length > 0 ? pointerCollisions : closestCorners(args);
};

export const KanbanBoard = ({ onLogout }: { onLogout: () => void }) => {
  const [board, setBoard] = useState<BoardData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [pendingCount, setPendingCount] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const boardRef = useRef<BoardData | null>(null);
  const mutationQueueRef = useRef<Promise<unknown>>(Promise.resolve());
  const mutationVersionRef = useRef(0);

  const loadBoard = useCallback(async () => {
    if (!boardRef.current) setIsLoading(true);
    setError(null);
    try {
      while (true) {
        const queuedMutations = mutationQueueRef.current;
        await queuedMutations;
        const version = mutationVersionRef.current;
        let nextBoard = await getBoard();

        let legacyBoard = null;
        try {
          legacyBoard = loadLegacyBoard(window.localStorage);
        } catch {
          setError("Could not read the previous browser-saved board.");
        }

        if (legacyBoard && !hasCards(nextBoard)) {
          try {
            await importLegacyBoard(toLegacyBoardImport(legacyBoard));
            nextBoard = await getBoard();
            try {
              clearLegacyBoard(window.localStorage);
            } catch {
              setError("Board loaded, but the old browser copy could not be cleared.");
            }
          } catch (migrationError) {
            if (
              migrationError instanceof BoardApiError &&
              migrationError.status === 409
            ) {
              const currentBoard = await getBoard();
              if (hasCards(currentBoard)) {
                nextBoard = currentBoard;
              } else {
                setError(`Could not import the saved browser board: ${requestError(migrationError)}`);
              }
            } else {
              setError(
                `Could not import the saved browser board: ${requestError(migrationError)}`
              );
            }
          }
        }

        if (
          version !== mutationVersionRef.current ||
          queuedMutations !== mutationQueueRef.current
        ) {
          continue;
        }
        boardRef.current = nextBoard;
        setBoard(nextBoard);
        break;
      }
    } catch (loadError) {
      setError(requestError(loadError));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBoard();
  }, [loadBoard]);

  const enqueueMutation = (operation: BoardMutation): Promise<boolean> => {
    mutationVersionRef.current += 1;
    setPendingCount((count) => count + 1);
    const mutation = mutationQueueRef.current.then(async () => {
      setError(null);
      const currentBoard = boardRef.current;
      if (!currentBoard) {
        setError("The board is not loaded. Retry before making changes.");
        setPendingCount((count) => count - 1);
        return false;
      }

      let mutationCompleted = false;
      try {
        await operation(currentBoard);
        mutationCompleted = true;
        const updatedBoard = await getBoard();
        boardRef.current = updatedBoard;
        setBoard(updatedBoard);
        return true;
      } catch (mutationError) {
        const message = requestError(mutationError);
        if (mutationCompleted) {
          setError(`Change saved, but the board could not be refreshed. ${message}`);
          return true;
        }
        setError(message);
        try {
          const current = await getBoard();
          boardRef.current = current;
          setBoard(current);
        } catch {
          setError(`${message} The board could not be refreshed; use Retry.`);
        }
        return false;
      } finally {
        setPendingCount((count) => count - 1);
      }
    });
    mutationQueueRef.current = mutation.then(() => undefined);
    return mutation;
  };

  const handleAIChat = (message: string): Promise<AIChatResult> => {
    mutationVersionRef.current += 1;
    setPendingCount((count) => count + 1);
    const mutation = mutationQueueRef.current.then(async () => {
      setError(null);
      try {
        const result = await sendChatMessage(message);
        boardRef.current = result.board;
        setBoard(result.board);
        return result;
      } catch (chatError) {
        const messageText = requestError(chatError);
        setError(messageText);
        try {
          const current = await getBoard();
          boardRef.current = current;
          setBoard(current);
        } catch {
          setError(`${messageText} The board could not be refreshed; use Retry.`);
        }
        throw chatError;
      } finally {
        setPendingCount((count) => count - 1);
      }
    });
    mutationQueueRef.current = mutation.then(
      () => undefined,
      () => undefined
    );
    return mutation;
  };

  const [activeCardId, setActiveCardId] = useState<string | null>(null);

  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: { distance: 6 },
    }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );

  const cardsById = useMemo(() => board?.cards ?? {}, [board]);

  const handleDragStart = (event: DragStartEvent) => {
    setActiveCardId(event.active.id as string);
  };

  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    setActiveCardId(null);

    if (!over || active.id === over.id) {
      return;
    }

    void enqueueMutation(async (currentBoard) => {
      const movedColumns = moveCardInColumns(
        currentBoard.columns,
        String(active.id),
        String(over.id)
      );
      if (movedColumns === currentBoard.columns) return;
      const destination = movedColumns.find((column) =>
        column.cardIds.includes(String(active.id))
      );
      if (!destination) return;
      await moveCard(
        String(active.id),
        destination.id,
        destination.cardIds.indexOf(String(active.id))
      );
    });
  };

  const handleRenameColumn = (columnId: string, title: string) =>
    enqueueMutation(() => renameColumn(columnId, title));

  const handleAddCard = (columnId: string, title: string, details: string) =>
    enqueueMutation(() => createCard(columnId, title, details));

  const handleEditCard = (cardId: string, title: string, details: string) =>
    enqueueMutation(() => editCard(cardId, title, details));

  const handleDeleteCard = (cardId: string) =>
    enqueueMutation(() => deleteCard(cardId));

  const activeCard = activeCardId ? cardsById[activeCardId] : null;

  if (!board) {
    return (
      <main className="grid min-h-screen place-items-center px-6 text-sm text-[var(--gray-text)]">
        {error ? (
          <div className="space-y-3 text-center">
            <p role="alert">{error}</p>
            <button
              type="button"
              onClick={() => void loadBoard()}
              className="font-semibold text-[var(--primary-blue)] underline"
            >
              Retry
            </button>
          </div>
        ) : (
          <p role="status">{isLoading ? "Loading board..." : "Waiting for board..."}</p>
        )}
      </main>
    );
  }

  return (
    <div className="relative overflow-hidden">
      <div className="pointer-events-none absolute left-0 top-0 h-[420px] w-[420px] -translate-x-1/3 -translate-y-1/3 rounded-full bg-[radial-gradient(circle,_rgba(32,157,215,0.25)_0%,_rgba(32,157,215,0.05)_55%,_transparent_70%)]" />
      <div className="pointer-events-none absolute bottom-0 right-0 h-[520px] w-[520px] translate-x-1/4 translate-y-1/4 rounded-full bg-[radial-gradient(circle,_rgba(117,57,145,0.18)_0%,_rgba(117,57,145,0.05)_55%,_transparent_75%)]" />

      <main className="relative mx-auto flex min-h-screen max-w-[1700px] flex-col gap-6 px-6 pb-10 pt-8 xl:h-screen xl:overflow-hidden">
        {error && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-white px-4 py-3 text-sm text-[var(--secondary-purple)] shadow">
            <p role="alert">{error}</p>
            <button
              type="button"
              onClick={() => void loadBoard()}
              className="font-semibold underline"
            >
              Retry
            </button>
          </div>
        )}
        {pendingCount > 0 && (
          <p role="status" className="text-sm text-[var(--gray-text)]">
            Saving changes...
          </p>
        )}
        <header className="flex flex-col gap-6 rounded-[32px] border border-[var(--stroke)] bg-white/80 p-8 shadow-[var(--shadow)] backdrop-blur">
          <div className="flex flex-wrap items-start justify-between gap-6">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.35em] text-[var(--gray-text)]">
                Single Board Kanban
              </p>
              <h1 className="mt-3 font-display text-4xl font-semibold text-[var(--navy-dark)]">
                Kanban Studio
              </h1>
              <p className="mt-3 max-w-xl text-sm leading-6 text-[var(--gray-text)]">
                Keep momentum visible. Rename columns, drag cards between stages,
                and capture quick notes without getting buried in settings.
              </p>
            </div>
            <div className="rounded-2xl border border-[var(--stroke)] bg-[var(--surface)] px-5 py-4">
              <p className="text-xs font-semibold uppercase tracking-[0.25em] text-[var(--gray-text)]">
                Focus
              </p>
              <p className="mt-2 text-lg font-semibold text-[var(--primary-blue)]">
                One board. Five columns. Zero clutter.
              </p>
            </div>
            <button
              type="button"
              onClick={onLogout}
              className="rounded-full border border-[var(--stroke)] px-4 py-2 text-sm font-semibold text-[var(--primary-blue)] transition hover:border-[var(--primary-blue)]"
            >
              Log out
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            {board.columns.map((column) => (
              <div
                key={column.id}
                className="flex items-center gap-2 rounded-full border border-[var(--stroke)] px-4 py-2 text-xs font-semibold uppercase tracking-[0.2em] text-[var(--navy-dark)]"
              >
                <span className="h-2 w-2 rounded-full bg-[var(--accent-yellow)]" />
                {column.title}
              </div>
            ))}
          </div>
        </header>

        <div className="grid gap-6 xl:h-[calc(100vh-330px)] xl:min-h-[420px] xl:grid-cols-[minmax(0,1fr)_280px] xl:overflow-hidden">
          <div className="min-h-0 xl:h-full xl:overflow-x-auto xl:overflow-y-hidden">
            <DndContext
              sensors={sensors}
              collisionDetection={pointerFirstCollision}
              onDragStart={handleDragStart}
              onDragEnd={handleDragEnd}
            >
              <section className="grid h-full min-w-0 gap-6 md:grid-cols-2 lg:grid-cols-5 xl:min-w-[1050px]">
                {board.columns.map((column) => (
                  <KanbanColumn
                    key={column.id}
                    column={column}
                    cards={column.cardIds.map((cardId) => board.cards[cardId])}
                    onRename={handleRenameColumn}
                    onAddCard={handleAddCard}
                    onEditCard={handleEditCard}
                    onDeleteCard={handleDeleteCard}
                  />
                ))}
              </section>
              <DragOverlay>
                {activeCard ? (
                  <div className="w-[260px]">
                    <KanbanCardPreview card={activeCard} />
                  </div>
                ) : null}
              </DragOverlay>
            </DndContext>
          </div>
          <div className="min-h-0 xl:h-full">
            <AIChatSidebar onSend={handleAIChat} />
          </div>
        </div>
      </main>
    </div>
  );
};
