import { render, screen } from "@testing-library/react";
import { KanbanCardPreview } from "@/components/KanbanCardPreview";

describe("KanbanCardPreview", () => {
  it("renders the dragged card preview", () => {
    render(
      <KanbanCardPreview
        card={{ id: "card-1", title: "Preview card", details: "Preview details" }}
      />
    );

    expect(screen.getByText("Preview card")).toBeInTheDocument();
    expect(screen.getByText("Preview details")).toBeInTheDocument();
  });
});
