import { expect, test, type Page } from "@playwright/test";

const signIn = async (page: Page) => {
  await page.goto("/");
  await page.getByLabel("Username").fill("user");
  await page.getByLabel("Password").fill("password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Kanban Studio" })).toBeVisible();
};

test("loads the kanban board", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Kanban Studio" })).toBeVisible();
  await expect(page.locator('[data-testid^="column-"]')).toHaveCount(5);
});

test("adds a card to a column", async ({ page }) => {
  await signIn(page);
  const firstColumn = page.locator('[data-testid^="column-"]').first();
  await firstColumn.getByRole("button", { name: /add a card/i }).click();
  await firstColumn.getByPlaceholder("Card title").fill("Playwright card");
  await firstColumn.getByPlaceholder("Details").fill("Added via e2e.");
  await firstColumn.getByRole("button", { name: /add card/i }).click();
  await expect(firstColumn.getByText("Playwright card")).toBeVisible();
});

test("moves a card between columns", async ({ page }) => {
  await signIn(page);
  const card = page.getByTestId("card-card-1");
  const dragHandle = card.getByRole("button", { name: "Move Align roadmap themes" });
  const targetColumn = page.getByTestId("column-col-review");
  const cardBox = await dragHandle.boundingBox();
  const columnBox = await targetColumn.boundingBox();
  if (!cardBox || !columnBox) {
    throw new Error("Unable to resolve drag coordinates.");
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
  await expect(targetColumn.getByTestId("card-card-1")).toBeVisible();
});

test("moves a card into Discovery and Review", async ({ page }) => {
  await signIn(page);
  const card = page.getByTestId("card-card-1");

  for (const columnId of ["col-discovery", "col-review"]) {
    const targetColumn = page.getByTestId(`column-${columnId}`);
    const dragHandle = card.getByRole("button", {
      name: "Move Align roadmap themes",
    });
    const handleBox = await dragHandle.boundingBox();
    const targetBox = await targetColumn.boundingBox();
    if (!handleBox || !targetBox) {
      throw new Error(`Unable to resolve drag coordinates for ${columnId}.`);
    }

    await page.mouse.move(
      handleBox.x + handleBox.width / 2,
      handleBox.y + handleBox.height / 2
    );
    await page.mouse.down();
    await page.mouse.move(
      targetBox.x + targetBox.width / 2,
      targetBox.y + 120,
      { steps: 12 }
    );
    await page.mouse.up();

    await expect(targetColumn.getByTestId("card-card-1")).toBeVisible();
    await page.waitForTimeout(400);
  }
});

test("edits a card", async ({ page }) => {
  await signIn(page);
  const card = page.getByTestId("card-card-1");
  await card.getByRole("button", { name: /edit align roadmap themes/i }).click();
  await card.getByLabel("Card title").fill("Updated roadmap");
  await card.getByRole("button", { name: "Save" }).click();
  await expect(card.getByText("Updated roadmap")).toBeVisible();
});

test("renders on a mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Kanban Studio" })).toBeVisible();
  await expect(page.locator('[data-testid^="column-"]')).toHaveCount(5);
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

test("keeps the session through reload and logs out", async ({ page }) => {
  await signIn(page);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Kanban Studio" })).toBeVisible();

  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to your board" })).toBeVisible();
  await expect(page.locator('[data-testid^="column-"]')).toHaveCount(0);
});


test("preserves board changes across logout, sign-in, and reload", async ({ page }) => {
  await signIn(page);
  const backlog = page.getByTestId("column-col-backlog");
  await backlog.getByLabel("Column title").fill("Saved Backlog");
  await backlog.getByRole("button", { name: /add a card/i }).click();
  await backlog.getByPlaceholder("Card title").fill("Persistent card");
  await backlog.getByRole("button", { name: /add card/i }).click();
  await expect(backlog.getByText("Persistent card")).toBeVisible();

  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to your board" })).toBeVisible();
  await signIn(page);
  await expect(page.getByTestId("column-col-backlog").getByLabel("Column title")).toHaveValue(
    "Saved Backlog"
  );
  await expect(page.getByTestId("column-col-backlog").getByText("Persistent card")).toBeVisible();

  await page.reload();
  await expect(page.getByTestId("column-col-backlog").getByText("Persistent card")).toBeVisible();
  await expect(page.getByTestId("column-col-backlog").getByLabel("Column title")).toHaveValue(
    "Saved Backlog"
  );
});
