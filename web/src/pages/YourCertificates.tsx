import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, ExternalLink } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import { Link } from "react-router";

import { BinBadge } from "../components/BinBadge";
import { Skeleton } from "../components/Skeleton";
import { Button, ErrorNote } from "../components/ui";
import { api } from "../lib/api";
import { kg } from "../lib/format";
import { useToast } from "../lib/toast";
import type { Certificate, CertificatePeriod, CertificatePreview } from "../lib/types";

const PERIODS: { value: CertificatePeriod; label: string }[] = [
  { value: "all", label: "All time" },
  { value: "year", label: "This year" },
  { value: "month", label: "This month" },
  { value: "custom", label: "Custom range" },
];

const DATE = { day: "numeric", month: "short", year: "numeric" } as const;
// The issue moment as the day it was in Malaysia, the same day the PDF prints
const ISSUED = new Intl.DateTimeFormat("en-MY", { ...DATE, timeZone: "Asia/Kuala_Lumpur" });
// A calendar day from the server (YYYY-MM-DD), read and shown in UTC so no time zone moves it
const DAY = new Intl.DateTimeFormat("en-MY", { ...DATE, timeZone: "UTC" });
const issued = (iso: string) => ISSUED.format(new Date(iso));
const span = (from: string, to: string) => (from === to ? localDay(from) : `${localDay(from)} to ${localDay(to)}`);
const localDay = (iso: string) => DAY.format(new Date(`${iso}T00:00:00Z`));
const drops = (n: number) => `${n} ${n === 1 ? "drop-off" : "drop-offs"}`;

/** Recycling certificates (Phase 9b, part 2): pick a period, see what it would say, issue it, download it again later.
 * Every figure comes from the server, worked out from weighed deposits only. */
export function YourCertificates() {
  return (
    <section className="account__section certs" aria-labelledby="certs-head">
      <h2 id="certs-head">Certificates</h2>
      <p className="certs__intro">
        A certificate of what you have recycled, for a portfolio or an application. Only drop-offs that staff weighed
        count, and each certificate has a QR code anyone can scan to check it is genuine.
      </p>
      <NewCertificate />
      <IssuedCertificates />
    </section>
  );
}

function NewCertificate() {
  const qc = useQueryClient();
  const toast = useToast();
  const [period, setPeriod] = useState<CertificatePeriod>("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const ready = period !== "custom" || (from !== "" && to !== "");
  const preview = useQuery({
    queryKey: ["points", "certificates", "preview", period, from, to],
    queryFn: () => api.certificatePreview(period, from, to),
    enabled: ready,
  });
  const issue = useMutation({
    mutationFn: () => api.issueCertificate(period, from, to),
    onSuccess: (c) => {
      toast(c.created ? `Certificate ${c.code} issued` : `You already have this one: ${c.code}`);
      void qc.invalidateQueries({
        queryKey: ["points", "certificates", "list"],
      });
    },
  });
  const name = useId();
  return (
    <div className="certs__new">
      <fieldset className="periods">
        <legend className="label">Period</legend>
        <div className="periods__options">
          {PERIODS.map((p) => (
            <label key={p.value} className="periods__option">
              <input
                type="radio"
                name={name}
                value={p.value}
                checked={period === p.value}
                onChange={() => {
                  setPeriod(p.value);
                  issue.reset();
                }}
              />
              <span>{p.label}</span>
            </label>
          ))}
        </div>
        {period === "custom" && (
          <div className="periods__range">
            <label className="field">
              <span>From</span>
              <input className="input" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            </label>
            <label className="field">
              <span>To</span>
              <input className="input" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
            </label>
          </div>
        )}
      </fieldset>

      {!ready && <p className="muted">Choose both dates to see what the certificate would say.</p>}
      {ready && preview.isPending && <Skeleton label="Working out your figures…" lines={3} />}
      {ready && preview.error && <ErrorNote onRetry={() => void preview.refetch()}>{preview.error.message}</ErrorNote>}
      {ready && preview.data && <PreviewPanel p={preview.data} onIssue={() => issue.mutate()} busy={issue.isPending} />}
      {issue.error && <ErrorNote>{issue.error.message}</ErrorNote>}
    </div>
  );
}

function PreviewPanel({ p, onIssue, busy }: { p: CertificatePreview; onIssue: () => void; busy: boolean }) {
  if (!p.eligible) {
    return (
      <div className="cert-preview cert-preview--empty" aria-live="polite">
        <p>
          <span className="table__main">No weighed recycling in this period yet.</span> Your first certificate comes
          with your first drop-off: take sorted recycling to a drop-off point, staff weigh it, and you can get a
          Participation certificate straight away.
        </p>
        <Link to="/map" className="link">
          Find a drop-off point
        </Link>
      </div>
    );
  }
  return (
    <div className="cert-preview" aria-live="polite" aria-label="Certificate preview">
      <p className="label cert-preview__kicker">Preview · {p.period_label}</p>
      <p className="cert-preview__level">{p.level_title}</p>
      <dl className="cert-preview__figures">
        <div>
          <dt>Weighed</dt>
          <dd className="figure-num">{kg(p.weight_g)}</dd>
        </div>
        <div>
          <dt>Drop-offs</dt>
          <dd className="figure-num">{p.deposits}</dd>
        </div>
        <div>
          <dt>Bins</dt>
          <dd className="figure-num">{p.streams.length}</dd>
        </div>
      </dl>
      <p className="cert-preview__span muted small-print">{span(p.period_from, p.period_to)}</p>
      <ul className="cert-preview__bins" aria-label="By bin">
        {p.streams.map((s) => (
          <li key={s.stream_key}>
            <BinBadge bin={s.stream_key} /> <span className="num">{kg(s.weight_g)}</span>
          </li>
        ))}
      </ul>
      {p.next_level && p.next_level.grams_to_go !== null && (
        <p className="small-print muted">
          {kg(p.next_level.grams_to_go)} more in this period would make it {p.next_level.title}.
        </p>
      )}
      <div className="actions">
        <Button onClick={onIssue} busy={busy}>
          Get certificate
        </Button>
      </div>
    </div>
  );
}

function IssuedCertificates() {
  const [showHidden, setShowHidden] = useState(false);
  const q = useQuery({
    queryKey: ["points", "certificates", "list", showHidden],
    queryFn: () => api.certificates(showHidden),
  });
  return (
    <div className="certs__issued">
      <div className="certs__issued-head">
        <h3>Your certificates</h3>
        <label className="certs__hidden-toggle small-print">
          <input type="checkbox" checked={showHidden} onChange={(e) => setShowHidden(e.target.checked)} /> Show hidden
        </label>
      </div>
      {q.isPending && <Skeleton label="Loading your certificates…" lines={2} />}
      {q.error && <ErrorNote onRetry={() => void q.refetch()}>{q.error.message}</ErrorNote>}
      {q.data && q.data.length === 0 && (
        <p className="empty">None yet. The ones you get appear here, and you can download them again any time.</p>
      )}
      {q.data && q.data.length > 0 && (
        <ol className="cert-list">
          {q.data.map((c) => (
            <CertificateRow key={c.code} c={c} />
          ))}
        </ol>
      )}
    </div>
  );
}

function CertificateRow({ c }: { c: Certificate }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["points", "certificates", "list"] });
  const hide = useMutation({
    mutationFn: () => (c.hidden ? api.showCertificate(c.code) : api.hideCertificate(c.code)),
    onSuccess: () => void refresh(),
  });
  const ask = useMutation({
    mutationFn: () => api.requestRevocation(c.code, reason),
    onSuccess: () => {
      setAsking(false);
      toast("Request sent. An admin will look at it.");
      void refresh();
    },
  });
  const path = new URL(c.check_url, window.location.origin).pathname;
  return (
    <li className={c.status === "revoked" ? "cert-row cert-row--revoked" : "cert-row"}>
      <div className="cert-row__main">
        <span className="cert-row__level">{c.level_title}</span>
        <span className="cert-row__what">
          {kg(c.weight_g)} · {drops(c.deposits)} · {c.period_label}
        </span>
        <span className="muted small-print">
          <span className="cert-row__code">{c.code}</span> · issued {issued(c.issued_at)}
        </span>
      </div>
      <div className="cert-row__status">
        {c.status === "revoked" ? (
          <span className="cert-status cert-status--revoked">Revoked</span>
        ) : c.revoke_requested_at ? (
          <span className="cert-status cert-status--pending">Revocation requested</span>
        ) : (
          <span className="cert-status">Valid</span>
        )}
        {c.hidden && <span className="muted small-print">Hidden</span>}
      </div>
      <div className="cert-row__actions">
        <a className="btn btn--secondary btn--small" href={api.certificatePdfUrl(c.code)} download>
          <Download size={16} aria-hidden /> PDF
        </a>
        <Link className="btn btn--quiet btn--small" to={path}>
          <ExternalLink size={16} aria-hidden /> Check page
        </Link>
        <Button small variant="quiet" onClick={() => hide.mutate()} busy={hide.isPending}>
          {c.hidden ? "Unhide" : "Hide"}
        </Button>
        {c.status === "valid" && !c.revoke_requested_at && !asking && (
          <Button small variant="quiet" onClick={() => setAsking(true)}>
            Ask to revoke
          </Button>
        )}
      </div>
      {asking && (
        <form
          className="cert-row__ask"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            ask.mutate();
          }}
        >
          <label className="field">
            <span>Why should {c.code} be revoked? An admin reads this; only an admin can revoke it.</span>
            <input
              className="input"
              value={reason}
              minLength={5}
              maxLength={300}
              required
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          <span className="cert-row__ask-actions">
            <Button type="submit" small busy={ask.isPending}>
              Send request
            </Button>
            <Button small variant="quiet" onClick={() => setAsking(false)}>
              Cancel
            </Button>
          </span>
          {ask.error && <span className="field__error">{ask.error.message}</span>}
        </form>
      )}
    </li>
  );
}
