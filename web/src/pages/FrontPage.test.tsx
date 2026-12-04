/** Phase 10: the home page as a newspaper front page. */
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Community, Confusion, Reward, User } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { HomePage } from "./HomePage";

const plain = (s: string | null | undefined) =>
  s
    ?.replace(/\u00a0/g, " ")
    .replace(/\s+/g, " ")
    .trim();

const AMY: User = {
  id: 3, email: "amy@example.com", display_name: "Amy", role: "resident", created_at: "2026-11-01T00:00:00Z",
  member_code: "AMYC-0001", drop_point_id: null,
}; // prettier-ignore
const reward = (id: number, name: string, cost: number): Reward => ({
  id, name, description: "", cost_points: cost, stock: null, active: true, is_demo: true,
}); // prettier-ignore
const COMMUNITY: Community = {
  today: "2026-12-04", is_demo: true,
  month: { from: "2026-12-01", kg_total: 312.4, deposits: 40, residents: 18, home_kg: 0, home_kg_last_month: 0 },
  weeks: [], places: [], streams: [],
}; // prettier-ignore
const CONFUSION: Confusion = {
  point_id: null, days: 90, min_people: 3, people: 20, scans: 60, is_demo: true,
  asked: [{ item: "cardboard", people: 9, scans: 14 }], disagreements: [], hidden: 0, unknown: null,
}; // prettier-ignore

function show(me: User | null, routes: Parameters<typeof fakeApi>[0] = {}) {
  fakeApi({
    "GET /api/auth/me": () => me,
    "GET /api/community": () => COMMUNITY,
    "GET /api/community/confusion": () => CONFUSION,
    ...routes,
  });
  renderWithProviders(<HomePage />);
}

it("asks one question and offers one action", async () => {
  show(null);
  expect(screen.getByRole("heading", { level: 1, name: "Which bin does it go in?" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Scan an item/ })).toHaveAttribute("href", "/scan");
  expect(screen.getByText("Trash2Cash")).toBeInTheDocument();
  expect(screen.getByText(/· Malaysia$/)).toBeInTheDocument();
});

it("offers guests points for signing up", async () => {
  show(null);
  expect(await screen.findByRole("link", { name: /Sign up and earn points for every kilogram/ })).toHaveAttribute(
    "href",
    "/signup",
  );
});

it("shows a resident's points, what they earned this week and how far the next reward is", async () => {
  show(AMY, {
    "GET /api/me/card": () => ({ display_name: "Amy", member_code: "AMYC-0001", balance: 240, week_points: 60 }),
    "GET /api/rewards": () => [reward(1, "RM5 campus café voucher", 500), reward(2, "Tote bag", 200)],
  });
  const ticker = await screen.findByRole("link", { name: /Your points/ });
  expect(ticker).toHaveAttribute("href", "/rewards");
  expect(await within(ticker).findByText(/\+60 this week/)).toBeInTheDocument();
  expect(plain(ticker.textContent)).toMatch(/260 to RM5 campus café voucher/); // the tote bag is already affordable
});

it("shows staff no points strip, since staff do not earn points", async () => {
  show({ ...AMY, role: "operator" });
  await screen.findByText(/312 kg recycled/);
  expect(screen.queryByRole("link", { name: /Your points|earn points/ })).not.toBeInTheDocument();
});

it("prints two news columns from the community figures, marked as demo data", async () => {
  show(null);
  const news = screen.getByRole("region", { name: "In the news" });
  expect(await within(news).findByRole("heading", { name: "312 kg recycled this month" })).toBeInTheDocument();
  expect(within(news).getByText(/Weighed in by 18 residents/)).toBeInTheDocument();
  expect(within(news).getByRole("heading", { name: "Cardboard" })).toBeInTheDocument();
  expect(within(news).getByText(/9 people scanned it to check where it goes/)).toBeInTheDocument();
  expect(within(news).getByRole("link", { name: /Open the bin guide/ })).toHaveAttribute("href", "/guide#blue%20bin");
  expect(within(news).getAllByText(/demo data/i).length).toBeGreaterThan(0);
});

it("reports last week's total early in a month, when nothing is weighed yet this month", async () => {
  show(null, {
    "GET /api/community": () => ({
      ...COMMUNITY,
      month: { ...COMMUNITY.month, kg_total: 0, residents: 0, deposits: 0 },
      weeks: [
        { from: "2026-11-23", kg: 140.6, partial: false },
        { from: "2026-11-30", kg: 0, partial: true },
      ],
    }),
  });
  const news = screen.getByRole("region", { name: "In the news" });
  expect(await within(news).findByRole("heading", { name: "141 kg recycled last week" })).toBeInTheDocument();
});

it("reads well to a screen reader, with the parts of the strip apart", async () => {
  show(AMY, {
    "GET /api/me/card": () => ({ display_name: "Amy", member_code: "AMYC-0001", balance: 240, week_points: 60 }),
    "GET /api/rewards": () => [reward(1, "RM5 campus café voucher", 500)],
  });
  const ticker = await screen.findByRole("link", { name: /Your points/ });
  await within(ticker).findByText(/\+60 this week/);
  // What a screen reader announces: the drawn dots and the ▲ are left out, the parts stay apart
  expect(ticker).toHaveAccessibleName(
    /^Your points 240 \+60 this week 260 to RM5 campus café voucher\. See the rewards$/,
  );
});
