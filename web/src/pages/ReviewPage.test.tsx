import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { ToastProvider } from "../components/Toast";
import type { ReviewItem, ReviewQueue, User } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { ReviewPage } from "./ReviewPage";

const REVIEWER: User = {
  id: 4, email: "rev@example.com", display_name: "Rev", role: "reviewer", created_at: "2026-11-01T00:00:00Z",
  member_code: "REVW-0001", drop_point_id: null,
}; // prettier-ignore

const item = (over: Partial<ReviewItem> = {}): ReviewItem => ({
  scan_id: "a1",
  created_at: "2026-11-28T09:00:00Z",
  predicted_class: "metal",
  confidence: 0.97,
  unsure: false,
  user_label: "plastic",
  model_version: "CNN-R@1a2b3c4d",
  is_demo: false,
  flags: ["contradicts_sure_model", "group_disagrees"],
  priority: 7,
  author: { guest: false, reviewed: 12, trust: 0.93, trusted: true },
  group: {
    size: 3,
    majority: "metal",
    votes: { metal: 4, plastic: 1 },
    said: { metal: 2, plastic: 1 },
    checked: 1,
    holdout: false,
  },
  ...over,
});

const queue = (items: ReviewItem[]): ReviewQueue => ({
  waiting: items.length,
  items,
  stats: {
    donated: 20, waiting: items.length, accepted: 5, relabelled: 2, rejected: 1, trusted_people: 1,
    ready_by_class: { paper: 4, metal: 3 }, holdout_groups: 2, groups: 9,
  }, // prettier-ignore
});

function show(q: ReviewQueue, routes: Parameters<typeof fakeApi>[0] = {}, me: User | null = REVIEWER) {
  const api = fakeApi({ "GET /api/auth/me": () => me, "GET /api/review/queue": () => q, ...routes });
  renderWithProviders(
    <ToastProvider>
      <ReviewPage />
    </ToastProvider>,
  );
  return api;
}

const posted = (api: ReturnType<typeof fakeApi>, path: string) =>
  api.mock.calls.filter(([u, i]) => String(u).endsWith(path) && i?.method === "POST");

it("is for reviewers and admins only", async () => {
  show(queue([]), {}, { ...REVIEWER, role: "resident" });
  expect(await screen.findByText(/Your account cannot use this screen/)).toBeInTheDocument();
});

it("shows the photo with what the person and the model said, and why it came first", async () => {
  show(queue([item(), item({ scan_id: "b2" })]));
  const card = await screen.findByRole("article", { name: "Photo to review" });
  expect(within(card).getByRole("img", { name: "The donated photo" })).toHaveAttribute("src", "/api/review/a1/photo");
  expect(within(card).getByText("Contradicts a sure model")).toBeInTheDocument();
  expect(within(card).getByText("Near-identical photos disagree")).toBeInTheDocument();
  expect(within(card).getByText(/Metal, 97% sure/)).toBeInTheDocument();
  expect(within(card).getByText(/3 photos\. The vote: Metal/)).toBeInTheDocument();
  expect(
    within(card).getByText("2 metal, 1 plastic; 1 checked, and a checked label counts three times"),
  ).toBeInTheDocument();
  expect(within(card).getByText(/93% trust from 12 reviewed labels, trusted/)).toBeInTheDocument();
  expect(within(card).getByText(/1 more waiting/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Download training data/ })).toHaveAttribute(
    "href",
    "/api/review/export.zip",
  );
});

it("accepts with a click, moves to the next photo, and can undo", async () => {
  const api = show(queue([item(), item({ scan_id: "b2", user_label: "paper" })]), {
    "POST /api/review/a1": () => ({ scan_id: "a1", status: "accepted", label: "plastic" }),
    "POST /api/review/a1/undo": () => ({ scan_id: "a1", review_status: null }),
  });
  await userEvent.click(await screen.findByRole("button", { name: /Accept/ }));
  await waitFor(() => expect(posted(api, "/review/a1")).toHaveLength(1));
  expect(JSON.parse(String(posted(api, "/review/a1")[0]![1]!.body))).toMatchObject({ decision: "accept" });
  expect(await screen.findByRole("status")).toHaveTextContent("Accepted as plastic");
  await userEvent.click(screen.getByRole("button", { name: "Undo" }));
  await waitFor(() => expect(posted(api, "/review/a1/undo")).toHaveLength(1));
});

it("relabels from the picker and rejects with the keyboard", async () => {
  const api = show(queue([item(), item({ scan_id: "b2" })]), {
    "POST /api/review/a1": () => ({ scan_id: "a1", status: "relabelled", label: "metal" }),
    "POST /api/review/b2": () => ({ scan_id: "b2", status: "rejected", label: null }),
  });
  await screen.findByRole("article", { name: "Photo to review" });
  await userEvent.keyboard("l");
  await userEvent.click(screen.getByRole("button", { name: "Metal" }));
  await waitFor(() => expect(posted(api, "/review/a1")).toHaveLength(1));
  expect(JSON.parse(String(posted(api, "/review/a1")[0]![1]!.body))).toMatchObject({
    decision: "relabel",
    label: "metal",
  });
  expect(await screen.findByText("Relabelled as metal")).toBeInTheDocument();
  await waitFor(() =>
    expect(screen.getByRole("img", { name: "The donated photo" })).toHaveAttribute("src", "/api/review/b2/photo"),
  );
  await userEvent.keyboard("r");
  await waitFor(() => expect(posted(api, "/review/b2")).toHaveLength(1));
  expect(JSON.parse(String(posted(api, "/review/b2")[0]![1]!.body))).toMatchObject({ decision: "reject" });
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/Rejected/));
});

it("cannot accept a photo with no label, and skipping shows the next one", async () => {
  show(queue([item({ user_label: null, flags: ["no_label"] }), item({ scan_id: "b2" })]));
  expect(await screen.findByRole("button", { name: /Accept/ })).toBeDisabled();
  expect(screen.getByText("No label", { selector: ".table__main" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Skip/ }));
  expect(screen.getByRole("img", { name: "The donated photo" })).toHaveAttribute("src", "/api/review/b2/photo");
  await userEvent.keyboard("s");
  expect(screen.getByRole("heading", { name: "Only skipped photos left" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Show the 2 skipped photos again" }));
  expect(screen.getByRole("img", { name: "The donated photo" })).toHaveAttribute("src", "/api/review/a1/photo");
});

it("puts a photo back when the review fails", async () => {
  show(queue([item()]), {
    "POST /api/review/a1": () => ({
      __status: 404,
      detail: { code: "not_found", message: "That photo was withdrawn" },
    }),
  });
  await userEvent.click(await screen.findByRole("button", { name: /Reject/ }));
  expect(await screen.findByText("That photo was withdrawn")).toBeInTheDocument();
  expect(screen.getByRole("article", { name: "Photo to review" })).toBeInTheDocument();
});

it("says what to expect when nothing is waiting, and counts what is ready to train", async () => {
  show(queue([]));
  expect(await screen.findByText(/Donated photos appear here/)).toBeInTheDocument();
  const ready = screen.getByRole("heading", { name: "Ready to train" }).closest("section")!;
  expect(within(ready).getByText("Paper")).toBeInTheDocument();
  expect(within(ready).getByText(/2 of 9 groups/)).toBeInTheDocument();
  await userEvent.click(within(ready).getByRole("checkbox"));
  expect(within(ready).getByRole("link", { name: /Download training data/ })).toHaveAttribute(
    "href",
    "/api/review/export.zip?include_trusted=true",
  );
});
