import { useQuery } from "@tanstack/react-query";
import { ArrowRight, MapPin } from "lucide-react";
import { Link } from "react-router";

import { Button } from "../../components/ui";
import { api } from "../../lib/api";
import { away } from "../../lib/format";
import { distanceKm } from "../../lib/geo";
import { useMyPosition } from "../../lib/position";
import { binInfo } from "../../lib/recycling";
import type { MapBin, MapPoint } from "../../lib/types";

const directions = (p: MapPoint) => `https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lng}`;

/**
 * After the answer, where to take the item: the nearest open drop-off point with a bin for it, and what it earns
 * there. This is what turns a scan into points (Phase 9a). The location is asked for only on the button, and stays
 * in the browser, as on the map.
 */
export function TakeItThere({ bin }: { bin: string }) {
  const map = useQuery({ queryKey: ["map"], queryFn: api.dropOffMap, staleTime: 5 * 60_000 });
  const streams = useQuery({ queryKey: ["streams"], queryFn: api.streams, staleTime: 60 * 60_000 });
  const position = useMyPosition();
  if (!map.data) return null; // the answer stands on its own; the map page says more if this fails

  const info = binInfo(bin);
  const rate = streams.data?.find((s) => s.key === bin)?.points_per_kg;
  const places = map.data.points
    .flatMap((p) => {
      const b = p.bins.find((x) => x.stream_key === bin);
      return b ? [{ p, b, km: position.at ? distanceKm(position.at, [p.lat, p.lng]) : null }] : [];
    })
    .sort((a, b) => (a.km !== null && b.km !== null ? a.km - b.km : a.p.name.localeCompare(b.p.name)));

  if (places.length === 0) {
    return (
      <section className="takeit" aria-labelledby="takeit-head">
        <h3 id="takeit-head">Where it goes</h3>
        <p>No Trash2Cash drop-off point takes this, so it earns no points. {info.where}</p>
      </section>
    );
  }

  // The nearest bin that is not nearly full; say so when that is not simply the nearest
  const nearest = places[0]!;
  const roomy = places.find((x) => x.b.status !== "due") ?? nearest;
  const full = (b: MapBin) => b.status === "due";

  return (
    <section className="takeit" aria-labelledby="takeit-head">
      <h3 id="takeit-head">Where to take it</h3>
      {position.at ? (
        <>
          <p className="takeit__place">
            <MapPin size={18} aria-hidden />
            <span>
              <span className="table__main">{roomy.p.name}</span>
              <span className="muted small-print">
                {roomy.km !== null && `${away(roomy.km)}. `}
                {roomy.p.address}
              </span>
            </span>
          </p>
          {roomy !== nearest && full(nearest.b) && (
            <p className="small-print">
              {nearest.p.name} is nearer, but its {info.title.toLowerCase()} is nearly full.
            </p>
          )}
          <p className="takeit__links">
            <a className="link" href={directions(roomy.p)} target="_blank" rel="noreferrer">
              Directions
            </a>
            <Link className="link" to={`/map?point=${roomy.p.id}`}>
              See it on the map
            </Link>
          </p>
        </>
      ) : (
        <>
          <p>
            {places.length === 1
              ? `${places[0]!.p.name} takes it.`
              : `${places.length} drop-off points take it: ${places
                  .slice(0, 3)
                  .map((x) => x.p.name)
                  .join(", ")}${places.length > 3 ? " and more" : ""}.`}
          </p>
          <Button variant="secondary" className="takeit__find" onClick={position.locate} busy={position.busy}>
            <MapPin size={18} aria-hidden /> Find nearest drop-off <ArrowRight size={18} aria-hidden />
          </Button>
          <Link className="link small-print" to={places.length === 1 ? `/map?point=${places[0]!.p.id}` : "/map"}>
            Or see them on the map
          </Link>
          {position.problem && <p className="small-print">{position.problem}</p>}
        </>
      )}
      {rate !== undefined && rate > 0 && (
        <p className="small-print muted">
          Earns {rate} points a kilogram, weighed at the counter with your member card.
        </p>
      )}
    </section>
  );
}
