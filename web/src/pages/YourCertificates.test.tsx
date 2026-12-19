/** Phase 9b, part 2: getting a recycling certificate from the account page. */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Certificate, CertificatePreview } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { YourCertificates } from "./YourCertificates";

const preview = (over: Partial<CertificatePreview> = {}): CertificatePreview => ({
  eligible: true,
  level: "achievement",
  level_title: "Recycling Achievement",
  next_level: { level: "champion", title: "Sustainability Champion", grams_to_go: 38000 },
  period: "all",
  period_label: "All time",
  period_from: "2026-03-01",
  period_to: "2026-12-04",
  weight_g: 12000,
  deposits: 3,
  streams: [{ stream_key: "blue bin", stream_name: "Paper and cardboard", weight_g: 12000 }],
  ...over,
});

const cert = (over: Partial<Certificate> = {}): Certificate => ({
  status: "valid",
  issuer: "Trash2Cash",
  code: "T2C-ABCD-EFGH",
  level: "achievement",
  level_title: "Recycling Achievement",
  name: "Res",
  name_note: "Name as given by the holder.",
  period_label: "All time",
  period_from: "2026-03-01",
  period_to: "2026-12-04",
  weight_g: 12000,
  deposits: 3,
  streams: [],
  issued_at: "2026-12-04T10:00:00Z",
  revoked_at: null,
  statement: "Based on weighed records.",
  check_url: "http://localhost:8080/verify/tok_123",
  hidden: false,
  revoke_requested_at: null,
  revoke_reason: null,
  ...over,
});

it("shows a friendly way to earn the first certificate when nothing is weighed yet", async () => {
  fakeApi({
    "GET /api/me/certificates/preview": () =>
      preview({ eligible: false, level: null, level_title: null, weight_g: 0, deposits: 0, streams: [] }),
    "GET /api/me/certificates": () => [],
  });
  renderWithProviders(<YourCertificates />);
  expect(await screen.findByText(/No weighed recycling in this period yet/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Find a drop-off point" })).toHaveAttribute("href", "/map");
  expect(screen.queryByRole("button", { name: "Get certificate" })).not.toBeInTheDocument();
});

it("previews the server's figures, then issues the certificate", async () => {
  let issued = false;
  const mock = fakeApi({
    "GET /api/me/certificates/preview": () => preview(),
    "GET /api/me/certificates": () => (issued ? [cert()] : []),
    "POST /api/me/certificates": () => {
      issued = true;
      return { ...cert(), created: true, __status: 201 };
    },
  });
  renderWithProviders(<YourCertificates />);
  const panel = await screen.findByLabelText("Certificate preview");
  expect(within(panel).getByText("Recycling Achievement")).toBeInTheDocument();
  expect(
    within(panel).getByText(/38\s*kg more in this period would make it Sustainability Champion/),
  ).toBeInTheDocument();
  fireEvent.click(within(panel).getByRole("button", { name: "Get certificate" }));
  expect(await screen.findByText("T2C-ABCD-EFGH")).toBeInTheDocument();
  const post = mock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(post?.[1]?.body))).toEqual({ period: "all" }); // no figures from the browser
  expect(screen.getByRole("link", { name: /PDF/ })).toHaveAttribute("href", "/api/me/certificates/T2C-ABCD-EFGH/pdf");
  expect(screen.getByRole("link", { name: /Check page/ })).toHaveAttribute("href", "/verify/tok_123");
});

it("asks for both dates before previewing a custom range", async () => {
  const mock = fakeApi({
    "GET /api/me/certificates/preview": () => preview({ period: "custom", period_label: "1 Mar – 31 Mar 2026" }),
    "GET /api/me/certificates": () => [],
  });
  renderWithProviders(<YourCertificates />);
  await screen.findByLabelText("Certificate preview");
  fireEvent.click(screen.getByLabelText("Custom range"));
  expect(screen.getByText(/Choose both dates/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-03-01" } });
  fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-03-31" } });
  await waitFor(() =>
    expect(mock.mock.calls.some(([url]) => String(url).includes("period=custom&from=2026-03-01&to=2026-03-31"))).toBe(
      true,
    ),
  );
});

it("marks revoked certificates and lets a resident only ask to revoke", async () => {
  fakeApi({
    "GET /api/me/certificates/preview": () => preview(),
    "GET /api/me/certificates": () => [
      cert({ status: "revoked", code: "T2C-REVO-KED2", revoked_at: "2026-12-04T11:00:00Z" }),
      cert({ code: "T2C-ASKD-EDDD", revoke_requested_at: "2026-12-04T11:00:00Z" }),
      cert(),
    ],
  });
  renderWithProviders(<YourCertificates />);
  expect(await screen.findByText("Revoked")).toBeInTheDocument();
  expect(screen.getByText("Revocation requested")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Ask to revoke" })).toHaveLength(1);
  expect(screen.queryByRole("button", { name: /^Revoke/ })).not.toBeInTheDocument();
});
