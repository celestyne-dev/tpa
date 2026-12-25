import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { CourseCard } from "./CourseCard";

const course = (extra = {}) => ({
  id: 1,
  slug: "calm",
  title: "Calm",
  summary: "Breathe.",
  is_free: true,
  availability: "available",
  level: "beginner",
  lesson_count: 3,
  total_minutes: 30,
  ...extra,
});

describe("public programme format labels", () => {
  it.each([
    ["masterclass", "Masterclass"],
    ["challenge", "Challenge"],
    ["workshop", "Workshop"],
    ["series", "Learning series"],
  ])("shows %s as %s on course cards", (format, label) => {
    render(
      <MemoryRouter>
        <CourseCard course={course({ format })} currency="USD" />
      </MemoryRouter>,
    );
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("adds no label to ordinary courses", () => {
    render(
      <MemoryRouter>
        <CourseCard course={course({ format: "course" })} currency="USD" />
      </MemoryRouter>,
    );
    expect(screen.queryByText("Masterclass")).not.toBeInTheDocument();
    expect(screen.getByText("Beginner")).toBeInTheDocument();
  });
});
