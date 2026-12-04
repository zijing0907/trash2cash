/** Phase 9b: a resident's own impact and milestones on the account page. */
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Impact, Milestone } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { YourImpact } from "./YourImpact";

const plain = (s: string | null | undefined) =>
  s
    ?.replace(/\u00a0/g, " ")
    .replace(/\s+/g, " ")
    .trim();

const m = (key: string, title: string, kind: Milestone["kind"], goal: number, current: number, reached_at: string | null = null): Milestone => ({
  key, title, detail: `${title} detail.`, kind, goal, current, reached_at,
}); // prettier-ignore

function show(impact: Impact) {
  fakeApi({ "GET /api/me/impact": () => impact });
  renderWithProviders(<YourImpact />);
}

it("shows the weighed total, each bin and the next milestone", async () => {
  show({
    weight_g: 7500,
    deposits: 2,
    first_at: "2026-11-03T09:00:00Z",
    streams: [
      { stream_key: "blue bin", stream_name: "Paper and cardboard", weight_g: 6000 },
      { stream_key: "orange bin", stream_name: "Plastic and metal cans", weight_g: 1500 },
    ],
    milestones: [
      m("first_drop", "First drop-off", "deposits", 1, 1, "2026-11-03T09:00:00Z"),
      m("kg_10", "10 kg", "grams", 10000, 7500),
      m("three_bins", "Three bins", "bins", 3, 2),
    ],
  });
  expect(plain((await screen.findByText(/^7.5\s*kg$/)).textContent)).toBe("7.5 kg");
  expect(plain(screen.getByText(/weighed by staff over 2 drop-offs/).textContent)).toMatch(/since 3 Nov 2026\.$/);
  const bins = within(screen.getByRole("list", { name: "By bin" })).getAllByRole("listitem");
  expect(bins.map((li) => plain(li.textContent))).toEqual(["Blue bin6 kg", "Orange bin1.5 kg"]);
  expect(screen.getByText("1 of 3")).toBeInTheDocument();
  expect(plain(screen.getByText(/to go$/).textContent)).toBe("2.5 kg to go");
  expect(plain(screen.getByText(/^7.5 kg of/).textContent)).toBe("7.5 kg of 10 kg");
  expect(screen.getByText("2 of 3 bins")).toBeInTheDocument();
});

it("invites a resident with nothing weighed to their first drop-off", async () => {
  show({
    weight_g: 0, deposits: 0, first_at: null, streams: [],
    milestones: [m("first_drop", "First drop-off", "deposits", 1, 0)],
  }); // prettier-ignore
  expect(await screen.findByText(/Nothing weighed yet/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Find a drop-off point" })).toHaveAttribute("href", "/map");
  expect(plain(screen.getByText(/to go$/).textContent)).toBe("1 more drop-off to go");
});

it("says so when every milestone is reached", async () => {
  show({
    weight_g: 120000, deposits: 30, first_at: "2026-01-01T00:00:00Z",
    streams: [{ stream_key: "blue bin", stream_name: "Paper", weight_g: 120000 }],
    milestones: [m("kg_100", "100 kg", "grams", 100000, 100000, "2026-10-01T00:00:00Z")],
  }); // prettier-ignore
  expect(await screen.findByText("1 of 1")).toBeInTheDocument();
  expect(screen.queryByText(/to go$/)).not.toBeInTheDocument();
});
