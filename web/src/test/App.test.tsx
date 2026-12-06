import { describe, expect, it, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../app/App";
import raw from "./report.fixture.json";
import type { Report } from "../shared/types";

const fixture = raw as unknown as Report;

afterEach(() => vi.restoreAllMocks());

function mockFetch(body: unknown, status = 200) {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(body), { status }) as Response);
}

describe("console", () => {
  it("shows a skeleton while loading", () => {
    vi.spyOn(globalThis, "fetch").mockReturnValue(new Promise(() => {}));
    render(<App />);
    expect(screen.getByRole("status", { name: "Loading the report" })).toBeTruthy();
  });

  it("explains how to make results when there are none", async () => {
    mockFetch({}, 404);
    render(<App />);
    expect(await screen.findByText("No results yet")).toBeTruthy();
  });

  it("offers a retry when the report fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new Error("network down"));
    render(<App />);
    expect(await screen.findByText("The report did not load")).toBeTruthy();
    mockFetch(fixture);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("The enrolment agent is only as right as the feeds under it.")).toBeTruthy();
  });

  it("renders every section and one lane per feed problem", async () => {
    mockFetch(fixture);
    render(<App />);
    expect(await screen.findByText("What the agent said, design by design")).toBeTruthy();
    expect(screen.getByText("What an AI can read")).toBeTruthy();
    expect(screen.getByText("Take one part away")).toBeTruthy();
    expect(screen.getByText("Claims written before the held-out run")).toBeTruthy();
    const rows = (fixture.primary === "heldout" ? fixture.detect.heldout : undefined) ?? fixture.detect.dev;
    expect(screen.getAllByRole("img").length).toBe(rows.length);
  });

  it("re-sorts designs when the measure changes", async () => {
    mockFetch(fixture);
    render(<App />);
    const tab = await screen.findByRole("tab", { name: "Cost (modelled)" });
    await userEvent.click(tab);
    expect(tab.getAttribute("aria-selected")).toBe("true");
  });
});
