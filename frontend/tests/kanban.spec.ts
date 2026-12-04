import { expect, test, type Page } from "@playwright/test";

const signIn = async (page: Page) => {
  await page.goto("/");
  await page.getByLabel("Username").fill("user");
  await page.getByLabel("Password").fill("password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Kanban Studio" })).toBeVisible();
};

const resetBoard = async (page: Page) => {
  await page.evaluate(async () => {
    const response = await fetch("/api/board");
    if (!response.ok) throw new Error("Unable to load board test data.");
    const board = await response.json();
    for (const column of board.columns) {
      for (const card of column.cards) {
        const deleted = await fetch(`/api/board/cards/${card.id}`, {
          method: "DELETE",
        });
        if (!deleted.ok) throw new Error("Unable to reset board cards.");
      }
    }

    const defaultTitles: Record<string, string> = {
      backlog: "Backlog",
      discovery: "Discovery",
      progress: "In Progress",
      review: "Review",
      done: "Done",
    };
    for (const column of board.columns) {
      const renamed = await fetch(`/api/board/columns/${column.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: defaultTitles[column.column_key] }),
      });
      if (!renamed.ok) throw new Error("Unable to reset board columns.");
    }
  });
  await page.reload();
  await expect(page.getByTestId("column-backlog")).toBeVisible();
};

const addCard = async (
  page: Page,
  columnKey: string,
  title: string,
  details = ""
) => {
  const column = page.getByTestId(`column-${columnKey}`);
  await column.getByRole("button", { name: /add a card/i }).click();
  await column.getByPlaceholder("Card title").fill(title);
  if (details) await column.getByPlaceholder("Details").fill(details);
  await column.getByRole("button", { name: /add card/i }).click();
  await expect(column.getByText(title, { exact: true })).toBeVisible();
};

const dragCardTo = async (page: Page, title: string, columnKey: string) => {
  const card = page.locator('[data-testid^="card-"]').filter({ hasText: title });
  const dragHandle = card.getByRole("button", { name: `Move ${title}` });
  const targetColumn = page.getByTestId(`column-${columnKey}`);
  const cardBox = await dragHandle.boundingBox();
  const columnBox = await targetColumn.boundingBox();
  if (!cardBox || !columnBox) {
    throw new Error(`Unable to resolve drag coordinates for ${columnKey}.`);
  }

  await page.mouse.move(
    cardBox.x + cardBox.width / 2,
    cardBox.y + cardBox.height / 2
  );
  await page.mouse.down();
  await page.mouse.move(
    columnBox.x + columnBox.width / 2,
    columnBox.y + 120,
    { steps: 12 }
  );
  await page.mouse.up();
  await expect(targetColumn.getByText(title, { exact: true })).toBeVisible();
};

type SnapshotBoard = {
  columns: Array<{
    id: string;
    column_key: string;
    title: string;
    cards: Array<{
      id: string;
      column_id: string;
      title: string;
      details: string;
      position: number;
    }>;
  }>;
};

let snapshotBoard: SnapshotBoard | null = null;

const restoreBoard = async (page: Page) => {
  if (!snapshotBoard) return;

  await page.evaluate(async (savedBoard) => {
    const session = await fetch("/api/auth/me");
    if (!session.ok) {
      await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: "user", password: "password" }),
      });
    }

    const currentResponse = await fetch("/api/board");
    if (!currentResponse.ok) throw new Error("Unable to restore board.");
    const current = await currentResponse.json();

    for (const column of current.columns) {
      for (const card of column.cards) {
        await fetch(`/api/board/cards/${card.id}`, { method: "DELETE" });
      }
    }

    for (const savedColumn of savedBoard.columns) {
      const currentColumn = current.columns.find(
        (column: { column_key: string }) =>
          column.column_key === savedColumn.column_key
      );
      if (!currentColumn) throw new Error("Unable to restore fixed column.");

      await fetch(`/api/board/columns/${currentColumn.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: savedColumn.title }),
      });

      for (const card of savedColumn.cards) {
        await fetch(
          `/api/board/columns/${currentColumn.id}/cards`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              title: card.title,
              details: card.details,
            }),
          }
        );
      }
    }
  }, snapshotBoard);
};

test.describe("signed-in board", () => {
  test.beforeEach(async ({ page }) => {
    await signIn(page);
    snapshotBoard = await page.evaluate(async () => {
      const response = await fetch("/api/board");
      return response.json();
    });
    await resetBoard(page);
  });

  test.afterEach(async ({ page }) => {
    await restoreBoard(page);
  });

  test("loads an empty board from the backend", async ({ page }) => {
    await expect(page.locator('[data-testid^="column-"]')).toHaveCount(5);
    await expect(page.locator('[data-testid^="card-"]')).toHaveCount(0);
  });

  test("creates a card through the board API", async ({ page }) => {
    await addCard(page, "backlog", "API card", "Created in the browser.");
    await expect(
      page.getByTestId("column-backlog").getByText("Created in the browser.")
    ).toBeVisible();
  });

  test("renames a column and edits and deletes a card", async ({ page }) => {
    const backlog = page.getByTestId("column-backlog");
    const titleInput = backlog.getByLabel("Column title");
    await titleInput.fill("Planning");
    await titleInput.press("Enter");
    await expect(titleInput).toHaveValue("Planning");

    await addCard(page, "backlog", "Editable card", "Initial details.");
    const card = page.locator('[data-testid^="card-"]').filter({
      hasText: "Editable card",
    });
    const cardId = await card.getAttribute("data-testid");
    if (!cardId) throw new Error("Unable to identify the card.");
    await card.getByRole("button", { name: "Edit Editable card" }).click();
    const editingCard = page.getByTestId(cardId);
    await editingCard.getByLabel("Card title").fill("Updated card");
    await editingCard.getByLabel("Card details").fill("Updated details.");
    await editingCard.getByRole("button", { name: "Save" }).click();
    await expect(editingCard.getByText("Updated card")).toBeVisible();
    await expect(editingCard.getByText("Updated details.")).toBeVisible();

    await editingCard.getByRole("button", { name: "Delete Updated card" }).click();
    await expect(editingCard).toHaveCount(0);
  });

  test("moves cards between fixed columns", async ({ page }) => {
    await addCard(page, "backlog", "Move me");
    await dragCardTo(page, "Move me", "discovery");
    await dragCardTo(page, "Move me", "review");
  });

  test("moves a card with the keyboard", async ({ page }) => {
    await addCard(page, "backlog", "Keyboard card");
    const card = page.locator('[data-testid^="card-"]').filter({
      hasText: "Keyboard card",
    });
    const cardId = (await card.getAttribute("data-testid"))?.slice("card-".length);
    const announcement = page.locator('[id^="DndLiveRegion"]');
    await card.getByRole("button", { name: "Move Keyboard card" }).focus();
    await page.keyboard.press("Space");
    await expect(announcement).toContainText(`Draggable item ${cardId}`);
    await page.keyboard.press("ArrowRight");
    await expect(announcement).not.toContainText(`droppable area ${cardId}`);
    await page.keyboard.press("Space");
    await expect(announcement).toContainText("was dropped");
    await expect(
      page.getByTestId("column-discovery").getByText("Keyboard card", { exact: true })
    ).toBeVisible();
  });

  test("keeps changes after reload and sign-out", async ({ page }) => {
    await addCard(page, "backlog", "Persistent API card");
    const titleInput = page.getByTestId("column-backlog").getByLabel("Column title");
    await titleInput.fill("Saved Backlog");
    const renamed = page.waitForResponse(
      (response) =>
        response.request().method() === "PATCH" &&
        response.url().includes("/api/board/columns/")
    );
    await titleInput.press("Enter");
    await renamed;

    await page.reload();
    await expect(page.getByTestId("column-backlog").getByText("Persistent API card")).toBeVisible();
    await expect(
      page.getByTestId("column-backlog").getByLabel("Column title")
    ).toHaveValue("Saved Backlog");

    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page.getByRole("heading", { name: "Sign in to your board" })).toBeVisible();
    await signIn(page);
    await expect(page.getByTestId("column-backlog").getByText("Persistent API card")).toBeVisible();
  });

  test("shows a failed write and allows retry", async ({ page }) => {
    await page.route("**/api/board/columns/**/cards", (route) => route.abort());
    const backlog = page.getByTestId("column-backlog");
    await backlog.getByRole("button", { name: /add a card/i }).click();
    await backlog.getByPlaceholder("Card title").fill("Retry card");
    await backlog.getByRole("button", { name: /add card/i }).click();

    await expect(page.locator("main p[role='alert']")).toContainText(
      "Unable to reach the board service"
    );
    await expect(backlog.getByPlaceholder("Card title")).toHaveValue("Retry card");
    await expect(backlog.getByText("Retry card", { exact: true })).toHaveCount(0);

    await page.unroute("**/api/board/columns/**/cards");
    await page.getByRole("button", { name: "Retry" }).click();
    await expect(page.locator("main p[role='alert']")).toHaveCount(0);
    await backlog.getByRole("button", { name: /add card/i }).click();
    await expect(backlog.getByText("Retry card", { exact: true })).toBeVisible();
  });

  test("imports the previous browser-saved board once", async ({ page }) => {
    await page.evaluate(() => {
      localStorage.setItem(
        "pm-kanban-board",
        JSON.stringify({
          columns: [
            { id: "col-backlog", title: "Migrated backlog", cardIds: ["old-card"] },
            { id: "col-discovery", title: "Discovery", cardIds: [] },
            { id: "col-progress", title: "In Progress", cardIds: [] },
            { id: "col-review", title: "Review", cardIds: [] },
            { id: "col-done", title: "Done", cardIds: [] },
          ],
          cards: {
            "old-card": {
              id: "old-card",
              title: "Browser-saved card",
              details: "Imported once.",
            },
          },
        })
      );
    });
    await page.reload();

    const backlog = page.getByTestId("column-backlog");
    await expect(backlog.getByLabel("Column title")).toHaveValue("Migrated backlog");
    await expect(backlog.getByText("Browser-saved card")).toBeVisible();
    expect(
      await page.evaluate(() => localStorage.getItem("pm-kanban-board"))
    ).toBeNull();
  });

  test("sends chat messages and applies AI board responses", async ({ page }) => {
    const board = await page.evaluate(async () => {
      const response = await fetch("/api/board");
      return response.json();
    });
    let history: Array<{ role: "user" | "assistant"; content: string }> = [];

    await page.route("**/api/ai/chat/history", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ history }),
      })
    );
    await page.route("**/api/ai/chat", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          message: "Added the card.",
          updates_applied: 1,
          board: {
            ...board,
            columns: board.columns.map((column: { column_key: string; cards: unknown[] }) =>
              column.column_key === "backlog"
                ? {
                    ...column,
                    cards: [
                      ...column.cards,
                      {
                        id: "ai-card",
                        column_id: board.columns[0].id,
                        title: "AI card",
                        details: "Created by chat.",
                        position: 0,
                      },
                    ],
                  }
                : column
            ),
          },
          history: [
            { role: "user", content: "Create an AI card" },
            { role: "assistant", content: "Added the card." },
          ],
        }),
      })
    );

    await page.getByLabel("Message").fill("Create an AI card");
    await page.getByRole("button", { name: "Send" }).click();

    await expect(page.getByText("Create an AI card", { exact: true })).toBeVisible();
    await expect(page.getByText("Added the card.", { exact: true })).toBeVisible();
    await expect(
      page.getByTestId("column-backlog").getByText("AI card", { exact: true })
    ).toBeVisible();

    history = [
      { role: "user", content: "Create an AI card" },
      { role: "assistant", content: "Added the card." },
    ];
    await page.reload();
    await expect(page.getByText("Added the card.", { exact: true })).toBeVisible();
  });

  test("shows AI service failure without changing the board", async ({ page }) => {
    await page.route("**/api/ai/chat", (route) =>
      route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "OpenRouter is not configured" }),
      })
    );

    await page.getByLabel("Message").fill("Create a card");
    await page.getByRole("button", { name: "Send" }).click();

    await expect(
      page
        .getByLabel("AI assistant")
        .getByText("OpenRouter is not configured", { exact: true })
    ).toBeVisible();
    await expect(page.locator('[data-testid^="card-"]')).toHaveCount(0);
    await expect(page.getByText("Thinking...")).toHaveCount(0);
  });

  test("does not lose concurrent writes from two browser tabs", async ({ page }) => {
    const secondTab = await page.context().newPage();
    await secondTab.goto("/");
    await expect(
      secondTab.getByRole("heading", { name: "Kanban Studio" })
    ).toBeVisible();

    await Promise.all([
      addCard(page, "backlog", "Concurrent card one"),
      addCard(secondTab, "backlog", "Concurrent card two"),
    ]);

    await page.reload();
    const backlog = page.getByTestId("column-backlog");
    await expect(backlog.getByText("Concurrent card one")).toBeVisible();
    await expect(backlog.getByText("Concurrent card two")).toBeVisible();
    await expect(backlog.locator('[data-testid^="card-"]')).toHaveCount(2);
    await secondTab.close();
  });

  test("renders on a mobile viewport", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByRole("heading", { name: "Kanban Studio" })).toBeVisible();
    await expect(page.locator('[data-testid^="column-"]')).toHaveCount(5);
  });
});

test("requires sign-in and rejects invalid credentials", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in to your board" })).toBeVisible();
  await expect(page.locator('[data-testid^="column-"]')).toHaveCount(0);

  await page.getByLabel("Username").fill("user");
  await page.getByLabel("Password").fill("incorrect");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Invalid username or password.", { exact: true })).toBeVisible();
  await expect(page.locator('[data-testid^="column-"]')).toHaveCount(0);
});
