import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, FlaskConical, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { RoleGate } from "../components/RoleGate";
import { Skeleton } from "../components/Skeleton";
import { Button, ErrorNote } from "../components/ui";
import { api, reviewPhotoUrl } from "../lib/api";
import { dateTime } from "../lib/format";
import { percent } from "../lib/image";
import { classInfo } from "../lib/recycling";
import type { CandidateInfo, GateRule, ModelCheck, ModelOverview, Retrained, Verdict } from "../lib/types";

export function AdminModelPage() {
  return (
    <RoleGate roles={["admin"]} next="/admin/model">
      <AdminModel />
    </RoleGate>
  );
}

const NOTEBOOK = "ml/notebooks/04_retrain_from_reviews.ipynb";
const VERDICT: Record<Verdict, string> = {
  pass: "Passed. The candidate may replace the current model.",
  fail: "Did not pass. Keep the current model.",
  not_enough: "Not enough test photos to judge.",
};
const name = (c: string) => classInfo(c).name;
const points = (from: number, to: number) => {
  const d = Math.round((to - from) * 100);
  return d === 0 ? "no change" : `${d > 0 ? "+" : "−"}${Math.abs(d)} points`;
};

function AdminModel() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "model"], queryFn: api.modelOverview });
  const [shown, setShown] = useState<number | null>(null);
  const latest = q.data?.checks[0]?.id ?? null;
  const checkId = shown ?? latest;
  const check = useQuery({
    queryKey: ["admin", "model", "check", checkId],
    queryFn: () => api.modelCheck(checkId!),
    enabled: checkId !== null,
  });
  const run = useMutation({
    mutationFn: api.runModelCheck,
    onSuccess: (c) => {
      qc.setQueryData(["admin", "model", "check", c.id], c);
      setShown(c.id);
      void qc.invalidateQueries({ queryKey: ["admin", "model"], exact: true });
    },
  });
  const o = q.data;
  const canTest = !!o?.candidate.version && o.holdout.photos > 0;

  return (
    <div className="container app">
      <header className="app__head">
        <h1>Retrain the model</h1>
        <p className="lead">
          A retrained model replaces the current one only if it does better on photos neither trained on.
        </p>
      </header>
      {q.isPending && <Skeleton label="Loading the models…" />}
      {q.error && <ErrorNote onRetry={() => void q.refetch()}>{q.error.message}</ErrorNote>}
      {o && (
        <>
          <Steps o={o} />
          <section className="account__section" aria-labelledby="models-head">
            <h2 id="models-head">The two models</h2>
            <dl className="model-pair">
              <div>
                <dt>Answering scans now</dt>
                <dd>
                  <span className="table__main">{o.current.version}</span>
                </dd>
              </div>
              <div>
                <dt>Waiting to be tested</dt>
                <dd>
                  <Candidate c={o.candidate} />
                </dd>
              </div>
              <div>
                <dt>Test photos</dt>
                <dd>
                  <span className="table__main">
                    {o.holdout.photos} reviewed {o.holdout.photos === 1 ? "photo" : "photos"} kept back
                  </span>
                  <span className="muted small-print">
                    {o.holdout.photos > 0 &&
                      Object.entries(o.holdout.by_class)
                        .map(([c, n]) => `${n} ${name(c).toLowerCase()}`)
                        .join(", ") + ". "}
                    A fair test needs {o.rule.min_photos} or more; one group of near-identical photos in five is kept
                    out of every training download for this.
                  </span>
                </dd>
              </div>
            </dl>
            {run.error && <ErrorNote>{run.error.message}</ErrorNote>}
            <div className="model-run">
              <Button onClick={() => run.mutate()} busy={run.isPending} disabled={!canTest}>
                <FlaskConical size={18} aria-hidden /> Test the candidate
              </Button>
              <p className="small-print muted" aria-live="polite">
                {run.isPending
                  ? `Both models are answering ${o.holdout.photos} photos. The first test of a new candidate also loads it.`
                  : !o.candidate.version
                    ? "There is no candidate to test yet."
                    : o.holdout.photos === 0
                      ? "No reviewed photos are kept back yet. Review more donated photos first."
                      : "Takes a few seconds to a minute. The result is kept below."}
              </p>
            </div>
          </section>
          {checkId !== null && (
            <section className="account__section" aria-labelledby="result-head">
              <h2 id="result-head">{checkId === latest ? "Latest test" : "An earlier test"}</h2>
              {check.isPending && <Skeleton label="Loading the test…" lines={4} />}
              {check.error && <ErrorNote>{check.error.message}</ErrorNote>}
              {check.data && <Result c={check.data} />}
            </section>
          )}
          {o.checks.length > 1 && (
            <section className="account__section" aria-labelledby="history-head">
              <h2 id="history-head">Earlier tests</h2>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">When</th>
                      <th scope="col">Candidate</th>
                      <th scope="col" className="num">
                        Photos
                      </th>
                      <th scope="col">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {o.checks.map((c) => (
                      <tr key={c.id} aria-current={c.id === checkId || undefined}>
                        <td>
                          <button type="button" className="link" onClick={() => setShown(c.id)}>
                            {dateTime(c.created_at)}
                          </button>
                          {c.by && <span className="muted small-print">by {c.by}</span>}
                        </td>
                        <td>{c.candidate_version}</td>
                        <td className="num">{c.photos}</td>
                        <td>
                          <VerdictTag v={c.verdict} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}

function Steps({ o }: { o: ModelOverview }) {
  return (
    <ol className="model-steps">
      <li>
        <Link to="/review" className="link">
          Review donated photos
        </Link>{" "}
        and download the training data.
      </li>
      <li>
        Run <code>{NOTEBOOK}</code> in Colab with that zip and the current model. It writes a candidate folder.
      </li>
      <li>
        Put the folder at <code>ml-service/models/candidate/</code> and rebuild the ML service:{" "}
        <code>docker compose up -d --build ml-service</code>
      </li>
      <li>Test it here{o.candidate.version ? "" : " (no candidate yet)"}. Swap only if it passes.</li>
    </ol>
  );
}

function RetrainedLine({ r }: { r: Retrained }) {
  return (
    <span className="muted small-print">
      Retrained {r.date} from {r.base_version}: {r.photos} reviewed photos
      {r.replay_photos > 0 && ` and ${r.replay_photos} original images`}, {r.epochs}{" "}
      {r.epochs === 1 ? "epoch" : "epochs"}.
    </span>
  );
}

function Candidate({ c }: { c: CandidateInfo }) {
  if (c.problem) return <span className="notice">The candidate folder could not be loaded: {c.problem}</span>;
  if (!c.version)
    return (
      <span className="muted">
        None. Notebook 04 writes one; put it at <code>ml-service/models/candidate/</code>.
      </span>
    );
  return (
    <>
      <span className="table__main">{c.version}</span>
      {c.retrained && <RetrainedLine r={c.retrained} />}
      {c.quick_run && (
        <span className="status status--soon status--wrap">
          A quick run that only checks the notebook works: it cannot pass
        </span>
      )}
      {c.same_file && <span className="small-print">This is the current model’s own file.</span>}
      {c.same_classes === false && <span className="notice">It has different item types from the current model.</span>}
    </>
  );
}

function VerdictTag({ v }: { v: Verdict }) {
  const text = { pass: "Passed", fail: "Did not pass", not_enough: "Too few photos" }[v];
  return (
    <span className={`status ${v === "pass" ? "status--due" : v === "fail" ? "status--soon" : "status--idle"}`}>
      {text}
    </span>
  );
}

function ruleText(r: GateRule): { label: string; detail: string } {
  switch (r.rule) {
    case "photos":
      return { label: "Enough test photos", detail: `${r.found}, needs ${r.need} or more` };
    case "macro_f1":
      return {
        label: "Better overall (macro F1, every item counts the same)",
        detail: `${percent(r.current)} to ${percent(r.candidate)}, needs ${Math.round(r.need * 100)} point or more`,
      };
    case "accuracy":
      return { label: "Right item at least as often", detail: `${percent(r.current)} to ${percent(r.candidate)}` };
    case "bin_accuracy":
      return { label: "Right bin at least as often", detail: `${percent(r.current)} to ${percent(r.candidate)}` };
    case "classes":
      return {
        label: `No item gets much worse (more than ${Math.round(r.need * 100)} points of recall)`,
        detail: [
          r.dropped.length
            ? `Worse: ${r.dropped.map((d) => `${name(d.class).toLowerCase()} ${percent(d.current)} to ${percent(d.candidate)}`).join(", ")}`
            : `${r.judged.length} ${r.judged.length === 1 ? "item" : "items"} judged`,
          r.too_few.length > 0 &&
            `fewer than ${r.min_photos} photos, so not judged: ${r.too_few.map((c) => name(c).toLowerCase()).join(", ")}`,
        ]
          .filter(Boolean)
          .join("; "),
      };
    case "full_run":
      return {
        label: "Trained fully",
        detail: r.ok ? "Not a quick run" : "A quick run of notebook 04, made only to check that it works",
      };
  }
}

function Result({ c }: { c: ModelCheck }) {
  const r = c.report;
  const classes = Object.entries(r.support).sort((a, b) => b[1] - a[1]);
  return (
    <div className="model-result">
      <p className={`verdict verdict--${c.verdict}`}>
        {c.verdict === "pass" ? <Check size={24} aria-hidden /> : <X size={24} aria-hidden />}
        <span>{VERDICT[c.verdict]}</span>
      </p>
      <p className="small-print muted">
        {dateTime(c.created_at)}
        {c.by && ` by ${c.by}`}: {c.current_version} against {c.candidate_version}, on {c.photos} reviewed photos
        {r.unreadable > 0 && ` (${r.unreadable} could not be read and were left out)`}.
      </p>
      <ul className="rules" aria-label="What the test checked">
        {r.rules.map((rule) => {
          const t = ruleText(rule);
          return (
            <li key={rule.rule} className={rule.ok ? "rules__ok" : "rules__no"}>
              {rule.ok ? <Check size={18} aria-label="Met" /> : <X size={18} aria-label="Not met" />}
              <span>
                <span className="table__main">{t.label}</span>
                <span className="muted small-print">{t.detail}</span>
              </span>
            </li>
          );
        })}
      </ul>
      {/* Focusable, so keyboard users can scroll it sideways on a phone */}
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Score by item">
        <table className="table">
          <caption className="visually-hidden">Share of each item’s test photos each model got right</caption>
          <thead>
            <tr>
              <th scope="col">Item</th>
              <th scope="col" className="num">
                Photos
              </th>
              <th scope="col" className="num">
                Now
              </th>
              <th scope="col" className="num">
                Candidate
              </th>
              <th scope="col" className="num">
                Change
              </th>
            </tr>
          </thead>
          <tbody>
            {classes.map(([k, n]) => (
              <tr key={k}>
                <td>
                  <span className="table__main">{name(k)}</span>
                </td>
                <td className="num">{n}</td>
                <td className="num">{percent(r.current.recall[k] ?? 0)}</td>
                <td className="num">{percent(r.candidate.recall[k] ?? 0)}</td>
                <td className="num">{points(r.current.recall[k] ?? 0, r.candidate.recall[k] ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {r.changed.length > 0 && (
        <>
          <h3 className="subhead">Where the models disagree</h3>
          <p className="small-print muted">
            The candidate now gets {r.fixed} right that the current model got wrong, and {r.broken} wrong that it got
            right.
          </p>
          <ul className="changed">
            {r.changed.slice(0, 12).map((x) => (
              <li key={x.scan_id}>
                <img
                  src={reviewPhotoUrl(x.scan_id)}
                  alt={`A test photo of ${name(x.label).toLowerCase()}`}
                  loading="lazy"
                />
                <span className="small-print">
                  {name(x.label)}. Now: {name(x.current).toLowerCase()}; candidate: {name(x.candidate).toLowerCase()}
                </span>
                <span className={`status ${x.fixed ? "status--soon" : "status--idle"}`}>
                  {x.fixed ? "Now right" : "Now wrong"}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      {c.verdict === "pass" && <Swap />}
    </div>
  );
}

function Swap() {
  return (
    <div className="swap">
      <h3 className="subhead">Swap it in</h3>
      <p>
        On the server, in the project folder. The current model is kept in <code>ml-service/models/previous/</code>, so
        copying it back undoes the swap.
      </p>
      <pre className="cmd">
        <code>
          {[
            "mkdir -p ml-service/models/previous",
            "cp ml-service/models/meta.json ml-service/models/best_cnn_robust.keras ml-service/models/previous/",
            "cp ml-service/models/candidate/* ml-service/models/",
            "rm -r ml-service/models/candidate",
            "docker compose up -d --build ml-service",
          ].join("\n")}
        </code>
      </pre>
      <p className="small-print muted">
        Every scan stores the model version it was answered by, so scans before and after the swap stay told apart.
      </p>
    </div>
  );
}
