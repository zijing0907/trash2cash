import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ScanLine } from "lucide-react";
import { Link } from "react-router";

import { PointsTicker } from "../components/PointsTicker";
import { ButtonLink } from "../components/ui";
import { api } from "../lib/api";
import { classInfo } from "../lib/recycling";

/**
 * The home page as a newspaper front page (Phase 10): the nameplate, today's date, the points ticker, one headline
 * question and one action, then two news columns from what people really recycled. The long explanation of the
 * model moved to /model, the bins to /guide.
 */
export function HomePage() {
  return (
    <>
      <FrontPage />
      <Why />
    </>
  );
}

const TODAY = new Intl.DateTimeFormat("en-MY", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "Asia/Kuala_Lumpur",
});

function FrontPage() {
  return (
    <section className="container front">
      {/* The nameplate between its two "ears", as on a newspaper; on a phone the ears sit above it */}
      <div className="front__top">
        <p className="front__ear">For a cleaner Malaysia</p>
        <p className="front__nameplate">Trash2Cash</p>
        <p className="front__ear front__ear--right">
          Snap it, sort it,
          <br />
          earn from it
        </p>
      </div>
      <div className="front__dateline">
        <span>{TODAY.format(new Date())} · Malaysia</span>
        <span>Which bin, every time</span>
      </div>
      <PointsTicker />
      {/* The lead story and, beside it on a wide screen, the news */}
      <div className="front__body">
        <div className="front__lead">
          <h1 className="front__headline">Which bin does it go in?</h1>
          <p className="standfirst front__standfirst">Snap one item. We’ll tell you in seconds.</p>
          <ButtonLink to="/scan" className="front__cta">
            <ScanLine size={20} aria-hidden /> Scan an item
          </ButtonLink>
          <p className="small-print muted front__note">
            No account needed.{" "}
            <Link to="/model" className="link">
              How the model decides
            </Link>
          </p>
        </div>
        <InTheNews />
      </div>
    </section>
  );
}

/** Two columns of news, from the same figures as the community page: never about one person */
function InTheNews() {
  const community = useQuery({ queryKey: ["community"], queryFn: api.community });
  const confusion = useQuery({ queryKey: ["confusion", null], queryFn: () => api.confusion(null) });
  const month = community.data?.month;
  const lastWeek = community.data?.weeks.filter((w) => !w.partial).at(-1);
  // Early in a month nothing may be weighed yet; then last week's total is the news
  const useWeek = !!month && month.kg_total === 0 && !!lastWeek && lastWeek.kg > 0;
  const top = confusion.data?.asked[0];
  const item = top ? classInfo(top.item) : null;
  const Icon = item?.icon;
  const demo = community.data?.is_demo || confusion.data?.is_demo;

  return (
    <section className="news" aria-labelledby="news-head">
      {/* Named for screen readers; on the page the heavy rule sets the news apart */}
      <h2 id="news-head" className="visually-hidden">
        In the news
      </h2>
      <article>
        <h3 className="news__head">
          {useWeek
            ? `${Math.round(lastWeek!.kg).toLocaleString("en-MY")} kg recycled last week`
            : month
              ? `${Math.round(month.kg_total).toLocaleString("en-MY")} kg recycled this month`
              : "Recycled together"}
        </h3>
        <p>
          {useWeek
            ? "Weighed in at the drop-off points and at people’s doors. Nothing is weighed yet this month."
            : month
              ? month.residents > 0
                ? `Weighed in by ${month.residents.toLocaleString("en-MY")} residents at the drop-off points and their doors.`
                : "Nothing weighed in yet this month. The first drop-off starts the count."
              : "What everyone weighs in at the drop-off points, week by week."}
        </p>
        <Link to="/community" className="news__more">
          What everyone recycled <ArrowRight size={14} aria-hidden />
        </Link>
      </article>
      <article>
        <h3 className="news__head news__head--item">
          {Icon && <Icon size={28} aria-hidden />}
          {item ? item.name : "Not enough scans yet"}
        </h3>
        <p>
          {top && item
            ? `Asked about most this month: ${top.people.toLocaleString("en-MY")} people scanned it to check where it goes. ${item.tips[0] ?? ""}`
            : "Once enough people scan, the item most of them asked about shows here."}
        </p>
        <Link to={item ? `/guide#${encodeURIComponent(item.bin)}` : "/guide"} className="news__more">
          Open the bin guide <ArrowRight size={14} aria-hidden />
        </Link>
      </article>
      {demo && (
        <p className="small-print muted news__note">
          Demo data: sample residents and drop-offs, so the figures show how the page works, not real recycling.
        </p>
      )}
    </section>
  );
}

function Why() {
  return (
    <section className="ink-band">
      <div className="container">
        <h2>Recycling fails at the bin, not at the plant.</h2>
        <p className="standfirst">
          Most people want to recycle but aren’t sure what goes where. One wrong item or unrinsed container spoils a
          whole bag, and sorting it by hand later costs money.
        </p>
        <dl className="figures">
          <div>
            <dt className="figure-num">35.4%</dt>
            <dd>
              Malaysia’s national recycling rate in 2023, according to SWCorp.{" "}
              <a href="https://asianews.network/40-of-malaysias-trash-is-recyclable/" target="_blank" rel="noreferrer">
                Asia News Network
              </a>
            </dd>
          </div>
          <div>
            <dt className="figure-num">40%</dt>
            <dd>
              The national recycling-rate target set for 2025.{" "}
              <a
                href="https://www.thestar.com.my/news/focus/2021/10/24/malaysia-is-on-track-to-achieve-a-40-recycling-rate-by-2025"
                target="_blank"
                rel="noreferrer"
              >
                The Star
              </a>
            </dd>
          </div>
        </dl>
      </div>
    </section>
  );
}
