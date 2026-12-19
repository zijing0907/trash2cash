import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, CircleX, ShieldAlert } from "lucide-react";
import { useParams } from "react-router";

import { BinBadge } from "../components/BinBadge";
import { Spinner } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { kg } from "../lib/format";
import type { CertificatePublic } from "../lib/types";

const DATE = { day: "numeric", month: "long", year: "numeric" } as const;
// A moment (issued, revoked) as the day it was in Malaysia, the same day the PDF prints, wherever the reader is
const MOMENT = new Intl.DateTimeFormat("en-MY", { ...DATE, timeZone: "Asia/Kuala_Lumpur" });
// A calendar day from the server (YYYY-MM-DD), read and shown in UTC so no time zone moves it
const DAY = new Intl.DateTimeFormat("en-MY", { ...DATE, timeZone: "UTC" });
const when = (iso: string) => MOMENT.format(new Date(iso));
const span = (from: string, to: string) => (from === to ? localDay(from) : `${localDay(from)} to ${localDay(to)}`);
const localDay = (iso: string) => DAY.format(new Date(`${iso}T00:00:00Z`));

/** The public check page behind a certificate's QR code (Phase 9b, part 2). No login. It shows only what is printed on the
 * certificate, read from Trash2Cash's own records, and whether the certificate is still valid. */
export function VerifyPage() {
  const { token = "" } = useParams();
  const q = useQuery({
    queryKey: ["certificate-check", token],
    queryFn: () => api.checkCertificate(token),
    retry: false,
  });
  const notFound = q.error instanceof ApiError && q.error.status === 404;
  return (
    <div className="container verify">
      {/* Not for search engines: a certificate is for the person holding it */}
      <meta name="robots" content="noindex, nofollow" />
      <header className="verify__mast">
        <p className="label">Trash2Cash · certificate check</p>
      </header>
      {q.isPending && <Spinner label="Checking the certificate…" />}
      {notFound && <Invalid />}
      {q.error && !notFound && (
        <div className="verify__status verify__status--error" role="alert">
          <ShieldAlert size={28} aria-hidden />
          <div>
            <h1>Could not check right now</h1>
            <p>{q.error.message}</p>
          </div>
        </div>
      )}
      {q.data && <Checked c={q.data} />}
    </div>
  );
}

function Invalid() {
  return (
    <div className="verify__status verify__status--invalid" role="status">
      <CircleX size={32} aria-hidden />
      <div>
        <h1>Invalid certificate</h1>
        <p>
          No Trash2Cash certificate matches this link. Check that the whole address was copied, or ask the holder for
          the original PDF and scan its QR code again.
        </p>
      </div>
    </div>
  );
}

function Checked({ c }: { c: CertificatePublic }) {
  const valid = c.status === "valid";
  return (
    <>
      <div
        className={valid ? "verify__status verify__status--valid" : "verify__status verify__status--revoked"}
        role="status"
      >
        {valid ? <BadgeCheck size={32} aria-hidden /> : <CircleX size={32} aria-hidden />}
        <div>
          <h1>{valid ? "Verified" : "Revoked"}</h1>
          <p>
            {valid
              ? `This certificate was issued by ${c.issuer} and matches its records.`
              : `${c.issuer} revoked this certificate${c.revoked_at ? ` on ${when(c.revoked_at)}` : ""}. It is no longer valid.`}
          </p>
        </div>
      </div>

      <article className="verify__cert" aria-label="What the certificate says">
        <h2 className="verify__level">{c.level_title} certificate</h2>
        <p className="label">Awarded to</p>
        <p className="verify__name">{c.name}</p>
        <p className="verify__note small-print muted">{c.name_note}</p>

        <dl className="verify__figures">
          <div>
            <dt>Weighed recycling</dt>
            <dd className="figure-num">{kg(c.weight_g)}</dd>
          </div>
          <div>
            <dt>Drop-offs</dt>
            <dd className="figure-num">{c.deposits}</dd>
          </div>
          <div>
            <dt>Bins sorted into</dt>
            <dd className="figure-num">{c.streams.length}</dd>
          </div>
        </dl>

        <ul className="verify__bins" aria-label="By bin">
          {c.streams.map((s) => (
            <li key={s.stream_key}>
              <BinBadge bin={s.stream_key} />
              <span className="muted">{s.stream_name}</span>
              <span className="num">{kg(s.weight_g)}</span>
            </li>
          ))}
        </ul>

        <dl className="verify__facts">
          <div>
            <dt>Certificate ID</dt>
            <dd className="verify__code">{c.code}</dd>
          </div>
          <div>
            <dt>Period</dt>
            <dd>
              {c.period_label}: {span(c.period_from, c.period_to)}
            </dd>
          </div>
          <div>
            <dt>Issued</dt>
            <dd>{when(c.issued_at)}</dd>
          </div>
          <div>
            <dt>Issued by</dt>
            <dd>{c.issuer}, the recycling platform</dd>
          </div>
        </dl>
        <p className="verify__statement small-print">{c.statement}</p>
      </article>
    </>
  );
}
