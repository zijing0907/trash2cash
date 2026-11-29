import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Download, PenLine, SkipForward, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { BinBadge } from "../components/BinBadge";
import { RoleGate } from "../components/RoleGate";
import { Skeleton } from "../components/Skeleton";
import { Button, ErrorNote } from "../components/ui";
import { LabelPicker } from "../features/scan/LabelPicker";
import { api, exportUrl, reviewPhotoUrl } from "../lib/api";
import { dateTime } from "../lib/format";
import { useMe, useModelInfo } from "../lib/hooks";
import { percent } from "../lib/image";
import { classInfo, OTHER_LABEL } from "../lib/recycling";
import { useToast } from "../lib/toast";
import type { ReviewDone, ReviewFlag, ReviewItem, ReviewStats } from "../lib/types";

export function ReviewPage() {
  return (
    <RoleGate roles={["reviewer", "admin"]} next="/review">
      <Review />
    </RoleGate>
  );
}

/** Why a photo came to the top of the queue, in plain words */
const FLAG_TEXT: Record<ReviewFlag, string> = {
  group_disagrees: "Near-identical photos disagree",
  contradicts_sure_model: "Contradicts a sure model",
  low_trust: "From someone often corrected",
  no_label: "No label",
  new_account: "New account or guest",
  something_else: "Said to be something else",
};

const labelName = (label: string | null) =>
  label === null ? "No label" : label === OTHER_LABEL ? "Something else" : classInfo(label).name;

type Decision = { id: string; decision: "accept" | "relabel" | "reject"; label?: string };
const DONE: Record<ReviewDone["status"], string> = {
  accepted: "Accepted",
  relabelled: "Relabelled",
  rejected: "Rejected",
};

function Review() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["review"], queryFn: api.reviewQueue });
  // Decided photos leave at once (the list catches up when it reloads); skipped ones wait at the back
  const [gone, setGone] = useState<string[]>([]);
  const [skipped, setSkipped] = useState<string[]>([]);
  const [relabelling, setRelabelling] = useState(false);
  const items = (q.data?.items ?? []).filter((i) => !gone.includes(i.scan_id) && !skipped.includes(i.scan_id));
  const skip = (id: string) => {
    setSkipped((s) => [...s, id]);
    setRelabelling(false);
  };
  const item = items[0];

  const refresh = () => qc.invalidateQueries({ queryKey: ["review"] });
  const decide = useMutation({
    mutationFn: (d: Decision) => api.review(d.id, { decision: d.decision, label: d.label }),
    onMutate: (d) => {
      setGone((g) => [...g, d.id]);
      setRelabelling(false);
    },
    onSuccess: (done, d) => {
      const said = done.status === "rejected" ? "" : ` as ${labelName(done.label).toLowerCase()}`;
      toast(`${DONE[done.status]}${said}`, {
        action: {
          label: "Undo",
          run: () =>
            api.undoReview(d.id).then(
              () => {
                setGone((g) => g.filter((x) => x !== d.id));
                void refresh();
              },
              (e: Error) => toast(e.message),
            ),
        },
      });
      void refresh();
    },
    onError: (_, d) => setGone((g) => g.filter((x) => x !== d.id)),
  });

  // A for accept, L to change the label, R to reject, S to skip: a reviewer's hands stay on the keyboard
  useEffect(() => {
    if (!item) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey || decide.isPending) return;
      const k = e.key.toLowerCase();
      if (k === "a" && item.user_label) decide.mutate({ id: item.scan_id, decision: "accept" });
      else if (k === "r") decide.mutate({ id: item.scan_id, decision: "reject" });
      else if (k === "l") setRelabelling((v) => !v);
      else if (k === "s") skip(item.scan_id);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [item, decide]);

  return (
    <div className="container app">
      <header className="app__head">
        <h1>Review donated photos</h1>
        <p className="lead">Check each label before its photo trains a model. Likely mistakes come first.</p>
      </header>
      {q.isPending && <Skeleton label="Loading the photos to review…" />}
      {q.error && <ErrorNote onRetry={() => void q.refetch()}>{q.error.message}</ErrorNote>}
      {q.data && (
        <>
          <section className="account__section review-next" aria-labelledby="next-head">
            <h2 id="next-head">
              {item ? "Next photo" : skipped.length ? "Only skipped photos left" : "Nothing waiting"}
            </h2>
            {decide.error && <ErrorNote>{decide.error.message}</ErrorNote>}
            {item ? (
              <ReviewCard
                key={item.scan_id}
                item={item}
                left={Math.max(0, q.data.waiting - (q.data.items.length - items.length) - 1)}
                relabelling={relabelling}
                busy={decide.isPending}
                onAccept={() => decide.mutate({ id: item.scan_id, decision: "accept" })}
                onReject={() => decide.mutate({ id: item.scan_id, decision: "reject" })}
                onRelabel={(label) => decide.mutate({ id: item.scan_id, decision: "relabel", label })}
                onToggleRelabel={() => setRelabelling((v) => !v)}
                onSkip={() => skip(item.scan_id)}
              />
            ) : (
              <div className="empty">
                {skipped.length > 0 ? (
                  <Button variant="secondary" onClick={() => setSkipped([])}>
                    Show the {skipped.length === 1 ? "skipped photo" : `${skipped.length} skipped photos`} again
                  </Button>
                ) : (
                  <p>Donated photos appear here when people scan an item and choose to donate the photo.</p>
                )}
              </div>
            )}
          </section>
          <Figures s={q.data.stats} />
          <Ready s={q.data.stats} />
        </>
      )}
    </div>
  );
}

/** Plain numbers: they change with every decision, and counting up from zero each time would be noise */
function Figures({ s }: { s: ReviewStats }) {
  return (
    <dl className="figures-row figures-row--four">
      <div>
        <dt>Waiting</dt>
        <dd className="figure-num">{s.waiting.toLocaleString("en-MY")}</dd>
      </div>
      <div>
        <dt>Labels confirmed or fixed</dt>
        <dd className="figure-num">{(s.accepted + s.relabelled).toLocaleString("en-MY")}</dd>
      </div>
      <div>
        <dt>Rejected</dt>
        <dd className="figure-num">{s.rejected.toLocaleString("en-MY")}</dd>
      </div>
      <div>
        <dt>Trusted people</dt>
        <dd className="figure-num">{s.trusted_people.toLocaleString("en-MY")}</dd>
      </div>
    </dl>
  );
}

function ReviewCard(props: {
  item: ReviewItem;
  left: number;
  relabelling: boolean;
  busy: boolean;
  onAccept: () => void;
  onReject: () => void;
  onRelabel: (label: string) => void;
  onToggleRelabel: () => void;
  onSkip: () => void;
}) {
  const { item: i } = props;
  const { data: model } = useModelInfo();
  const binOf = (c: string) => model?.bins[c] ?? classInfo(c).bin;
  const said = Object.entries(i.group.said);
  return (
    <article className="review-card" aria-label="Photo to review">
      <figure className="review-card__photo">
        <img src={reviewPhotoUrl(i.scan_id)} alt="The donated photo" />
        <figcaption className="muted small-print">
          Donated {dateTime(i.created_at)}
          {i.is_demo && ", demo data"}
        </figcaption>
      </figure>
      <div className="review-card__body">
        {i.flags.length > 0 && (
          <p className="review-card__flags">
            {i.flags.map((f) => (
              <span key={f} className="status status--soon">
                {FLAG_TEXT[f]}
              </span>
            ))}
          </p>
        )}
        <dl className="review-facts">
          <div>
            <dt>They said</dt>
            <dd>
              <span className="table__main">{labelName(i.user_label)}</span>
              {i.user_label && i.user_label !== OTHER_LABEL && <BinBadge bin={binOf(i.user_label)} />}
            </dd>
          </div>
          <div>
            <dt>The model said</dt>
            <dd>
              {classInfo(i.predicted_class).name}, {percent(i.confidence)} sure{i.unsure && " (it said not sure)"}
            </dd>
          </div>
          <div>
            <dt>Near-identical photos</dt>
            <dd>
              {i.group.size === 1 ? (
                "None"
              ) : (
                <>
                  <span>
                    {i.group.size} photos. The vote: {i.group.majority ? labelName(i.group.majority) : "a tie"}
                  </span>
                  <span className="muted small-print">
                    {said.map(([label, n]) => `${n} ${labelName(label).toLowerCase()}`).join(", ")}
                    {i.group.checked > 0 && `; ${i.group.checked} checked, and a checked label counts three times`}
                  </span>
                </>
              )}
            </dd>
          </div>
          <div>
            <dt>Their record</dt>
            <dd>
              {i.author.guest
                ? "A guest: no record"
                : i.author.reviewed === 0
                  ? "No reviewed labels yet"
                  : `${percent(i.author.trust ?? 0)} trust from ${i.author.reviewed} reviewed labels${i.author.trusted ? ", trusted" : ""}`}
            </dd>
          </div>
        </dl>
        {i.group.holdout && (
          <p className="small-print muted">
            Kept back for testing: this photo will check a new model, so it never goes into training.
          </p>
        )}
        <div className="review-card__actions">
          <Button onClick={props.onAccept} disabled={!i.user_label || props.busy}>
            <Check size={18} aria-hidden /> Accept <kbd aria-hidden>A</kbd>
          </Button>
          <Button
            variant="secondary"
            onClick={props.onToggleRelabel}
            disabled={props.busy}
            aria-expanded={props.relabelling}
          >
            <PenLine size={18} aria-hidden /> Change the label <kbd aria-hidden>L</kbd>
          </Button>
          <Button variant="secondary" onClick={props.onReject} disabled={props.busy}>
            <X size={18} aria-hidden /> Reject <kbd aria-hidden>R</kbd>
          </Button>
        </div>
        {props.relabelling && (
          <div className="review-card__labels">
            <p className="small-print">What is it really?</p>
            <LabelPicker onPick={props.onRelabel} busy={props.busy} />
          </div>
        )}
        <p className="small-print muted">Reject photos with more than one item, no item, or too blurred to tell.</p>
        <p className="review-card__more">
          <Button small variant="quiet" onClick={props.onSkip}>
            <SkipForward size={16} aria-hidden /> Skip for now <kbd aria-hidden>S</kbd>
          </Button>
          <span className="small-print muted">{props.left} more waiting</span>
        </p>
      </div>
    </article>
  );
}

function Ready({ s }: { s: ReviewStats }) {
  const [withTrusted, setWithTrusted] = useState(false);
  const { data: me } = useMe();
  const rows = Object.entries(s.ready_by_class);
  return (
    <section className="account__section" aria-labelledby="ready-head">
      <h2 id="ready-head">Ready to train</h2>
      {rows.length === 0 ? (
        <p className="empty">No reviewed photos yet. Accepted and relabelled photos are counted here by item.</p>
      ) : (
        <table className="table table--compact">
          <tbody>
            {rows.map(([label, n]) => (
              <tr key={label}>
                <td>
                  <span className="table__main">{classInfo(label).name}</span>
                </td>
                <td className="num">{n.toLocaleString("en-MY")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="small-print muted">
        {s.holdout_groups} of {s.groups} groups of near-identical photos are kept back for testing a new model against
        the current one, so they are not in the download.
      </p>
      <div className="export">
        <label className="check">
          <input type="checkbox" checked={withTrusted} onChange={(e) => setWithTrusted(e.target.checked)} />
          Also include labels from trusted people that nobody has reviewed (marked in labels.csv)
        </label>
        <a className="btn btn--secondary" href={exportUrl(withTrusted)} download>
          <Download size={18} aria-hidden /> Download training data
        </a>
        <p className="small-print muted">
          A zip of photos in a folder per item, a labels.csv saying where each came from, and a README. It holds
          people’s photos: keep it private. Notebook 04 retrains the model from it.
        </p>
        {me?.role === "admin" && (
          <Link to="/admin/model" className="link">
            Test a retrained model
          </Link>
        )}
      </div>
    </section>
  );
}
