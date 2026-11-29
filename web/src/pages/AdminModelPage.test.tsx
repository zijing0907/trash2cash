import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import type { ModelCheck, ModelOverview, User } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { AdminModelPage } from "./AdminModelPage";

const ADMIN: User = {
  id: 1, email: "admin@example.com", display_name: "Ada", role: "admin", created_at: "2026-11-01T00:00:00Z",
  member_code: "ADMN-0001", drop_point_id: null,
}; // prettier-ignore

const overview = (over: Partial<ModelOverview> = {}): ModelOverview => ({
  current: { version: "CNN-R@3764b8d2", run: "CNN-R", metrics: {} },
  candidate: {
    present: true, problem: null, run: "CNN-R-ft20261129", version: "CNN-R-ft20261129@2ca46028", same_classes: true,
    same_file: false, quick_run: false,
    retrained: { date: "2026-11-29 06:14 UTC", base_version: "CNN-R@3764b8d2", photos: 240, val_photos: 60,
                 replay_photos: 2400, epochs: 9 },
  }, // prettier-ignore
  holdout: { photos: 64, by_class: { paper: 30, metal: 30, battery: 4 }, skipped: {} },
  rule: { min_photos: 30, min_gain: 0.01, min_class_photos: 5, max_class_drop: 0.1 },
  checks: [],
  ...over,
});

const check = (over: Partial<ModelCheck> = {}, report: Partial<ModelCheck["report"]> = {}): ModelCheck => ({
  id: 7,
  created_at: "2026-11-29T06:30:00Z",
  by: "Ada",
  current_version: "CNN-R@3764b8d2",
  candidate_version: "CNN-R-ft20261129@2ca46028",
  photos: 64,
  verdict: "pass",
  report: {
    current: { accuracy: 0.8, macro_f1: 0.78, bin_accuracy: 0.9, recall: { paper: 0.7, metal: 0.9, battery: 0.5 } },
    candidate: { accuracy: 0.9, macro_f1: 0.88, bin_accuracy: 0.95, recall: { paper: 0.9, metal: 0.9, battery: 0.75 } },
    support: { paper: 30, metal: 30, battery: 4 },
    rules: [
      { rule: "photos", ok: true, found: 64, need: 30 },
      { rule: "macro_f1", ok: true, current: 0.78, candidate: 0.88, need: 0.01 },
      { rule: "accuracy", ok: true, current: 0.8, candidate: 0.9 },
      { rule: "bin_accuracy", ok: true, current: 0.9, candidate: 0.95 },
      { rule: "classes", ok: true, judged: ["metal", "paper"], dropped: [], need: 0.1, too_few: ["battery"], min_photos: 5 },
      { rule: "full_run", ok: true },
    ],
    unreadable: 0,
    fixed: 6,
    broken: 0,
    changed: [{ scan_id: "s1", label: "paper", current: "cardboard", candidate: "paper", fixed: true }],
    candidate_info: {},
    ...report,
  },
  ...over,
}); // prettier-ignore

function show(o: ModelOverview, routes: Parameters<typeof fakeApi>[0] = {}, me: User = ADMIN) {
  const api = fakeApi({ "GET /api/auth/me": () => me, "GET /api/admin/model": () => o, ...routes });
  renderWithProviders(<AdminModelPage />);
  return api;
}

it("is for admins only", async () => {
  show(overview(), {}, { ...ADMIN, role: "reviewer" });
  expect(await screen.findByText(/Your account cannot use this screen/)).toBeInTheDocument();
});

it("shows both models and the test photos, and cannot test without a candidate", async () => {
  show(overview({ candidate: { present: false, problem: null } }));
  expect(await screen.findByText("CNN-R@3764b8d2")).toBeInTheDocument();
  expect(screen.getByText(/^None\. Notebook 04 writes one/)).toBeInTheDocument();
  expect(screen.getByText("64 reviewed photos kept back")).toBeInTheDocument();
  expect(screen.getByText(/30 paper, 30 metal, 4 battery/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Test the candidate/ })).toBeDisabled();
});

it("says when the candidate is a quick run that cannot pass", async () => {
  show(overview({ candidate: { ...overview().candidate, quick_run: true } }));
  expect(await screen.findByText(/A quick run that only checks the notebook works/)).toBeInTheDocument();
  expect(screen.getByText(/Retrained 2026-11-29 06:14 UTC from CNN-R@3764b8d2: 240 reviewed photos and 2400 original/));
});

it("runs a test and shows what it found, with the swap commands when it passes", async () => {
  const api = show(overview(), {
    "POST /api/admin/model/check": () => check(),
    "GET /api/admin/model/checks/7": () => check(),
  });
  await userEvent.click(await screen.findByRole("button", { name: /Test the candidate/ }));
  await waitFor(() =>
    expect(api.mock.calls.some(([u, i]) => String(u).endsWith("/admin/model/check") && i?.method === "POST")).toBe(
      true,
    ),
  );
  expect(await screen.findByText("Passed. The candidate may replace the current model.")).toBeInTheDocument();
  const rules = screen.getByRole("list", { name: "What the test checked" });
  expect(within(rules).getAllByRole("listitem")).toHaveLength(6);
  expect(within(rules).getByText("78% to 88%, needs 1 point or more")).toBeInTheDocument();
  expect(screen.getByText(/fewer than 5 photos, so not judged: battery/)).toBeInTheDocument();
  const paper = screen.getByRole("cell", { name: "Paper" }).closest("tr")!;
  expect(
    within(paper)
      .getAllByRole("cell")
      .map((c) => c.textContent),
  ).toEqual(["Paper", "30", "70%", "90%", "+20 points"]);
  expect(screen.getByText(/now gets 6 right that the current model got wrong, and 0 wrong/)).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "A test photo of paper" })).toHaveAttribute("src", "/api/review/s1/photo");
  expect(screen.getByText(/cp ml-service\/models\/candidate\/\* ml-service\/models\//)).toBeInTheDocument();
});

it("shows a failed test without swap commands, and earlier tests on request", async () => {
  const failed = check(
    { id: 9, verdict: "fail" },
    {
      rules: [
        { rule: "photos", ok: true, found: 64, need: 30 },
        { rule: "classes", ok: false, judged: ["metal"], dropped: [{ class: "metal", photos: 30, current: 1, candidate: 0.75 }],
          need: 0.1, too_few: [], min_photos: 5 }, // prettier-ignore
      ],
    },
  );
  const older = check({ id: 7, created_at: "2026-11-28T06:30:00Z" });
  show(overview({ checks: [failed, older] }), {
    "GET /api/admin/model/checks/9": () => failed,
    "GET /api/admin/model/checks/7": () => older,
  });
  expect(await screen.findByText("Did not pass. Keep the current model.")).toBeInTheDocument();
  expect(screen.getByText("Worse: metal 100% to 75%")).toBeInTheDocument();
  expect(screen.queryByText("Swap it in")).not.toBeInTheDocument();
  const history = screen.getByRole("heading", { name: "Earlier tests" }).closest("section")!;
  await userEvent.click(within(history).getAllByRole("button")[1]!);
  expect(await screen.findByRole("heading", { name: "An earlier test" })).toBeInTheDocument();
  expect(await screen.findByText("Swap it in")).toBeInTheDocument();
});
