/** Phase 9b, part 2: the public page behind a certificate's QR code. */
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { expect, it } from "vitest";

import type { CertificatePublic } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { VerifyPage } from "./VerifyPage";

const PUBLIC: CertificatePublic = {
  status: "valid",
  issuer: "Trash2Cash",
  code: "T2C-ABCD-EFGH",
  level: "champion",
  level_title: "Sustainability Champion",
  name: "Aisyah",
  name_note: "The name was entered by the holder and is not checked against an identity document.",
  period_label: "2026",
  period_from: "2026-01-01",
  period_to: "2026-12-04",
  weight_g: 52500,
  deposits: 14,
  streams: [{ stream_key: "blue bin", stream_name: "Paper and cardboard", weight_g: 52500 }],
  issued_at: "2026-12-04T10:00:00Z",
  revoked_at: null,
  statement: "Based on weighed records.",
};

function open(token: string) {
  renderWithProviders(
    <Routes>
      <Route path="/verify/:token" element={<VerifyPage />} />
    </Routes>,
    { route: `/verify/${token}` },
  );
}

it("shows Verified and the certificate's public figures", async () => {
  fakeApi({ "GET /api/verify/good": () => PUBLIC });
  open("good");
  expect(await screen.findByRole("heading", { name: "Verified" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Sustainability Champion certificate" })).toBeInTheDocument();
  expect(screen.getByText("Aisyah")).toBeInTheDocument();
  expect(screen.getByText(/not checked against an identity document/)).toBeInTheDocument();
  expect(screen.getByText("T2C-ABCD-EFGH")).toBeInTheDocument();
  expect(screen.getByText("14")).toBeInTheDocument();
  expect(document.querySelector('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
});

it("shows Revoked for a revoked certificate", async () => {
  fakeApi({ "GET /api/verify/old": () => ({ ...PUBLIC, status: "revoked", revoked_at: "2026-12-05T10:00:00Z" }) });
  open("old");
  expect(await screen.findByRole("heading", { name: "Revoked" })).toBeInTheDocument();
  expect(screen.getByText(/It is no longer valid/)).toBeInTheDocument();
});

it("shows Invalid for an unknown link", async () => {
  fakeApi({});
  open("nope");
  expect(await screen.findByRole("heading", { name: "Invalid certificate" })).toBeInTheDocument();
  expect(screen.queryByText("Aisyah")).not.toBeInTheDocument();
});
