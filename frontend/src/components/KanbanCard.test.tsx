import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DndContext } from "@dnd-kit/core";
import { KanbanCard } from "@/components/KanbanCard";
import type { Card } from "@/lib/kanban";

const renderCard = (card: Card) => (
  <DndContext>
    <KanbanCard card={card} onEdit={async () => true} onDelete={async () => true} />
  </DndContext>
);

describe("KanbanCard", () => {
  it("opens the editor with the latest card values", async () => {
    const { rerender } = render(
      renderCard({ id: "card-1", title: "Old title", details: "Old details" })
    );
    rerender(
      renderCard({ id: "card-1", title: "AI title", details: "AI details" })
    );

    await userEvent.click(screen.getByRole("button", { name: "Edit AI title" }));

    expect(screen.getByLabelText("Card title")).toHaveValue("AI title");
    expect(screen.getByLabelText("Card details")).toHaveValue("AI details");
  });
});
