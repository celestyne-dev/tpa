import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { LessonBody } from "./LessonBody";

const block = {
  type: "audio",
  file_id: "f1",
  title: "Guided breathing",
  transcript: "Breathe in slowly.",
  file: {
    entitlement_id: 3,
    version_id: 9,
    title: "Breathing",
    format: "MP3",
    mime_type: "audio/mpeg",
  },
};

describe("audio lesson block", () => {
  it("loads a short-lived link on demand and shows the transcript", async () => {
    const onAudio = vi.fn(() => Promise.resolve("/api/v1/downloads/token"));
    const { container } = render(
      <MemoryRouter>
        <LessonBody blocks={[block]} onAudio={onAudio} />
      </MemoryRouter>,
    );
    expect(container.querySelector("audio")).toBeNull();
    expect(screen.getByText("Breathe in slowly.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Play audio" }));
    expect(onAudio).toHaveBeenCalledWith(block.file);
    expect(container.querySelector("audio")).toHaveAttribute("src", "/api/v1/downloads/token");
  });

  it("is hidden when the learner has no access or in previews", () => {
    render(
      <MemoryRouter>
        <LessonBody blocks={[{ ...block, file: undefined }]} onAudio={vi.fn()} />
        <LessonBody blocks={[block]} />
      </MemoryRouter>,
    );
    expect(screen.queryByText("Guided breathing")).toBeNull();
  });
});
